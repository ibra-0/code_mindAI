"""Build reproducible Shop comparisons without changing the demo on disk."""
from dataclasses import replace
from difflib import SequenceMatcher

from src.architecture.impact import compare
from src.ingestion.repository_loader import load_repository
from src.settings import ROOT

SHOP = ("orders", "payments", "inventory", "accounts")
USERS = '@router.get("/users/{user_id}")'
MEMBERS = '@router.get("/members/{user_id}")'
# Edits are scoped to a single occurrence in one bundled source file.
EDITS = {
    "rename": ("accounts", "app/routes.py", USERS, MEMBERS),
    "alias": ("accounts", "app/routes.py", USERS, USERS + "\n" + MEMBERS),
    "prefix": ("accounts", "app/main.py", 'prefix="/v1"', 'prefix="/v2"'),
    "unknown": ("payments", "app/routes.py", "http://accounts:", "http://directory:"),
    "shift": ("accounts", "app/routes.py", USERS, "\n\n" + USERS),
    "baseline": None,
}


def shop_report(scenario: str):
    before = {name: load_repository(str(ROOT / "examples/shop" / name), expanded=True)
              for name in SHOP}
    after = before.copy()
    diff = None
    if edit := EDITS[scenario]:
        service, path, old, new = edit
        snapshot = before[service]
        source = next((file for file in snapshot.files if file.path == path), None)
        if source is None or source.text.count(old) != 1:
            raise ValueError("This Shop example has changed. Check the demo source files.")
        updated = replace(source, text=source.text.replace(old, new))
        after[service] = replace(snapshot,
                                 files=tuple(updated if f == source else f for f in snapshot.files),
                                 source_bytes=snapshot.source_bytes + len(new) - len(old))
        lines = SequenceMatcher(None, source.text.splitlines(), updated.text.splitlines())
        diff = {"service": service, "path": path,
                "changes": [dict(before=[i + 1, j], after=[k + 1, l])
                            for tag, i, j, k, l in lines.get_opcodes() if tag != "equal"]}
    report = compare(before, after)
    # Only the tiny bundled example is returned inline, never a user repository.
    for key, snapshots in (("before", before), ("after", after)):
        report[key]["files"] = {name: {f.path: f.text for f in snapshot.files}
                                for name, snapshot in snapshots.items()}
    return dict(report, scenario=scenario, diff=diff)
