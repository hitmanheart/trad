"""
文件路径：tests/unit/test_pytest_layer_marker_autoload.py
文件名：test_pytest_layer_marker_autoload.py
文件职责：验证 pytest unit/integration/e2e 分层 marker 可由测试目录自动派生。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from tests.conftest import (
    PROJECT_ROOT,
    _auto_layer_marker_for_path,
    _test_path_from_item,
    _test_path_relative_to_project,
)


def test_auto_layer_marker_for_top_level_test_dirs() -> None:
    assert _auto_layer_marker_for_path(Path("tests/unit/test_example.py")) == "unit"
    assert _auto_layer_marker_for_path(Path("tests/integration/test_example.py")) == "integration"
    assert _auto_layer_marker_for_path(Path("tests/e2e/test_example.py")) == "e2e"


def test_auto_layer_marker_for_unit_like_top_level_dirs() -> None:
    for top_level_dir in (
        "backtest",
        "contracts",
        "core",
        "news",
        "services",
        "strategies",
        "tools",
        "trad_data",
        "ui",
        "zinfra",
    ):
        assert _auto_layer_marker_for_path(Path(f"tests/{top_level_dir}/test_example.py")) == "unit"


def test_auto_layer_marker_for_nested_layer_dirs() -> None:
    assert (
        _auto_layer_marker_for_path(Path("tests/migration/integration/test_example.py"))
        == "integration"
    )
    assert _auto_layer_marker_for_path(Path("tests/migration/e2e/test_example.py")) == "e2e"


def test_auto_layer_marker_for_file_level_overrides() -> None:
    assert _auto_layer_marker_for_path(Path("tests/api/test_evolution_models.py")) == "unit"
    assert _auto_layer_marker_for_path(Path("tests/api/test_endpoints.py")) == "integration"


def test_auto_layer_marker_for_zservices_unit_whitelist() -> None:
    for rel_path in (
        "tests/zservices/governance/test_data_operation_service_adapter.py",
        "tests/zservices/handlers/test_universe_resolver.py",
        "tests/zservices/preflight/test_raw_snapshot_coverage_audit_service.py",
        "tests/zservices/services/test_unified_service_registry.py",
        "tests/zservices/visualization/test_visualization_service.py",
        "tests/zservices/jobs/test_task_queue_manager_config.py",
    ):
        assert _auto_layer_marker_for_path(Path(rel_path)) == "unit"


def test_auto_layer_marker_does_not_guess_other_dirs() -> None:
    assert _auto_layer_marker_for_path(Path("tests/api/test_example.py")) is None
    assert _auto_layer_marker_for_path(Path("tests/zservices/test_example.py")) is None
    assert _auto_layer_marker_for_path(Path("tests/zservices/trading/test_example.py")) is None
    assert _auto_layer_marker_for_path(Path("tests/zservices/training/test_example.py")) is None
    assert _auto_layer_marker_for_path(Path("tests/zservices/data/test_example.py")) is None
    assert _auto_layer_marker_for_path(Path("other/unit/test_example.py")) is None


def test_test_path_relative_to_project_handles_relative_and_absolute_paths() -> None:
    rel = Path("tests/unit/test_example.py")
    assert _test_path_relative_to_project(rel) == rel
    assert _test_path_relative_to_project(PROJECT_ROOT / rel) == rel


def test_test_path_from_item_prefers_pytest_nodeid() -> None:
    item = SimpleNamespace(
        nodeid="tests/unit/test_example.py::test_case",
        fspath=PROJECT_ROOT / "unexpected.py",
    )
    assert _test_path_from_item(item) == Path("tests/unit/test_example.py")
