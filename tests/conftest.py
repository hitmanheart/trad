"""
测试配置和全局固定装置

提供测试所需的全局配置、固定装置和工具函数。
"""

import asyncio
import logging
import os
import shutil
import sys
import tempfile
from collections.abc import Generator
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, Mock, patch

import pytest

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# 导入项目模块
try:
    from services.data_type_specific_handler import DataTypeSpecificHandler
    from services.enhanced_gap_analysis_service import EnhancedGapAnalysisService
    from services.error_status_handler import ErrorStatusHandler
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
        "username": "test_user",
        "password": "test_pass",
    },
    "redis": {
        "host": os.getenv("REDIS_HOST", "redis-test"),
        "port": int(os.getenv("REDIS_PORT", "6379")),
        "db": int(os.getenv("REDIS_DB", "1")),
    },
    "data_dir": Path(os.getenv("TEST_DATA_DIR", project_root / "tests" / "data")),
    "reports_dir": Path(os.getenv("TEST_REPORTS_DIR", project_root / "reports")),
    "temp_dir": None,  # 将在运行时创建
}

# 确保测试目录存在
TEST_CONFIG["data_dir"].mkdir(parents=True, exist_ok=True)
TEST_CONFIG["reports_dir"].mkdir(parents=True, exist_ok=True)


# ============================================================================
# 会话级固定装置
# ============================================================================


