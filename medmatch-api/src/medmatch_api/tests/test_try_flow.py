"""Test-your-own-invoice: every planted scenario must trigger its own rule."""

from datetime import date
from types import SimpleNamespace
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from medmatch_api.config import Settings
from medmatch_api.invoices import repo
from medmatch_api.invoices.scenarios import Scenario, build_scenario
from medmatch_api.invoices.schemas import DisputeDraft
from medmatch_api.main import app
from medmatch_api.tests.factories import invoice, invoice_line, procurement

TODAY = date(2026, 12, 30)
EXPECTED = {
    "match": "MATCHED",
    "overcharged": "RATE_VARIANCE",
    "short_delivery": "SHORT_QUANTITY",
    "missing_bonus": "MISSING_BONUS_UNITS",
    "missing_discount": "VAT_OR_DISCOUNT_MISMATCH",
    "short_expiry": "SHORT_EXPIRY_BATCH",
    "duplicate": "DUPLICATE_INVOICE_REF",
}


class FakeGemini:
    def __init__(self, error=None) -> None:
        self.error = error

    async def extract(self, document, mime_type):
        if self.error:
            raise self.error
        return invoice()

    async def draft_dispute(self, facts):
        return DisputeDraft(manager_summary="s", email_subject="q", email_body="b")


@pytest.fixture
def client():
    app.state.settings = Settings(_env_file=None, worker_retry_base_seconds=0.001)
    app.state.gemini = FakeGemini()
    return TestClient(app)


def run(client, extracted, scenario):
    generated = client.post(
        "/api/try/scenario",
        json={
            "invoice": extracted.model_dump(),
            "scenario": scenario,
            "received_date": TODAY.isoformat(),
        },
    ).json()
    generated.pop("changes")
    response = client.post("/api/try/match", json=generated)
    assert response.status_code == 200, response.text
    return response.json()


def test_every_scenario_is_covered() -> None:
    assert set(get_args(Scenario)) == set(EXPECTED)


@pytest.mark.parametrize(("scenario", "expected"), EXPECTED.items())
def test_scenario_triggers_only_its_rule(client, scenario, expected) -> None:
    result = run(client, invoice(), scenario)

    assert result["mismatch_type"] == expected
    assert result["review_flags"] == ([] if scenario == "match" else [expected])
    assert (result["dispute_email_body"] is None) == (scenario == "match")


def test_lines_without_sku_or_expiry_still_work(client) -> None:
    bare = invoice([invoice_line(sku=None, expiry_date=None, batch_no=None)])

    assert run(client, bare, "match")["mismatch_type"] == "MATCHED"
    assert run(client, bare, "short_expiry")["mismatch_type"] == "SHORT_EXPIRY_BATCH"


def test_unreadable_values_are_left_blank_not_guessed() -> None:
    generated = build_scenario(
        invoice([invoice_line(qty=None, unit_rate="1?")]), "match", TODAY
    )

    assert generated.po_lines[0].ordered_qty is None
    assert generated.po_lines[0].unit_rate is None
    assert generated.grn_lines[0].received_qty is None


def upload(client, data=b"%PDF-1.4"):
    return client.post("/api/try/extract", files={"file": ("a.pdf", data)})


def test_extract_returns_fields_without_saving(client) -> None:
    app.state.storage = SimpleNamespace()  # any storage call would fail

    assert upload(client).json()["invoice_ref"] == "INV-001"
    assert upload(client, b"<html>").status_code == 422


@pytest.mark.parametrize(
    ("error", "status"), [(TimeoutError(), 503), (ValueError("bad"), 422)]
)
def test_extract_errors(client, error, status) -> None:
    app.state.gemini = FakeGemini(error)

    assert upload(client).status_code == status


@pytest.mark.parametrize("seeded", [False, True])
def test_sample_run_is_repeatable_and_saves_nothing(
    client, monkeypatch, seeded
) -> None:
    async def find_procurement(pool, po_number, grn_number, vendor_code=None):
        return procurement(), ""

    async def is_seeded_ref(pool, scope, ref):
        return seeded

    async def forbidden(*args, **kwargs):
        raise AssertionError("a sample run must not write")

    monkeypatch.setattr(repo, "find_procurement", find_procurement)
    monkeypatch.setattr(repo, "is_seeded_ref", is_seeded_ref)
    for name in ("claim_invoice_ref", "create_invoice_job", "save_blob"):
        monkeypatch.setattr(repo, name, forbidden)
    app.state.db_pool = object()
    files = {"file": ("s.pdf", b"%PDF-1.4 sample", "application/pdf")}

    first, second = (client.post("/api/try/sample", files=files) for _ in "ab")

    assert first.status_code == 200, first.text
    assert first.json() == second.json()
    expected = "DUPLICATE_INVOICE_REF" if seeded else "MATCHED"
    assert first.json()["mismatch_type"] == expected


def test_impossible_percentage_is_left_blank(client) -> None:
    bad = invoice([invoice_line(vat_percent="205")])

    draft = build_scenario(bad, "match", TODAY)

    assert draft.po_lines[0].vat_percent is None
    assert "above 100%" in draft.changes[-1]
