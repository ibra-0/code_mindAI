"""Tests for consistent abstention (Student 2, task 2)."""
from dataclasses import replace

import pytest

from src.generation.llm_provider import ModelReply
from src.generation.rag_pipeline import INSUFFICIENT, answer_question, says_insufficient
from src.ingestion.repository_loader import load_repository
from src.retrieval.index import RepositoryIndex
from src.settings import Settings
from tests.test_retrieval import FIXTURE


class StubProvider:
    """A fake LLM that always returns the reply we give it."""
    def __init__(self, reply):
        self.reply = reply

    def generate(self, messages):
        return self.reply


@pytest.fixture(scope="module")
def setup():
    settings = replace(Settings(), dense_enabled=False, local_root=FIXTURE.parent)
    return RepositoryIndex(load_repository(str(FIXTURE)), settings), settings


@pytest.mark.parametrize("text", [
    "The source lacks the requested traffic count.",            # the real Q43 case
    "The evidence does not contain the traffic count.",
    "I cannot determine how tokens are refreshed from the provided code.",
    "There is not enough information to answer this.",
    "The provided code doesn't mention rate limiting.",
])
def test_refusal_text_is_detected(text):
    assert says_insufficient(text)


@pytest.mark.parametrize("text", [
    "Checks stock before reserving.",
    "The function cannot find the file, so it raises FileNotFoundError.",  # about code, not evidence
    "reserve_item does not contain a lock; it checks stock first.",
    "The resource does not contain any cached values.",                   # 'resource' is not 'source'
])
def test_normal_answers_are_not_flagged(text):
    assert not says_insufficient(text)


def test_contradicting_reply_becomes_abstention(setup):
    index, settings = setup
    # The model says abstain=false and cites S1, but the text admits the evidence is missing
    provider = StubProvider(ModelReply("The source lacks the requested count.", False, ("S1",)))
    answer = answer_question(index, "How many items are reserved per day?", "tfidf", 3, settings, provider)
    assert answer.abstained
    assert answer.text == INSUFFICIENT
    assert answer.citations == ()


def test_real_answer_is_still_shown(setup):
    index, settings = setup
    provider = StubProvider(ModelReply("Checks stock before reserving.", False, ("S1",)))
    answer = answer_question(index, "What does reserve_item check?", "tfidf", 3, settings, provider)
    assert not answer.abstained
    assert answer.text == "Checks stock before reserving."