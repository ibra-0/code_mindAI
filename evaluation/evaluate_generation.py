import hashlib
import json
import random

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from evaluation.data import TOP_K, load_experiment, metadata, parser, write_json
from src.generation.llm_provider import ProviderError, make_provider
from src.generation.rag_pipeline import answer_question


def summarize(frame, chosen_k):
    successful = frame[frame["error"].fillna("") == ""].copy()
    abstained = successful["abstained"].astype(bool)
    successful["correct_abstention"] = abstained.where(~successful["answerable"])
    successful["answerable_coverage"] = (~abstained).where(successful["answerable"])
    successful["citation_id_validity"] = successful["valid_labels"].div(
        successful["reported_labels"].where(successful["reported_labels"] > 0))
    summary = successful.groupby(["method", "k"], as_index=False).agg(
        n=("id", "count"), response_ms=("elapsed_ms", "mean"), context_chars=("context_chars", "mean"),
        answerable_coverage=("answerable_coverage", "mean"), unanswerable_abstention=("correct_abstention", "mean"),
        unanswerable_abstained=("correct_abstention", "sum"),
        citation_id_validity=("citation_id_validity", "mean"),
    )
    attempts = frame.groupby(["method", "k"], as_index=False).agg(
        attempts=("id", "count"), provider_errors=("error", lambda errors: errors.fillna("").ne("").sum()),
        unanswerable_n=("answerable", lambda values: (~values).sum()),
    )
    summary = attempts.merge(summary, on=["method", "k"], how="left")
    summary["n"] = summary["n"].fillna(0).astype(int)
    summary["error_rate"] = summary["provider_errors"] / summary["attempts"]
    summary["primary_comparison"] = (summary["method"] == "llm_only") | (summary["k"] == chosen_k)
    return summary


def manual_template(frame, path, seed):
    rows = []
    for row in frame.itertuples():
        if row.error:
            continue
        trial = f"{row.id}|{row.method}|{row.k}"
        rows.append({"review_id": hashlib.sha256(trial.encode()).hexdigest()[:12], "id": row.id,
                     "question": row.question, "expected_answer": row.expected_answer, "answer": row.answer,
                     "answerable": row.answerable, "abstained": row.abstained, "citations": row.citations,
                     "context": row.context, "correctness_0_2": "", "groundedness_0_2": "",
                     "citation_support_0_2": "", "abstention_0_2": "", "notes": ""})
    random.Random(seed).shuffle(rows)
    if rows:
        pd.DataFrame(rows).to_csv(path, index=False)


