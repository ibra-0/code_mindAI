from time import perf_counter

from src.generation.llm_provider import LLMProvider, ModelReply
from src.generation.prompt_builder import evidence_payload, messages_for
from src.models import Answer, Citation, Method, Turn
from src.retrieval.index import RepositoryIndex
from src.settings import Settings

INSUFFICIENT = "I don’t have enough evidence in the available context to answer that question."


def answer_question(index: RepositoryIndex, question: str, method: Method, k: int, settings: Settings,
                    provider: LLMProvider | None, history: tuple[Turn, ...] = (),
                    *, control: bool = False, repository_name: str | None = None) -> Answer:
    start = perf_counter()
    # Add one prior question as lexical context for interactive follow-ups.
    query = f"{question}\nPrevious question: {history[-1].question[:600]}" if history else question
    hits = [] if control else index.methods[method].search(query, k)
    evidence, labels, context_chars = evidence_payload(hits, settings.context_chars)
    if not labels and not control:
        reply = ModelReply("", True, ())
    elif provider is None:
        if control:
            raise ValueError("The no-retrieval baseline requires a language model.")
        first = next(iter(labels))
        reply = ModelReply("The offline demo found this source excerpt:\n\n" + labels[first].chunk.text, False, (first,))
    else:
        messages = messages_for(question, repository_name or index.snapshot.source, evidence, history, control)
        reply = provider.generate(messages)

    citations = tuple(
        Citation(label, hit.chunk.id, hit.chunk.path, hit.chunk.start_line, hit.chunk.end_line)
        for label, hit in labels.items() if label in reply.citations
    )
    invalid_labels = any(label not in labels for label in reply.citations)
    abstained = reply.abstain or not reply.answer or (not control and (not citations or invalid_labels))
    return Answer(INSUFFICIENT if abstained else reply.answer, abstained, () if abstained else citations,
                  tuple(hits), context_chars, (perf_counter() - start) * 1000, reply.citations,
                  tuple(labels.values()), sum(label in labels for label in reply.citations))
