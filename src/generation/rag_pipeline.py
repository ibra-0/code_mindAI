import json
import re
from time import perf_counter

from src.generation.grounding import unsupported_terms  # NEW (task 3)
from src.generation.llm_provider import LLMProvider, ModelReply
from src.generation.prompt_builder import evidence_payload, messages_for
from src.models import Answer, Citation, Hit, Method, Turn
from src.retrieval.index import RepositoryIndex
from src.settings import Settings

INSUFFICIENT = "I don’t have enough evidence in the available context to answer that question."

# Phrases that mean "I can't answer this from the evidence".
# If the answer TEXT says this, we treat it as an abstention even when the model set abstain=false.
# Each pattern names the evidence/context (or "I") as the subject, so normal answers about code
# like "the function cannot find the file" are NOT matched.
REFUSAL_PHRASES = [
    r"\bnot enough (evidence|information|context)\b",
    r"\binsufficient (evidence|information|context)\b",
    r"\b(evidence|context|sources?|excerpts?|provided code) (does not|doesn't|do not|don't) "
    r"(contain|include|show|mention|specify|provide|say)\b",
    r"\b(evidence|context|sources?|excerpts?|provided code) lacks?\b",
    r"\bI (cannot|can't|am unable to|could not|couldn't) (answer|determine|find|tell|confirm)\b",
]
REFUSAL = re.compile("|".join(REFUSAL_PHRASES), re.IGNORECASE)


def says_insufficient(text: str) -> bool:
    """True if the answer text itself admits the evidence is missing."""
    return bool(REFUSAL.search(text or ""))


def answer_question(index: RepositoryIndex, question: str, method: Method, k: int, settings: Settings,
                    provider: LLMProvider | None, history: tuple[Turn, ...] = (),
                    *, control: bool = False, repository_name: str | None = None) -> Answer:
    start = perf_counter()
    # Add one prior question as lexical context for interactive follow-ups.
    query = f"{question}\nPrevious question: {history[-1].question[:600]}" if history else question
    hits = [] if control else index.methods[method].search(query, k)
    return answer_from_hits(hits, question, repository_name or index.snapshot.source, settings, provider,
                            history, control=control, started=start)


def answer_from_hits(hits: list[Hit], question: str, repository: str, settings: Settings,
                     provider: LLMProvider | None, history: tuple[Turn, ...] = (), *,
                     control: bool = False, started: float | None = None,
                     relationships: tuple[tuple[str, str, str], ...] = ()) -> Answer:
    start = started if started is not None else perf_counter()
    evidence, labels, context_chars = evidence_payload(hits, settings.context_chars)
    if not labels and not control:
        reply = ModelReply("", True, ())
    elif provider is None:
        if control:
            raise ValueError("The no-retrieval baseline requires a language model.")
        first = next(iter(labels))
        reply = ModelReply("The offline demo found this source excerpt:\n\n" + labels[first].chunk.text, False, (first,))
    else:
        if relationships:
            ids = {hit.chunk.id: label for label, hit in labels.items()}
            for source, target, relation in relationships:
                if source in ids and target in ids:
                    row = evidence[ids[source]]
                    links = row.get("static_links", [])
                    link = {"relation": relation, "to": ids[target]}
                    if link in links:
                        continue
                    augmented = {**row, "static_links": [*links, link]}
                    size = len(json.dumps({**evidence, ids[source]: augmented}, ensure_ascii=False))
                    if size <= settings.context_chars:
                        evidence[ids[source]] = augmented
                        context_chars = size
        messages = messages_for(question, repository, evidence, history, control)
        if relationships:
            messages[0]["content"] += (
                " static_links are possible dependencies inferred from syntax, not runtime traces. "
                "Explain the relevant connection in plain language. Answer in the question's language."
            )
        reply = provider.generate(messages)

    citations = tuple(
        Citation(label, hit.chunk.id, hit.chunk.path, hit.chunk.start_line, hit.chunk.end_line)
        for label, hit in labels.items() if label in reply.citations
    )
    invalid_labels = any(label not in labels for label in reply.citations)
    # Task 2: the flag and the text must agree. If the text admits missing evidence, we abstain.
    text_refuses = provider is not None and says_insufficient(reply.answer)
    # NEW (task 3): every code name in the answer must exist in the evidence the model was shown.
    invented = provider is not None and not control and bool(unsupported_terms(reply.answer, list(labels.values()), repository))
    abstained = (reply.abstain or text_refuses or invented or not reply.answer
                 or (not control and (not citations or invalid_labels)))
    return Answer(INSUFFICIENT if abstained else reply.answer, abstained, () if abstained else citations,
                  tuple(hits), context_chars, (perf_counter() - start) * 1000, reply.citations,
                  tuple(labels.values()), sum(label in labels for label in reply.citations))
