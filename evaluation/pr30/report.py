"""Render PR30 results locally: python -m evaluation.pr30.report INPUT.json --output FILE.html."""

import argparse
import json
from collections import Counter
from html import escape
from pathlib import Path

MODES = {"diff": "Дифф", "static": "Статика", "graph_ai": "Граф + ИИ"}
GROUPS = {"breaking": "Несовместимое", "compatible": "Совместимое", "ambiguous": "Неоднозначное"}
STATUS = {
    "ready": "Готово",
    "partial": "Частично",
    "offline": "Офлайн",
    "insufficient": "Недостаточно данных",
    "unavailable": "Недоступно",
    "error": "Ошибка",
}
FAILURES = {"error", "unavailable"}

CSS = """
* { box-sizing:border-box }
body { margin:0; background:#f4f6fa; color:#18283f; font:1rem/1.55 system-ui,sans-serif;
       overflow-wrap:anywhere; font-variant-numeric:tabular-nums }
main { max-width:82rem; margin:auto; padding:clamp(1rem,4vw,3rem) }
header { border-top:4px solid #166659; padding-top:1rem }
h1,h2,h3,h4,p,dl,ul { margin:0 0 .6rem }
h1 { font-size:clamp(1.7rem,4vw,2.6rem); line-height:1.2; letter-spacing:-.035em }
h2 { margin-top:1.8rem; font-size:1.35rem }
small,dt,header p,.note,code { color:#495b73; font-size:.9rem }
.grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.85rem }
article,details { background:white; border:1px solid #d3dce6; border-radius:.8rem }
article,summary,pre { padding:1rem }
article { min-width:0 }
article span,summary span { background:#ecf1f7; padding:.15rem .5rem; border-radius:.4rem;
                             font-size:.88rem; font-weight:500 }
strong { font-size:1.65rem }
.ok,header b { color:#096558 }
.bad { color:#a03724 }
.extra { color:#5c429a }
dl { display:grid; grid-template-columns:1fr auto; gap:.15rem .6rem }
dd { margin:0; text-align:right }
details { margin:.7rem 0 }
summary { cursor:pointer; font-weight:700 }
summary:hover { color:#096558 }
summary:focus-visible { outline:3px solid #2256bd; outline-offset:2px; border-radius:.65rem }
details .grid { padding:0 .75rem .75rem }
details article { background:#f8fafc }
h4 { margin-top:1rem; border-top:1px solid #d3dce6; padding-top:.7rem }
ul { padding-left:1.2rem }
code { display:block }
pre { white-space:pre-wrap; margin:0 }
@media(max-width:58rem) {
  .grid { grid-template-columns:1fr }
  details .grid { padding:0 .4rem .4rem }
  article { padding:.8rem }
}
"""


def value(item):
    return "n/a" if item is None else escape(str(item))


def status(row):
    prediction = row.get("prediction")
    if row.get("error") or row.get("exception"):
        return "error"
    if row.get("status") == "unavailable":
        return "unavailable"
    if row.get("status") in ("exception", "failed", "failure", "error"):
        return "error"
    state = prediction.get("status") if isinstance(prediction, dict) else None
    return state if state in STATUS else "error"


def facts(items):
    return "<dl>" + "".join(
        f"<dt>{label}</dt><dd>{value(number)}</dd>" for label, number in items
    ) + "</dl>"


def heading(mode):
    return f'<h3>{MODES[mode]} <span>{mode}</span></h3>'


def overview(mode, rows):
    counts = Counter(status(row) for row in rows)
    failed = sum(counts[key] for key in FAILURES)
    abstained = sum(
        status(row) not in FAILURES and row["prediction"].get("abstain") is True
        for row in rows
    )
    return (
        f"<article>{heading(mode)}"
        f'<p><strong class="ok">{len(rows) - failed} / 30</strong> завершено</p>'
        + facts([
            ("Сбои", failed),
            ("Из них недоступно", counts["unavailable"]),
            ("Воздержались", abstained),
            ("Частично", counts["partial"]),
            ("Офлайн", counts["offline"]),
            ("Недостаточно данных", counts["insufficient"]),
        ])
        + "</article>"
    )


def targets(result, key):
    if key == "indirect":
        return {(service,) for service in result.get(key, [])}
    return {(item["method"], item["route"], item["service"]) for item in result.get(key, [])}


