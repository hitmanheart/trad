"""映射配置管理器模块
负责加载验证和管理所有映射配置，支持从JSON文件和代码中加载配置，提供统一的配置访问接口，支持数据源映射、市场状态映射、阈值映射等。
核心组件：
- MappingConfigManager: 映射配置管理器
- 支持JSON配置文件和代码内置配置
- 提供配置验证和错误处理
"""

import json
import logging
from pathlib import Path
from typing import Any

from .exceptions import MappingConfigurationError

logger = logging.getLogger(__name__)


class MappingConfigManager:
    """映射配置管理器"""

    def __init__(self, config_dir: Path | None = None):
        """初始化配置管理器

        Args:
            config_dir: 配置文件目录, 默认为项目根目录下的config/mapping

        """
        self.config_dir = config_dir or Path(__file__).parent.parent.parent / "config" / "mapping"
        self._configs: dict[str, dict[str, Any]] = {}
        self._load_all_configs()

    def _load_all_configs(self):
        """加载所有映射配置"""
        try:
            # 加载数据字段映射配置
            self._load_data_field_configs()
            # 加载市场状态映射配置
            self._load_market_state_configs()
            # 加载阈值映射配置
            self._load_threshold_configs()
            logger.info(f"成功加载映射配置，共{len(self._configs)}个配置")
        except Exception as e:
            logger.error(f"加载映射配置失败: {e}")
            raise MappingConfigurationError(f"加载映射配置失败: {e}") from e

    def _load_json_config(self) -> dict[str, Any]:
        """从JSON文件加载配置"""
        try:
            config_file = self.config_dir / "mapping_config.json"
            if config_file.exists():
                with open(config_file, encoding="utf-8") as f:
                    return json.load(f)
            else:
                logger.warning(f"配置文件不存在 {config_file}")
                return {}
        except Exception as e:
            logger.error(f"加载JSON配置文件失败: {e}")
            return {}

    def _load_data_field_configs(self):
        """加载数据字段映射配置"""
        # 从JSON配置文件加载data_sources配置
        json_config = self._load_json_config()
        if "data_sources" in json_config:
            self._configs["data_sources"] = json_config["data_sources"]
        else:
            # 如果JSON配置不存在，使用默认配置
            self._configs["data_sources"] = {
                "akshare": {
                    "日期": "date",
                    "交易日期": "date",
                    "time": "date",
                    "datetime": "date",
                    "Date": "date",
                    "DATE": "date",
                    "trading_date": "date",
                    "timestamp": "date",
                    "开盘": "open",
                    "开盘价": "open",
                    "open_price": "open",
                    "收盘": "close",
                    "收盘价": "close",
                    "close_price": "close",
                    "最高": "high",
                    "最高价": "high",
                    "high_price": "high",
                    "最低": "low",
                    "最低价": "low",
                    "low_price": "low",
                    "成交量": "volume",
                    "volume": "volume",
                    "成交额": "amount",
                    "amount": "amount",
                },
                "tushare": {
                    "trade_date": "date",
                    "ts_code": "symbol",
                    "open": "open",
                    "high": "high",
                    "low": "low",
                    "close": "close",
                    "pre_close": "pre_close",
                    "change": "change",
                    "pct_chg": "pct_chg",
                    "vol": "volume",
                    "amount": "amount",
                    "turnover_rate": "turnover_rate",
                    "market_cap": "market_cap",
                    "circ_mv": "circ_mv",
                },
                "baostock": {
                    "date": "date",
                    "open": "open",
                    "high": "high",
                    "low": "low",
                    "close": "close",
                    "volume": "volume",
                    "amount": "amount",
                },
            }

        # Tushare特殊映射
        self._configs["tushare_special"] = {
            "minute_extra": {
                "trade_time": "date",
                "volume": "volume",
            },
            "financial": {
                "end_date": "report_date",
                "eps": "eps",
                "roe": "roe",
                "n_income_attr_p": "net_profit",
                "total_assets": "total_assets",
                "total_liab": "total_liabilities",
                "revenue": "revenue",
            },
        }

    def _load_market_state_configs(self):
        """加载市场状态映射配置"""
        try:
            # 尝试导入市场状态枚举，注释掉未使用的导入
            # from .unified_mapper import MarketEnv, UnifiedMarketState

            # 从JSON文件加载市场状态配置
            json_config = self._load_json_config()
            if "market_state" in json_config:
                self._configs["market_state"] = json_config["market_state"]
            else:
                # 默认市场状态配置
                self._configs["market_state"] = {
                    "A股": {
                        "state_mapping": {
                            "OPEN": "OPEN",
                            "CLOSED": "CLOSED",
                            "SUSPENDED": "SUSPENDED",
                        },
                        "trading_hours": {
                            "MORNING": {"start": "09:30:00", "end": "12:00:00"},
                            "AFTERNOON": {"start": "13:00:00", "end": "16:00:00"},
                            "CLOSED": {"start": "16:00:00", "end": "09:30:00"},
                        },
                    },
                }

            # 市场环境到统一状态映射，使用字符串常量避免编译错误
            self._configs["market_env_to_unified"] = {
                "bull_market": "trending_up",
                "rebound_market": "trending_up",
                "bear_market": "trending_down",
                "shock_market": "choppy",
                "normal_market": "stable",
            }

            # 统一状态到新闻模块状态映射
            self._configs["unified_to_news"] = {
                "trending_up": "trending",
                "trending_down": "trending",
                "choppy": "choppy",
                "volatile": "volatile",
                "stable": "stable",
            }

            # 新闻模块状态到统一状态映射
            self._configs["news_to_unified"] = {
                "trending": "trending_up",
                "choppy": "choppy",
                "volatile": "volatile",
                "stable": "stable",
            }
        except ImportError:
            # 如果无法导入原有的市场状态枚举，只加载JSON配置
            json_config = self._load_json_config()
            if "market_state" in json_config:
                self._configs["market_state"] = json_config["market_state"]

    def _load_threshold_configs(self):
        """加载阈值映射配置"""
        # 从JSON配置文件加载thresholds配置
        json_config = self._load_json_config()
        if "thresholds" in json_config:
            self._configs["thresholds"] = json_config["thresholds"]

        # 环境阈值映射配置(保持现有逻辑)
        self._configs["threshold_mapping"] = {
            "enabled": True,
            "default_thresholds": {
                "volatility": 0.02,
                "trend_strength": 0.1,
                "volume_ratio": 1.5,
            },
        }

    def get_config(self, config_name: str) -> dict[str, Any]:
        """获取指定配置

        Args:
            config_name: 配置名称

        Returns:
            配置字典

        Raises:
            MappingConfigurationError: 配置不存在时抛出

        """
        # 优先从统一配置系统获取
        try:
            from config.unified_config_v2 import get_config_value

            unified_config = get_config_value(f"mapping.{config_name}")
            if unified_config is not None:
                return unified_config
        except ImportError:
            # 如果统一配置系统不可用，继续使用本地配置
            pass

        # 回退到本地配置
        if config_name not in self._configs:
            raise MappingConfigurationError(f"配置 '{config_name}' 不存在")
        return self._configs[config_name]

    def get_data_source_mapping(self, source: str) -> dict[str, str]:
        """获取数据字段映射

        Args:
            source: 数据源名称(akshare/tushare/baostock)

        Returns:
            字段映射字典

        """
        data_sources = self.get_config("data_sources")
        if source not in data_sources:
            raise MappingConfigurationError(f"不支持的数据源: {source}")
        return data_sources[source]

    def get_supported_sources(self) -> list[str]:
        """获取支持的数据源列表"""
        data_sources = self.get_config("data_sources")
        return list(data_sources.keys())

    def get_market_state_config(self, market: str = "A股") -> dict[str, Any]:
        """获取市场状态配置

        Args:
            market: 市场名称

        Returns:
            市场状态配置字典

        """
        market_state = self.get_config("market_state")
        if market not in market_state:
            raise MappingConfigurationError(f"不支持的市场: {market}")
        return market_state[market]

    def get_threshold_config(self) -> dict[str, Any]:
        """获取阈值配置

        Returns:
            阈值配置字典

        """
        return self.get_config("threshold_mapping")

    def get_market_env_mapping(self) -> dict[str, str]:
        """获取市场环境到统一状态的映射

        Returns:
            映射字典

        """
        return self.get_config("market_env_to_unified")

    def get_unified_to_news_mapping(self) -> dict[str, str]:
        """获取统一状态到新闻模块状态的映射

        Returns:
            映射字典

        """
        return self.get_config("unified_to_news")

    def get_news_to_unified_mapping(self) -> dict[str, str]:
        """获取新闻模块状态到统一状态的映射

        Returns:
            映射字典

        """
        return self.get_config("news_to_unified")

    def reload_configs(self):
        """重新加载所有配置"""
        self._configs.clear()
        self._load_all_configs()
        logger.info("映射配置已重新加载")

    def reload_config(self) -> None:
        """向后兼容：旧接口名 reload_config -> reload_configs"""
        self.reload_configs()

    def get_config_names(self) -> list[str]:
        """返回已加载的配置名称列表（只读视图）"""
        return list(self._configs.keys())

    def has_config(self, config_name: str) -> bool:
        """检查配置是否存在

        Args:
            config_name: 配置名称

        Returns:
            是否存在该配置

        """
        return config_name in self._configs


# 导出接口
__all__ = ["MappingConfigManager"]
