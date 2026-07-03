"""统一数据访问服务
提供统一的数据访问接口。
"""

import hashlib
import uuid
from pathlib import Path
from typing import Any

from zinfra.base.audit import AuditAction, audit_logger
from zinfra.logging.log_config import get_logger

# 创建标准logger用于错误日志
logger = get_logger(__name__)


class SymbolDataStatus:
    """符号数据状态类"""

    def __init__(
        self,
        success: bool,
        data_type: str,
        refreshed_files: int,
        total_files: int,
        error: str | None = None,
    ) -> None:
        self.success = success
        self.data_type = data_type
        self.refreshed_files = refreshed_files
        self.total_files = total_files
        self.error = error

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "success": self.success,
            "data_type": self.data_type,
            "refreshed_files": self.refreshed_files,
            "total_files": self.total_files,
            "error": self.error,
        }


class UnifiedDataEntry:
    """统一数据条目类"""

    def __init__(
        self,
        symbol: str,
        date_start: str,
        date_end: str,
        records: int,
        file_path: str,
        file_size: int,
    ) -> None:
        self.symbol = symbol
        self.date_start = date_start
        self.date_end = date_end
        self.records = records
        self.file_path = file_path
        self.file_size = file_size

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "symbol": self.symbol,
            "date_start": self.date_start,
            "date_end": self.date_end,
            "records": self.records,
            "file_path": self.file_path,
            "file_size": self.file_size,
        }


