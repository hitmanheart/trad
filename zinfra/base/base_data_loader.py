"""基础数据加载器模块

提供数据加载的基础功能，支持多种数据源和格式。
"""

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path

from share.exceptions.core_exceptions import DataLoaderError

JsonDict = dict[str, object]


class BaseDataLoader(ABC):
    """基础数据加载器类

    提供数据加载的基本功能，支持多种数据源和格式。
    """

    def __init__(
        self,
        *args: object,
        config: Mapping[str, object] | None = None,
        name: str | None = None,
        logger: logging.Logger | None = None,
        **_kwargs: object,
    ) -> None:
        """初始化基础数据加载器（兼容不同历史签名）。

        兼容：
        - `BaseDataLoader(name, config)`（旧）
        - `BaseDataLoader(config)` / `BaseDataLoader(config=...)`（工厂/单测）
        - `BaseDataLoader(name=..., config=...)`（显式关键字）
        """
        positional_name: str | None = None
        positional_config: Mapping[str, object] | None = None

        if len(args) == 1:
            if isinstance(args[0], str) and config is None and name is None:
                positional_name = args[0]
            elif isinstance(args[0], Mapping) and config is None:
                positional_config = args[0]
        elif len(args) == 2:
            if (
                isinstance(args[0], str)
                and isinstance(args[1], Mapping)
                and config is None
                and name is None
            ):
                positional_name = args[0]
                positional_config = args[1]
        elif len(args) > 2:
            raise TypeError("BaseDataLoader accepts at most 2 positional arguments")

        resolved_name = name or positional_name or self.__class__.__name__
        resolved_config = config if isinstance(config, Mapping) else positional_config

        self._name = resolved_name
        self._config: JsonDict = dict(resolved_config) if resolved_config is not None else {}
        self._logger = logger or logging.getLogger(self._name)
        self._data: object = None
        self._loaded = False
        self._source: str | None = None
        self.is_initialized = False

    @property
    def name(self) -> str:
        """获取加载器名称

        Returns:
            str: 加载器名称
        """
        return self._name

    @property
    def config(self) -> JsonDict:
        """获取配置

        Returns:
            dict[str, object]: 配置字典
        """
        return self._config.copy()

    @property
    def data(self) -> object:
        """获取加载的数据

        Returns:
            object: 加载的数据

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

    def load(self, source: str | Path, **kwargs: object) -> object:
        """加载数据

        Args:
            source: 数据源路径或标识符
            **kwargs: 额外的加载参数

        Returns:
            object: 加载的数据

        Raises:
            DataLoaderError: 如果加载失败
        """
        try:
            self._logger.info("正在从 %s 加载数据", source)

            # 验证数据源
            self._validate_source(source)

            # 加载数据
            self._data = self._load_data(source, **kwargs)
            self._loaded = True
            self._source = str(source)

            self._logger.info("数据加载完成，数据大小: %s", self._get_data_size())
            return self._data

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("数据加载失败: %s", e)
            raise DataLoaderError(f"数据加载失败: {e}") from e

    def reload(self, **kwargs: object) -> object:
        """重新加载数据

        Args:
            **kwargs: 额外的加载参数

        Returns:
            object: 重新加载的数据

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

    def get_info(self) -> JsonDict:
        """获取加载器信息

        Returns:
            dict[str, object]: 加载器信息字典
        """
        return {
            "name": self._name,
            "source": self._source,
            "loaded": self._loaded,
            "data_size": self._get_data_size() if self._loaded else 0,
            "config": self._config.copy(),
        }

    def update_config(self, config: Mapping[str, object]) -> None:
        """更新配置

        Args:
            config: 新的配置字典
        """
        config_updates = dict(config)
        self._config.update(config_updates)
        try:
            self._on_config_updated(config_updates=config_updates)
        except (RuntimeError, TypeError, ValueError, AttributeError):
            pass
        self._logger.info("更新数据加载器 %s 的配置", self._name)

    def _load_data(self, source: str | Path, **kwargs: object) -> object:
        """旧接口：从 source 加载数据（子类可覆盖）。

        默认实现会尝试映射到 `_load_from_source(...)`，以便新/旧实现都可被工厂创建。
        """
        symbol = str(source)
        start_date_raw = kwargs.get("start_date")
        end_date_raw = kwargs.get("end_date")
        start_date = start_date_raw if isinstance(start_date_raw, str) else None
        end_date = end_date_raw if isinstance(end_date_raw, str) else None
        forwarded_kwargs = dict(kwargs)
        forwarded_kwargs.pop("start_date", None)
        forwarded_kwargs.pop("end_date", None)
        return self._load_from_source(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            **forwarded_kwargs,
        )

    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> object:
        """新接口：按 symbol/日期范围加载数据（单测/工厂期望）。

        语义：
        - 重试逻辑在此处实现（统一入口），避免要求每个子类在 `_load_from_source` 内重复实现；
        - 失败不静默吞掉：重试耗尽后抛出最后一次异常，由上游决定降级策略。
        """
        if not self.is_initialized:
            self.initialize()

        max_retries = self._config_int("max_retries", default=1, minimum=1)
        retry_delay = self._config_float("retry_delay", default=0.0, minimum=0.0)

        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                return self._load_from_source(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    **kwargs,
                )
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                last_error = e
                self._logger.warning(
                    "load_data 失败 (attempt %s/%s) symbol=%s: %s",
                    attempt,
                    max_retries,
                    symbol,
                    e,
                )
                if attempt < max_retries and retry_delay > 0:
                    time.sleep(retry_delay)

        if last_error is not None:
            raise last_error
        raise DataLoaderError("load_data failed without captured error")

    @abstractmethod
    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> object:
        """新接口实现点（子类必须实现）。"""
        raise NotImplementedError("BaseDataLoader._load_from_source is not implemented")

    def initialize(self, **kwargs: object) -> bool:
        """初始化加载器（可多次调用，幂等）。"""
        if self.is_initialized:
            return True
        try:
            self._validate_config_impl()
            self._initialize(**kwargs)
            self.is_initialized = True
            return True
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            raise DataLoaderError(f"初始化失败: {e}") from e

    def health_check(self) -> JsonDict:
        """健康检查入口（单测期望）。"""
        try:
            result = self._perform_health_check()
            return result if isinstance(result, dict) else {"status": "unknown"}
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            return {"status": "error", "error": str(e)}

    # Hooks expected by tests/derived loaders (optional overrides)
    def _get_default_config(self) -> JsonDict:
        return {}

    def _initialize(self, **_kwargs: object) -> None:
        return None

    def _validate_config_impl(self) -> None:
        return None

    def _on_config_updated(self, config_updates: JsonDict) -> None:
        _ = config_updates
        return None

    def _perform_health_check(self) -> JsonDict:
        return {"status": "ok"}

    def _config_int(self, key: str, *, default: int, minimum: int | None = None) -> int:
        value = self._config.get(key, default)
        if not isinstance(value, (int, float, str)):
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        if minimum is not None:
            return max(minimum, parsed)
        return parsed

    def _config_float(
        self, key: str, *, default: float, minimum: float | None = None
    ) -> float:
        value = self._config.get(key, default)
        if not isinstance(value, (int, float, str)):
            return default
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return default
        if minimum is not None:
            return max(minimum, parsed)
        return parsed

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
            size = getattr(self._data, "size", None)
            if isinstance(size, int):
                return size

            # 默认返回1
            return 1

        except (TypeError, ValueError, AttributeError):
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
