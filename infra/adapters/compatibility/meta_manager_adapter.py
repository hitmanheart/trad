#!/usr/bin/env python3
"""
MetaManager兼容适配器

为了支持方案B深度重构整合的渐进式迁移, 提供MetaManager的兼容适配器.
该适配器将UnifiedDataAccessService的功能适配为原MetaManager的接口,
确保现有使用MetaManager的代码无需修改即可使用新的统一数据访问层.

主要功能:
1. 接口兼容: 保持原MetaManager的所有公共接口
2. 数据转换: 将统一数据模型转换为MetaManager数据模型
3. 行为一致: 确保相同输入产生相同输出
4. 工厂适配: 适配MetaManagerFactory的行为

Author: AI Assistant
Date: 2024-12-19
"""

import logging
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any

from core.audit import AuditLogger
from infra.persistence.unified_data_access_service import UnifiedDataAccessService


class MetaManagerAdapterBase(ABC):
    """MetaManager适配器基类

    提供MetaManager的通用适配功能.
    """

    def __init__(self, data_type: str, unified_service: UnifiedDataAccessService = None):
        self.data_type = data_type
        self.logger = logging.getLogger(f"{self.__class__.__name__}_{data_type}")
        self.audit_logger = AuditLogger()

        # 使用传入的统一服务或创建新实例
        self.unified_service = unified_service or UnifiedDataAccessService()

        # 兼容性配置
        self._config = {}
        self._cache = {}

        self.logger.info(f"MetaManager适配器初始化完成: {data_type}")

    # ==================== 核心接口适配 ====================

    def get_data_directory(self) -> str:
        """获取数据目录(兼容接口)

        Returns:
            str: 数据目录路径
        """
        try:
            # 从原始MetaManagerFactory获取真实的数据目录
            from trad_data.metadata.manager_factory import MetaManagerFactory

            factory = MetaManagerFactory()
            original_manager = factory.get_manager(self.data_type)

            if original_manager:
                data_dir = original_manager.get_data_directory()
                # 确保返回字符串类型
                return str(data_dir) if data_dir else f"data/{self.data_type}"
            else:
                # 回退到默认路径
                return f"data/{self.data_type}"

        except Exception as e:
            self.logger.warning(f"获取数据目录失败: {e}")
            return f"data/{self.data_type}"

    def scan_data_files(self) -> list[str]:
        """扫描数据文件(兼容接口)

        Returns:
            List[str]: 文件路径列表
        """
        try:
            # 委托给统一服务进行文件扫描
            entries = self.unified_service.get_entries_by_data_type(self.data_type)

            # 提取文件路径并确保返回list类型
            files = [str(entry.file_path) for entry in entries]

            # 审计日志
            self.audit_logger.log(
                stage="meta_manager_adapter",
                event="scan_data_files",
                data={"data_type": self.data_type, "file_count": len(files)},
            )

            return list(files)  # 确保返回list类型

        except Exception as e:
            self.logger.error(f"扫描数据文件失败: {e}")
            return []

    def get_metadata(self, force_refresh: bool = False) -> dict[str, Any]:
        """获取元数据(兼容接口)

        Args:
            force_refresh: 是否强制刷新

        Returns:
            Dict[str, Any]: 元数据信息
        """
        cache_key = f"metadata_{self.data_type}"

        # 检查缓存
        if not force_refresh and cache_key in self._cache:
            cached_data = self._cache[cache_key]
            if (datetime.now() - cached_data["timestamp"]).seconds < 3600:  # 1小时缓存
                return cached_data["data"]

        try:
            # 从统一服务获取覆盖信息
            coverage_info = self.unified_service.get_data_coverage(self.data_type)

            # 转换为MetaManager格式的元数据
            metadata = {
                "data_type": self.data_type,
                "total_symbols": coverage_info.total_symbols,
                "total_files": coverage_info.total_files,
                "total_size": coverage_info.total_size,
                "date_range": {
                    "start": coverage_info.date_range_start,
                    "end": coverage_info.date_range_end,
                },
                "symbols": list(coverage_info.symbol_coverage.keys()),
                "symbol_details": coverage_info.symbol_coverage,
                "quality_summary": coverage_info.quality_summary,
                "last_updated": coverage_info.last_updated.isoformat(),
                "scan_timestamp": datetime.now().isoformat(),
            }

            # 缓存结果
            self._cache[cache_key] = {"data": metadata, "timestamp": datetime.now()}

            # 审计日志
            self.audit_logger.log(
                stage="meta_manager_adapter",
                event="get_metadata",
                data={
                    "data_type": self.data_type,
                    "force_refresh": force_refresh,
                    "total_symbols": metadata["total_symbols"],
                    "total_files": metadata["total_files"],
                },
            )

            return metadata

        except Exception as e:
            self.logger.error(f"获取元数据失败: {e}")
            # 返回空元数据以保持兼容性
            return {
                "data_type": self.data_type,
                "total_symbols": 0,
                "total_files": 0,
                "total_size": 0,
                "date_range": {"start": None, "end": None},
                "symbols": [],
                "symbol_details": {},
                "quality_summary": {},
                "last_updated": datetime.now().isoformat(),
                "error": str(e),
            }

    @abstractmethod
    def extract_date_from_file(self, file_path: str) -> tuple[str, str] | None:
        """从文件提取日期范围(抽象方法)

        Args:
            file_path: 文件路径

        Returns:
            Optional[Tuple[str, str]]: 日期范围 (start_date, end_date)
        """
        pass

    def _extract_symbol_from_path(self, file_path: Path) -> str | None:
        """从文件路径提取标的代码(兼容方法)

        Args:
            file_path: 文件路径

        Returns:
            Optional[str]: 标的代码
        """
        try:
            # 通用提取逻辑: 从文件名提取
            filename = file_path.stem
            # 假设文件名格式为 symbol_xxx 或 symbol.xxx
            parts = filename.replace(".", "_").split("_")
            return parts[0] if parts else None
        except Exception:
            return None

    def _calculate_metadata(self) -> dict[str, Any]:
        """计算元数据(兼容方法)

        Returns:
            Dict[str, Any]: 计算的元数据
        """
        return self.get_metadata(force_refresh=True)

    def _is_cache_valid(self) -> bool:
        """检查缓存是否有效(兼容方法)

        Returns:
            bool: 缓存是否有效
        """
        cache_key = f"metadata_{self.data_type}"
        if cache_key not in self._cache:
            return False

        cached_data = self._cache[cache_key]
        age = (datetime.now() - cached_data["timestamp"]).seconds
        return age < 3600  # 1小时有效期

    # ==================== 配置管理 ====================

    def get_config(self) -> dict[str, Any]:
        """获取配置(兼容接口)

        Returns:
            Dict[str, Any]: 配置信息
        """
        return self._config.copy()

    def set_config(self, config: dict[str, Any]) -> None:
        """设置配置(兼容接口)

        Args:
            config: 配置信息
        """
        self._config.update(config)
        self.logger.info(f"配置已更新: {list(config.keys())}")

    # ==================== 缓存管理 ====================

    def clear_cache(self) -> None:
        """清理缓存(兼容接口)"""
        self._cache.clear()
        # 同时清理统一服务的相关缓存
        self.unified_service.clear_cache(self.data_type)

        self.audit_logger.log(
            stage="meta_manager_adapter", event="clear_cache", data={"data_type": self.data_type}
        )

        self.logger.info("缓存已清理")

    def get_cache_info(self) -> dict[str, Any]:
        """获取缓存信息(兼容接口)

        Returns:
            Dict[str, Any]: 缓存信息
        """
        cache_info = {
            "local_cache_entries": len(self._cache),
            "local_cache_keys": list(self._cache.keys()),
        }

        # 获取统一服务的缓存统计
        try:
            unified_cache_stats = self.unified_service.get_cache_stats()
            cache_info.update(
                {
                    "unified_cache_entries": unified_cache_stats.memory_entries
                    + unified_cache_stats.disk_entries,
                    "unified_cache_hit_rate": unified_cache_stats.hit_rate,
                    "unified_cache_size": unified_cache_stats.total_memory_size
                    + unified_cache_stats.total_disk_size,
                }
            )
        except Exception as e:
            cache_info["unified_cache_error"] = str(e)

        return cache_info


