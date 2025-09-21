"""模型持久化接口定义

提供统一的模型持久化抽象接口, 支持多种后端实现.
"""

from abc import ABC, abstractmethod
from typing import Any


class IModelPersistence(ABC):
    """模型持久化接口

    定义模型保存、加载、元数据管理的标准接口.
    支持多种后端实现（文件系统、数据库等）.
    """

    @abstractmethod
    def save_model(
        self, model: Any, model_id: str, metadata: dict[str, Any] | None = None, **kwargs
    ) -> str:
        """保存模型

        Args:
            model: 要保存的模型对象
            model_id: 模型唯一标识符
            metadata: 模型元数据（版本、配置、性能指标等）
            **kwargs: 额外的保存参数

        Returns:
            str: 模型保存路径或标识符

        Raises:
            ModelPersistenceError: 保存失败时抛出
        """
        pass

    @abstractmethod
    def load_model(self, model_id: str, model_class: type | None = None, **kwargs) -> Any:
        """加载模型

        Args:
            model_id: 模型唯一标识符
            model_class: 模型类（用于反序列化）
            **kwargs: 额外的加载参数

        Returns:
            Any: 加载的模型对象

        Raises:
            ModelNotFoundError: 模型不存在时抛出
            ModelPersistenceError: 加载失败时抛出
        """
        pass

    @abstractmethod
    def get_metadata(self, model_id: str) -> dict[str, Any]:
        """获取模型元数据

        Args:
            model_id: 模型唯一标识符

        Returns:
            Dict[str, Any]: 模型元数据

        Raises:
            ModelNotFoundError: 模型不存在时抛出
        """
        pass

    @abstractmethod
    def update_metadata(self, model_id: str, metadata: dict[str, Any]) -> None:
        """更新模型元数据

        Args:
            model_id: 模型唯一标识符
            metadata: 要更新的元数据

        Raises:
            ModelNotFoundError: 模型不存在时抛出
            ModelPersistenceError: 更新失败时抛出
        """
        pass

    @abstractmethod
    def exists(self, model_id: str) -> bool:
        """检查模型是否存在

        Args:
            model_id: 模型唯一标识符

        Returns:
            bool: 模型是否存在
        """
        pass

    @abstractmethod
    def delete_model(self, model_id: str) -> bool:
        """删除模型

        Args:
            model_id: 模型唯一标识符

        Returns:
            bool: 删除是否成功

        Raises:
            ModelNotFoundError: 模型不存在时抛出
        """
        pass

    @abstractmethod
    def list_models(
        self, filter_criteria: dict[str, Any] | None = None
    ) -> dict[str, dict[str, Any]]:
        """列出所有模型

        Args:
            filter_criteria: 过滤条件（可选）

        Returns:
            Dict[str, Dict[str, Any]]: 模型ID到元数据的映射
        """
        pass

    @abstractmethod
    def get_model_versions(self, base_model_id: str) -> dict[str, dict[str, Any]]:
        """获取模型的所有版本

        Args:
            base_model_id: 基础模型ID（不含版本号）

        Returns:
            Dict[str, Dict[str, Any]]: 版本ID到元数据的映射
        """
        pass

    @abstractmethod
    def cleanup_old_versions(self, base_model_id: str, keep_count: int = 5) -> int:
        """清理旧版本模型

        Args:
            base_model_id: 基础模型ID
            keep_count: 保留的版本数量

        Returns:
            int: 清理的版本数量
        """
        pass


class ModelPersistenceError(Exception):
    """模型持久化通用异常"""

    pass


class ModelNotFoundError(ModelPersistenceError):
    """模型未找到异常"""

    pass


class ModelVersionConflictError(ModelPersistenceError):
    """模型版本冲突异常"""

    pass


class ModelValidationError(ModelPersistenceError):
    """模型验证异常"""

    pass
