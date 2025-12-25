"""服务注册接口定义

提供统一的服务注册和获取接口，避免直接依赖具体实现。
"""

from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

T = TypeVar("T")


class IServiceRegistry(ABC, Generic[T]):
    """服务注册接口"""

    @abstractmethod
    def register_service(
        self,
        name: str | None = None,
        service: T | None = None,
        service_name: str | None = None,
        service_instance: T | None = None,
    ) -> None:
        """注册服务实例（迁移期兼容）

        兼容两套命名：
        - 新/迁移期：name / service（用于契约与迁移测试）
        - 旧/历史：service_name / service_instance（用于 legacy 调用方）
        """

    @abstractmethod
    def get_service(self, service_name: str) -> T | None:
        """获取服务实例"""

    @abstractmethod
    def has_service(self, service_name: str) -> bool:
        """检查服务是否已注册"""

    @abstractmethod
    def unregister_service(self, service_name: str) -> None:
        """注销服务"""

    def list_services(self) -> list[str]:
        """列出已注册的服务名（迁移期兼容）"""
        raise NotImplementedError

    def get_service_info(self, service_name: str) -> dict[str, Any]:
        """Return structured service metadata for migration/contract tests."""
        raise NotImplementedError

    # Compatibility helpers (non-abstract):
    # Some migration/integration tests expect basic lifecycle helpers on the registry.
    # Implementations may override these with real lifecycle control.
    def service_exists(self, service_name: str) -> bool:
        """Check whether a service exists in the registry."""
        return self.has_service(service_name)

    def start_service(self, service_name: str) -> bool:
        """Best-effort start for a named service.

        If the resolved service provides a `start()` method, call it.
        """
        service = self.get_service(service_name)
        if service is None:
            return False
        start_method = getattr(service, "start", None)
        if callable(start_method):
            start_method()
            return True
        return False

    def stop_service(self, service_name: str) -> bool:
        """Best-effort stop for a named service.

        If the resolved service provides a `stop()` method, call it.
        """
        service = self.get_service(service_name)
        if service is None:
            return False
        stop_method = getattr(service, "stop", None)
        if callable(stop_method):
            stop_method()
            return True
        return False

    def health_check(self) -> bool:
        """Registry-level health check（迁移期兼容）"""
        raise NotImplementedError


class IDataStatusChecker(ABC):
    """数据状态检查器接口"""

    @abstractmethod
    def check_data_status(self, symbol: str, date: str) -> dict[str, Any]:
        """检查数据状态"""

    @abstractmethod
    def get_missing_data_ranges(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
    ) -> list[dict[str, str]]:
        """获取缺失数据范围"""


class IBacktestService(ABC):
    """回测服务接口"""

    @abstractmethod
    async def run_backtest(self, strategy_config: dict[str, Any]) -> dict[str, Any]:
        """运行回测"""

    @abstractmethod
    def get_backtest_results(self, backtest_id: str) -> dict[str, Any] | None:
        """获取回测结果"""


class IUnifiedDataDownloader(ABC):
    """统一数据下载器接口"""

    @abstractmethod
    async def download_unified_data(self, request: dict[str, Any]) -> dict[str, Any]:
        """统一数据下载"""

    @abstractmethod
    def get_download_progress(self, task_id: str) -> dict[str, Any]:
        """获取下载进度"""


class IStrategyGenerationService(ABC):
    """策略生成服务接口"""

    @abstractmethod
    def generate_strategy(self, parameters: dict[str, Any]) -> dict[str, Any]:
        """生成策略"""

    @abstractmethod
    def validate_strategy(self, strategy_config: dict[str, Any]) -> bool:
        """验证策略配置"""


class INewsDataDownloader(ABC):
    """新闻数据下载器接口"""

    @abstractmethod
    async def download_news_data(self, source: str, date_range: dict[str, str]) -> dict[str, Any]:
        """下载新闻数据"""

    @abstractmethod
    def get_supported_sources(self) -> list[str]:
        """获取支持的新闻源"""


class ISystemStatus(ABC):
    """系统状态服务接口"""

    @abstractmethod
    def get_system_status(self) -> dict[str, Any]:
        """获取系统状态"""

    @abstractmethod
    def check_health(self) -> bool:
        """健康检查"""

    @abstractmethod
    def get_performance_metrics(self) -> dict[str, Any]:
        """获取性能指标"""
