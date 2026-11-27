"""Provider interface.

A provider turns a :class:`Prompt` into an exact request *payload* (a JSON-serialisable
dict) and executes payloads. Splitting the two lets the cache key be the hash of
exactly what would be sent, so any change to model, effort, prompt text or schema is
automatically a new key.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Prompt:
    version: str
    """Prompt template version, e.g. ``translate-v1``. Bump when the template changes."""
    system: str
    user: str
    schema: dict[str, Any]
    """JSON schema the response must satisfy."""


@dataclass(frozen=True)
class ProviderResult:
    text: str
    """Raw response text (JSON matching the prompt schema)."""
    model: str
    """Model that actually served the response (may differ after a fallback)."""
    stop_reason: str
    usage: dict[str, int] = field(default_factory=dict)
    cached: bool = False
    """True when served from the translation cache rather than the provider."""


class ProviderError(RuntimeError):
    """The provider returned no usable answer (refusal, truncation, invalid output)."""


class Provider(Protocol):
    name: str

    def payload(self, prompt: Prompt) -> dict[str, Any]:
        """The exact, deterministic request body for ``prompt``."""
        ...

    def execute(self, payload: dict[str, Any]) -> ProviderResult:
        """Send ``payload``. Raise :class:`ProviderError` if the answer is unusable."""
        ...
