"""Local GraphRAG over source spans. No model-generated edges or line numbers."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import cached_property
from threading import RLock

from src.architecture.graph import Anchor, Graph, vertex
from src.generation.llm_provider import LLMProvider, ProviderError
from src.generation.rag_pipeline import answer_from_hits
from src.ingestion.chunker import chunk_file, source_lines
from src.models import Hit, Snapshot, SourceFile
from src.retrieval.bm25_retriever import Bm25Retriever
from src.retrieval.common import tokenize
from src.settings import Settings

EXPLAIN = ("In one sentence of at most 30 words, explain the selected code to a developer. "
           "Mention a specific input, check or return value. Omit filenames.")
EXPLAIN_CALL = ("What does the call in S1 pass to the function in S2, and what does S2 return? "
                "Use one short sentence, at most 30 words. Omit filenames. Cite S1 and S2.")
EXPLAIN_HTTP = ("Which fields are sent in the JSON body or URL in S1? Which fields does the handler "
                "in S2 return? Give only the field names in two short sentences. Cite S1 and S2.")
STOP = set("a an the in of what is to how does do for where who are which why when with this that and".split())


@dataclass
class Evidence:
    hits: list[Hit] = field(default_factory=list)
    reasons: dict[str, str] = field(default_factory=dict)
    links: dict[int, tuple[str, str, str]] = field(default_factory=dict)

    def add(self, chunk, reason, score=0.0):
        if chunk and chunk.id not in self.reasons:
            self.reasons[chunk.id] = reason
            self.hits.append(Hit(chunk, len(self.hits) + 1, score))


class GraphIndex:
    def __init__(self, graph: Graph, snapshots: list[Snapshot], settings: Settings):
        self.graph = graph
        self.settings = settings
        self.sources = {(i, f.path): f for i, snapshot in enumerate(snapshots) for f in snapshot.files}
        self.by_file = {}
        self.paths = {}
        self.starts = {}
        self.lock = RLock()

    def chunks(self, repo, path):
        with self.lock:
            return self._chunks(repo, path)

    def _chunks(self, repo, path):
        key = repo, path
        if key not in self.by_file:
            if key not in self.sources:
                raise ValueError("Select an indexed file.")
            host = self.graph.services[repo][0]
            # Include the ordinal so identical files and even repeated hostnames cannot collide.
            name = f"{repo + 1}-{host}/{path}"
            self.paths[name] = key
            file = SourceFile(name, self.sources[key].text)
            chunks = chunk_file(file, self.settings.chunk_size, self.settings.overlap)
            self.starts[key] = [c.start_line for c in chunks]
            self.by_file[key] = chunks
        return self.by_file[key]

    def at(self, repo, site):
        path, line = site["path"], site["line"]
        chunks = self.chunks(repo, path)
        if not chunks:
            return None
        pos = bisect_right(self.starts[repo, path], line) - 1
        if pos < 0:
            return chunks[0]
        if chunks[pos].end_line < line and pos + 1 < len(chunks):
            return chunks[pos + 1]
        return chunks[pos]

    @cached_property
    def bm25(self):
        corpus = tuple(chunk for key in self.sources for chunk in self.chunks(*key))
        return Bm25Retriever(corpus) if corpus else None

    def add_edge(self, evidence, idx, depth):
        if idx in evidence.links:
            return
        link = self.graph.links[idx]
        left = self.at(link["source"], link["call"])
        right = self.at(link["target"], link["handler"])
        if not left or not right:
            return
        kind = link["kind"]
        if kind == "http":
            relation = f'{link["call"]["method"]} {link["handler"]["route"][:240]}'
        else:
            relation = {"import": "imports", "call": "calls", "depends": "FastAPI Depends"}[kind]
        evidence.links[idx] = left.id, right.id, relation
        reason = f"{depth} hop{'s' if depth != 1 else ''} · {relation}"
        evidence.add(left, reason)
        evidence.add(right, reason)

    def search(self, question: str, k=8, *, expand=True) -> Evidence:
        query = " ".join(t for t in tokenize(question) if t not in STOP)
        evidence = Evidence()
        if not query:
            return evidence
        with self.lock:
            if not self.bm25:
                return evidence
            seeds = self.bm25.search(query, k)
        # Keep at least three quarters of lexical ranks. On short queries the
        # unfilled slots remain available for additional graph neighbors.
        protected = k - k // 4 if expand else k
        for hit in seeds[:protected]:
            evidence.add(hit.chunk, "Text match", hit.score)
        if expand:
            first, second, next_hop = [], [], []
            for hit in seeds[:protected]:
                chunk = hit.chunk
                repo, path = self.paths[chunk.path]
                nearby = self.graph.neighbors(repo, path, chunk.start_line, chunk.end_line)
                first.extend(nearby[:1])
                second.extend(nearby[1:2])
            direct = dict.fromkeys(first + second)
            for idx in sorted(direct, key=lambda i: self.graph.links[i]["kind"] == "import"):
                self.add_edge(evidence, idx, 1)
                link = self.graph.links[idx]
                next_hop.extend(self.graph.outgoing.get(vertex(link, False), []))
                next_hop.extend(self.graph.incoming.get(vertex(link, True), []))
            for idx in dict.fromkeys(next_hop):
                if len(evidence.hits) >= k:
                    break
                self.add_edge(evidence, idx, 2)
            for hit in seeds:
                evidence.add(hit.chunk, "Text match", hit.score)
        evidence.hits = evidence.hits[:k]
        ids = {h.chunk.id for h in evidence.hits}
        evidence.links = {i: link for i, link in evidence.links.items()
                          if link[0] in ids and link[1] in ids}
        return evidence

    def describe(self, evidence: Evidence, question: str, provider: LLMProvider | None):
        status = "offline" if provider is None else "insufficient"
        answer = None
        cited = {}
        included = evidence.hits
        if provider and evidence.hits:
            try:
                result = answer_from_hits(evidence.hits, question, "Architecture workspace", self.settings,
                                          provider, relationships=tuple(evidence.links.values()))
                included = result.included
                if not result.abstained:
                    answer, status = result.text, "generated"
                    cited = {c.chunk_id: c.label for c in result.citations}
            except ProviderError:
                status = "unavailable"
        sources = []
        for hit in included:
            chunk = hit.chunk
            repo, path = self.paths[chunk.path]
            sources.append(dict(repo=repo, path=path, line=chunk.start_line, end=chunk.end_line,
                                label=cited.get(chunk.id), reason=evidence.reasons[chunk.id]))
        ids = {hit.chunk.id for hit in included}
        edges = [idx for idx, (a, b, _) in evidence.links.items() if a in ids and b in ids]
        return dict(answer=answer, status=status if sources else "empty", sources=sources, edges=edges)

    def explain(self, provider, edge: int | None, anchor: Anchor | None):
        evidence = Evidence()
        question = EXPLAIN
        if edge is not None:
            if edge >= len(self.graph.links):
                raise ValueError("Unknown link.")
            self.add_edge(evidence, edge, 1)
            link = self.graph.links[edge]
            if link["kind"] in ("call", "http") and len(evidence.hits) == 2:
                # Limit the caller to this expression so a sibling request in the
                # same function cannot take over the step's explanation.
                call = link["call"]
                hit = evidence.hits[0]
                chunk = hit.chunk
                start, end = call["line"], min(call["end"], chunk.end_line)
                lines = source_lines(chunk.text)[start-chunk.start_line:end-chunk.start_line+1]
                body_request = link["kind"] == "http" and call["method"] in {"POST", "PUT", "PATCH"}
                if body_request:
                    # Python AST columns are UTF-8 byte offsets. Exclude the assignment
                    # target so the response variable cannot be mistaken for a payload.
                    if end == call["end"]:
                        lines[-1] = lines[-1].encode()[:call["end_column"]].decode()
                    lines[0] = lines[0].encode()[call["column"]:].decode()
                focused = replace(chunk, start_line=start, end_line=end, text="\n".join(lines))
                evidence.hits[0] = replace(hit, chunk=focused)
                question = EXPLAIN_HTTP if body_request else EXPLAIN_CALL
            for site in link["handler"].get("via", [])[:2]:
                evidence.add(self.at(link["target"], site), "Route registration")
        elif anchor:
            evidence.add(self.at(anchor.repo, vars(anchor)), "Selected code")
        else:
            raise ValueError("Choose a file or a dependency.")
        return self.describe(evidence, question, provider)
