"""
文件路径：tests/strategies/ai_traders/test_trend_trader_learning_fields.py
文件名：test_trend_trader_learning_fields.py
文件职责：验证 TrendTrader 的学习字段最小读取器，确保只读合格 trend 训练产物且 fail-closed。

我们想做什么（目标）：
- 不跑真实训练，也能验证 trend 是否会像 stable 一样，只从最新合格 shadow 产物里读取学习字段。

为什么要做（贴近炒股赚钱）：
- 如果 trend 误读了别的 trader 产物、或在证据不够时仍输出学习字段，会直接误导后续仓位判断。

做完如何判断有没有用（验收）：
- 最新合格的 trend run 能被读取；门禁未过或 trader_type 不匹配时必须返回空 dict。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol, cast
from unittest.mock import MagicMock

import pandas as pd

from strategies.ai_traders.trader_trend import TraderTrend


class _TrendTraderWithLogger(Protocol):
    config: dict[str, object]
    logger: object


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_learning_fields_reads_latest_ready_trend_shadow(tmp_path, monkeypatch) -> None:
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
        Path("runtime_data/training_runs/rl_trend_old/manifest.json"),
        {
            "run_id": "rl_trend_old",
            "status": "completed",
            "trader_type": "trend",
            "as_of_date": "2026-03-06",
            "finished_at_utc": "2026-03-07T00:54:02Z",
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_trend_old/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "trend",
            "run_id": "rl_trend_old",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.22, "local_urgency_before_rebalance_scheduler": 0.31}},
        },
    )

    _write_json(
        Path("runtime_data/training_runs/rl_trend_new/manifest.json"),
        {
            "run_id": "rl_trend_new",
            "status": "completed",
            "trader_type": "trend",
            "as_of_date": "2026-03-06",
            "finished_at_utc": "2026-03-07T00:57:18Z",
            "metadata": {"learned_fields_artifact_path": "/app/runtime_data/training_runs/rl_trend_new/learning_fields_shadow.json"},
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_trend_new/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "trend",
            "run_id": "rl_trend_new",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.37, "local_urgency_before_rebalance_scheduler": 0.58}},
        },
    )

    trader = TraderTrend.__new__(TraderTrend)
    logger_target = cast(_TrendTraderWithLogger, trader)
    logger_target.config = {}
    logger_target.logger = MagicMock()

    out = TraderTrend.generate_learning_fields(
        trader,
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0}]),
        {"action": "buy", "position": 0.15, "confidence": 0.6},
    )

    assert abs(float(out["local_intended_target_position_before_position_sizing"]) - 0.37) < 1e-9
    assert abs(float(out["local_urgency_before_rebalance_scheduler"]) - 0.58) < 1e-9
    assert out["training_run_id"] == "rl_trend_new"
    assert out["training_manifest_path"].endswith("manifest.json")
    raw_tech = out.get("technical_feature_snapshot")
    tech = raw_tech if isinstance(raw_tech, dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0


def test_generate_learning_fields_skips_blocked_or_mismatched_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_trend_blocked/manifest.json"),
        {
            "run_id": "rl_trend_blocked",
            "status": "completed",
            "trader_type": "trend",
            "as_of_date": "2026-03-06",
            "metrics": {"quality_gate": {"passed": False}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_trend_blocked/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "trend",
            "run_id": "rl_trend_blocked",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.88, "local_urgency_before_rebalance_scheduler": 0.99}},
        },
    )

    trader = TraderTrend.__new__(TraderTrend)
    logger_target = cast(_TrendTraderWithLogger, trader)
    logger_target.config = {}
    logger_target.logger = MagicMock()

    out = TraderTrend.generate_learning_fields(
        trader,
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0}]),
        {"action": "buy", "position": 0.15, "confidence": 0.6},
    )

    assert "trader_intended_target_position" not in out
    assert "urgency" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out
    raw_tech = out.get("technical_feature_snapshot")
    tech = raw_tech if isinstance(raw_tech, dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0
