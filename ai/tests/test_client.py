import json
from types import SimpleNamespace

import pytest

from ai import client as client_module
from ai.client import (
    AIConfigurationError,
    AIError,
    AISchemaError,
    GroqClient,
    extract_json,
    generate_structured,
    get_client,
)
from ai.schemas import TestAttribute, TestStepDraft
from ai.tests.helpers import FakeAIClient


class StubCompletions:
    def __init__(self):
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        message = SimpleNamespace(content='{"ok": true}')
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class StubGroq:
    def __init__(self, **kwargs):
        self.init_kwargs = kwargs
        self.completions = StubCompletions()
        self.chat = SimpleNamespace(completions=self.completions)


def test_groq_client_requires_api_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(AIConfigurationError):
        GroqClient(api_key="")


def test_groq_client_model_selection_and_complete(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "env-model")
    stub = StubGroq()

    def factory(**kwargs):
        stub.init_kwargs = kwargs
        return stub

    client = GroqClient(api_key="test-key", groq_factory=factory)
    assert client.model == "env-model"
    assert stub.init_kwargs == {"api_key": "test-key"}

    assert client.complete([{"role": "user", "content": "hi"}]) == '{"ok": true}'
    kwargs = stub.completions.kwargs
    assert kwargs["model"] == "env-model"
    assert kwargs["response_format"] == {"type": "json_object"}
    assert kwargs["temperature"] == 0.0

    client.complete([{"role": "user", "content": "hi"}], temperature=0.4, json_mode=False)
    assert "response_format" not in stub.completions.kwargs
    assert stub.completions.kwargs["temperature"] == 0.4


def test_groq_client_default_model_and_get_client(monkeypatch):
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    client = GroqClient(api_key="k", groq_factory=lambda **kwargs: StubGroq())
    assert client.model == client_module.DEFAULT_GROQ_MODEL
    with pytest.raises(AIConfigurationError):
        get_client()
    monkeypatch.setenv("GROQ_API_KEY", "k")
    assert isinstance(get_client(), GroqClient)


class FailingCompletions:
    def __init__(self, failures):
        self.failures = list(failures)
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        if self.failures:
            exc = self.failures.pop(0)
            raise exc
        message = SimpleNamespace(content='{"ok": true}')
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FailingGroq:
    def __init__(self, failures):
        self.completions = FailingCompletions(failures)
        self.chat = SimpleNamespace(completions=self.completions)


def _status_error(status):
    exc = RuntimeError(f"status {status}")
    exc.status_code = status
    return exc


def test_groq_client_retries_rate_limits_and_wraps_errors(monkeypatch):
    sleeps = []
    monkeypatch.setattr(client_module.time, "sleep", sleeps.append)
    rate_limited = _status_error(429)
    rate_limited.response = SimpleNamespace(headers={"retry-after": "2"})
    stub = FailingGroq([rate_limited])
    client = GroqClient(api_key="k", groq_factory=lambda **kwargs: stub)
    assert client.complete([{"role": "user", "content": "hi"}]) == '{"ok": true}'
    assert stub.completions.calls == 2
    assert sleeps == [2.0]

    not_found = FailingGroq([_status_error(404)])
    client = GroqClient(api_key="k", groq_factory=lambda **kwargs: not_found)
    with pytest.raises(AIError, match="Groq request failed"):
        client.complete([{"role": "user", "content": "hi"}])
    assert not_found.completions.calls == 1

    exhausted = FailingGroq([_status_error(500), _status_error(500)])
    client = GroqClient(api_key="k", groq_factory=lambda **kwargs: exhausted, max_attempts=2)
    with pytest.raises(AIError, match="Groq request failed"):
        client.complete([{"role": "user", "content": "hi"}])
    assert exhausted.completions.calls == 2


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json('prefix {"a": {"b": 3}} suffix') == {"a": {"b": 3}}
    with pytest.raises(ValueError):
        extract_json("")
    with pytest.raises(ValueError):
        extract_json("no braces here")
    with pytest.raises(ValueError):
        extract_json("{not valid json}")


def test_generate_structured_repairs_after_invalid_reply():
    schema = TestStepDraft
    invalid = {"steps": ["x"], "attributes": []}
    valid = {
        "steps": ["Select payments and compare approval dates."],
        "attributes": [
            {
                "name": "Approval",
                "description": "Approved before payment.",
                "how_to_check": "Compare the approval date with the paid date.",
                "must_have": True,
            }
        ],
    }
    client = FakeAIClient([invalid, valid])
    parsed, raw, warnings = generate_structured(
        client,
        [{"role": "user", "content": "draft"}],
        schema,
    )
    assert isinstance(parsed, TestStepDraft)
    assert parsed.attributes[0].must_have is True
    assert json.loads(raw) == valid
    assert warnings == []
    assert len(client.calls) == 2
    retry_messages = client.calls[1]["messages"]
    assert retry_messages[-1]["role"] == "user"
    assert "invalid" in retry_messages[-1]["content"]


def test_generate_structured_requires_must_have_attribute():
    schema = TestStepDraft
    response = {
        "steps": ["Step"],
        "attributes": [
            {
                "name": "Attribute",
                "description": "Desc",
                "how_to_check": "Verify it.",
                "must_have": False,
            }
        ],
    }
    client = FakeAIClient([response, response])
    with pytest.raises(AISchemaError) as excinfo:
        generate_structured(client, [{"role": "user", "content": "draft"}], schema)
    assert "must_have" in str(excinfo.value)
    assert excinfo.value.raw_output == json.dumps(response)


def test_generate_structured_post_validate_can_force_retry():
    schema = TestStepDraft
    valid = {
        "steps": ["Step"],
        "attributes": [
            {
                "name": "Attribute",
                "description": "Desc",
                "how_to_check": "Verify it.",
                "must_have": True,
            }
        ],
    }
    calls = {"count": 0}

    def post_validate(parsed):
        calls["count"] += 1
        if calls["count"] == 1:
            raise ValueError("unsupported number")
        return parsed, ["cleaned"]

    client = FakeAIClient([valid, valid])
    parsed, _, warnings = generate_structured(
        client,
        [{"role": "user", "content": "draft"}],
        schema,
        post_validate=post_validate,
    )
    assert parsed.steps == ["Step"]
    assert warnings == ["cleaned"]
    assert len(client.calls) == 2


def test_extract_json_then_schema_failure_reports_raw():
    client = FakeAIClient([{}, {}])
    with pytest.raises(AISchemaError) as excinfo:
        generate_structured(client, [{"role": "user", "content": "draft"}], TestStepDraft)
    assert excinfo.value.raw_output == "{}"


def test_test_attribute_schema_validation():
    attribute = TestAttribute(
        name="Name", description="Description", how_to_check="Verify the record", must_have=True
    )
    assert attribute.name == "Name"
