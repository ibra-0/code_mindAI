from dataclasses import replace
from pathlib import Path

import pytest

from src.architecture.impact import compare
from src.models import Snapshot, SourceFile


@pytest.fixture
def shop():
    root = Path(__file__).resolve().parents[1] / "examples" / "shop"
    services = {}
    for service in ("orders", "payments", "inventory", "accounts"):
        base = root / service
        files = tuple(SourceFile(path.relative_to(base).as_posix(), path.read_text())
                      for path in sorted(base.rglob("*.py")))
        services[service] = Snapshot(service, None, files, sum(len(f.text) for f in files), 0)
    return services


def edit(shop, service, path, update):
    snapshot = shop[service]
    files = tuple(replace(file, text=update(file.text)) if file.path == path else file
                  for file in snapshot.files)
    assert files != snapshot.files
    return {**shop, service: replace(snapshot, files=files)}


def rename_users(shop):
    return edit(shop, "accounts", "app/routes.py",
                lambda source: source.replace("/users/", "/members/"))


def test_rename_finds_consumers_and_pins_calls_to_current_lines(shop):
    after = edit(rename_users(shop), "payments", "app/routes.py", lambda source: "\n\n" + source)
    report = compare(shop, after)
    assert report["before"]["matched"] == 4
    assert report["after"]["matched"] == 3
    assert report["after"]["unresolved"] == 1
    [removed] = report["removed"]
    [added] = report["added"]
    assert removed["route"] == "/v1/users/{user_id}"
    assert added["route"] == "/v1/members/{user_id}"
    assert [(site["service"], site["target"], site["depth"], site["line"])
            for site in removed["callers"]] == [
        ("payments", "accounts", 1, 14),
        ("orders", "payments", 2, 10),
    ]
    [unmatched] = [site for site in report["after"]["calls"] if site["target"] is None]
    assert unmatched["function"] == "create_charge"
    assert unmatched["line"] == removed["callers"][0]["line"]


@pytest.mark.parametrize("change", ["identical", "alias", "shift", "param_name", "prefix"])
def test_route_contract_controls(shop, change):
    after = shop
    if change == "alias":
        after = edit(shop, "accounts", "app/routes.py", lambda s: s.replace(
            '@router.get("/users/{user_id}")',
            '@router.get("/members/{user_id}")\n@router.get("/users/{user_id}")',
        ))
    elif change == "shift":
        after = edit(shop, "accounts", "app/routes.py", lambda s: "\n\n" + s)
    elif change == "param_name":
        after = edit(shop, "accounts", "app/routes.py", lambda s: s.replace("user_id", "member_id"))
    elif change == "prefix":
        after = edit(shop, "accounts", "app/main.py", lambda s: s.replace('"/v1"', '"/v2"'))

    report = compare(shop, after)
    assert report["after"]["matched"] == (2 if change == "prefix" else 4)
    assert len(report["removed"]) == (2 if change == "prefix" else 0)
    assert len(report["added"]) == {"alias": 1, "prefix": 2}.get(change, 0)
    if change == "prefix":
        assert {route["route"]: [(site["service"], site["depth"]) for site in route["callers"]]
                for route in report["removed"]} == {
            "/v1/users/{user_id}": [("payments", 1), ("orders", 2)],
            "/v1/limits/{user_id}": [("inventory", 1), ("orders", 2)],
        }


def test_migrated_consumer_is_not_reported(shop):
    after = edit(rename_users(shop), "payments", "app/routes.py", lambda s: s.replace("/users/", "/members/"))
    report = compare(shop, after)
    assert report["after"]["matched"] == 4
    assert report["removed"][0]["callers"] == []


def test_upstream_consumer_that_no_longer_calls_is_not_reported(shop):
    after = edit(rename_users(shop), "orders", "app/routes.py",
                 lambda s: s.replace("payments:8000", "unknown:8000"))
    report = compare(shop, after)
    assert [site["service"] for site in report["removed"][0]["callers"]] == ["payments"]
    assert any("Unknown or dynamic host" in warning for warning in report["warnings"])


def test_impact_traces_through_a_local_helper(shop):
    def use_helper(source):
        return source.replace(
            "async def create_charge(charge: Charge):\n",
            "async def create_charge(charge: Charge):\n    return await lookup(charge)\n\n"
            "async def lookup(charge: Charge):\n",
        )

    before = edit(shop, "payments", "app/routes.py", use_helper)
    report = compare(before, rename_users(before))
    assert [(site["kind"], site["service"], site["function"], site["depth"])
            for site in report["removed"][0]["callers"]] == [
        ("http", "payments", "lookup", 1),
        ("call", "payments", "create_charge", 2),
        ("http", "orders", "place_order", 3),
    ]


def test_unknown_host_and_preexisting_missing_route_are_not_attributed(shop):
    before = edit(shop, "payments", "app/routes.py",
                  lambda s: s.replace("accounts:8000", "unknown:8000"))
    before = edit(before, "inventory", "app/routes.py",
                  lambda s: s.replace("/limits/", "/unknown/"))
    report = compare(before, rename_users(before))
    assert report["before"]["unresolved"] == report["after"]["unresolved"] == 2
    assert report["removed"][0]["callers"] == []
    assert any("Unknown or dynamic host" in warning for warning in report["warnings"])
