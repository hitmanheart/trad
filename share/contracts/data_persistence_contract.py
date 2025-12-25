"""数据持久化层契约定义

定义新架构下 zinfra.persistence 模块的接口契约和数据结构。
确保数据加载器、数据管理器、数据完整性服务等组件的接口一致性。
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, TypedDict

# ==================== 数据结构定义 ====================


class DataLoaderConfig(TypedDict, total=False):
    """数据加载器配置"""

    cache_enabled: bool
    cache_ttl: int
    retry_attempts: int
    timeout: int
    data_source: str


class DataManagerConfig(TypedDict, total=False):
    """数据管理器配置"""

    auto_refresh: bool
    validation_enabled: bool
    backup_enabled: bool
    max_memory_usage: int


class DataIntegrityConfig(TypedDict, total=False):
    """数据完整性配置"""

    check_interval: int
    auto_repair: bool
    alert_threshold: float
    log_level: str


class DataValidationResult(TypedDict):
    """数据验证结果"""

    is_valid: bool
    errors: list[str]
    warnings: list[str]
    checked_at: datetime
    trace_id: str


class DataLoadResult(TypedDict):
    """数据加载结果"""

    success: bool
    data: Any | None
    error_message: str | None
    load_time: datetime
    trace_id: str
    cache_hit: bool


# ==================== 接口契约定义 ====================


class DataLoaderContract(Protocol):
    """数据加载器契约接口"""

    def __init__(self, config: DataLoaderConfig | None = None) -> None:
        """初始化数据加载器

        契约要求:
        - 必须接受可选的配置参数
        - 配置为None时使用默认配置
        - 初始化后必须处于可用状态
        """
        ...

    def load_data(
        self, symbol: str, start_date: str | None = None, end_date: str | None = None, **kwargs: Any
    ) -> DataLoadResult:
        """加载数据

        契约要求:
        - symbol参数必填
        - start_date和end_date可选，None时使用默认范围
        - 返回标准化的DataLoadResult结构
        - 必须包含trace_id用于追踪
        """
        ...

    def get_available_symbols(self) -> list[str]:
        """获取可用的数据符号列表

        契约要求:
        - 返回当前可用的所有数据符号
        - 空列表表示无可用数据
        """
        ...

    def validate_symbol(self, symbol: str) -> bool:
        """验证数据符号是否有效

        契约要求:
        - 返回布尔值表示符号是否有效
        - 不抛出异常，通过返回值表示结果
        """
        ...


class DataManagerContract(Protocol):
    """数据管理器契约接口"""

    def __init__(self, config: DataManagerConfig | None = None) -> None:
        """初始化数据管理器

        契约要求:
        - 必须接受可选的配置参数
        - 配置为None时使用默认配置
        - 初始化后必须处于可用状态
        """
        ...

    def get_data(self, symbol: str, **kwargs: Any) -> DataLoadResult:
        """获取数据（统一入口）

        契约要求:
        - 整合多个数据源的数据获取逻辑
        - 返回标准化的DataLoadResult结构
        - 支持缓存和验证机制
        """
        ...

    def refresh_data(self, symbol: str | None = None) -> bool:
        """刷新数据

        契约要求:
        - symbol为None时刷新所有数据
        - 返回布尔值表示刷新是否成功
        - 支持增量和全量刷新
        """
        ...

    def get_data_status(self) -> dict[str, Any]:
        """获取数据状态信息

        契约要求:
        - 返回数据的完整性、更新时间等状态信息
        - 包含缓存状态和性能指标
        """
        ...


class DataIntegrityServiceContract(Protocol):
    """数据完整性服务契约接口"""

    def __init__(self, config: DataIntegrityConfig | None = None) -> None:
        """初始化数据完整性服务

        契约要求:
        - 必须接受可选的配置参数
        - 配置为None时使用默认配置
        - 初始化后必须处于可用状态
        """
        ...

    def validate_data(self, data: Any, symbol: str | None = None) -> DataValidationResult:
        """验证数据完整性

        契约要求:
        - 对输入数据进行完整性检查
        - 返回标准化的DataValidationResult结构
        - 包含详细的错误和警告信息
        """
        ...

    def check_data_gaps(self, symbol: str, start_date: str, end_date: str) -> list[str]:
        """检查数据缺口

        契约要求:
        - 返回指定时间范围内的数据缺口日期列表
        - 空列表表示无缺口
        - 日期格式为YYYY-MM-DD
        """
        ...

    def repair_data(self, symbol: str, missing_dates: list[str]) -> bool:
        """修复数据缺口

        契约要求:
        - 尝试修复指定的数据缺口
        - 返回布尔值表示修复是否成功
        - 支持批量修复
        """
        ...


# ==================== 工厂契约定义 ====================


class DataServiceFactoryContract(Protocol):
    """数据服务工厂契约接口"""

    @staticmethod
    def create_data_loader(config: DataLoaderConfig | None = None) -> DataLoaderContract:
        """创建数据加载器实例"""
        ...

    @staticmethod
    def create_data_manager(config: DataManagerConfig | None = None) -> DataManagerContract:
        """创建数据管理器实例"""
        ...

    @staticmethod
    def create_integrity_service(
        config: DataIntegrityConfig | None = None,
    ) -> DataIntegrityServiceContract:
        """创建数据完整性服务实例"""
        ...


# ==================== 注册表契约定义 ====================


class DataServiceRegistryContract(Protocol):
    """数据服务注册表契约接口"""

    def register_service(self, service_name: str, service_instance: Any) -> None:
        """注册数据服务

        契约要求:
        - service_name必须唯一
        - 重复注册时覆盖原有服务
        - 支持运行时动态注册
        """
        ...

    def get_service(self, service_name: str) -> Any | None:
        """获取数据服务

        契约要求:
        - 返回已注册的服务实例
        - 服务不存在时返回None
        - 不抛出异常
        """
        ...

    def list_services(self) -> list[str]:
        """列出所有已注册的服务名称

        契约要求:
        - 返回所有已注册服务的名称列表
        - 空列表表示无已注册服务
        """
        ...


# ==================== 编排器契约定义 ====================


class DataOrchestratorContract(Protocol):
    """数据编排器契约接口"""

    def __init__(self, registry: DataServiceRegistryContract | None = None) -> None:
        """初始化数据编排器

        契约要求:
        - 接受可选的服务注册表
        - registry为None时创建默认注册表
        - 初始化后必须处于可用状态
        """
        ...

    def orchestrate_data_flow(self, workflow_config: dict[str, Any]) -> dict[str, Any]:
        """编排数据流

        契约要求:
        - 根据工作流配置编排数据处理流程
        - 返回执行结果和状态信息
        - 支持异步和同步执行模式
        """
        ...

    def get_workflow_status(self, workflow_id: str) -> dict[str, Any]:
        """获取工作流状态

        契约要求:
        - 返回指定工作流的执行状态
        - 包含进度、错误信息等详细状态
        """
        ...


# ==================== I/O 对齐矩阵 ====================


@dataclass
class DataPersistenceIOMatrix:
    """数据持久化层I/O对齐矩阵"""

    # 输入字段对齐
    input_symbol: str  # 数据符号，必填
    input_start_date: str | None = None  # 开始日期，可选，格式YYYY-MM-DD
    input_end_date: str | None = None  # 结束日期，可选，格式YYYY-MM-DD
    input_config: dict[str, Any] | None = None  # 配置参数，可选

    # 输出字段对齐
    output_success: bool = False  # 操作是否成功
    output_data: Any | None = None  # 返回的数据
    output_error_message: str | None = None  # 错误信息
    output_trace_id: str = ""  # 追踪ID
    output_timestamp: datetime | None = None  # 操作时间戳

    # 状态字段对齐
    status_cache_hit: bool = False  # 是否命中缓存
    status_validation_passed: bool = True  # 验证是否通过
    status_data_quality: float = 1.0  # 数据质量评分(0-1)


# ==================== 异常定义 ====================


class DataPersistenceError(Exception):
    """数据持久化层基础异常"""

    def __init__(
        self, message: str, trace_id: str | None = None, original_error: Exception | None = None
    ):
        super().__init__(message)
        self.trace_id = trace_id
        self.original_error = original_error


class DataLoadError(DataPersistenceError):
    """数据加载异常"""


class DataValidationError(DataPersistenceError):
    """数据验证异常"""


class DataIntegrityError(DataPersistenceError):
    """数据完整性异常"""


# ==================== 契约验证函数 ====================


def validate_data_loader_contract(loader: Any) -> bool:
    """验证数据加载器是否符合契约"""
    required_methods = ["load_data", "get_available_symbols", "validate_symbol"]
    return all(
        hasattr(loader, method) and callable(getattr(loader, method)) for method in required_methods
    )


def validate_data_manager_contract(manager: Any) -> bool:
    """验证数据管理器是否符合契约"""
    required_methods = ["get_data", "refresh_data", "get_data_status"]
    return all(
        hasattr(manager, method) and callable(getattr(manager, method))
        for method in required_methods
    )


def validate_integrity_service_contract(service: Any) -> bool:
    """验证数据完整性服务是否符合契约"""
    required_methods = ["validate_data", "check_data_gaps", "repair_data"]
    return all(
        hasattr(service, method) and callable(getattr(service, method))
        for method in required_methods
    )
