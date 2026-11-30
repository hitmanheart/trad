"""
文件路径：tests/tools/test_archive_sector_snapshot_once.py
文件名：test_archive_sector_snapshot_once.py
文件职责：验证退役命令以失败状态指向正式刷新入口。
"""

from __future__ import annotations

import pytest

from tools.diagnostics.archive_sector_snapshot_once import main


def test_retired_archive_command_points_to_scheduler(capsys: pytest.CaptureFixture[str]) -> None:
    assert main() == 2

    captured = capsys.readouterr()
    assert not captured.out
    assert "正式 scheduler" in captured.err
    assert "ths_index 和 ths_member" in captured.err
