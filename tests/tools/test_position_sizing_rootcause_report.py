"""
文件路径：tests/tools/test_position_sizing_rootcause_report.py
文件名：test_position_sizing_rootcause_report.py
文件职责：验证 position_sizing_rootcause_report 的契约稳定（facts-only, monitoring-only）：
- 能从 compare batch + 计划产物生成 rootcause SSOT
- 输出包含关键数字化解释字段（避免"笼统原因"）
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_plan(*, path: Path, exposure_before: float, exposure_after: float, n: int = 2) -> None:
    # Minimal plan shape consumed by the report.
    before_each = float(exposure_before / float(n))
    after_each = float(exposure_after / float(n))
    obj = {
        "signals": [
            {"symbol": f"SYM{i}", "policy_original_target_position": before_each, "target_position": after_each}
            for i in range(n)
        ],
        "diagnostics": {
            "position_sizing": {
                "per_symbol": {
                    f"SYM{i}": {
                        "cap_multiplier": 1.0,
                        "posterior_scale": 1.05,
                        "bucket_shrink": 1.0,
                        "reasons": ["boost_by_high_posterior"] if i == 0 else [],
                    }
                    for i in range(n)
                }
            }
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_position_sizing_rootcause_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import tools.diagnostics.position_sizing_rootcause_report as rc

    # Patch outputs to tmp
    monkeypatch.setattr(rc, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(rc, "OUT_LAST", tmp_path / "position_sizing_rootcause_last.json")
    monkeypatch.setattr(rc, "OUT_HIST_DIR", tmp_path / "position_sizing_rootcause_history")

    # Fake compare batch + fingerprint roots
    batch = {
        "schema_version": 1,
        "usage_contract": {
            "result_usage_scope": "historical_attribution_only",
            "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
            "facts_only": True,
        },
        "inputs_fingerprint": {
            "sha1_12": "deadbeefcafe",
            "inputs": {
                "eval_horizon_trading_days": 60,
                "mode_a": "kelly_cap_only",
                "mode_b": "bayes_kelly",
                "plan_root_a": str(tmp_path / "plans_a"),
                "plan_root_b": str(tmp_path / "plans_b"),
            },
        },
        "inputs": {"window_ends": ["2026-03-02"]},
        "items": [{"window_end": "2026-03-02", "out_hist_path": str(tmp_path / "hist.json")}],
    }
    (tmp_path / "batch.json").write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Provide minimal compare history (metrics)
    (tmp_path / "hist.json").write_text(
        json.dumps(
            {
                "metrics": {
                    "a": {"total_return": 0.03, "max_drawdown": -0.02, "trade_count": 10, "plan_coverage_ratio": 1.0},
                    "b": {"total_return": 0.031, "max_drawdown": -0.021, "trade_count": 11, "plan_coverage_ratio": 1.0},
                    "delta": {"total_return": 0.001, "max_drawdown": -0.001, "trade_count": 1},
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # Provide minimal plans for window_end
    _write_plan(path=tmp_path / "plans_a" / "2026-03-02" / "trading_plan_default.json", exposure_before=0.75, exposure_after=0.12)
    _write_plan(path=tmp_path / "plans_b" / "2026-03-02" / "trading_plan_default.json", exposure_before=0.75, exposure_after=0.126)

    out = rc.generate_position_sizing_rootcause_report(compare_batch_last_path=str(tmp_path / "batch.json"), write=True)
    assert out.get("schema_id") == "position_sizing_rootcause_v1"
    assert out.get("facts_only") is True
    assert out.get("monitoring_only") is True
    assert out.get("usage_contract", {}).get("result_usage_scope") == "rootcause_readonly_diagnostics_only"
    assert (
        ((out.get("usage_contract") or {}).get("source_compare_usage_contract") or {}).get("result_usage_scope")
        == "historical_attribution_only"
    )

    assert (tmp_path / "position_sizing_rootcause_last.json").exists()
    obj = json.loads((tmp_path / "position_sizing_rootcause_last.json").read_text(encoding="utf-8"))
    assert obj.get("usage_contract", {}).get("result_usage_scope") == "rootcause_readonly_diagnostics_only"
    summ = obj.get("summary") or {}
    assert "reason_human" in summ
    kn = (summ.get("key_numbers") or {}) if isinstance(summ.get("key_numbers"), dict) else {}
    assert kn.get("policy_ratio_after_over_before_p50_b") is not None
    assert kn.get("delta_total_return_mean") is not None
