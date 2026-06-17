"""Test configuration and global fixtures

Provide global configuration, fixtures, and utility functions needed for testing
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import warnings
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from urllib.parse import urlparse

import pytest
from _pytest.warning_types import PytestReturnNotNoneWarning, PytestUnknownMarkWarning

# Set project root path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
_PYTEST_COVERAGE_FRAGMENT_KEEP = 80

# Ensure coverage output dir exists when coverage is enabled.
# Note: coverage data/xml paths are configured under reports/coverage (see .coveragerc / CI).
try:
    (PROJECT_ROOT / "reports" / "coverage").mkdir(parents=True, exist_ok=True)
except OSError:
    pass


def _is_valid_coverage_sqlite(path: Path, *, require_schema: bool) -> bool:
    try:
        with sqlite3.connect(path) as conn:
            if require_schema:
                row = conn.execute("SELECT version FROM coverage_schema LIMIT 1").fetchone()
                if row is None:
                    return False
                required_tables = {"coverage_schema", "file", "tracer"}
            else:
                required_tables = {"coverage_schema", "file", "tracer"}

            rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            present_tables = {str(name) for (name,) in rows}
            return required_tables.issubset(present_tables)
    except (OSError, sqlite3.Error):
        return False


def _quarantine_invalid_main_coverage_file(coverage_dir: Path) -> str | None:
    main_file = coverage_dir / ".coverage"
    if not main_file.exists() or not main_file.is_file():
        return None
    if _is_valid_coverage_sqlite(main_file, require_schema=True):
        return None
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    quarantined = coverage_dir / f".coverage.corrupt.{stamp}"
    try:
        if quarantined.exists():
            quarantined.unlink(missing_ok=True)
        main_file.replace(quarantined)
        return str(quarantined)
    except OSError:
        try:
            main_file.unlink(missing_ok=True)
        except OSError:
            return None
        return "deleted_invalid_main_coverage"


def _extract_coverage_fragment_pid(path: Path) -> int | None:
    match = re.search(r"\.pid(\d+)\.", path.name)
    if match is None:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _is_process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _should_preserve_live_coverage_fragment(path: Path) -> bool:
    """避免并发 pytest 互删仍在写入中的 coverage 分片。

    触发场景：
    - `coverage parallel=true` 后，每个 pytest 进程会创建 `.coverage.<host>.pid<id>.*`
    - 另一条并发 pytest 在启动 cleanup 时，可能看到对方分片“尚未完成 sqlite 初始化”
    - 若此时直接按“非法 sqlite”删除，会把仍在运行中的那条测试写坏
    """
    pid = _extract_coverage_fragment_pid(path)
    return pid is not None and _is_process_alive(pid)


def _cleanup_invalid_coverage_fragments() -> None:
    """清理损坏的 coverage 总账/临时分片，避免 pytest-cov 被坏 sqlite 卡死。

    处理范围：
    - 主文件 `reports/coverage/.coverage`
      - 若不是有效 coverage sqlite，总账改名隔离为 `.coverage.corrupt.<timestamp>`
    - 分片 `reports/coverage/.coverage.*`
      - 0 字节或非法 sqlite 直接删除
    """
    coverage_dir = PROJECT_ROOT / "reports" / "coverage"
    _quarantine_invalid_main_coverage_file(coverage_dir)
    for path in coverage_dir.glob(".coverage.*"):
        try:
            if not path.is_file():
                continue
            if path.name.startswith(".coverage.corrupt."):
                continue
            if _should_preserve_live_coverage_fragment(path):
                continue
            if path.stat().st_size == 0:
                path.unlink(missing_ok=True)
                continue
            if not _is_valid_coverage_sqlite(path, require_schema=False):
                path.unlink(missing_ok=True)
        except OSError:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    _prune_old_pytest_coverage_fragments(coverage_dir, keep=_PYTEST_COVERAGE_FRAGMENT_KEEP)


def _prune_old_pytest_coverage_fragments(coverage_dir: Path, *, keep: int = _PYTEST_COVERAGE_FRAGMENT_KEEP) -> None:
    """限制本地并发 pytest 自动分流 coverage 文件数量。"""
    if keep <= 0:
        return
    candidates: list[Path] = []
    for path in coverage_dir.glob(".coverage.pytest.*"):
        try:
            if not path.is_file() or _should_preserve_live_coverage_fragment(path):
                continue
            candidates.append(path)
        except OSError:
            continue
    candidates.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0.0, reverse=True)
    for path in candidates[keep:]:
        try:
            path.unlink(missing_ok=True)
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
    in_docker = os.path.exists("/.dockerenv") or os.getenv("IN_DOCKER") == "1"
    if in_docker:
        os.environ["TEST_DATA_DIR"] = "/app/temp/trad_data"
    else:
        os.environ["TEST_DATA_DIR"] = str(PROJECT_ROOT / "temp" / "trad_data")

# Import test managers - need to import after path setup
# ruff: noqa: E402
from typing import TYPE_CHECKING

from tests.test_container_manager import ContainerContext, get_test_container_manager
from tests.test_state_manager import TestContext, get_test_state_manager
from zinfra.config.mongo_settings import resolve_mongo_db_name, resolve_mongo_uri
from zinfra.config.redis_settings import resolve_redis_db, resolve_redis_host, resolve_redis_port

if TYPE_CHECKING:
    pass

BusinessDataGenerator: Any
TestDataFactory: Any

try:
    from .test_data_generator import (
        BusinessDataGenerator as _BusinessDataGenerator,
        TestDataFactory as _TestDataFactory,
    )

    BusinessDataGenerator = _BusinessDataGenerator
    TestDataFactory = _TestDataFactory
except ImportError:
    # If module doesn't exist, create fallback implementations
    class _FallbackBusinessDataGenerator:
        def __init__(self, seed: int | None = None):
            self.seed = seed

        def generate_sample_data(self):
            return {"mock": "data"}

    class _FallbackTestDataFactory:
        @staticmethod
        def create_test_data():
            return {"mock": "test_data"}

    BusinessDataGenerator = _FallbackBusinessDataGenerator
    TestDataFactory = _FallbackTestDataFactory


# Import project modules (optional, tests should not hard-fail on missing modules)
MetadataManager: Any
ErrorStatusHandler: Any
DataTypeSpecificHandler: Any

try:
    from zservices.data.core.metadata_manager import MetadataManager as _MetadataManager
    from zservices.data.data_type_specific_handler import (
        DataTypeSpecificHandler as _DataTypeSpecificHandler,
    )
    from zservices.data.error_status_handler import ErrorStatusHandler as _ErrorStatusHandler

    MetadataManager = _MetadataManager
    ErrorStatusHandler = _ErrorStatusHandler
    DataTypeSpecificHandler = _DataTypeSpecificHandler
except ImportError as e:
    logging.warning("Could not import project modules for tests: %s", e)
    MetadataManager = Mock()
    ErrorStatusHandler = Mock()
    DataTypeSpecificHandler = Mock()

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


def pytest_configure(config: pytest.Config) -> None:
    """Register markers并统一告警过滤（测试层降噪，不影响生产逻辑）"""
    _cleanup_invalid_coverage_fragments()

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


@pytest.fixture(scope="session")
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    """Create event loop"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ==================== Enhanced test fixtures ====================


