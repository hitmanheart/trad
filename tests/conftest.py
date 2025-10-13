"""测试配置和全局固定装置

提供测试所需的全局配置、固定设置和工具函数
"""

import asyncio
import logging
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

# 设置项目根路径
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# 导入测试管理器 - 需要在path设置后导入
# ruff: noqa: E402
from .test_container_manager import ContainerContext, get_test_container_manager
from .test_state_manager import TestContext, get_test_state_manager

# 导入业务数据生成器
try:
    from .test_data_generator import BusinessDataGenerator, TestDataFactory
except ImportError:
    # 濡傛灉妯潡涓嶅瓨鍦紝鍒涘缓Mock瀹炵幇
    class BusinessDataGenerator:
        def __init__(self, seed=None):
            self.seed = seed

        def generate_sample_data(self):
            return {"mock": "data"}

    class TestDataFactory:
        @staticmethod
        def create_test_data():
            return {"mock": "test_data"}


# 瀵煎叆椤圭洰妯潡
try:
    from zservices.services.data_type_specific_handler import DataTypeSpecificHandler

    from trad_data.metadata.unified_data_meta_manager import UnifiedDataMetaManager
    from zservices.error_status_handler import ErrorStatusHandler
except ImportError as e:
    # 鍦煇浜涙祴璇曠幆澧冧腑鍙兘鏃犳硶瀵煎叆锛屼娇鐢ock瀵硅薄
    print(f"Warning: Could not import project modules: {e}")
    UnifiedDataMetaManager = Mock
    ErrorStatusHandler = Mock
    DataTypeSpecificHandler = Mock

