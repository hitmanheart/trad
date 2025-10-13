"""覆盖率分析配置契约

定义覆盖率分析服务的配置规范，确保配置的一致性和可扩展性。
"""

from dataclasses import dataclass, field
from typing import Any

from .coverage_analysis_contract import CoverageAccuracy


@dataclass
class CoverageAnalysisConfig:
    """覆盖率分析配置类
    
    定义覆盖率分析服务的配置参数，包括准确性级别、缓存设置、
    性能参数等。
    """

    # 基础配置
    accuracy_level: CoverageAccuracy = CoverageAccuracy.ACCURATE
    enable_caching: bool = True
    cache_ttl_seconds: int = 3600  # 1小时

    # 性能配置
    max_symbols_per_batch: int = 100
    max_concurrent_analysis: int = 5
    analysis_timeout_seconds: int = 300  # 5分钟

    # 数据质量配置
    enable_quality_metrics: bool = True
    enable_gap_analysis: bool = True
    quality_score_threshold: float = 0.7
    completeness_threshold: float = 0.8

    # 业务配置
    default_date_range_days: int = 365
    include_weekends: bool = False
    include_holidays: bool = False

    # 日历和基线配置
    calendar_source: str = "default"
    baseline_version: str = "latest"

    # 输出配置
    include_file_paths: bool = True
    include_recommendations: bool = True
    max_gap_details: int = 50

    # 调试和审计配置
    enable_trace_logging: bool = False
    audit_level: str = "standard"  # "minimal", "standard", "detailed"

    # 扩展配置
    custom_parameters: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "accuracy_level": self.accuracy_level.value,
            "enable_caching": self.enable_caching,
            "cache_ttl_seconds": self.cache_ttl_seconds,
            "max_symbols_per_batch": self.max_symbols_per_batch,
            "max_concurrent_analysis": self.max_concurrent_analysis,
            "analysis_timeout_seconds": self.analysis_timeout_seconds,
            "enable_quality_metrics": self.enable_quality_metrics,
            "enable_gap_analysis": self.enable_gap_analysis,
            "quality_score_threshold": self.quality_score_threshold,
            "completeness_threshold": self.completeness_threshold,
            "default_date_range_days": self.default_date_range_days,
            "include_weekends": self.include_weekends,
            "include_holidays": self.include_holidays,
            "calendar_source": self.calendar_source,
            "baseline_version": self.baseline_version,
            "include_file_paths": self.include_file_paths,
            "include_recommendations": self.include_recommendations,
            "max_gap_details": self.max_gap_details,
            "enable_trace_logging": self.enable_trace_logging,
            "audit_level": self.audit_level,
            "custom_parameters": self.custom_parameters,
        }

    @classmethod
    def from_dict(cls, config_dict: dict[str, Any]) -> "CoverageAnalysisConfig":
        """从字典创建配置实例"""
        # 处理枚举类型
        if "accuracy_level" in config_dict:
            if isinstance(config_dict["accuracy_level"], str):
                config_dict["accuracy_level"] = CoverageAccuracy(config_dict["accuracy_level"])

        # 提取自定义参数
        known_fields = {field.name for field in cls.__dataclass_fields__.values()}
        custom_params = {k: v for k, v in config_dict.items() if k not in known_fields}
        filtered_config = {k: v for k, v in config_dict.items() if k in known_fields}

        if custom_params:
            filtered_config["custom_parameters"] = custom_params

        return cls(**filtered_config)

    def validate(self) -> list[str]:
        """验证配置的有效性
        
        Returns:
            验证错误列表，空列表表示配置有效

        """
        errors = []

        if self.cache_ttl_seconds <= 0:
            errors.append("cache_ttl_seconds must be positive")

        if self.max_symbols_per_batch <= 0:
            errors.append("max_symbols_per_batch must be positive")

        if self.max_concurrent_analysis <= 0:
            errors.append("max_concurrent_analysis must be positive")

        if self.analysis_timeout_seconds <= 0:
            errors.append("analysis_timeout_seconds must be positive")

        if not (0.0 <= self.quality_score_threshold <= 1.0):
            errors.append("quality_score_threshold must be between 0.0 and 1.0")

        if not (0.0 <= self.completeness_threshold <= 1.0):
            errors.append("completeness_threshold must be between 0.0 and 1.0")

        if self.default_date_range_days <= 0:
            errors.append("default_date_range_days must be positive")

        if self.max_gap_details < 0:
            errors.append("max_gap_details must be non-negative")

        if self.audit_level not in ["minimal", "standard", "detailed"]:
            errors.append("audit_level must be one of: minimal, standard, detailed")

        return errors

    def get_effective_config(
        self,
        overrides: dict[str, Any] | None = None,
    ) -> "CoverageAnalysisConfig":
        """获取应用覆盖参数后的有效配置
        
        Args:
            overrides: 覆盖参数字典
            
        Returns:
            应用覆盖参数后的新配置实例

        """
        if not overrides:
            return self

        current_dict = self.to_dict()
        current_dict.update(overrides)

        return self.from_dict(current_dict)


# 预定义配置模板
class CoverageAnalysisConfigTemplates:
    """覆盖率分析配置模板"""

    @staticmethod
    def fast_analysis() -> CoverageAnalysisConfig:
        """快速分析配置 - 适用于开发和测试"""
        return CoverageAnalysisConfig(
            accuracy_level=CoverageAccuracy.BASIC,
            enable_quality_metrics=False,
            enable_gap_analysis=False,
            max_symbols_per_batch=50,
            analysis_timeout_seconds=60,
            cache_ttl_seconds=300,  # 5分钟
        )

    @staticmethod
    def production_analysis() -> CoverageAnalysisConfig:
        """生产环境配置 - 平衡准确性和性能"""
        return CoverageAnalysisConfig(
            accuracy_level=CoverageAccuracy.ACCURATE,
            enable_quality_metrics=True,
            enable_gap_analysis=True,
            max_symbols_per_batch=100,
            analysis_timeout_seconds=300,
            cache_ttl_seconds=3600,  # 1小时
            audit_level="standard",
        )

    @staticmethod
    def comprehensive_analysis() -> CoverageAnalysisConfig:
        """全面分析配置 - 最高准确性"""
        return CoverageAnalysisConfig(
            accuracy_level=CoverageAccuracy.ENHANCED,
            enable_quality_metrics=True,
            enable_gap_analysis=True,
            max_symbols_per_batch=50,
            analysis_timeout_seconds=600,  # 10分钟
            cache_ttl_seconds=7200,  # 2小时
            audit_level="detailed",
            enable_trace_logging=True,
        )

    @staticmethod
    def minimal_analysis() -> CoverageAnalysisConfig:
        """最小化配置 - 仅基础功能"""
        return CoverageAnalysisConfig(
            accuracy_level=CoverageAccuracy.BASIC,
            enable_quality_metrics=False,
            enable_gap_analysis=False,
            include_file_paths=False,
            include_recommendations=False,
            max_symbols_per_batch=200,
            analysis_timeout_seconds=30,
            cache_ttl_seconds=1800,  # 30分钟
            audit_level="minimal",
        )
