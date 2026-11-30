from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter
import pandas as pd

from evaluation.data import TOP_K, load_experiment, metadata, parser, write_json
from evaluation.metrics import retrieval_metrics


def run_retrieval(benchmark, index, split):
    methods = list(index.methods)
    questions = [q for q in benchmark["questions"] if q["split"] == split and q["answerable"]]
    for method in methods:
        index.methods[method].search("warmup repository query", 3)
    rows = []
    for i, question in enumerate(questions):
        # Rotate method order to limit fixed-order latency effects.
        offset = i % len(methods)
        for method in methods[offset:] + methods[:offset]:
            for k in TOP_K:
                start = perf_counter()
                hits = index.methods[method].search(question["question"], k)
                elapsed = (perf_counter() - start) * 1000
                rows.append({"split": split, "id": question["id"], "category": question["category"],
                             "method": method, "k": k, "latency_ms": elapsed,
                             **retrieval_metrics(hits, question["sources"])})
    return pd.DataFrame(rows)


def summarize(data):
    return data.groupby(["split", "method", "k"], as_index=False).agg(
        n=("id", "count"), hit_rate=("hit_rate", "mean"), recall=("recall", "mean"),
        mrr=("mrr", "mean"), latency_ms=("latency_ms", "mean"), median_ms=("latency_ms", "median"),
    )


def plot_summary(final, path):
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), layout="constrained")
    for ax, (metric, label) in zip(axes.flat, [
        ("hit_rate", "Hit rate"), ("recall", "Evidence-span recall"),
        ("mrr", "Mean reciprocal rank"), ("latency_ms", "Mean query latency (ms)"),
    ]):
        for method, group in final.groupby("method"):
            ax.plot(group["k"], group[metric], marker="o", label="TF-IDF" if method == "tfidf" else method.upper())
        ax.set(title=label, xlabel="Top-K", xticks=TOP_K)
        ax.grid(alpha=0.22)
        if metric != "latency_ms":
            ax.set_ylim(0, 1.04)
        else:
            ax.set_yscale("log")
            ax.yaxis.set_major_locator(FixedLocator([0.2, 0.5, 1, 2, 5]))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
    axes[0, 0].legend()
    count = final["n"].iloc[0]
    fig.suptitle(f"Code MindAI • Held-out retrieval • {count} answerable questions", fontsize=15)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    args = parser("Compare the four retrieval methods on the pinned benchmark.").parse_args()
    benchmark, settings, index = load_experiment(args.source)
    tables, figures = args.output / "tables", args.output / "figures"
    tables.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)

    dev = run_retrieval(benchmark, index, "dev")
    summary = summarize(dev)
    # Choose the smallest shared K within five percentage points of best development mean recall.
    development = summary[summary["method"].isin(["dense", "hybrid"])].groupby("k")["recall"].mean()
    k = int(development[development >= development.max() - 0.05 - 1e-12].index.min())
    write_json(tables / "selected_config.json", {**metadata(benchmark, settings, index), "top_k": k,
               "selection": "Smallest K within 0.05 of highest development mean dense and hybrid recall",
               "development_mean_recall": development.to_dict()})
    data = pd.concat([dev, run_retrieval(benchmark, index, "test")], ignore_index=True)
    aggregate = summarize(data)
    data.to_csv(tables / "retrieval_per_question.csv", index=False, float_format="%.6f")
    aggregate.to_csv(tables / "retrieval_summary.csv", index=False, float_format="%.6f")
    final = aggregate[aggregate["split"] == "test"]
    plot_summary(final, figures / "retrieval_comparison.png")
    print(f"Selected K={k} on development questions.\n{final.to_string(index=False)}")


if __name__ == "__main__":
    main()
