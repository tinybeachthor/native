"""Test doubles: a provider that never touches the network."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2

from native.providers import Prompt, ProviderResult


def api_error(
    cls: type[anthropic.APIStatusError], status: int, message: str
) -> anthropic.APIStatusError:
    """Build an SDK error the way the client raises it, without a network call."""
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
    response = httpx2.Response(
        status,
        json=body,
        headers={"request-id": "req_test"},
        request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"),
    )
    return cls(f"Error code: {status} - {body}", response=response, body=body)


_SOURCE_RE = re.compile(r"Source \(en-US\):\n```ftl\n(.*?)\n```", re.S)


def source_of(payload: dict[str, Any]) -> str:
    return _SOURCE_RE.search(payload["user"]).group(1) + "\n"


def locales_of(payload: dict[str, Any]) -> list[str]:
    return payload["schema"]["properties"]["translations"]["required"]


def echo_source(payload: dict[str, Any]) -> dict[str, str]:
    """'Translate' by returning the source entry for every locale — always valid FTL."""
    source = source_of(payload)
    return {code: source for code in locales_of(payload)}


class FakeProvider:
    name = "fake"

    def __init__(self, respond: Callable[[dict[str, Any]], dict[str, str]] = echo_source):
        self.respond = respond
        self.calls: list[dict[str, Any]] = []

    def payload(self, prompt: Prompt) -> dict[str, Any]:
        return {"system": prompt.system, "user": prompt.user, "schema": prompt.schema}

    def execute(self, payload: dict[str, Any]) -> ProviderResult:
        self.calls.append(payload)
        translations = self.respond(payload)
        return ProviderResult(
            text=json.dumps({"translations": translations}),
            model="fake-model",
            stop_reason="end_turn",
            usage={"input_tokens": 10, "output_tokens": 5},
        )
