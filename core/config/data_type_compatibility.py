#!/usr/bin/env python3
"""
数据类型兼容性层
在迁移期间提供新旧键名的兼容性支持
"""

import time
import warnings
from functools import wraps

from core.logging import get_logger

logger = get_logger(__name__)


# 延迟导入装饰器，避免循环导入
def _lazy_import_monitoring():
    """延迟导入监控模块"""
    try:
        from core.monitoring.migration_monitor import (
            record_compatibility_error,
            record_deprecation_warning,
            record_migration_operation,
        )

        return record_compatibility_error, record_deprecation_warning, record_migration_operation
    except ImportError:
        # 如果监控模块不可用，返回空函数
        def noop(*args, **kwargs):
            pass

        return noop, noop, noop


class DataTypeCompatibilityManager:
    """数据类型兼容性管理器"""

    # 键名映射表: 旧键名 -> 新键名
    KEY_MAPPING = {"fund": "fund_data"}

    # 反向映射: 新键名 -> 旧键名
    REVERSE_KEY_MAPPING = {v: k for k, v in KEY_MAPPING.items()}

    def __init__(self, migration_mode: str = "compatible"):
        """
        初始化兼容性管理器

        Args:
            migration_mode: 迁移模式
                - "compatible": 兼容模式，同时支持新旧键名
                - "strict_new": 严格新键名模式，只支持新键名
                - "strict_old": 严格旧键名模式，只支持旧键名
        """
        self.migration_mode = migration_mode
        self._deprecation_warnings_shown = set()

    def normalize_key(self, key: str) -> str:
        """标准化键名到新格式"""
        if key in self.KEY_MAPPING:
            new_key = self.KEY_MAPPING[key]

            # 延迟导入并记录弃用警告到监控系统
            _, record_deprecation_warning, _ = _lazy_import_monitoring()
            record_deprecation_warning(key, new_key)

            # 显示弃用警告（避免重复）
            warning_key = f"{key}->{new_key}"
            if warning_key not in self._deprecation_warnings_shown:
                warnings.warn(
                    f"数据类型键名 '{key}' 已弃用，请使用 '{new_key}'",
                    DeprecationWarning,
                    stacklevel=3,
                )
                logger.warning(
                    "弃用键名使用",
                    extra={
                        "old_key": key,
                        "new_key": new_key,
                        "migration_mode": self.migration_mode,
                    },
                )
                self._deprecation_warnings_shown.add(warning_key)

            return new_key
        return key

    def normalize_dict_keys(self, data_dict: dict) -> dict:
        """标准化字典中的数据类型键名"""
        if not isinstance(data_dict, dict):
            return data_dict

        result = {}
        for key, value in data_dict.items():
            normalized_key = self.normalize_key(key) if isinstance(key, str) else key
            result[normalized_key] = value
        return result

    def supports_key(self, key: str) -> bool:
        """检查是否支持指定的键名"""
        if self.migration_mode == "compatible":
            # 兼容模式：支持新旧键名
            return True
        elif self.migration_mode == "strict_new":
            # 严格新键名模式：只支持新键名
            return key not in self.KEY_MAPPING
        elif self.migration_mode == "strict_old":
            # 严格旧键名模式：只支持旧键名
            return key in self.KEY_MAPPING or key not in self.REVERSE_KEY_MAPPING
        else:
            return True

    def get_supported_keys(self) -> list[str]:
        """获取当前模式下支持的所有键名"""
        if self.migration_mode == "strict_new":
            # 只返回新键名
            return list(self.KEY_MAPPING.values()) + [
                k for k in self.KEY_MAPPING.keys() if k not in self.KEY_MAPPING
            ]
        elif self.migration_mode == "strict_old":
            # 只返回旧键名
            return list(self.KEY_MAPPING.keys())
        else:
            # 兼容模式：返回所有键名
            return list(self.KEY_MAPPING.keys()) + list(self.KEY_MAPPING.values())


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


def normalize_data_type_config(config: dict) -> dict:
    """标准化数据类型配置中的键名

    Args:
        config: 包含数据类型键名的配置字典

    Returns:
        dict: 标准化后的配置字典
    """
    manager = get_compatibility_manager()
    return manager.normalize_dict_keys(config)


def compatible_data_access(func):
    """装饰器：为数据访问函数提供兼容性支持"""

    @wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        success = True

        try:
            manager = get_compatibility_manager()

            # 处理位置参数中的数据类型键名
            processed_args = []
            for arg in args:
                if isinstance(arg, str) and arg in manager.KEY_MAPPING:
                    processed_args.append(manager.normalize_key(arg))
                else:
                    processed_args.append(arg)

            # 处理关键字参数中的数据类型键名
            processed_kwargs = {}
            for key, value in kwargs.items():
                if key == "data_type" and isinstance(value, str):
                    processed_kwargs[key] = manager.normalize_key(value)
                elif key == "data_types" and isinstance(value, list):
                    processed_kwargs[key] = [
                        manager.normalize_key(dt) if isinstance(dt, str) else dt for dt in value
                    ]
                else:
                    processed_kwargs[key] = value

            # 调用原函数
            result = func(*processed_args, **processed_kwargs)

            return result

        except Exception as e:
            success = False
            record_compatibility_error, _, _ = _lazy_import_monitoring()
            record_compatibility_error("function_call_error", str(e))
            raise
        finally:
            # 记录操作到监控系统
            _, _, record_migration_operation = _lazy_import_monitoring()
            migration_mode = (
                manager.migration_mode
                if "_compatibility_manager" in globals() and _compatibility_manager
                else "unknown"
            )
            record_migration_operation(
                func.__name__,
                time.time() - start_time,
                success,
                {"migration_mode": migration_mode},
            )

    return wrapper


# 兼容性辅助函数
def get_legacy_key(new_key: str) -> str | None:
    """根据新键名获取对应的旧键名"""
    manager = get_compatibility_manager()
    return manager.REVERSE_KEY_MAPPING.get(new_key)


def get_normalized_key(key: str) -> str:
    """获取标准化后的键名"""
    manager = get_compatibility_manager()
    return manager.normalize_key(key)


# 兼容性检查函数
def validate_data_type_usage(data_types: str | list) -> list:
    """验证数据类型使用的兼容性"""
    manager = get_compatibility_manager()

    if isinstance(data_types, str):
        data_types = [data_types]

    validated_types = []
    for dt in data_types:
        if isinstance(dt, str):
            if not manager.supports_key(dt):
                record_compatibility_error, _, _ = _lazy_import_monitoring()
                record_compatibility_error("unsupported_key", f"不支持的数据类型: {dt}")
                raise ValueError(
                    f"不支持的数据类型键名: {dt} (当前迁移模式: {manager.migration_mode})"
                )
            validated_types.append(manager.normalize_key(dt))
        else:
            validated_types.append(dt)

    return validated_types
