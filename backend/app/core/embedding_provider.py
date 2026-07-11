from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol


class EmbeddingProviderError(RuntimeError):
    pass


Vector = dict[str, float] | list[float]


@dataclass(frozen=True)
class EmbeddingSettingsValue:
    provider: str
    base_url: str = ""
    model: str = "local-hashing-v1"
    api_key: str = ""
    timeout_seconds: int = 60
    dimensions: int = 0


class EmbeddingProvider(Protocol):
    name: str
    model: str

    def validate_config(self) -> None: ...

    def estimate_tokens(self, content: str) -> int: ...

    def embed(self, content: str) -> Vector: ...


class LocalHashingEmbeddingProvider:
    name = "local_hashing"
    model = "local-hashing-v1"

    def validate_config(self) -> None:
        return None

    def estimate_tokens(self, content: str) -> int:
        return len(_tokenize(content))

    def embed(self, content: str) -> dict[str, float]:
        tokens = _tokenize(content)
        vector: dict[str, float] = {}
        for token in tokens:
            if len(token) <= 1:
                continue
            vector[token] = vector.get(token, 0.0) + 1.0
        if not vector:
            return {}
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        return {key: round(value / norm, 8) for key, value in vector.items()}


class OpenAICompatibleEmbeddingProvider:
    name = "openai_compatible"

    def __init__(self, settings: EmbeddingSettingsValue) -> None:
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
            raise EmbeddingProviderError(f"Embedding config missing: {', '.join(missing)}")

    def estimate_tokens(self, content: str) -> int:
        return max(1, len(content) // 4)

    def embed(self, content: str) -> list[float]:
        self.validate_config()
        payload: dict[str, Any] = {"model": self.settings.model, "input": content[:12000]}
        if self.settings.dimensions > 0:
            payload["dimensions"] = self.settings.dimensions
        request = urllib.request.Request(
            _embeddings_url(self.settings.base_url),
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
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
            raise EmbeddingProviderError(f"Embedding HTTP {exc.code}: {detail[:500]}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise EmbeddingProviderError(f"Embedding request failed: {exc}") from exc

        try:
            raw_embedding = response_payload["data"][0]["embedding"]
        except (KeyError, IndexError, TypeError) as exc:
            raise EmbeddingProviderError("Embedding response missing data[0].embedding") from exc
        if not isinstance(raw_embedding, list):
            raise EmbeddingProviderError("Embedding response data[0].embedding must be a list")
        vector = [float(value) for value in raw_embedding]
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [round(value / norm, 8) for value in vector]


def build_embedding_provider(value: dict[str, Any]) -> EmbeddingProvider:
    settings = EmbeddingSettingsValue(
        provider=str(value.get("provider") or "local_hashing"),
        base_url=str(value.get("base_url") or ""),
        model=str(value.get("model") or "local-hashing-v1"),
        api_key=str(value.get("api_key") or ""),
        timeout_seconds=int(value.get("timeout_seconds", 60)),
        dimensions=int(value.get("dimensions", 0) or 0),
    )
    if settings.provider == "local_hashing":
        return LocalHashingEmbeddingProvider()
    if settings.provider == "openai_compatible":
        return OpenAICompatibleEmbeddingProvider(settings)
    raise EmbeddingProviderError(f"Unsupported embedding provider: {settings.provider}")


def _embeddings_url(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    if normalized.endswith("/embeddings"):
        return normalized
    return f"{normalized}/embeddings"


def _tokenize(text: str) -> list[str]:
    normalized = text.casefold()
    words = re.findall(r"[a-z0-9_#+.-]{2,}|[\u4e00-\u9fff]", normalized)
    grams: list[str] = []
    chinese_chars = [word for word in words if len(word) == 1 and "\u4e00" <= word <= "\u9fff"]
    for index in range(len(chinese_chars) - 1):
        grams.append("".join(chinese_chars[index : index + 2]))
    stop_tokens = {
        "user",
        "assistant",
        "system",
        "tool",
        "###",
        "---",
        "```",
        "一个",
        "这个",
        "那个",
        "可以",
        "需要",
        "怎么",
        "什么",
        "一下",
        "进行",
        "就是",
        "如果",
        "因为",
        "所以",
    }
    return [token for token in words + grams if token not in stop_tokens]
