"""Plot answer coverage and the proportion of shown replies with unsupported claims."""
import csv

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Patch

from evaluation.generate_paired import RUN


def main():
    with (RUN / "summary.csv").open() as f:
        rows = {r["policy"]: r for r in csv.DictReader(f) if r["repo"] == "all"}
    names = {"rag": "Dense RAG", "answerable_only": "Answerability only",
             "covered_only": "Coverage only", "strict": "Both checks"}
    keys = ["supported", "unsupported", "unsure", "abstain", "error", "blocked"]
    colors = ["#13796f", "#bc4231", "#ebbd66", "#71829b", "#4d3c70", "#dde4ee"]
    labels = ["Supported", "Unsupported", "Unclear", "Abstention", "Truncated", "Filtered"]
    ink = "#172c46"
    fig = plt.figure(figsize=(13, 6))
    fig.text(.04, .898, "Fewer unsupported replies, fewer answers overall", size=22, weight="bold", color=ink)
    fig.text(.04, .83, "200 questions across five repositories   /   Qwen2.5-Coder 1.5B   /   Dense top five",
             size=13, color="#52647d")
    ax = fig.add_axes([.2, .21, .57, .46])
    ax.set(xlim=(0, 200), ylim=(-.5, 3.5))
    ax.set_axis_off()
    fig.legend(handles=[Patch(color=c, label=l) for c, l in zip(colors, labels)], ncol=6, loc="upper left",
               bbox_to_anchor=(.031, .79), frameon=False, fontsize=11, handlelength=1)
    for x, title in [(209, "Shown"), (245, "Flagged")]:
        ax.text(x, 3.48, title, ha="center", color="#536479", fontsize=11)
    for i, (key, name) in enumerate(names.items()):
        y = 3-i
        row = rows[key]
        ax.text(-5, y, name, va="center", ha="right", size=12, color=ink, weight="bold" if i in (0, 3) else "normal")
        left = 0
        for col, color in zip(keys, colors):
            count = int(row[col])
            if count:
                ax.barh(y, count, height=.59, left=left, color=color, edgecolor="white")
                if count >= 6:
                    ax.text(left+count/2, y, str(count), ha="center", va="center", fontsize=10,
                            color=ink if col in ("blocked", "unsure") else "white", weight="bold")
            left += count
        ax.text(209, y, row["shown"], va="center", ha="center", color=ink, size=13)
        ax.text(245, y, f'{float(row["unsupported_per_shown"]):.1%}', va="center", ha="center",
                color="#ac3828", size=13, weight="bold")
    fig.text(.04, .12, "Flagged = shown replies with at least one material claim unsupported by the supplied code, divided by all shown replies.",
             color=ink, size=11)
    fig.text(.04, .067, "AI-assisted review. Each policy reuses the same generated answer and the classifier predictions held out by repository.",
             color="#52647d", size=10)
    fig.savefig(RUN / "comparison.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    main()
