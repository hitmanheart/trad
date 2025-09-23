"""
性能优化的pytest配置
集成性能监控、容器优化和测试加速
"""

import time

import pytest

from core.kernel.performance_config import (
    get_container_optimizer,
    get_performance_config,
    get_performance_monitor,
    monitor_performance,
)


@pytest.fixture(scope="session", autouse=True)
def setup_performance_optimization():
    """会话级性能优化设置"""
    config = get_performance_config()
    monitor = get_performance_monitor()
    optimizer = get_container_optimizer()

    # 记录会话开始
    session_start = time.time()

    yield {"config": config, "monitor": monitor, "optimizer": optimizer}

    # 会话结束，输出性能摘要
    session_duration = time.time() - session_start
    monitor.record_test_duration("test_session_total", session_duration)

    summary = monitor.get_performance_summary()
    print("\n=== 测试性能摘要 ===")
    print(f"会话总耗时: {session_duration:.2f}s")
    print(f"慢测试数量: {summary.get('slow_tests_count', 0)}")

    if summary.get("metrics_summary"):
        print("性能指标:")
        for metric_name, stats in summary["metrics_summary"].items():
            if "avg_seconds" in stats:
                avg_time = stats["avg_seconds"]
                total_time = stats["total_seconds"]
                print(f"  {metric_name}: 平均 {avg_time:.2f}s, 总计 {total_time:.2f}s")


@pytest.fixture(scope="function")
def performance_monitor():
    """函数级性能监控"""
    monitor = get_performance_monitor()
    return monitor


@pytest.fixture(scope="function")
def optimized_container_manager():
    """优化的容器管理器"""
    from tests.test_container_manager import TestContainerManager

    optimizer = get_container_optimizer()
    manager = TestContainerManager()

    # 应用优化配置
    optimizer.optimize_container_startup(manager)

    return manager


@pytest.fixture(scope="function")
def optimized_database():
    """优化的数据库连接"""
    config = get_performance_config()

    # 模拟数据库连接优化
    db_config = {
        "connection_timeout": config.database_config.connection_timeout_seconds,
        "query_timeout": config.database_config.query_timeout_seconds,
        "max_connections": config.database_config.max_connections,
        "pool_size": config.database_config.connection_pool_size,
        "retry_attempts": config.database_config.connection_retry_attempts,
        "retry_delay": config.database_config.connection_retry_delay_seconds,
        "enable_pooling": config.database_config.enable_connection_pooling,
    }

    return db_config


@pytest.fixture(scope="function")
def cached_test_data():
    """缓存的测试数据"""
    config = get_performance_config()

    if not config.enable_fixture_caching:
        return None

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
    config = get_performance_config()

    if not config.enable_performance_monitoring:
        yield
        return

    monitor = get_performance_monitor()
    test_name = request.node.name

    start_time = time.time()

    yield

    duration = time.time() - start_time
    monitor.record_test_duration(test_name, duration)

    # 如果测试很慢，记录警告
    if duration > config.log_slow_tests_threshold_seconds:
        print(f"\n⚠️  慢测试警告: {test_name} 耗时 {duration:.2f}s")


@pytest.fixture
def performance_test_timeout():
    """性能测试超时配置"""
    config = get_performance_config()
    return config.test_timeout_seconds


# 性能优化的pytest钩子
def pytest_configure(config):
    """pytest配置钩子"""
    # 设置性能相关的环境变量
    perf_config = get_performance_config()

    # 禁用并行执行（保持稳定性）
    if hasattr(config.option, "numprocesses"):
        config.option.numprocesses = None

    # 设置超时
    if hasattr(config.option, "timeout"):
        config.option.timeout = perf_config.test_timeout_seconds


def pytest_collection_modifyitems(config, items):
    """修改测试项配置"""
    perf_config = get_performance_config()

    # 为所有测试添加超时标记
    timeout_marker = pytest.mark.timeout(perf_config.test_timeout_seconds)

    for item in items:
        item.add_marker(timeout_marker)

        # 为慢测试添加特殊标记
        if "slow" in item.name.lower() or "integration" in item.name.lower():
            item.add_marker(pytest.mark.slow)


def pytest_runtest_setup(item):
    """测试设置钩子"""
    config = get_performance_config()

    # 跳过并行测试（如果配置禁用）
    if not config.enable_test_parallelization:
        if hasattr(item, "get_closest_marker"):
            parallel_marker = item.get_closest_marker("parallel")
            if parallel_marker:
                pytest.skip("并行测试已禁用")


def pytest_runtest_teardown(item):
    """测试清理钩子"""
    # 这里可以添加测试后的清理逻辑
    pass


# 性能测试装饰器
def performance_test(timeout_seconds: int = None):
    """性能测试装饰器"""

    def decorator(func):
        config = get_performance_config()
        actual_timeout = timeout_seconds or config.test_timeout_seconds

        # 应用超时和性能监控
        func = pytest.mark.timeout(actual_timeout)(func)
        func = monitor_performance(func.__name__)(func)

        return func

    return decorator


# 慢测试标记
slow_test = pytest.mark.slow


# 集成测试标记（通常较慢）
integration_test = pytest.mark.integration


# 性能基准测试标记
benchmark_test = pytest.mark.benchmark
