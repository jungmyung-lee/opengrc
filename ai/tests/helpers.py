import json
from typing import Any

from django.contrib.auth import get_user_model

from apps.accounts.models import Membership, Organization
from apps.audits.models import Project, ProjectType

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


def make_organization(name: str = "AI Test Organization") -> Organization:
    return Organization.objects.create(name=name)


def make_membership(
    organization: Organization,
    *,
    username: str | None = None,
    role: str = Membership.Role.AUDITOR,
) -> Membership:
    if username is None:
        username = f"ai-member-{Membership.objects.count() + 1}"
    user = get_user_model().objects.create_user(
        username=username,
        password="test-password-123",
    )
    return Membership.objects.create(
        user=user,
        organization=organization,
        role=role,
    )


def make_project(
    organization: Organization,
    *,
    name: str = "AI Test Project",
    created_by: Membership | None = None,
) -> Project:
    project_type = ProjectType.objects.create(
        organization=organization,
        name=f"{name} Type",
        labels={},
        rating_scales={},
        testing_rounds=[],
    )
    return Project.objects.create(
        organization=organization,
        project_type=project_type,
        name=name,
        created_by=created_by,
    )
