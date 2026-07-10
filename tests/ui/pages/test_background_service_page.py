"""BackgroundServicePage 的最小行为测试（真实语义优先，避免演示/模拟数据）。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pandas as pd
import pytest

from zui.pages.background_service_page import BackgroundServicePage


def test_render_status_tab_shows_info_when_no_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    page = BackgroundServicePage()

    monkeypatch.setattr("zui.pages.background_service_page.st.subheader", lambda *_a, **_k: None)
    info = MagicMock()
    monkeypatch.setattr("zui.pages.background_service_page.st.info", info)

    monkeypatch.setattr(
        "zui.pages.background_service_page.get_background_services_status",
        lambda: [],
    )

    page._render_status_tab()
    assert info.called is True


def test_render_status_tab_renders_dataframe_when_rows_present(monkeypatch: pytest.MonkeyPatch) -> None:
    page = BackgroundServicePage()

    monkeypatch.setattr("zui.pages.background_service_page.st.subheader", lambda *_a, **_k: None)
    dataframe = MagicMock()
    monkeypatch.setattr("zui.pages.background_service_page.st.dataframe", dataframe)
    monkeypatch.setattr("zui.pages.background_service_page.st.button", lambda *_a, **_k: False)

    rows = [
        {
            "service_id": "svc1",
            "display_name": "Service One",
            "status": "running",
            "service_type": "test",
        },
    ]
    monkeypatch.setattr(
        "zui.pages.background_service_page.get_background_services_status",
        lambda: rows,
    )

    page._render_status_tab()

    assert dataframe.called is True
    args, kwargs = dataframe.call_args
    assert args, "expected dataframe(df, ...) call"
    assert isinstance(args[0], pd.DataFrame)


def test_render_ops_tab_handles_manager_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    page = BackgroundServicePage()

    monkeypatch.setattr("zui.pages.background_service_page.st.subheader", lambda *_a, **_k: None)
    error = MagicMock()
    caption = MagicMock()
    monkeypatch.setattr("zui.pages.background_service_page.st.error", error)
    monkeypatch.setattr("zui.pages.background_service_page.st.caption", caption)

    def _raise() -> None:
        raise RuntimeError("manager unavailable")

    monkeypatch.setattr("zui.pages.background_service_page.resolve_background_service_manager", _raise)

    page._render_ops_tab()

    assert error.called is True
    assert caption.called is True
