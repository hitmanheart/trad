"""
文件路径：tests/unit/zui/test_news_tab_renderer_logging.py
文件名：test_news_tab_renderer_logging.py
文件职责：验证新闻管理 Tab 在失败路径下使用正式日志，而不是 logging f-string。
"""

from __future__ import annotations

import logging

import pytest

from zui.pages.data_management_page_modules import news_tab_renderer


def test_render_news_tab_logs_failure_and_reports_ui(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    errors: list[str] = []
    monkeypatch.setattr(news_tab_renderer.st, "subheader", lambda _message: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(news_tab_renderer.st, "error", errors.append)
    caplog.set_level(logging.ERROR)

    news_tab_renderer.render_news_tab(object())

    assert "渲染新闻管理标签页失败: boom" in caplog.text
    assert errors == ["新闻管理显示失败: boom"]
