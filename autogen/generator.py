import secrets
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

    def _resolve_conditions(self, conditions_sample, indicator_map):
        resolved = []
        for cond in conditions_sample:
            indicator_name, operator, value_or_indicator = cond

            # Resolve the left-hand side (must be an indicator)
            if indicator_name not in indicator_map:
                continue  # Skip condition if indicator not present in the strategy

            instance_id = secrets.choice(indicator_map[indicator_name])

            # Resolve the right-hand side if it's also an indicator
            if value_or_indicator in indicator_map:
                value_instance_id = secrets.choice(indicator_map[value_or_indicator])
                resolved.append((instance_id, operator, value_instance_id))
            else:
                # Otherwise, treat it as a literal value
                resolved.append((instance_id, operator, value_or_indicator))

        return resolved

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
                indicator_params[param_name] = secrets.choice(values)
            indicators_config.append(indicator_params)

            if name not in indicator_map:
                indicator_map[name] = []
            indicator_map[name].append(instance_id)

        # 2. 随机选择买入和卖出条件
        num_buy_conditions = secrets.randbelow(len(self.search_space.get("buy_conditions", []))) + 1
        num_sell_conditions = secrets.randbelow(len(self.search_space.get("sell_conditions", []))) + 1

        buy_conditions_sample = random.sample(self.search_space.get("buy_conditions", []), num_buy_conditions)
        sell_conditions_sample = random.sample(self.search_space.get("sell_conditions", []), num_sell_conditions)

        buy_conditions = self._resolve_conditions(buy_conditions_sample, indicator_map)
        sell_conditions = self._resolve_conditions(sell_conditions_sample, indicator_map)

        if not buy_conditions or not sell_conditions:
            return self.generate(strategy_id)

        # 3. 生成随机的环境亲和度 (env_affinity)
        env_labels = [env.value for env in MarketEnv]
        affinity_scores = [secrets.randbelow(1000000) / 1000000.0 for _ in env_labels]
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

    def mutate(self, strategy: GeneratedStrategy) -> GeneratedStrategy:
        """
        对给定的策略进行变异，生成一个新的策略实例。
        变异可能包括改变指标参数、买卖逻辑。

        :param strategy: 要变异的原始策略。
        :return: 一个新的、经过变异的 GeneratedStrategy 实例。
        """
        mutated_strategy = strategy.clone()
        params = mutated_strategy.get_params()

        mutation_type = secrets.choice(["indicator", "logic"])

        if mutation_type == "indicator" and params.get("indicators"):
            indicator_to_mutate = secrets.choice(params["indicators"])
            indicator_name = indicator_to_mutate.get("name")

            if indicator_name and indicator_name in self.search_space["indicators"]:
                indicator_space = self.search_space["indicators"][indicator_name]
                # Ensure there are parameters to mutate
                if not indicator_space:
                    return mutated_strategy
                param_to_mutate = secrets.choice(list(indicator_space.keys()))

                if param_to_mutate in indicator_to_mutate:
                    new_value = secrets.choice(indicator_space[param_to_mutate])
                    indicator_to_mutate[param_to_mutate] = new_value

        elif mutation_type == "logic":
            logic_to_mutate = secrets.choice(["buy_logic", "sell_logic"])

            if params.get(logic_to_mutate) and params[logic_to_mutate].get("conditions"):
                conditions = params[logic_to_mutate]["conditions"]
                if not conditions:
                    return mutated_strategy  # No conditions to mutate

                condition_index = secrets.randbelow(len(conditions))

                search_space_key = "buy_conditions" if logic_to_mutate == "buy_logic" else "sell_conditions"
                conditions_space = self.search_space.get(search_space_key)
                if not conditions_space:
                    return mutated_strategy

                new_condition_template = secrets.choice(conditions_space)

                indicator_map = {}
                for ind_cfg in params.get("indicators", []):
                    if ind_cfg["name"] not in indicator_map:
                        indicator_map[ind_cfg["name"]] = []
                    indicator_map[ind_cfg["name"]].append(ind_cfg["id"])

                resolved_cond = self._resolve_conditions([new_condition_template], indicator_map)
                if resolved_cond:
                    conditions[condition_index] = resolved_cond[0]

        mutated_strategy.set_params(params)
        mutated_strategy.last_updated_timestamp = datetime.utcnow()

        return mutated_strategy
