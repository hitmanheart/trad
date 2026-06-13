"""
文件路径：tests/strategies/ai_traders/test_explorer_trader_learning_fields.py
文件名：test_explorer_trader_learning_fields.py
文件职责：验证 ExplorerTrader 的学习字段最小读取器，确保只读合格 explorer 训练产物且 fail-closed。

我们想做什么（目标）：
- 不跑真实训练，也能验证 explorer 是否已按与其他 trader 相同的契约读取最新合格 shadow 产物。

为什么要做（贴近炒股赚钱）：
- 如果 explorer 在证据不够时仍输出学习字段，会误导后续把"探索"误当成真实可交易能力。

做完如何判断有没有用（验收）：
- 最新合格的 explorer run 能被读取；门禁未过或 trader_type 不匹配时必须返回空 dict。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from strategies.ai_traders.trader_explorer import ExplorerTrader


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_learning_fields_reads_latest_ready_explorer_shadow(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_explorer_old/manifest.json"),
        {
            "run_id": "rl_explorer_old",
            "status": "completed",
            "trader_type": "explorer",
            "as_of_date": "2026-03-06",
            "finished_at_utc": "2026-03-07T00:54:02Z",
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_explorer_old/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "explorer",
            "run_id": "rl_explorer_old",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.22, "local_urgency_before_rebalance_scheduler": 0.31}},
        },
    )

    _write_json(
        Path("runtime_data/training_runs/rl_explorer_new/manifest.json"),
        {
            "run_id": "rl_explorer_new",
            "status": "completed",
            "trader_type": "explorer",
            "as_of_date": "2026-03-06",
            "finished_at_utc": "2026-03-07T00:57:18Z",
            "metadata": {"learned_fields_artifact_path": "/app/runtime_data/training_runs/rl_explorer_new/learning_fields_shadow.json"},
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_explorer_new/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "explorer",
            "run_id": "rl_explorer_new",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.37, "local_urgency_before_rebalance_scheduler": 0.58}},
        },
    )

    trader = ExplorerTrader({"position_size": 0.12})

    out = trader.generate_learning_fields(
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0, "volume": 1000.0}]),
        {"action": "buy", "position": 0.12, "confidence": 0.6},
    )

    assert abs(float(out["local_intended_target_position_before_position_sizing"]) - 0.37) < 1e-9
    assert abs(float(out["local_urgency_before_rebalance_scheduler"]) - 0.58) < 1e-9
    assert out["training_run_id"] == "rl_explorer_new"
    assert out["training_manifest_path"].endswith("manifest.json")
    tech = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0


def test_generate_learning_fields_skips_blocked_or_mismatched_explorer_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_explorer_blocked/manifest.json"),
        {
            "run_id": "rl_explorer_blocked",
            "status": "completed",
            "trader_type": "explorer",
            "as_of_date": "2026-03-06",
            "metrics": {"quality_gate": {"passed": False}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_explorer_blocked/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "explorer",
            "run_id": "rl_explorer_blocked",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.88, "local_urgency_before_rebalance_scheduler": 0.99}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_explorer_mismatch/manifest.json"),
        {
            "run_id": "rl_explorer_mismatch",
            "status": "completed",
            "trader_type": "explorer",
            "as_of_date": "2026-03-06",
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_explorer_mismatch/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "trend",
            "run_id": "rl_explorer_mismatch",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.66, "local_urgency_before_rebalance_scheduler": 0.77}},
        },
    )

    trader = ExplorerTrader({"position_size": 0.12})
    out = trader.generate_learning_fields(
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0, "volume": 1000.0}]),
        {"action": "buy", "position": 0.12, "confidence": 0.6},
    )

    assert "trader_intended_target_position" not in out
    assert "urgency" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out
    tech = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0
