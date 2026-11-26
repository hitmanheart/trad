"""
文件路径：tests/unit/test_evidence_chain_freshness_service.py
文件名：test_evidence_chain_freshness_service.py
文件职责：保护赚钱证据链窗口新鲜度检查的只读口径、阻断识别和默认输出路径。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_type_hints

import pytest

from zservices.preflight.evidence_chain_freshness_service import (
    _asset_node,
    _build_next_action,
    _build_post_adopt_freshness,
    _extract_registry_current,
    generate_evidence_chain_freshness_report,
)
from zservices.preflight.profit_path_diagnostics_service import (
    OUT_LAST_RELATIVE_PATH as PROFIT_PATH_OUT_LAST_RELATIVE_PATH,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _asset_by_key(report: dict[str, object], key: str) -> dict[str, object]:
    for item in _require_object_rows(report["assets"]):
        if item.get("key") == key:
            return item
    raise AssertionError(f"asset missing: {key}")


def _write_plan(path: Path, as_of_date: str) -> None:
    _write_json(
        path / "reports" / "trader_plans" / as_of_date / "trading_plan_final.json",
        {"window_end": as_of_date, "plan_metadata": {"as_of_date": as_of_date}},
    )


def _write_final_only_plan(path: Path, as_of_date: str) -> None:
    _write_json(
        path / "reports" / "trader_plans" / as_of_date / "trading_plan_final.json",
        {"window_end": as_of_date, "plan_metadata": {"as_of_date": as_of_date}},
    )


def _write_required_evidence(path: Path, window_end: str) -> None:
    _write_json(path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": window_end})
    _write_json(
        path / "runtime_data" / "promotion_evidence_last.json",
        {"inputs": {"offline_eval_window_end": window_end}, "generated_at": "2026-04-24T10:00:00+00:00"},
    )
    _write_json(path / "runtime_data" / PROFIT_PATH_OUT_LAST_RELATIVE_PATH, {"window_end": window_end})


def test_evidence_chain_freshness_payload_contracts_are_typed(tmp_path: Path) -> None:
    registry_hints = get_type_hints(_extract_registry_current)
    asset_hints = get_type_hints(_asset_node)
    next_action_hints = get_type_hints(_build_next_action)
    post_adopt_hints = get_type_hints(_build_post_adopt_freshness)
    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "selector_v2",
                "updated_at": "2026-04-24T09:10:52",
                "metadata": {"manifest_path": "runtime_data/models/selector_v2.json"},
            }
        },
    )
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"window_end": "2026-04-23"})

    registry = _extract_registry_current(tmp_path / "runtime_data")
    asset = _asset_node(
        key="promotion_evidence",
        snapshot_path=tmp_path / "runtime_data" / "promotion_evidence_last.json",
        required=True,
        target_window_end="2026-04-24",
    )
    next_action = _build_next_action([asset], latest_plan_date="2026-04-24")
    post_adopt = _build_post_adopt_freshness(
        registry_current=registry,
        latest_plan_date="2026-04-24",
        latest_selection_date="2026-04-24",
        latest_plan_selector_version_id="selector_v2",
        latest_selection_selector_version_id="selector_v2",
    )

    assert registry_hints["return"].__name__ == "RegistryCurrent"
    assert asset_hints["return"].__name__ == "EvidenceChainAssetNode"
    assert next_action_hints["return"].__name__ == "EvidenceChainNextAction"
    assert post_adopt_hints["return"].__name__ == "PostAdoptFreshness"
    assert registry["version_id"] == "selector_v2"
    assert asset["status"] == "stale_vs_latest_plan"
    assert next_action["action"] == "refresh_promotion_evidence"
    assert post_adopt["status"] == "aligned_with_registry_current"
    assert post_adopt["refresh_plan"]["status"] == "not_executed"


def test_ignores_retired_offline_eval_when_it_lags_latest_plan(tmp_path: Path) -> None:
    _write_plan(tmp_path, "2026-04-23")
    _write_required_evidence(tmp_path, "2026-04-20")

    report = generate_evidence_chain_freshness_report(
        input_root=tmp_path / "runtime_data",
        output_root=tmp_path / "runtime_data" / "test",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert report["status"] == "stale_required_evidence"
    assert report["latest_plan_window_end"] == "2026-04-23"
    summary = _require_object(report["summary"])
    assert all(
        item.get("key") != "trading_plan_offline_eval"
        for item in _require_object_rows(report["assets"])
    )
    assert all(
        not item.startswith("trading_plan_offline_eval_")
        for item in _require_texts(summary["required_blockers"])
    )
    assert _require_object(summary["next_refresh_action"])["action"] == "refresh_promotion_evidence"


def test_reports_ok_when_required_evidence_matches_latest_plan(tmp_path: Path) -> None:
    _write_plan(tmp_path, "2026-04-23")
    _write_required_evidence(tmp_path, "2026-04-23")

    report = generate_evidence_chain_freshness_report(
        input_root=tmp_path / "runtime_data",
        output_root=tmp_path / "runtime_data" / "test",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert report["status"] == "ok"
    summary = _require_object(report["summary"])
    assert _require_texts(summary["required_blockers"]) == []
    assert _require_object(summary["next_refresh_action"])["action"] == "no_action"


def test_optional_profit_path_diagnostics_does_not_block_formal_chain(tmp_path: Path) -> None:
    _write_plan(tmp_path, "2026-04-23")
    _write_required_evidence(tmp_path, "2026-04-23")
    (tmp_path / "runtime_data" / PROFIT_PATH_OUT_LAST_RELATIVE_PATH).unlink()

    report = generate_evidence_chain_freshness_report(
        input_root=tmp_path / "runtime_data",
        output_root=tmp_path / "runtime_data" / "test",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    profit = _asset_by_key(report, "profit_path_diagnostics")
    assert profit["required"] is False
    assert profit["status"] == "missing_optional"
    assert report["status"] == "ok"
    summary = _require_object(report["summary"])
    assert _require_object(summary["next_refresh_action"])["action"] == "no_action"


def test_latest_plan_date_accepts_final_only_current_formal_plan(tmp_path: Path) -> None:
    _write_final_only_plan(tmp_path, "2026-04-23")
    _write_required_evidence(tmp_path, "2026-04-23")

    report = generate_evidence_chain_freshness_report(
        input_root=tmp_path / "runtime_data",
        output_root=tmp_path / "runtime_data" / "test",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert report["status"] == "ok"
    assert report["latest_plan_window_end"] == "2026-04-23"
    latest_plan_asset = _asset_by_key(report, "latest_trading_plan")
    assert _require_text(latest_plan_asset["snapshot_path"]).endswith("/trading_plan_final.json")


def test_default_write_goes_to_runtime_data_test_without_formal_latest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_plan(tmp_path, "2026-04-23")
    _write_required_evidence(tmp_path, "2026-04-23")

    report = generate_evidence_chain_freshness_report(write=True)

    test_last = Path("runtime_data/test/evaluation/evidence_chain_freshness_last.json")
    formal_last = Path("runtime_data/evidence_chain_freshness_last.json")
    assert _require_object(report["artifacts"])["last_path"] == test_last.as_posix()
    assert test_last.exists()
    assert not formal_last.exists()


def test_marks_latest_plan_stale_when_selector_registry_moved_after_plan(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {"current": {"version_id": "selector_v2"}},
    )
    _write_json(
        tmp_path / "reports" / "trader_plans" / "2026-04-23" / "trading_plan_final.json",
        {
            "window_end": "2026-04-23",
            "plan_metadata": {
                "as_of_date": "2026-04-23",
                "stock_selection": {"stock_selector_version_id": "selector_v1"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selection_history" / "2026-04-23_stock_selection_by_trader.json",
        {"as_of_date": "2026-04-23", "stock_selector_version_id": "selector_v1"},
    )
    _write_required_evidence(tmp_path, "2026-04-23")

    report = generate_evidence_chain_freshness_report(
        input_root=tmp_path / "runtime_data",
        output_root=tmp_path / "runtime_data" / "test",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert report["status"] == "stale_required_evidence"
    assert report["latest_stock_selector_registry_version_id"] == "selector_v2"
    assert _asset_by_key(report, "latest_trading_plan")["status"] == "stale_vs_registry"
    assert _asset_by_key(report, "latest_stock_selection")["status"] == "stale_vs_registry"
    summary = _require_object(report["summary"])
    assert _require_object(summary["next_refresh_action"])["action"] == "refresh_stock_selection_and_trading_plan"
    assert summary["post_adopt_freshness_status"] == "post_adopt_refresh_required"
    post_adopt = _require_object(report["post_adopt_freshness"])
    assert post_adopt["registry_current_version_id"] == "selector_v2"
    assert post_adopt["latest_plan_stock_selector_version_id"] == "selector_v1"
    assert post_adopt["latest_stock_selection_version_id"] == "selector_v1"
    assert post_adopt["plan_matches_registry_current"] is False
    assert post_adopt["stock_selection_matches_registry_current"] is False
    assert post_adopt["formal_refresh_performed"] is False
    assert post_adopt["formal_refresh_requires_confirmation"] is True
    assert "refresh_stock_selection_history_with_registry_current_or_wait_next_trading_day" in _require_texts(
        post_adopt["required_actions"]
    )
    refresh_plan = _require_object(post_adopt["refresh_plan"])
    assert refresh_plan["status"] == "not_executed"
    assert "--dry-run" in _require_text(refresh_plan["preflight_command"])
    formal_refresh_commands = _require_texts(refresh_plan["formal_refresh_commands_require_confirmation"])
    assert "--overwrite" in formal_refresh_commands[0]
    assert "exec -T app" in formal_refresh_commands[1]
    assert "--plan-mode force_regenerate" in formal_refresh_commands[1]
    assert "build_evidence_chain_freshness.py" in _require_text(refresh_plan["validation_command"])


def test_post_adopt_freshness_aligned_when_plan_and_selection_match_registry(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {"current": {"version_id": "selector_v2", "updated_at": "2026-04-24T09:10:52"}},
    )
    _write_json(
        tmp_path / "reports" / "trader_plans" / "2026-04-24" / "trading_plan_final.json",
        {
            "window_end": "2026-04-24",
            "plan_metadata": {
                "as_of_date": "2026-04-24",
                "stock_selection": {"stock_selector_version_id": "selector_v2"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selection_history" / "2026-04-24_stock_selection_by_trader.json",
        {"as_of_date": "2026-04-24", "stock_selector_version_id": "selector_v2"},
    )
    _write_required_evidence(tmp_path, "2026-04-24")

    report = generate_evidence_chain_freshness_report(
        input_root=tmp_path / "runtime_data",
        output_root=tmp_path / "runtime_data" / "test",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert report["status"] == "ok"
    post_adopt = _require_object(report["post_adopt_freshness"])
    assert post_adopt["status"] == "aligned_with_registry_current"
    assert post_adopt["plan_matches_registry_current"] is True
    assert post_adopt["stock_selection_matches_registry_current"] is True
    assert _require_texts(post_adopt["required_actions"]) == []
    assert post_adopt["formal_refresh_requires_confirmation"] is True
    assert _require_object(post_adopt["refresh_plan"])["status"] == "not_executed"
