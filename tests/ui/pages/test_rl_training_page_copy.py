"""
文件路径：tests/ui/pages/test_rl_training_page_copy.py
文件名：test_rl_training_page_copy.py
文件职责：保护 RL 训练总览页的人话化状态与空值展示，避免 UI 回退为原始状态码。
"""

from __future__ import annotations

from zui.pages.rl_training_page import _path_text, _status_text, _text_or_dash


def test_status_text_humanizes_common_status_codes() -> None:
    assert _status_text("missing") == "暂缺"
    assert _status_text("completed") == "已完成"
    assert _status_text("running") == "运行中"
    assert _status_text("unknown") == "未知"


def test_text_or_dash_and_path_text_handle_empty_values() -> None:
    assert _text_or_dash("") == "-"
    assert _text_or_dash(None) == "-"
    assert _path_text("") == "暂缺"
    assert _path_text(None) == "暂缺"
