import json
import subprocess
import sys
import unittest
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.pr30.report import render


def row(mode="diff", status="ready", case="R01"):
    call = {"method": "GET", "route": "/tiles/{key}", "service": "canvas"}
    return {
        "id": case, "group": "breaking", "mode": mode, "elapsed_ms": 12.5,
        "expected": {
            "direct": [dict(call, route_path="tiles.py", route_line=2,
                            caller_path="canvas.py", caller_line=9)],
            "indirect": ["gallery"], "abstain": False,
        },
        "prediction": {
            "direct": [call], "indirect": ["gallery"], "abstain": False,
            "status": status, "invalid_evidence": 0, "model_calls": 0,
            "tokens": None, "cost_usd": None, "findings": [],
        },
    }


class ReportTests(unittest.TestCase):
    def test_cli_empty_run(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input.json"
            output = Path(folder) / "result.html"
            source.write_text('{"sha256":"abc","rows":[],"summary":{}}', encoding="utf-8")
            subprocess.run(
                [sys.executable, "-S", "-m", "evaluation.pr30.report", str(source),
                 "--output", str(output)],
                check=True,
            )
            page = output.read_text(encoding="utf-8")
        self.assertIn("Нет результатов", page)
        self.assertEqual(page.count("0 / 30</strong>"), 3)
        self.assertIn("SHA-256 · abc", page)

    def test_partial_run(self):
        rows = [row("graph_ai", "partial"), row("diff", "offline")]
        page = render({"rows": rows})
        self.assertEqual(page.count("<summary>R01"), 1)
        self.assertLess(page.index("Офлайн</b>"), page.index("Нет результата"))
        self.assertLess(page.index("Нет результата"), page.index("Частично</b>"))
        self.assertIn("Частично</dt><dd>1", page)
        self.assertIn("Офлайн</dt><dd>1", page)
        self.assertIn("Стоимость, USD</dt><dd>n/a", page)
        self.assertIn("12.5 мс", page)
        self.assertIn("summary:focus-visible", page)
        self.assertNotIn("<details open", page)

    def test_failures_do_not_abstain_or_score(self):
        rows = [row(status=status, case=f"R0{i}") for i, status in enumerate(
            ["unavailable", "insufficient", "exception", "ready", "ready"], 1
        )]
        for item in rows:
            item["prediction"]["abstain"] = True
        rows[3].pop("prediction")
        rows[4]["error"] = "private traceback"
        page = render({"rows": rows})
        self.assertNotIn("private traceback", page)
        self.assertIn("Сбои</dt><dd>4", page)
        self.assertIn("Из них недоступно</dt><dd>1", page)
        self.assertIn("Воздержались</dt><dd>1", page)
        self.assertIn("1 / 30</strong>", page)
        self.assertEqual(page.count("<h4>Прямые вызовы"), 1)
        self.assertEqual(page.count("Сбой · без сравнения"), 4)

    def test_exact_sets(self):
        item = row()
        prediction = item["prediction"]
        call = prediction["direct"][0]
        prediction["direct"] += [call, dict(call, method="POST"), dict(call, route="/tiles")]
        item["expected"]["direct"].append(dict(call, service="studio"))
        prediction["indirect"] = ["feed", "feed"]
        page = render({"rows": [item]})
        self.assertEqual(page.count("GET · /tiles/{key} · canvas"), 1)
        self.assertIn("Совпали</b><ul><li>GET · /tiles/{key} · canvas", page)
        self.assertIn("Пропущены</b><ul><li>GET · /tiles/{key} · studio", page)
        self.assertIn("Лишние</b><ul><li>GET · /tiles · canvas</li><li>POST", page)
        self.assertIn("Пропущены</b><ul><li>gallery", page)
        self.assertIn("Лишние</b><ul><li>feed", page)
        self.assertEqual(page.count("<li>feed"), 1)

    def test_untrusted_text_and_nested_metrics(self):
        attack = """</pre><script>alert("'&")</script><img src=x>"""
        item = row(case=attack)
        item.update(group=attack, input={"before": "private code"})
        prediction = item["prediction"]
        prediction["direct"][0]["route"] = attack
        prediction["indirect"] = [attack]
        prediction["findings"] = [{
            "text": attack, "origin": attack, "section": attack,
            "sources": [{"service": "canvas", "side": "after", "path": attack,
                         "line": 4, "end": 7, "commit": attack, "code": "private code"}],
        }]
        summary = {"diff": {attack: [None, {"metric": attack}]}}
        page = render({"sha256": attack, "rows": [item], "summary": summary})
        self.assertIn(escape(json.dumps(summary, ensure_ascii=False, indent=2)), page)
        self.assertIn(f"canvas · after · {escape(attack)}:4–7 @ {escape(attack)}", page)
        self.assertGreaterEqual(page.count(escape(attack)), 10)
        for snippet in ("<script", "<img", "<link", "private code", "https://", "http://"):
            self.assertNotIn(snippet, page)
