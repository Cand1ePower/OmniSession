from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol


class LLMProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMSettingsValue:
    provider: str
    base_url: str
    model: str
    api_key: str
    temperature: float = 0.2
    max_output_tokens: int = 1200
    timeout_seconds: int = 60


@dataclass(frozen=True)
class LLMResult:
    output: dict[str, Any]
    model_name: str
    token_usage: dict[str, Any]


class LLMProvider(Protocol):
    name: str
    model: str

    def validate_config(self) -> None: ...

    def estimate_tokens(self, content: str) -> int: ...

    def generate_json(self, prompt: str, schema: dict[str, Any] | None = None) -> LLMResult: ...


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, settings: LLMSettingsValue) -> None:
        self.settings = settings
        self.model = settings.model

    def validate_config(self) -> None:
        missing = []
        if not self.settings.base_url:
            missing.append("base_url")
        if not self.settings.model:
            missing.append("model")
        if not self.settings.api_key:
            missing.append("api_key")
        if missing:
            raise LLMProviderError(f"LLM config missing: {', '.join(missing)}")

    def estimate_tokens(self, content: str) -> int:
        return max(1, len(content) // 4)

    def generate_json(self, prompt: str, schema: dict[str, Any] | None = None) -> LLMResult:
        self.validate_config()
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "temperature": self.settings.temperature,
            "max_tokens": self.settings.max_output_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": "You analyze imported AI conversations and return valid JSON only.",
                },
                {"role": "user", "content": _with_schema(prompt, schema or {})},
            ],
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            _chat_completions_url(self.settings.base_url),
            data=data,
            headers={
                "Authorization": f"Bearer {self.settings.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise LLMProviderError(f"LLM HTTP {exc.code}: {detail[:500]}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise LLMProviderError(f"LLM request failed: {exc}") from exc

        try:
            content = response_payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("LLM response missing choices[0].message.content") from exc

        output = parse_json_object(str(content))
        return LLMResult(
            output=output,
            model_name=str(response_payload.get("model") or self.settings.model),
            token_usage=response_payload.get("usage") if isinstance(response_payload.get("usage"), dict) else {},
        )


def build_llm_provider(value: dict[str, Any]) -> LLMProvider:
    settings = LLMSettingsValue(
        provider=str(value.get("provider") or "openai_compatible"),
        base_url=str(value.get("base_url") or ""),
        model=str(value.get("model") or ""),
        api_key=str(value.get("api_key") or ""),
        temperature=float(value.get("temperature", 0.2)),
        max_output_tokens=int(value.get("max_output_tokens", 1200)),
        timeout_seconds=int(value.get("timeout_seconds", 60)),
    )
    if settings.provider != "openai_compatible":
        raise LLMProviderError(f"Unsupported LLM provider: {settings.provider}")
    return OpenAICompatibleProvider(settings)


def parse_json_object(content: str) -> dict[str, Any]:
    try:
        value = json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, flags=re.DOTALL)
        if not match:
            raise LLMProviderError("LLM output is not JSON")
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise LLMProviderError(f"LLM output JSON parse failed: {exc}") from exc
    if not isinstance(value, dict):
        raise LLMProviderError("LLM output must be a JSON object")
    return value


def _chat_completions_url(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    if normalized.endswith("/chat/completions"):
        return normalized
    return f"{normalized}/chat/completions"


def _with_schema(prompt: str, schema: dict[str, Any]) -> str:
    if not schema:
        return prompt
    return f"{prompt}\n\nReturn JSON matching this schema:\n{json.dumps(schema, ensure_ascii=False)}"
