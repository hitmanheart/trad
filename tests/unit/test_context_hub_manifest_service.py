"""
文件路径：tests/unit/test_context_hub_manifest_service.py
文件名：test_context_hub_manifest_service.py
文件职责：保护 AI 统一资料总目录服务的最小契约，避免后续退化成复制正文或平行正式事实。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, get_args, get_type_hints

from zservices.preflight import context_hub_manifest_service
from zservices.preflight.context_hub_manifest_service import generate_context_hub_manifest
from zservices.preflight.formal_team_snapshot_guard import is_formal_team_snapshot_payload
from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_payload(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_context_hub_manifest_keeps_typed_readout_boundaries() -> None:
    module_hints = get_type_hints(context_hub_manifest_service)
    asset_specs_hint = module_hints["_ASSET_SPECS"]
    assert get_args(asset_specs_hint)[0] is context_hub_manifest_service.ContextHubAssetSpec

    build_assets_return = get_type_hints(context_hub_manifest_service._build_assets)["return"]
    asset_rows_hint = get_args(build_assets_return)[0]
    assert get_args(asset_rows_hint)[0] is context_hub_manifest_service.ContextHubAssetRow

    topic_payload_hints = get_type_hints(context_hub_manifest_service._build_topic_payloads)
    topic_assets_hint = topic_payload_hints["assets"]
    topic_payloads_return = topic_payload_hints["return"]
    assert get_args(topic_assets_hint)[0] is context_hub_manifest_service.ContextHubAssetRow
    assert get_args(topic_payloads_return)[0] is context_hub_manifest_service.ContextHubTopicPayload


def test_rl_training_homogeneity_history_matches_batch_writer() -> None:
    spec = next(item for item in context_hub_manifest_service._ASSET_SPECS if item["key"] == "rl_training_homogeneity")

    assert spec["snapshot_path"] == Path("tmp") / "rl_training_homogeneity_last.json"
    assert spec["history_dir"] == Path("tmp") / "rl_training_homogeneity"


def test_context_hub_rejects_research_team_snapshot_as_formal_asset(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "context_hub"
    _write_json(
        input_root / "team_account_exposure_last.json",
        {
            "inputs": {
                "account_source": "ssot(/app/ai_trading/runtime/replay/runs/demo/accounts/A)",
                "account_snapshot_path": "ai_trading/runtime/replay/runs/demo/accounts/A/snapshot.json",
            }
        },
    )
    _write_json(
        input_root / "team_seat_budget_last.json",
        {
            "inputs": {
                "account_source": "research(compare_sandbox)",
                "account_snapshot_path": "ai_trading/runtime/replay/runs/demo/accounts/A/snapshot.json",
            }
        },
    )

    manifest = generate_context_hub_manifest(
        input_root=input_root,
        output_root=output_root,
        write=False,
        resolve_current_fair25d=False,
    )

    assets = {str(row["key"]): row for row in manifest["assets"]}
    assert assets["team_account_exposure"]["exists"] is False
    assert assets["team_seat_budget"]["exists"] is False


def test_context_hub_accepts_formal_team_snapshot(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "context_hub"
    formal_payload = {
        "inputs": {
            "account_source": "ssot(runtime_data/accounting)",
            "account_snapshot_path": "runtime_data/accounting/account_snapshot_last.json",
        }
    }
    _write_json(input_root / "team_account_exposure_last.json", formal_payload)
    _write_json(input_root / "team_seat_budget_last.json", formal_payload)

    manifest = generate_context_hub_manifest(
        input_root=input_root,
        output_root=output_root,
        write=False,
        resolve_current_fair25d=False,
    )

    assets = {str(row["key"]): row for row in manifest["assets"]}
    assert assets["team_account_exposure"]["exists"] is True
    assert assets["team_seat_budget"]["exists"] is True


def test_formal_team_snapshot_guard_requires_exact_accounting_path_boundary() -> None:
    valid_payloads = [
        {
            "inputs": {
                "account_source": "ssot(runtime_data/accounting)",
                "account_snapshot_path": "runtime_data/accounting/account_snapshot_last.json",
            }
        },
        {
            "inputs": {
                "account_source": "ssot(/app/runtime_data/accounting)",
                "account_snapshot_path": "/app/runtime_data/accounting/account_snapshot_last.json",
            }
        },
        {
            "inputs": {
                "account_source": "ssot(runtime_data/accounting)",
                "account_snapshot_path": (
                    "runtime_data/accounting/account_snapshot_history/"
                    "2026-08-31_account_snapshot.json"
                ),
            }
        },
        {
            "inputs": {
                "account_source": "ssot(runtime_data/accounting)",
                "seat_ledger_path": "runtime_data/accounting/seat_ledger_last.json",
            }
        },
    ]
    invalid_payloads = [
        {
            "inputs": {
                "account_source": "ssot(/fake/runtime_data/accounting)",
                "account_snapshot_path": "/fake/runtime_data/accounting/account_snapshot_last.json",
            }
        },
        {
            "inputs": {
                "account_source": "ssot(runtime_data/accounting_replay)",
                "account_snapshot_path": "runtime_data/accounting_replay/account_snapshot_last.json",
            }
        },
        {
            "inputs": {
                "account_source": "ssot(ai_trading/runtime/replay/runs/demo/runtime_data/accounting)",
                "account_snapshot_path": (
                    "ai_trading/runtime/replay/runs/demo/runtime_data/accounting/"
                    "account_snapshot_last.json"
                ),
            }
        },
        {
            "inputs": {
                "account_source": "ssot(runtime_data/accounting)",
                "account_snapshot_path": "runtime_data/accounting/../replay/account_snapshot.json",
            }
        },
        {
            "inputs": {
                "account_source": "ssot(runtime_data/accounting)",
                "account_snapshot_path": "archive/runtime_data/accounting/account_snapshot_last.json",
            }
        },
    ]

    assert all(
        is_formal_team_snapshot_payload(key="team_account_exposure", payload=payload)
        for payload in valid_payloads
    )
    assert all(
        not is_formal_team_snapshot_payload(key="team_account_exposure", payload=payload)
        for payload in invalid_payloads
    )


def test_formal_team_snapshot_guard_rejects_mismatched_artifact_paths() -> None:
    payload = {
        "inputs": {
            "account_source": "ssot(runtime_data/accounting)",
            "account_snapshot_path": "runtime_data/accounting/account_snapshot_last.json",
        },
        "artifacts": {
            "last_path": "ai_trading/runtime/replay/runs/demo/reports/team_account_exposure/team_account_exposure_last.json",
            "history_path": "runtime_data/team_account_exposure_history/2026-08-31_team_account_exposure.json",
        },
    }
    assert not is_formal_team_snapshot_payload(key="team_account_exposure", payload=payload)

    valid = dict(payload)
    valid["artifacts"] = {
        "last_path": "runtime_data/team_account_exposure_last.json",
        "history_path": "runtime_data/team_account_exposure_history/2026-08-31_team_account_exposure.json",
    }
    assert is_formal_team_snapshot_payload(key="team_account_exposure", payload=valid)

    for field, value in (
        ("last_path", "archive/runtime_data/team_account_exposure_last.json"),
        (
            "history_path",
            "archive/runtime_data/team_account_exposure_history/2026-08-31_team_account_exposure.json",
        ),
    ):
        invalid_artifact = dict(valid)
        invalid_artifact["artifacts"] = dict(valid["artifacts"])
        invalid_artifact["artifacts"][field] = value
        assert not is_formal_team_snapshot_payload(
            key="team_account_exposure", payload=invalid_artifact
        )


def test_formal_team_snapshot_guard_rejects_non_snapshot_account_filename() -> None:
    payload = {
        "inputs": {
            "account_source": "ssot(runtime_data/accounting)",
            "account_snapshot_path": "runtime_data/accounting/evil.json",
        }
    }
    assert not is_formal_team_snapshot_payload(key="team_account_exposure", payload=payload)


def test_formal_team_snapshot_guard_rejects_replay_loaded_path_even_with_formal_payload() -> None:
    payload = {
        "inputs": {
            "account_source": "ssot(runtime_data/accounting)",
            "account_snapshot_path": "runtime_data/accounting/account_snapshot_last.json",
        }
    }
    assert is_formal_team_snapshot_payload(
        key="team_account_exposure",
        payload=payload,
        loaded_path="runtime_data/team_account_exposure_last.json",
    )
    assert not is_formal_team_snapshot_payload(
        key="team_account_exposure",
        payload=payload,
        loaded_path="ai_trading/runtime/replay/runs/demo/reports/team_account_exposure/team_account_exposure_last.json",
    )
    assert not is_formal_team_snapshot_payload(
        key="team_account_exposure",
        payload=payload,
        loaded_path="archive/runtime_data/team_account_exposure_last.json",
    )


def test_context_hub_rejects_formal_source_with_replay_snapshot_path(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "context_hub"
    payload = {
        "inputs": {
            "account_source": "ssot(runtime_data/accounting)",
            "account_snapshot_path": "ai_trading/runtime/replay/runs/demo/accounts/A/snapshot.json",
        }
    }
    _write_json(input_root / "team_account_exposure_last.json", payload)
    _write_json(input_root / "team_seat_budget_last.json", payload)

    manifest = generate_context_hub_manifest(
        input_root=input_root,
        output_root=output_root,
        write=False,
        resolve_current_fair25d=False,
    )

    assets = {str(row["key"]): row for row in manifest["assets"]}
    assert assets["team_account_exposure"]["exists"] is False
    assert assets["team_seat_budget"]["exists"] is False


def test_generate_context_hub_manifest_writes_master_and_topic_indexes(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "context_hub"
    reports_root = tmp_path / "reports" / "trader_plans"
    reports_root.mkdir(parents=True, exist_ok=True)
    (input_root / "training_runs").mkdir(parents=True, exist_ok=True)

    _write_json(input_root / "trading_plan_offline_eval_last.json", {"as_of_date": "2026-04-03"})
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": "2026-04-03"})
    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-04-03"}},
    )
    _write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-04-03"})
    _write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-04-03"})
    _write_json(input_root / "paper_trading_last.json", {"review_request": {"as_of_date": "2026-04-03"}})
    _write_json(
        input_root / "trading_policy_tuning_last.json",
        {"window_end": "2026-04-03", "generated_at": "2026-04-03T10:00:00+00:00"},
    )
    _write_json(
        input_root / "local_market_data_preflight_last.json",
        {"window_end": "2026-04-03", "generated_at": "2026-04-03T11:00:00+00:00"},
    )
    _write_json(
        input_root / "stock_selector_registry__global.json",
        {
            "current": {
                "updated_at": "2026-04-03T12:00:00+00:00",
                "metadata": {"manifest_as_of_date": "2026-04-03"},
            }
        },
    )
    _write_json(
        input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {"as_of_date": "2026-04-03", "generated_at": "2026-04-03T12:20:00+00:00", "status": "ok"},
    )
    _write_json(
        input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {"as_of_date": "2026-04-03", "generated_at": "2026-04-03T12:21:00+00:00", "status": "ok"},
    )
    _write_json(
        input_root / "tmp" / "structure_intent_fullscope" / "structure_intent_manifest_last.json",
        {
            "generated_at": "2026-04-03T12:22:00+00:00",
            "status": "ready",
            "mode": "phase1b_scores",
            "latest_trade_date": "2026-04-03",
            "data_window_end": "2026-04-03",
            "phase1c_allowed": True,
        },
    )
    _write_json(
        input_root / "stock_selection_quality_last.json",
        {
            "as_of_date": "2026-04-03",
            "generated_at": "2026-04-03T12:30:00+00:00",
            "source": "candidate_history_live_scores",
        },
    )
    _write_json(
        input_root / "rl_attribution_last.json",
        {"as_of_date": "2026-04-03", "generated_at": "2026-04-03T12:35:00+00:00", "status": "ok"},
    )
    _write_json(
        input_root / "profit_path_diagnostics_last.json",
        {"as_of_date": "2026-04-03", "generated_at": "2026-04-03T12:36:00+00:00", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_quality_weekly_rollup_last.json",
        {"as_of_date": "2026-04-03", "generated_at": "2026-04-03T13:00:00+00:00", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_quality_regime_slice_last.json",
        {"as_of_date": "2026-04-03", "generated_at": "2026-04-03T13:30:00+00:00", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_factor_governance_last.json",
        {"as_of_date": "2026-04-03", "generated_at": "2026-04-03T13:40:00+00:00", "status": "ok"},
    )
    _write_payload(
        input_root / "training_history.json",
        [
            {
                "as_of_date": "2026-04-03",
                "run_id": "rl_stable_001",
                "status": "finished",
            }
        ],
    )

    cwd = Path.cwd()
    try:
        os.chdir(tmp_path)
        manifest = generate_context_hub_manifest(
            input_root=input_root.relative_to(tmp_path),
            output_root=output_root.relative_to(tmp_path),
            write=True,
            resolve_current_fair25d=False,
        )
    finally:
        os.chdir(cwd)

    assert manifest["status"] == "ok"
    assert manifest["read_only"] is True
    assert manifest["as_of_date"] == "2026-04-03"
    assert manifest["topic_order"][:4] == ["evaluation", "governance", "policy", "review"]
    assert manifest["missing_required_assets"] == []
    assert manifest["topic_indexes"][0]["topic"] == "evaluation"
    assert manifest["topic_indexes"][2]["topic"] == "policy"
    assert manifest["topic_indexes"][3]["topic"] == "review"
    assert manifest["reference_roots"][0]["exists"] is True
    assert manifest["reference_roots"][1]["exists"] is True
    assert "question_guides" not in manifest
    training_index = next(item for item in manifest["topic_indexes"] if item["topic"] == "training")
    policy_index = next(item for item in manifest["topic_indexes"] if item["topic"] == "policy")
    selector_index = next(item for item in manifest["topic_indexes"] if item["topic"] == "selector")
    data_quality_index = next(item for item in manifest["topic_indexes"] if item["topic"] == "data_quality")
    assert training_index["available_asset_count"] == 7
    assert policy_index["available_asset_count"] == 1
    assert selector_index["available_asset_count"] == 4
    assert data_quality_index["available_asset_count"] == 1
    assert training_index["latest_asset_updated_at"]
    training_asset = next(item for item in manifest["assets"] if item["key"] == "training_history")
    quality_asset = next(item for item in manifest["assets"] if item["key"] == "stock_selection_quality")
    rl_attribution_asset = next(item for item in manifest["assets"] if item["key"] == "rl_attribution")
    profit_path_asset = next(item for item in manifest["assets"] if item["key"] == "profit_path_diagnostics")
    weekly_rollup_asset = next(item for item in manifest["assets"] if item["key"] == "stock_selection_quality_weekly_rollup")
    regime_slice_asset = next(item for item in manifest["assets"] if item["key"] == "stock_selection_quality_regime_slice")
    factor_governance_asset = next(item for item in manifest["assets"] if item["key"] == "stock_selection_factor_governance")
    selector_asset = next(item for item in manifest["assets"] if item["key"] == "stock_selector_registry")
    style_fit_asset = next(item for item in manifest["assets"] if item["key"] == "style_fit_shadow_report")
    held_action_asset = next(item for item in manifest["assets"] if item["key"] == "held_action_score_report")
    structure_intent_asset = next(item for item in manifest["assets"] if item["key"] == "structure_intent_report")
    policy_asset = next(item for item in manifest["assets"] if item["key"] == "trading_policy_tuning")
    assert training_asset["payload_kind"] == "list"
    assert training_asset["file_size_bytes"] > 0
    assert training_asset["updated_at"]
    assert training_asset["window_end"] == "2026-04-03"
    assert quality_asset["as_of_date"] == "2026-04-03"
    assert quality_asset["rootcause_layers"] == ["upstream_selection"]
    assert rl_attribution_asset["as_of_date"] == "2026-04-03"
    assert "training_behavior" in rl_attribution_asset["rootcause_layers"]
    assert profit_path_asset["as_of_date"] == "2026-04-03"
    assert profit_path_asset["rootcause_layers"] == [
        "formal_evaluation",
        "upstream_selection",
        "posterior_sizing",
        "team_gate",
        "execution_constraints",
    ]
    assert quality_asset["history_dir"].endswith("runtime_data/stock_selection_quality_history")
    assert weekly_rollup_asset["as_of_date"] == "2026-04-03"
    assert regime_slice_asset["as_of_date"] == "2026-04-03"
    assert factor_governance_asset["as_of_date"] == "2026-04-03"
    assert selector_asset["as_of_date"] == "2026-04-03"
    assert style_fit_asset["as_of_date"] == "2026-04-03"
    assert style_fit_asset["rootcause_layers"] == ["upstream_selection"]
    assert held_action_asset["as_of_date"] == "2026-04-03"
    assert held_action_asset["rootcause_layers"] == ["upstream_selection", "execution_constraints"]
    assert structure_intent_asset["as_of_date"] == "2026-04-03"
    assert structure_intent_asset["rootcause_layers"] == ["upstream_selection"]
    assert policy_asset["window_end"] == "2026-04-03"
    assert (output_root / "manifest" / "context_hub_last.json").exists()
    assert (output_root / "review" / "review_index_last.json").exists()
    assert (output_root / "training" / "training_index_last.json").exists()
    assert (output_root / "policy" / "policy_index_last.json").exists()
    assert (output_root / "selector" / "selector_index_last.json").exists()
    assert (output_root / "data_quality" / "data_quality_index_last.json").exists()
    assert not (input_root / "manifest" / "context_hub_last.json").exists()


def test_generate_context_hub_manifest_marks_missing_required_assets(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "context_hub"

    _write_json(input_root / "trading_plan_offline_eval_last.json", {"as_of_date": "2026-04-03"})

    manifest = generate_context_hub_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )

    assert manifest["status"] == "missing_required_assets"
    assert manifest["missing_required_assets"] == [
        "review_case_pack",
        "review_memory",
        "strategy_quality",
        "promotion_evidence",
    ]
    assert any(item["key"] == "stock_selection_quality" for item in manifest["assets"])
    assert (output_root / "manifest" / "context_hub_last.json").exists()
    assert (output_root / "evaluation" / "evaluation_index_last.json").exists()


def test_context_hub_top_level_as_of_date_uses_newest_asset(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "context_hub"
    # The first asset is older than a later review asset; registry ordering
    # must not determine the aggregate manifest date.
    _write_json(input_root / "trading_plan_offline_eval_last.json", {"as_of_date": "2026-08-26"})
    _write_json(input_root / "review" / "review_case_pack_last.json", {"as_of_date": "2026-08-31"})
    _write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-08-31"})
    _write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-08-31"})
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": "2026-08-31"})

    manifest = generate_context_hub_manifest(
        input_root=input_root,
        output_root=output_root,
        write=False,
        resolve_current_fair25d=False,
    )

    assert manifest["as_of_date"] == "2026-08-31"


def test_context_hub_keeps_unavailable_current_fair25d_as_optional_context(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "context_hub"

    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": "2026-04-03"})
    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-04-03"}},
    )
    _write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-04-03"})
    _write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-04-03"})

    manifest = generate_context_hub_manifest(
        input_root=input_root,
        output_root=output_root,
        write=False,
        resolve_current_fair25d=False,
    )

    offline_eval = next(item for item in manifest["assets"] if item["key"] == "trading_plan_offline_eval")
    assert manifest["status"] == "ok"
    assert manifest["missing_required_assets"] == []
    assert offline_eval["required"] is False
    assert offline_eval["exists"] is False
    assert manifest["input_sources"]["trading_plan_offline_eval"] is None