@pytest.fixture(scope="session")
def event_loop():
    """创建事件循环用于异步测试"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def test_config() -> dict[str, Any]:
    """测试配置"""
    return TEST_CONFIG.copy()


@pytest.fixture(scope="session")
def temp_dir() -> Generator[Path, None, None]:
    """创建临时目录"""
    temp_path = Path(tempfile.mkdtemp(prefix="trad_test_"))
    TEST_CONFIG["temp_dir"] = temp_path

    yield temp_path

    # 清理临时目录
    if temp_path.exists():
        shutil.rmtree(temp_path, ignore_errors=True)


@pytest.fixture(scope="session")
def docker_services():
    """Docker服务状态检查"""
    # 检查是否在Docker环境中运行
    if not os.getenv("TESTING"):
        pytest.skip("Not in testing environment")

    # 这里可以添加Docker服务健康检查
    # 例如检查MongoDB和Redis是否可用

    return {
        "mongo_available": True,  # 实际应该检查连接
        "redis_available": True,  # 实际应该检查连接
    }


# ============================================================================
# 函数级固定装置
# ============================================================================


@pytest.fixture
def mock_mongo_client():
    """模拟MongoDB客户端"""
    with patch("pymongo.MongoClient") as mock_client:
        # 配置模拟客户端
        mock_db = MagicMock()
        mock_client.return_value.__getitem__.return_value = mock_db

        # 配置集合
        mock_collections = {
            "data_status": MagicMock(),
            "gap_analysis": MagicMock(),
            "error_logs": MagicMock(),
            "audit_logs": MagicMock(),
            "data_quality_metrics": MagicMock(),
        }

        for name, collection in mock_collections.items():
            mock_db.__getitem__.return_value = collection
            setattr(mock_db, name, collection)

        yield mock_client


@pytest.fixture
def mock_redis_client():
    """模拟Redis客户端"""
    with patch("redis.Redis") as mock_redis:
        mock_instance = MagicMock()
        mock_redis.return_value = mock_instance

        # 配置常用方法
        mock_instance.get.return_value = None
        mock_instance.set.return_value = True
        mock_instance.delete.return_value = 1
        mock_instance.exists.return_value = False
        mock_instance.expire.return_value = True

        yield mock_instance


@pytest.fixture
def sample_stock_data():
    """示例股票数据"""
    return {
        "symbol": "000001",
        "data_type": "stock",
        "date": "2024-01-15",
        "open": 10.50,
        "high": 11.20,
        "low": 10.30,
        "close": 10.80,
        "volume": 1000000,
        "amount": 10800000.0,
    }


@pytest.fixture
def sample_fund_data():
    """示例基金数据"""
    return {
        "symbol": "110001",
        "data_type": "fund",
        "date": "2024-01-15",
        "nav": 1.2500,
        "accumulated_nav": 2.1500,
        "daily_return": 0.0080,
        "shares": 500000000,
    }


@pytest.fixture
def sample_index_data():
    """示例指数数据"""
    return {
        "symbol": "000300",
        "data_type": "index",
        "date": "2024-01-15",
        "open": 3500.50,
        "high": 3580.20,
        "low": 3490.30,
        "close": 3550.80,
        "volume": 50000000,
        "amount": 180000000000.0,
    }


@pytest.fixture
def sample_gap_data():
    """示例缺口数据"""
    return {
        "symbol": "000001",
        "data_type": "stock",
        "start_date": "2024-01-10",
        "end_date": "2024-01-12",
        "gap_days": 3,
        "priority": "HIGH",
        "reason": "MISSING_DATA",
        "estimated_download_time": 30.0,
        "estimated_data_volume": 1024,
    }


@pytest.fixture
def sample_error_data():
    """示例错误数据"""
    return {
        "symbol": "000002",
        "data_type": "stock",
        "error_type": "FILE_CORRUPTION",
        "severity": "HIGH",
        "message": "文件损坏，无法读取数据",
        "file_path": "/data/stock/000002/2024-01-15.csv",
        "timestamp": datetime.now(),
        "context": {"file_size": 0, "expected_size": 1024},
    }


@pytest.fixture
def mock_file_system(temp_dir):
    """模拟文件系统"""
    # 创建测试文件结构
    data_dir = temp_dir / "data"
    stock_dir = data_dir / "stock"
    fund_dir = data_dir / "fund"
    index_dir = data_dir / "index"

    for directory in [stock_dir, fund_dir, index_dir]:
        directory.mkdir(parents=True, exist_ok=True)

    # 创建示例文件
    test_files = {
        stock_dir
        / "000001"
        / "2024-01-15.csv": "date,open,high,low,close,volume\n2024-01-15,10.5,11.2,10.3,10.8,"
        "1000000",
        stock_dir / "000002" / "2024-01-15.csv": "",  # 空文件模拟损坏
        fund_dir / "110001" / "2024-01-15.csv": "date,nav,accumulated_nav\n2024-01-15,1.25,2.15",
        index_dir
        / "000300"
        / "2024-01-15.csv": "date,open,high,low,close,volume\n2024-01-15,3500.5,3580.2,3490.3,"
        "3550.8,50000000",
    }

    for file_path, content in test_files.items():
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

    return data_dir


@pytest.fixture
def mock_unified_meta_manager(mock_mongo_client, mock_redis_client):
    """模拟统一数据元管理器"""
    with patch(
        "trad_data.metadata.unified_data_meta_manager.UnifiedDataMetaManager"
    ) as mock_manager:
        instance = MagicMock()
        mock_manager.get_instance.return_value = instance

        # 配置常用方法
        instance.get_data_status.return_value = "OK"
        instance.get_data_quality_metrics.return_value = {
            "quality_score": 0.95,
            "completeness": 1.0,
            "accuracy": 0.98,
        }
        instance.update_data_status.return_value = True

        yield instance


@pytest.fixture
def mock_error_handler():
    """模拟错误状态处理器"""
    with patch("services.error_status_handler.ErrorStatusHandler") as mock_handler:
        instance = MagicMock()
        mock_handler.get_instance.return_value = instance

        # 配置常用方法
        instance.analyze_error.return_value = {
            "error_type": "FILE_CORRUPTION",
            "severity": "HIGH",
            "category": "DATA_QUALITY",
        }
        instance.generate_repair_suggestion.return_value = {
            "action": "REDOWNLOAD",
            "priority": "HIGH",
            "estimated_time": 30.0,
        }

        yield instance


@pytest.fixture
def mock_data_type_handler():
    """模拟数据类型特殊处理器"""
    with patch("services.data_type_specific_handler.DataTypeSpecificHandler") as mock_handler:
        instance = MagicMock()
        mock_handler.get_instance.return_value = instance

        # 配置常用方法
        instance.get_type_config.return_value = {
            "expected_trading_days_per_year": 250,
            "min_symbols_threshold": 100,
            "quality_check_enabled": True,
        }
        instance.calculate_priority_score.return_value = 0.85

        yield instance


@pytest.fixture
def mock_gap_analysis_service():
    """模拟增强缺口分析服务"""
    with patch("services.enhanced_gap_analysis_service.EnhancedGapAnalysisService") as mock_service:
        instance = MagicMock()
        mock_service.get_instance.return_value = instance

        # 配置常用方法
        instance.analyze_gaps.return_value = [
            {
                "symbol": "000001",
                "data_type": "stock",
                "gaps": [
                    {
                        "start_date": "2024-01-10",
                        "end_date": "2024-01-12",
                        "gap_days": 3,
                        "priority": "HIGH",
                    }
                ],
            }
        ]

        yield instance


# ============================================================================
# 测试标记和跳过条件
# ============================================================================


def pytest_configure(config):
    """pytest配置"""
    # 注册自定义标记
    config.addinivalue_line(
        "markers", "slow: marks tests as slow (deselect with '-m \"not slow\"')"
    )
    config.addinivalue_line("markers", "integration: marks tests as integration tests")
    config.addinivalue_line("markers", "regression: marks tests as regression tests")
    config.addinivalue_line("markers", "performance: marks tests as performance tests")


def pytest_collection_modifyitems(config, items):
    """修改测试收集"""
    # 为没有标记的测试添加默认标记
    for item in items:
        if not any(item.iter_markers()):
            item.add_marker(pytest.mark.unit)

        # 根据文件路径添加标记
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)
        elif "regression" in str(item.fspath):
            item.add_marker(pytest.mark.regression)
        elif "performance" in str(item.fspath):
            item.add_marker(pytest.mark.performance)


def pytest_runtest_setup(item):
    """测试运行前设置"""
    # 检查Docker环境
    if item.get_closest_marker("docker"):
        if not os.getenv("TESTING"):
            pytest.skip("Docker environment not available")

    # 检查数据库连接
    if item.get_closest_marker("database"):
        # 这里可以添加数据库连接检查
        pass

    # 检查Redis连接
    if item.get_closest_marker("redis"):
        # 这里可以添加Redis连接检查
        pass

    # 跳过CI环境中的某些测试
    if item.get_closest_marker("skip_ci"):
        if os.getenv("CI"):
            pytest.skip("Skipped in CI environment")


# ============================================================================
# 测试工具函数
# ============================================================================


def create_test_data_file(
    file_path: Path, data_type: str, symbol: str, date: str, content: str | None = None
) -> Path:
    """创建测试数据文件"""
    file_path.parent.mkdir(parents=True, exist_ok=True)

    if content is None:
        # 根据数据类型生成默认内容
        if data_type == "stock":
            content = f"date,open,high,low,close,volume\n{date},10.5,11.2,10.3,10.8,1000000"
        elif data_type == "fund":
            content = f"date,nav,accumulated_nav\n{date},1.25,2.15"
        elif data_type == "index":
            content = (
                f"date,open,high,low,close,volume\n{date},3500.5,3580.2,3490.3,3550.8,50000000"
            )
        else:
            content = f"date,value\n{date},100.0"

    file_path.write_text(content, encoding="utf-8")
    return file_path


def assert_error_info_equal(actual, expected):
    """断言错误信息相等"""
    assert actual.error_type == expected["error_type"]
    assert actual.severity == expected["severity"]
    assert actual.category == expected["category"]
    assert actual.symbol == expected["symbol"]
    assert actual.data_type == expected["data_type"]


def assert_gap_info_equal(actual, expected):
    """断言缺口信息相等"""
    assert actual.symbol == expected["symbol"]
    assert actual.data_type == expected["data_type"]
    assert actual.start_date == expected["start_date"]
    assert actual.end_date == expected["end_date"]
    assert actual.gap_days == expected["gap_days"]


def generate_test_trace_id() -> str:
    """生成测试跟踪ID"""
    return f"test-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"


# ============================================================================
# 性能测试工具
# ============================================================================


@pytest.fixture
def benchmark_config():
    """基准测试配置"""
    return {
        "min_rounds": 5,
        "max_time": 10.0,
        "min_time": 0.1,
        "timer": "time.perf_counter",
        "disable_gc": True,
        "warmup": True,
        "warmup_iterations": 2,
    }


class PerformanceMonitor:
    """性能监控器"""

    def __init__(self):
        self.start_time = None
        self.end_time = None
        self.memory_usage = []

    def start(self):
        """开始监控"""
        self.start_time = datetime.now()
        return self

    def stop(self):
        """停止监控"""
        self.end_time = datetime.now()
        return self

    @property
    def duration(self) -> float:
        """获取持续时间（秒）"""
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        return 0.0

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()


@pytest.fixture
def performance_monitor():
    """性能监控器固定装置"""
    return PerformanceMonitor()


# ============================================================================
# 清理函数
# ============================================================================


def pytest_sessionfinish(session, exitstatus):
    """测试会话结束时的清理"""
    # 清理临时文件
    temp_dir = TEST_CONFIG.get("temp_dir")
    if temp_dir and temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)

    # 生成测试报告摘要
    if hasattr(session.config, "_html"):
        print(f"\n📄 HTML测试报告: {session.config._html.logfile}")

    print(f"\n🏁 测试会话结束，退出状态: {exitstatus}")


# ============================================================================
# 原有的增量更新服务存根（保持向后兼容）
# ============================================================================


# 为测试隔离准备的最小占位实现与 fixture
class IncrementalUpdateServiceStub:
    """DataUpdateService 的测试占位实现（不启动任何线程、不触发重依赖）。
    仅实现被任务管理器/装配流程可能调用到的最小接口。
    """

    def __init__(self) -> None:
        self._is_stub = True

    def load_historical_data(self, symbols=None, start_date=None, end_date=None):
        """历史数据加载的空实现，快速返回。参数保持与生产实现兼容。"""
        return None

    def perform_incremental_update(self):
        """增量更新的空实现。"""
        return None

    def schedule_incremental_updates(self, update_time_str=None, restart=False) -> bool:
        """调度方法的空实现，返回 True 表示已处理（对上层透明）。"""
        return True


@pytest.fixture(name="incremental_update_service_stub")
def fixture_incremental_update_service_stub():
    """在 IOC 容器中预注册增量服务占位实现（用例级）。
    - 仅对使用本 fixture 的测试生效；
    - 进入前清理容器，注册占位；
    - 退出后再次清理容器，避免泄漏到其他测试。
    """
    from ui.service_container import service_container

    # 用例开始前：清理容器，注册占位
    service_container.clear()
    stub = IncrementalUpdateServiceStub()
    service_container.register("incremental_update_service", stub)

    try:
        yield stub
    finally:
        # 用例结束后：清理容器，保证不污染其他测试
        service_container.clear()
