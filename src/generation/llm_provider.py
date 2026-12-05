from dataclasses import dataclass
import json
from typing import Protocol

import httpx

from src.settings import Settings


@dataclass(frozen=True)
class ModelReply:
    answer: str
    abstain: bool
    citations: tuple[str, ...]


class ProviderError(RuntimeError):
    pass


class ReplyFormatError(ProviderError):
    """The model answered, but not in the JSON format we asked for.

    kind tells us WHY it failed:
      "not_text"     - the provider returned something that is not text
      "invalid_json" - the text is not valid JSON
      "truncated"    - the text was cut off because the model hit its token limit
      "schema"       - valid JSON, but missing fields or wrong types
    """

    def __init__(self, kind: str, raw: str, finish_reason: str | None = None):
        # Same message as before, so existing code and saved results still match it
        super().__init__("The model did not return the requested answer and citation JSON.")
        self.kind = kind
        self.raw = raw[:2000]  # keep the start of the bad output so we can inspect it later
        self.finish_reason = finish_reason


class LLMProvider(Protocol):
    def generate(self, messages: list[dict[str, str]]) -> ModelReply: ...


REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "abstain": {"type": "boolean"},
        "citations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answer", "abstain", "citations"],
    "additionalProperties": False,
}

# What Ollama ("done_reason") and OpenAI-style APIs ("finish_reason") report when output was cut off
TRUNCATED_REASONS = {"length", "max_tokens"}


def parse_reply(text: str, finish_reason: str | None = None) -> ModelReply:
    if not isinstance(text, str):
        raise ReplyFormatError("not_text", repr(text), finish_reason)

    cleaned = text.strip().removeprefix("```json").removesuffix("```").strip()

    # 1) Is it valid JSON at all?
    try:
        value = json.loads(cleaned)
    except ValueError as error:
        kind = "truncated" if finish_reason in TRUNCATED_REASONS else "invalid_json"
        raise ReplyFormatError(kind, text, finish_reason) from error

    # 2) Does it have the right fields with the right types?
    if not isinstance(value, dict):
        raise ReplyFormatError("schema", text, finish_reason)
    answer, abstain, citations = value.get("answer"), value.get("abstain"), value.get("citations")
    if (not isinstance(answer, str) or not isinstance(abstain, bool)
            or not isinstance(citations, list) or not all(isinstance(x, str) for x in citations)):
        raise ReplyFormatError("schema", text, finish_reason)

    return ModelReply(answer.strip(), abstain, tuple(citations))


class HTTPProvider:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.llm_model
        self.ollama = settings.provider == "ollama"
        self.base = (settings.llm_url or ("http://127.0.0.1:11434" if self.ollama else "")).rstrip("/")
        if not self.base or not self.model:
            raise ValueError("Configure CODE_MIND_AI_LLM_MODEL and a provider URL before starting generation.")
        self.client = httpx.Client(timeout=120)

    def generate(self, messages: list[dict[str, str]]) -> ModelReply:
        common = {"model": self.model, "messages": messages, "stream": False}
        headers = {"Authorization": f"Bearer {self.settings.api_key}"} if self.settings.api_key else {}
        if self.ollama:
            url = self.base + "/api/chat"
            payload = {
                **common, "format": REPLY_SCHEMA,
                "options": {"temperature": self.settings.temperature, "seed": self.settings.seed,
                            "num_predict": self.settings.max_tokens, "num_ctx": self.settings.context_window},
            }
        else:
            url = self.base + "/chat/completions"
            payload = {**common, "temperature": self.settings.temperature, "seed": self.settings.seed,
                       "max_tokens": self.settings.max_tokens, "response_format": {"type": "json_object"}}
        try:
            response = self.client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            body = response.json()
            # Also read WHY the model stopped, so we can detect cut-off replies
            if self.ollama:
                content, finish = body["message"]["content"], body.get("done_reason")
            else:
                choice = body["choices"][0]
                content, finish = choice["message"]["content"], choice.get("finish_reason")
        except httpx.HTTPStatusError as error:
            raise ProviderError(f"The language model endpoint returned HTTP {error.response.status_code}. Check the model and provider settings.") from error
        except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError) as error:
            raise ProviderError("Could not read a response from the language model endpoint.") from error
        return parse_reply(content, finish)


def make_provider(settings: Settings) -> HTTPProvider | None:
    if settings.provider == "extractive":
        return None
    if settings.provider not in {"ollama", "api"}:
        raise ValueError("CODE_MIND_AI_LLM_PROVIDER must be extractive, ollama or api.")
    return HTTPProvider(settings)