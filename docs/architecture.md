# Architecture and shared interfaces

```mermaid
flowchart LR
    A[GitHub commit or local files] --> B[Bounded, read-only ingestion]
    B --> C[Python AST and line chunking]
    C --> D[TF-IDF and BM25]
    C --> E[MiniLM and FAISS]
    D --> F[Ranked chunks / RRF]
    E --> F
    G[Streamlit] <--> H[FastAPI and repository sessions]
    H --> F
    F --> I[Evidence prompt]
    I --> J[Ollama or compatible API]
    J --> K[Validate evidence IDs and abstention]
    K --> H
    F --> L[Benchmark evaluation]
```

## Shared contract

- The loader returns a repository snapshot and sorted source files containing POSIX-relative paths and text.
- The chunker returns immutable chunks with deterministic IDs, one-based inclusive line ranges, source text, and an optional Python symbol.
- Each retriever exposes `search(question, k)` and returns ranked chunks with a method-specific score.
- The generator accepts ranked chunks and prior turns. It returns an answer, abstention state, resolved citations, included context, and elapsed time.
- The backend owns indexing state and scopes each conversation to a repository ID and a session ID. The UI uses HTTP only.

## Implementation plan

1. Build static snapshot loading, chunking, and the four search methods.
2. Label a pinned benchmark and measure retrieval after choosing settings on the development split.
3. Add generation adapters, evidence validation, the API, and the Streamlit demo.
4. Verify the end-to-end workflow, record executed results, and prepare the report and defense materials.

## Architecture workspace

The workspace answers two navigation questions. What does this endpoint use? Who might have to change if we edit it? These correspond to the dependency and change-impact questions studied by [Sillito, Murphy and De Volder](https://www.cs.ubc.ca/~murphy/papers/other/asking-answering-fse06.pdf).

- **Build the graph.** The [AST pass](../src/architecture/analyze.py) reads each Python module. It resolves direct calls against unique definitions, simple typed parameters against class methods, and named FastAPI `Depends(fn)` defaults against their providers. It follows router mounts and matches HTTP clients to configured hosts, methods and paths. Imports connect files. Other links connect functions by repository position, path and definition line. The server never runs the scanned code.
- **Walk the graph.** The [graph](../src/architecture/graph.py) keeps both incoming and outgoing indexes. Breadth-first traversal shows the entry plus up to 12 links. Each edge is shown once and each vertex is expanded once. If an endpoint has no known outgoing calls, the guide can show the containing module's imports. The interface labels these as imports. Reverse traversal for a selected endpoint keeps the specific HTTP route, so callers of a different route in the same file stay separate. File-level impact is deliberately broader.
- **Explain a step.** The selected edge identifies the caller, target and optional router registration. For a call between two different chunks, the guide limits the caller excerpt to the chosen expression's lines. For HTTP body requests it also trims the response assignment using the AST byte offsets. The configured LLM explains that evidence. The browser caches step results within this workspace and ignores replies to older selections.
- **Ask the graph.** This is local graph-assisted retrieval (GraphRAG) over a static code graph. [The retriever](../src/architecture/retrieval.py) builds a BM25 index on demand, scopes file paths by repository and host, and protects six out of eight lexical ranks. It looks up links within the selected spans, prioritizes calls over imports and can follow a second hop when space remains. The model receives labeled excerpts and directed links only when both endpoints fit the context. The original Streamlit comparison of TF-IDF, BM25, dense and hybrid retrieval is independent.
- **Check the evidence.** The existing answer pipeline rejects unknown citation IDs, explicit abstentions and certain unsupported identifiers. These checks cannot prove the answer is semantically correct. A failed model call leaves source navigation available. The map presents candidate dependencies only. Branch conditions, inheritance, rebinding, dynamic dispatch and deployment rewrites can all change runtime behavior.

All workspace API calls reuse the ordered `services` array from the map. An anchor uses a zero-based `repo` position and a `path` plus an optional zero-based `route` index from the scan or one-based `line` for a source excerpt. An edge ID is valid only for that ordered set of snapshot IDs and host mappings. The last two workspace indexes are cached in process. Rescan if a snapshot expires.
