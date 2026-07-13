"""
文件路径：tests/tools/test_replay_weekly_stock_selection_history.py
文件名：test_replay_weekly_stock_selection_history.py
文件职责：
- 验证 replay_weekly_stock_selection_history 工具已脱离退役 MOE 周对比服务；
- 验证工具会复用 Team Gate 已独立出的本地 replay helper；
- 验证工具入口不再暴露任何退役 MOE 参数，避免继续生成误导性残留。
"""

from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

import pytest

from tools import replay_weekly_stock_selection_history as m


def test_replay_weekly_stock_selection_history_no_longer_imports_moe_weekly_compare_service() -> None:
    src = Path("tools/replay_weekly_stock_selection_history.py").read_text(encoding="utf-8")
    assert "stock_selection_moe_weekly_compare_service" not in src


def test_replay_weekly_stock_selection_history_main_uses_team_gate_replay_helper(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.team_gate_long_window_compare_service as tg_service

    captured: dict[str, object] = {}
    monkeypatch.chdir(tmp_path)

    def _fake_enforce_offline_env(**_: object) -> AbstractContextManager[None]:
        return nullcontext()

    def _fake_ensure_trading_calendar_ready(**_: object) -> list[str]:
        return ["2026-03-03", "2026-03-04", "2026-03-06", "2026-03-10"]

    monkeypatch.setattr(offline_mode, "enforce_offline_env", _fake_enforce_offline_env)
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        _fake_ensure_trading_calendar_ready,
    )

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "success": True,
            "failed_days": 0,
            "written": {"sl": 2},
        }

    monkeypatch.setattr(tg_service, "_replay_stock_selection_history_for_days", _fake_replay)
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-03-03",
            "--end-day",
            "2026-03-10",
            "--trader-types",
            "stable,trend",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert captured.get("trading_days") == ["2026-03-06", "2026-03-10"]
    assert captured.get("trader_types") == ["stable", "trend"]
    assert captured.get("overwrite") is False
    assert captured.get("progress_path") is None
    assert captured.get("snapshot_out_dir") == Path("runtime_data") / "stock_selection_history"
    out = capsys.readouterr().out
    assert "picked_days=2" in out
    assert '"alignment_mode": "formal-current"' in out
    assert '"success": true' in out


def test_replay_weekly_stock_selection_history_rejects_non_string_calendar_rows() -> None:
    with pytest.raises(TypeError, match="trading calendar must return list\[str\]"):
        m._require_trading_days(["2026-03-06", 7])