def main():
    command = parser("Evaluate LLM-only, dense RAG and hybrid RAG on the held-out questions.")
    command.add_argument("--limit", type=int, help="Run a small pilot with the first N questions")
    command.add_argument("--summarize-only", action="store_true", help="Publish tables from a saved checkpoint")
    command.add_argument("--retry-errors", action="store_true", help="Retry recorded provider failures on resume")
    command.add_argument("--model-digest", help="Record the local model digest, if known")
    args = command.parse_args()
    tables, figures = args.output / "tables", args.output / "figures"
    manifest = tables / "generation_run.json"
    partial = tables / "generation_trials.jsonl"
    figures.mkdir(parents=True, exist_ok=True)
    if args.summarize_only:
        run = json.loads(manifest.read_text())
        publish_results(read_trials(partial), tables, figures, run)
        return
    benchmark, settings, index = load_experiment(args.source)
    provider = make_provider(settings)
    if provider is None:
        command.error("Configure an actual ollama or api provider for the generation experiments.")
    chosen = json.loads((tables / "selected_config.json").read_text())
    current = metadata(benchmark, settings, index)
    if any(chosen.get(key) != current[key] for key in ("commit", "embedding_model", "embedding_revision",
           "chunk_size", "overlap", "rrf_constant", "fusion_depth")):
        command.error("Run the retrieval experiment again with the current configuration first.")
    chosen_k = chosen["top_k"]
    questions = [q for q in benchmark["questions"] if q["split"] == "test"]
    if args.limit is not None and args.limit < 1:
        command.error("--limit must be positive.")
    if args.limit:
        questions = questions[:args.limit]
    conditions = [("llm_only", 0), *((method, k) for method in ("dense", "hybrid") for k in TOP_K)]
    run = {**current, "provider": settings.provider, "llm_model": settings.llm_model,
           "model_digest": args.model_digest, "temperature": settings.temperature, "max_tokens": settings.max_tokens,
           "context_chars_budget": settings.context_chars, "context_window": settings.context_window,
           "chosen_k": chosen_k, "target_trials": len(questions) * len(conditions), "limit": args.limit}
    if partial.exists() and (not manifest.exists() or json.loads(manifest.read_text()) != run):
        command.error("Use another output directory for a different generation run.")
    write_json(manifest, run)
    recorded = read_trials(partial)
    provider.generate([{"role": "user", "content": 'Reply with {"answer":"Ready","abstain":false,"citations":[]}'}])
    for offset, question in enumerate(questions):
        order = conditions[offset % len(conditions):] + conditions[:offset % len(conditions)]
        for method, k in order:
            key = (question["id"], method, k)
            if key in recorded and (not args.retry_errors or not recorded[key]["error"]):
                continue
            row = {"id": question["id"], "question": question["question"], "expected_answer": question["expected_answer"],
                   "answerable": question["answerable"], "method": method, "k": k, "error": "",
                   "error_kind": "", "raw_output": ""}  # NEW: empty unless the trial fails
            try:
                reply = answer_question(index, question["question"], "dense" if method == "llm_only" else method, k,
                                        settings, provider, control=method == "llm_only", repository_name=benchmark["repository"])
                row.update(answer=reply.text, abstained=reply.abstained, elapsed_ms=reply.elapsed_ms,
                           reported_labels=len(reply.reported_labels), context_chars=reply.context_chars,
                           valid_labels=reply.valid_label_count,
                           citations="; ".join(f"{cite.path}:{cite.start_line}-{cite.end_line}" for cite in reply.citations),
                           context="\n\n".join(f"{h.chunk.path}:{h.chunk.start_line}-{h.chunk.end_line}\n{h.chunk.text}"
                                               for h in reply.included))
            except ProviderError as error:
                row.update(error=str(error),
                           error_kind=getattr(error, "kind", "provider"),  # NEW: why it failed
                           raw_output=getattr(error, "raw", ""),           # NEW: what the model actually said
                           answer="", abstained=None, elapsed_ms=None, reported_labels=0,
                           context_chars=0, valid_labels=0, citations="", context="")
            with partial.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            recorded[key] = row
        print(f"{offset + 1}/{len(questions)} questions", flush=True)

    publish_results(recorded, tables, figures, run)


def read_trials(path):
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as stream:
        trials = [json.loads(line) for line in stream if line.strip()]
    return {(row["id"], row["method"], row["k"]): row for row in trials}


def publish_results(recorded, tables, figures, run):
    if not recorded:
        raise ValueError("No generation trials to summarize.")
    frame = pd.DataFrame(recorded.values())
    frame.to_csv(tables / "generation_per_question.csv", index=False)
    summary = summarize(frame, run["chosen_k"])
    summary.to_csv(tables / "generation_summary.csv", index=False, float_format="%.6f")
    manual_template(frame, tables / "manual_review_template.csv", run["seed"])
    rag = summary[summary["method"] != "llm_only"]
    fig, axes = plt.subplots(1, 2, figsize=(9, 4), layout="constrained")
    for ax, metric, title in zip(axes, ("context_chars", "response_ms"),
                                 ("Mean evidence context (characters)", "Mean response time (ms)")):
        for method, group in rag.groupby("method"):
            ax.plot(group["k"], group[metric], marker="o", label=method.upper())
        ax.set(title=title, xlabel="Top-K", xticks=TOP_K)
        ax.grid(alpha=0.22)
    axes[0].legend()
    fig.savefig(figures / "generation_top_k.png", dpi=160)
    plt.close(fig)
    print(summary.to_string(index=False))
    print(f"{(frame['error'] != '').sum()} provider errors across {len(frame)} trials")
    # NEW: show how many failures of each type happened
    if "error_kind" in frame:
        kinds = frame.loc[frame["error"].fillna("") != "", "error_kind"].fillna("unknown").replace("", "unknown")
        if not kinds.empty:
            print("Failure types:", kinds.value_counts().to_dict())


if __name__ == "__main__":
    main()