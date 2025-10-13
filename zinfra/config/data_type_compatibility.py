#!/usr/bin/env python3
"""
数据类型兼容性层
在迁移期间提供新旧键名的兼容性支�?"""

import time
import warnings
from functools import wraps
from typing import Any

from zinfra.logging import get_logger
from zinfra.monitoring.migration_monitor import (
    record_compatibility_error,
    record_deprecation_warning,
    record_migration_operation,
)

logger = get_logger(__name__)


class DataTypeCompatibilityManager:
    """数据类型兼容性管理器"""

    # 键名映射�? 旧键�?-> 新键�?    KEY_MAPPING = {"fund": "fund_data"}

    # 反向映射: 新键�?-> 旧键�?    REVERSE_KEY_MAPPING = {v: k for k, v in KEY_MAPPING.items()}

    def __init__(self, migration_mode: str = "compatible"):
        """
        初始化兼容性管理器

        Args:
            migration_mode: 迁移模式
                - "compatible": 兼容模式, 同时支持新旧键名
                - "strict_new": 严格新键名模�? 只支持新键名
                - "strict_old": 严格旧键名模�? 只支持旧键名
        """
        self.migration_mode = migration_mode
        self._deprecation_warnings_shown = set()

    def normalize_key(self, key: str) -> str:
        """标准化键名到新格�?""
        if key in self.KEY_MAPPING:
            new_key = self.KEY_MAPPING[key]

            # 记录弃用警告到监控系�?            record_deprecation_warning(key, new_key)

            if self.migration_mode == "strict_old":
                return key
            elif self.migration_mode == "strict_new":
                return new_key
            else:  # compatible mode
                # 发出弃用警告
                self._warn_deprecated_key(key, new_key)
                return new_key

        return key

    def normalize_dict_keys(self, data: dict[str, Any]) -> dict[str, Any]:
        """标准化字典中的键�?""
        if not isinstance(data, dict):
            return data

        normalized = {}
        for key, value in data.items():
            new_key = self.normalize_key(key)
            normalized[new_key] = value

        return normalized

    def get_compatible_key(self, preferred_key: str) -> str:
        """获取兼容的键�?""
        if self.migration_mode == "compatible":
            # 在兼容模式下, 优先使用新键�?            return self.normalize_key(preferred_key)
        elif self.migration_mode == "strict_new":
            return self.normalize_key(preferred_key)
        else:  # strict_old
            # 如果是新键名, 转换为旧键名
            if preferred_key in self.REVERSE_KEY_MAPPING:
                return self.REVERSE_KEY_MAPPING[preferred_key]
            return preferred_key

    def supports_key(self, key: str) -> bool:
        """检查是否支持指定键�?""
        if self.migration_mode == "compatible":
            return True  # 兼容模式支持所有键�?        elif self.migration_mode == "strict_new":
            return key not in self.KEY_MAPPING  # 不支持旧键名
        else:  # strict_old
            return key not in self.REVERSE_KEY_MAPPING  # 不支持新键名

    def _warn_deprecated_key(self, old_key: str, new_key: str):
        """发出弃用警告"""
        warning_key = f"{old_key}->{new_key}"
        if warning_key not in self._deprecation_warnings_shown:
            warnings.warn(
                f"使用已弃用的键名 '{old_key}', 请改�?'{new_key}'. 旧键名将在下个版本中移除. ",
                DeprecationWarning,
                stacklevel=3,
            )
            logger.warning(
                "Deprecated key usage detected",
                extra={
                    "old_key": old_key,
                    "new_key": new_key,
                    "migration_mode": self.migration_mode,
                },
            )
            self._deprecation_warnings_shown.add(warning_key)


# 全局兼容性管理器实例
_compatibility_manager: DataTypeCompatibilityManager | None = None


def get_compatibility_manager() -> DataTypeCompatibilityManager:
    """获取全局兼容性管理器"""
    global _compatibility_manager
    if _compatibility_manager is None:
        # 从环境变量或配置文件读取迁移模式
        import os

        migration_mode = os.getenv("DATA_TYPE_MIGRATION_MODE", "compatible")
        _compatibility_manager = DataTypeCompatibilityManager(migration_mode)
    return _compatibility_manager


def set_migration_mode(mode: str):
    """设置迁移模式"""
    global _compatibility_manager
    _compatibility_manager = DataTypeCompatibilityManager(mode)


def compatible_data_access(func):
    """装饰�? 为数据访问函数提供兼容性支�?""

    @wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        success = True

        try:
            manager = get_compatibility_manager()

            # 处理位置参数中的数据类型键名
            new_args = []
            for arg in args:
                if isinstance(arg, str) and arg in manager.KEY_MAPPING:
                    new_args.append(manager.normalize_key(arg))
                elif isinstance(arg, dict):
                    new_args.append(manager.normalize_dict_keys(arg))
                else:
                    new_args.append(arg)

            # 处理关键字参数中的数据类型键�?            new_kwargs = {}
            for key, value in kwargs.items():
                if key == "data_type" and isinstance(value, str):
                    new_kwargs[key] = manager.normalize_key(value)
                elif key == "data_types" and isinstance(value, list | tuple):
                    new_kwargs[key] = [
                        manager.normalize_key(dt) if isinstance(dt, str) else dt for dt in value
                    ]
                elif isinstance(value, dict):
                    new_kwargs[key] = manager.normalize_dict_keys(value)
                else:
                    new_kwargs[key] = value

            result = func(*new_args, **new_kwargs)
            return result

        except Exception as e:
            success = False
            record_compatibility_error("function_execution_error", str(e))
            raise

        finally:
            # 记录操作性能指标
            duration_ms = (time.time() - start_time) * 1000
            record_migration_operation(
                operation=func.__name__, duration_ms=duration_ms, success=success
            )

    return wrapper


def normalize_data_type_config(config: dict[str, Any]) -> dict[str, Any]:
    """标准化配置中的数据类型键�?""
    manager = get_compatibility_manager()
    return manager.normalize_dict_keys(config)


def get_legacy_key(new_key: str) -> str | None:
    """获取新键名对应的旧键�?""
    manager = get_compatibility_manager()
    return manager.REVERSE_KEY_MAPPING.get(new_key)


def get_normalized_key(key: str) -> str:
    """获取标准化后的键�?""
    manager = get_compatibility_manager()
    return manager.normalize_key(key)


# 兼容性检查函�?def validate_data_type_usage(data_types: str | list) -> list:
    """验证数据类型使用的兼容�?""
    manager = get_compatibility_manager()

    if isinstance(data_types, str):
        data_types = [data_types]

    validated_types = []
    for dt in data_types:
        if isinstance(dt, str):
            if not manager.supports_key(dt):
                record_compatibility_error("unsupported_key", f"不支持的数据类型: {dt}")
                raise ValueError(
                    f"不支持的数据类型键名: {dt} (当前迁移模式: {manager.migration_mode})"
                )
            validated_types.append(manager.normalize_key(dt))
        else:
            validated_types.append(dt)

    return validated_types
