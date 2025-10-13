#!/usr/bin/env python3
"""
数据类型注册�?用于管理和获取不同类型的数据处理�?"""
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from share.types.data_types import DataType


class DataHandler(ABC):
    """数据处理抽象基类"""

    @abstractmethod
    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日�?            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        pass

    @abstractmethod
    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证数据

        Args:
            data_path: 数据路径 (可�?

        Returns:
            Dict[str, Any]: 验证结果
        """
        pass

    @abstractmethod
    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """获取数据缺口

        Args:
            symbols: 股票代码列表
            start_date: 开始日�?            end_date: 结束日期

        Returns:
            Dict[str, List[tuple]]: 每只股票的缺口信�?        """
        pass

    @abstractmethod
    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, dict[str, Any]]:
        """获取数据覆盖率信�?
        Args:
            symbols: 股票代码列表
            start_date: 开始日�?            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Dict[str, Any]]: 每只股票的覆盖状�?        """
        pass

    @abstractmethod
    def get_data_summary(self) -> dict[str, Any]:
        """获取数据概要信息

        Returns:
            Dict[str, Any]: 数据概要
        """
        pass


class DataTypeConfig:
    """数据类型配置"""

    def __init__(
        self,
        data_type: DataType,
        handler_class: type[DataHandler],
        display_name: str,
        description: str = "",
        default_config: dict[str, Any] | None = None,
    ):
        self.data_type = data_type
        self.handler_class = handler_class
        self.display_name = display_name
        self.description = description
        self.default_config = default_config or {}
        self._handler_instance: DataHandler | None = None

    def get_handler(self) -> DataHandler:
        """获取处理器实例（单例模式�?""
        if self._handler_instance is None:
            self._handler_instance = self.handler_class()
        return self._handler_instance

    def to_dict(self) -> dict[str, Any]:
        """转换为字�?""
        return {
            "data_type": self.data_type.value,
            "display_name": self.display_name,
            "description": self.description,
            "default_config": self.default_config,
        }


class DataTypeRegistry:
    """数据类型注册�?""

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        # 注册的数据类型映�?        self._registry: dict[DataType, DataTypeConfig] = {}
        # 数据类型依赖关系
        self._dependencies: dict[DataType, list[DataType]] = {}
        # 数据类型优先级（用于下载项的顺序�?        self._priorities: dict[DataType, int] = {
            DataType.STOCK: 1,  # 股票数据优先级最�?            DataType.FUND_DATA: 2,  # 基金数据次之
            DataType.NEWS: 3,  # 新闻数据最�?        }
        self.logger.info("数据类型注册表初始化完成")

    def register(self, config: DataTypeConfig) -> bool:
        """注册数据类型

        Args:
            config: 数据类型配置

        Returns:
            bool: 注册是否成功
        """
        try:
            data_type = config.data_type
            # 检查是否已注册
            if data_type in self._registry:
                self.logger.warning(f"数据类型{data_type.value} 已存在，将被覆盖")
            # 验证处理�?            if not issubclass(config.handler_class, DataHandler):
                raise ValueError(f"处理器必须继承DataHandler: {config.handler_class}")
            # 注册配置
            self._registry[data_type] = config
            self.logger.info(f"数据类型注册成功: {data_type.value} -> {config.display_name}")
            return True
        except Exception as e:
            self.logger.error(f"数据类型注册失败: {e}")
            return False

    def unregister(self, data_type: DataType) -> bool:
        """注销数据类型

        Args:
            data_type: 数据类型

        Returns:
            bool: 注销是否成功
        """
        try:
            if data_type in self._registry:
                del self._registry[data_type]
                self.logger.info(f"数据类型注销成功: {data_type.value}")
                return True
            else:
                self.logger.warning(f"数据类型不存�? {data_type.value}")
                return False
        except Exception as e:
            self.logger.error(f"数据类型注销失败: {e}")
            return False

    def get_handler(self, data_type: DataType) -> DataHandler | None:
        """获取数据处理�?
        Args:
            data_type: 数据类型

        Returns:
            Optional[DataHandler]: 数据处理器，不存在时返回None
        """
        try:
            config = self._registry.get(data_type)
            if config:
                return config.get_handler()
            else:
                self.logger.warning(f"数据类型不存�? {data_type.value}")
                return None
        except Exception as e:
            self.logger.error(f"获取数据处理器失�? {e}")
            return None

    def get_config(self, data_type: DataType) -> DataTypeConfig | None:
        """获取数据类型配置

        Args:
            data_type: 数据类型

        Returns:
            Optional[DataTypeConfig]: 数据类型配置，不存在时返回None
        """
        return self._registry.get(data_type)

    def get_registered_types(self) -> list[DataType]:
        """获取已注册的数据类型列表

        Returns:
            List[DataType]: 数据类型列表
        """
        return list(self._registry.keys())

    def get_types_by_priority(self) -> list[DataType]:
        """按优先级获取数据类型列表

        Returns:
            List[DataType]: 按优先级排序的数据类型列�?        """
        registered_types = self.get_registered_types()
        return sorted(registered_types, key=lambda dt: self._priorities.get(dt, 999))

    def is_registered(self, data_type: DataType) -> bool:
        """检查数据类型是否已注册

        Args:
            data_type: 数据类型

        Returns:
            bool: 是否已注�?        """
        return data_type in self._registry

    def set_dependency(self, data_type: DataType, dependencies: list[DataType]):
        """设置数据类型依赖关系

        Args:
            data_type: 数据类型
            dependencies: 依赖的数据类型列�?        """
        self._dependencies[data_type] = dependencies
        self.logger.info(
            f"设置数据类型依赖: {data_type.value} -> {[dt.value for dt in dependencies]}"
        )

    def get_dependencies(self, data_type: DataType) -> list[DataType]:
        """获取数据类型依赖关系

        Args:
            data_type: 数据类型

        Returns:
            List[DataType]: 依赖的数据类型列�?        """
        return self._dependencies.get(data_type, [])

    def get_download_order(self, data_types: list[DataType]) -> list[DataType]:
        """根据依赖关系和优先级获取下载项的顺序

        Args:
            data_types: 需要下载的数据类型列表

        Returns:
            List[DataType]: 按下载顺序排序的数据类型列表
        """
        try:
            # 拓扑排序实现依赖关系
            ordered = []
            visited = set()
            temp_visited = set()
            def visit(data_type: DataType):
                if data_type in temp_visited:
                    raise ValueError(f"检测到循环依赖: {data_type.value}")
                if data_type not in visited:
                    temp_visited.add(data_type)
                    # 递归访问依赖
                    for dep in self.get_dependencies(data_type):
                        if dep in data_types:  # 只需要下载的依赖
                            visit(dep)
                    temp_visited.remove(data_type)
                    visited.add(data_type)
                    ordered.append(data_type)
            # 按优先级顺序进行拓扑排序
            sorted_types = sorted(data_types, key=lambda dt: self._priorities.get(dt, 999))
            for data_type in sorted_types:
                if data_type not in visited:
                    visit(data_type)
            self.logger.info(f"下载顺序确定: {[dt.value for dt in ordered]}")
            return ordered
        except Exception as e:
            self.logger.error(f"确定下载顺序失败: {e}")
            # 发生错误时返回按优先级排序的结果
            return sorted(data_types, key=lambda dt: self._priorities.get(dt, 999))

    def get_registry_info(self) -> dict[str, Any]:
        """获取注册表信�?
        Returns:
            Dict[str, Any]: 注册表信�?        """
        try:
            info = {
                "total_registered": len(self._registry),"registered_types": {},
                "dependencies": {},"priorities": {},
            }
            # 注册的数据类型信�?            for data_type, config in self._registry.items():
                info["registered_types"][data_type.value] = config.to_dict()
            # 依赖关系信息
            for data_type, deps in self._dependencies.items():
                info["dependencies"][data_type.value] = [dt.value for dt in deps]
            # 优先级信�?            for data_type, priority in self._priorities.items():
                if data_type in self._registry:
                    info["priorities"][data_type.value] = priority
            return info
        except Exception as e:
            self.logger.error(f"获取注册表信息失�? {e}")
            return {
                "total_registered": 0,"registered_types": {},
                "dependencies": {},"priorities": {},
                "error": str(e),
            }

    def validate_registry(self) -> dict[str, Any]:
        """验证注册表的配置

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            issues = []
            warnings = []
            # 检查每一个注册的数据类型
            for data_type, config in self._registry.items():
                try:
                    # 尝试创建处理�?                    handler = config.get_handler()
                    # 检查处理器是否实现了必需的方�?                    required_methods = [
                        "download_data","validate_data",
                        "get_data_gaps","get_coverage_status",
                        "get_data_summary",
                    ]
                    for method_name in required_methods:
                        if not hasattr(handler, method_name):
                            issues.append(
                                f"处理器{config.handler_class.__name__} 缺少方法: {method_name}"
                            )
                        elif not callable(getattr(handler, method_name)):
                            issues.append(
                                f"处理器{config.handler_class.__name__} 方法\"{method_name} 不可调用"
                            )
                except Exception as e:
                    issues.append(f"数据类型{data_type.value} 的处理器创建失败: {str(e)}")
            # 检查依赖关�?            for data_type, deps in self._dependencies.items():
                if data_type not in self._registry:
                    warnings.append(f"依赖关系中的数据类型{data_type.value} 不存�?)
                for dep in deps:
                    if dep not in self._registry:
                        issues.append(f"依赖的数据类型{dep.value} 不存�?)
            # 检查循环依�?            try:
                all_types = list(self._registry.keys())
                self.get_download_order(all_types)
            except ValueError as e:
                if "循环依赖" in str(e):
                    issues.append(f"存在循环依赖: {str(e)}")
            is_valid = len(issues) == 0
            return {
                "is_valid": is_valid, "total_registered": len(self._registry),
                "issues_count": len(issues), "warnings_count": len(warnings),
                "issues": issues, "warnings": warnings,
                "validated_at": datetime.now().isoformat(),
            }
        except Exception as e:
            self.logger.error(f"验证注册表配置失�? {e}")
            return {
                "is_valid": False, "total_registered": len(self._registry),
                "issues_count": 1, "warnings_count": 0,
                "issues": [f"验证时的失败: {str(e)}"], "warnings": [],
                "validated_at": datetime.now().isoformat(),
            }


# 全局注册表实�?_global_registry = DataTypeRegistry()


def get_global_registry() -> DataTypeRegistry:
    """获取全局数据类型注册�?
    Returns:
        DataTypeRegistry: 全局注册表实�?    """
    return _global_registry

def register_data_type(config: DataTypeConfig) -> bool:
    """注册数据类型到全局注册�?
    Args:
        config: 数据类型配置

    Returns:
        bool: 注册是否成功
    """
    return _global_registry.register(config)

def get_data_handler(data_type: DataType) -> DataHandler | None:
    """从全局注册表获取数据处理器

    Args:
        data_type: 数据类型

    Returns:
        Optional[DataHandler]: 数据处理�?    """
    return _global_registry.get_handler(data_type)

