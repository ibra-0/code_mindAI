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