# 閰嶇疆鏃織
logging.basicConfig(
    level=logging.DEBUG if os.getenv("TESTING") else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

# 娴嬭瘯閰嶇疆
TEST_CONFIG = {
    "cache": {"type": "memory", "ttl": 300},
    "data": {"source": "mock", "base_path": "test_data"},
    "services": {"mock_mode": True},
    "mongo": {
        "host": os.getenv("MONGO_HOST", "mongo-test"),
        "port": int(os.getenv("MONGO_PORT", "27017")),
        "database": os.getenv("MONGO_DB", "trad_test"),
    },
    "redis": {
        "host": os.getenv("REDIS_HOST", "redis-test"),
        "port": int(os.getenv("REDIS_PORT", "6379")),
        "db": int(os.getenv("REDIS_DB", "1")),
    },
}


@pytest.fixture(scope="session")
def event_loop():
    """创建事件循环"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ==================== 澧炲己鐨勬祴璇旻ixtures ====================


@pytest.fixture(scope="function", autouse=True)
def isolated_test_environment(request) -> Iterator[TestContext]:
    """自动隔离测试环境fixture

    为每个测试函数提供完全隔离的环境:
    - 重置所有单例实例
    - 清理所有缓存
    - 确保测试间状态隔离
    """
    test_name = request.node.name
    state_manager = get_test_state_manager()

    with state_manager.isolate_test_environment(test_name) as context:
        yield context


@pytest.fixture(scope="function")
def clean_database(request) -> Iterator[ContainerContext]:
    """清洁数据库fixture

    为需要数据库的测试提供独立的数据库容器:
    - 独立的MongoDB和Redis实例
    - 测试间完全隔离
    - 自动清理资源
    """
    test_name = request.node.name
    container_manager = get_test_container_manager()

    with container_manager.create_isolated_container(test_name) as context:
        yield context


@pytest.fixture(scope="function")
def reset_singletons() -> Iterator[None]:
    """重置单例fixture

    显式重置所有单例实例，用于需要特定单例状态的测试
    """
    state_manager = get_test_state_manager()

    # 测试前重置
    state_manager.reset_all_singletons()

    yield

    # 测试后再次重置
    state_manager.reset_all_singletons()


@pytest.fixture(scope="function")
def mock_config():
    """Mock配置fixture"""
    return {
        "mongodb": {"host": "localhost", "port": 27017, "database": "test_db"},
        "redis": {"host": "localhost", "port": 6379, "db": 0},
        "cache": {"type": "memory", "ttl": 300},
    }


@pytest.fixture(scope="function")
def isolated_app_config(mock_config, reset_singletons):
    """隔离的应用配置fixture"""
    try:
        from zinfra.app_config import AppConfig

        # 创建独立的配置实例
        app_config = AppConfig()
        app_config.initialize(mock_config)

        yield app_config

    except ImportError:
        # 如果模块不存在，提供Mock实现
        mock_app_config = Mock()
        mock_app_config.is_initialized.return_value = True
        mock_app_config.get_container.return_value = Mock()

        yield mock_app_config


# ==================== 兼容性保持的原有Fixtures ====================


@pytest.fixture
def temp_dir():
    """临时目录fixture"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def mock_redis_client():
    """Mock Redis客户端"""
    mock_client = Mock()
    mock_client.get.return_value = None
    mock_client.set.return_value = True
    mock_client.delete.return_value = 1
    mock_client.exists.return_value = False
    mock_client.ping.return_value = True
    return mock_client


@pytest.fixture
def mock_mongo_client():
    """Mock MongoDB client"""
    mock_client = Mock()
    mock_db = Mock()
    mock_collection = Mock()

    mock_client.__getitem__.return_value = mock_db
    mock_db.__getitem__.return_value = mock_collection

    # 模拟常用操作
    mock_collection.find.return_value = []
    mock_collection.find_one.return_value = None
    mock_collection.insert_one.return_value = Mock(inserted_id="test_id")
    mock_collection.update_one.return_value = Mock(modified_count=1)
    mock_collection.delete_one.return_value = Mock(deleted_count=1)

    return mock_client


@pytest.fixture
def test_data():
    """测试数据fixture"""
    return {
        "symbols": ["AAPL", "GOOGL", "MSFT"],
        "dates": ["2023-01-01", "2023-01-02", "2023-01-03"],
        "prices": [150.0, 151.0, 149.0],
    }


@pytest.fixture
def sample_data():
    """提供测试数据"""
    return {
        "test_key": "test_value",
        "timestamp": datetime.now().isoformat(),
        "data": [1, 2, 3, 4, 5],
    }


@pytest.fixture
def mock_logger():
    """Mock日志记录器"""
    return Mock(spec=logging.Logger)


@pytest.fixture
def test_config():
    """测试配置"""
    return TEST_CONFIG.copy()


# 导入业务数据生成器
# (已在文件顶部导入)


@pytest.fixture
def business_data_generator():
    """业务数据生成器fixture"""
    return BusinessDataGenerator(seed=42)


@pytest.fixture
def complete_workflow_data():
    """完整工作流测试数据"""
    return TestDataFactory.create_complete_workflow_data()


@pytest.fixture
def performance_test_data():
    """性能测试数据"""
    return TestDataFactory.create_performance_test_data("medium")


@pytest.fixture
def mock_database_service():
    """Mock数据库服务"""
    mock_service = Mock()
    mock_service.get_market_data.return_value = []
    mock_service.save_signals.return_value = True
    mock_service.get_positions.return_value = []
    mock_service.update_position.return_value = True
    return mock_service


@pytest.fixture
def mock_trading_service():
    """Mock交易服务"""
    mock_service = Mock()
    mock_service.place_order.return_value = {"order_id": "test_123", "status": "filled"}
    mock_service.cancel_order.return_value = True
    mock_service.get_account_info.return_value = {"balance": 100000, "available": 50000}
    return mock_service


@pytest.fixture
def mock_risk_service():
    """Mock风险管理服务"""
    mock_service = Mock()
    mock_service.check_risk.return_value = {"status": "pass", "risk_score": 0.3}
    mock_service.calculate_position_size.return_value = 1000
    mock_service.validate_order.return_value = True
    return mock_service


@pytest.fixture
def integration_test_environment(
    mock_database_service, mock_trading_service, mock_risk_service, complete_workflow_data,
):
    """集成测试环境"""
    return {
        "database": mock_database_service,
        "trading": mock_trading_service,
        "risk": mock_risk_service,
        "test_data": complete_workflow_data,
        "config": complete_workflow_data["config"],
    }


# 测试工具函数
def create_mock_service(service_class, **kwargs):
    """创建Mock服务"""
    mock_service = Mock(spec=service_class)
    for key, value in kwargs.items():
        setattr(mock_service, key, value)
    return mock_service


def assert_called_with_timeout(mock_obj, timeout=1.0):
    """等待mock对象被调用，带超时"""
    import time

    start_time = time.time()
    while time.time() - start_time < timeout:
        if mock_obj.called:
            assert True  # 调用成功
            return
        time.sleep(0.01)
    raise AssertionError(f"Mock object was not called within {timeout} seconds")


def create_test_context(test_name: str, **kwargs) -> dict[str, Any]:
    """创建测试上下文"""
    context = {
        "test_name": test_name,
        "timestamp": datetime.now(),
        "trace_id": f"test_{test_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "environment": "test",
    }
    context.update(kwargs)
    return context


def validate_test_data(data: Any, schema: dict[str, Any]) -> bool:
    """验证测试数据格式"""
    if not isinstance(data, dict):
        return False

    for key, expected_type in schema.items():
        if key not in data:
            return False
        if not isinstance(data[key], expected_type):
            return False

    return True

