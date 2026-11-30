"""Render the final Student 1 figures from checked-in result tables."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd

from evaluation.data import RESULTS, TOP_K

NAMES = {"tfidf": "TF-IDF", "bm25": "BM25", "dense": "Dense RAG", "hybrid": "Hybrid RAG", "llm_only": "LLM only"}
COLORS = {"tfidf": "#637085", "bm25": "#106e76", "dense": "#245aa7", "hybrid": "#a8422a", "llm_only": "#637085"}
MARKERS = {"tfidf": "s", "bm25": "^", "dense": "o", "hybrid": "D"}
METHODS = ("tfidf", "bm25", "dense", "hybrid")
RAG = ("dense", "hybrid")


def theme():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.labelcolor": "#253348",
                         "axes.titleweight": "semibold", "axes.spines.top": False, "axes.spines.right": False,
                         "text.color": "#253348", "axes.edgecolor": "#a8b4c0", "xtick.color": "#374960",
                         "ytick.color": "#374960", "grid.color": "#dce4ec", "axes.axisbelow": True,
                         "figure.facecolor": "white", "axes.facecolor": "white"})


def line(ax, table, field, methods, ylabel, *, as_percent=False):
    for method in methods:
        points = table[table["method"] == method].sort_values("k")
        name = NAMES[method].removesuffix(" RAG") if methods == METHODS else NAMES[method]
        ax.plot(points["k"], points[field], label=name, color=COLORS[method], marker=MARKERS[method],
                linewidth=2.1, markersize=5.5)
    ax.set(xlabel="Top-K chunks", ylabel=ylabel, xticks=TOP_K)
    ax.grid(axis="y", linewidth=0.8)
    if as_percent:
        ax.set_ylim(0, 1.05)
        ax.yaxis.set_major_formatter(PercentFormatter(1))


def save(fig, output, name, title, subtitle):
    fig.suptitle(title, fontsize=18, weight="bold", x=0.04, ha="left", va="top", y=0.97)
    fig.text(0.04, 0.97 - 0.37 / fig.get_figheight(), subtitle, fontsize=10, color="#526479", va="top")
    fig.savefig(output / name, dpi=240, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)


def retrieval_figure(retrieval, output):
    fig, axes = plt.subplots(2, 2, figsize=(10, 7))
    fig.subplots_adjust(left=0.10, right=0.98, top=0.76, bottom=0.10, wspace=0.34, hspace=0.46)
    for ax, (field, label) in zip(axes.flat, [
        ("hit_rate", "Hit Rate@K"), ("recall", "Evidence-span Recall@K"),
        ("mrr", "MRR@K"), ("latency_ms", "Mean query time (ms)"),
    ]):
        line(ax, retrieval, field, METHODS, label, as_percent=field in {"hit_rate", "recall"})
        if field == "mrr":
            ax.set_ylim(0, 1.05)
        elif field == "latency_ms":
            ax.set_ylim(bottom=0)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, ncols=4, loc="upper left", bbox_to_anchor=(0.031, 0.865), frameon=False)
    save(fig, output, "retrieval_comparison.png", "Dense retrieval has the highest recall at each cutoff",
         "30 held-out answerable questions · warm query timing, including query encoding")


def generation_figure(generation, k, output):
    order = ("llm_only", "dense", "hybrid")
    primary = generation[(generation["k"] == k) | (generation["method"] == "llm_only")].set_index("method").loc[list(order)]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.3))
    fig.subplots_adjust(left=0.18, right=0.97, top=0.73, bottom=0.18, wspace=0.42)
    labels = [NAMES[method] for method in order]
    for ax, field, xlabel, limit in zip(axes, ("correctness_mean", "completeness_mean"),
                                        ("Correctness score / 2", "Completeness score / 2"), (2.1, 2.1)):
        bars = ax.barh(labels, primary[field], height=0.55, color=[COLORS[method] for method in order])
        ax.bar_label(bars, labels=[f"{v:.2f}" for v in primary[field]], padding=5)
        ax.set(xlim=(0, limit), xlabel=xlabel)
        ax.invert_yaxis()
        ax.grid(axis="x", linewidth=0.8)
    save(fig, output, "generation_conditions.png", "RAG raises AI-reviewed answer scores",
         f"Qwen2.5-Coder 1.5B · K={k} for RAG · 30 answerable attempts per condition · parse failures score zero")


def reliability_figure(generation, output):
    labels = [f"{NAMES[row.method]} · K={row.k}" if row.k else NAMES[row.method] for row in generation.itertuples()]
    colors = [COLORS[method] for method in generation["method"]]
    fig, axes = plt.subplots(1, 2, figsize=(10, 5.7))
    fig.subplots_adjust(left=0.22, right=0.97, top=0.73, bottom=0.12, wspace=0.24)
    keys = ["Malformed JSON / 38", "Abstentions / 8"]
    for ax, label in zip(axes, keys):
        ax.set(xlabel=label)
        ax.grid(axis="x", linewidth=0.8)
    bars = axes[0].barh(labels, generation["malformed_json"], height=0.5, color=colors)
    axes[0].bar_label(bars, labels=[f"{n}/38" for n in generation["malformed_json"]], padding=4)
    axes[0].set_xlim(0, 11)
    y = np.arange(len(labels))
    axes[1].barh(y - 0.16, generation["system_abstentions_unanswerable"], height=0.30,
                 color="#265b87", label="System flag")
    axes[1].barh(y + 0.16, generation["clear_abstentions_unanswerable"], height=0.30,
                 color="#9b6045", label="Clear wording")
    axes[1].set(xlim=(0, 8), yticks=y, yticklabels=[])
    for ax in axes:
        ax.set_ylim(-0.6, len(labels) - 0.4)
        ax.invert_yaxis()
    handles, names = axes[1].get_legend_handles_labels()
    fig.legend(handles, names, frameon=False, ncols=2, loc="upper right", bbox_to_anchor=(0.99, 0.84))
    save(fig, output, "generation_failure_abstention.png", "Parsing and abstention are distinct failure modes",
         "38 attempts per condition · eight unanswerable questions · wording from the AI-assisted rubric")


def sensitivity_figure(retrieval, generation, output):
    fig, axes = plt.subplots(2, 2, figsize=(10, 7))
    fig.subplots_adjust(left=0.13, right=0.98, top=0.76, bottom=0.11, wspace=0.37, hspace=0.49)
    for ax, frame, column, label in [
        (axes[0, 0], retrieval, "recall", "Evidence-span Recall@K"),
        (axes[0, 1], generation, "correctness_mean", "Correctness score / 2"),
        (axes[1, 0], generation, "mean_context_chars_parsed", "Mean evidence characters"),
        (axes[1, 1], generation.assign(mean_response_s=generation["mean_response_ms_parsed"] / 1000),
         "mean_response_s", "Mean response time (s)"),
    ]:
        line(ax, frame, column, RAG, label, as_percent=column == "recall")
        if column == "correctness_mean":
            ax.set_ylim(0, 2.05)
        elif column != "recall":
            ax.set_ylim(bottom=0)
    handles, labels = axes[0, 1].get_legend_handles_labels()
    fig.legend(handles, labels, ncols=2, loc="upper left", bbox_to_anchor=(0.031, 0.865), frameon=False)
    save(fig, output, "generation_top_k.png", "More retrieved evidence did not raise answer scores",
         "Held-out data · context size and latency use parsed outputs · correctness includes failed attempts")


def main():
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("--results", type=Path, default=RESULTS)
    args = command.parse_args()
    tables, output = args.results / "tables", args.results / "figures"
    output.mkdir(parents=True, exist_ok=True)
    retrieval = pd.read_csv(tables / "retrieval_summary.csv").query("split == 'test'")
    generation = pd.read_csv(tables / "generation_ai_assisted_summary.csv")
    selected = pd.read_json(tables / "selected_config.json", typ="series")
    theme()
    retrieval_figure(retrieval, output)
    generation_figure(generation, int(selected["top_k"]), output)
    reliability_figure(generation, output)
    sensitivity_figure(retrieval, generation, output)
    print(f"Wrote four figures to {output}")


if __name__ == "__main__":
    main()
