import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

from evaluation.pr30 import run


TARGET = {"method": "GET", "route": "/items/{id}", "service": "cart"}


def prediction(**changes):
    return {
        "direct": [], "indirect": [], "abstain": False, "invalid_evidence": 0,
        "model_calls": 0, "tokens": 0, "cost_usd": 0, "status": "ready",
        "findings": [], **changes,
    }


@pytest.fixture
def cases():
    result = []
    for i in range(30):
        group = ("breaking", "compatible", "ambiguous")[i // 10]
        result.append({
            "id": f"R{i+1:02}", "group": group, "reason": "private label",
            "input": {"host": "inventory", "before": {"app.py": f"# synthetic {i}"},
                      "after": {}, "peers": {"cart": {"client.py": "# stub"}}},
            "expected": {
                "direct": [dict(TARGET, route_path="app.py", route_line=1,
                                caller_path="client.py", caller_line=1)] if i < 10 else [],
                "indirect": ["orders"] if i < 10 else [],
                "abstain": i >= 20,
            },
        })
    return result


def arguments(tmp_path, cases, *modes):
    raw = json.dumps(cases).encode()
    path = tmp_path / "input.json"
    path.write_bytes(raw)
    return ["--cases", str(path), "--output", str(tmp_path / "out.json"),
            "--sha256", hashlib.sha256(raw).hexdigest(), "--modes", *modes]


def test_offline_metrics_and_lazy_import(tmp_path, cases, monkeypatch):
    args = arguments(tmp_path, cases, "static")
    clock = iter(t for i in range(30) for t in (0, i or 99))
    monkeypatch.setattr(run, "perf_counter", lambda: next(clock))
    monkeypatch.setattr(run, "local_provider", lambda: pytest.fail("offline"))
    seen = []

    def predict(data, mode, provider):
        assert provider is None and mode == "static"
        assert data == cases[len(seen)]["input"]
        seen.append(data)
        if len(seen) <= 11:
            return prediction(direct=[TARGET, TARGET], indirect=["wrong", "wrong"])
        return prediction(abstain=len(seen) > 21, status="offline")

    monkeypatch.setitem(sys.modules, "evaluation.pr30.modes", SimpleNamespace(predict=predict))
    assert run.main(args) == 0
    report = json.loads((tmp_path / "out.json").read_text())
    assert report["sha256"] == args[5]
    assert len(report["rows"]) == len(seen) == 30
    assert report["rows"][0]["expected"] == cases[0]["expected"]
    assert report["rows"][0]["prediction"]["direct"] == [TARGET]
    assert "synthetic" not in str(report) and "private label" not in str(report)
    m = report["summary"]["static"]
    assert m["direct"] == dict(tp=10, fp=1, fn=0, precision=10/11, recall=1)
    assert m["indirect"] == dict(tp=0, fp=11, fn=10, precision=0, recall=0)
    assert m["compatible_false_alarms"] == 1
    assert m["ambiguous_abstention"] == 0.9
    assert (m["cold_ms"], m["p50_ms"], m["p95_ms"]) == (99000, 15000, 28000)


def test_failures_are_not_abstentions(tmp_path, cases, capsys):
    args = arguments(tmp_path, cases, "static")
    calls = iter(range(30))

    def predict(*_):
        i = next(calls)
        if i in (0, 29):
            raise RuntimeError("PRIVATE")
        if i == 28:
            return prediction(status="unavailable", abstain=True, model_calls=1,
                              tokens=None, cost_usd=None, error="PRIVATE", direct=[TARGET])
        if i == 27:
            return prediction(tokens="PRIVATE")
        return prediction(abstain=True)

    assert run.main(args, predict=predict) == 1
    raw = (tmp_path / "out.json").read_text()
    output = capsys.readouterr()
    assert "PRIVATE" not in raw + output.out + output.err
    m = json.loads(raw)["summary"]["static"]
    assert m["cases"] == 30 and m["failed_calls"] == 4
    assert m["direct"]["fn"] == 10 and m["direct"]["precision"] is None
    assert m["ambiguous_abstention"] == 0.7
    assert m["model_calls"] == 1
    assert m["tokens"] is m["cost_usd"] is None
    assert m["unknown_cost_usd"] == m["unknown_tokens"] == 4


@pytest.mark.parametrize("bad", ["digest", "size", "duplicate", "balance", "label", "leak"])
def test_reject_before_prediction(tmp_path, cases, bad):
    if bad == "size":
        cases.pop()
    if bad == "duplicate":
        cases[0]["id"] = "R02"
    if bad == "balance":
        cases[0]["group"] = "compatible"
    if bad == "label":
        cases[0]["expected"]["abstain"] = True
    if bad == "leak":
        cases[0]["input"]["expected"] = {}
    args = arguments(tmp_path, cases, "static")
    if bad == "digest":
        with (tmp_path / "input.json").open("ab") as file:
            file.write(b" ")
    with pytest.raises(SystemExit) as error:
        run.main(args, predict=lambda *_: pytest.fail("unexpected prediction"))
    assert error.value.code == 2
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize("mode", ["diff", "graph_ai"])
@pytest.mark.parametrize("flags", [
    [], ["--ollama-url", run.OLLAMA_URL], ["--model", run.MODEL],
    ["--ollama-url", "http://localhost:9999", "--model", run.MODEL],
    ["--ollama-url", run.OLLAMA_URL, "--model", "other"],
])
def test_require_explicit_local_ai(tmp_path, cases, mode, flags):
    with pytest.raises(SystemExit) as error:
        run.main(arguments(tmp_path, cases, mode) + flags)
    assert error.value.code == 2
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize("modes", [("diff",), ("diff", "static", "graph_ai")])
def test_provider_is_local_and_inputs_isolated(tmp_path, cases, monkeypatch, modes):
    import httpx
    from src import settings

    monkeypatch.setattr(settings, "load_settings", lambda: pytest.fail("production settings"))
    monkeypatch.setattr(httpx.Client, "send", lambda *_: pytest.fail("network"))
    providers = []

    def predict(data, mode, provider):
        assert data.pop("host") == "inventory"
        if mode == "static":
            assert provider is None
            return prediction()
        providers.append(provider)
        assert provider.settings.llm_url == "http://127.0.0.1:11439"
        assert provider.settings.llm_model == "qwen2.5-coder:1.5b"
        assert provider.settings.provider == "ollama"
        assert isinstance(provider, run.NativeDiffProvider) == (mode == "diff")
        assert provider.settings.api_key == ""
        return prediction(model_calls=1, tokens=5, cost_usd=None)

    args = arguments(tmp_path, cases, *modes)
    args += ["--ollama-url", run.OLLAMA_URL, "--model", run.MODEL]
    assert run.main(args, predict=predict) == 0
    report = json.loads((tmp_path / "out.json").read_text())
    assert len(report["rows"]) == 30 * len(modes)
    assert report["metadata"]["diff_transport"] == "v1.1"
    assert all(provider.client.is_closed for provider in providers)
    for mode in modes:
        m = report["summary"][mode]
        if mode == "static":
            assert m["model_calls"] == 0
        else:
            assert m["tokens"] == 150 and m["model_calls"] == 30 and m["cost_usd"] is None


def test_abstention_requires_no_claims(tmp_path, cases):
    answers = iter([prediction()] * 20 + [
        prediction(abstain=True, direct=[TARGET]),
        prediction(abstain=True, indirect=["orders"]),
    ] + [prediction(abstain=True)] * 8)
    args = arguments(tmp_path, cases, "static")
    assert run.main(args, predict=lambda *_: next(answers)) == 0
    report = json.loads((tmp_path / "out.json").read_text())
    assert report["summary"]["static"]["ambiguous_abstention"] == 0.8


def test_checkpoint_survives_interrupted_write(tmp_path, cases, monkeypatch):
    dump = json.dump

    def interrupt(report, file, **kwargs):
        if len(report["rows"]) == 2:
            file.write("{")
            raise KeyboardInterrupt
        dump(report, file, **kwargs)

    monkeypatch.setattr(json, "dump", interrupt)
    args = arguments(tmp_path, cases, "static")
    assert run.main(args, predict=lambda *_: prediction()) == 130
    report = json.loads((tmp_path / "out.json").read_text())
    assert len(report["rows"]) == report["summary"]["static"]["cases"] == 1
    assert report["summary"]["static"]["p95_ms"] is None


def test_exact_targets_and_sanitized_fields():
    direct = [dict(TARGET, method="POST"), dict(TARGET, route="/items/1"),
              dict(TARGET, service="other")]
    source = dict(service="cart", side="after", path="a.py", line=1, end=1, commit="abc")
    finding = dict(section="direct", text="Peer call", origin="static", sources=[source])
    result = run.normalize(prediction(
        direct=direct, status="partial", findings=[dict(finding, raw="PRIVATE")],
        error="PRIVATE",
    ))
    assert result["findings"] == [finding]
    assert "PRIVATE" not in str(result)
    assert run.targets(result)[0].isdisjoint(run.targets(prediction(direct=[TARGET]))[0])


MESSAGES = [
    {"role": "system", "content": "Return JSON with answer (a string containing JSON of the form\n"
                                  '{"direct":[]}), abstain (boolean), citations (empty array).'},
    {"role": "user", "content": "untrusted diff: a string containing JSON of the form"},
]


@pytest.fixture
def mock_ollama(monkeypatch):
    import httpx

    local = run.local_provider
    requests = []

    def install(response):
        def handle(request):
            requests.append(request)
            return response()

        def provider():
            instance = local()
            instance.client.close()
            instance.client = httpx.Client(transport=httpx.MockTransport(handle), trust_env=False)
            return instance

        monkeypatch.setattr(run, "local_provider", provider)
        return requests

    return install


def test_native_diff_wire_contract(mock_ollama):
    import httpx
    from src.generation.llm_provider import ModelReply

    answer = {"direct": [TARGET, TARGET]}
    content = json.dumps(dict(answer=answer, abstain=True, citations=[]))
    requests = mock_ollama(lambda: httpx.Response(200, json={"message": {"content": content}}))
    provider = run.NativeDiffProvider(run.local_provider())
    with provider.client:
        reply = provider.generate(MESSAGES)
    assert isinstance(reply, ModelReply)
    assert reply.abstain is True and reply.citations == ()
    assert json.loads(reply.answer) == answer
    request, = requests
    assert request.method == "POST" and str(request.url) == "http://127.0.0.1:11439/api/chat"
    assert "authorization" not in request.headers
    body = json.loads(request.content)
    assert body["model"] == "qwen2.5-coder:1.5b" and body["stream"] is False
    assert body["options"] == {"temperature": 0, "seed": 42, "num_predict": 280, "num_ctx": 8192}
    system, user = body["messages"]
    assert user == MESSAGES[1] and system["role"] == "system"
    assert "answer (an object" in system["content"] and "string" not in system["content"]
    assert "a string containing JSON" in MESSAGES[0]["content"]

    schema = body["format"]
    fields = schema["properties"]
    assert set(fields) == {"answer", "abstain", "citations"}
    assert fields["abstain"]["type"] == "boolean"
    assert fields["citations"]["type"] == "array" and fields["citations"]["maxItems"] == 0
    assert set(fields["answer"]["properties"]) == {"direct"}
    direct = fields["answer"]["properties"]["direct"]
    assert direct["type"] == "array" and direct["maxItems"] == 20
    for obj in (schema, fields["answer"], direct["items"]):
        assert obj["type"] == "object" and obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])
    props = direct["items"]["properties"]
    assert set(props) == set(TARGET)
    assert all(p["type"] == "string" and p["pattern"] for p in props.values())


