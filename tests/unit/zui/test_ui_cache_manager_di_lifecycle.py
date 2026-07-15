"""
文件路径：tests/unit/zui/test_ui_cache_manager_di_lifecycle.py
文件名：test_ui_cache_manager_di_lifecycle.py
文件职责：验证 UI 缓存管理器通过 web_performance DI 生命周期解析，不再自建模块级单例。
"""

from __future__ import annotations

import ast
from pathlib import Path

from zinfra.di.container import Container
from zinfra.web_performance.di_lifecycle import (
    clear_configured_web_performance_container_for_tests,
    configure_web_performance_container,
)
from zui.utils.ui_cache_manager import UICacheManager, get_ui_cache_manager, reset_ui_cache_manager, resolve_ui_cache_backend


class _MemoryUICacheBackend:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def get(self, key: str, default: object = None) -> object:
        return self.values.get(key, default)

    def set(self, key: str, value: object, ttl: int | None = None) -> bool:
        self.values[key] = value
        return True

    def delete(self, key: str) -> bool:
        self.values.pop(key, None)
        return True

    def invalidate_pattern(self, pattern: str) -> int:
        prefix = pattern.removesuffix("*")
        keys = [key for key in self.values if key.startswith(prefix)]
        for key in keys:
            self.values.pop(key, None)
        return len(keys)

    def get_cache_info(self) -> dict[str, object]:
        return {"detailed_stats": {}}


def test_ui_cache_manager_prefers_explicit_backend() -> None:
    backend = _MemoryUICacheBackend()

    resolved = resolve_ui_cache_backend(backend)
    manager = UICacheManager(cache_manager=backend)

    assert resolved is backend
    assert manager.set_service_status({"status": "ok"}, service_key="download") is True
    assert manager.get_service_status("download") == {"status": "ok"}


def test_ui_cache_manager_uses_web_performance_di_lifecycle_singleton() -> None:
    container = Container()
    configure_web_performance_container(lambda: container)
    reset_ui_cache_manager()
    try:
        first = get_ui_cache_manager()
        second = get_ui_cache_manager()

        assert first is second
    finally:
        reset_ui_cache_manager()
        clear_configured_web_performance_container_for_tests()


def test_ui_cache_manager_no_longer_uses_module_level_singleton_or_uninitialized_web_manager() -> None:
    source = Path("zui/utils/ui_cache_manager.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    assigned_names = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in ([node.target] if isinstance(node, ast.AnnAssign) else node.targets)
        if isinstance(target, ast.Name)
    }

    assert "_ui_cache_manager" not in assigned_names
    assert "_manager_lock" not in source
    assert "get_web_performance_manager" not in source
    assert "get_or_register_container_singleton" in source
