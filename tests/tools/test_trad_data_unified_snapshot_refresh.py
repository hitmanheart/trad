"""
文件路径：tests/tools/test_trad_data_unified_snapshot_refresh.py
文件名：test_trad_data_unified_snapshot_refresh.py
文件职责：验证统一数据快照 CLI 仅解析 refresh 回执，不触发真实复制或回执写入。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import tools.trad_data_unified_snapshot_refresh as tool


def _mock_args(tmp_path: Path, *, force: bool = False) -> argparse.Namespace:
    return argparse.Namespace(
        source=str(tmp_path / "source"),
        dest=str(tmp_path / "snapshot"),
        force=force,
    )


def test_main_reads_nested_snapshot_and_numeric_elapsed_from_mock_refresh(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setattr(tool, "_parse_args", lambda: _mock_args(tmp_path))
    calls: list[dict[str, object]] = []

    def _refresh(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {
            "status": "ready_after_refresh",
            "snapshot": {"stock_daily": {"latest_trade_date": "2026-07-10"}},
            "elapsed_sec": 12.5,
            "receipt_id": "receipt_ut",
        }

    monkeypatch.setattr(tool, "ensure_snapshot_ready", _refresh)

    assert tool.main() == 0
    assert calls == [
        {
            "source_root": tmp_path / "source",
            "snapshot_root": tmp_path / "snapshot",
            "required_end_date": None,
            "refresh_reason": "manual_cli_refresh",
            "force_refresh": True,
        }
    ]
    assert capsys.readouterr().out == (
        "ok: refreshed unified snapshot (latest_stock_daily_ymd=2026-07-10) "
        "elapsed=12.5s receipt_id=receipt_ut\n"
    )


def test_main_defaults_malformed_snapshot_and_elapsed_without_real_refresh(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setattr(tool, "_parse_args", lambda: _mock_args(tmp_path))
    monkeypatch.setattr(
        tool,
        "ensure_snapshot_ready",
        lambda **_kwargs: {
            "status": "ready_after_refresh",
            "snapshot": ["not-a-dict"],
            "elapsed_sec": True,
            "receipt_id": "receipt_ut",
        },
    )

    assert tool.main() == 0
    assert capsys.readouterr().out == (
        "ok: refreshed unified snapshot (latest_stock_daily_ymd=) "
        "elapsed=0.0s receipt_id=receipt_ut\n"
    )


def test_main_returns_nonzero_when_snapshot_has_active_readers(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setattr(tool, "_parse_args", lambda: _mock_args(tmp_path))
    monkeypatch.setattr(
        tool,
        "ensure_snapshot_ready",
        lambda **_kwargs: {"status": "snapshot_in_use", "active_reader_count": 2},
    )

    assert tool.main() == 2
    assert capsys.readouterr().out == "blocked: unified snapshot refresh status=snapshot_in_use\n"
