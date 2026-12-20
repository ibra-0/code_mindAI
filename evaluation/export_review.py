"""Export the blind review as one HTML file that opens without a server."""

import argparse
from html import escape
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results/paired_rag"
TEMPLATE = ROOT / "app/review.html"
DEFAULT_OUTPUT = ROOT / "output/review/Code_MindAI_Review.html"


def review_items():
    """Match the live review API's records using only the archived run and excerpts."""
    excerpts = json.loads((DATA / "excerpts.json").read_text(encoding="utf-8"))
    items = []
    with (DATA / "trials.jsonl").open(encoding="utf-8") as trials:
        for line in trials:
            if not line.endswith("\n"):
                continue
            trial = json.loads(line)
            if trial["status"] != "shown":
                continue
            source = excerpts[trial["id"]]
            chunks = {
                (chunk["path"], chunk["start_line"], chunk["end_line"]): chunk
                for chunk in source["evidence"]
            }
            evidence = []
            for index, span in enumerate(trial["included"], start=1):
                label = f"S{index}"
                evidence.append(dict(chunks[tuple(span)], label=label, cited=label in trial["citations"]))
            item = {key: source[key] for key in ("id", "repo", "question", "expected_answer", "gold")}
            items.append(dict(item, answer=trial["answer"], evidence=evidence))
    return items


def offline_page(items):
    page = TEMPLATE.read_text(encoding="utf-8")
    # Eliminate the HTML syntax that could terminate the inert script element.
    payload = json.dumps(items, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    data_element = f'<script id="review-data" type="application/json">{payload}</script>'
    licenses = "\n".join(
        f'<details><summary>{escape(path.stem)}</summary>'
        f'<pre style="white-space:pre-wrap;padding:12px">{escape(path.read_text(encoding="utf-8"))}</pre></details>'
        for path in sorted((DATA / "licenses").glob("*.txt"))
    )
    page = page.replace(
        "</main>\n<script>",
        '<details class="reference"><summary>Лицензии исходного кода</summary>\n'
        f"{licenses}\n</details>\n</main>\n{data_element}\n<script>",
        1,
    )
    page = page.replace('      <button id="refresh" type="button">Обновить список</button>\n', "", 1)
    page = page.replace(
        '</p>\n    <div class="progress">',
        '</p>\n    <p>Скачай оценки в JSON перед тем, как закрыть файл.</p>\n    <div class="progress">',
        1,
    )
    page = page.replace("new URL(span.url, location.origin)", "new URL(span.url, location.href)", 1)
    page = page.replace(
        '  if (updateHash) history.replaceState(null, "", "#" + encodeURIComponent(item.id));',
        """  if (updateHash) {
    const hash = "#" + encodeURIComponent(item.id);
    try {
      history.replaceState(null, "", hash);
    } catch {
      if (location.hash !== hash) location.hash = hash;
    }
  }""",
        1,
    )
    # The live page reloads from FastAPI. The exported page starts with its embedded snapshot.
    start = page.index("async function refreshItems() {")
    end = page.index('byId("prev").addEventListener', start)
    page = page[:start] + page[end:]
    page = page.replace(
        "refreshItems();\n</script>",
        """items = JSON.parse(byId("review-data").textContent);
const initialItem = items.findIndex((item) => item.id === selectedId());
render(initialItem < 0 ? Math.max(0, pendingIndex(-1)) : initialItem);
updateProgress();
</script>""",
        1,
    )
    if 'id="review-data"' not in page or "refreshItems()" in page or 'fetch("/review/items"' in page:
        raise ValueError("Update the exporter to match app/review.html.")
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    items = review_items()
    if not items:
        parser.error("No displayed responses are available to export.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(offline_page(items), encoding="utf-8")
    print(f"Exported {len(items)} responses to {args.output}")


if __name__ == "__main__":
    main()
