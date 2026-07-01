"""
文件路径：tests/unit/zservices/trading/test_trading_plan_generation_shared_plan_file_semantics.py
文件名：test_trading_plan_generation_shared_plan_file_semantics.py
文件职责：验证交易计划文件名语义 helper 的只读分类与兼容命名保持稳定。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from zservices.trading.trading_plan_generation_shared import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_DEFAULT_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    FORMAL_GOVERNED_FINAL_PLAN_FILE,
    describe_workflow_plan_file,
    formal_team_plan_file_candidates,
    formal_team_plan_path,
    is_canonical_default_team_plan,
    positive_min,
    resolve_current_formal_team_plan_path,
    resolve_governance_cap_factor,
    resolve_replay_team_plan_path,
    resolve_workflow_visible_formal_team_plan_path,
    safe_float,
    should_build_governed_plan_artifact,
    snapshot_positions_symbol_count,
    utc_now_iso,
)


def test_describe_workflow_plan_file_prioritizes_formal_three_file_semantics() -> None:
    default_desc = describe_workflow_plan_file(FORMAL_DEFAULT_PLAN_FILE)
    final_desc = describe_workflow_plan_file(FORMAL_FINAL_PLAN_FILE)
    baseline_desc = describe_workflow_plan_file(FORMAL_BASELINE_PLAN_FILE)

    assert default_desc["role"] == "retired_default_sample"
    assert default_desc["sort_priority"] == 2
    assert "已退役" in str(default_desc["display_label"])

    assert final_desc["role"] == "final"
    assert final_desc["sort_priority"] == 0
    assert "当前正式计划" in str(final_desc["display_label"])

    assert baseline_desc["role"] == "baseline"
    assert baseline_desc["sort_priority"] == 1
    assert "前夜基础计划" in str(baseline_desc["display_label"])


def test_describe_workflow_plan_file_keeps_governed_and_legacy_roles_distinct() -> None:
    governed_desc = describe_workflow_plan_file(FORMAL_GOVERNED_FINAL_PLAN_FILE)
    legacy_desc = describe_workflow_plan_file("trading_plan_baseline_stable.json")
    trader_desc = describe_workflow_plan_file("trading_plan_stable.json")

    assert governed_desc["role"] == "governed_final_shadow"
    assert governed_desc["sort_priority"] == 3

    assert legacy_desc["role"] == "legacy_baseline_backup"
    assert legacy_desc["sort_priority"] == 5
    assert "已退役兼容" in str(legacy_desc["display_label"])

    assert trader_desc["role"] == "per_trader_plan"
    assert trader_desc["sort_priority"] == 6
    assert "per-trader" in str(trader_desc["display_label"])


def test_resolve_workflow_visible_formal_team_plan_path_prefers_canonical_final(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-02"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_FINAL_PLAN_FILE).write_text(json.dumps({"kind": "final"}), encoding="utf-8")
    (plan_dir / FORMAL_DEFAULT_PLAN_FILE).write_text(json.dumps({"kind": "default"}), encoding="utf-8")
    (plan_dir / FORMAL_BASELINE_PLAN_FILE).write_text(json.dumps({"kind": "baseline"}), encoding="utf-8")

    resolved = resolve_workflow_visible_formal_team_plan_path(plan_dir)

    assert resolved is not None
    assert resolved.name == FORMAL_FINAL_PLAN_FILE


def test_resolve_current_formal_team_plan_path_excludes_baseline_only(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-03"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_BASELINE_PLAN_FILE).write_text(json.dumps({"kind": "baseline"}), encoding="utf-8")

    resolved = resolve_current_formal_team_plan_path(plan_dir)

    assert resolved is None


def test_resolve_current_formal_team_plan_path_ignores_legacy_default_only(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-03"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_DEFAULT_PLAN_FILE).write_text(json.dumps({"kind": "legacy_default"}), encoding="utf-8")

    resolved = resolve_current_formal_team_plan_path(plan_dir)

    assert resolved is None


def test_resolve_workflow_visible_formal_team_plan_path_accepts_baseline_only(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-04"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_BASELINE_PLAN_FILE).write_text(json.dumps({"kind": "baseline"}), encoding="utf-8")

    resolved = resolve_workflow_visible_formal_team_plan_path(plan_dir)

    assert resolved is not None
    assert resolved.name == FORMAL_BASELINE_PLAN_FILE


def test_retired_default_only_sample_no_longer_resolves_as_workflow_visible(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-17"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_DEFAULT_PLAN_FILE).write_text(json.dumps({"kind": "legacy_default"}), encoding="utf-8")

    resolved = resolve_workflow_visible_formal_team_plan_path(plan_dir)

    assert resolved is None


def test_workflow_visible_team_plan_path_prefers_final_over_retired_default(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-18"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_DEFAULT_PLAN_FILE).write_text(json.dumps({"kind": "legacy_default"}), encoding="utf-8")
    (plan_dir / FORMAL_FINAL_PLAN_FILE).write_text(json.dumps({"kind": "final"}), encoding="utf-8")

    resolved = resolve_workflow_visible_formal_team_plan_path(plan_dir)

    assert resolved is not None
    assert resolved.name == FORMAL_FINAL_PLAN_FILE


def test_resolve_replay_team_plan_path_accepts_default_only_replay_sample(tmp_path: Path) -> None:
    plan_dir = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "demo" / "2026-06-18"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_DEFAULT_PLAN_FILE).write_text(json.dumps({"kind": "replay_default"}), encoding="utf-8")

    resolved = resolve_replay_team_plan_path(plan_dir)

    assert resolved is not None
    assert resolved.name == FORMAL_DEFAULT_PLAN_FILE


def test_formal_team_plan_file_candidates_keep_final_only_for_current_formal_resolution() -> None:
    assert formal_team_plan_file_candidates() == [FORMAL_FINAL_PLAN_FILE]
    assert formal_team_plan_file_candidates(include_baseline=True) == [
        FORMAL_FINAL_PLAN_FILE,
        FORMAL_BASELINE_PLAN_FILE,
    ]


def test_resolve_current_formal_team_plan_path_governed_reads_governed_final_only(tmp_path: Path) -> None:
    plan_dir = tmp_path / "2026-06-05"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / FORMAL_GOVERNED_FINAL_PLAN_FILE).write_text(
        json.dumps({"kind": "governed_final"}),
        encoding="utf-8",
    )

    resolved = resolve_current_formal_team_plan_path(plan_dir, governed=True)

    assert resolved is not None
    assert resolved.name == FORMAL_GOVERNED_FINAL_PLAN_FILE


def test_legacy_default_only_sample_no_longer_resolves_via_current_file_candidates(tmp_path: Path) -> None:
    legacy_dir = tmp_path / "2026-06-17"
    final_only_dir = tmp_path / "2026-06-18"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    final_only_dir.mkdir(parents=True, exist_ok=True)
    (legacy_dir / FORMAL_DEFAULT_PLAN_FILE).write_text(json.dumps({"kind": "legacy_default"}), encoding="utf-8")
    (final_only_dir / FORMAL_FINAL_PLAN_FILE).write_text(json.dumps({"kind": "final_only"}), encoding="utf-8")

    def _resolve(plan_dir: Path) -> Path | None:
        for name in formal_team_plan_file_candidates():
            candidate = plan_dir / name
            if candidate.exists():
                return candidate
        return None

    legacy = _resolve(legacy_dir)
    final_only = _resolve(final_only_dir)

    assert legacy is None
    assert final_only is not None
    assert final_only.name == FORMAL_FINAL_PLAN_FILE


def test_formal_team_plan_path_governed_points_to_governed_final(tmp_path: Path) -> None:
    resolved = formal_team_plan_path(tmp_path, governed=True)

    assert resolved.name == FORMAL_GOVERNED_FINAL_PLAN_FILE


def test_formal_team_plan_path_default_points_to_canonical_final(tmp_path: Path) -> None:
    resolved = formal_team_plan_path(tmp_path, governed=False)

    assert resolved.name == FORMAL_FINAL_PLAN_FILE


def test_shared_numeric_helpers_keep_generate_evidence_semantics() -> None:
    assert safe_float("1.25") == 1.25
    assert safe_float("bad", 0.5) == 0.5
    assert positive_min("0.25", 0, -1, "0.50") == 0.25
    assert positive_min("bad", 0, -1) == 0.0

    assert snapshot_positions_symbol_count({"positions": {"A": 1, "B": 0, "C": "bad"}}) == 2
    assert snapshot_positions_symbol_count({"positions_symbol_count": "3"}) == 3
    assert snapshot_positions_symbol_count({"positions_symbol_count": "bad"}) is None
    assert snapshot_positions_symbol_count(None) is None

    generated_at = datetime.fromisoformat(utc_now_iso())
    assert generated_at.tzinfo is not None
    assert generated_at.microsecond == 0


def test_is_canonical_default_team_plan_keeps_generate_semantics() -> None:
    assert is_canonical_default_team_plan(None) is True
    assert is_canonical_default_team_plan("default") is True
    assert is_canonical_default_team_plan(" default ") is True
    assert is_canonical_default_team_plan("") is False
    assert is_canonical_default_team_plan("stable") is False


def test_governance_cap_factor_helpers_keep_generate_fallback_semantics() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    assert gen._resolve_governance_cap_factor is resolve_governance_cap_factor
    assert gen._should_build_governed_plan_artifact is should_build_governed_plan_artifact

    assert resolve_governance_cap_factor(None) == 1.0
    assert resolve_governance_cap_factor({"cap_factor": 0.8}) == 0.8
    assert resolve_governance_cap_factor({"cap_factor": "0.25"}) == 0.25
    assert resolve_governance_cap_factor({"cap_factor": 0.0}) == 1.0
    assert resolve_governance_cap_factor({"cap_factor": "bad"}) == 1.0

    assert should_build_governed_plan_artifact(None) is False
    assert should_build_governed_plan_artifact({"cap_factor": 0.8}) is True
    assert should_build_governed_plan_artifact({"cap_factor": "0.25"}) is True
    assert should_build_governed_plan_artifact({"cap_factor": 1.0}) is False
    assert should_build_governed_plan_artifact({"cap_factor": 0.0}) is False
    assert should_build_governed_plan_artifact({"cap_factor": "bad"}) is False
