"""
文件路径：tests/unit/test_fixture_plugin_exposure_guard.py
文件名：test_fixture_plugin_exposure_guard.py
文件职责：防回流护栏；确保可复用 fixture 模块通过 tests/conftest.py 的 pytest_plugins 暴露。
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path


def _pytest_plugins_from_conftest(conftest_path: Path) -> tuple[str, ...]:
    tree = ast.parse(conftest_path.read_text(encoding="utf-8"), filename=str(conftest_path))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "pytest_plugins" for target in node.targets):
            continue
        value = ast.literal_eval(node.value)
        if isinstance(value, str):
            return (value,)
        if isinstance(value, (tuple, list)) and all(isinstance(item, str) for item in value):
            return tuple(value)
    return ()


def test_common_fixture_plugin_is_exposed_and_importable() -> None:
    root = Path(__file__).resolve().parents[2]
    plugins = _pytest_plugins_from_conftest(root / "tests" / "conftest.py")

    assert "tests.fixtures.common" in plugins
    for plugin in plugins:
        importlib.import_module(plugin)

