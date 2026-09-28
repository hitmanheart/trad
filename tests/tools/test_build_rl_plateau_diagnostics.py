"""
文件路径：tests/tools/test_build_rl_plateau_diagnostics.py
文件名：test_build_rl_plateau_diagnostics.py
文件职责：验证 RL 冠军高原只读诊断脚本的契约稳定（facts-only）：
- 能从 training_history + manifest + batch latest 生成 plateau diagnostics
- 输出包含连续未晋升、训练模式、阻断原因等关键摘要
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tests.fixtures.common import write_json_test_file


def _write_manifest(
    *,
    path: Path,
    trader_type: str,
    training_mode: str,
    promoted: bool,
    promotion_reason: str,
    score_improvement: float,
    observation_schema_version: str = RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
) -> None:
    payload = {
        "metadata": {
            "trader_type": trader_type,
            "training_mode": training_mode,
            "observation_schema_version": observation_schema_version,
            "reward_mode": "log_return_net_fee",
            "compare_score": 0.123,
            "promotion_decision": {
                "promoted": promoted,
                "reason": promotion_reason,
                "challenger_compare_score": 0.123,
                "incumbent_compare_score": 0.120,
                "score_improvement": score_improvement,
            },
            "registry_write_gate": {
                "allowed": bool(promoted),
                "reason": "promotion_and_compare_summary_ready" if promoted else "promotion_decision_not_promoted",
            },
        }
    }
    write_json_test_file(path, payload)


def _dict_value(container: dict[str, object], key: str) -> dict[str, object]:
    value = container.get(key)
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


def test_generate_rl_plateau_diagnostics(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import tools.diagnostics.build_rl_plateau_diagnostics as mod

    runtime_dir = tmp_path / "runtime_data"
    monkeypatch.setattr(mod, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(mod, "OUT_LAST", runtime_dir / "rl_plateau_diagnostics_last.json")
    monkeypatch.setattr(mod, "OUT_HIST_DIR", runtime_dir / "rl_plateau_diagnostics_history")
    monkeypatch.setattr(mod, "TRAINING_HISTORY_PATH", runtime_dir / "training_history.json")
    monkeypatch.setattr(mod, "TRAINING_RUNS_DIR", runtime_dir / "training_runs")
    monkeypatch.setattr(mod, "RL_BATCH_LAST_PATH", runtime_dir / "tmp" / "rl_training_batch_last.json")
    monkeypatch.setattr(mod, "RL_MANUAL_COMPAT_LAST_PATH", runtime_dir / "tmp" / "rl_manual_compat_training_last.json")

    stable_manifest = runtime_dir / "training_runs" / "rl_stable_demo" / "manifest.json"
    trend_manifest = runtime_dir / "training_runs" / "rl_trend_demo" / "manifest.json"
    _write_manifest(
        path=stable_manifest,
        trader_type="stable",
        training_mode="self_bootstrap_continue",
        promoted=False,
        promotion_reason="score_improvement_below_threshold",
        score_improvement=0.001,
    )
    _write_manifest(
        path=trend_manifest,
        trader_type="trend",
        training_mode="scratch",
        promoted=True,
        promotion_reason="challenger_outperforms_incumbent",
        score_improvement=0.02,
    )

    history_rows = [
        {
            "timestamp": "2026-05-09T10:00:00Z",
            "trader_type": "stable",
            "run_id": "rl_stable_demo",
            "manifest_path": stable_manifest.as_posix(),
        },
        {
            "timestamp": "2026-05-08T10:00:00Z",
            "trader_type": "stable",
            "run_id": "rl_stable_demo_prev",
            "manifest_path": stable_manifest.as_posix(),
        },
        {
            "timestamp": "2026-05-09T09:00:00Z",
            "trader_type": "trend",
            "run_id": "rl_trend_demo",
            "manifest_path": trend_manifest.as_posix(),
        },
    ]
    write_json_test_file(runtime_dir / "training_history.json", history_rows)

    batch_last = {
        "batch_id": "batch_demo",
        "mode": "formal",
        "status": "success",
        "as_of_date": "2026-05-09",
        "results_by_trader_type": {
            "stable": {"status": "done", "result": {"run_id": "rl_stable_demo", "manifest_path": stable_manifest.as_posix()}},
            "trend": {"status": "done", "result": {"run_id": "rl_trend_demo", "manifest_path": trend_manifest.as_posix()}},
        },
    }
    write_json_test_file(runtime_dir / "tmp" / "rl_training_batch_last.json", batch_last)

    out = mod.generate_rl_plateau_diagnostics(output_root=runtime_dir, recent_runs=10, history_keep=5, write=True)

    assert out.get("schema_version") == "rl_plateau_diagnostics_v2"
    assert out.get("facts_only") is True
    assert out.get("monitoring_only") is True
    assert (runtime_dir / "rl_plateau_diagnostics_last.json").exists()

    summary = _dict_value(out, "summary")
    assert "headline" in summary
    assert summary.get("worst_non_promoted_streak_trader") == "stable"
    by_trader = _dict_value(out, "by_trader")
    stable = _dict_value(by_trader, "stable")
    trend = _dict_value(by_trader, "trend")
    assert stable.get("non_promoted_streak") == 2
    assert stable.get("promotion_evidence_run_count") == 2
    assert stable.get("smoke_precheck_count") == 0
    assert stable.get("dominant_training_mode") == "self_bootstrap_continue"
    assert stable.get("dominant_promotion_reason") == "score_improvement_below_threshold"
    assert "晋级判定主原因=score_improvement_below_threshold" in str(stable.get("headline"))
    assert trend.get("promoted_count") == 1
    latest_batches = _dict_value(out, "latest_batches")
    formal_or_smoke_last = _dict_value(latest_batches, "formal_or_smoke_last")
    assert formal_or_smoke_last.get("batch_id") == "batch_demo"


def test_smoke_precheck_is_not_counted_as_promotion_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import tools.diagnostics.build_rl_plateau_diagnostics as mod

    runtime_dir = tmp_path / "runtime_data"
    monkeypatch.setattr(mod, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(mod, "OUT_LAST", runtime_dir / "rl_plateau_diagnostics_last.json")
    monkeypatch.setattr(mod, "OUT_HIST_DIR", runtime_dir / "rl_plateau_diagnostics_history")
    monkeypatch.setattr(mod, "TRAINING_HISTORY_PATH", runtime_dir / "training_history.json")
    monkeypatch.setattr(mod, "TRAINING_RUNS_DIR", runtime_dir / "training_runs")
    monkeypatch.setattr(mod, "RL_BATCH_LAST_PATH", runtime_dir / "tmp" / "rl_training_batch_last.json")
    monkeypatch.setattr(mod, "RL_MANUAL_COMPAT_LAST_PATH", runtime_dir / "tmp" / "rl_manual_compat_training_last.json")

    manifest = runtime_dir / "training_runs" / "rl_stable_smoke" / "manifest.json"
    _write_manifest(
        path=manifest,
        trader_type="stable",
        training_mode="smoke_precheck",
        promoted=False,
        promotion_reason="registry_write_disabled",
        score_improvement=0.9,
    )
    write_json_test_file(
        runtime_dir / "training_history.json",
        [{
            "timestamp": "2026-05-10T10:00:00Z",
            "trader_type": "stable",
            "run_id": "rl_stable_smoke",
            "manifest_path": manifest.as_posix(),
        }],
    )

    out = mod.generate_rl_plateau_diagnostics(output_root=runtime_dir, recent_runs=10, write=False)
    stable = _dict_value(_dict_value(out, "by_trader"), "stable")
    assert stable.get("recent_run_count") == 1
    assert stable.get("promotion_evidence_run_count") == 0
    assert stable.get("smoke_precheck_count") == 1
    assert stable.get("promoted_count") == 0
    assert stable.get("non_promoted_streak") == 0
    assert "暂无晋级型证据" in str(stable.get("headline"))
    assert "登记门记录主因=promotion_decision_not_promoted" in str(stable.get("headline"))
    summary = _dict_value(out, "summary")
    assert "登记门记录主因=promotion_decision_not_promoted" in str(summary.get("headline"))


def test_extract_compare_metrics_prefers_actual_registry_commit_and_keeps_legacy_fallback() -> None:
    import tools.diagnostics.build_rl_plateau_diagnostics as mod

    not_committed = mod._extract_compare_metrics(
        entry={},
        meta={
            "registry_write_applied": False,
            "registry_write_skip_reason": "registry_write_disabled",
            "promotion_decision": {"promoted": True, "reason": "policy_raw_challenger_wins"},
        },
    )
    committed = mod._extract_compare_metrics(
        entry={},
        meta={
            "registry_write_applied": True,
            "promotion_decision": {"promoted": False, "reason": "post_commit_observability"},
        },
    )
    legacy = mod._extract_compare_metrics(
        entry={},
        meta={"promotion_decision": {"promoted": True, "reason": "legacy_promotion"}},
    )

    assert not_committed["promoted"] is False
    assert not_committed["promotion_reason"] == "registry_write_disabled"
    assert committed["promoted"] is True
    assert committed["promotion_reason"] == "post_commit_observability"
    assert legacy["promoted"] is True
    assert legacy["promotion_reason"] == "legacy_promotion"
