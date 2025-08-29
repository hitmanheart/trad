import random


class StrategyGenerator:
    """
    负责根据预定义的组件和规则，自动生成新的交易策略配置。
    """

    def __init__(self, search_space: dict):
        """
        初始化生成器。

        :param search_space: 一个定义了策略生成搜索空间的字典。
                              例如: {
                                  'indicators': {
                                      'SMA': {'window': [10, 20, 50]},
                                      'RSI': {'period': [14, 21]}
                                  },
                                  'buy_conditions': [
                                      ('SMA', 'cross_above', 'close'),
                                      ('RSI', 'less_than', 30)
                                  ],
                                  'sell_conditions': [
                                      ('SMA', 'cross_below', 'close'),
                                      ('RSI', 'greater_than', 70)
                                  ]
                              }
        """
        self.search_space = search_space

    def generate(self, strategy_id: str) -> dict:
        """
        生成一个新的策略配置。

        :param strategy_id: 新生成策略的唯一标识符。
        :return: 一个包含策略配置的字典。
        """

        # 1. 生成指标实例配置
        indicators_config = []
        indicator_map = {} # 映射指标名称 (例如, 'SMA') 到实例ID (例如, 'sma_1')

        # 为每种指标类型创建一个实例
        for name, params in self.search_space['indicators'].items():
            instance_id = f"{name.lower()}_{len(indicators_config)}"
            indicator_params = {'name': name, 'id': instance_id}
            for param_name, values in params.items():
                indicator_params[param_name] = random.choice(values)
            indicators_config.append(indicator_params)

            if name not in indicator_map:
                indicator_map[name] = []
            indicator_map[name].append(instance_id)

        # 2. 从搜索空间中随机选择买入和卖出条件模板
        num_buy_conditions = random.randint(1, len(self.search_space.get('buy_conditions', [])))
        num_sell_conditions = random.randint(1, len(self.search_space.get('sell_conditions', [])))

        buy_conditions_sample = random.sample(self.search_space.get('buy_conditions', []), num_buy_conditions)
        sell_conditions_sample = random.sample(self.search_space.get('sell_conditions', []), num_sell_conditions)

        def resolve_conditions(conditions_sample, indicator_map):
            """将条件模板解析为引用具体指标实例的条件。"""
            resolved = []
            for cond in conditions_sample:
                indicator_name, operator, value = cond
                if indicator_name in indicator_map:
                    # 如果同类型指标有多个实例，随机选择一个
                    instance_id = random.choice(indicator_map[indicator_name])
                    resolved.append((instance_id, operator, value))
            return resolved

        buy_conditions = resolve_conditions(buy_conditions_sample, indicator_map)
        sell_conditions = resolve_conditions(sell_conditions_sample, indicator_map)

        # 确保我们至少有一个有效的买入和卖出条件
        if not buy_conditions or not sell_conditions:
            return self.generate(strategy_id) # 重新生成

        strategy_config = {
            'id': strategy_id,
            'name': strategy_id,
            'enabled': True,
            'class': 'autogen.generated_strategy.GeneratedStrategy',
            'symbols': self.search_space.get('symbols', ['AAPL', 'GOOG']),
            'params': {
                'indicators': indicators_config,
                'buy_logic': {'operator': 'AND', 'conditions': buy_conditions},
                'sell_logic': {'operator': 'AND', 'conditions': sell_conditions},
            }
        }

        return strategy_config
