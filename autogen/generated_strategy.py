import importlib
from dataclasses import dataclass, field
from typing import Any

from strategies.base_trader import BaseTrader


@dataclass
class GeneratedStrategy(BaseTrader):
    """
    一个由配置驱动的通用策略模板，已重构为 dataclass。
    该策略的逻辑由传入的参数动态定义，包括使用哪些指标、如何组合它们以及交易逻辑。
    """

    parameters: dict[str, Any] = field(default_factory=dict)
    symbols: list[str] = field(default_factory=list)
    strategy_id: str = field(default="")
    content: dict[str, Any] = field(default_factory=dict)
    language: str = field(default="python")
    env_affinity: dict[str, Any] = field(default_factory=dict)
    creation_timestamp: Any = field(default=None)
    last_updated_timestamp: Any = field(default=None)

    def __post_init__(self):
        """在 dataclass 初始化后，配置并初始化基类。"""
        config = {
            "params": self.parameters,
            "symbols": self.symbols,
        }
        super().__init__(config)

    def initialize(self):
        """根据策略配置初始化指标和规则。"""
        super().initialize()
        self.indicators = {}
        self.buy_logic = self.parameters.get("buy_logic", {})
        self.sell_logic = self.parameters.get("sell_logic", {})

        # 创建并初始化所有在策略中定义的指标实例
        for indicator_config in self.parameters.get("indicators", []):
            instance_id = indicator_config["id"]
            self.indicators[instance_id] = self._create_indicator(indicator_config)

    def _create_indicator(self, config: dict):
        """根据配置动态创建指标实例。"""
        class_path = config.get("indicator_class")
        indicator_name = config.get("name")

        if not class_path:
            self.logger.warning(
                f"指标 '{indicator_name}' 的配置中缺少 'indicator_class' 字段，将跳过该指标。"
            )
            return None

        indicator_params = {
            k: v for k, v in config.items() if k not in ["id", "name", "indicator_class"]
        }

        try:
            module_path, class_name = class_path.rsplit(".", 1)
            module = importlib.import_module(module_path)
            indicator_class = getattr(module, class_name)
        except (ImportError, AttributeError, ValueError) as e:
            self.logger.error(f"无法从路径 '{class_path}' 加载指标类: {e}")
            return None

        try:
            return indicator_class(**indicator_params)
        except Exception as e:
            self.logger.error(f"创建指标 '{indicator_name}' ({class_path}) 实例失败: {e}")
            return None

    def _core_decision_logic(self, data, market_data=None, portfolio=None):
        """在每个时间切片上执行策略逻辑。"""
        indicator_values = {}
        for instance_id, indicator in self.indicators.items():
            if indicator:
                try:
                    if hasattr(data, "get_history_data"):
                        indicator_values[instance_id] = indicator.calculate(data.get_history_data())
                    else:
                        indicator_values[instance_id] = indicator.calculate(data)
                except Exception as e:
                    self.logger.warning(f"指标 {instance_id} 计算失败: {e}")
                    indicator_values[instance_id] = None

        decision = None
        symbols_to_check = []
        if hasattr(data, "symbol"):
            symbols_to_check = [data.symbol]
        elif isinstance(data, dict) and "symbol" in data:
            symbols_to_check = [data["symbol"]]

        for symbol in symbols_to_check:
            if self._evaluate_logic(self.buy_logic, indicator_values, symbol):
                decision = {
                    "action": "buy",
                    "symbol": symbol,
                    "position": 1.0,
                    "amount": 100,  # Example amount
                    "price": 0.0,  # Will be filled by execution engine
                    "confidence": 0.8,  # Example confidence
                }
                break
            elif self._evaluate_logic(self.sell_logic, indicator_values, symbol):
                decision = {
                    "action": "sell",
                    "symbol": symbol,
                    "position": 0.0,
                    "amount": 100,  # Example amount
                    "price": 0.0,  # Will be filled by execution engine
                    "confidence": 0.8,  # Example confidence
                }
                break

        return decision

    def _evaluate_logic(self, logic: dict, values: dict, symbol: str) -> bool:
        """评估买入或卖出逻辑。"""
        if not logic or not logic.get("conditions"):
            return False

        operator = logic.get("operator", "AND")
        results = []

        for cond in logic["conditions"]:
            instance_id, op, value = cond
            current_value = values.get(instance_id)

            if isinstance(current_value, dict):
                current_value = current_value.get(symbol)

            if current_value is None:
                continue

            if op == "cross_above":
                results.append(current_value > value)
            elif op == "cross_below":
                results.append(current_value < value)
            elif op == "greater_than":
                results.append(current_value > value)
            elif op == "less_than":
                results.append(current_value < value)

        if not results:
            return False

        if operator == "AND":
            return all(results)
        elif operator == "OR":
            return any(results)

        return False
