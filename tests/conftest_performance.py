"""性能优化的pytest配置
集成性能监控、容器优化和测试加速
"""

import time

import pytest

from zinfra.web_performance.optimization_engine import (
    get_unified_optimization_engine,
)
from zinfra.web_performance.unified_performance_engine import (
    get_unified_performance_engine,
)


@pytest.fixture(scope="session", autouse=True)
def setup_performance_optimization():
    """会话级性能优化设置"""
    performance_engine = get_unified_performance_engine()
    optimizer = get_unified_optimization_engine()

    # 记录会话开始
    session_start = time.time()

    yield {"performance_engine": performance_engine, "optimizer": optimizer}

    # 会话结束，输出性能摘要
    session_duration = time.time() - session_start
    print("\n=== 测试性能摘要 ===")
    print(f"会话总耗时: {session_duration:.2f}s")


@pytest.fixture(scope="function")
def performance_monitor():
    """函数级性能监控"""
    performance_engine = get_unified_performance_engine()
    return performance_engine.monitor


@pytest.fixture(scope="function")
def optimized_container_manager():
    """优化的容器管理器"""
    from .test_container_manager import TestContainerManager

    # optimizer = get_unified_optimization_engine()
    manager = TestContainerManager()

    # 应用优化配置
    # optimizer.optimize_container_startup(manager)  # 需要适配新接口
    return manager


@pytest.fixture(scope="function")
def optimized_database():
    """优化的数据库连接"""
    # performance_engine = get_unified_performance_engine()

    # 模拟数据库连接优化
    db_config = {
        "connection_timeout": 30,
        "query_timeout": 60,
        "max_connections": 100,
        "pool_size": 10,
        "retry_attempts": 3,
        "retry_delay": 1,
        "enable_pooling": True,
    }

    return db_config


@pytest.fixture(scope="function")
def cached_test_data():
    """缓存的测试数据"""
    # 简单的内存缓存实现
    cache = {}

    def get_or_create(key: str, factory_func):
        if key not in cache:
            cache[key] = factory_func()
        return cache[key]

    return get_or_create


@pytest.fixture(autouse=True)
def monitor_test_performance(request):
    """自动监控每个测试的性能"""
    # performance_engine = get_unified_performance_engine()  # 暂时注释
    test_name = request.node.name
    start_time = time.time()

    yield

    duration = time.time() - start_time
    # 记录性能指标（可选）
    # performance_engine.record_test_duration(test_name, duration)

    # 如果测试很慢，记录警告
    slow_threshold = 30.0  # 默认慢测试阈值30秒
    if duration > slow_threshold:
        print(f"\n⚠️  慢测试警告: {test_name} 耗时 {duration:.2f}s")


@pytest.fixture
def performance_test_timeout():
    """性能测试超时配置"""
    return 300  # 默认5分钟超时


# 性能优化的pytest钩子
def pytest_configure(config):
    """pytest配置钩子"""
    # 设置性能相关的环境变量
    # performance_engine = get_unified_performance_engine()  # 暂时注释
    # 禁用并行执行（保持稳定性）
    config.option.numprocesses = 1


def pytest_collection_modifyitems(config, items):
    """修改测试项配置"""
    # 为所有测试添加超时标记
    timeout_marker = pytest.mark.timeout(300)

    for item in items:
        item.add_marker(timeout_marker)

        # 为慢测试添加特殊标记
        if "slow" in item.name.lower() or "integration" in item.name.lower():
            item.add_marker(pytest.mark.slow)


def pytest_runtest_setup(item):
    """测试设置钩子"""
    # performance_engine = get_unified_performance_engine()  # 暂时注释
    # 跳过并行测试（如果配置禁用）
    enable_test_parallelization = True  # 默认启用并行测试
    if not enable_test_parallelization:
        if hasattr(item, "get_closest_marker"):
            parallel_marker = item.get_closest_marker("parallel")
            if parallel_marker:
                pytest.skip("并行测试已禁用")


def pytest_runtest_teardown(item):
    """测试清理钩子"""
    # 这里可以添加测试后的清理逻辑


# 性能测试装饰器
def performance_test(timeout_seconds: int = None):
    """性能测试装饰器"""

    def decorator(func):
        # performance_engine = get_unified_performance_engine()  # 暂时注释
        actual_timeout = timeout_seconds or 300  # 默认超时时间

        # 应用超时和性能监控
        func = pytest.mark.timeout(actual_timeout)(func)
        # func = monitor_performance(func.__name__)(func)  # 暂时注释
        return func

    return decorator


# 慢测试标记
slow_test = pytest.mark.slow


# 集成测试标记（通常较慢）
integration_test = pytest.mark.integration


# 性能基准测试标记
benchmark_test = pytest.mark.benchmark
