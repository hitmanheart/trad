"""
文件路径：tests/strategies/ai_traders/test_opportunistic_trader_learning_fields.py
文件名：test_opportunistic_trader_learning_fields.py
文件职责：验证 OpportunisticTrader 的学习字段最小读取器，确保只读合格 opportunistic 训练产物且 fail-closed。

我们想做什么（目标）：
- 不跑真实训练，也能验证 opportunistic 是否已按与 stable/trend 相同的契约读取最新合格 shadow 产物。

为什么要做（贴近炒股赚钱）：
- 如果 opportunistic 误读了别的 trader 产物、或在证据不够时仍输出学习字段，会直接误导后续仓位判断。

做完如何判断有没有用（验收）：
- 最新合格的 opportunistic run 能被读取；门禁未过或 trader_type 不匹配时必须返回空 dict。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from strategies.ai_traders.trader_opportunistic import OpportunisticTrader


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_learning_fields_reads_latest_ready_opportunistic_shadow(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_stable_new/manifest.json"),
        {
            "run_id": "rl_stable_new",
            "status": "completed",
            "trader_type": "stable",
            "as_of_date": "2026-03-07",
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_stable_new/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "stable",
            "run_id": "rl_stable_new",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.91, "local_urgency_before_rebalance_scheduler": 0.95}},
        },
    )

    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_old/manifest.json"),
        {
            "run_id": "rl_opportunistic_old",
            "status": "completed",
            "trader_type": "opportunistic",
            "as_of_date": "2026-03-06",
            "finished_at_utc": "2026-03-07T00:54:02Z",
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_old/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "opportunistic",
            "run_id": "rl_opportunistic_old",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.22, "local_urgency_before_rebalance_scheduler": 0.31}},
        },
    )

    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_new/manifest.json"),
        {
            "run_id": "rl_opportunistic_new",
            "status": "completed",
            "trader_type": "opportunistic",
            "as_of_date": "2026-03-06",
            "finished_at_utc": "2026-03-07T00:57:18Z",
            "metadata": {"learned_fields_artifact_path": "/app/runtime_data/training_runs/rl_opportunistic_new/learning_fields_shadow.json"},
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_new/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "opportunistic",
            "run_id": "rl_opportunistic_new",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.37, "local_urgency_before_rebalance_scheduler": 0.58}},
        },
    )

    trader = OpportunisticTrader({"position_size": 0.1})

    out = trader.generate_learning_fields(
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0}]),
        {"action": "buy", "position": 0.15, "confidence": 0.6},
    )

    assert abs(float(out["local_intended_target_position_before_position_sizing"]) - 0.37) < 1e-9
    assert abs(float(out["local_urgency_before_rebalance_scheduler"]) - 0.58) < 1e-9
    assert out["training_run_id"] == "rl_opportunistic_new"
    assert out["training_manifest_path"].endswith("manifest.json")
    tech = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0


def test_generate_learning_fields_skips_blocked_or_mismatched_opportunistic_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_blocked/manifest.json"),
        {
            "run_id": "rl_opportunistic_blocked",
            "status": "completed",
            "trader_type": "opportunistic",
            "as_of_date": "2026-03-06",
            "metrics": {"quality_gate": {"passed": False}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_blocked/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "opportunistic",
            "run_id": "rl_opportunistic_blocked",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.88, "local_urgency_before_rebalance_scheduler": 0.99}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_mismatch/manifest.json"),
        {
            "run_id": "rl_opportunistic_mismatch",
            "status": "completed",
            "trader_type": "opportunistic",
            "as_of_date": "2026-03-06",
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_opportunistic_mismatch/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "trend",
            "run_id": "rl_opportunistic_mismatch",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.66, "local_urgency_before_rebalance_scheduler": 0.77}},
        },
    )

    trader = OpportunisticTrader({"position_size": 0.1})
    out = trader.generate_learning_fields(
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0}]),
        {"action": "buy", "position": 0.15, "confidence": 0.6},
    )

    assert "trader_intended_target_position" not in out
    assert "urgency" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out
    tech = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0
