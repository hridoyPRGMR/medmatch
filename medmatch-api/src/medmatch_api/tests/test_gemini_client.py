import asyncio
from types import SimpleNamespace

import httpx
import pytest
from google.genai._interactions_errors import APIError

from medmatch_api.invoices.gemini_client import (
    GeminiMatchClient,
    GeminiNotConfiguredError,
    is_transient_gemini_error,
)
from medmatch_api.tests.factories import invoice


def _client_returning(text: str, status: str = "completed"):
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(status=status, output_text=text)

    client = GeminiMatchClient(None, "unit-model")
    client.client = SimpleNamespace(
        aio=SimpleNamespace(interactions=SimpleNamespace(create=create))
    )
    return client, calls


@pytest.mark.parametrize(
    ("mime_type", "kind"),
    [("application/pdf", "document"), ("image/png", "image")],
)
def test_extract_sends_text_before_the_file_and_does_not_store(mime_type, kind) -> None:
    client, calls = _client_returning(invoice().model_dump_json())

    extracted = asyncio.run(client.extract(b"data", mime_type))

    assert extracted.total_amount == "1,352.40"
    request = calls[0]
    assert [block["type"] for block in request["input"]] == ["text", kind]
    assert request["model"] == "unit-model"
    assert request["store"] is False
    assert request["response_format"]["mime_type"] == "application/json"


def test_incomplete_output_is_an_error() -> None:
    client, _ = _client_returning('{"lines": []}', status="incomplete")

    with pytest.raises(ValueError, match="incomplete"):
        asyncio.run(client.extract(b"data", "image/png"))


def test_malformed_draft_is_an_error() -> None:
    client, _ = _client_returning('{"manager_summary": "only"}')

    with pytest.raises(ValueError):
        asyncio.run(client.draft_dispute({"total_variance": "1.00"}))


def test_missing_key_is_a_permanent_error() -> None:
    with pytest.raises(GeminiNotConfiguredError) as caught:
        asyncio.run(GeminiMatchClient(None, "m").extract(b"data", "image/png"))

    assert not is_transient_gemini_error(caught.value)


@pytest.mark.parametrize(
    ("status", "transient"), [(429, True), (503, True), (400, False), (401, False)]
)
def test_status_classification(status, transient) -> None:
    request = httpx.Request("POST", "https://example.invalid")
    response = httpx.Response(status, request=request)
    error = APIError.generate(status, {}, "boom", response)

    assert is_transient_gemini_error(error) is transient


def test_timeouts_are_transient() -> None:
    assert is_transient_gemini_error(TimeoutError())
    assert is_transient_gemini_error(httpx.ReadTimeout("slow"))
