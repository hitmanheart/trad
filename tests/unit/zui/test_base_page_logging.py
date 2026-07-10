"""
文件路径：tests/unit/zui/test_base_page_logging.py
文件名：test_base_page_logging.py
文件职责：验证 BasePage 在降级初始化和安全渲染失败路径下使用参数化日志。
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from zui.base import base_page as base_page_module
from zui.base.base_page import BasePage


class _DummyPage(BasePage):
    def render_content(self) -> None:
        return None


class _BrokenPage(BasePage):
    def render_content(self) -> None:
        raise RuntimeError("boom")


def test_base_page_logs_web_performance_init_failure() -> None:
    streamlit_stub = SimpleNamespace(session_state={})
    error = RuntimeError("refresh unavailable")

    with (
        patch.object(base_page_module, "st", streamlit_stub),
        patch.object(base_page_module, "get_router", return_value=Mock()),
        patch.object(base_page_module, "apply_global_ui_style", return_value=None),
        patch.object(base_page_module, "resolve_shared_refresh_manager", side_effect=error),
        patch("logging.getLogger") as mock_get_logger,
    ):
        _DummyPage(page_name="dummy_page")

    mock_get_logger.return_value.warning.assert_called_once_with(
        "刷新管理器初始化失败，将不使用刷新管理: %s",
        error,
    )


def test_base_page_safe_render_logs_failure() -> None:
    errors: list[str] = []
    streamlit_stub = SimpleNamespace(
        session_state={},
        error=errors.append,
        checkbox=lambda *_args, **_kwargs: False,
        exception=lambda _exc: None,
        title=lambda _title: None,
    )

    with (
        patch.object(base_page_module, "st", streamlit_stub),
        patch.object(base_page_module, "get_router", return_value=Mock()),
        patch.object(base_page_module, "apply_global_ui_style", return_value=None),
        patch.object(base_page_module, "resolve_shared_refresh_manager", side_effect=RuntimeError("no refresh")),
    ):
        page = _BrokenPage(page_name="broken_page")
        with patch.object(page.logger, "error") as mock_error:
            assert page.safe_render() is False

        mock_error.assert_called_once()
        args = mock_error.call_args.args
        assert args[0] == "页面 %s 渲染失败: %s"
        assert args[1] == "broken_page"
        assert isinstance(args[2], RuntimeError)
        assert str(args[2]) == "boom"
        assert errors == ["页面渲染失败: boom"]


def test_base_page_logging_import_stays_top_level() -> None:
    path = Path("zui/base/base_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "logging" not in {alias.name for alias in node.names}:
            continue

        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(str(node.lineno))
                break
            parent = parents.get(parent)

    assert violations == []


def test_base_page_uses_shared_refresh_resolver_not_uninitialized_web_manager() -> None:
    source = Path("zui/base/base_page.py").read_text(encoding="utf-8")

    assert "get_web_performance_manager" not in source
    assert "resolve_shared_refresh_manager" in source
