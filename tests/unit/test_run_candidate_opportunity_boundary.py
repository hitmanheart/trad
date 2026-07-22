"""
文件路径：tests/unit/test_run_candidate_opportunity_boundary.py
文件名：test_run_candidate_opportunity_boundary.py
文件职责：验证候选机会边界 CLI 的组合根装配与隔离输出参数传递。
"""

from __future__ import annotations

from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from tools.run_candidate_opportunity_boundary import run


def test_run_bootstraps_at_cli_boundary_and_routes_isolated_output(tmp_path: Path) -> None:
    args = Namespace(
        plan_root="frozen/plans",
        runtime_root="runtime_data",
        unified_root="trad_data/unified",
        output_root=str(tmp_path / "research"),
        trader_types="trend,explorer",
        signal_window_start="2026-06-12",
        signal_window_end="2026-06-18",
        holding_days=20,
        initial_capital=200000.0,
        min_signal_days=5,
        candidate_snapshot_root="frozen/selectors",
    )
    observed: list[dict[str, object]] = []

    def fake_report(**kwargs: object) -> dict[str, object]:
        observed.append(kwargs)
        return {"status": "ready", "result": {"capture_status": "ready", "capture_rate": 0.4}}

    with patch("tools.run_candidate_opportunity_boundary._bootstrap_research_runtime_dependencies") as bootstrap:
        with patch("tools.run_candidate_opportunity_boundary.generate_candidate_opportunity_boundary_report", side_effect=fake_report):
            result = run(args)

    bootstrap.assert_called_once_with()
    assert [item["trader_type"] for item in result] == ["trend", "explorer"]
    assert all(item["status"] == "ready" for item in result)
    assert [str(item["trader_type"]) for item in observed] == ["trend", "explorer"]
    assert all(item["candidate_snapshot_root"] == Path("frozen/selectors") for item in observed)
    assert all(item["output_root"] == tmp_path / "research" for item in observed)
