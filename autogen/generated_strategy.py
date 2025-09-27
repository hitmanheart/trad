import importlib
from dataclasses import dataclass, field
from typing import Any

from strategies.base_trader import BaseTrader


@dataclass
class GeneratedStrategy(BaseTrader):
    """
    动态生成的交易策略类。
    
    这个类继承自BaseTrader，并实现了动态策略生成的功能。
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
        """
        初始化GeneratedStrategy
        
        Args:
            config: 配置对象或字典
            **kwargs: 其他参数
        """
        # 如果config是对象且有to_dict方法，转换为字典
        if hasattr(config, 'to_dict'):
            config_dict = config.to_dict()
            # 从配置中提取参数
            self.parameters = config_dict.get('parameters', {})
            self.symbols = kwargs.get('symbols', [])
            self.strategy_id = config_dict.get('id', '')
            self.content = kwargs.get('content', {})
            self.language = kwargs.get('language', 'python')
            self.env_affinity = kwargs.get('env_affinity', {})
            self.creation_timestamp = kwargs.get('creation_timestamp', None)
            self.last_updated_timestamp = kwargs.get('last_updated_timestamp', None)
        elif isinstance(config, dict):
            # 如果config是字典，直接使用
            self.parameters = config.get('parameters', {})
            self.symbols = config.get('symbols', [])
            self.strategy_id = config.get('strategy_id', '')
            self.content = config.get('content', {})
            self.language = config.get('language', 'python')
            self.env_affinity = config.get('env_affinity', {})
            self.creation_timestamp = config.get('creation_timestamp', None)
            self.last_updated_timestamp = config.get('last_updated_timestamp', None)
        else:
            # 使用kwargs或默认值
            self.parameters = kwargs.get('parameters', {})
            self.symbols = kwargs.get('symbols', [])
            self.strategy_id = kwargs.get('strategy_id', '')
            self.content = kwargs.get('content', {})
            self.language = kwargs.get('language', 'python')
            self.env_affinity = kwargs.get('env_affinity', {})
            self.creation_timestamp = kwargs.get('creation_timestamp', None)
            self.last_updated_timestamp = kwargs.get('last_updated_timestamp', None)
        
        # 初始化基类
        base_config = {
            "symbols": self.symbols,
            "parameters": self.parameters,
        }
        super().__init__(base_config)
        
        # 保存原始配置对象（在super().__init__之后，避免被覆盖）
        self.config = config
        
        # 初始化indicators属性
        self.indicators = {}
        self.buy_logic = self.parameters.get("buy_logic", {})
        self.sell_logic = self.parameters.get("sell_logic", {})

    def initialize(self):
        """根据策略配置初始化指标和规则。"""
        super().initialize()
        
        # 创建并初始化所有在策略中定义的指标实例
        for indicator_config in self.parameters.get("indicators", []):
            instance_id = indicator_config["id"]
            self.indicators[instance_id] = self._create_indicator(indicator_config)

    def _create_indicator(self, config: dict):
        """根据配置动态创建指标实例。"""
        class_path = config.get("indicator_class")
        indicator_name = config.get("name")

        if not class_path:
            warning_msg = (
                f"指标 '{indicator_name}' 的配置中缺少 'indicator_class' 字段，"
                "将跳过该指标。"
            )
            self.logger.warning(warning_msg)
            return None

        indicator_params = {
            k: v for k, v in config.items() 
            if k not in ["id", "name", "indicator_class"]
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
        # 如果没有指标配置，返回默认决策
        if not self.indicators:
            return {
                "action": "hold",
                "position_size": 0.0,
                "confidence": 0.5,
                "symbol": self.symbols[0] if self.symbols else "DEFAULT"
            }
        
        indicator_values = {}
        for instance_id, indicator in self.indicators.items():
            if indicator is not None:
                try:
                    # 计算指标值
                    indicator_values[instance_id] = indicator.calculate(data)
                except Exception as e:
                    self.logger.warning(f"指标 {instance_id} 计算失败: {e}")
                    indicator_values[instance_id] = None

        # 评估买入和卖出逻辑
        symbol_for_eval = self.symbols[0] if self.symbols else "DEFAULT"
        buy_signal = self._evaluate_logic(
            self.buy_logic, indicator_values, symbol_for_eval
        )
        sell_signal = self._evaluate_logic(
            self.sell_logic, indicator_values, symbol_for_eval
        )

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
            "symbol": self.symbols[0] if self.symbols else "DEFAULT"
        }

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

    def _apply_decision_logic(self, indicator_values):
        """
        应用决策逻辑，基于指标值生成决策
        
        Args:
            indicator_values: 指标值字典
            
        Returns:
            dict: 决策字典，包含action等字段
        """
        # 评估买入和卖出逻辑
        symbol_for_eval = self.symbols[0] if self.symbols else "DEFAULT"
        buy_signal = self._evaluate_logic(
            self.buy_logic, indicator_values, symbol_for_eval
        )
        sell_signal = self._evaluate_logic(
            self.sell_logic, indicator_values, symbol_for_eval
        )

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
            "symbol": symbol_for_eval
        }

    def _pre_decision_hooks(self, data):
        """钩子方法：在核心决策之前执行"""
        # 可以在这里添加预处理逻辑，如数据验证、风险检查等
        pass

    def _post_decision_hooks(self, data, decision):
        """钩子方法：在核心决策之后执行"""
        # 可以在这里添加后处理逻辑，如决策记录、通知等
        pass

    def _update_state(self, trade_decision):
        """钩子方法：更新内部状态"""
        # 可以在这里更新策略的内部状态，如持仓信息、统计数据等
        pass

    def generate_signals(self, timestamp=None, market_snapshot=None, market_data=None, **kwargs):
        """
        生成交易信号，兼容BaseStrategy接口
        
        Args:
            timestamp: 时间戳
            market_snapshot: 市场快照
            market_data: 市场数据
            **kwargs: 其他参数
            
        Returns:
            dict: 交易信号字典，键为股票代码，值为仓位
        """
        # 如果传入了多个参数，使用market_data作为主要数据源
        if market_data is not None:
            data = market_data
        elif market_snapshot is not None:
            data = market_snapshot
        else:
            # 兼容BaseTrader的单参数调用
            data = timestamp if timestamp is not None else {}
        
        # 调用核心决策逻辑
        decision = self._core_decision_logic(data)
        
        # 转换决策为信号格式
        if decision is None:
            return {}
        
        # 如果决策包含symbol，返回该symbol的信号
        if isinstance(decision, dict) and "symbol" in decision:
            symbol = decision["symbol"]
            position = decision.get("position", 0.0)
            return {symbol: position}
        
        # 否则返回默认信号
        return {}

    def generate_signal(self, timestamp=None, market_snapshot=None, market_data=None, **kwargs):
        """
        生成单个交易信号，兼容接口
        """
        return self.generate_signals(timestamp, market_snapshot, market_data, **kwargs)

    def execute(self, timestamp=None, market_data=None, **kwargs):
        """
        执行策略，兼容接口
        """
        # 调用核心决策逻辑
        if market_data is not None:
            return self._core_decision_logic(market_data, **kwargs)
        elif timestamp is not None:
            return self._core_decision_logic(timestamp, **kwargs)
        else:
            return self._core_decision_logic({}, **kwargs)

    def apply_decision_logic(self, data=None, **kwargs):
        """
        应用决策逻辑，兼容接口
        """
        return self._core_decision_logic(data, **kwargs)
