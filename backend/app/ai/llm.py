import copy
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.exceptions.ai_errors import AIUnavailable


@dataclass(frozen=True)
class LLMTokenUsage:
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cached: bool = False
    reasoning_tokens: int | None = None


@dataclass(frozen=True)
class LLMCall:
    data: dict
    token_usage: LLMTokenUsage | None = None


class LLMClient(ABC):
    model: str = ""

    @abstractmethod
    def chat_json(self, system: str, user: str) -> dict:
        """Send a prompt and return the JSON object the model answered with."""

    def chat_json_with_usage(self, system: str, user: str) -> LLMCall:
        """Return a JSON answer and provider-reported token usage when available."""
        return LLMCall(self.chat_json(system, user))


class DisabledLLM(LLMClient):
    """Used when no API key is set. Every call explains how to fix it."""

    model = "not configured"

    def chat_json(self, system: str, user: str) -> dict:
        raise AIUnavailable()


class CachingLLM(LLMClient):
    """Remembers successful answers so repeated prompts cost no quota."""

    def __init__(self, inner: LLMClient, max_items: int = 256) -> None:
        self.inner = inner
        self.model = inner.model
        self.max_items = max_items
        self._store: dict[str, LLMCall] = {}

    def chat_json(self, system: str, user: str) -> dict:
        return self.chat_json_with_usage(system, user).data

    def chat_json_with_usage(self, system: str, user: str) -> LLMCall:
        key = hashlib.sha256(f"{self.model}\n{system}\n{user}".encode("utf-8")).hexdigest()
        if key in self._store:
            cached = copy.deepcopy(self._store[key].data)
            return LLMCall(cached, LLMTokenUsage(0, 0, 0, cached=True, reasoning_tokens=0))
        call = self.inner.chat_json_with_usage(system, user)
        if len(self._store) >= self.max_items:
            self._store.pop(next(iter(self._store)))
        self._store[key] = LLMCall(copy.deepcopy(call.data), call.token_usage)
        return LLMCall(copy.deepcopy(call.data), call.token_usage)