"""
文件路径：tests/tools/test_build_sector_moneyflow_feature_research.py
文件名：test_build_sector_moneyflow_feature_research.py
文件职责：验证板块资金流候选字段研究 CLI 参数能正确传到服务层，并统一输出 latest/history 路径。
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

from tools.build_sector_moneyflow_feature_research import _build_status_counts


def test_build_status_counts_is_sorted_and_handles_non_mapping_features() -> None:
    assert _build_status_counts(
        {
            "features": {
                "b": {"screening": {"status": "invalid_data"}},
                "a": {"screening": {"status": "promising"}},
                "c": None,
            }
        }
    ) == {"invalid_data": 1, "promising": 1, "unknown": 1}


def test_build_sector_moneyflow_feature_research_cli_passes_args(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = importlib.import_module("tools.build_sector_moneyflow_feature_research")

    captured: dict[str, object] = {}

    class _FakePm:
        def get_runtime_dir(self) -> str:
            return str(tmp_path / "runtime_data")

    def _fake_get_path_manager() -> _FakePm:
        return _FakePm()

    def _fake_build(
        *,
        as_of_date: str | None = None,
        include_splits: tuple[str, ...] = ("val", "test"),
        topk: int = 10,
    ) -> dict[str, object]:
        captured["as_of_date"] = as_of_date
        captured["include_splits"] = include_splits
        captured["topk"] = topk
        return {
            "as_of_date": "2026-04-06",
            "research_run_id": "sector_moneyflow_feature_research_demo",
            "window_summary": {"group_days_total": 24},
            "features": {
                "industry_flow_balance_ratio": {"screening": {"status": "promising"}},
                "industry_net_amount_rate": {"screening": {"status": "invalid_data"}},
            },
        }

    def _fake_persist(
        *,
        runtime_dir: str,
        snapshot: dict[str, Any],
        history_only: bool = False,
    ) -> dict[str, str]:
        captured["runtime_dir"] = runtime_dir
        captured["history_only"] = history_only
        captured["snapshot"] = snapshot
        return {
            "last_path": "runtime_data/sector_moneyflow_feature_research_last.json",
            "history_path": "runtime_data/sector_moneyflow_feature_research_history/demo.json",
        }

    monkeypatch.setattr("config.path_manager.get_path_manager", _fake_get_path_manager)
    monkeypatch.setattr(module, "main", module.main)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_sector_moneyflow_feature_research.py",
            "--as-of-date",
            "2026-04-06",
            "--include-splits",
            "val",
            "--topk",
            "7",
            "--history-only",
        ],
    )

    import zservices.training.sector_moneyflow_feature_research_service as service_module

    monkeypatch.setattr(service_module, "build_sector_moneyflow_feature_research_snapshot", _fake_build)
    monkeypatch.setattr(service_module, "persist_sector_moneyflow_feature_research_snapshot", _fake_persist)

    rc = module.main()

    assert rc == 0
    assert captured["as_of_date"] == "2026-04-06"
    assert captured["include_splits"] == ("val",)
    assert captured["topk"] == 7
    assert captured["history_only"] is True
    assert Path(str(captured["runtime_dir"])).name == "runtime_data"
