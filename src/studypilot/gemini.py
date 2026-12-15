"""Gemini client built on the official `google-genai` SDK.

Design notes
- The SDK client is created lazily and can be injected, so unit tests run with a
  fake client and never need a network connection or an API key.
- Requests use plain dicts (the SDK accepts dicts everywhere), so this module does
  not depend on SDK types and stays easy to test.
- Every SDK exception is converted into our own hierarchy (see errors.py) and the
  retry policy is applied here, in one place.
- Multi-turn tool use (week 13): the model's own content is kept in `LLMResponse.raw` and
  replayed verbatim; tool results are sent back as function_response parts.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from .config import AgentConfig, get_api_key
from .errors import (
    ConfigError,
    LLMError,
    LLMInvalidResponse,
    LLMPermanentError,
    LLMRetriesExhausted,
    LLMTransientError,
)
from .llm import LLMResponse, ToolCall
from .retry import call_with_retries
from .trace import Trace, redact

# HTTP status codes worth retrying: request timeout, rate limit, server errors.
_TRANSIENT_STATUS = {408, 429}

_PERMANENT_HINTS = {
    400: "bad request: check the model name, parameters, and tool declarations",
    401: "the API key was rejected: check GEMINI_API_KEY",
    403: "access denied: the key is not allowed to use this model or API",
    404: "model not found: check GEMINI_MODEL_FAST / GEMINI_MODEL_PLANNER",
}

# JSON-schema keywords we keep for our own validation but do not send to Gemini, whose
# schema format is a smaller subset. The constraints are enforced in application code
# (see validation.py), which is the stronger guarantee anyway.
_UNSENT_SCHEMA_KEYS = {
    "pattern", "format", "additionalProperties",
    "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems",
}


def _network_error_types() -> tuple[type[BaseException], ...]:
    types: tuple[type[BaseException], ...] = (TimeoutError, ConnectionError)
    try:  # httpx is a dependency of google-genai
        import httpx

        types += (httpx.TransportError,)
    except ImportError:  # pragma: no cover
        pass
    return types


def classify_error(exc: BaseException) -> LLMError:
    """Convert any exception raised by the SDK into one of our LLMError types."""
    if isinstance(exc, LLMError):
        return exc
    status = getattr(exc, "code", None)
    detail = redact(f"{type(exc).__name__}: {exc}")
    if isinstance(status, int):
        if status in _TRANSIENT_STATUS or 500 <= status < 600:
            return LLMTransientError(f"HTTP {status}: {detail}", status=status)
        hint = _PERMANENT_HINTS.get(status, "request rejected")
        if status in (400, 401, 403) and "api key" in str(exc).lower():
            hint = _PERMANENT_HINTS[401]  # Gemini reports an invalid key as HTTP 400
        return LLMPermanentError(f"HTTP {status} ({hint}): {detail}", status=status)
    if isinstance(exc, _network_error_types()):
        return LLMTransientError(f"network error: {detail}")
    return LLMPermanentError(f"unexpected error: {detail}")


def to_contents(messages: list[dict]) -> tuple[str | None, list[dict]]:
    """Split our messages into (system_instruction, Gemini `contents`).

    Message formats:
      {"role": "system" | "user", "content": str}
      {"role": "assistant", "content": str, "tool_calls": [{"name", "args"}], "raw": <opaque>}
          If `raw` is present it is replayed verbatim: it carries Gemini's thought
          signatures, which Gemini 3 requires in function-calling histories.
      {"role": "tool", "name": str, "content": dict}
          Consecutive tool messages are merged into ONE user turn with several
          function_response parts, as Gemini requires for parallel calls.
    """
    system_parts: list[str] = []
    contents: list[Any] = []
    last_was_tool = False
    for msg in messages:
        role = msg.get("role")
        if role == "tool":
            name, response = msg.get("name"), msg.get("content")
            if not isinstance(name, str) or not name:
                raise ValueError("tool message needs a tool name")
            if not isinstance(response, dict):
                raise ValueError("tool message content must be a dict")
            part = {"function_response": {"name": name, "response": response}}
            if last_was_tool:
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": "user", "parts": [part]})
            last_was_tool = True
            continue
        last_was_tool = False

        if role in ("assistant", "model"):
            if msg.get("raw") is not None:
                contents.append(msg["raw"])
                continue
            parts: list[dict] = []
            text = msg.get("content") or ""
            if not isinstance(text, str):
                raise ValueError("message content must be a string")
            if text:
                parts.append({"text": text})
            for call in msg.get("tool_calls") or []:
                parts.append({"function_call": {"name": call["name"], "args": call["args"]}})
            if not parts:
                raise ValueError("assistant message is empty")
            contents.append({"role": "model", "parts": parts})
            continue

        text = msg.get("content")
        if not isinstance(text, str):
            raise ValueError("message content must be a string")
        if role == "system":
            system_parts.append(text)
        elif role == "user":
            contents.append({"role": "user", "parts": [{"text": text}]})
        else:
            raise ValueError(f"unsupported message role: {role!r}")
    if not contents:
        raise ValueError("at least one user message is required")
    return ("\n\n".join(system_parts) or None), contents


def _strip_schema(schema: Any) -> Any:
    """Remove unsent keywords. Property *names* are never touched, only schema keywords."""
    if isinstance(schema, dict):
        out: dict = {}
        for key, value in schema.items():
            if key in _UNSENT_SCHEMA_KEYS:
                continue
            if key == "properties" and isinstance(value, dict):
                out[key] = {name: _strip_schema(sub) for name, sub in value.items()}
            else:
                out[key] = _strip_schema(value)
        return out
    if isinstance(schema, list):
        return [_strip_schema(v) for v in schema]
    return schema


def to_function_declarations(tools: list[dict]) -> list[dict]:
    """Prepare tool declarations ({name, description, parameters}) for Gemini."""
    return [
        {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": _strip_schema(tool["parameters"]),
        }
        for tool in tools
    ]


def _extract_text(response: Any) -> str:
    """Concatenate the visible text parts of the first candidate.

    Reading parts directly avoids the SDK warning that `response.text` prints when the
    answer also contains a function call, and skips "thought" parts of thinking models.
    Falls back to `response.text` for simple responses.
    """
    try:
        parts = response.candidates[0].content.parts
    except (AttributeError, IndexError, TypeError):
        parts = None
    if parts:
        return "".join(
            part.text
            for part in parts
            if isinstance(getattr(part, "text", None), str) and not getattr(part, "thought", False)
        )
    try:
        return response.text or ""
    except Exception:  # SDK raises/returns nothing when there is no text part
        return ""


def _raw_content(response: Any) -> Any:
    """The provider's own content object for the first candidate, or None."""
    try:
        return response.candidates[0].content
    except (AttributeError, IndexError, TypeError):
        return None


