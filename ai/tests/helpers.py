import json
from typing import Any

KEYWORDS = (
    "duplicate",
    "payment",
    "invoice",
    "terminated",
    "leaver",
    "access",
    "vendor",
    "approved",
    "approval",
    "enter",
    "approve",
    "split",
    "purchase",
    "order",
    "quarterly",
    "review",
    "removed",
    "master",
)


class FakeAIClient:
    def __init__(self, responses: list[Any], model: str = "fake-groq-model"):
        self.responses = list(responses)
        self.model = model
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        json_mode: bool = True,
    ) -> str:
        self.calls.append(
            {"messages": messages, "temperature": temperature, "json_mode": json_mode}
        )
        if not self.responses:
            raise AssertionError("FakeAIClient has no responses left.")
        response = self.responses.pop(0)
        if callable(response):
            return str(response(messages))
        if isinstance(response, str):
            return response
        return json.dumps(response)


class DeterministicEmbedder:
    model_name = "fake-embedding"

    def __init__(self, vectors: dict[str, list[float]] | None = None):
        self.vectors = vectors or {}
        self.document_calls: list[list[str]] = []
        self.query_calls: list[str] = []
        self.fail = False

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if self.fail:
            raise RuntimeError("embedding failed")
        self.document_calls.append(list(texts))
        return [list(self.vectors.get(text, [0.0, 0.0])) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        if self.fail:
            raise RuntimeError("embedding failed")
        self.query_calls.append(text)
        return list(self.vectors.get(text, [0.0, 0.0]))


class KeywordEmbedder:
    model_name = "keyword-embedding"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def _vector(self, text: str) -> list[float]:
        lower = text.lower()
        return [1.0 if keyword in lower else 0.0 for keyword in KEYWORDS]