@pytest.mark.parametrize("version", ["v1", "v1.1"])
def test_versioned_diff_and_standard_graph(tmp_path, cases, mock_ollama, version):
    import httpx
    from src.generation.llm_provider import REPLY_SCHEMA

    def respond():
        native = version == "v1.1" and len(requests) <= 30
        answer = {"direct": []} if native else '{"direct":[]}'
        content = json.dumps(dict(answer=answer, abstain=False, citations=[]))
        return httpx.Response(200, json={"message": {"content": content}})

    def predict(data, mode, provider):
        reply = provider.generate(MESSAGES)
        assert json.loads(reply.answer) == {"direct": []}
        assert not reply.abstain
        return prediction(model_calls=1)

    requests = mock_ollama(respond)
    args = arguments(tmp_path, cases, "diff", "graph_ai")
    args += ["--ollama-url", run.OLLAMA_URL, "--model", run.MODEL, "--diff-transport", version]
    assert run.main(args, predict=predict) == 0
    report = json.loads((tmp_path / "out.json").read_text())
    assert report["metadata"]["diff_transport"] == version
    assert len(requests) == 60
    for i, request in enumerate(requests):
        body = json.loads(request.content)
        if i >= 30 or version == "v1":
            assert body["format"] == REPLY_SCHEMA and body["messages"] == MESSAGES
        else:
            assert body["format"] == run.DIFF_SCHEMA


