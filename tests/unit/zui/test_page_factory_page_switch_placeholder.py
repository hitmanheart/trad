"""
文件路径：tests/unit/zui/test_page_factory_page_switch_placeholder.py
文件名：test_page_factory_page_switch_placeholder.py
文件职责：保护页面切换时的即时占位，避免慢页面加载期间继续残留上一个页面内容。
"""

from __future__ import annotations

from types import TracebackType
from typing import Any, Self, cast

import pytest

from zui import page_factory as page_factory_mod
from zui.page_factory import PageFactory


class _SessionState(dict[str, Any]):
    def __getattr__(self, key: str) -> Any:
        return self[key]

    def __setattr__(self, key: str, value: Any) -> None:
        self[key] = value


class _Placeholder:
    def __init__(self, events: list[str]) -> None:
        self._events = events

    def container(self) -> Self:
        return self

    def __enter__(self) -> Self:
        self._events.append("placeholder_enter")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._events.append("placeholder_exit")

    def empty(self) -> None:
        self._events.append("placeholder_empty")


class _FakeStreamlit:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.session_state = _SessionState(current_page="data_management")

    def empty(self) -> _Placeholder:
        self.events.append("empty")
        return _Placeholder(self.events)

    def info(self, text: str) -> None:
        self.events.append(f"info:{text}")


def test_render_current_page_shows_switch_placeholder_before_render(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_st = _FakeStreamlit()
    monkeypatch.setattr(page_factory_mod, "st", fake_st)

    factory = cast(Any, PageFactory)()
    factory._pages = {"data_management": lambda: fake_st.events.append("render")}
    factory._lazy_loaded = {"data_management"}

    factory.render_current_page()

    assert fake_st.events == [
        "empty",
        "placeholder_enter",
        "info:正在打开数据管理...",
        "placeholder_exit",
        "placeholder_empty",
        "placeholder_enter",
        "render",
        "placeholder_exit",
    ]