def parse_response(response: Any) -> LLMResponse:
    """Turn an SDK response into LLMResponse, or raise LLMInvalidResponse."""
    calls = getattr(response, "function_calls", None) or []
    tool_calls: list[ToolCall] = []
    for call in calls:
        name = getattr(call, "name", None)
        if not isinstance(name, str) or not name:
            raise LLMInvalidResponse("function call without a valid name")
        tool_calls.append(ToolCall(name=name, args=dict(getattr(call, "args", None) or {})))

    text = _extract_text(response)

    if not text.strip() and not tool_calls:
        feedback = getattr(response, "prompt_feedback", None)
        reason = getattr(feedback, "block_reason", None)
        if reason:
            raise LLMInvalidResponse(f"prompt was blocked by the API: {reason}")
        raise LLMInvalidResponse("model returned an empty response")

    usage = getattr(response, "usage_metadata", None)
    tokens = getattr(usage, "total_token_count", 0)
    return LLMResponse(
        text=text,
        tool_calls=tool_calls,
        tokens_used=tokens if isinstance(tokens, int) else 0,
        raw=_raw_content(response),
    )


class GeminiClient:
    """Implements the LLMClient protocol on top of the Gemini API."""

    def __init__(
        self,
        config: AgentConfig,
        model: str | None = None,
        *,
        client: Any = None,
        trace: Trace | None = None,
        sleep: Callable[[float], None] = time.sleep,
        temperature: float = 0.0,
        base_delay: float = 1.0,
        max_delay: float = 30.0,
        fallback_model: str | None = None,
    ):
        self.config = config
        self.model = model or config.model_fast or config.model_planner
        if not self.model:
            raise ConfigError(
                "No model configured: set GEMINI_MODEL_FAST or GEMINI_MODEL_PLANNER in .env"
            )
        fallback = config.model_fallback if fallback_model is None else fallback_model
        self.fallback_model = fallback if fallback and fallback != self.model else None
        self.trace = trace
        self.temperature = temperature
        self._sleep = sleep
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._client = client if client is not None else self._create_sdk_client()

    @staticmethod
    def _create_sdk_client() -> Any:
        api_key = get_api_key()
        try:
            from google import genai
        except ImportError as exc:
            raise ConfigError("google-genai is not installed: run pip install -r requirements.txt") from exc
        return genai.Client(api_key=api_key)

    def _log(self, event: str, **data: Any) -> None:
        if self.trace:
            self.trace.log(event, **data)

    def generate(
        self, messages: list[dict], tools: list[dict], *, json_schema: dict | None = None
    ) -> LLMResponse:
        if json_schema is not None and tools:
            raise ValueError("json_schema cannot be combined with tools in one request")
        system, contents = to_contents(messages)
        config: dict[str, Any] = {"temperature": self.temperature}
        if system:
            config["system_instruction"] = system
        declarations = to_function_declarations(tools)
        if declarations:
            config["tools"] = [{"function_declarations": declarations}]
        if json_schema is not None:
            config["response_mime_type"] = "application/json"
            config["response_schema"] = _strip_schema(json_schema)

        def call_model(model: str) -> Any:
            def attempt() -> Any:
                try:
                    return self._client.models.generate_content(model=model, contents=contents, config=config)
                except Exception as exc:  # converted, never leaked
                    raise classify_error(exc) from exc

            def on_retry(number: int, delay: float, error: LLMTransientError) -> None:
                self._log("llm_retry", model=model, retry=number, delay_s=round(delay, 2), error=str(error))

            return call_with_retries(
                attempt,
                max_retries=self.config.llm_max_retries,
                base_delay=self._base_delay,
                max_delay=self._max_delay,
                sleep=self._sleep,
                on_retry=on_retry,
            )

        self._log(
            "llm_request", model=self.model, messages=len(contents),
            tools=len(declarations), json_mode=json_schema is not None,
        )
        started = time.monotonic()
        used_model = self.model
        try:
            try:
                response = call_model(self.model)
            except LLMRetriesExhausted as exc:
                if not self.fallback_model:
                    raise
                used_model = self.fallback_model
                self._log("llm_fallback", primary=self.model, fallback=used_model, reason=str(exc))
                response = call_model(used_model)
            result = parse_response(response)
        except LLMError as exc:
            self._log("llm_error", model=used_model, error_type=type(exc).__name__, error=str(exc))
            raise
        self._log(
            "llm_response",
            model=used_model,
            seconds=round(time.monotonic() - started, 3),
            tokens=result.tokens_used,
            tool_calls=[c.name for c in result.tool_calls],
            text_chars=len(result.text),
        )
        return result
