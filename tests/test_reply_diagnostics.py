"""Tests for classifying malformed LLM replies (Student 2, task 1)."""
import pytest

from src.generation.llm_provider import ProviderError, ReplyFormatError, parse_reply


def test_valid_reply_still_parses():
    reply = parse_reply('{"answer": "Yes", "abstain": false, "citations": ["S1"]}')
    assert reply.answer == "Yes" and reply.abstain is False and reply.citations == ("S1",)


def test_code_fence_is_removed():
    reply = parse_reply('```json\n{"answer": "Yes", "abstain": false, "citations": []}\n```')
    assert reply.answer == "Yes"


@pytest.mark.parametrize("text, finish, kind", [
    ("this is not json", None, "invalid_json"),
    ('{"answer": "The function retur', "length", "truncated"),     # cut off by token limit
    ('{"answer": "The function retur', "stop", "invalid_json"),    # broken, but not cut off
    ('{"answer": "Yes", "abstain": "false", "citations": []}', None, "schema"),  # wrong type
    ('{"answer": "Yes", "citations": []}', None, "schema"),        # missing field
    ('["not", "an", "object"]', None, "schema"),                   # JSON but not an object
])
def test_failures_are_classified(text, finish, kind):
    with pytest.raises(ReplyFormatError) as caught:
        parse_reply(text, finish)
    assert caught.value.kind == kind
    assert caught.value.raw == text
    assert caught.value.finish_reason == finish


def test_non_text_reply():
    with pytest.raises(ReplyFormatError) as caught:
        parse_reply(None)
    assert caught.value.kind == "not_text"


def test_new_error_is_still_a_provider_error():
    # Old code that catches ProviderError must keep working
    with pytest.raises(ProviderError):
        parse_reply("not json")


def test_raw_output_is_capped():
    with pytest.raises(ReplyFormatError) as caught:
        parse_reply("x" * 5000)
    assert len(caught.value.raw) == 2000