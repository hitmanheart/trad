"""
文件路径：tests/unit/zui/test_ai_trading_decision_data_service.py
文件名：test_ai_trading_decision_data_service.py
文件职责：验证交易计划页只消费同日、摘要闭合的 validated A 轨研究产物。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from zui.services.ai_trading_decision_data_service import (
    resolve_ai_trading_decision_research_view_for_date,
)

TRADERS = ("stable", "trend", "opportunistic", "explorer")
AS_OF_DATE = "2026-08-26"
FINGERPRINT = "a" * 64
REQUEST_ID = "atd_" + "b" * 32


def _dict(value: object) -> dict[str, object]:
    assert isinstance(value, Mapping)
    return dict(value)


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _digest(value: object) -> str:
    content = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _plan_root_digest(plan_root: Path) -> str:
    files = sorted(path for path in plan_root.glob("trading_plan_*.json") if path.is_file())
    return _digest(
        {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in files
        }
    )


def _write_selected_plan(
    *,
    research_root: Path,
    selection_source: str,
    execution_date: str,
    request_id: str,
    fingerprint: str,
    policy_version: str,
) -> None:
    plan_kind = "a_validated" if selection_source == "validated" else "a_fallback"
    relative_root = (
        Path("plans") / "A" / "validated" / AS_OF_DATE / request_id
        if selection_source == "validated"
        else Path("plans") / "A" / "fallback" / AS_OF_DATE
    )
    plan_root = research_root / relative_root
    shadow: dict[str, object] = {
        "schema_version": "ai_trading_decision_shadow_plan_v1",
        "as_of_date": AS_OF_DATE,
        "plan_kind": plan_kind,
        "immutable": True,
    }
    if selection_source == "validated":
        shadow.update(
            {
                "request_id": request_id,
                "ai_input_fingerprint": fingerprint,
                "policy_version": policy_version,
            }
        )
    plan: dict[str, object] = {
        "research_only": True,
        "track_id": "A",
        "shadow_plan": shadow,
        "plan_metadata": {
            "as_of_date": AS_OF_DATE,
            "plan_type": "research_shadow",
        },
        "signals": [
            {
                "symbol": _symbol(0),
                "owner_trader": "stable",
                "target_position": 0.05,
            }
        ],
        "trading_plan": {
            "status": "ready",
            "orders": [
                {
                    "action": "buy",
                    "action_type": "buy",
                    "symbol": _symbol(0),
                    "owner_trader": "stable",
                    "quantity": 100,
                    "value": 1000.0,
                }
            ],
        },
    }
    for trader in (*TRADERS, "final"):
        _write_json(plan_root / f"trading_plan_{trader}.json", plan)
    _write_json(
        research_root / "execution_selections" / "A" / f"{execution_date}.json",
        {
            "schema_version": "ai_trading_decision_execution_selection_v1",
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": AS_OF_DATE,
            "execution_date": execution_date,
            "selection_source": selection_source,
            "selected_plan_path": relative_root.as_posix(),
            "selected_plan_content_digest": _plan_root_digest(plan_root),
            "request_id": request_id,
            "ai_input_fingerprint": fingerprint,
            "policy_version": policy_version,
            "immutable": True,
        },
    )


def _symbol(index: int) -> str:
    return f"{index + 1:06d}.SZ"


def _formal_plan(as_of_date: str = AS_OF_DATE) -> dict[str, object]:
    return {
        "plan_metadata": {
            "as_of_date": as_of_date,
            "plan_type": "official",
        },
        "signals": [
            {
                "owner_trader": trader,
                "symbol": _symbol(index),
                "target_position": 0.05,
            }
            for index, trader in enumerate(TRADERS)
        ],
    }


def _seed_valid_bundle(tmp_path: Path) -> tuple[Path, Path]:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v3",
            "enabled": True,
            "policy_version": "policy-v1",
        },
    )
    compact_request: dict[str, object] = {
        "schema_version": "ai_trading_decision_compact_request_v3",
        "status": "ready",
        "track_id": "A",
        "research_only": True,
        "ai_input_fingerprint": FINGERPRINT,
        "decision_clock": {
            "as_of_date": AS_OF_DATE,
            "execution_date": "2026-08-27",
        },
        "model_input": {
            "traders": {
                trader: {
                    "policy_raw_target_rows": [
                        {
                            "symbol": _symbol(index),
                            "rl_target_position_seat_local": 0.1,
                            "rl_current_position_seat_local": 0.0,
                            "seat_to_account_position_scale": 0.25,
                        }
                    ],
                    "account": {"positions": []},
                    "eligible_symbols": [_symbol(index)],
                }
                for index, trader in enumerate(TRADERS)
            }
        },
    }
    response: dict[str, object] = {
        "schema_version": "trading_decision_v1",
        "ai_input_fingerprint": FINGERPRINT,
        "status": "ready",
        "external_evidence": [],
        "decisions_by_trader": {
            trader: {
                "status": "ready",
                "targets": [
                    {
                        "symbol": _symbol(index),
                        "target_position_seat_local": 0.2,
                        "reason_codes": ["raw_override"],
                        "evidence_refs": [
                            f"/model_input/traders/{trader}/policy_raw_target_rows/0"
                        ],
                    }
                ],
                "abstain_reason": None,
            }
            for index, trader in enumerate(TRADERS)
        },
    }
    target: dict[str, object] = {
        "schema_version": "ai_research_target_plan_v1",
        "track_id": "A",
        "research_only": True,
        "status": "ready",
        "ai_input_fingerprint": FINGERPRINT,
        "decision_clock": {"as_of_date": AS_OF_DATE},
        "seats": {
            trader: {
                "status": "accepted",
                "decision_source": "ai_trading_decision",
                "targets": [
                    {
                        "symbol": _symbol(index),
                        "target_position_seat_local": 0.2,
                    }
                ],
                "rejection_reasons": [],
            }
            for index, trader in enumerate(TRADERS)
        },
    }
    outbox: dict[str, object] = {
        "request_id": REQUEST_ID,
        "as_of_date": AS_OF_DATE,
        "ai_input_fingerprint": FINGERPRINT,
        "compact_request": compact_request,
    }
    outbox["outbox_sha256"] = _digest(outbox)
    _write_json(research_root / "outbox" / f"{REQUEST_ID}.json", outbox)

    candidate_root = research_root / "history" / AS_OF_DATE / REQUEST_ID
    _write_json(candidate_root / "response.validated.json", response)
    _write_json(candidate_root / "target_portfolio.json", target)
    _write_json(
        candidate_root / "manifest.json",
        {
            "schema_version": "ai_trading_decision_research_manifest_v1",
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": AS_OF_DATE,
            "validated_at": "2026-08-26T12:00:00+00:00",
            "policy_version": "policy-v1",
            "ai_input_fingerprint": FINGERPRINT,
            "outbox_sha256": outbox["outbox_sha256"],
            "response_sha256": _digest(response),
            "target_portfolio_sha256": _digest(target),
        },
    )
    _write_json(
        research_root / "inbox" / REQUEST_ID / "validator_receipt.json",
        {
            "schema_version": "ai_trading_decision_validator_receipt_v1",
            "status": "validated",
            "request_id": REQUEST_ID,
            "published_paths": {
                "manifest": (candidate_root / "manifest.json").as_posix(),
                "target": (candidate_root / "target_portfolio.json").as_posix(),
                "response": (candidate_root / "response.validated.json").as_posix(),
            },
        },
    )
    _write_selected_plan(
        research_root=research_root,
        selection_source="validated",
        execution_date="2026-08-27",
        request_id=REQUEST_ID,
        fingerprint=FINGERPRINT,
        policy_version="policy-v1",
    )
    return policy_path, research_root


def _resolve(tmp_path: Path, *, as_of_date: str = AS_OF_DATE) -> dict[str, object]:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    return resolve_ai_trading_decision_research_view_for_date(
        as_of_date=as_of_date,
        formal_plan=_formal_plan(as_of_date),
        policy_path=policy_path,
        research_root=research_root,
    )


def test_exact_date_validated_bundle_is_ready(tmp_path: Path) -> None:
    _seed_valid_bundle(tmp_path)

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    assert result["enabled"] is True
    assert result["research_only"] is True
    assert len(result["target_rows"]) == 4
    assert result["execution_date"] == "2026-08-27"
    assert _dict(result["selected_plan"])["track_id"] == "A"
    assert _dict(result["technical_difference"])["status"] == "ready"


def test_resolver_rejects_outbox_that_no_longer_matches_manifest(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    outbox_path = research_root / "outbox" / f"{REQUEST_ID}.json"
    outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
    assert isinstance(outbox, dict)
    compact = _dict(outbox["compact_request"])
    model_input = _dict(compact["model_input"])
    traders = _dict(model_input["traders"])
    stable = _dict(traders["stable"])
    raw_rows = stable["policy_raw_target_rows"]
    assert isinstance(raw_rows, list)
    stable_raw = _dict(raw_rows[0])
    stable_raw["rl_target_position_seat_local"] = 0.3
    raw_rows[0] = stable_raw
    stable["policy_raw_target_rows"] = raw_rows
    traders["stable"] = stable
    model_input["traders"] = traders
    compact["model_input"] = model_input
    outbox["compact_request"] = compact
    outbox.pop("outbox_sha256")
    outbox["outbox_sha256"] = _digest(outbox)
    _write_json(outbox_path, outbox)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_manifest_outbox_digest_mismatch" in result["blockers"]


def test_resolver_never_uses_previous_date_history(tmp_path: Path) -> None:
    _seed_valid_bundle(tmp_path)

    result = _resolve(tmp_path, as_of_date="2026-08-27")

    assert result["status"] == "unavailable"
    assert result["blockers"] == ["ai_exact_date_history_missing"]


def test_disabled_policy_hides_research_view(tmp_path: Path) -> None:
    policy_path, _ = _seed_valid_bundle(tmp_path)
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    assert isinstance(policy, dict)
    policy["enabled"] = False
    _write_json(policy_path, policy)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert result["enabled"] is False
    assert result["blockers"] == ["ai_policy_disabled"]


def test_target_digest_tamper_is_rejected(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    target_path = research_root / "history" / AS_OF_DATE / REQUEST_ID / "target_portfolio.json"
    target = json.loads(target_path.read_text(encoding="utf-8"))
    assert isinstance(target, dict)
    target["status"] = "partial"
    _write_json(target_path, target)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_target_digest_mismatch" in result["blockers"]


def test_validator_rejection_is_not_displayed_as_validated_a_plan(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    receipt_path = research_root / "inbox" / REQUEST_ID / "validator_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert isinstance(receipt, dict)
    receipt["status"] = "rejected"
    _write_json(receipt_path, receipt)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"


def test_sealed_fallback_is_explicitly_non_ai(tmp_path: Path) -> None:
    """A sealed fallback is visible for continuity but never as a valid AI plan."""
    policy_path, research_root = _seed_valid_bundle(tmp_path)
    history_root = research_root / "history" / AS_OF_DATE
    for child in list(history_root.iterdir()):
        if child.is_dir():
            for nested in child.iterdir():
                nested.unlink()
            child.rmdir()
    _write_selected_plan(
        research_root=research_root,
        selection_source="fallback",
        execution_date="2026-08-27",
        request_id=REQUEST_ID,
        fingerprint=FINGERPRINT,
        policy_version="policy-v1",
    )

    result = _resolve(tmp_path)

    assert result["status"] == "fallback"
    assert result["enabled"] is False
    assert result["selection_source"] == "fallback"
    assert result["ai_call_valid"] is False
    assert result["fallback_used"] is True
    assert result["target_rows"] == []
    assert _dict(result["selected_plan"])["track_id"] == "A"


def test_unsealed_validated_target_is_not_displayed_as_business_plan(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    (research_root / "execution_selections" / "A" / "2026-08-27.json").unlink()

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_execution_selection_missing_or_invalid" in result["blockers"]


def test_non_a_target_is_rejected_even_with_matching_digest(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    candidate_root = research_root / "history" / AS_OF_DATE / REQUEST_ID
    target_path = candidate_root / "target_portfolio.json"
    manifest_path = candidate_root / "manifest.json"
    target = json.loads(target_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert isinstance(target, dict)
    assert isinstance(manifest, dict)
    target["track_id"] = "R"
    manifest["target_portfolio_sha256"] = _digest(target)
    _write_json(target_path, target)
    _write_json(manifest_path, manifest)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_target_boundary_invalid" in result["blockers"]
