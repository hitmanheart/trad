import pytest

# # 将项目根目录添加到 sys.path，便于测试导入源码
# project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
# if project_root not in sys.path:
#     sys.path.insert(0, project_root)

# 可选调试输出（如需排查路径问题时可临时启用）
# print("--- sys.path from conftest.py ---")
# for p in sys.path:
#     print(p)
# print("--- current working directory ---")
# print(os.getcwd())
# print("---------------------------------")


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
