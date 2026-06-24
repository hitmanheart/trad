#!/usr/bin/env python3
"""统一数据验证服务接口

定义数据验证的标准接口，支持多种数据源和验证规则
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from share.types.business.data_types import ValidationLevel, ValidationReport
from share.types.validation_types import ValidationResult


class ValidationRule(ABC):
    """验证规则抽象基类。

    统一验证服务会把 DataFrame / dict / list 输入收敛为逐条 record，再调用规则。
    规则只负责校验单条记录并返回 ValidationResult；服务层负责把结果转换为
    ValidationIssue 并补充 data_type / rule_name / priority / record_index 等上下文。
    """

    @abstractmethod
    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """执行验证规则

        Args:
            data: 待验证的单条记录

        Returns:
            ValidationResult: 验证结果

        """

    def get_rule_name(self) -> str:
        """获取规则名称。

        未显式命名的规则默认使用类名，和 UnifiedDataValidationService 的
        注册规则执行语义保持一致。
        """
        return self.__class__.__name__


class ValidationContext:
    """验证上下文"""

    def __init__(
        self,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        symbol: str | None = None,
        file_path: str | None = None,
        **kwargs: object,
    ) -> None:
        self.data_type = data_type
        self.validation_level = validation_level
        self.symbol = symbol
        self.file_path = file_path
        self.extra_params = kwargs


class IUnifiedDataValidationService(ABC):
    """统一数据验证服务接口

    提供标准化的数据验证功能，支持：
    - DataFrame 数据验证
    - 文件路径验证
    - 目录批量验证
    - 可插拔验证规则
    - 验证结果缓存
    - 性能监控
    """

    @abstractmethod
    def validate_dataframe(
        self,
        data: object,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: object,
    ) -> ValidationReport:
        """验证DataFrame数据

        Args:
            data: 待验证的 DataFrame
            data_type: 数据类型
            validation_level: 验证级别
            **kwargs: 其他参数

        Returns:
            ValidationReport: 验证报告

        """

    @abstractmethod
    def validate_file(
        self,
        file_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: object,
    ) -> ValidationReport:
        """验证单个文件

        Args:
            file_path: 文件路径
            data_type: 数据类型
            validation_level: 验证级别
            **kwargs: 其他参数

        Returns:
            ValidationReport: 验证报告

        """

    @abstractmethod
    def validate_directory(
        self,
        directory_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        symbols: list[str] | None = None,
        **kwargs: object,
    ) -> ValidationReport:
        """验证目录下的所有文件

        Args:
            directory_path: 目录路径
            data_type: 数据类型
            validation_level: 验证级别
            symbols: 股票代码列表(可选)
            **kwargs: 其他参数

        Returns:
            ValidationReport: 验证报告

        """

    @abstractmethod
    def register_validation_rule(
        self,
        rule: ValidationRule,
        data_types: list[str],
        priority: int = 100,
    ) -> None:
        """注册验证规则

        Args:
            rule: 验证规则实例
            data_types: 适用的数据类型列表
            priority: 规则优先级(数值越小优先级越高)

        """

    @abstractmethod
    def unregister_validation_rule(
        self,
        rule_name: str,
        data_types: list[str] | None = None,
    ) -> None:
        """注销验证规则

        Args:
            rule_name: 规则名称
            data_types: 数据类型列表，None表示所有类型

        """

    @abstractmethod
    def get_registered_rules(self, data_type: str | None = None) -> dict[str, Any]:
        """获取已注册的验证规则

        Args:
            data_type: 数据类型，None表示所有类型
        Returns:
            dict: 规则信息字典

        """

    @abstractmethod
    def set_validation_level(self, level: ValidationLevel) -> None:
        """设置默认验证级别

        Args:
            level: 验证级别

        """

    @abstractmethod
    def get_validation_level(self) -> ValidationLevel:
        """获取当前验证级别"""

    @abstractmethod
    def clear_cache(self) -> None:
        """清空验证结果缓存"""

    @abstractmethod
    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            dict: 缓存统计信息

        """

    @abstractmethod
    def get_performance_metrics(self) -> dict[str, Any]:
        """获取性能指标

        Returns:
            dict: 性能指标字典，包含验证时间、规则执行次数等

        """

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """健康检查（迁移期桥接）

        说明:
        - 历史链路（例如部分 orchestrator / facade）会依赖 health_check() 获取可序列化
          的健康状态；
        - 该方法不应引入新的业务规则，仅返回当前验证服务自身的可观测状态（例如 status / rules）。

        Returns:
            dict: 健康状态字典，至少包含 status 字段（如 \"healthy\" / \"unhealthy\"）。

        """
