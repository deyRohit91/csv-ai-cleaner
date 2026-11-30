import json

import httpx
from loguru import logger

from app.ai.llm import LLMCall, LLMClient, LLMTokenUsage
from app.exceptions.ai_errors import AIInvalidResponse, AIRateLimited, AIUnavailable, AIUpstreamError


class GroqClient(LLMClient):
    """Talks to Groq's OpenAI-compatible chat endpoint in JSON mode."""

    def __init__(self, api_key: str, model: str, base_url: str, timeout: float,
                 http: httpx.Client | None = None, reasoning_effort: str = "low") -> None:
        self.api_key = api_key
        self.model = model
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.http = http or httpx.Client(timeout=timeout)
        self.reasoning_effort = reasoning_effort.strip().lower()

    def chat_json(self, system: str, user: str) -> dict:
        return self.chat_json_with_usage(system, user).data

    def chat_json_with_usage(self, system: str, user: str) -> LLMCall:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
            "max_completion_tokens": 4096,  # reasoning models spend part of this on thinking
            "response_format": {"type": "json_object"},
        }
        if "gpt-oss" in self.model and self.reasoning_effort in ("low", "medium", "high"):
            payload["reasoning_effort"] = self.reasoning_effort

        input_tokens = 0
        output_tokens = 0
        total_tokens = 0
        reasoning_tokens = 0
        saw_usage = False
        usage_complete = True
        reasoning_usage_complete = True
        for attempt in (1, 2):
            try:
                content, usage, finish_reason = self._post(payload)
                if usage is None:
                    usage_complete = False
                else:
                    input_tokens += usage.input_tokens
                    output_tokens += usage.output_tokens
                    total_tokens += usage.total_tokens
                    saw_usage = True
                    if usage.reasoning_tokens is None:
                        reasoning_usage_complete = False
                    else:
                        reasoning_tokens += usage.reasoning_tokens
                if finish_reason == "length":
                    raise AIInvalidResponse()
                data = json.loads(content)
                if isinstance(data, dict):
                    token_usage = None
                    if saw_usage and usage_complete:
                        token_usage = LLMTokenUsage(
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            total_tokens=total_tokens,
                            reasoning_tokens=(
                                reasoning_tokens if reasoning_usage_complete else None
                            ),
                        )
                    return LLMCall(data, token_usage)
                logger.warning(f"Groq attempt {attempt}: answer was not a JSON object")
            except (json.JSONDecodeError, AIInvalidResponse):
                logger.warning(f"Groq attempt {attempt}: answer was not valid JSON")
        raise AIInvalidResponse()

    def _post(self, payload: dict) -> tuple[str, LLMTokenUsage | None, str | None]:
        try:
            response = self.http.post(
                self.url, json=payload, headers={"Authorization": f"Bearer {self.api_key}"}
            )
        except httpx.TimeoutException as exc:
            raise AIUpstreamError("Groq took too long to answer. Please try again.") from exc
        except httpx.HTTPError as exc:
            raise AIUpstreamError(f"Could not reach Groq: {exc}") from exc

        status = response.status_code
        if status == 401:
            raise AIUnavailable("Groq rejected the API key. Check GROQ_API_KEY in backend/.env.")
        if status == 404 or (status >= 400 and "model_decommissioned" in response.text):
            raise AIUnavailable(
                f"Groq does not offer the model '{self.model}' any more, or your account cannot use it. "
                "Pick a current model at console.groq.com/docs/models, set GROQ_MODEL in backend/.env "
                "and restart the server."
            )
        if status == 429:
            wait = response.headers.get("retry-after")
            hint = f" Try again in about {wait} seconds." if wait else ""
            raise AIRateLimited("The Groq free-tier limit was reached." + hint)
        if status >= 400:
            if status == 400 and "json_validate_failed" in response.text:
                raise AIInvalidResponse()
            raise AIUpstreamError(f"Groq error {status}: {self._error_text(response)}")
        try:
            body = response.json()
            choice = body["choices"][0]
            usage = self._parse_usage(body.get("usage"))
            return choice["message"]["content"] or "", usage, choice.get("finish_reason")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIInvalidResponse() from exc

    @staticmethod
    def _parse_usage(value: object) -> LLMTokenUsage | None:
        if not isinstance(value, dict):
            return None
        prompt = value.get("prompt_tokens")
        completion = value.get("completion_tokens")
        total = value.get("total_tokens")
        if any(not isinstance(count, int) or isinstance(count, bool) or count < 0
               for count in (prompt, completion)):
            return None
        if not isinstance(total, int) or isinstance(total, bool) or total < 0:
            total = prompt + completion
        details = value.get("completion_tokens_details")
        reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
        if (not isinstance(reasoning, int) or isinstance(reasoning, bool) or reasoning < 0):
            reasoning = None
        return LLMTokenUsage(
            input_tokens=prompt,
            output_tokens=completion,
            total_tokens=total,
            reasoning_tokens=reasoning,
        )

    @staticmethod
    def _error_text(response: httpx.Response) -> str:
        try:
            return str(response.json()["error"]["message"])[:300]
        except (KeyError, TypeError, ValueError):
            return response.text[:300]