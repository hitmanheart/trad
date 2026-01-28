import importlib
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from strategies.base_trader import BaseTrader


@dataclass
class GeneratedStrategy(BaseTrader):
    """
    生成的交易策略类
    这个类继承自BaseTrader并实现了动态策略生成的功能
    """

    parameters: dict[str, Any] = field(default_factory=dict)
    symbols: list[str] = field(default_factory=list)
    strategy_id: str = field(default="")
    content: dict[str, Any] = field(default_factory=dict)
    language: str = field(default="python")
    env_affinity: dict[str, Any] = field(default_factory=dict)
    creation_timestamp: Any = field(default=None)
    last_updated_timestamp: Any = field(default=None)

    def __init__(self, config=None, **kwargs):
        """ "
        初始化GeneratedStrategy
        Args:
            config: 配置对象或字典
            **kwargs: 其他参数
        """
        # 如果config对象有to_dict方法,转换为字典
        if hasattr(config, "to_dict"):
            config_dict = config.to_dict()
            # 从配置中提取参数
            self.parameters = config_dict.get("parameters", {})
            self.symbols = config_dict.get("symbols", [])
            self.strategy_id = config_dict.get("id", "")
            self.content = config_dict.get("content", {})
            self.language = kwargs.get("language", "python")
            self.env_affinity = kwargs.get("env_affinity", {})
            self.creation_timestamp = kwargs.get("creation_timestamp", None)
            self.last_updated_timestamp = kwargs.get("last_updated_timestamp", None)
        elif isinstance(config, dict):
            # 如果config是字典,直接使用
            self.parameters = config.get("parameters", {})
            self.symbols = config.get("symbols", [])
            self.strategy_id = config.get("strategy_id", "")
            self.content = config.get("content", {})
            self.language = config.get("language", "python")
            self.env_affinity = config.get("env_affinity", {})
            self.creation_timestamp = config.get("creation_timestamp", None)
            self.last_updated_timestamp = config.get("last_updated_timestamp", None)
        else:
            # 使用kwargs作为默认
            self.parameters = kwargs.get("parameters", {})
            self.symbols = kwargs.get("symbols", [])
            self.strategy_id = kwargs.get("strategy_id", "")
            self.content = kwargs.get("content", {})
            self.language = kwargs.get("language", "python")
            self.env_affinity = kwargs.get("env_affinity", {})
            self.creation_timestamp = kwargs.get("creation_timestamp", None)
            self.last_updated_timestamp = kwargs.get("last_updated_timestamp", None)
        # 初始化基础配置
        base_config = {
            "symbols": self.symbols,
            "parameters": self.parameters,
        }
        super().__init__(base_config)
        # 保存原始配置对象,在super().__init__之后,避免被覆盖
        self.config = config
        # 初始化indicators容器
        self.indicators = {}
        self._indicator_output_columns: dict[str, str] = {}
        self.buy_logic = self.parameters.get("buy_logic", {})
        self.sell_logic = self.parameters.get("sell_logic", {})

    def initialize(self):
        """根据策略配置初始化指标和规则"""
        super().initialize()
        # 构建并初始化在策略中定义的指标实例
        for indicator_config in self.parameters.get("indicators", []):
            indicator_id = indicator_config.get("id")
            if indicator_id:
                out_col = indicator_config.get("output_column")
                if isinstance(out_col, str) and out_col.strip():
                    self._indicator_output_columns[str(indicator_id)] = out_col.strip()
            self.indicators[indicator_id] = self._create_indicator(indicator_config)

    def _create_indicator(self, config: dict):
        """根据配置创建指标实例"""
        class_path = config.get("indicator_class")
        indicator_name = config.get("name")
        if not class_path:
            warning_msg = (
                f"指标 '{indicator_name}' 的配置中缺少 'indicator_class' 字段,将跳过该指标"
            )
            self.logger.warning(warning_msg)
            return None
        indicator_params = {
            k: v for k, v in config.items() if k not in ["id", "name", "indicator_class"]
        }
        try:
            module_path, class_name = class_path.rsplit(".", 1)
            module = importlib.import_module(module_path)
            indicator_class = getattr(module, class_name)
        except (ImportError, AttributeError, ValueError) as e:
            self.logger.error(f"无法从路径'{class_path}' 加载指标: {e}")
            return None
        try:
            return indicator_class(**indicator_params)
        except Exception as e:
            self.logger.error(f"创建指标 '{indicator_name}' ({class_path}) 实例失败: {e}")
            return None

    def _core_decision_logic(self, data, market_data=None, portfolio=None, *, symbol: str | None = None):
        """Per-slice decision logic (single-asset)."""
        _ = (market_data, portfolio)

        symbol_for_eval = str(symbol or (self.symbols[0] if self.symbols else "DEFAULT"))

        # If no indicators are configured, return a deterministic neutral decision.
        if not self.indicators:
            return {
                "action": "hold",
                "position_size": 0.0,
                "confidence": 0.5,
                "symbol": symbol_for_eval,
            }

        if not isinstance(data, pd.DataFrame) or data.empty:
            return {
                "action": "hold",
                "position_size": 0.0,
                "confidence": 0.0,
                "symbol": symbol_for_eval,
                "reason": "invalid_market_data",
            }

        indicator_values: dict[str, float | None] = {}
        for instance_id, indicator in self.indicators.items():
            if not instance_id or indicator is None:
                continue
            try:
                base_cols = list(data.columns)
                out = indicator.calculate(data.copy())
                out_df = out if isinstance(out, pd.DataFrame) else None
                if out_df is None or out_df.empty:
                    indicator_values[str(instance_id)] = None
                    continue

                out_col = self._indicator_output_columns.get(str(instance_id))
                if not out_col:
                    # Best-effort inference: prefer newly added numeric columns.
                    new_cols = [c for c in list(out_df.columns) if c not in set(base_cols)]
                    name_hint = None
                    try:
                        name_hint = getattr(indicator, "__class__", None).__name__.lower()
                    except Exception:
                        name_hint = None
                    candidates = new_cols or list(out_df.columns)
                    if name_hint:
                        pref = [c for c in candidates if str(c).lower().startswith(name_hint)]
                        if pref:
                            candidates = pref
                    out_col = str(candidates[-1]) if candidates else None

                if not out_col or out_col not in out_df.columns:
                    indicator_values[str(instance_id)] = None
                    continue

                try:
                    v = out_df[out_col].iloc[-1]
                    indicator_values[str(instance_id)] = float(v)
                except Exception:
                    indicator_values[str(instance_id)] = None
            except Exception as e:
                self.logger.warning(f"indicator {instance_id} calculate failed: {e}")
                indicator_values[str(instance_id)] = None

        buy_signal = self._evaluate_logic(self.buy_logic, indicator_values, symbol_for_eval)
        sell_signal = self._evaluate_logic(self.sell_logic, indicator_values, symbol_for_eval)

        if buy_signal:
            action = "buy"
            position_size = self.parameters.get("position_size", 0.1)
        elif sell_signal:
            action = "sell"
            position_size = self.parameters.get("position_size", 0.1)
        else:
            action = "hold"
            position_size = 0.0
        return {
            "action": action,
            "position_size": position_size,
            "confidence": 0.8 if action != "hold" else 0.5,
            "symbol": symbol_for_eval,
        }

    def _evaluate_logic(self, logic: dict, values: dict, symbol: str) -> bool:
        """Evaluate buy/sell logic against scalar indicator values."""
        if not logic.get("conditions"):
            return False
        operator = logic.get("operator", "AND")
        results = []
        for cond in logic["conditions"]:
            instance_id, op, value = cond
            current_value = values.get(str(instance_id))
            if current_value is None:
                continue

            rhs = value
            if isinstance(value, str) and value in values:
                rhs = values.get(value)
            if rhs is None:
                continue

            # Normalize operator aliases for generator compatibility.
            if op in (">", "gt"):
                op = "greater_than"
            elif op in ("<", "lt"):
                op = "less_than"
            elif op in (">=", "gte"):
                op = "greater_equal"
            elif op in ("<=", "lte"):
                op = "less_equal"

            try:
                lv = float(current_value)
                rv = float(rhs)
            except Exception:
                continue

            if op in {"cross_above", "greater_than"}:
                results.append(lv > rv)
            elif op in {"cross_below", "less_than"}:
                results.append(lv < rv)
            elif op == "greater_equal":
                results.append(lv >= rv)
            elif op == "less_equal":
                results.append(lv <= rv)
        if not results:
            return False
        if operator == "AND":
            return all(results)
        elif operator == "OR":
            return any(results)
        return False

    def _apply_decision_logic(self, indicator_values):
        """
        应用决策逻辑,基于指标值生成决策
        Args:
            indicator_values: 指标值字典
        Returns:
            dict: 决策字典,包含action等字段
        """
        # 评估买入和卖出逻辑
        symbol_for_eval = self.symbols[0] if self.symbols else "DEFAULT"
        buy_signal = self._evaluate_logic(self.buy_logic, indicator_values, symbol_for_eval)
        sell_signal = self._evaluate_logic(self.sell_logic, indicator_values, symbol_for_eval)
        # 根据信号生成决策
        if buy_signal:
            action = "buy"
            position_size = self.parameters.get("position_size", 0.1)
        elif sell_signal:
            action = "sell"
            position_size = self.parameters.get("position_size", 0.1)
        else:
            action = "hold"
            position_size = 0.0
        return {
            "action": action,
            "position_size": position_size,
            "confidence": 0.8 if action != "hold" else 0.5,
            "symbol": symbol_for_eval,
        }

    def _pre_decision_hooks(self, data):
        """子类方法:在核心决策之前"""
        # 可以在这里添加预处理逻辑,如数据验证、过滤等
        pass

    def _post_decision_hooks(self, data, decision):
        """子类方法:在核心决策之后"""
        # 可以在这里添加后处理逻辑,如决策记录、通知等
        pass

    def _update_state(self, trade_decision):
        """子类方法:更新内部状态"""
        # 可以在这里更新策略的内部状态,如持仓信息、统计数据等
        pass

    def generate_signals(self, timestamp=None, market_snapshot=None, market_data=None, **kwargs):
        """
        生成交易信号,兼容BaseStrategy接口
        Args:
            timestamp: 时间戳
            market_snapshot: 市场快照
            market_data: 市场数据
            **kwargs: 其他参数
        Returns:
            dict: 交易信号字典,键为股票代码,值为持仓
        """
        # Preferred: market_data
        if market_data is not None:
            # Multi-asset: dict[symbol, DataFrame]
            if isinstance(market_data, dict):
                out: dict[str, float] = {}
                for sym, df in market_data.items():
                    if not isinstance(sym, str) or not sym:
                        continue
                    if self.symbols and sym not in self.symbols:
                        continue
                    decision = self._core_decision_logic(df, symbol=sym)
                    if not isinstance(decision, dict):
                        continue
                    action = str(decision.get("action") or "hold").lower()
                    try:
                        pos = float(decision.get("position_size") or 0.0)
                    except Exception:
                        pos = 0.0
                    pos = max(0.0, min(1.0, pos))
                    if action == "buy":
                        out[sym] = float(pos)
                    elif action == "sell":
                        out[sym] = 0.0
                return out

            # Single-asset: DataFrame
            decision = self._core_decision_logic(market_data)
            if not isinstance(decision, dict):
                return {}
            return {str(decision.get("symbol") or "DEFAULT"): float(decision.get("position_size") or 0.0)}

        # Backward compatibility: allow market_snapshot only
        if market_snapshot is not None and isinstance(market_snapshot, dict):
            # No OHLCV frame to evaluate; return empty signals.
            return {}

        # Legacy: treat timestamp as market_data
        decision = self._core_decision_logic(timestamp if timestamp is not None else {})
        if not isinstance(decision, dict):
            return {}
        return {str(decision.get("symbol") or "DEFAULT"): float(decision.get("position_size") or 0.0)}

    def generate_signal(self, timestamp=None, market_snapshot=None, market_data=None, **kwargs):
        """generate_signals 的兼容别名（历史接口）。"""
        return self.generate_signals(
            timestamp=timestamp,
            market_snapshot=market_snapshot,
            market_data=market_data,
            **kwargs,
        )

    def execute(self, timestamp=None, market_data=None, **kwargs):
        """执行策略，兼容接口。"""
        if market_data is not None:
            return self._core_decision_logic(market_data)
        if timestamp is not None:
            return self._core_decision_logic(timestamp)
        return self._core_decision_logic({})

    def apply_decision_logic(self, data=None, **kwargs):
        """应用决策逻辑，兼容接口。"""
        return self._core_decision_logic(data)

    def to_dict(self):
        """将策略转换为字典格式"""
        return {
            "strategy_id": self.strategy_id,
            "symbols": self.symbols,
            "parameters": self.parameters,
            "content": self.content,
            "language": self.language,
            "env_affinity": self.env_affinity,
            "creation_timestamp": self.creation_timestamp,
            "last_updated_timestamp": self.last_updated_timestamp,
        }

    @classmethod
    def from_dict(cls, config_dict):
        """从字典创建策略实例"""
        return cls(config_dict)

    def __str__(self):
        """字符串表示"""
        return f"GeneratedStrategy(id={self.strategy_id}, symbols={self.symbols})"

    def __repr__(self):
        """详细表示"""
        return (
            f"GeneratedStrategy(strategy_id={self.strategy_id}, "
            f"symbols={self.symbols}, parameters={self.parameters})"
        )
