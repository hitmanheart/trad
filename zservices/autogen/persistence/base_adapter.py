"""
持久化适配器抽象类
定义了自动生成系统的持久化适配器的标准接口
所有具体的持久化实现都应该继承此基�?设计原则:
1. 接口统一: 提供一致的持久化操作方�?2. 易扩�? 支持不同的存储后端实�?3. 上下文管�? 支持资源的自动释�?4. 错误处理: 定义标准的错误类�?
版本: v1.0.0
创建时间: 2024�?�?"""
from abc import ABC, abstractmethod
from typing import Any


class BaseAdapter(ABC):
    """持久化适配器基�?    
    定义了自动生成系统的持久化操作的标准接口
    具体的持久化实现都应该继承此基类并实现抽象方�?    """
    @abstractmethod
    def save_monitoring_data(self, data: dict[str, Any]) -> str:
        """保存监控数据
        
        Args:
            data: 监控数据字典，包含指标、系统状态等信息
        Returns:
            str: 保存记录的唯一标识�?        Raises:
            PersistenceError: 保存失败时抛�?        """
        pass
    @abstractmethod
    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """保存代际进化结果
        
        Args:
            generation_data: 代际数据字典，包含个体、适应度、种群等
        Returns:
            str: 保存记录的唯一标识�?        Raises:
            PersistenceError: 保存失败时抛�?        """
        pass
    @abstractmethod
    def get_monitoring_history(
        self, start_time: str | None = None, end_time: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """获取监控历史数据
        
        Args:
            start_time: 开始时�?ISO格式字符�?
            end_time: 结束时间(ISO格式字符�?
            limit: 返回记录数量限制
        Returns:
            List[Dict]: 监控数据列表
        Raises:
            PersistenceError: 查询失败时抛�?        """
        pass
    @abstractmethod
    def get_generation_results(
        self, run_id: str | None = None, generation_id: str | None = None
    ) -> list[dict[str, Any]]:
        """获取代际进化结果
        
        Args:
            run_id: 运行标识符，用于获取特定运行的所有代�?            generation_id: 代际标识符，用于获取特定代际的结�?        Returns:
            List[Dict]: 代际结果列表
        Raises:
            PersistenceError: 查询失败时抛�?        """
        pass
    @abstractmethod
    def close(self) -> None:
        """关闭持久化连�?        
        释放资源，如数据库连接、文件句柄等�?        Raises:
            PersistenceError: 关闭失败时抛�?        """
        pass
    def __enter__(self):
        """上下文管理器入口"""
        return self
    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()
class PersistenceError(Exception):
    """持久化操作异�?""
    def __init__(self, message: str, cause: Exception | None = None):
        """初始化持久化异常
        
        Args:
            message: 错误描述信息
            cause: 原始异常对象
        """
        super().__init__(message)
        self.cause = cause
        self.message = message
    def __str__(self) -> str:
        if self.cause:
            return f"{self.message} (caused by: {self.cause})"
        return self.message
