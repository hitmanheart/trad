"""
测试配置和全局固定装置

提供测试所需的全局配置、固定装置和工具函数
"""

import asyncio
import logging
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# 导入项目模块
try:
    from core.services.data_type_specific_handler import DataTypeSpecificHandler
    from core.services.enhanced_gap_analysis_service import EnhancedGapAnalysisService
    from core.services.error_status_handler import ErrorStatusHandler
    from trad_data.metadata.unified_data_meta_manager import UnifiedDataMetaManager
except ImportError as e:
    # 在某些测试环境中可能无法导入，使用Mock对象
    print(f"Warning: Could not import project modules: {e}")
    UnifiedDataMetaManager = Mock
    ErrorStatusHandler = Mock
    DataTypeSpecificHandler = Mock
    EnhancedGapAnalysisService = Mock

# 配置日志
logging.basicConfig(
    level=logging.DEBUG if os.getenv("TESTING") else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

# 测试配置
TEST_CONFIG = {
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


@pytest.fixture
def temp_dir():
    """创建临时目录"""
    temp_path = tempfile.mkdtemp()
    yield Path(temp_path)
    shutil.rmtree(temp_path, ignore_errors=True)


@pytest.fixture
def mock_mongo_client():
    """Mock MongoDB客户端"""
    with patch("pymongo.MongoClient") as mock_client:
        mock_db = Mock()
        mock_collection = Mock()
        mock_client.return_value.__getitem__.return_value = mock_db
        mock_db.__getitem__.return_value = mock_collection
        yield mock_client


@pytest.fixture
def mock_redis_client():
    """Mock Redis客户端"""
    with patch("redis.Redis") as mock_redis:
        yield mock_redis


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


# 测试工具函数
def create_mock_service(service_class, **kwargs):
    """创建Mock服务"""
    mock_service = Mock(spec=service_class)
    for key, value in kwargs.items():
        setattr(mock_service, key, value)
    return mock_service


def assert_called_with_timeout(mock_obj, timeout=1.0):
    """断言Mock对象在指定时间内被调用"""
    import time

    start_time = time.time()
    while time.time() - start_time < timeout:
        if mock_obj.called:
            return True
        time.sleep(0.01)
    return False
