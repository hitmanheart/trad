"""
文件路径：zinfra/persistence/unified_data_manager_misc_mixin.py
文件名：unified_data_manager_misc_mixin.py
主要职责：UnifiedDataManager 的拆分实现（从 unified_data_manager.py 超大文件拆分，保持语义不变）。
"""


"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能, 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标集
4. 数据预处理和验证
"""

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

import pandas as pd

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖

# 全局实例变量（单例模式）
JsonDict = dict[str, object]
JsonRows = list[Mapping[str, object]]


class UnifiedDataManagerMiscMixin:
    # Type-only contract for mixin composition (avoid mypy attr-defined noise).
    logger: logging.Logger
    _config: dict[str, object]
    _custom_indicators: dict[str, Callable[..., pd.Series]]

    def get_loader(self) -> object:
        """Compatibility helper: return the underlying loader when available."""
        return getattr(self, "data_loader", self)

    if TYPE_CHECKING:
        def load_stock_data(
            self,
            symbol: str,
            start_date: str | None = ...,
            end_date: str | None = ...,
            frequency: str = ...,
            source: str | None = ...,
            with_indicators: bool = ...,
            indicator_configs: JsonRows | None = ...,
            use_cache: bool = ...,
            force_refresh: bool = ...,
            **kwargs: object,
        ) -> pd.DataFrame | None: ...

        def get_config_value(self, key: str, default: object = ...) -> object: ...
        def _ensure_series(self, data: pd.DataFrame | pd.Series, column: str = ...) -> pd.Series: ...

    def validate_data(self, data: pd.DataFrame, data_type: str = "stock") -> bool:
        """验证数据质量

        Args:
            data: 待验证数据
            data_type: 数据类型

        Returns:
            验证是否通过
        """
        try:
            if data is None or data.empty:
                return False

            # 基本验证
            required_columns = {
                "stock": ["open", "high", "low", "close", "volume"],
                "index": ["open", "high", "low", "close"],
            }

            if data_type in required_columns:
                missing_cols = set(required_columns[data_type]) - set(data.columns)
                if missing_cols:
                    self.logger.warning("缺少必需列: %s", missing_cols)
                    return False

            # 数据完整性检查
            if data.isnull().all().any():
                self.logger.warning("存在全空列")
                return False

            return True

        except (TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("数据验证失败: %s", e)
            return False

    def check_data_quality(self, data: pd.DataFrame) -> dict[str, object]:
        """返回数据质量报告（缺失值/重复值等）"""
        try:
            if data is None or data.empty:
                return {"missing_values": 0, "duplicate_rows": 0, "empty": True}
            missing = int(data.isnull().sum().sum())
            duplicates = int(data.duplicated().sum())
            return {
                "missing_values": missing,
                "duplicate_rows": duplicates,
                "empty": False,
            }
        except (TypeError, ValueError, AttributeError) as e:
            self.logger.error("检查数据质量失败: %s", e)
            return {"missing_values": 0, "duplicate_rows": 0, "empty": True}

    def register_custom_indicator(self, name: str, func: Callable[..., pd.Series]) -> None:
        """注册自定义指标函数"""
        if not callable(func):
            raise TypeError("自定义指标必须是可调用对象")
        self._custom_indicators[name] = func

    def calculate_custom_indicator(
        self, name: str, data: pd.DataFrame | pd.Series, **kwargs: object
    ) -> pd.Series:
        """计算自定义指标"""
        if name not in self._custom_indicators:
            raise KeyError(f"未注册的自定义指标: {name}")
        series = self._ensure_series(data)
        return self._custom_indicators[name](
            series if isinstance(data, pd.Series) else data, **kwargs
        )

    def _get_current_time(self) -> float:
        """返回当前时间戳（秒）"""
        return datetime.now().timestamp()

    def get_config(self, key: str, default: object = None) -> object:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值
        """
        return self.get_config_value(key, default)

    def get_backtest_data(
        self,
        symbols: list[str] | str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> pd.DataFrame | dict[str, pd.DataFrame]:
        """获取回测数据

        Args:
            symbols: 股票代码或代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            回测数据DataFrame或字典
        """
        try:
            load_stock_data: Callable[..., pd.DataFrame | None] = self.load_stock_data
            if isinstance(symbols, str):
                # 单个股票
                data = load_stock_data(
                    symbol=symbols, start_date=start_date, end_date=end_date, **kwargs
                )
                return data if data is not None else pd.DataFrame()
            else:
                # 多个股票
                result: dict[str, pd.DataFrame] = {}
                for symbol in symbols:
                    try:
                        data = load_stock_data(
                            symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                        )
                        if data is not None and not data.empty:
                            result[symbol] = data
                    except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                        self.logger.warning("加载回测数据失败 %s: %s", symbol, e)
                        continue

                return result

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取回测数据失败: %s", e)
            if isinstance(symbols, str):
                return pd.DataFrame()
            else:
                return {}

    def set_config(self, key: str, value: object) -> None:
        """设置配置值

        Args:
            key: 配置键
            value: 配置值
        """
        try:
            # BaseManager 里 config 是只读 copy，真实存储在 _config
            self._config[key] = value

            self.logger.debug("设置配置 %s = %s", key, value)

        except (TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("设置配置失败 %s: %s", key, e)

    # ========== UnifiedBaseManager 抽象方法实现 ==========
