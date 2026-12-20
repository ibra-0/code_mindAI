"""Tests for the grounding check (Student 2, task 3)."""
from dataclasses import replace

import pytest

from src.generation.grounding import code_terms, unsupported_terms
from src.generation.llm_provider import ModelReply
from src.generation.rag_pipeline import INSUFFICIENT, answer_question
from src.ingestion.repository_loader import load_repository
from src.models import Chunk, Hit
from src.retrieval.index import RepositoryIndex
from src.settings import Settings
from tests.test_retrieval import FIXTURE

STOCK_CODE = (FIXTURE / "stock.py").read_text()
HITS = [Hit(Chunk("c1", "stock.py", 1, 12, STOCK_CODE, "Inventory"), 1, 1.0)]


class StubProvider:
    def __init__(self, reply):
        self.reply = reply

    def generate(self, messages):
        return self.reply


def test_code_terms_are_extracted():
    terms = code_terms("Call `reserve_item(sku, quantity)` in stock.py; it checks stock_level.")
    assert {"reserve_item", "sku", "quantity", "stock.py", "stock_level"} <= terms


def test_keywords_and_plain_english_are_ignored():
    assert code_terms("It returns `True` when `self` has enough stock.") == set()
    assert code_terms("The method checks the quantity first.") == set()


@pytest.mark.parametrize("answer", [
    "`reserve_item` checks `self.stock` before reserving.",
    "The Inventory class in stock.py stores stock by sku.",
    "reserve_item returns False when quantity <= 0.",
])
def test_grounded_answers_pass(answer):
    assert unsupported_terms(answer, HITS) == []


@pytest.mark.parametrize("answer, invented", [
    ("`reserve_item` calls `release_lock()` first.", ["release_lock"]),           # invented function
    ("See src/inventory/service.py for details.", ["src/inventory/service.py"]),  # invented path
    ("It updates the stock_cache dictionary.", ["stock_cache"]),                   # invented variable
])
def test_invented_names_are_caught(answer, invented):
    assert unsupported_terms(answer, HITS) == invented


@pytest.fixture(scope="module")
def setup():
    settings = replace(Settings(), dense_enabled=False, local_root=FIXTURE.parent)
    return RepositoryIndex(load_repository(str(FIXTURE)), settings), settings


def test_hallucinated_answer_is_rejected(setup):
    index, settings = setup
    provider = StubProvider(ModelReply("`reserve_item` calls `release_lock()` first.", False, ("S1",)))
    answer = answer_question(index, "How does reserve_item work?", "tfidf", 3, settings, provider)
    assert answer.abstained and answer.text == INSUFFICIENT


def test_grounded_answer_is_kept(setup):
    index, settings = setup
    provider = StubProvider(ModelReply("`reserve_item` checks `self.stock` before reserving.", False, ("S1",)))
    answer = answer_question(index, "How does reserve_item work?", "tfidf", 3, settings, provider)
    assert not answer.abstained

def test_enclosing_symbol_counts_as_evidence():
    # The prompt shows each chunk's symbol, so a class named only there is not invented.
    method_body = "    def add(self, row):\n        return self._db.insert(row)\n"
    hits = [Hit(Chunk("c2", "app/db/comments.py", 10, 11, method_body, "CommentsRepository.add"), 1, 1.0)]
    assert unsupported_terms("`CommentsRepository.add` inserts the row.", hits) == []
    assert unsupported_terms("`PostsRepository.add` inserts the row.", hits) == ["PostsRepository"]


def test_repository_name_counts_as_evidence():
    answer = "In `fastapi-realworld-example-app` the stock is kept by `Inventory`."
    assert unsupported_terms(answer, HITS) == ["app", "example", "fastapi", "realworld"]
    assert unsupported_terms(answer, HITS, "fastapi-realworld-example-app") == []
