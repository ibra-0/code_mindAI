"""Print-sized comparison of reply rates and support, split by test repository."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

RESULTS = Path(__file__).resolve().parents[1] / "results"


def main():
    with (RESULTS / "paired_rag/summary.csv").open() as stream:
        data = {(r["repo"], r["policy"]): r for r in csv.DictReader(stream)}
    repos = ("realworld", "flask", "requests", "click", "starlette")
    fig, axes = plt.subplots(1, 2, figsize=(6.7, 2.18), sharey=True)
    fig.subplots_adjust(left=.128, right=.965, wspace=.14, bottom=.275, top=.84)
    styles = [("rag", "o", "#455a70", "Dense RAG"), ("strict", "D", "#4936b9", "Both checks")]
    for ax, metric, title in zip(axes, ("reply", "risk"),
                                 ("Replies per 100 questions", "Unsupported per 100 replies")):
        ax.set(xlim=(-2, 102), xticks=[0, 25, 50, 75, 100], ylim=(4.5, -.5))
        ax.set_yticks(range(5), ["RealWorld", "Flask", "Requests", "Click", "Starlette"])
        ax.set_title(title, weight="bold", pad=5, fontsize=9)
        ax.tick_params(length=0, labelsize=8)
        ax.grid(axis="x", color="#dce2ec", lw=.55)
        ax.spines[:].set_visible(False)
        for i, name in enumerate(repos):
            values = []
            for key, marker, color, _ in styles:
                r = data[name, key]
                value = (int(r["shown"])/int(r["n"]) if metric == "reply" else int(r["unsupported"])/int(r["shown"]))
                values.append(100*value)
                ax.scatter(values[-1], i, marker=marker, color=color, s=22, zorder=3)
            ax.plot(values, [i, i], lw=1.5, color="#9ba6b5")
    fig.legend(handles=[Line2D([], [], linestyle="", marker=m, color=c, label=l, markersize=5)
                        for _, m, c, l in styles], loc="lower center", frameon=False, ncol=2, fontsize=8)
    fig.savefig(RESULTS / "figures/policy_by_repo.png", dpi=335)
    plt.close(fig)


if __name__ == "__main__":
    main()
