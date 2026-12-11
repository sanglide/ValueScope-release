"""Token-safe OpenAI-compatible model transport and audit logging."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import AppConfig
from .errors import ModelError
from .prompts import RenderedPrompt
from .util import sha256_text, write_json


class LanguageModel(Protocol):
    """Minimal interface used by the pipeline and test doubles."""

    def complete(self, prompt: RenderedPrompt) -> dict[str, Any]:
        """Return one parsed JSON object for a stage."""


class AuditLog:
    """Persist model metadata without ever persisting credentials."""

    def __init__(
        self,
        path: Path | None,
        *,
        include_prompts: bool,
        include_raw_responses: bool,
    ):
        self.path = path
        self.include_prompts = include_prompts
        self.include_raw_responses = include_raw_responses
        self.records: list[dict[str, Any]] = []

    def append(
        self,
        *,
        prompt: RenderedPrompt,
        provider: str,
        model: str,
        started_at: str,
        ended_at: str,
        raw_response: str,
        parsed: dict[str, Any] | None,
        error: str | None,
    ) -> None:
        """Add one credential-free record and flush it atomically."""

        request: dict[str, Any] = {
            "system_sha256": sha256_text(prompt.system),
            "user_sha256": sha256_text(prompt.user),
        }
        if self.include_prompts:
            request.update({"system": prompt.system, "user": prompt.user})
        response: dict[str, Any] = {
            "raw_response_sha256": sha256_text(raw_response),
            "parsed": parsed,
            "error": error,
        }
        if self.include_raw_responses:
            response["raw_response"] = raw_response
        self.records.append(
            {
                "call_index": len(self.records) + 1,
                "stage": prompt.stage,
                "provider": provider,
                "model": model,
                "started_at": started_at,
                "ended_at": ended_at,
                "request": request,
                "response": response,
            }
        )
        if self.path:
            write_json(self.path, {"schema_version": 1, "calls": self.records})


class OpenAICompatibleLLM:
    """Call role-specific models using the OpenAI chat-completions protocol."""

    def __init__(self, config: AppConfig, audit: AuditLog, timeout_seconds: int = 180):
        self.config = config
        self.audit = audit
        self.timeout_seconds = timeout_seconds

    def complete(self, prompt: RenderedPrompt) -> dict[str, Any]:
        """Call the configured role model and require one JSON object."""

        provider, model = self.config.model_for_role(prompt.stage)
        api_key = provider.api_key()
        body = {
            "model": model.model_name,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "temperature": model.temperature,
            "max_tokens": model.max_tokens,
            "response_format": {"type": "json_object"},
        }
        request = Request(
            provider.base_url + "/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "ValueScope/0.2",
            },
            method="POST",
        )
        started = datetime.now(timezone.utc).isoformat()
        raw_content = ""
        parsed: dict[str, Any] | None = None
        error: str | None = None
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
            raw_content = payload["choices"][0]["message"]["content"]
            if not isinstance(raw_content, str):
                raise ModelError("Model response content is not text")
            parsed = parse_json_object(raw_content)
            return parsed
        except HTTPError as exc:
            error = f"HTTP {exc.code} from provider {provider.name}"
            raise ModelError(error) from exc
        except URLError as exc:
            error = f"Network error from provider {provider.name}: {exc.reason}"
            raise ModelError(error) from exc
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            error = f"Malformed provider response from {provider.name}: {type(exc).__name__}"
            raise ModelError(error) from exc
        except ModelError as exc:
            error = str(exc)
            raise
        finally:
            ended = datetime.now(timezone.utc).isoformat()
            self.audit.append(
                prompt=prompt,
                provider=provider.name,
                model=model.model_name,
                started_at=started,
                ended_at=ended,
                raw_response=raw_content,
                parsed=parsed,
                error=error,
            )


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse one JSON object from strict JSON or a fenced JSON response."""

    stripped = text.strip()
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError:
        match = re.fullmatch(r"```(?:json)?\s*(\{.*\})\s*```", stripped, re.DOTALL)
        if not match:
            raise ModelError("Model did not return a single JSON object")
        try:
            value = json.loads(match.group(1))
        except json.JSONDecodeError as exc:
            raise ModelError("Model returned invalid JSON inside a code fence") from exc
    if not isinstance(value, dict):
        raise ModelError("Model JSON root must be an object")
    return value

