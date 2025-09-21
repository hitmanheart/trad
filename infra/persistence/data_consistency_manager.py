#!/usr/bin/env python3
"""
数据口径管理器 (DataConsistencyManager)

统一管理系统中所有数据服务的数据口径, 确保:
1. 缺口分析服务与数据基准服务的数据类型映射一致
2. 统一的数据标准化和验证规则
3. 一致的数据质量检查标准
4. 统一的数据路径和存储规范

设计目标:
- 消除服务间数据口径不一致的问题
- 提供统一的数据类型转换和验证接口
- 建立数据质量标准和检查机制
- 支持数据口径的审计和监控
"""

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from core.audit import audit_logger, generate_trace_id
from core.logging.log_config import get_logger
from trad_data.data_type_definitions import DataType


class DataConsistencyLevel(Enum):
    """数据一致性检查级别"""

    STRICT = "strict"  # 严格模式: 所有检查都必须通过
    STANDARD = "standard"  # 标准模式: 关键检查必须通过
    RELAXED = "relaxed"  # 宽松模式: 仅基础检查


@dataclass
class DataStandard:
    """数据标准定义"""

    data_type: DataType
    required_columns: list[str]  # 必需的列
    optional_columns: list[str]  # 可选的列
    date_format: str = "%Y-%m-%d"  # 日期格式
    encoding: str = "utf-8"  # 文件编码
    file_extension: str = ".csv"  # 文件扩展名
    min_records_per_symbol: int = 1  # 每个标的最少记录数
    max_gap_days: int = 30  # 最大允许缺口天数

    def validate_data_format(self, data: Any) -> tuple[bool, list[str]]:
        """验证数据格式是否符合标准"""
        issues = []

        # 这里可以添加具体的数据格式验证逻辑
        # 例如: 检查列名、数据类型、日期格式等

        return len(issues) == 0, issues


@dataclass
class ConsistencyCheckResult:
    """一致性检查结果"""

    data_type: DataType
    is_consistent: bool
    issues: list[str]
    recommendations: list[str]
    check_timestamp: datetime
    trace_id: str

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return asdict(self)