class UnifiedDataAccessService:
    """统一数据访问服务"""

    def __init__(self, cache_manager: object | None = None) -> None:
        """初始化统一数据访问服务"""
        self.cache_manager = cache_manager
        self.logger = logger  # 使用标准logger而不是audit_logger

    def get_registered_data_types(self) -> list[str]:
        """获取已注册的数据类型列表

        Returns:
            已注册的数据类型字符串列表

        """
        try:
            # 集成数据治理注册表
            from zinfra.governance.data_governance_registry import DataGovernanceManager

            # 获取数据治理管理器实例（如果存在）
            governance_manager = getattr(self, "_governance_manager", None)
            if governance_manager is None:
                # 创建默认实例
                governance_manager = DataGovernanceManager()
                self._governance_manager = governance_manager

            # 获取已注册的数据类型
            registered_types = governance_manager.get_all_registered_data_types()
            return [data_type.value for data_type in registered_types]

        except ImportError:
            logger.warning("数据治理注册表模块未找到，返回空列表")
            return []
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("获取已注册数据类型失败: %s", e)
            return []

    def get_supported_data_types(self) -> list[str]:
        """获取支持的数据类型

        Args:
            data_type: 数据类型

        Returns:
            匹配的条目列表

        """
        return self.get_registered_data_types()

    def get_coverage_info(self, data_type: str, symbols: list[str] | None = None) -> dict[str, Any]:
        """获取数据覆盖信息

        Args:
            data_type: 数据类型
            symbols: 选择的股票列表，如果提供则只返回这些股票的覆盖信息

        Returns:
            数据覆盖信息

        """
        # TODO: 实现获取数据覆盖信息的逻辑
        return {
            "total_entries": 0,
            "coverage_symbols": 0,
        }

    def get_data_coverage_info(self, data_type: str) -> dict[str, Any]:
        """获取数据覆盖信息

        Args:
            data_type: 数据类型字符串

        Returns:
            包含数据覆盖信息的字典

        """
        try:
            from share.types import DataType
            from zinfra.governance.data_governance_registry import DataGovernanceManager

            # 转换数据类型
            try:
                dt = DataType.from_string(data_type)
            except ValueError:
                self.logger.warning("未知的数据类型: %s", data_type)
                return {
                    "data_type": data_type,
                    "status": "unknown",
                    "error": f"未知的数据类型: {data_type}",
                }

            # 获取数据治理管理器实例
            governance_manager = getattr(self, "_governance_manager", None)
            if governance_manager is None:
                governance_manager = DataGovernanceManager()
                self._governance_manager = governance_manager

            # 获取注册信息
            registry_entry = governance_manager.get_tushare_registry_entry(dt)
            if registry_entry is None:
                return {
                    "data_type": data_type,
                    "status": "not_registered",
                    "error": f"数据类型 {data_type} 未注册",
                }

            # 获取消费者信息
            consumers = governance_manager.get_consumers_by_data_type(dt)
            consumer_info = []
            for consumer in consumers:
                requirement = consumer.consumer.data_requirements.get(dt.value)
                requirement_value = getattr(requirement, "value", None)
                consumer_info.append(
                    {
                        "consumer_id": consumer.consumer.consumer_id,
                        "consumer_name": consumer.consumer.consumer_name,
                        "consumer_type": consumer.consumer.consumer_type.value,
                        "priority": str(
                            requirement_value if requirement_value is not None else requirement or "unknown"
                        ),
                        "usage_pattern": consumer.usage_pattern,
                        # 修正：使用usage_pattern而不是usage_patterns
                    }
                )

            # 构建覆盖信息
            coverage_info = {
                "data_type": data_type,
                "status": "registered",
                "api_info": {
                    "api_name": registry_entry.api_info.api_name,
                    "description": registry_entry.api_info.description,
                    "output_fields": registry_entry.api_info.output_fields,
                    "rate_limit": registry_entry.api_info.rate_limit,
                    "points_cost": registry_entry.api_info.points_cost,
                },
                "governance_info": {
                    "priority": registry_entry.priority.value,
                    "frequency": registry_entry.frequency.value,
                    "standard_fields": registry_entry.standard_fields,
                    "field_mapping": registry_entry.field_mapping,
                    "quality_rules": registry_entry.quality_rules,
                },
                "consumers": consumer_info,
                "consumer_count": len(consumers),
            }

            return coverage_info

        except ImportError:
            self.logger.warning("数据治理注册表模块未找到")
            return {
                "data_type": data_type,
                "status": "service_unavailable",
                "error": "数据治理服务不可用",
            }
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取数据覆盖信息失败: %s", e)
            return {
                "data_type": data_type,
                "status": "error",
                "error": str(e),
            }

    def initialize_governance_system(self) -> dict[str, Any]:
        """初始化数据治理系统

        Returns:
            初始化结果信息

        """
        try:
            from zinfra.governance.consumer_registry_initializer import ConsumerRegistryInitializer
            from zinfra.governance.data_governance_registry import DataGovernanceManager
            from zinfra.governance.tushare_data_initializer import TushareDataInitializer

            governance_manager = DataGovernanceManager()
            self._governance_manager = governance_manager

            # 初始化Tushare数据类型
            tushare_initializer = TushareDataInitializer(governance_manager)
            tushare_initializer.initialize_all_data_types()

            # 初始化消费者注册表
            consumer_initializer = ConsumerRegistryInitializer(governance_manager)
            consumer_initializer.initialize_all_consumers()

            # 获取初始化统计信息
            registered_data_types = governance_manager.get_registered_data_types()
            registered_consumers = governance_manager.get_all_consumers()

            ai_role_count = len(
                [c for c in registered_consumers if c.consumer.consumer_type.value == "ai_role"]
            )
            system_component_count = len(
                [
                    c
                    for c in registered_consumers
                    if c.consumer.consumer_type.value == "system_component"
                ]
            )

            result = {
                "status": "success",
                "initialized_data_types": len(registered_data_types),
                "data_types": [dt.value for dt in registered_data_types],
                "initialized_consumers": len(registered_consumers),
                "ai_roles": ai_role_count,
                "system_components": system_component_count,
                "consumer_details": [
                    {
                        "id": c.consumer.consumer_id,
                        "name": c.consumer.consumer_name,
                        "type": c.consumer.consumer_type.value,
                        "data_requirements_count": len(c.consumer.data_requirements),
                    }
                    for c in registered_consumers
                ],
            }

            self.logger.info("数据治理系统初始化完成: %s", result)
            return result

        except ImportError as e:
            self.logger.error("无法导入数据治理模块: %s", e)
            return {
                "status": "error",
                "error": "数据治理模块不可用",
                "details": str(e),
            }
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("数据治理系统初始化失败: %s", e)
            return {
                "status": "error",
                "error": str(e),
            }

    def get_governance_summary(self) -> dict[str, Any]:
        """获取数据治理系统概览

        Returns:
            治理系统概览信息

        """
        try:
            from share.types import DataType
            from zinfra.governance.data_governance_registry import DataGovernanceManager

            # 获取数据治理管理器实例
            governance_manager = getattr(self, "_governance_manager", None)
            if governance_manager is None:
                governance_manager = DataGovernanceManager()
                self._governance_manager = governance_manager

            # 获取注册的数据类型
            registered_data_types = governance_manager.get_registered_data_types()

            # 获取所有消费者
            all_consumers = governance_manager.get_all_consumers()

            # 按类型分组消费者
            ai_roles = [c for c in all_consumers if c.consumer.consumer_type.value == "ai_role"]
            system_components = [
                c for c in all_consumers if c.consumer.consumer_type.value == "system_component"
            ]

            # 统计数据需求优先级分布
            priority_stats = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
            for consumer in all_consumers:
                for priority in consumer.consumer.data_requirements.values():
                    priority_value = priority.value if hasattr(priority, "value") else str(priority)
                    if priority_value in priority_stats:
                        priority_stats[priority_value] += 1

            # 统计最受欢迎的数据类型
            data_type_usage: dict[str, int] = {}
            for consumer in all_consumers:
                for data_type in consumer.consumer.data_requirements.keys():
                    data_type_value = (
                        data_type.value if hasattr(data_type, "value") else str(data_type)
                    )
                    data_type_usage[data_type_value] = data_type_usage.get(data_type_value, 0) + 1

            # 排序获取Top 5
            top_data_types = sorted(data_type_usage.items(), key=lambda x: x[1], reverse=True)[:5]

            summary = {
                "status": "active",
                "data_types": {
                    "total": len(registered_data_types),
                    "registered": [dt.value for dt in registered_data_types],
                },
                "consumers": {
                    "total": len(all_consumers),
                    "ai_roles": len(ai_roles),
                    "system_components": len(system_components),
                    "ai_role_list": [c.consumer.consumer_id for c in ai_roles],
                    "system_component_list": [c.consumer.consumer_id for c in system_components],
                },
                "priority_distribution": priority_stats,
                "top_data_types": top_data_types,
                "governance_health": {
                    "coverage_rate": len(registered_data_types) / max(len(DataType), 1) * 100,
                    "consumer_engagement": len(all_consumers) > 0,
                    "data_usage_balance": len(top_data_types) > 0,
                },
            }

            return summary

        except ImportError as e:
            self.logger.error("无法导入数据治理模块: %s", e)
            return {
                "status": "error",
                "error": "数据治理模块不可用",
            }
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取治理系统概览失败: %s", e)
            return {
                "status": "error",
                "error": str(e),
            }

    def get_symbol_data_status(self, symbol: str, data_type: str) -> SymbolDataStatus:
        """获取符号数据状态"""
        trace_id = str(uuid.uuid4())
        try:
            audit_logger.log(
                AuditAction.ACCESS,
                "data_access",
                trace_id=trace_id,
                event="refresh_data_index_start",
            )
            # TODO: 实现获取符号数据状态的逻辑
            return SymbolDataStatus(
                success=True,
                data_type=data_type,
                refreshed_files=0,
                total_files=0,
                error=None,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            # 处理异常情况
            return SymbolDataStatus(
                success=False,
                data_type=data_type,
                refreshed_files=0,
                total_files=0,
                error=str(e),
            )

    def _ensure_fresh_index(self, data_type: str) -> None:
        """确保索引是最新的"""
        # TODO: 实现索引刷新逻辑

    def _extract_symbol_from_filename(self, filename: str, data_type: str) -> str | None:
        """工具"""
        # 提取下划线前的部分
        # 检查是否为 000001.SZ 格式
        symbol_part = filename.split("_")[0]  # 提取下划线前的部分
        if (
            symbol_part.endswith((".SH", ".SZ"))
            and len(symbol_part) == 8
            and symbol_part[2:].isdigit()
        ):
            return symbol_part
        return None

    def _calculate_file_hash(self, file_path: str) -> str:
        """计算文件哈希"""
        hasher = hashlib.md5()
        try:
            with open(file_path, "rb") as f:
                for chunk in iter(lambda: f.read(4096), b""):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except (OSError, TypeError, ValueError) as e:
            self.logger.error("计算文件哈希失败: %s", e)
            return ""

    def _calculate_quality_score(self, file_path: Path, data_type: str) -> float:
        """工具"""
        # TODO: 实现质量评分计算逻辑
        return 0.0


class _UnifiedDataServiceHolder:
    service: UnifiedDataAccessService | None = None


_UNIFIED_DATA_SERVICE_HOLDER = _UnifiedDataServiceHolder()


def set_unified_data_service(service: UnifiedDataAccessService) -> None:
    """设置全局统一数据访问服务实例"""
    _UNIFIED_DATA_SERVICE_HOLDER.service = service
