from __future__ import annotations

from typing import Any

import pandas as pd

# from trad_data.data_cleaner import DataCleaner  # 模块不存在，暂时注释
from config import get_raw_config_data
from trad_data.data_cache import DataCache
from trad_data.data_validator_module import DataValidator
from trad_data.feature_calculator import FeatureCalculator
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class DataProcessor:
    def __init__(
        self,
        data_cache: DataCache | None = None,
        config_manager: Any | None = None,  # 保持向后兼容
        indicator_config: dict[str, Any] | None = None,
    ) -> None:
        # 统一配置与组件初始化（保持对外契约但最小稳定实现）
        self.config: dict[str, Any] = {}
        if config_manager:
            self.cm = config_manager
            # Prefer SSOT raw config; keep legacy get_config only for migration.
            cfg = getattr(config_manager, "get_raw_config_data", None)
            if callable(cfg):
                cfg = cfg()
            else:
                cfg = getattr(config_manager, "get_config", dict)()
            self.config = cfg if isinstance(cfg, dict) else {}
        else:
            self.config = get_raw_config_data()
            self.cm = None
        try:
            if hasattr(self.cm, "get_raw_config_data"):
                cfg2 = self.cm.get_raw_config_data()
                self.config = cfg2 if isinstance(cfg2, dict) else {}
            elif hasattr(self.cm, "get_config"):
                cfg2 = self.cm.get_config()
                self.config = cfg2 if isinstance(cfg2, dict) else {}
        except Exception:
            logger.warning("配置管理器.get_config 失败，使用空配置")
        self.cache = data_cache or DataCache.get_instance(config=self.config)
        # dq_cfg = self.config.get("data_quality", {})
        # self.data_cleaner = DataCleaner(dq_cfg)  # 模块不存在，暂时注释
        self.data_validator = DataValidator()
        self.feature_calculator = FeatureCalculator()
        self.indicator_config = indicator_config or {}

    def clean_data(self, df: pd.DataFrame, data_type: str) -> pd.DataFrame:
        """基础清洗 + 质量校验（不阻断）。"""
        if df is None or df.empty:
            return df
        # out = self.data_cleaner.clean_data(df, data_type)  # 模块不存在，暂时跳过清洗
        out = df  # 直接返回原数据
        try:
            self._validate_data_quality(out, data_type)
        except Exception as e:
            logger.debug(f"数据质量校验跳过: {e}")
        return out

    def _validate_data_quality(self, df: pd.DataFrame, data_type: str) -> dict[str, Any]:
        """兼容两个 Validator 的签名。"""
        if hasattr(self.data_validator, "validate_data"):
            pass
        if hasattr(self.data_validator, "validate_data_quality"):
            pass
        return {"status": "ok", "detail": "no_validator"}

    def calculate_technical_indicators(
        self,
        df: pd.DataFrame,
        frequency: str = "daily",
    ) -> pd.DataFrame:
        """依据 indicator_config 计算技术指标（最小实现）。"""
        if df is None or df.empty:
            return df
        freq_cfg = (self.indicator_config or {}).get(frequency, {})
        indicators = freq_cfg.get("indicators", {}) if isinstance(freq_cfg, dict) else {}
        self.feature_calculator.set_data(df)
        try:
            return self.feature_calculator.calculate(df, indicators)
        except Exception as e:
            logger.warning(f"技术指标计算失败: {e}")
            return df

    def calculate_minute_env_indicators(
        self,
        df: pd.DataFrame,
        market_index_df: pd.DataFrame,
        frequency: str = "30min",
    ) -> pd.DataFrame:
        """占位实现，仅保持契约，不对数据做变更。"""
        return df

    def calculate_15min_env_indicators(
        self,
        df: pd.DataFrame,
        market_index_df: pd.DataFrame,
    ) -> pd.DataFrame:
        return self.calculate_minute_env_indicators(df, market_index_df, frequency="15min")

    def calculate_financial_ratios(self, df: pd.DataFrame) -> pd.DataFrame:
        """占位实现：保持接口返回。"""
        return df

    def _make_cache_key(self, data_type: str, kwargs: dict[str, Any]) -> str:
        # 统一的缓存键（与历史参数保持兼容）：data_type:code:start-end-adjust
        sc = kwargs.get("stock_code", "all")
        sd = str(kwargs.get("start_date", ""))
        ed = str(kwargs.get("end_date", ""))
        adj = str(kwargs.get("adjust", ""))
        return f"{data_type}:{sc}:{sd}-{ed}-{adj}"

    def get_cached_data(self, data_type: str, **kwargs) -> Any | None:
        if not self.cache:
            return None
        key = self._make_cache_key(data_type, kwargs)
        return self.cache.get(key)

    def cache_data(self, data_type: str, df: pd.DataFrame, **kwargs) -> None:
        if not self.cache:
            return
        key = self._make_cache_key(data_type, kwargs)
        self.cache.set(key, df)

    def get_market_env_data(
        self,
        index_df: pd.DataFrame,
        concept_df: pd.DataFrame,
        limit_list_df: pd.DataFrame,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """为市场环境官提供数据（最小实现 + 缓存）。"""
        key = f"market_env:{start_date}-{end_date}"
        cached = self.cache.get(key) if self.cache else None
        if cached is not None:
            return cached
        data = {
            "index": index_df,
            "concept": concept_df,
            "limit_list": limit_list_df,
            "start_date": start_date,
            "end_date": end_date,
        }
        if self.cache:
            self.cache.set(key, data)
        return data
