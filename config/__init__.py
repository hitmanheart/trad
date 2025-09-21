"""配置包 - 交易系统的配置管理

提供统一的配置访问接口，包括：
- 配置验证和加载
- 环境特定设置
- 向后兼容性支持

使用方式：
    from config import get_config, get_redis_config, get_database_config

    # 获取完整配置
    config = get_config()

    # 获取特定配置
    redis_config = get_redis_config()
    db_config = get_database_config()
"""

# 导入新的统一配置系统
from .unified_config_v2 import (
    BacktestConfig,
    DatabaseConfig,
    DataSourceConfig,
    # 适配器
    LegacyConfigAdapter,
    RedisConfig,
    RiskManagementConfig,
    StrategyConfig,
    SystemConfig,
    TrainingConfig,
    # 配置数据类
    UnifiedConfig,
    # 配置管理器
    UnifiedConfigManagerV2,
    get_backtest_config,
    get_cache_config,
    # 向后兼容函数
    get_config,
    get_config_value,
    get_data_source_config,
    get_data_source_priority,
    get_database_config,
    get_mongodb_config,
    get_redis_config,
    get_risk_management_config,
    get_strategy_config,
    get_system_config,
    get_training_config,
    get_tushare_config,
    # 主要访问函数
    get_unified_config,
    legacy_adapter,
)

# 保持向后兼容的导入
try:
    from .config_manager import ConfigManager
except ImportError:
    # 如果旧的ConfigManager不存在，创建一个兼容的替代
    ConfigManager = LegacyConfigAdapter


# 向后兼容函数
def get_risk_config():
    """向后兼容：获取风险管理配置"""
    return get_risk_management_config().__dict__


# 导出所有公共接口
__all__ = [
    # 配置数据类
    "UnifiedConfig",
    "DataSourceConfig",
    "DatabaseConfig",
    "RedisConfig",
    "StrategyConfig",
    "SystemConfig",
    "TrainingConfig",
    "BacktestConfig",
    "RiskManagementConfig",
    # 配置管理器
    "UnifiedConfigManagerV2",
    "ConfigManager",
    # 主要访问函数
    "get_unified_config",
    "get_data_source_config",
    "get_database_config",
    "get_redis_config",
    "get_strategy_config",
    "get_system_config",
    "get_training_config",
    "get_backtest_config",
    "get_risk_management_config",
    "get_config_value",
    # 向后兼容函数
    "get_config",
    "get_data_source_priority",
    "get_tushare_config",
    "get_cache_config",
    "get_mongodb_config",
    "get_risk_config",
    # 适配器
    "LegacyConfigAdapter",
    "legacy_adapter",
]
