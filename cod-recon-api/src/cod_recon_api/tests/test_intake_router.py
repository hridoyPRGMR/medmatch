import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from cod_recon_api.intake import router as intake_router
from cod_recon_api.intake.gemini_client import GeminiIntakeClient
from cod_recon_api.intake.reconcile import SlipType
from cod_recon_api.intake.schemas import AnalyzeRequest, IntakeExtraction


def test_analyze_intake_persists_backend_classification(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    async def find_order(pool, tracking_code):
        assert tracking_code == "404"
        return {
            "id": 5,
            "tracking_code": "404",
            "cod_expected_amount": "1270.00",
            "delivery_charge": "70.00",
        }

    async def find_duplicate(pool, transaction_ref):
        assert transaction_ref is None

    async def persist(pool, intake, case):
        captured["intake"] = intake
        captured["case"] = case
        return {
            "case_id": 17,
            "intake_id": 23,
            "created_at": datetime.now(UTC),
        }

    monkeypatch.setattr(intake_router, "get_order_by_code", find_order)
    monkeypatch.setattr(intake_router, "get_duplicate_txn_ref", find_duplicate)
    monkeypatch.setattr(intake_router, "insert_intake_case", persist)
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=SimpleNamespace(
                    gemini_api_key=None,
                    gemini_model="unused-in-test",
                )
            )
        )
    )

    result = asyncio.run(
        intake_router.analyze_intake(
            AnalyzeRequest(message="Order #404, collected ৳1,200"),
            request,
            object(),
        )
    )

    assert result.case_id == 17
    assert result.intake_id == 23
    assert result.mismatch_type.value == "DELIVERY_CHARGE_MISMATCH"
    assert result.discrepancy_amount == 70
    assert captured["case"]["claimed_matches_gap"] is None
    assert captured["case"]["order_id"] == 5
    assert captured["intake"]["collected_amount_on_slip"] == 1200


def test_invalid_model_output_returns_gateway_error(monkeypatch) -> None:
    class InvalidOutputClient:
        def __init__(self, api_key, model):
            pass

        async def extract(self, *args):
            raise ValueError("invalid structured output")

    monkeypatch.setattr(intake_router, "GeminiIntakeClient", InvalidOutputClient)
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=SimpleNamespace(
                    gemini_api_key="configured",
                    gemini_model="unused-in-test",
                )
            )
        )
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            intake_router.analyze_intake(
                AnalyzeRequest(message="Order #402"),
                request,
                object(),
            )
        )
    assert error.value.status_code == 502


def test_duplicate_reference_is_saved_as_audit_case(monkeypatch) -> None:
    captured: dict[str, Any] = {}
    extraction = IntakeExtraction.model_validate(
        {
            "order_ref": "405",
            "slip": {
                "slip_type": SlipType.BKASH_SCREENSHOT,
                "amount_collected_bdt": "1500",
                "txn_ref": "TXN-TEST-405",
            },
        }
    )

    class StubClient:
        def __init__(self, *_args, **_kwargs):
            pass

        async def extract(self, *_args):
            return extraction

        async def draft_follow_up(self, facts):
            return GeminiIntakeClient._fallback_draft(facts)

    async def find_order(pool, tracking_code):
        assert tracking_code == "405"
        return {
            "id": 8,
            "tracking_code": "405",
            "cod_expected_amount": "1500.00",
            "delivery_charge": "80.00",
        }

    async def find_duplicate(pool, transaction_ref):
        assert transaction_ref == "TXN-TEST-405"
        return 23

    async def persist(pool, intake, case):
        captured["case"] = case
        return {
            "case_id": 24,
            "intake_id": 25,
            "created_at": datetime.now(UTC),
        }

    monkeypatch.setattr(intake_router, "GeminiIntakeClient", StubClient)
    monkeypatch.setattr(intake_router, "get_order_by_code", find_order)
    monkeypatch.setattr(intake_router, "get_duplicate_txn_ref", find_duplicate)
    monkeypatch.setattr(intake_router, "insert_intake_case", persist)
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=SimpleNamespace(
                    gemini_api_key="configured",
                    gemini_model="unused-in-test",
                )
            )
        )
    )

    result = asyncio.run(
        intake_router.analyze_intake(
            AnalyzeRequest(message="Duplicate test slip"),
            request,
            object(),
        )
    )

    assert result.mismatch_type.value == "DUPLICATE_TXN_REF"
    assert result.duplicate_of_intake_id == 23
    assert captured["case"]["duplicate_of_intake_id"] == 23
    assert result.follow_up_draft is not None
    assert result.follow_up_draft.tone == "AUDIT_ALERT"
