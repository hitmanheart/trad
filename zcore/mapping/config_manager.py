"""映射配置管理器

负责加载、验证和管理所有映射配置
支持从JSON文件和代码中加载配置
"""

import json
import logging
from collections.abc import Mapping
from pathlib import Path

from .exceptions import ConfigurationError

logger = logging.getLogger(__name__)

JsonDict = dict[str, object]


def _json_dict(value: object, *, config_name: str) -> JsonDict:
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"映射配置 '{config_name}' 必须是字典")
    return {str(key): item for key, item in value.items()}


class MappingConfigManager:
    """映射配置管理器"""

    def __init__(self, config_dir: Path | None = None) -> None:
        """初始化配置管理器

        Args:
            config_dir: 配置文件目录, 默认使用项目根目录下的 `config/mapping/`

        """
        self.config_dir = config_dir or self._get_default_config_dir()
        self._configs: dict[str, JsonDict] = {}
        self._load_all_configs()

    @staticmethod
    def _get_default_config_dir() -> Path:
        """默认配置目录（SSOT）。

        约束：
        - canonical：<repo_root>/config/mapping/mapping_config.json
        """
        repo_root = Path(__file__).resolve().parents[2]
        return repo_root / "config" / "mapping"

    def _load_all_configs(self):
        """加载所有映射配置"""
        try:
            json_config = self._load_json_config()

            # 加载数据字段映射配置
            self._load_data_field_configs(json_config)

            # 加载市场状态映射配置
            self._load_market_state_configs(json_config)

            # 加载阈值映射配置
            self._load_threshold_configs(json_config)

            logger.info("成功加载映射配置, 共 %s 个配置文件", len(self._configs))

        except (ConfigurationError, ImportError, AttributeError, KeyError, TypeError, ValueError) as e:
            logger.error("加载映射配置失败: %s", e)
            raise ConfigurationError(f"加载映射配置失败: {e}") from e

    def _load_json_config(self) -> JsonDict:
        """从JSON文件加载配置（fail-fast）。

        说明：
        - 为避免"代码内置默认 dict"与 JSON 配置长期漂移，本模块以落盘 JSON 为 SSOT；
        - canonical 文件不存在则直接抛错（fail-fast），避免静默降级出"看起来能跑"的假映射。
        """
        config_file = self.config_dir / "mapping_config.json"
        if not config_file.exists():
            raise ConfigurationError(f"映射配置文件不存在: {config_file}")

        try:
            with open(config_file, encoding="utf-8") as f:
                return _json_dict(json.load(f), config_name="mapping_config.json")
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            raise ConfigurationError(f"加载JSON配置文件失败: {e}") from e

    def _load_data_field_configs(self, json_config: JsonDict) -> None:
        """加载数据字段映射配置"""
        if "data_sources" not in json_config:
            raise ConfigurationError("mapping_config.json 缺少必需字段: data_sources")
        if "tushare_special" not in json_config:
            raise ConfigurationError("mapping_config.json 缺少必需字段: tushare_special")

        self._configs["data_sources"] = _json_dict(
            json_config["data_sources"],
            config_name="data_sources",
        )
        self._configs["tushare_special"] = _json_dict(
            json_config["tushare_special"],
            config_name="tushare_special",
        )

    def _load_market_state_configs(self, json_config: JsonDict) -> None:
        """加载市场状态映射配置"""
        try:
            from .unified_mapper import MarketEnv, UnifiedMarketState

            if "market_state" not in json_config:
                raise ConfigurationError("mapping_config.json 缺少必需字段: market_state")

            self._configs["market_state"] = _json_dict(
                json_config["market_state"],
                config_name="market_state",
            )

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
            if "market_state" not in json_config:
                raise ConfigurationError("mapping_config.json 缺少必需字段: market_state") from None
            self._configs["market_state"] = _json_dict(
                json_config["market_state"],
                config_name="market_state",
            )

    def _load_threshold_configs(self, json_config: JsonDict) -> None:
        """加载阈值映射配置"""
        if "thresholds" not in json_config:
            raise ConfigurationError("mapping_config.json 缺少必需字段: thresholds")
        self._configs["thresholds"] = _json_dict(json_config["thresholds"], config_name="thresholds")

        # 环境阈值映射配置（保持现有逻辑）
        self._configs["threshold_mapping"] = {
            "enabled": True,
            "default_thresholds": {
                "volatility": 0.02,
                "trend_strength": 0.1,
                "volume_ratio": 1.5,
            },
        }

    def get_config(self, config_name: str) -> JsonDict:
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
        source_mapping = data_sources[source]
        if not isinstance(source_mapping, Mapping):
            raise ConfigurationError(f"数据源 '{source}' 映射配置必须是字典")
        return {str(key): str(value) for key, value in source_mapping.items()}

    def get_supported_sources(self) -> list[str]:
        """获取支持的数据列表"""
        return list(self.get_config("data_sources").keys())

    def reload_configs(self) -> None:
        """重新加载所有配置"""
        self._configs.clear()
        self._load_all_configs()
        logger.info("映射配置已重新加载")

    def reload_config(self) -> None:
        """重新加载所有配置（兼容旧接口名）。"""
        self.reload_configs()

    def update_config(self, config_type: str, config_data: Mapping[str, object]) -> None:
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
        self._configs[config_key] = dict(config_data)
        logger.info("映射配置已更新: %s", config_key)
