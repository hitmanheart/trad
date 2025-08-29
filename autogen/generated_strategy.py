import copy
import importlib

from strategies.base_trader import BaseTrader


class GeneratedStrategy(BaseTrader):
    """
    一个由配置驱动的通用策略模板。
    该策略的逻辑由传入的配置动态定义，包括使用哪些指标、如何组合它们以及交易逻辑。
    """

    def __init__(self, config=None):
        """初始化策略"""
        super().__init__(config)
        self.params = self.config.get("params", {})
        self.symbols = self.config.get("symbols", [])

    def clone(self):
        """创建并返回当前策略的一个深层副本。"""
        cloned_config = copy.deepcopy(self.config)
        return GeneratedStrategy(config=cloned_config)

    def initialize(self):
        """根据策略配置初始化指标和规则。"""
        super().initialize()  # 调用基类的initialize方法
        self.indicators = {}
        self.buy_logic = self.params.get("buy_logic", {})
        self.sell_logic = self.params.get("sell_logic", {})

        # 创建并初始化所有在策略中定义的指标实例
        for indicator_config in self.params.get("indicators", []):
            instance_id = indicator_config["id"]
            self.indicators[instance_id] = self._create_indicator(indicator_config)

    def get_params(self):
        """返回策略的参数。"""
        return self.params

    def set_params(self, params):
        """设置策略的参数。"""
        self.params = params
        self.config["params"] = params
        # 参数更新后需要重新初始化
        self.initialize()

    def _create_indicator(self, config: dict):
        """根据配置动态创建指标实例。"""
        class_path = config.get("indicator_class")
        indicator_name = config.get("name")  # 用于日志记录

        if not class_path:
            self.logger.warning(f"指标 '{indicator_name}' 的配置中缺少 'indicator_class' 字段，将跳过该指标。")
            return None

        # 从配置中提取参数, 排除非参数键
        indicator_params = {
            k: v for k, v in config.items() if k not in ["id", "name", "indicator_class"]
        }

        try:
            # 动态导入模块和类
            module_path, class_name = class_path.rsplit('.', 1)
            module = importlib.import_module(module_path)
            indicator_class = getattr(module, class_name)
        except (ImportError, AttributeError, ValueError) as e:
            self.logger.error(f"无法从路径 '{class_path}' 加载指标类: {e}")
            return None

        try:
            # 使用提取的参数实例化指标
            return indicator_class(**indicator_params)
        except Exception as e:
            self.logger.error(f"创建指标 '{indicator_name}' ({class_path}) 实例失败: {e}")
            return None

    def _core_decision_logic(self, data, market_data=None, portfolio=None):
        """在每个时间切片上执行策略逻辑。"""
        # 1. 更新所有指标的值
        indicator_values = {}
        for instance_id, indicator in self.indicators.items():
            if indicator:
                # 假设指标的 calculate 方法接收历史数据并返回一个值或一个包含值的字典
                # 注意：这里的 `data.get_history_data()` 需要根据实际情况调整，以传递正确的数据
                try:
                    if hasattr(data, "get_history_data"):
                        indicator_values[instance_id] = indicator.calculate(data.get_history_data())
                    else:
                        # 使用当前数据作为默认值
                        indicator_values[instance_id] = indicator.calculate(data)
                except Exception as e:
                    self.logger.warning(f"指标 {instance_id} 计算失败: {e}")
                    indicator_values[instance_id] = None

        # 2. 遍历所有资产，评估交易条件
        # 默认决策
        decision = self.generate_empty_decision()

        # 如果没有配置符号，尝试从数据中获取
        symbols_to_check = self.symbols or []
        if not symbols_to_check and hasattr(data, "symbol"):
            symbols_to_check = [data.symbol]
        elif not symbols_to_check and isinstance(data, dict) and "symbol" in data:
            symbols_to_check = [data["symbol"]]

        for symbol in symbols_to_check:
            # 3. 评估买入条件
            if self._evaluate_logic(self.buy_logic, indicator_values, symbol):
                decision = {
                    "action": "buy",
                    "symbol": symbol,
                    "position": 1.0,
                    "amount": 100,  # 默认数量
                    "price": 0.0,
                    "confidence": 0.8,
                }
                break

            # 4. 评估卖出条件
            elif self._evaluate_logic(self.sell_logic, indicator_values, symbol):
                decision = {
                    "action": "sell",
                    "symbol": symbol,
                    "position": 0.0,
                    "amount": 100,  # 默认数量
                    "price": 0.0,
                    "confidence": 0.8,
                }
                break

        return decision

    def _evaluate_logic(self, logic: dict, values: dict, symbol: str) -> bool:
        """评估买入或卖出逻辑。"""
        if not logic or not logic.get("conditions"):
            return False

        operator = logic.get("operator", "AND").upper()
        results = []

        for cond in logic["conditions"]:
            instance_id, op, value = cond

            # 获取指标的当前值
            # 注意：这部分假设 `values[instance_id]` 返回一个可以直接比较的数值
            # 或者一个包含特定symbol键的字典，例如 `values[instance_id][symbol]`
            current_value = values.get(instance_id)
            if isinstance(current_value, dict):
                current_value = current_value.get(symbol)

            if current_value is None:
                continue

            # 执行比较
            if op == "cross_above":
                # 'cross_above' 的逻辑需要前一刻的值，这里简化处理
                # 真实的实现需要指标能够提供历史值
                # 暂时我们将其视为 'greater_than'
                results.append(current_value > value)
            elif op == "cross_below":
                results.append(current_value < value)
            elif op == "greater_than":
                results.append(current_value > value)
            elif op == "less_than":
                results.append(current_value < value)
            # ...可以扩展更多操作符

        if not results:
            return False

        if operator == "AND":
            return all(results)
        elif operator == "OR":
            return any(results)

        return False
