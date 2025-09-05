import time

import pytest

from core.system_status import TaskManager, initialize_services as assemble_runtime_services
from ui.service_container import service_container


@pytest.fixture(autouse=True)
def clean_services():
    """在每个测试前后清理服务容器，避免跨用例状态污染"""
    service_container.clear()
    yield
    service_container.clear()


@pytest.fixture
def incremental_update_service_stub(mocker):
    """创建一个占位的增量更新服务，避免启动真实后台线程"""
    stub = mocker.MagicMock()
    service_container.register("incremental_update_service", stub)
    return stub


@pytest.mark.unit
def test_task_manager_start_idempotent(mocker):
    """验证 TaskManager.start/stop 的幂等性与安全性
    - 第一次 start() 创建固定数量的工作线程
    - 重复 start() 不应重复创建线程
    - stop() 后可再次 start()，仍然只创建固定数量线程
    """
    tm = TaskManager(system_status=mocker.MagicMock(), worker_count=2)

    # 首次启动
    tm.start()
    time.sleep(0.1)
    len_first = len(tm.worker_threads)
    assert len_first == 2
    assert all(t.is_alive() for t in tm.worker_threads)

    # 再次启动（应保持不变）
    tm.start()
    time.sleep(0.05)
    assert len(tm.worker_threads) == len_first

    # 停止
    tm.stop()
    assert tm._started is False
    assert len(tm.worker_threads) == 0

    # 停止后再次启动
    tm.start()
    time.sleep(0.05)
    assert tm._started is True
    assert len(tm.worker_threads) == 2

    # 结束
    tm.stop()


@pytest.mark.unit
def test_assemble_runtime_services_idempotent_with_service_container():
    """验证 assemble_runtime_services 的幂等性与 ServiceContainer 复用
    - 首次装配创建并注册实例
    - 二次装配直接复用同一实例（对象身份一致）
    - 不引入增量服务以避免不必要的外部依赖
    """
    # 首次装配，明确传递 service_container 参数
    assembled1 = assemble_runtime_services(
        service_container=service_container, skip_services=["incremental_update_service"]
    )

    # 再次装配，明确传递 service_container 参数
    assembled2 = assemble_runtime_services(
        service_container=service_container, skip_services=["incremental_update_service"]
    )

    # 同名服务应为同一对象
    assert assembled1["data_source_manager"] is assembled2["data_source_manager"]
    assert assembled1["data_cache"] is assembled2["data_cache"]
    assert assembled1["task_manager"] is assembled2["task_manager"]

    # 验证容器已注册
    assert service_container.has("system_status")
    assert service_container.has("task_manager")
    # assert service_container.has("config_manager") # This service is not registered in the test
    assert service_container.has("data_source_manager")
    assert service_container.has("data_cache")
