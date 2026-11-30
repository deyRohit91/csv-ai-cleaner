import json

import httpx
import pytest

from app.ai.groq_client import GroqClient
from app.ai.llm import CachingLLM, LLMCall, LLMClient, LLMTokenUsage
from app.exceptions.ai_errors import AIInvalidResponse, AIRateLimited, AIUnavailable

def test_gpt_oss_gets_reasoning_effort_and_json_mode():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return reply('{"ok": true}')

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = GroqClient("key", "openai/gpt-oss-120b", "https://example.test/v1", 5,
                        http=http, reasoning_effort="low")
    assert client.chat_json("s", "u") == {"ok": True}
    assert seen["reasoning_effort"] == "low"
    assert seen["response_format"] == {"type": "json_object"}


def test_retired_model_gives_a_clear_message():
    client = make(lambda request: httpx.Response(404, json={"error": {"message": "model does not exist"}}))
    with pytest.raises(AIUnavailable) as info:
        client.chat_json("s", "u")
    assert "GROQ_MODEL" in info.value.message


def make(handler) -> GroqClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return GroqClient("key", "test-model", "https://example.test/v1", 5, http=http)


def reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_returns_parsed_json():
    assert make(lambda request: reply('{"a": 1}')).chat_json("sys", "user") == {"a": 1}


def test_returns_provider_token_usage():
    client = make(lambda request: httpx.Response(200, json={
        "choices": [{"message": {"content": '{"ok": true}'}}],
        "usage": {
            "prompt_tokens": 13,
            "completion_tokens": 7,
            "total_tokens": 20,
            "completion_tokens_details": {"reasoning_tokens": 3},
        },
    }))
    call = client.chat_json_with_usage("system", "question")
    assert call.data == {"ok": True}
    assert call.token_usage == LLMTokenUsage(13, 7, 20, reasoning_tokens=3)


def test_usage_includes_tokens_spent_on_invalid_json_retry():
    responses = iter([
        httpx.Response(200, json={
            "choices": [{"message": {"content": "not json"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
        }),
        httpx.Response(200, json={
            "choices": [{"message": {"content": '{"ok": true}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
        }),
    ])
    call = make(lambda request: next(responses)).chat_json_with_usage("system", "question")
    assert call.token_usage == LLMTokenUsage(20, 6, 26)


def test_retries_once_on_bad_json():
    answers = iter(["not json", '{"ok": true}'])
    assert make(lambda request: reply(next(answers))).chat_json("s", "u") == {"ok": True}


def test_gives_up_after_two_bad_answers():
    with pytest.raises(AIInvalidResponse):
        make(lambda request: reply("nope")).chat_json("s", "u")


def test_rate_limit_is_reported():
    client = make(lambda request: httpx.Response(
        429, headers={"retry-after": "12"}, json={"error": {"message": "slow down"}}))
    with pytest.raises(AIRateLimited):
        client.chat_json("s", "u")


def test_bad_key_is_reported():
    client = make(lambda request: httpx.Response(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(AIUnavailable):
        client.chat_json("s", "u")


class CountingLLM(LLMClient):
    model = "counting"

    def __init__(self) -> None:
        self.calls = 0

    def chat_json(self, system: str, user: str) -> dict:
        self.calls += 1
        return {"n": self.calls}

    def chat_json_with_usage(self, system: str, user: str) -> LLMCall:
        return LLMCall(
            self.chat_json(system, user),
            LLMTokenUsage(input_tokens=8, output_tokens=3, total_tokens=11),
        )


def test_cache_avoids_repeat_calls():
    inner = CountingLLM()
    llm = CachingLLM(inner, max_items=10)
    assert llm.chat_json("s", "u") == {"n": 1}
    assert llm.chat_json("s", "u") == {"n": 1}
    assert inner.calls == 1
    assert llm.chat_json("s", "other") == {"n": 2}


def test_cache_reports_zero_provider_tokens_on_hit():
    llm = CachingLLM(CountingLLM(), max_items=10)
    assert llm.chat_json_with_usage("s", "u").token_usage == LLMTokenUsage(8, 3, 11)
    cached = llm.chat_json_with_usage("s", "u")
    assert cached.token_usage == LLMTokenUsage(0, 0, 0, cached=True, reasoning_tokens=0)