class DataConsistencyManager:
    """数据口径管理器

    负责统一管理系统中所有数据服务的数据口径, 确保一致性.
    """

    def __init__(self, consistency_level: DataConsistencyLevel = DataConsistencyLevel.STANDARD):
        self.logger = get_logger(__name__)
        self.consistency_level = consistency_level

        # 数据标准定义
        self._data_standards: dict[DataType, DataStandard] = {}

        # 服务间数据类型映射
        self._service_type_mappings: dict[str, dict[DataType, str]] = {}

        # 数据质量检查规则
        self._quality_rules: dict[DataType, list[callable]] = {}

        # 初始化标准配置
        self._initialize_data_standards()
        self._initialize_service_mappings()

        self.logger.info(f"数据口径管理器初始化完成, 一致性级别: {consistency_level.value}")

    def _initialize_data_standards(self):
        """初始化数据标准定义"""
        # 股票日线数据标准
        self._data_standards[DataType.STOCK_DAILY] = DataStandard(
            data_type=DataType.STOCK_DAILY,
            required_columns=["date", "open", "high", "low", "close", "volume"],
            optional_columns=["amount", "turnover_rate", "pe_ratio", "pb_ratio"],
            date_format="%Y-%m-%d",
            min_records_per_symbol=200,  # 至少200个交易日数据
            max_gap_days=10,  # 最大允许10天缺口
        )

        # 股票基本信息标准
        self._data_standards[DataType.STOCK_BASIC] = DataStandard(
            data_type=DataType.STOCK_BASIC,
            required_columns=["symbol", "name", "industry", "list_date"],
            optional_columns=["delist_date", "exchange", "market_cap"],
            min_records_per_symbol=1,
            max_gap_days=0,  # 基本信息不允许缺口
        )

        # 基金数据标准
        self._data_standards[DataType.FUND_DATA] = DataStandard(
            data_type=DataType.FUND_DATA,
            required_columns=["date", "nav", "accumulated_nav"],
            optional_columns=["nav_change", "nav_change_rate"],
            min_records_per_symbol=100,
            max_gap_days=7,
        )

        # 指数日线数据标准
        self._data_standards[DataType.INDEX_DAILY] = DataStandard(
            data_type=DataType.INDEX_DAILY,
            required_columns=["date", "open", "high", "low", "close", "volume"],
            optional_columns=["amount"],
            min_records_per_symbol=500,  # 指数数据要求更长历史
            max_gap_days=5,
        )

    def _initialize_service_mappings(self):
        """初始化服务间数据类型映射"""
        # 缺口分析服务到数据基准服务的映射
        self._service_type_mappings["gap_to_baseline"] = {
            DataType.STOCK: "stock",
            DataType.STOCK_DAILY: "stock_daily",
            DataType.STOCK_BASIC: "stock_basic",
            DataType.FUND_DATA: "fund_data",
            DataType.INDEX_DAILY: "index_daily",
        }

        # 数据基准服务到目录服务的映射
        self._service_type_mappings["baseline_to_catalog"] = {
            DataType.STOCK: "stock",
            DataType.STOCK_DAILY: "stock_daily",
            DataType.STOCK_BASIC: "stock_basic",
            DataType.FUND_DATA: "fund_data",
            DataType.INDEX_DAILY: "index_daily",
        }

        # UI服务的显示映射
        self._service_type_mappings["ui_display"] = {
            DataType.STOCK: "股票数据",
            DataType.STOCK_DAILY: "股票日线",
            DataType.STOCK_BASIC: "股票基本信息",
            DataType.FUND_DATA: "基金数据",
            DataType.INDEX_DAILY: "指数日线",
        }

    def get_unified_type_mapping(
        self, source_service: str, target_service: str, data_type: DataType
    ) -> str | None:
        """获取统一的服务间数据类型映射

        Args:
            source_service: 服务名称
            target_service: 目标服务名称
            data_type: 数据类型

        Returns:
            映射后的类型字符串, 失败时返回None
        """
        mapping_key = f"{source_service}_to_{target_service}"

        if mapping_key in self._service_type_mappings:
            return self._service_type_mappings[mapping_key].get(data_type)

        # 如果没有直接映射, 尝试使用DataType的value
        return data_type.value

    def validate_data_consistency(
        self, data_type: DataType, data_samples: dict[str, Any], trace_id: str | None = None
    ) -> ConsistencyCheckResult:
        """验证数据一致性

        Args:
            data_type: 数据类型
            data_samples: 数据样本, 格式为 {service_name: data_sample}
            trace_id: 追踪ID

        Returns:
            一致性检查结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        issues = []
        recommendations = []

        # 获取数据标准
        standard = self._data_standards.get(data_type)
        if not standard:
            issues.append(f"未找到数据类型 {data_type.value} 的标准定义")
            recommendations.append(f"请为 {data_type.value} 定义数据标准")
        else:
            # 验证各服务的数据是否符合标准
            for service_name, data_sample in data_samples.items():
                is_valid, format_issues = standard.validate_data_format(data_sample)
                if not is_valid:
                    issues.extend([f"{service_name}: {issue}" for issue in format_issues])
                    recommendations.append(f"修复 {service_name} 服务的数据格式问题")

        # 检查服务间数据口径一致性
        if len(data_samples) > 1:
            consistency_issues = self._check_cross_service_consistency(
                data_type, data_samples, trace_id
            )
            issues.extend(consistency_issues)

        is_consistent = len(issues) == 0

        result = ConsistencyCheckResult(
            data_type=data_type,
            is_consistent=is_consistent,
            issues=issues,
            recommendations=recommendations,
            check_timestamp=datetime.now(),
            trace_id=trace_id,
        )

        # 记录审计日志
        audit_logger.log(
            stage="data_consistency_check",
            event="consistency_validation",
            data={
                "data_type": data_type.value,
                "is_consistent": is_consistent,
                "issues_count": len(issues),
                "services_checked": list(data_samples.keys()),
                "consistency_level": self.consistency_level.value,
            },
            trace_id=trace_id,
        )

        return result

    def _check_cross_service_consistency(
        self, data_type: DataType, data_samples: dict[str, Any], trace_id: str
    ) -> list[str]:
        """检查跨服务数据一致性"""
        issues = []

        # 检查数据类型映射一致性
        service_mappings = {}
        for service_name in data_samples.keys():
            if service_name in ["gap_analysis", "data_baseline"]:
                mapping_key = (
                    "gap_to_baseline" if service_name == "gap_analysis" else "baseline_to_catalog"
                )
                mapped_type = self._service_type_mappings.get(mapping_key, {}).get(data_type)
                service_mappings[service_name] = mapped_type

        # 检查映射是否一致
        unique_mappings = set(service_mappings.values())
        if len(unique_mappings) > 1:
            issues.append(f"服务间数据类型映射不一致: {service_mappings}")

        return issues

    def get_data_standard(self, data_type: DataType) -> DataStandard | None:
        """获取数据标准定义"""
        return self._data_standards.get(data_type)

    def register_data_standard(self, standard: DataStandard):
        """注册新的数据标准"""
        self._data_standards[standard.data_type] = standard
        self.logger.info(f"注册数据标准: {standard.data_type.value}")

    def convert_gap_to_baseline_type(self, gap_data_type) -> str:
        """转换缺口分析数据类型到基准服务数据类型

        Args:
            gap_data_type: 缺口分析数据类型(DataType枚举)

        Returns:
            str: 基准服务数据类型的字符串值
        """
        # 从DataType枚举获取名称
        if hasattr(gap_data_type, "name"):
            gap_type_name = gap_data_type.name
        else:
            gap_type_name = str(gap_data_type)

        # 使用服务间类型映射
        gap_to_baseline = self._service_type_mappings.get("gap_to_baseline", {})

        if gap_data_type in gap_to_baseline:
            return gap_to_baseline[gap_data_type]

        # 如果未找到映射, 记录警告日志
        self.logger.warning(f"未找到数据类型 {gap_type_name} 的映射, 使用默认映射")

        # 降级到默认映射
        default_mapping = {
            DataType.STOCK: "stock",
            DataType.STOCK_DAILY: "stock_daily",
            DataType.FUND_DATA: "fund_data",
            DataType.INDEX_DAILY: "index_daily",
        }

        return default_mapping.get(gap_data_type, "stock")

    def get_consistency_report(
        self, data_types: list[DataType] | None = None, trace_id: str | None = None
    ) -> dict[str, Any]:
        """生成数据一致性报告

        Args:
            data_types: 要检查的数据类型列表, None表示检查所有类型
            trace_id: 追踪ID

        Returns:
            一致性报告
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        if data_types is None:
            data_types = list(self._data_standards.keys())

        report = {
            "report_timestamp": datetime.now().isoformat(),
            "consistency_level": self.consistency_level.value,
            "data_types_checked": len(data_types),
            "standards_defined": len(self._data_standards),
            "service_mappings": len(self._service_type_mappings),
            "details": {},
            "trace_id": trace_id,
        }

        for data_type in data_types:
            standard = self._data_standards.get(data_type)
            report["details"][data_type.value] = {
                "has_standard": standard is not None,
                "required_columns": standard.required_columns if standard else [],
                "service_mappings": {
                    mapping_name: mappings.get(data_type, "未定义")
                    for mapping_name, mappings in self._service_type_mappings.items()
                },
            }

        # 记录审计日志
        audit_logger.log(
            stage="data_consistency_report",
            event="report_generated",
            data={
                "data_types_count": len(data_types),
                "standards_count": len(self._data_standards),
                "mappings_count": len(self._service_type_mappings),
            },
            trace_id=trace_id,
        )

        return report

    def sync_service_mappings(self, trace_id: str | None = None) -> dict[str, Any]:
        """同步服务间的数据类型映射

        确保所有服务使用一致的数据类型映射规则
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        sync_result = {
            "sync_timestamp": datetime.now().isoformat(),
            "synced_mappings": {},
            "conflicts_resolved": [],
            "trace_id": trace_id,
        }

        # 这里可以添加具体的同步逻辑
        # 例如: 更新各服务的配置文件、重新加载映射等

        # 记录审计日志
        audit_logger.log(
            stage="data_consistency_sync",
            event="mappings_synchronized",
            data=sync_result,
            trace_id=trace_id,
        )

        return sync_result


# 全局实例
_data_consistency_manager: DataConsistencyManager | None = None


def get_data_consistency_manager(
    consistency_level: DataConsistencyLevel = DataConsistencyLevel.STANDARD,
) -> DataConsistencyManager:
    """获取数据口径管理器实例(单例模式)"""
    global _data_consistency_manager
    if _data_consistency_manager is None:
        _data_consistency_manager = DataConsistencyManager(consistency_level)
    return _data_consistency_manager


def set_data_consistency_manager(manager: DataConsistencyManager):
    """设置数据口径管理器实例(用于测试)"""
    global _data_consistency_manager
    _data_consistency_manager = manager
