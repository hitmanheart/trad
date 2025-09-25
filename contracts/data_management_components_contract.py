"""
DataManagement 组件契约定义

定义数据管理页面组件的接口契约和数据结构。
确保组件间的接口一致性和数据传输规范。
"""
from typing import Any, Protocol, TypedDict


class RenderContext(TypedDict, total=False):
    """渲染上下文数据结构"""
    config_manager: Any
    unified_type_manager: Any
    meta_managers: dict[str, Any]
    catalog_ui_service: Any
    catalog_display: Any
    unified_status_service: Any
    logger: Any


class ComponentInitParams(TypedDict, total=False):
    """组件初始化参数"""
    config_manager: Any
    unified_type_manager: Any
    meta_managers: dict[str, Any]
    catalog_ui_service: Any
    catalog_display: Any
    unified_status_service: Any
    logger: Any


class DataManagementComponent(Protocol):
    """数据管理组件契约接口"""

    def __init__(self, **params: Any) -> None:
        """
        组件初始化

        契约要求:
        - 必须接受可变关键字参数
        - 必须处理缺失参数的情况（使用默认值或抛出明确异常）
        - 初始化后组件必须处于可用状态
        """
        ...

    def render(self) -> None:
        """
        渲染组件内容

        契约要求:
        - 必须是无参数方法
        - 必须处理渲染异常（不能让异常传播到上层）
        - 渲染过程中的错误必须以用户友好的方式显示
        - 不能返回任何值
        """
        ...


class DataOverviewComponentContract(DataManagementComponent):
    """数据概览组件契约"""

    def render(self) -> None:
        """
        渲染数据概览内容

        契约要求:
        - 必须显示数据状态总览
        - 必须提供强制刷新功能
        - 必须提供缓存信息查看功能
        - 必须提供增量/全量刷新功能
        - 必须使用catalog_display组件渲染仪表板
        - 异常情况下必须显示错误信息而不是崩溃
        """
        ...


class DataOperationsComponentContract(DataManagementComponent):
    """数据操作组件契约"""

    def render(self) -> None:
        """
        渲染数据操作内容

        契约要求:
        - 必须提供股票数据、新闻数据、政策数据三个子标签页
        - 必须提供统一数据下载功能
        - 必须提供缓存管理功能（刷新、清理）
        - 必须提供数据验证功能（完整性验证、质量检查）
        - 每个子功能必须有独立的错误处理
        """
        ...


class DataStatisticsComponentContract(DataManagementComponent):
    """数据统计组件契约"""

    def render(self) -> None:
        """
        渲染数据统计内容

        契约要求:
        - 必须显示各类数据文件数量统计
        - 必须提供统计信息刷新功能
        - 统计数据必须实时准确
        - 必须处理数据目录不存在的情况
        """
        ...


class DataManagementPageContract(Protocol):
    """数据管理页面契约"""

    def __init__(self) -> None:
        """
        页面初始化

        契约要求:
        - 必须继承BasePage和DownloadMixin
        - 必须初始化三个子组件实例
        - 必须设置日志记录器
        """
        ...

    def initialize_once(self) -> None:
        """
        一次性初始化

        契约要求:
        - 必须初始化所有依赖服务
        - 必须初始化子组件
        - 初始化失败必须抛出明确异常
        """
        ...

    def render(self) -> None:
        """
        渲染页面内容

        契约要求:
        - 必须使用标签页组织三个功能模块
        - 必须调用子组件的render方法
        - 必须保留股票池状态横幅功能
        - 渲染异常必须被捕获并友好显示
        """
        ...


# 组件工厂契约
class ComponentFactory(Protocol):
    """组件工厂契约"""

    @staticmethod
    def create_data_overview_component(**params: Any) -> DataOverviewComponentContract:
        """创建数据概览组件"""
        ...

    @staticmethod
    def create_data_operations_component(**params: Any) -> DataOperationsComponentContract:
        """创建数据操作组件"""
        ...

    @staticmethod
    def create_data_statistics_component(**params: Any) -> DataStatisticsComponentContract:
        """创建数据统计组件"""
        ...


# 错误处理契约
class ComponentError(Exception):
    """组件错误基类"""
    
    def __init__(self, component_name: str, message: str, original_error: Exception | None = None):
        self.component_name = component_name
        self.message = message
        self.original_error = original_error
        super().__init__(f"{component_name}: {message}")


class ComponentInitializationError(ComponentError):
    """组件初始化错误"""
    pass


class ComponentRenderError(ComponentError):
    """组件渲染错误"""
    pass


# 验证函数
def validate_component_contract(component: Any, contract_type: type) -> bool:
    """
    验证组件是否符合契约

    Args:
        component: 要验证的组件实例
        contract_type: 契约类型

    Returns:
        bool: 是否符合契约

    Raises:
        ValueError: 契约验证失败
    """
    if not hasattr(component, 'render'):
        raise ValueError(f"组件 {type(component).__name__} 缺少 render 方法")
    
    if not callable(component.render):
        raise ValueError(f"组件 {type(component).__name__} 的 render 不是可调用方法")
    
    return True


def validate_render_context(context: dict[str, Any]) -> bool:
    """
    验证渲染上下文

    Args:
        context: 渲染上下文字典

    Returns:
        bool: 上下文是否有效

    Raises:
        ValueError: 上下文验证失败
    """
    required_keys = ['config_manager', 'logger']
    missing_keys = [key for key in required_keys if key not in context]
    
    if missing_keys:
        raise ValueError(f"渲染上下文缺少必需键: {missing_keys}")
    
    return True