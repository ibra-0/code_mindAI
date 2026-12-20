# Team responsibilities

Before submission, each student should confirm their work with a concrete decision, file and result. Record AI assistance separately. The following rows are intentionally unconfirmed.

| Name | Personal work and decision | File or result verified personally | Assistance used |
| --- | --- | --- | --- |
| Student 1 — pending | | | |
| Student 2 — pending | | | |

| Owner | Implementation ownership | Defense and validation |
| --- | --- | --- |
| Student 1 | AST parsing, chunking, encoding and cache, FAISS, four retrieval methods, benchmark, metrics, and figures | Explain span recall, retrieval tradeoffs, development-only K selection, and the held-out charts |
| Student 2 | Safe ingestion, prompts and providers, citation validation, memory, FastAPI, Streamlit, and integration tests | Run the live demo, trace one request, explain evidence validation, and demonstrate failure handling |
| Both | Shared interfaces, release review, benchmark and rubric review | Independently grade outputs, resolve disagreements, and reproduce results from a fresh setup |

These are ownership assignments. Add student names and update the record after the students have personally reviewed and validated their parts.

## AI assistance record

For the [paired RAG study](paired_rag.md), Codex implemented the classifier controls, blind review page and replay scripts, ran the local model, and assisted with evidence judgments for the displayed replies. Human review exports remain separate. Record student checks only after actually completing them.

The student requested the five-repository, 200-question expansion and a trained answerability classifier. Codex assisted with the 150 additional annotations, pinned source checks, feature design, model fitting, grouped evaluation, API, tests, figures and interpretation. The [answerability study](answerability.md) documents wording bias and the need for independent human review.

The exam preparation used [OpenAI Codex](https://openai.com/codex/) for the IEEE draft, defense deck, notes, paired bootstrap and chunking experiment. The student supplied [Claude](https://claude.ai/) feedback suggesting uncertainty estimation and an AST comparison. See the [source register](resources.md) for references and the [exam checklist](exam_readiness.md) for individual review tasks.

Codex analyzed the research paper, scaffolded and implemented the repository, inspected the pinned benchmark source, drafted questions and ground truth, authored tests and teaching materials, and ran the reported experiments. Any Codex-assisted rubric scores in the results are labeled as such. The student team should record its own changes, source verification, manual grading, and reproduction steps before submission, in the format required by the course.

For the Student 1 handoff, Codex audited the 50-item benchmark and all 266 archived generation trials, reproduced the retrieval baseline, prepared the source-checked rubric scores and figures, and built the independent review workbook. The AI-assisted scores are separate from student assessments. [Completion checklist](student1_completion_checklist.md)

For the architecture workspace, the student proposed multi-repository exploration, diagram-linked walkthroughs and GraphRAG. Codex assisted with the AST graph, evidence retrieval, change-impact navigation, user interface, demo services, tests and paired retrieval experiment. The browser walkthrough used local Qwen through Ollama. The retrieval experiment uses existing annotations and automatic scores. Independent student review and evaluation on new systems remain open.