class StockDataMetaManagerAdapter(MetaManagerAdapterBase):
    """股票数据MetaManager适配器"""

    def __init__(self, unified_service: UnifiedDataAccessService = None):
        super().__init__("stock_data", unified_service)

    def extract_date_from_file(self, file_path: str) -> tuple[str, str] | None:
        """从股票数据文件提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            Optional[Tuple[str, str]]: 日期范围
        """
        try:
            # 委托给统一服务的日期提取逻辑
            return self.unified_service._extract_date_range_from_file(
                Path(file_path), self.data_type
            )
        except Exception as e:
            self.logger.warning(f"提取日期失败 {file_path}: {e}")
            return None


class StockFundamentalDataMetaManagerAdapter(MetaManagerAdapterBase):
    """股票基本面数据MetaManager适配器"""

    def __init__(self, unified_service: UnifiedDataAccessService = None):
        super().__init__("stock_fundamental_data", unified_service)

    def extract_date_from_file(self, file_path: str) -> tuple[str, str] | None:
        """从基本面数据文件提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            Optional[Tuple[str, str]]: 日期范围
        """
        try:
            # 基本面数据通常是季度或年度数据
            return self.unified_service._extract_date_range_from_file(
                Path(file_path), self.data_type
            )
        except Exception as e:
            self.logger.warning(f"提取日期失败 {file_path}: {e}")
            return None


