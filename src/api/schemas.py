from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.models import Method

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class IngestRequest(RequestBody):
    source: str = Field(min_length=1, max_length=1024)
    revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{40}$")


class AnswerabilityRequest(RequestBody):
    question: Question


class SearchRequest(AnswerabilityRequest):
    method: Method = "bm25"
    top_k: int = Field(default=5, ge=1, le=20)


class AskRequest(SearchRequest):
    standalone: bool = False
    session_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


class RepositoryStatus(BaseModel):
    id: str
    source: str
    state: Literal["pending", "indexing", "ready", "failed"]
    stage: str
    error: str | None = None
    commit: str | None = None
    files: int = 0
    skipped: int = 0
    chunks: int = 0
    source_bytes: int = 0
    methods: list[Method] = Field(default_factory=list)
