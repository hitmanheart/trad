"""
文件路径：tests/unit/test_build_evidence_chain_freshness_cli.py
文件名：test_build_evidence_chain_freshness_cli.py
文件职责：保护赚钱证据链新鲜度 CLI 的默认读写口径与诊断输出。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from _pytest.capture import CaptureFixture


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_evidence_chain_freshness.py")
    spec = importlib.util.spec_from_file_location("build_evidence_chain_freshness", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_evidence_chain_freshness_cli_defaults_and_output(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: list[tuple[str, str, str, bool]] = []

    def _fake_generate(
        *,
        input_root: str | Path,
        output_root: str | Path,
        reports_root: str | Path,
        write: bool = False,
    ) -> dict[str, Any]:
        calls.append(
            (
                Path(input_root).as_posix(),
                Path(output_root).as_posix(),
                Path(reports_root).as_posix(),
                bool(write),
            )
        )
        return {
            "status": "stale_required_evidence",
            "latest_plan_window_end": "2026-04-23",
            "latest_stock_selection_window_end": "2026-04-23",
            "latest_stock_selector_registry_version_id": "selector_v2",
            "latest_plan_stock_selector_version_id": "selector_v1",
            "latest_stock_selection_version_id": "selector_v1",
            "post_adopt_freshness": {
                "status": "post_adopt_refresh_required",
                "required_actions": ["refresh_stock_selection_history_with_registry_current_or_wait_next_trading_day"],
                "formal_refresh_requires_confirmation": True,
                "refresh_plan": {
                    "preflight_command": "docker compose exec -T scheduler_iofast sh -lc \"cd /app && preflight\"",
                    "formal_refresh_commands_require_confirmation": [
                        "docker compose exec -T scheduler_iofast sh -lc \"cd /app && refresh selection\"",
                        "docker compose exec -T scheduler_iofast sh -lc \"cd /app && refresh plans\"",
                    ],
                    "validation_command": "docker compose exec -T scheduler_iofast sh -lc \"cd /app && validate\"",
                },
            },
            "summary": {
                "next_refresh_action": {
                    "action": "refresh_trading_plan_offline_eval",
                    "reason": "offline_eval_not_aligned_with_latest_plan",
                }
            },
            "artifacts": {"last_path": "runtime_data/test/evaluation/evidence_chain_freshness_last.json"},
            "assets": [
                {
                    "key": "trading_plan_offline_eval",
                    "status": "stale_vs_latest_plan",
                    "window_end": "2026-04-20",
                    "target_window_end": "2026-04-23",
                    "stock_selector_version_id": "",
                    "target_stock_selector_version_id": "",
                }
            ],
        }

    monkeypatch.setattr(module, "generate_evidence_chain_freshness_report", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 0
    assert "build_evidence_chain_freshness stale_required_evidence" in captured
    assert "input_root runtime_data" in captured
    assert "output_root runtime_data/test" in captured
    assert "reports_root reports/trader_plans" in captured
    assert "latest_plan_window_end 2026-04-23" in captured
    assert "latest_stock_selector_registry_version_id selector_v2" in captured
    assert "latest_plan_stock_selector_version_id selector_v1" in captured
    assert "post_adopt_freshness_status post_adopt_refresh_required" in captured
    assert "post_adopt_required_actions refresh_stock_selection_history_with_registry_current_or_wait_next_trading_day" in captured
    assert "post_adopt_preflight_command docker compose exec -T scheduler_iofast" in captured
    assert "post_adopt_formal_refresh_requires_confirmation True" in captured
    assert "post_adopt_formal_refresh_command_1 docker compose exec -T scheduler_iofast" in captured
    assert "post_adopt_formal_refresh_command_2 docker compose exec -T scheduler_iofast" in captured
    assert "post_adopt_validation_command docker compose exec -T scheduler_iofast" in captured
    assert "next_refresh_action refresh_trading_plan_offline_eval" in captured
    assert "只检查窗口新鲜度，不重算收益，不覆盖正式 latest" in captured
    assert calls == [("runtime_data", "runtime_data/test", "reports/trader_plans", True)]