class FundDataMetaManagerAdapter(MetaManagerAdapterBase):
    """基金数据MetaManager适配器"""

    def __init__(self, unified_service: UnifiedDataAccessService = None):
        super().__init__("fund_data", unified_service)

    def extract_date_from_file(self, file_path: str) -> tuple[str, str] | None:
        """从基金数据文件提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            Optional[Tuple[str, str]]: 日期范围
        """
        try:
            return self.unified_service._extract_date_range_from_file(
                Path(file_path), self.data_type
            )
        except Exception as e:
            self.logger.warning(f"提取日期失败 {file_path}: {e}")
            return None


class MetaManagerFactoryAdapter:
    """MetaManagerFactory兼容适配器

    适配原MetaManagerFactory的行为, 使其能够返回适配器实例.
    """

    def __init__(self, unified_service: UnifiedDataAccessService = None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()

        self.unified_service = unified_service or UnifiedDataAccessService()

        # 注册适配器映射
        self._adapter_registry = {
            "stock_data": StockDataMetaManagerAdapter,
            "stock_fundamental_data": StockFundamentalDataMetaManagerAdapter,
            "fund_data": FundDataMetaManagerAdapter,
        }

        # 适配器实例缓存
        self._adapter_instances = {}

        self.logger.info("MetaManagerFactory适配器初始化完成")

    def get_manager(self, data_type: str) -> MetaManagerAdapterBase | None:
        """获取MetaManager适配器(兼容接口)

        Args:
            data_type: 数据类型

        Returns:
            Optional[MetaManagerAdapterBase]: MetaManager适配器实例
        """
        try:
            # 检查缓存
            if data_type in self._adapter_instances:
                return self._adapter_instances[data_type]

            # 创建新的适配器实例
            if data_type in self._adapter_registry:
                adapter_class = self._adapter_registry[data_type]
                adapter = adapter_class(self.unified_service)
                self._adapter_instances[data_type] = adapter

                self.audit_logger.log(
                    stage="meta_manager_factory_adapter",
                    event="get_manager",
                    data={"data_type": data_type, "adapter_class": adapter_class.__name__},
                )

                return adapter
            else:
                self.logger.warning(f"未找到数据类型 {data_type} 的适配器")
                return None

        except Exception as e:
            self.logger.error(f"获取MetaManager适配器失败 {data_type}: {e}")
            return None

    def get_all_managers(self) -> dict[str, MetaManagerAdapterBase]:
        """获取所有MetaManager适配器(兼容接口)

        Returns:
            Dict[str, MetaManagerAdapterBase]: 所有适配器实例
        """
        managers = {}

        for data_type in self._adapter_registry.keys():
            manager = self.get_manager(data_type)
            if manager:
                managers[data_type] = manager

        return managers

    def register_adapter(self, data_type: str, adapter_class: type) -> None:
        """注册新的适配器类

        Args:
            data_type: 数据类型
            adapter_class: 适配器类
        """
        self._adapter_registry[data_type] = adapter_class

        # 清理已缓存的实例
        if data_type in self._adapter_instances:
            del self._adapter_instances[data_type]

        self.logger.info(f"已注册适配器: {data_type} -> {adapter_class.__name__}")

    def get_supported_data_types(self) -> list[str]:
        """获取支持的数据类型列表

        Returns:
            List[str]: 支持的数据类型
        """
        return list(self._adapter_registry.keys())

    def clear_cache(self) -> None:
        """清理所有适配器缓存"""
        for adapter in self._adapter_instances.values():
            adapter.clear_cache()

        self.unified_service.clear_cache()

        self.audit_logger.log(
            stage="meta_manager_factory_adapter",
            event="clear_cache",
            data={"adapters_count": len(self._adapter_instances)},
        )

        self.logger.info("所有适配器缓存已清理")

    def validate_adapters(self) -> dict[str, Any]:
        """验证所有适配器

        Returns:
            Dict[str, Any]: 验证结果
        """
        validation_result = {
            "success": True,
            "adapters": {},
            "summary": {
                "total_adapters": len(self._adapter_registry),
                "working_adapters": 0,
                "failed_adapters": 0,
            },
        }

        for data_type in self._adapter_registry.keys():
            try:
                adapter = self.get_manager(data_type)
                if adapter:
                    # 测试基本功能
                    metadata = adapter.get_metadata()
                    data_dir = adapter.get_data_directory()

                    validation_result["adapters"][data_type] = {
                        "status": "working",
                        "metadata_symbols": metadata.get("total_symbols", 0),
                        "metadata_files": metadata.get("total_files", 0),
                        "data_directory": data_dir,
                    }
                    validation_result["summary"]["working_adapters"] += 1
                else:
                    validation_result["adapters"][data_type] = {
                        "status": "failed",
                        "error": "Failed to create adapter instance",
                    }
                    validation_result["summary"]["failed_adapters"] += 1

            except Exception as e:
                validation_result["adapters"][data_type] = {"status": "failed", "error": str(e)}
                validation_result["summary"]["failed_adapters"] += 1

        if validation_result["summary"]["failed_adapters"] > 0:
            validation_result["success"] = False

        return validation_result


# ==================== 工厂方法 ====================


def create_meta_manager_factory_adapter(
    unified_service: UnifiedDataAccessService = None,
) -> MetaManagerFactoryAdapter:
    """创建MetaManagerFactory适配器

    Args:
        unified_service: 可选的统一数据访问服务实例

    Returns:
        MetaManagerFactoryAdapter: 适配器实例
    """
    return MetaManagerFactoryAdapter(unified_service)


def get_legacy_meta_manager_factory() -> MetaManagerFactoryAdapter:
    """获取遗留MetaManagerFactory接口

    为了完全向后兼容, 提供一个全局的适配器实例.

    Returns:
        MetaManagerFactoryAdapter: 适配器实例
    """
    # 使用单例模式确保一致性
    if not hasattr(get_legacy_meta_manager_factory, "_instance"):
        get_legacy_meta_manager_factory._instance = MetaManagerFactoryAdapter()

    return get_legacy_meta_manager_factory._instance


# ==================== 兼容性辅助函数 ====================


def create_adapter_for_data_type(
    data_type: str, unified_service: UnifiedDataAccessService = None
) -> MetaManagerAdapterBase | None:
    """为指定数据类型创建适配器

    Args:
        data_type: 数据类型
        unified_service: 可选的统一数据访问服务实例

    Returns:
        Optional[MetaManagerAdapterBase]: 适配器实例
    """
    factory = MetaManagerFactoryAdapter(unified_service)
    return factory.get_manager(data_type)


def migrate_meta_manager_usage(original_manager_code: str) -> str:
    """迁移MetaManager使用代码的辅助函数

    Args:
        original_manager_code: 原始代码

    Returns:
        str: 迁移后的代码建议
    """
    migration_suggestions = [
        "# 原始代码迁移建议:",
        "# 1. 将 MetaManagerFactory() 替换为 get_legacy_meta_manager_factory()",
        "# 2. 所有接口保持不变, 但底层使用统一数据访问服务",
        "# 3. 可以通过 adapter.get_unified_service() 访问底层统一服务",
        "# 4. 建议逐步迁移到直接使用 UnifiedDataAccessService",
        "",
        "# 示例迁移:",
        "# 原始: factory = MetaManagerFactory()",
        "# 迁移: factory = get_legacy_meta_manager_factory()",
        "",
        "# 原始: manager = factory.get_manager('stock_data')",
        "# 迁移: manager = factory.get_manager('stock_data')  # 接口不变",
        "",
        "# 新增: unified_service = manager.unified_service  # 访问底层服务",
    ]

    return "\n".join(migration_suggestions)
