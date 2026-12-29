import json
from unittest.mock import Mock

import pytest

from evaluation.pr30.modes import predict
from src.generation.llm_provider import ModelReply, ProviderError
from src.generation.pr_agent import QUESTIONS


APP = "from fastapi import FastAPI\napp = FastAPI()\n"
OLD = APP + '@app.get("/ore/{kind}")\ndef fetch(kind): return kind\n'
CLAIM = dict(method="GET", route="/ore/{kind}", service="kiln")


def consumer(path):
    return APP + f'''import requests
@app.post("/{path}")
def fire():
    return requests.get("http://mine/ore/tin")
'''


def sample():
    return dict(host="mine", before={"api.py": OLD, "other.py": "unchanged = 123"},
                after={"api.py": APP, "other.py": "unchanged = 123"},
                peers={"kiln": {"api.py": consumer("bake")},
                       "shop": {"buy.py": 'import requests\nrequests.post("http://kiln/bake")'}})


def fake(answer, abstain=False, citations=()):
    provider = Mock()
    provider.generate.return_value = ModelReply(answer, abstain, citations)
    return provider


def test_static_reports_both_direct_callers_and_their_upstream():
    data = sample()
    data["peers"]["smelter"] = {"x.py": consumer("melt")}
    data["peers"]["warehouse"] = {"y.py": 'import requests\nrequests.post("http://smelter/melt")'}
    provider = Mock()
    result = predict(data, "static", provider)
    provider.generate.assert_not_called()
    assert result["status"] == "offline" and result["model_calls"] == 0
    assert result["direct"] == [CLAIM, dict(CLAIM, service="smelter")]
    assert result["indirect"] == ["shop", "warehouse"]
    assert not result["abstain"] and not result["invalid_evidence"]
    risk, second = [f for f in result["findings"] if f["section"] == "risks"]
    assert second["sources"][1]["service"] == "smelter"
    old, peer = risk["sources"]
    assert (old["side"], old["service"], old["line"]) == ("before", "mine", 3)
    assert (peer["side"], peer["service"], peer["line"]) == ("after", "kiln", 6)
    assert old["commit"] != peer["commit"]
    assert "requests.get" not in json.dumps(result)
    assert predict(data, "static", None) == result
    data["before"]["api.py"] += "# edited"
    updated = predict(data, "static", None)
    assert updated["findings"][0]["sources"][0]["commit"] != old["commit"]


def test_no_findings_is_not_uncertainty():
    data = sample()
    data["after"] = data["before"]
    result = predict(data, "static", None)
    assert not result["abstain"] and not result["direct"]
    data["before"] = {"api.py": OLD.replace(
        '"/ore/{kind}"', "unknown_path")}
    assert predict(data, "static", None)["abstain"]


def test_graph_ai_keeps_verified_static_risk_and_accounts_for_rejections():
    result = predict(sample(), "graph_ai", fake("A route changed.", citations=("E99",)))
    assert result["direct"] == [CLAIM] and result["indirect"] == ["shop"]
    assert result["model_calls"] == result["invalid_evidence"] == 1
    assert result["cost_usd"] is result["tokens"] is None
    assert not result["abstain"]
    valid = predict(sample(), "graph_ai", fake("A route changed.", citations=("E1",)))
    assert valid["findings"][0]["origin"] == "ai"
    assert valid["status"] == "ready"


@pytest.mark.parametrize("refused", ["changes", "risks", "tests"])
def test_graph_ai_only_risk_refusal_counts_as_abstention(refused):
    data = sample()
    data["peers"] = {}
    asked = []

    def generate(messages):
        question = messages[-1]["content"].splitlines()[-1]
        asked.append(question)
        if question == QUESTIONS[refused]:
            return ModelReply("", True, ())
        return ModelReply("Review the route removal.", False, ("E1",))

    provider = Mock()
    provider.generate.side_effect = generate
    result = predict(data, "graph_ai", provider)
    assert asked == list(QUESTIONS.values())
    assert result["direct"] == result["indirect"] == []
    assert result["abstain"] is (refused == "risks")


def test_diff_only_sees_changed_target_and_keeps_false_claims():
    answer = json.dumps({"direct": [CLAIM, CLAIM]})
    provider = fake(answer)
    result = predict(sample(), "diff", provider)
    provider.generate.assert_called_once()
    prompt = json.dumps(provider.generate.call_args.args[0])
    assert "/ore/{kind}" in prompt
    assert not any(s in prompt for s in ("kiln", "mine", "shop", "unchanged", "other.py"))
    assert result["direct"] == [CLAIM] and result["indirect"] == []
    assert result["model_calls"] == result["invalid_evidence"] == 1
    assert result["findings"][0]["text"] == answer and not result["abstain"]


def test_diff_distinguishes_compatible_and_explicit_abstention():
    for abstain in (True, False):
        result = predict(sample(), "diff", fake('{"direct":[]}', abstain))
        assert result["status"] == "ready" and result["abstain"] is abstain


@pytest.mark.parametrize("answer", ["raw traceback", '{"direct":true}', "x" * 8193,
                                    json.dumps({"direct": [CLAIM] * 21}),
                                    json.dumps({"direct": [dict(CLAIM, route="ore")]})])
def test_diff_rejects_bad_answers_without_echoing(answer):
    result = predict(sample(), "diff", fake(answer))
    assert result["status"] == "unavailable" and not result["abstain"]
    assert result["invalid_evidence"] == 1 and not result["findings"]


@pytest.mark.parametrize("mode", ["diff", "graph_ai"])
def test_missing_or_failed_provider_is_not_abstention(mode):
    missing = predict(sample(), mode, None)
    assert missing["status"] == "unavailable" and missing["model_calls"] == 0
    provider = Mock()
    provider.generate.side_effect = ProviderError("private failure")
    failed = predict(sample(), mode, provider)
    assert failed["model_calls"] == 1 and failed["status"] == "unavailable"
    assert not failed["abstain"] and "private failure" not in json.dumps(failed)


def test_partial_prefix_is_explicit_uncertainty():
    data = sample()
    data["before"] = {"api.py": APP + """from fastapi import APIRouter
router = APIRouter(prefix=runtime_prefix)
@router.get("/ore")
def ore(): pass
app.include_router(router)
"""}
    result = predict(data, "static", None)
    assert result["abstain"] and not result["direct"]


def test_diff_name_grounding_uses_diff_text_not_peer_list():
    data = sample()
    data["before"]["api.py"] += "# used by kiln"
    data.pop("peers")
    result = predict(data, "diff", fake(json.dumps({"direct": [CLAIM]})))
    assert result["direct"] == [CLAIM] and result["invalid_evidence"] == 0
