"""Test configuration and global fixtures

Provide global configuration, fixtures, and utility functions needed for testing
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import warnings
from collections.abc import Generator, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

import pytest
from _pytest.warning_types import PytestReturnNotNoneWarning, PytestUnknownMarkWarning

# Set project root path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
_IN_DOCKER = os.path.exists("/.dockerenv") or os.getenv("IN_DOCKER") == "1"

# Hypothesis persists examples while generating tests.  Keep that I/O off the
# Docker Desktop /app bind mount so health checks measure the test, not 9p latency.
if _IN_DOCKER:
    from hypothesis.configuration import set_hypothesis_home_dir

    set_hypothesis_home_dir(Path("/tmp/trad_pytest_hypothesis"))
    os.environ.setdefault("TRAD_PYTEST_LOG_ROOT", "/tmp/trad_pytest_logs")

# Ensure coverage output dir exists when coverage is enabled.
# Note: coverage data/xml paths are configured under reports/coverage (see .coveragerc / CI).
try:
    (PROJECT_ROOT / "reports" / "coverage").mkdir(parents=True, exist_ok=True)
except OSError:
    pass

# Default test data root (disposable, non-SSOT).
#
# Goal: keep pytest/toolchain downloads and generated artifacts out of /app/trad_data
# by default, so they can be cleaned up centrally via temp/.
#
# Policy:
# - Respect explicit user/env settings (TRAD_DATA_DIR / TEST_DATA_DIR / DATA_DIR).
# - Otherwise route to temp/trad_data (container: /app/temp/trad_data; local: <repo>/temp/trad_data).
if not any(os.getenv(name) for name in ("TRAD_DATA_DIR", "TEST_DATA_DIR", "DATA_DIR")):
    if _IN_DOCKER:
        os.environ["TEST_DATA_DIR"] = "/app/temp/trad_data"
    else:
        os.environ["TEST_DATA_DIR"] = str(PROJECT_ROOT / "temp" / "trad_data")

# Import test managers - need to import after path setup
# ruff: noqa: E402

from tests.fixtures.coverage_cleanup import cleanup_invalid_coverage_fragments
from zinfra.config.mongo_settings import resolve_mongo_db_name, resolve_mongo_uri
from zinfra.config.redis_settings import resolve_redis_db, resolve_redis_host, resolve_redis_port

pytest_plugins = ("tests.fixtures.common",)

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if os.getenv("TESTING") else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)


def _mongo_host_port_from_uri(uri: str) -> tuple[str, int]:
    """Best-effort parse for mongodb:// URIs (single-host).

    Tests keep a host/port-shaped config dict for legacy callers, but env SSOT is URI.
    """
    parsed = urlparse(uri)
    netloc = parsed.netloc or parsed.path
    if "@" in netloc:
        netloc = netloc.split("@", 1)[1]
    hostport = netloc.split(",", 1)[0]
    if ":" in hostport:
        host, raw_port = hostport.rsplit(":", 1)
        try:
            return host, int(raw_port)
        except ValueError:
            return host, 27017
    return hostport, 27017


# Test configuration
_mongo_uri = resolve_mongo_uri(default="mongodb://mongo-test:27017")
_mongo_host, _mongo_port = _mongo_host_port_from_uri(_mongo_uri)
_mongo_db_name = resolve_mongo_db_name(default="trad_test")
_redis_host = resolve_redis_host(default="redis-test")
_redis_port = resolve_redis_port(default=6379)
_redis_db = resolve_redis_db(default=1)

TEST_CONFIG = {
    "cache": {"type": "memory", "ttl": 300},
    "data": {"source": "mock", "base_path": "test_data"},
    "services": {"mock_mode": True},
    "mongo": {
        "host": _mongo_host,
        "port": _mongo_port,
        "database": _mongo_db_name,
    },
    "redis": {
        "host": _redis_host,
        "port": _redis_port,
        "db": _redis_db,
    },
}

AUTO_UNIT_MARKER_TOP_LEVEL_DIRS = frozenset(
    {
        "backtest",
        "base",
        "config",
        "contracts",
        "core",
        "indicators",
        "news",
        "services",
        "strategies",
        "tools",
        "trad_data",
        "ui",
        "unit",
        "zapi",
        "zinfra",
    }
)
AUTO_UNIT_MARKER_FILE_PATHS = frozenset(
    {
        "tests/api/test_evolution_models.py",
    }
)
AUTO_INTEGRATION_MARKER_FILE_PATHS = frozenset(
    {
        "tests/api/test_endpoints.py",
    }
)
AUTO_UNIT_MARKER_DIR_PATHS = frozenset(
    {
        "tests/zservices/governance",
        "tests/zservices/handlers",
        "tests/zservices/market_env",
        "tests/zservices/preflight",
        "tests/zservices/services",
        "tests/zservices/visualization",
    }
)
AUTO_UNIT_MARKER_FILE_PREFIXES = tuple(f"{path}/" for path in AUTO_UNIT_MARKER_DIR_PATHS)
AUTO_UNIT_MARKER_FILE_PATHS_EXTRA = frozenset(
    {
        "tests/zservices/jobs/test_scheduler_helpers.py",
        "tests/zservices/jobs/test_task_queue_manager_config.py",
        "tests/zservices/jobs/test_tradability_snapshot_gate_config.py",
    }
)


def pytest_configure(config: pytest.Config) -> None:
    """Register markers并统一告警过滤（测试层降噪，不影响生产逻辑）"""
    cleanup_invalid_coverage_fragments(PROJECT_ROOT)

    for marker in (
        "unit: marks tests as unit tests",
        "integration: marks tests as integration tests",
        "e2e: marks tests as end-to-end tests",
        "benchmark: marks tests as benchmark tests",
        "slow: marks tests as slow",
        "asyncio: marks asyncio tests",
        "timeout: marks timeout-enforced tests",
    ):
        config.addinivalue_line("markers", marker)

    # 仅在测试层过滤噪声告警，保持生产逻辑原样
    warnings.filterwarnings("ignore", category=PytestReturnNotNoneWarning)
    warnings.filterwarnings("ignore", category=PytestUnknownMarkWarning)
    warnings.filterwarnings(
        "ignore",
        message="^It is deprecated to return a value that is not None from a test case",
    )
    warnings.filterwarnings(
        "ignore",
        message="return a value that is not None from a test case",
        category=DeprecationWarning,
        module="unittest.case",
    )
    warnings.filterwarnings(
        "ignore", message="^pkg_resources is deprecated as an API.*py_mini_racer"
    )
    warnings.filterwarnings(
        "ignore", message="^pkg_resources is deprecated as an API", module="py_mini_racer"
    )
    warnings.filterwarnings(
        "ignore", message="Discarding nonzero nanoseconds in conversion."
    )
    warnings.filterwarnings(
        "ignore",
        message="X does not have valid feature names, but StandardScaler was fitted with feature names",
        module="sklearn.utils.validation",
    )
    warnings.filterwarnings(
        "ignore",
        message="invalid value encountered in subtract",
        category=RuntimeWarning,
        module="zcore.training.reward_mechanism",
    )


def _auto_layer_marker_for_path(path: Path) -> str | None:
    """Return the pytest layer marker implied by a test file path."""
    normalized = path.as_posix()
    if (
        normalized in AUTO_UNIT_MARKER_FILE_PATHS
        or normalized in AUTO_UNIT_MARKER_FILE_PATHS_EXTRA
        or normalized.startswith(AUTO_UNIT_MARKER_FILE_PREFIXES)
    ):
        return "unit"
    if normalized in AUTO_INTEGRATION_MARKER_FILE_PATHS:
        return "integration"
    parts = tuple(normalized.split("/"))
    if len(parts) < 2 or parts[0] != "tests":
        return None
    if parts[1] in AUTO_UNIT_MARKER_TOP_LEVEL_DIRS:
        return "unit"
    if parts[1] == "integration" or "integration" in parts[1:-1]:
        return "integration"
    if parts[1] == "e2e" or "e2e" in parts[1:-1]:
        return "e2e"
    return None


def _test_path_relative_to_project(path: Path) -> Path | None:
    if not path.is_absolute():
        return path
    try:
        return path.relative_to(PROJECT_ROOT)
    except ValueError:
        return None


class _TestPathItem(Protocol):
    @property
    def nodeid(self) -> str: ...

    @property
    def fspath(self) -> object: ...


def _test_path_from_item(item: _TestPathItem) -> Path | None:
    node_path = str(getattr(item, "nodeid", "")).split("::", 1)[0]
    if node_path:
        return Path(node_path)
    return _test_path_relative_to_project(Path(str(item.fspath)))


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> Generator[None, None, None]:
    """Add unit/integration/e2e markers from test paths before -m filtering."""
    del config
    for item in items:
        rel_path = _test_path_from_item(item)
        if rel_path is None:
            continue
        layer = _auto_layer_marker_for_path(rel_path)
        if layer:
            item.add_marker(getattr(pytest.mark, layer))
            item.keywords[layer] = True
    yield


@pytest.fixture(scope="session")
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    """Create event loop"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ==================== Enhanced test fixtures ====================