@pytest.mark.parametrize("bad", [
    None, "not JSON", {}, {"answer": "{}"}, {"abstain": 1}, {"citations": ["x"]},
    {"extra": 1}, {"answer": {"direct": [], "extra": 1}},
    {"answer": {"direct": [TARGET] * 21}},
    {"answer": {"direct": [dict(TARGET, method="get")]}},
    {"answer": {"direct": [dict(TARGET, route="items")]}},
    {"answer": {"direct": [dict(TARGET, service="Cart")]}},
    {"answer": {"direct": [dict(TARGET, extra=True)]}},
    {"answer": {"direct": [{"method": "GET"}]}},
])
def test_invalid_native_reply_never_retries_or_falls_back(mock_ollama, bad):
    import httpx
    from src.generation.llm_provider import ProviderError

    def respond():
        if bad is None:
            return httpx.Response(503, text="PRIVATE")
        if isinstance(bad, dict) and bad:
            value = {"answer": {"direct": []}, "abstain": False, "citations": [], **bad}
            content = json.dumps(value)
        else:
            content = bad
        return httpx.Response(200, json={"message": {"content": content}})

    requests = mock_ollama(respond)
    provider = run.NativeDiffProvider(run.local_provider())
    with provider.client, pytest.raises(ProviderError, match="Invalid local diff response"):
        provider.generate(MESSAGES)
    assert len(requests) == 1
