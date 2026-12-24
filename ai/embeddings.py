import os
from collections.abc import Sequence
from typing import Any, Protocol

from ai.schemas import SimilarIssueCandidate, SimilarIssueMatch

DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIMENSION = 384


class Embedder(Protocol):
    model_name: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(self, model_name: str | None = None, cache_dir: str | None = None):
        self.model_name = (
            model_name or os.environ.get("EMBEDDING_MODEL", "").strip() or DEFAULT_EMBEDDING_MODEL
        )
        self.cache_dir = cache_dir or os.environ.get("FASTEMBED_CACHE_PATH") or None
        self._model: Any | None = None

    def _get_model(self) -> Any:
        if self._model is None:
            from fastembed import TextEmbedding

            kwargs: dict[str, Any] = {"model_name": self.model_name, "lazy_load": True}
            if self.cache_dir:
                kwargs["cache_dir"] = self.cache_dir
            self._model = TextEmbedding(**kwargs)
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._get_model().passage_embed(texts)
        return [[float(value) for value in vector] for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        vector = next(iter(self._get_model().query_embed([text])))
        return [float(value) for value in vector]


def get_embedder() -> Embedder:
    return FastEmbedEmbedder()


def issue_text(title: str, description: str = "") -> str:
    title = title.strip()
    description = description.strip()
    if description:
        return f"{title}\n\n{description}"
    return title


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Vectors must have the same length.")
    if not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return float(dot / (left_norm * right_norm))


def rank_similar_issues(
    query_embedding: list[float],
    candidates: list[SimilarIssueCandidate],
    embedder: Embedder,
    top_k: int = 3,
) -> list[SimilarIssueMatch]:
    missing_texts = [
        issue_text(candidate.title, candidate.description)
        for candidate in candidates
        if candidate.embedding is None
    ]
    generated = iter(embedder.embed_documents(missing_texts)) if missing_texts else iter(())
    scored: list[tuple[float, int]] = []
    for candidate in candidates:
        vector = candidate.embedding
        if vector is None:
            vector = next(generated)
        try:
            score = cosine_similarity(query_embedding, vector)
        except ValueError:
            score = 0.0
        scored.append((score, candidate.issue_id))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [
        SimilarIssueMatch(issue_id=issue_id, score=round(score, 6))
        for score, issue_id in scored[: max(top_k, 0)]
    ]