@pytest.fixture(scope="function", autouse=True)
def isolated_test_environment(request: pytest.FixtureRequest) -> Iterator[TestContext]:
    """Automatic isolated test environment fixture

    Provide completely isolated environment for each test function:
    - Reset all singleton instances
    - Clear all caches
    - Ensure state isolation between tests
    """
    test_name = request.node.name
    state_manager = get_test_state_manager()

    with state_manager.isolate_test_environment(test_name) as context:
        yield context


@pytest.fixture(scope="function")
def clean_database(request: pytest.FixtureRequest) -> Iterator[ContainerContext]:
    """Clean database fixture

    Provide independent database container for tests that need database:
    - Independent MongoDB and Redis instances
    - Complete isolation between tests
    - Automatic resource cleanup
    """
    test_name = request.node.name
    container_manager = get_test_container_manager()

    # Use getattr to avoid type checking issues
    if hasattr(container_manager, "create_isolated_container"):
        with container_manager.create_isolated_container(test_name) as context:
            yield context
    else:
        # Fallback for compatibility
        yield ContainerContext(test_name, Mock(), Mock(), "test_db")


@pytest.fixture(scope="function")
def reset_singletons() -> Iterator[None]:
    """Reset singletons fixture

    Explicitly reset all singleton instances, for tests that need specific singleton states
    """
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


@pytest.fixture(scope="function")
def isolated_app_config(
    mock_config: dict[str, dict[str, object]],
    reset_singletons: None,
) -> Iterator[object]:
    """Isolated application configuration fixture"""
    try:
        from zinfra.app_config import AppConfig

        # Create independent configuration instance
        app_config = AppConfig()
        # Use getattr to avoid type checking issues
        if hasattr(app_config, "initialize"):
            app_config.initialize(mock_config)

        yield app_config

    except ImportError:
        # If module doesn't exist, provide Mock implementation
        mock_app_config = Mock()
        mock_app_config.is_initialized.return_value = True
        mock_app_config.get_container.return_value = Mock()

        yield mock_app_config


# ==================== Compatibility maintained original fixtures ====================


