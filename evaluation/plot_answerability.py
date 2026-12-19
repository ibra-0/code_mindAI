"""Render the saved out-of-repository comparisons for the defense."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import pandas as pd

from evaluation.answerability_features import OUT

LABELS = {
    "always_yes": "Always yes", "bm25_top": "BM25 threshold", "dense_top": "Dense threshold",
    "question_only": "Question only", "question_and_search": "Question + search",
    "forest": "Random forest", "logistic": "Logistic regression"
}


def main():
    df = pd.read_csv(OUT / "summary.csv")
    ink, quiet = "#132940", "#50667B"
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 6.6), sharey=True)
    fig.subplots_adjust(left=.205, right=.977, top=.72, bottom=.18, wspace=.12)
    fig.text(.033, .895, "Can the system tell when it has evidence?", fontsize=23, weight="bold", color=ink)
    fig.text(.034, .83, "Balanced accuracy   /   200 questions   /   Each prediction holds out the entire target repository",
             fontsize=13, color=quiet)
    for ax, target, title, color in zip(axes, ["answerable", "covered"],
                                       ["Answer in repository", "All spans hit in top five"],
                                       ["#2862B4", "#007869"]):
        series = df[df.target == target].set_index("model").loc[list(LABELS), "balanced_accuracy"]
        ax.set_title(title, color=ink, size=15, weight="bold", pad=14, loc="left")
        ax.set_xlim(.45, .89)
        ax.set_xticks([.5, .6, .7, .8])
        ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.set_yticks(range(len(LABELS)), LABELS.values())
        ax.tick_params(axis="both", length=0, pad=8, labelsize=12, colors=quiet)
        ax.spines[:].set_visible(False)
        ax.grid(axis="x", color="#DAE2EB", linewidth=1, zorder=0)
        for i, value in enumerate(series):
            best = value == series.max()
            ax.plot([.5, value], [i, i], color=color, alpha=1 if best else .24, lw=4, solid_capstyle="round")
            ax.scatter(value, i, color=color, s=110 if best else 55, zorder=3)
            ax.text(value+.016, i, f"{value:.1%}", va="center", fontsize=12,
                    weight="bold" if best else "normal", color=color if best else ink)
    axes[0].set_ylim(len(LABELS)-.5, -.5)
    fig.text(.034, .055, "A hit requires at least one overlapping line per annotated span. Neither target measures generated answer quality.",
             color=quiet, fontsize=11)
    fig.savefig(OUT / "comparison.png", dpi=155)
    plt.close(fig)


if __name__ == "__main__":
    main()
