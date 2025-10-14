"""基础数据加载器模块

提供数据加载的基础功能，支持多种数据源和格式。
"""

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from ..exceptions import DataLoaderError


class BaseDataLoader(ABC):
    """基础数据加载器类

    提供数据加载的基本功能，支持多种数据源和格式。
    """

    def __init__(
        self, name: str, config: dict[str, Any] | None = None, logger: logging.Logger | None = None
    ):
        """初始化基础数据加载器

        Args:
            name: 加载器名称
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        self._name = name
        self._config = config or {}
        self._logger = logger or logging.getLogger(name)
        self._data = None
        self._loaded = False
        self._source = None

    @property
    def name(self) -> str:
        """获取加载器名称

        Returns:
            str: 加载器名称
        """
        return self._name

    @property
    def config(self) -> dict[str, Any]:
        """获取配置

        Returns:
            Dict[str, Any]: 配置字典
        """
        return self._config.copy()

    @property
    def data(self) -> Any:
        """获取加载的数据

        Returns:
            Any: 加载的数据

        Raises:
            DataLoaderError: 如果数据未加载
        """
        if not self._loaded:
            raise DataLoaderError(f"数据加载器 {self._name} 尚未加载数据")
        return self._data

    @property
    def is_loaded(self) -> bool:
        """检查数据是否已加载

        Returns:
            bool: 是否已加载
        """
        return self._loaded

    @property
    def source(self) -> str | None:
        """获取数据源

        Returns:
            Optional[str]: 数据源路径或标识符
        """
        return self._source

    def load(self, source: str | Path, **kwargs) -> Any:
        """加载数据

        Args:
            source: 数据源路径或标识符
            **kwargs: 额外的加载参数

        Returns:
            Any: 加载的数据

        Raises:
            DataLoaderError: 如果加载失败
        """
        try:
            self._logger.info(f"正在从 {source} 加载数据")

            # 验证数据源
            self._validate_source(source)

            # 加载数据
            self._data = self._load_data(source, **kwargs)
            self._loaded = True
            self._source = str(source)

            self._logger.info(f"数据加载完成，数据大小: {self._get_data_size()}")
            return self._data

        except Exception as e:
            self._logger.error(f"数据加载失败: {e}")
            raise DataLoaderError(f"数据加载失败: {e}") from e

    def reload(self, **kwargs) -> Any:
        """重新加载数据

        Args:
            **kwargs: 额外的加载参数

        Returns:
            Any: 重新加载的数据

        Raises:
            DataLoaderError: 如果重新加载失败
        """
        if not self._source:
            raise DataLoaderError("无法重新加载，未设置数据源")

        self._loaded = False
        self._data = None

        return self.load(self._source, **kwargs)

    def unload(self) -> None:
        """卸载数据

        释放内存中的数据和相关资源。
        """
        self._data = None
        self._loaded = False
        self._source = None
        self._logger.info("数据已卸载")

    def get_info(self) -> dict[str, Any]:
        """获取加载器信息

        Returns:
            Dict[str, Any]: 加载器信息字典
        """
        return {
            "name": self._name,
            "source": self._source,
            "loaded": self._loaded,
            "data_size": self._get_data_size() if self._loaded else 0,
            "config": self._config.copy(),
        }

    def update_config(self, config: dict[str, Any]) -> None:
        """更新配置

        Args:
            config: 新的配置字典
        """
        self._config.update(config)
        self._logger.info(f"更新数据加载器 {self._name} 的配置")

    @abstractmethod
    def _load_data(self, source: str | Path, **kwargs) -> Any:
        """加载数据的抽象方法

        子类应该重写此方法来实现具体的数据加载逻辑。

        Args:
            source: 数据源路径或标识符
            **kwargs: 额外的加载参数

        Returns:
            Any: 加载的数据
        """
        pass

    def _validate_source(self, source: str | Path) -> None:
        """验证数据源

        Args:
            source: 数据源路径或标识符

        Raises:
            DataLoaderError: 如果数据源无效
        """
        if not source:
            raise DataLoaderError("数据源不能为空")

        # 检查文件是否存在（如果是文件路径）
        if isinstance(source, (str, Path)):
            source_path = Path(source)
            if source_path.exists() and source_path.is_file():
                if not source_path.is_file():
                    raise DataLoaderError(f"数据源 {source} 不是文件")

    def _get_data_size(self) -> int:
        """获取数据大小

        Returns:
            int: 数据大小（字节数或元素数量）
        """
        if self._data is None:
            return 0

        try:
            # 尝试获取数据长度
            if hasattr(self._data, "__len__"):
                return len(self._data)

            # 尝试获取数据大小
            if hasattr(self._data, "size"):
                return self._data.size

            # 默认返回1
            return 1

        except Exception:
            return 1

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 加载器的字符串表示
        """
        status = "已加载" if self._loaded else "未加载"
        source_info = f" from {self._source}" if self._source else ""
        return f"{self._name} ({status}{source_info})"

    def __repr__(self) -> str:
        """表示形式

        Returns:
            str: 加载器的表示形式
        """
        return (
            f"<{self.__class__.__name__} name={self._name} "
            f"loaded={self._loaded} source={self._source}>"
        )