def comparison(expected, prediction, key, title):
    wanted, actual = targets(expected, key), targets(prediction, key)
    parts = [f"<h4>{title}</h4>"]
    for label, style, entries in (
        ("Совпали", "ok", wanted & actual),
        ("Пропущены", "bad", wanted - actual),
        ("Лишние", "extra", actual - wanted),
    ):
        if entries:
            parts.append(f'<b class="{style}">{label}</b><ul>')
            for entry in sorted(entries):
                parts.append("<li>" + " · ".join(map(value, entry)) + "</li>")
            parts.append("</ul>")
    if not wanted and not actual:
        parts.append("<p>Нет зависимостей</p>")
    return "".join(parts)


def citation(source):
    location = " · ".join(value(source.get(k)) for k in ("service", "side", "path"))
    line, end = source.get("line"), source.get("end")
    lines = value(line)
    if end is not None and end != line:
        lines += "–" + value(end)
    return f'<code>{location}:{lines} @ {value(source.get("commit"))}</code>'


def findings(items):
    parts = []
    for item in items:
        sources = "".join(citation(source) for source in item.get("sources", []))
        parts.append(
            f'<li><small>{value(item.get("section"))} · {value(item.get("origin"))}</small>'
            f'<p>{value(item.get("text"))}</p>{sources}</li>'
        )
    return "<h4>Выводы</h4><ul>" + "".join(parts) + "</ul>" if parts else ""


def decision(result):
    if result.get("abstain") is None:
        return "n/a"
    return "воздержание" if result["abstain"] else "ответ"


def detail(mode, row):
    title = heading(mode)
    if row is None:
        return title + "<p>Нет результата</p>"
    state = status(row)
    style = "bad" if state in FAILURES else "ok"
    timing = value(row.get("elapsed_ms"))
    result = f'{title}<p><b class="{style}">{STATUS[state]}</b> · {timing} мс</p>'
    if state in FAILURES:
        return result + "<p>Сбой · без сравнения</p>"
    prediction = row["prediction"]
    result += facts([
        ("Стоимость, USD", prediction.get("cost_usd")),
        ("Токены", prediction.get("tokens")),
        ("Вызовы модели", prediction.get("model_calls")),
        ("Ошибки ссылок", prediction.get("invalid_evidence")),
    ])
    expected = row.get("expected")
    result += f"<p>Прогноз: {decision(prediction)}</p>"
    if expected is not None:
        result += f"<p>Эталон: {decision(expected)}</p>"
        result += comparison(expected, prediction, "direct", "Прямые вызовы")
        result += comparison(expected, prediction, "indirect", "Косвенные зависимости")
    else:
        result += "<p>Нет эталона</p>"
    return result + findings(prediction.get("findings", []))


def render(data):
    cases = {}
    for row in data["rows"]:
        cases.setdefault(row["id"], {})[row["mode"]] = row
    cards = "".join(
        overview(mode, [rows[mode] for rows in cases.values() if mode in rows])
        for mode in MODES
    )
    tasks = []
    for case_id, rows in sorted(cases.items()):
        group = next(iter(rows.values())).get("group")
        columns = "".join(f"<article>{detail(mode, rows.get(mode))}</article>" for mode in MODES)
        tasks.append(
            f"<details><summary>{value(case_id)} · {value(GROUPS.get(group, group))}</summary>"
            f'<div class="grid">{columns}</div></details>'
        )
    summary = json.dumps(data.get("summary", {}), ensure_ascii=False, indent=2)
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>PR30 · Результаты оценки</title><style>{CSS}</style></head>
<body><main>
<header><b>CODE MINDAI / PR30</b><h1>Результаты оценки</h1>
<p>SHA-256 · {value(data.get('sha256'))}</p></header>
<h2>Режимы</h2>
<p class="note">Завершено — получен результат без сбоя, включая частичные и офлайн-ответы.
Воздержание учитывается отдельно от статуса.</p>
<div class="grid">{cards}</div>
<details><summary>Сводные метрики · JSON</summary><pre>{escape(summary)}</pre></details>
<h2>Сравнение по задачам · {len(tasks)} / 30</h2>
<p class="note">Прямые вызовы сравниваются по методу, маршруту и сервису.
Корректный адрес источника не подтверждает содержание вывода.</p>
{''.join(tasks) or '<p>Нет результатов</p>'}
</main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description="Офлайн-отчёт о результатах PR30")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    args.output.write_text(render(data), encoding="utf-8")


if __name__ == "__main__":
    main()
