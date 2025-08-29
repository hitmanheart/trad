import random

from datetime import datetime

from core.data.structures import GeneratedStrategy
from strategies.market_env_judge import MarketEnv


class StrategyGenerator:
    """
    负责根据预定义的组件和规则，自动生成新的交易策略配置。
    """

    def __init__(self, search_space: dict):
        """
        初始化生成器。

        :param search_space: 一个定义了策略生成搜索空间的字典。
        """
        self.search_space = search_space

    def generate(self, strategy_id: str) -> GeneratedStrategy:
        """
        生成一个新的策略配置实例。

        :param strategy_id: 新生成策略的唯一标识符。
        :return: 一个 GeneratedStrategy 数据类的实例。
        """

        # 1. 生成指标实例配置
        indicators_config = []
        indicator_map = {}

        for name, params in self.search_space["indicators"].items():
            instance_id = f"{name.lower()}_{len(indicators_config)}"
            indicator_params = {"name": name, "id": instance_id}
            for param_name, values in params.items():
                indicator_params[param_name] = random.choice(values)
            indicators_config.append(indicator_params)

            if name not in indicator_map:
                indicator_map[name] = []
            indicator_map[name].append(instance_id)

        # 2. 随机选择买入和卖出条件
        num_buy_conditions = random.randint(1, len(self.search_space.get("buy_conditions", [])))
        num_sell_conditions = random.randint(1, len(self.search_space.get("sell_conditions", [])))

        buy_conditions_sample = random.sample(self.search_space.get("buy_conditions", []), num_buy_conditions)
        sell_conditions_sample = random.sample(self.search_space.get("sell_conditions", []), num_sell_conditions)

        def resolve_conditions(conditions_sample, indicator_map):
            resolved = []
            for cond in conditions_sample:
                indicator_name, operator, value = cond
                if indicator_name in indicator_map:
                    instance_id = random.choice(indicator_map[indicator_name])
                    resolved.append((instance_id, operator, value))
            return resolved

        buy_conditions = resolve_conditions(buy_conditions_sample, indicator_map)
        sell_conditions = resolve_conditions(sell_conditions_sample, indicator_map)

        if not buy_conditions or not sell_conditions:
            return self.generate(strategy_id)

        # 3. 生成随机的环境亲和度 (env_affinity)
        env_labels = [env.value for env in MarketEnv]
        affinity_scores = [random.random() for _ in env_labels]
        sum_scores = sum(affinity_scores)
        normalized_scores = [score / sum_scores for score in affinity_scores]
        env_affinity = dict(zip(env_labels, normalized_scores))

        # 4. 构建 GeneratedStrategy 实例
        strategy_content = {
            "class": "autogen.generated_strategy.GeneratedStrategy",
            "symbols": self.search_space.get("symbols", ["AAPL", "GOOG"]),
            "params": {
                "indicators": indicators_config,
                "buy_logic": {"operator": "AND", "conditions": buy_conditions},
                "sell_logic": {"operator": "AND", "conditions": sell_conditions},
            },
        }

        return GeneratedStrategy(
            strategy_id=strategy_id,
            content=str(strategy_content),  # 内容以字符串形式存储
            language="python",
            parameters=strategy_content["params"],
            env_affinity=env_affinity,
            creation_timestamp=datetime.utcnow(),
            last_updated_timestamp=datetime.utcnow(),
        )
