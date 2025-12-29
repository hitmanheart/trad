#!/usr/bin/env python3
"""
Data Type Registry

This module provides a registry system for managing different data types,
including registration, dependency management, and handler retrieval.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional, Protocol

from zservices.data.data_download_service_impl import DataHandler, DataType


class DataTypeRegistryConfig(Protocol):
    """Registry entry contract.

    注意：这不是 `data_type_specific_handler.DataTypeConfig`（后者是“业务规则/阈值”配置）。
    本模块的 registry 只需要最小契约：`data_type` + `get_handler()` + `to_dict()`。
    """

    data_type: DataType
    display_name: str

    def get_handler(self) -> DataHandler: ...

    def to_dict(self) -> dict[str, Any]: ...


@dataclass
class _BuiltinRegistryConfig:
    """最小可注册配置（用于全局 registry 的默认注册与测试契约）。"""

    data_type: DataType
    display_name: str

    def get_handler(self) -> DataHandler:
        if self.data_type == DataType.DRAGON_TIGER_LIST:
            from zservices.data.handlers.dragon_tiger_handler import DragonTigerListHandler

            return DragonTigerListHandler()
        raise ValueError(f"No builtin handler for data type: {self.data_type.value}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "data_type": self.data_type.value,
            "display_name": self.display_name,
        }


class DataTypeRegistry:
    """Registry for managing data types and their handlers.

    This class provides functionality for registering data types,
    managing dependencies, and retrieving appropriate handlers.
    """

    def __init__(self):
        """Initialize the data type registry."""
        self._registry: dict[DataType, DataTypeRegistryConfig] = {}
        self._dependencies: dict[DataType, list[DataType]] = {}
        self._priorities: dict[DataType, int] = {}
        self.logger = logging.getLogger(__name__)

    def register(self, config: DataTypeRegistryConfig) -> bool:
        """Register a data type configuration.

        Args:
            config: Data type configuration

        Returns:
            True if registration was successful
        """
        try:
            if config.data_type in self._registry:
                self.logger.warning(f"Data type already registered: {config.data_type.value}")
                return False

            self._registry[config.data_type] = config
            self.logger.info(f"Data type registered: {config.data_type.value}")
            return True
        except Exception as e:
            self.logger.error(f"Error registering data type: {e}")
            return False

    def unregister(self, data_type: DataType) -> bool:
        """Unregister a data type.

        Args:
            data_type: Data type to unregister

        Returns:
            True if unregistration was successful
        """
        try:
            if data_type not in self._registry:
                self.logger.warning(f"Data type not registered: {data_type.value}")
                return False

            # Remove from registry and related mappings
            self._registry.pop(data_type, None)
            self._dependencies.pop(data_type, None)
            self._priorities.pop(data_type, None)

            # Remove from other dependencies
            for dt in list(self._dependencies.keys()):
                if data_type in self._dependencies[dt]:
                    self._dependencies[dt].remove(data_type)

            self.logger.info(f"Data type unregistered: {data_type.value}")
            return True
        except Exception as e:
            self.logger.error(f"Error unregistering data type: {e}")
            return False

    def set_priority(self, data_type: DataType, priority: int):
        """Set priority for a data type.

        Args:
            data_type: Data type
            priority: Priority value (lower = higher priority)
        """
        if data_type in self._registry:
            self._priorities[data_type] = priority
            self.logger.info(f"Priority set for {data_type.value}: {priority}")
        else:
            self.logger.warning(f"Cannot set priority for unregistered data type: {data_type.value}")

    def get_handler(self, data_type: DataType) -> Optional[DataHandler]:
        """Get handler for a data type.

        Args:
            data_type: Data type

        Returns:
            DataHandler if found, None otherwise
        """
        config = self._registry.get(data_type)
        if config:
            try:
                return config.get_handler()
            except Exception as e:
                self.logger.error(f"Error creating handler for {data_type.value}: {e}")
        return None

    def get_config(self, data_type: DataType) -> Optional[DataTypeRegistryConfig]:
        """Get configuration for a data type.

        Args:
            data_type: Data type

        Returns:
            DataTypeRegistryConfig if found, None otherwise
        """
        return self._registry.get(data_type)

    def get_registered_types(self) -> list[DataType]:
        """Get list of registered data types.

        Returns:
            List of registered data types
        """
        return list(self._registry.keys())

    def get_types_by_priority(self) -> list[DataType]:
        """Get data types sorted by priority.

        Returns:
            Data types sorted by priority
        """
        registered_types = self.get_registered_types()
        return sorted(registered_types, key=lambda dt: self._priorities.get(dt, 999))

    def is_registered(self, data_type: DataType) -> bool:
        """Check if data type is registered.

        Args:
            data_type: Data type

        Returns:
            Whether registered
        """
        return data_type in self._registry

    def set_dependency(self, data_type: DataType, dependencies: list[DataType]):
        """Set dependency relationships for a data type.

        Args:
            data_type: Data type
            dependencies: List of dependent data types
        """
        self._dependencies[data_type] = dependencies
        self.logger.info(
            f"Dependency set: {data_type.value} -> {[dt.value for dt in dependencies]}"
        )

    def get_dependencies(self, data_type: DataType) -> list[DataType]:
        """Get dependencies for a data type.

        Args:
            data_type: Data type

        Returns:
            List of dependent data types
        """
        return self._dependencies.get(data_type, [])

    def get_download_order(self, data_types: list[DataType]) -> list[DataType]:
        """Get download order based on dependencies and priorities.

        Args:
            data_types: List of data types to download

        Returns:
            Data types sorted by download order
        """
        try:
            # Topological sort for dependencies
            ordered = []
            visited = set()
            temp_visited = set()

            def visit(data_type: DataType):
                if data_type in temp_visited:
                    raise ValueError(f"Circular dependency detected: {data_type.value}")
                if data_type not in visited:
                    temp_visited.add(data_type)
                    # Recursively visit dependencies
                    for dep in self.get_dependencies(data_type):
                        if dep in data_types:  # Only include dependencies that need downloading
                            visit(dep)
                    temp_visited.remove(data_type)
                    visited.add(data_type)
                    ordered.append(data_type)

            # Perform topological sort by priority
            sorted_types = sorted(data_types, key=lambda dt: self._priorities.get(dt, 999))
            for data_type in sorted_types:
                if data_type not in visited:
                    visit(data_type)

            self.logger.info(f"Download order determined: {[dt.value for dt in ordered]}")
            return ordered
        except Exception as e:
            self.logger.error(f"Error determining download order: {e}")
            # Return priority-sorted result on error
            return sorted(data_types, key=lambda dt: self._priorities.get(dt, 999))

    def get_registry_info(self) -> dict[str, Any]:
        """Get registry information.

        Returns:
            Dictionary with registry information
        """
        try:
            info: dict[str, Any] = {
                "total_registered": len(self._registry),
                "registered_types": {},
                "dependencies": {},
                "priorities": {},
            }
            # Registered data type information
            for data_type, config in self._registry.items():
                info["registered_types"][data_type.value] = config.to_dict()
            # Dependency information
            for data_type, deps in self._dependencies.items():
                info["dependencies"][data_type.value] = [dt.value for dt in deps]
            # Priority information
            for data_type, priority in self._priorities.items():
                if data_type in self._registry:
                    info["priorities"][data_type.value] = priority
            return info
        except Exception as e:
            self.logger.error(f"Error getting registry information: {e}")
            return {
                "total_registered": 0,
                "registered_types": {},
                "dependencies": {},
                "priorities": {},
                "error": str(e),
            }

    def validate_registry(self) -> dict[str, Any]:
        """Validate registry configuration.

        Returns:
            Validation results
        """
        try:
            issues = []
            warnings = []
            # Check each registered data type
            for data_type, config in self._registry.items():
                try:
                    # Try to create handler
                    handler = config.get_handler()
                    # Check if handler implements required methods
                    required_methods = [
                        "download_data",
                        "validate_data",
                        "get_data_gaps",
                        "get_coverage_status",
                        "get_data_summary",
                    ]
                    for method_name in required_methods:
                        if not hasattr(handler, method_name):
                            issues.append(
                                f"Handler {handler.__class__.__name__} missing method: {method_name}"
                            )
                        elif not callable(getattr(handler, method_name)):
                            issues.append(
                                f"Handler {handler.__class__.__name__} method '{method_name}' not callable"
                            )
                except Exception as e:
                    issues.append(f"Handler creation failed for {data_type.value}: {str(e)}")
            # Check dependencies
            for data_type, deps in self._dependencies.items():
                if data_type not in self._registry:
                    warnings.append(f"Data type in dependencies not found: {data_type.value}")
                for dep in deps:
                    if dep not in self._registry:
                        issues.append(f"Dependent data type not found: {dep.value}")
            # Check for circular dependencies
            try:
                all_types = list(self._registry.keys())
                self.get_download_order(all_types)
            except ValueError as e:
                if "Circular dependency" in str(e):
                    issues.append(f"Circular dependency: {str(e)}")
            is_valid = len(issues) == 0
            return {
                "is_valid": is_valid,
                "total_registered": len(self._registry),
                "issues_count": len(issues),
                "warnings_count": len(warnings),
                "issues": issues,
                "warnings": warnings,
                "validated_at": datetime.now().isoformat(),
            }
        except Exception as e:
            self.logger.error(f"Error validating registry configuration: {e}")
            return {
                "is_valid": False,
                "total_registered": len(self._registry),
                "issues_count": 1,
                "warnings_count": 0,
                "issues": [f"Validation failed: {str(e)}"],
                "warnings": [],
                "validated_at": datetime.now().isoformat(),
            }


# Global registry instance
_global_registry = DataTypeRegistry()

# 默认注册（用于数据流验证测试与最小可用闭环）
try:
    _global_registry.register(
        _BuiltinRegistryConfig(
            data_type=DataType.DRAGON_TIGER_LIST,
            display_name="龙虎榜数据",
        )
    )
except Exception:
    # 注册失败不应在导入期中断（由测试/健康检查暴露具体问题）
    pass


def get_global_registry() -> DataTypeRegistry:
    """Get global data type registry.

    Returns:
        Global registry instance
    """
    return _global_registry


def register_data_type(config: DataTypeRegistryConfig) -> bool:
    """Register data type to global registry.

    Args:
        config: Data type configuration

    Returns:
        True if registration successful
    """
    return _global_registry.register(config)


def get_data_handler(data_type: DataType) -> Optional[DataHandler]:
    """Get data handler from global registry.

    Args:
        data_type: Data type

    Returns:
        DataHandler if found, None otherwise
    """
    return _global_registry.get_handler(data_type)
