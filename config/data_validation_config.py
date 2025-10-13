"""数据验证配置"""

from dataclasses import dataclass


@dataclass
class DataValidationConfig:
    """数据验证配置类"""

    # 严格验证开关
    enable_strict_validation: bool = True

    # 覆盖率阈值（0.0-1.0）
    coverage_threshold: float = 0.8

    # 数据时效性阈值（天数）
    data_freshness_threshold_days: int = 3

    # 缺口分析缓存TTL（秒）
    gap_analysis_cache_ttl: int = 3600

    # 是否启用审计日志
    enable_audit_logging: bool = True

    def __post_init__(self):
        """验证配置参数"""
        if not 0.0 <= self.coverage_threshold <= 1.0:
            raise ValueError("coverage_threshold must be between 0.0 and 1.0")

        if self.data_freshness_threshold_days < 0:
            raise ValueError("data_freshness_threshold_days must be non-negative")

        if self.gap_analysis_cache_ttl < 0:
            raise ValueError("gap_analysis_cache_ttl must be non-negative")


# 默认配置实例
default_config = DataValidationConfig()


def get_validation_config() -> DataValidationConfig:
    """获取数据验证配置

    Returns:
        DataValidationConfig: 配置实例

    """
    # 这里可以从环境变量、配置文件等加载配置
    # 目前返回默认配置
    return default_config


def update_validation_config(
    enable_strict_validation: bool | None = None,
    coverage_threshold: float | None = None,
    data_freshness_threshold_days: int | None = None,
    gap_analysis_cache_ttl: int | None = None,
    enable_audit_logging: bool | None = None,
) -> DataValidationConfig:
    """更新验证配置

    Args:
        enable_strict_validation: 是否启用严格验证
        coverage_threshold: 覆盖率阈值
        data_freshness_threshold_days: 数据时效性阈值
        gap_analysis_cache_ttl: 缓存TTL
        enable_audit_logging: 是否启用审计日志

    Returns:
        DataValidationConfig: 更新后的配置

    """
    global default_config

    if enable_strict_validation is not None:
        default_config.enable_strict_validation = enable_strict_validation

    if coverage_threshold is not None:
        default_config.coverage_threshold = coverage_threshold

    if data_freshness_threshold_days is not None:
        default_config.data_freshness_threshold_days = data_freshness_threshold_days

    if gap_analysis_cache_ttl is not None:
        default_config.gap_analysis_cache_ttl = gap_analysis_cache_ttl

    if enable_audit_logging is not None:
        default_config.enable_audit_logging = enable_audit_logging

    return default_config
