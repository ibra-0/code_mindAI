# Team responsibilities

Before submission, each student should confirm their work with a concrete decision, file and result. Record AI assistance separately.

| Name | Personal work and decision | File or result verified personally | Assistance used |
| --- | --- | --- | --- |
| Ibrakhim Razyyev | Pending confirmation | | |
| Mukhitdin Yerbolat | Manually graded the first 50 displayed Dense RAG replies in evaluation order | The review export covers 34 RealWorld and 16 Flask replies. It records 23 supported, 25 unsupported and 2 unsure. The grades agree with the AI-assisted labels on 44 of 50 replies. | Human judgments recorded in the review interface. Codex assisted with the interface and computed the comparison. |
| Narikbay Azamat | Pending confirmation | | |

| Presenter | Proposed defense topic | Defense and validation |
| --- | --- | --- |
| Ibrakhim Razyyev | Motivation, workspace architecture, static dependency analysis and walkthrough | Trace an orders request to the payments handler and explain which links the parser can resolve |
| Mukhitdin Yerbolat | RAG, prompts, generation, citations, response checks and manual review | Explain how the 50 replies were judged and distinguish the RealWorld response checks from the pre-generation classifier |
| Narikbay Azamat | Benchmark, retrieval metrics and classifier evaluation | Explain repository-level folds, balanced accuracy and the trade-off between fewer unsupported replies and fewer answers overall |
| All three | Independent review and reproducibility | Grade outputs independently, discuss disagreements and reproduce results from a fresh setup |

These topics are for rehearsal. Complete the contribution record after each student reviews and validates their part.

## AI assistance record

For the [paired RAG study](paired_rag.md), Codex implemented the classifier controls, blind review page and replay scripts, ran the local model, and assisted with evidence judgments for the displayed replies. Mukhitdin's export contains one human grade per reply. Exact agreement with the AI-assisted labels applies to this subset. Agreement among student reviewers has yet to be measured.

The student requested the five-repository, 200-question expansion and a trained answerability classifier. Codex assisted with the 150 additional annotations, pinned source checks, feature design, model fitting, grouped evaluation, API, tests, figures and interpretation. The [answerability study](answerability.md) documents wording bias and the need for independent human review.

The exam preparation used [OpenAI Codex](https://openai.com/codex/) for the IEEE draft, defense deck, notes, paired bootstrap and chunking experiment. The student supplied [Claude](https://claude.ai/) feedback suggesting uncertainty estimation and an AST comparison. See the [source register](resources.md) for references and the [exam checklist](exam_readiness.md) for individual review tasks.

Codex analyzed the research paper, scaffolded and implemented the repository, inspected the pinned benchmark source, drafted questions and ground truth, authored tests and teaching materials, and ran the reported experiments. Any Codex-assisted rubric scores in the results are labeled as such. The student team should record its own changes, source verification, manual grading, and reproduction steps before submission, in the format required by the course.

For the Student 1 handoff, Codex audited the 50-item benchmark and all 266 archived generation trials, reproduced the retrieval baseline, prepared the source-checked rubric scores and figures, and built the independent review workbook. The AI-assisted scores are separate from student assessments. [Completion checklist](student1_completion_checklist.md)

For the architecture workspace, the student proposed multi-repository exploration, diagram-linked walkthroughs and GraphRAG. Codex assisted with the AST graph, evidence retrieval, change-impact navigation, user interface, demo services, tests and paired retrieval experiment. The browser walkthrough used local Qwen through Ollama. The retrieval experiment uses existing annotations and automatic scores. Independent student review and evaluation on new systems remain open.
