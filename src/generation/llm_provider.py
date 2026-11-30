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


def parse_reply(text: str) -> ModelReply:
    if not isinstance(text, str):
        raise ProviderError("The model response was not text.")
    try:
        value = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
        answer, abstain, citations = value["answer"], value["abstain"], value["citations"]
        if (not isinstance(answer, str) or not isinstance(abstain, bool)
                or not isinstance(citations, list) or not all(isinstance(x, str) for x in citations)):
            raise ValueError
    except (ValueError, KeyError, TypeError) as error:
        raise ProviderError("The model did not return the requested answer and citation JSON.") from error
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
            content = body["message"]["content"] if self.ollama else body["choices"][0]["message"]["content"]
        except httpx.HTTPStatusError as error:
            raise ProviderError(f"The language model endpoint returned HTTP {error.response.status_code}. Check the model and provider settings.") from error
        except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError) as error:
            raise ProviderError("Could not read a response from the language model endpoint.") from error
        return parse_reply(content)


def make_provider(settings: Settings) -> HTTPProvider | None:
    if settings.provider == "extractive":
        return None
    if settings.provider not in {"ollama", "api"}:
        raise ValueError("CODE_MIND_AI_LLM_PROVIDER must be extractive, ollama or api.")
    return HTTPProvider(settings)