@pytest.fixture(scope="function", autouse=True)
def isolated_test_environment(request: pytest.FixtureRequest) -> Iterator[object]:
    """Automatic isolated test environment fixture

    Provide completely isolated environment for each test function:
    - Reset all singleton instances
    - Clear all caches
    - Ensure state isolation between tests
    """
    from tests.test_state_manager import get_test_state_manager

    test_name = request.node.name
    state_manager = get_test_state_manager()

    with state_manager.isolate_test_environment(test_name) as context:
        from bootstrap_app_services import register_di_lifecycle_services
        from zinfra.di.container import Container
        from zinfra.persistence.unified_data_manager_factory import (
            UnifiedDataManagerFactory,
            clear_configured_unified_data_manager_factory_for_tests,
            configure_unified_data_manager_factory,
        )

        # Tests are a separate composition root: production must still fail fast
        # when its provider has not been configured by bootstrap_app_services.
        register_di_lifecycle_services(Container())
        factory = UnifiedDataManagerFactory()
        configure_unified_data_manager_factory(lambda: factory)
        try:
            yield context
        finally:
            UnifiedDataManagerFactory.clear_instances()
            clear_configured_unified_data_manager_factory_for_tests()


@pytest.fixture(scope="function")
def clean_database(request: pytest.FixtureRequest) -> Iterator[object]:
    """Clean database fixture

    Provide independent database container for tests that need database:
    - Independent MongoDB and Redis instances
    - Complete isolation between tests
    - Automatic resource cleanup
    """
    from tests.test_container_manager import create_isolated_container

    test_name = request.node.name

    with create_isolated_container(test_name) as context:
        yield context


