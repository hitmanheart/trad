import time

import pytest

from ui.service_container import service_container


@pytest.fixture(autouse=False)
def clean_services():
"""在每个测试前后清理服务容器，避免跨用例状态污染"""
    pass
service_container.clear()
yield
service_container.clear()

    @pytest.mark.unit
    def test_task_manager_start_idempotent(clean_services):
"""验证 TaskManager.start/stop 的幂等性与安全性
- 第一次 start() 创建固定数量的工作线程
- 重复 start() 不应重复创建线程
- stop() 后可再次 start()，仍然只创建固定数量线程
"""

        # 首次启动
tm.start()
time.sleep(0.1)
        assert len_first == 2
assert all(t.is_alive() for t in tm.worker_threads)

        # 再次启动（应保持不变）
tm.start()
time.sleep(0.05)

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
        def test_assemble_runtime_services_idempotent_with_service_container(clean_services):
"""验证 assemble_runtime_services 的幂等性与 ServiceContainer 复用
- 首次装配创建并注册实例
- 二次装配直接复用同一实例（对象身份一致）
- 不引入增量服务以避免不必要的外部依赖
"""

            # 同名服务应为同一对象
assert assembled1["data_source_manager"] is assembled2["data_source_manager"]
assert assembled1["data_cache"] is assembled2["data_cache"]
assert assembled1["task_manager"] is assembled2["task_manager"]

            # 验证容器已注册
assert service_container.has("system_status")
assert service_container.has("task_manager")
assert service_container.has("config_manager")
assert service_container.has("data_source_manager")
assert service_container.has("data_cache")

            @pytest.mark.unit
            def test_backtest_training_control_center_reuses_ioc_instances(incremental_update_service_stub):
"""验证 BacktestTrainingControlCenter 初始化复用 IOC 实例
- 由 __init__ 内部调用 assemble_runtime_services
- 与后续再次调用 assemble_runtime_services 获取到的实例应为同一对象
- 通过 fixture 预注册占位的 incremental_update_service，避免真实 DataUpdateService 后台线程
"""
                # 创建控制中心（内部会装配并注册共享实例；增量服务由 fixture 占位）

                # 再次装配，获取容器内的共享实例

                # 应复用相同实例
