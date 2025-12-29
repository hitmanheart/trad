"""映射配置管理器

负责加载、验证和管理所有映射配置
支持从JSON文件和代码中加载配置
"""

import json
import logging
from pathlib import Path
from typing import Any

from .exceptions import ConfigurationError

logger = logging.getLogger(__name__)


class MappingConfigManager:
    """映射配置管理器"""

    def __init__(self, config_dir: Path | None = None):
        """初始化配置管理器

        Args:
            config_dir: 配置文件目录, 默认为项目根目录下的config/mapping

        """
        self.config_dir = config_dir or Path(__file__).parent / "config"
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

            logger.info(f"成功加载映射配置, 共 {len(self._configs)} 个配置文件")

        except Exception as e:
            logger.error(f"加载映射配置失败: {e}")
            raise ConfigurationError(f"加载映射配置失败: {e}") from e

    def _load_json_config(self) -> dict[str, Any]:
        """从JSON文件加载配置"""
        try:
            config_file = self.config_dir / "mapping_config.json"
            if config_file.exists():
                with open(config_file, encoding="utf-8") as f:
                    return json.load(f)
            else:
                logger.warning(f"配置文件不存在: {config_file}")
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
            # 如果JSON配置不存在, 使用默认配置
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
            from .unified_mapper import MarketEnv, UnifiedMarketState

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

            # 市场环境到统一状态映射
            self._configs["market_env_to_unified"] = {
                MarketEnv.BULL_MARKET.value: UnifiedMarketState.TRENDING_UP.value,
                MarketEnv.REBOUND_MARKET.value: UnifiedMarketState.TRENDING_UP.value,
                MarketEnv.BEAR_MARKET.value: UnifiedMarketState.TRENDING_DOWN.value,
                MarketEnv.SHOCK_MARKET.value: UnifiedMarketState.CHOPPY.value,
                MarketEnv.NORMAL_MARKET.value: UnifiedMarketState.STABLE.value,
            }

            # 统一状态到新闻模块状态映射
            self._configs["unified_to_news"] = {
                UnifiedMarketState.TRENDING_UP.value: "trending",
                UnifiedMarketState.TRENDING_DOWN.value: "trending",
                UnifiedMarketState.CHOPPY.value: "choppy",
                UnifiedMarketState.VOLATILE.value: "volatile",
                UnifiedMarketState.STABLE.value: "stable",
            }

            # 新闻模块状态到统一状态映射
            self._configs["news_to_unified"] = {
                "trending": UnifiedMarketState.TRENDING_UP.value,
                "choppy": UnifiedMarketState.CHOPPY.value,
                "volatile": UnifiedMarketState.VOLATILE.value,
                "stable": UnifiedMarketState.STABLE.value,
            }
        except ImportError:
            # 如果无法导入原有的市场状态模块, 只加载JSON配置
            json_config = self._load_json_config()
            if "market_state" in json_config:
                self._configs["market_state"] = json_config["market_state"]

    def _load_threshold_configs(self):
        """加载阈值映射配置"""
        # 从JSON配置文件加载thresholds配置
        json_config = self._load_json_config()
        if "thresholds" in json_config:
            self._configs["thresholds"] = json_config["thresholds"]

        # 环境阈值映射配置（保持现有逻辑）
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
            ConfigurationError: 配置不存在时抛出

        """
        if config_name not in self._configs:
            raise ConfigurationError(f"配置 '{config_name}' 不存在")
        return self._configs[config_name]

    def get_data_source_mapping(self, source: str) -> dict[str, str]:
        """获取数据字段映射

        Args:
            source: 数据名称 (akshare/tushare/baostock)

        Returns:
            字段映射字典

        """
        data_sources = self.get_config("data_sources")
        if source not in data_sources:
            raise ConfigurationError(f"不支持的数据: {source}")
        return data_sources[source]

    def get_supported_sources(self) -> list[str]:
        """获取支持的数据列表"""
        return list(self.get_config("data_sources").keys())

    def reload_configs(self):
        """重新加载所有配置"""
        self._configs.clear()
        self._load_all_configs()
        logger.info("映射配置已重新加载")

    def reload_config(self) -> None:
        """重新加载所有配置（兼容旧接口名）。"""
        self.reload_configs()

    def update_config(self, config_type: str, config_data: dict[str, Any]) -> None:
        """更新单类配置（内存态）。

        说明：
        - 该方法用于运行时更新映射配置的内存视图，避免直接操作内部 _configs。
        - 当前实现不做落盘；如需持久化，应由上层配置管理模块负责写入文件并调用 reload_configs。
        """
        type_aliases = {
            "data_source": "data_sources",
            "data_sources": "data_sources",
            "market_state": "market_states",
            "market_states": "market_states",
            "threshold": "thresholds",
            "thresholds": "thresholds",
        }
        config_key = type_aliases.get(config_type, config_type)
        self._configs[config_key] = config_data
        logger.info("映射配置已更新: %s", config_key)