@pytest.fixture(scope="function")
def reset_singletons() -> Iterator[None]:
    """Reset singletons fixture

    Explicitly reset all singleton instances, for tests that need specific singleton states
    """
    from tests.test_state_manager import get_test_state_manager

    state_manager = get_test_state_manager()

    # Reset before test
    state_manager.reset_all_singletons()

    yield

    # Reset again after test
    state_manager.reset_all_singletons()


@pytest.fixture(scope="function")
def mock_config() -> dict[str, dict[str, object]]:
    """Mock configuration fixture"""
    return {
        "mongodb": {"host": "localhost", "port": 27017, "database": "test_db"},
        "redis": {"host": "localhost", "port": 6379, "db": 0},
        "cache": {"type": "memory", "ttl": 300},
    }


# ==================== Compatibility maintained original fixtures ====================


@pytest.fixture
def test_config() -> dict[str, object]:
    """Test configuration"""
    return TEST_CONFIG.copy()


# Import business data generator
# (already imported at top of file)


@pytest.fixture
def business_data_generator() -> object:
    """Business data generator fixture"""
    from tests.test_data_generator import BusinessDataGenerator

    return BusinessDataGenerator(seed=42)


@pytest.fixture
def complete_workflow_data() -> dict[str, object]:
    """Complete workflow test data"""
    from tests.test_data_generator import TestDataFactory

    if hasattr(TestDataFactory, "create_complete_workflow_data"):
        return TestDataFactory.create_complete_workflow_data()
    return {
        "market_data": {},
        "signals": [],
        "positions": [],
        "config": {},
        "error_scenarios": [],
    }


@pytest.fixture
def performance_test_data() -> dict[str, object]:
    """Performance test data"""
    from tests.test_data_generator import TestDataFactory

    if hasattr(TestDataFactory, "create_performance_test_data"):
        return TestDataFactory.create_performance_test_data("medium")
    return {
        "symbols": [],
        "market_data_count": 0,
        "signals_count": 0,
        "estimated_memory_mb": 0,
    }


def create_test_context(test_name: str, **kwargs) -> dict[str, Any]:
    """Create test context"""
    context = {
        "test_name": test_name,
        "timestamp": datetime.now(),
        "trace_id": f"test_{test_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "environment": "test",
    }
    context.update(kwargs)
    return context


def validate_test_data(data: Any, schema: dict[str, Any]) -> bool:
    """Validate test data format"""
    if not isinstance(data, dict):
        return False

    for key, expected_type in schema.items():
        if key not in data:
            return False
        if not isinstance(data[key], expected_type):
            return False

    return True
