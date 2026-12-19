"""Render the chunking comparison from the stored retrieval experiment."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from evaluation.data import RESULTS


def main():
    data = json.loads((RESULTS / "tables" / "chunk_ablation.json").read_text())
    groups = [data["variants"][name]["summary"] for name in ("fixed", "symbols")]
    colors = ["#52687e", "#493cc2"]
    fig, ax = plt.subplots(figsize=(6.9, 2.65), layout="constrained")
    for i, (series, color, name) in enumerate(zip(groups, colors, ["Fixed windows", "AST + names"])):
        vals = [series["recall"], series["capped_recall"]]
        bars = ax.bar([x + (i - .5) * .34 for x in (0, 1)], vals, width=.31, color=color, label=name)
        ax.bar_label(bars, labels=[f"{v:.1%}" for v in vals], padding=2, fontsize=11, color=color)
    ax.set(ylim=(0, 1.09), yticks=[0, .25, .5, .75, 1], xticks=[0, 1],
           xticklabels=[f"Top {data['k']} chunks", f"{data['source_char_cap']:,} source characters"],
           ylabel="Mean span recall")
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#d8dfe7", lw=.6)
    ax.spines[["left", "top", "right"]].set_visible(False)
    ax.tick_params(length=0, pad=5)
    ax.legend(loc="lower center", bbox_to_anchor=(.5, 1), ncol=2, frameon=False)
    path = RESULTS / "figures"
    path.mkdir(parents=True, exist_ok=True)
    fig.savefig(path / "chunk_ablation.png", dpi=300)
    plt.close(fig)


if __name__ == "__main__":
    main()
