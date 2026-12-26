from fastapi.testclient import TestClient

from src.api.main import create_app
from src.settings import Settings


def test_shop_reviews_are_isolated_and_citations_resolve():
    with TestClient(create_app(Settings(dense_enabled=False))) as client:
        url = "/architecture/impact/shop/"
        for edit, matched, unresolved in [
            ("rename", 3, 1), ("alias", 4, 0), ("prefix", 2, 2),
            ("unknown", 3, 1), ("shift", 4, 0), ("baseline", 4, 0),
        ]:
            response = client.get(url + edit)
            assert response.status_code == 200
            data = response.json()
            before, after = data["before"], data["after"]
            assert before["matched"] == 4
            assert (after["matched"], after["unresolved"]) == (matched, unresolved)
            assert bool(data["warnings"]) == (edit == "unknown")
            for version in (before, after):
                for route in version["routes"]:
                    code = version["files"][route["service"]][route["path"]].splitlines()
                    assert "@router." in code[route["line"] - 1]
            if edit == "baseline":
                assert before == after and data["diff"] is None
            else:
                diff = data["diff"]
                for version in ("before", "after"):
                    lines = data[version]["files"][diff["service"]][diff["path"]].splitlines()
                    for change in reversed(diff["changes"]):
                        first, last = change[version]
                        del lines[first - 1:last]
                    if version == "before":
                        unchanged = lines
                    else:
                        assert lines == unchanged
            if edit == "rename":
                call = data["removed"][0]["callers"][0]
                source = after["files"][call["service"]][call["path"]].splitlines()
                assert "/v1/users/" in "".join(source[call["line"] - 1:call["end"]])
        assert client.get(url + "arbitrary").status_code == 404