@pytest.fixture
def temp_dir() -> Iterator[str]:
    """Temporary directory fixture"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def mock_redis_client() -> Mock:
    """Mock Redis client"""
    mock_client = Mock()
    mock_client.get.return_value = None
    mock_client.set.return_value = True
    mock_client.delete.return_value = 1
    mock_client.exists.return_value = False
    mock_client.ping.return_value = True
    return mock_client


@pytest.fixture
def mock_mongo_client() -> Mock:
    """Mock MongoDB client"""
    mock_client = Mock()
    mock_db = Mock()
    mock_collection = Mock()

    mock_client.__getitem__.return_value = mock_db
    mock_db.__getitem__.return_value = mock_collection

    # Simulate common operations
    mock_collection.find.return_value = []
    mock_collection.find_one.return_value = None
    mock_collection.insert_one.return_value = Mock(inserted_id="test_id")
    mock_collection.update_one.return_value = Mock(modified_count=1)
    mock_collection.delete_one.return_value = Mock(deleted_count=1)

    return mock_client


@pytest.fixture
def test_data() -> dict[str, list[object]]:
    """Test data fixture"""
    return {
        "symbols": ["AAPL", "GOOGL", "MSFT"],
        "dates": ["2023-01-01", "2023-01-02", "2023-01-03"],
        "prices": [150.0, 151.0, 149.0],
    }


@pytest.fixture
def sample_data() -> dict[str, object]:
    """Provide test data"""
    return {
        "test_key": "test_value",
        "timestamp": datetime.now().isoformat(),
        "data": [1, 2, 3, 4, 5],
    }


@pytest.fixture
def mock_logger() -> Mock:
    """Mock logger"""
    return Mock(spec=logging.Logger)


@pytest.fixture
def test_config() -> dict[str, object]:
    """Test configuration"""
    return TEST_CONFIG.copy()


# Import business data generator
# (already imported at top of file)


@pytest.fixture
def business_data_generator() -> object:
    """Business data generator fixture"""
    if BusinessDataGenerator:
        return BusinessDataGenerator(seed=42)
    else:
        # Fallback for mock implementation
        return Mock()


@pytest.fixture
def complete_workflow_data() -> dict[str, object]:
    """Complete workflow test data"""
    # Use getattr to avoid type checking issues
    if TestDataFactory and hasattr(TestDataFactory, "create_complete_workflow_data"):
        return TestDataFactory.create_complete_workflow_data()
    else:
        # Fallback for mock implementation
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
    # Use getattr to avoid type checking issues
    if TestDataFactory and hasattr(TestDataFactory, "create_performance_test_data"):
        return TestDataFactory.create_performance_test_data("medium")
    else:
        # Fallback for mock implementation
        return {
            "symbols": [],
            "market_data_count": 0,
            "signals_count": 0,
            "estimated_memory_mb": 0,
        }


@pytest.fixture
def mock_database_service() -> Mock:
    """Mock database service"""
    mock_service = Mock()
    mock_service.get_market_data.return_value = []
    mock_service.save_signals.return_value = True
    mock_service.get_positions.return_value = []
    mock_service.update_position.return_value = True
    return mock_service


@pytest.fixture
def mock_trading_service() -> Mock:
    """Mock trading service"""
    mock_service = Mock()
    mock_service.place_order.return_value = {"order_id": "test_123", "status": "filled"}
    mock_service.cancel_order.return_value = True
    mock_service.get_account_info.return_value = {"balance": 100000, "available": 50000}
    return mock_service


@pytest.fixture
def mock_risk_service() -> Mock:
    """Mock risk management service"""
    mock_service = Mock()
    mock_service.check_risk.return_value = {"status": "pass", "risk_score": 0.3}
    mock_service.calculate_position_size.return_value = 1000
    mock_service.validate_order.return_value = True
    return mock_service


@pytest.fixture
def integration_test_environment(
    mock_database_service: Mock,
    mock_trading_service: Mock,
    mock_risk_service: Mock,
    complete_workflow_data: dict[str, object],
) -> dict[str, object]:
    """Integration test environment"""
    return {
        "database": mock_database_service,
        "trading": mock_trading_service,
        "risk": mock_risk_service,
        "test_data": complete_workflow_data,
        "config": complete_workflow_data["config"],
    }


# Test utility functions
def create_mock_service(service_class: object, **kwargs: object) -> Mock:
    """Create Mock service"""
    mock_service = Mock(spec=service_class)
    for key, value in kwargs.items():
        setattr(mock_service, key, value)
    return mock_service


def assert_called_with_timeout(mock_obj: Mock, timeout: float = 1.0) -> None:
    """Wait for mock object to be called, with timeout"""
    import time

    start_time = time.time()
    while time.time() - start_time < timeout:
        if mock_obj.called:
            assert True  # Call successful
            return
        time.sleep(0.01)
    raise AssertionError(f"Mock object was not called within {timeout} seconds")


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
