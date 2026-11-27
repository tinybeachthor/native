"""Claude provider (Anthropic Messages API).

No sampling parameters are sent: current Claude models reject ``temperature``/``top_p``
/``top_k``. Response shape is fixed with structured outputs; determinism comes from the
cache (see :mod:`native.providers.cache`).
"""

from __future__ import annotations

from typing import Any

import anthropic

from native.providers.base import Prompt, ProviderError, ProviderResult

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "low"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeProvider:
    name = "anthropic"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        effort: str = DEFAULT_EFFORT,
        max_tokens: int = 16000,
        refusal_fallback: bool = True,
        client: anthropic.Anthropic | None = None,
    ):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.refusal_fallback = refusal_fallback
        self._client = client

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            # Resolves ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / `ant auth login` profile.
            self._client = anthropic.Anthropic()
        return self._client

    def payload(self, prompt: Prompt) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": [
                {
                    "type": "text",
                    "text": prompt.system,
                    # The system prompt is identical across messages; cache it server-side.
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": prompt.user}],
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": prompt.schema},
            },
        }
        if self.refusal_fallback:
            # On a safety decline the API re-runs the request on a fallback model.
            payload["betas"] = [FALLBACK_BETA]
            payload["fallbacks"] = "default"
        return payload

    def execute(self, payload: dict[str, Any]) -> ProviderResult:
        if "betas" in payload:
            response = self.client.beta.messages.create(**payload)
        else:
            response = self.client.messages.create(**payload)

        if response.stop_reason != "end_turn":
            detail = ""
            details = getattr(response, "stop_details", None)
            if response.stop_reason == "refusal" and details is not None:
                detail = f" (category={details.category}: {details.explanation})"
            raise ProviderError(
                f"Unusable response: stop_reason={response.stop_reason}{detail}, "
                f"request_id={response._request_id}"
            )

        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise ProviderError(f"No text block in response {response._request_id}")

        usage = response.usage
        return ProviderResult(
            text=text,
            model=response.model,
            stop_reason=response.stop_reason,
            usage={
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cache_read_input_tokens": usage.cache_read_input_tokens or 0,
                "cache_creation_input_tokens": usage.cache_creation_input_tokens or 0,
            },
        )
