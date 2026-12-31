import pytest

from ai import embeddings
from ai.embeddings import (
    FastEmbedEmbedder,
    cosine_similarity,
    get_embedder,
    issue_text,
    rank_similar_issues,
)
from ai.enums import AIFeature
from ai.schemas import SimilarIssueCandidate
from ai.services import find_similar_past_issues
from ai.tests.helpers import DeterministicEmbedder, make_membership, make_organization


def test_cosine_similarity():
    assert cosine_similarity([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine_similarity([0, 0], [1, 0]) == 0.0
    assert cosine_similarity([], []) == 0.0
    with pytest.raises(ValueError):
        cosine_similarity([1, 0], [1, 0, 0])


def test_issue_text():
    assert issue_text("Title", "Description") == "Title\n\nDescription"
    assert issue_text(" Title ", "") == "Title"


def test_rank_similar_issues_uses_precomputed_and_generated_embeddings():
    embedder = DeterministicEmbedder(vectors={"second text": [0.0, 1.0], "query": [1.0, 0.0]})
    candidates = [
        SimilarIssueCandidate(issue_id=2, title="Second", description="text"),
        SimilarIssueCandidate(issue_id=1, title="First", embedding=[1.0, 0.0]),
        SimilarIssueCandidate(issue_id=3, title="Bad", embedding=[1.0]),
    ]
    matches = rank_similar_issues([1.0, 0.0], candidates, embedder, top_k=2)
    assert [match.issue_id for match in matches] == [1, 2]
    assert embedder.document_calls == [["Second\n\ntext"]]
    assert matches[0].score == 1.0


def test_rank_similar_issues_tie_breaks_by_issue_id():
    embedder = DeterministicEmbedder()
    candidates = [
        SimilarIssueCandidate(issue_id=5, title="A", embedding=[1.0, 0.0]),
        SimilarIssueCandidate(issue_id=2, title="B", embedding=[1.0, 0.0]),
    ]
    matches = rank_similar_issues([1.0, 0.0], candidates, embedder, top_k=3)
    assert [match.issue_id for match in matches] == [2, 5]


class StubFastEmbedModel:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.passages = None
        self.queries = None

    def passage_embed(self, texts):
        self.passages = texts
        return [[0.1, 0.2] for _ in texts]

    def query_embed(self, texts):
        self.queries = texts
        return [[0.3, 0.4] for _ in texts]


def test_fastembed_embedder_lazy_loads_and_converts(monkeypatch):
    created = {}

    def factory(**kwargs):
        model = StubFastEmbedModel(**kwargs)
        created["model"] = model
        return model

    monkeypatch.setattr("fastembed.TextEmbedding", factory)
    embedder = FastEmbedEmbedder(model_name="test-model", cache_dir="cache")
    assert embedder.model_name == "test-model"
    assert embedder._model is None
    assert embedder.embed_documents([]) == []
    assert embedder._model is None
    assert embedder.embed_documents(["a", "b"]) == [[0.1, 0.2], [0.1, 0.2]]
    assert created["model"].kwargs == {
        "model_name": "test-model",
        "lazy_load": True,
        "cache_dir": "cache",
    }
    assert embedder.embed_query("q") == [0.3, 0.4]
    assert created["model"].queries == ["q"]


def test_fastembed_embedder_reads_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_MODEL", "env-model")
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "env-cache")
    embedder = FastEmbedEmbedder()
    assert embedder.model_name == "env-model"
    assert embedder.cache_dir == "env-cache"
    assert isinstance(get_embedder(), FastEmbedEmbedder)
    monkeypatch.setenv("EMBEDDING_MODEL", "")
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "")
    assert FastEmbedEmbedder().model_name == embeddings.DEFAULT_EMBEDDING_MODEL


def test_find_similar_past_issues_service():
    embedder = DeterministicEmbedder(
        vectors={
            "Duplicate payments": [1.0, 0.0],
            "Duplicate payments\n\nPaid twice": [1.0, 0.0],
            "Query": [1.0, 0.0],
            "Other": [0.0, 1.0],
            "Other\n\nUnrelated": [0.0, 1.0],
        }
    )
    result = find_similar_past_issues(
        {
            "query": "Query",
            "candidates": [
                {"issue_id": 1, "title": "Duplicate payments", "description": "Paid twice"},
                {"issue_id": 2, "title": "Other", "description": "Unrelated"},
            ],
            "top_k": 1,
        },
        embedder=embedder,
        persist=False,
    )
    assert result.payload["matches"] == [{"issue_id": 1, "score": 1.0}]
    assert result.run is None


@pytest.mark.django_db
def test_find_similar_past_issues_persists_run_and_failure():
    organization = make_organization()
    requester = make_membership(organization)
    embedder = DeterministicEmbedder(vectors={"Query": [1.0, 0.0]})
    result = find_similar_past_issues(
        {"query": "Query", "candidates": [], "top_k": 3},
        embedder=embedder,
        organization_id=organization.pk,
        requested_by_id=requester.pk,
    )
    run = result.run
    assert run is not None
    assert run.feature == AIFeature.SIMILAR_PAST_ISSUES
    assert run.status == "succeeded"
    assert run.model == "fake-embedding"
    assert result.suggestions == []

    failing = DeterministicEmbedder()
    failing.fail = True
    with pytest.raises(RuntimeError):
        find_similar_past_issues(
            {"query": "Query", "candidates": []},
            embedder=failing,
            organization_id=organization.pk,
            requested_by_id=requester.pk,
        )
    from ai.models import AIRun

    failed_run = AIRun.objects.filter(status="failed").get()
    assert "embedding failed" in failed_run.error
