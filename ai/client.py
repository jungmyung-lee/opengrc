import json
import os
import re
import time
from typing import Any, Protocol

from ai.schemas import SchemaModel


class AIError(Exception):
    pass


class AIConfigurationError(AIError):
    pass


class AISchemaError(AIError):
    def __init__(self, message: str, raw_output: str = ""):
        super().__init__(message)
        self.raw_output = raw_output


class AIInputError(AIError):
    pass


class SafetyCheckError(AIError):
    pass


class AIClient(Protocol):
    model: str

    def complete(
        self, messages: list[dict[str, str]], *, temperature: float = 0.0, json_mode: bool = True
    ) -> str: ...


DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


class GroqClient:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        groq_factory: Any | None = None,
        max_attempts: int = 4,
    ):
        api_key = api_key if api_key is not None else os.environ.get("GROQ_API_KEY", "")
        if not api_key.strip():
            raise AIConfigurationError(
                "GROQ_API_KEY is not set. Add your own free Groq key to the local .env file."
            )
        self.model = model or os.environ.get("GROQ_MODEL", "").strip() or DEFAULT_GROQ_MODEL
        self.max_attempts = max(1, max_attempts)
        if groq_factory is None:
            from groq import Groq

            groq_factory = Groq
        self._client = groq_factory(api_key=api_key)

    @staticmethod
    def _is_retryable(exc: Exception) -> bool:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            return status in (408, 409, 429) or status >= 500
        return exc.__class__.__name__ in {"APIConnectionError", "APITimeoutError"}

    @staticmethod
    def _retry_delay(exc: Exception, attempt: int) -> float:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None)
        if headers is not None:
            value = headers.get("retry-after")
            if value:
                try:
                    return min(max(float(value), 0.0), 30.0)
                except (TypeError, ValueError):
                    pass
        return min(1.5 * (2 ** (attempt - 1)), 10.0)

    def complete(
        self, messages: list[dict[str, str]], *, temperature: float = 0.0, json_mode: bool = True
    ) -> str:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self._client.chat.completions.create(**kwargs)
                return response.choices[0].message.content or ""
            except Exception as exc:
                if not self._is_retryable(exc) or attempt == self.max_attempts:
                    raise AIError(f"Groq request failed: {exc}") from exc
                time.sleep(self._retry_delay(exc, attempt))
        raise AssertionError("unreachable")


def get_client() -> AIClient:
    return GroqClient()


def extract_json(text: str) -> Any:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("AI reply was empty.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("AI reply did not contain a JSON object.")
    try:
        return json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"AI reply was not valid JSON: {exc.msg}") from exc


def generate_structured(
    client: AIClient,
    messages: list[dict[str, str]],
    schema: type[SchemaModel],
    *,
    post_validate: Any | None = None,
    max_attempts: int = 2,
) -> tuple[SchemaModel, str, list[str]]:
    conversation = list(messages)
    last_raw = ""
    last_error = "AI reply was invalid."
    for attempt in range(1, max_attempts + 1):
        raw = client.complete(conversation)
        last_raw = raw
        try:
            payload = extract_json(raw)
            parsed = schema.model_validate(payload)
            warnings: list[str] = []
            if post_validate is not None:
                parsed, warnings = post_validate(parsed)
            return parsed, raw, warnings
        except Exception as exc:
            last_error = str(exc)
            if attempt == max_attempts:
                break
            conversation.append({"role": "assistant", "content": raw})
            conversation.append(
                {
                    "role": "user",
                    "content": (
                        f"Your previous reply was invalid: {last_error}. "
                        "Return only a single JSON object that matches the schema. "
                        "Do not include markdown or extra text."
                    ),
                }
            )
    raise AISchemaError(
        f"Invalid AI reply after {max_attempts} attempt(s): {last_error}", raw_output=last_raw
    )
