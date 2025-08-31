import copy
import random
import secrets

from datetime import datetime

from core.data.structures import GeneratedStrategy
from strategies.market_env_judge import MarketEnv

from .search_space import StrategySearchSpace


class StrategyGenerator:
    """
    负责根据预定义的组件和规则，自动生成新的交易策略配置。
    """

    def __init__(self, search_space: StrategySearchSpace):
        """
        初始化生成器。

        :param search_space: 一个定义了策略生成搜索空间的 StrategySearchSpace 对象。
        """
        self.search_space = self._convert_search_space(search_space)

    def _convert_search_space(self, search_space_obj: StrategySearchSpace) -> dict:
        """将 StrategySearchSpace 对象转换为生成器期望的字典格式。"""
        indicators = {}
        all_indicator_spaces = (
            search_space_obj.entry_signals
            + search_space_obj.exit_signals
            + search_space_obj.stop_loss_rules
            + search_space_obj.take_profit_rules
        )
        for ind_space in all_indicator_spaces:
            indicators[ind_space.name] = {
                "indicator_class": ind_space.indicator_class,  # 使用正确的键名
                "params": {p.name: p.range for p in ind_space.parameters},
            }

        # @TODO: The condition generation logic is basic and needs enhancement.
        # It should be able to generate more complex and realistic conditions.
        buy_conditions = [
            ("RSI", "<", 30),
            ("MACD", ">", 0),
            ("CCI", "<", -100),
        ]
        sell_conditions = [
            ("RSI", ">", 70),
            ("MACD", "<", 0),
            ("CCI", ">", 100),
        ]

        return {
            "indicators": indicators,
            "buy_conditions": buy_conditions,
            "sell_conditions": sell_conditions,
            "symbols": ["AAPL", "GOOG", "MSFT"],  # Default symbols
        }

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
        # 随机选择要使用的指标
        num_indicators = secrets.randbelow(min(len(self.search_space["indicators"]), 5)) + 1  # Select 1 to 5 indicators
        indicator_names_to_use = random.sample(list(self.search_space["indicators"].keys()), num_indicators)

        indicators_config = []
        indicator_map = {}

        for name in indicator_names_to_use:
            indicator_data = self.search_space["indicators"][name]
            instance_id = f"{name.lower()}_{len(indicators_config)}"

            indicator_params = {
                "name": name,
                "id": instance_id,
                "indicator_class": indicator_data.get("indicator_class"),
            }

            params_space = indicator_data.get("params", {})
            for param_name, values in params_space.items():
                if not values:
                    print(f"警告: 指标 '{name}' 的参数 '{param_name}' 的值范围为空。")
                    continue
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
            content=strategy_content,  # 内容以字典形式存储
            language="python",
            parameters=strategy_content["params"],
            env_affinity=env_affinity,
            creation_timestamp=datetime.utcnow(),
            last_updated_timestamp=datetime.utcnow(),
        )

    def mutate(self, strategy: GeneratedStrategy, max_retries: int = 10) -> GeneratedStrategy:
        """
        对给定的策略进行变异，生成一个新的策略实例。
        变异操作按预定概率选择，包括改变指标参数、增删逻辑条件、增删指标等。

        :param strategy: 要变异的原始策略。
        :param max_retries: 在放弃之前尝试变异的最大次数。
        :return: 一个新的、经过变异的 GeneratedStrategy 实例，如果失败则返回原策略副本。
        """
        for _ in range(max_retries):
            mutated_strategy = copy.deepcopy(strategy)
            params = mutated_strategy.parameters

            # 定义不同的变异算子及其执行概率
            mutation_operators = {
                self._mutate_indicator_parameter: 0.4,
                self._mutate_add_condition: 0.2,
                self._mutate_remove_condition: 0.2,
                self._mutate_env_affinity: 0.1,
                self._mutate_add_indicator: 0.05,
                self._mutate_remove_indicator: 0.05,
            }

            # 根据概率加权选择一个变异算子
            operator_func = random.choices(
                list(mutation_operators.keys()), weights=list(mutation_operators.values()), k=1
            )[0]

            # 执行变异
            success = operator_func(mutated_strategy)

            if success:
                mutated_strategy.last_updated_timestamp = datetime.utcnow()
                # 变异后需要验证和修复逻辑
                available_ids = {ind["id"] for ind in params.get("indicators", [])}
                if params.get("buy_logic", {}).get("conditions"):
                    params["buy_logic"]["conditions"] = self._validate_and_repair_conditions(
                        params["buy_logic"]["conditions"], available_ids
                    )
                if params.get("sell_logic", {}).get("conditions"):
                    params["sell_logic"]["conditions"] = self._validate_and_repair_conditions(
                        params["sell_logic"]["conditions"], available_ids
                    )

                # 确保修复后逻辑不为空
                if params.get("buy_logic", {}).get("conditions") and params.get("sell_logic", {}).get("conditions"):
                    # 修复：在返回前，根据更新后的参数重建content
                    strategy_content = {
                        "class": "autogen.generated_strategy.GeneratedStrategy",
                        "symbols": self.search_space.get("symbols", ["AAPL", "GOOG"]),
                        "params": params,
                    }
                    mutated_strategy.content = strategy_content
                    mutated_strategy.last_updated_timestamp = datetime.utcnow()
                    return mutated_strategy

        # 变异失败，返回一个基于原始策略参数重新创建的、干净的实例
        strategy_content = {
            "class": "autogen.generated_strategy.GeneratedStrategy",
            "symbols": self.search_space.get("symbols", ["AAPL", "GOOG"]),
            "params": strategy.parameters,
        }
        return GeneratedStrategy(
            strategy_id=strategy.strategy_id,  # 保持ID不变
            content=strategy_content,
            language="python",
            parameters=copy.deepcopy(strategy.parameters),
            env_affinity=copy.deepcopy(strategy.env_affinity),
            creation_timestamp=strategy.creation_timestamp,  # 保持原始创建时间
            last_updated_timestamp=datetime.utcnow(),
        )

    def _mutate_indicator_parameter(self, strategy: GeneratedStrategy) -> bool:
        """变异单个指标的某个参数。"""
        params = strategy.parameters
        indicators = params.get("indicators")
        if not indicators:
            return False

        indicator_to_mutate = secrets.choice(indicators)
        indicator_name = indicator_to_mutate.get("name")

        if not (indicator_name and indicator_name in self.search_space["indicators"]):
            return False

        indicator_space = self.search_space["indicators"][indicator_name]
        if not indicator_space:
            return False

        param_to_mutate = secrets.choice(list(indicator_space.keys()))

        if param_to_mutate in indicator_to_mutate:
            current_value = indicator_to_mutate[param_to_mutate]
            possible_values = [v for v in indicator_space[param_to_mutate] if v != current_value]
            if not possible_values:
                return False

            new_value = secrets.choice(possible_values)
            indicator_to_mutate[param_to_mutate] = new_value
            return True
        return False

    def _mutate_add_condition(self, strategy: GeneratedStrategy) -> bool:
        """向买入或卖出逻辑中添加一个新条件。"""
        params = strategy.parameters
        logic_to_mutate = secrets.choice(["buy_logic", "sell_logic"])
        search_space_key = "buy_conditions" if logic_to_mutate == "buy_logic" else "sell_conditions"
        conditions_space = self.search_space.get(search_space_key)

        if not conditions_space or not params.get("indicators"):
            return False

        indicator_map = self._get_indicator_map(params)

        for _ in range(10):  # 尝试10次找到一个可用的新条件
            new_condition_template = secrets.choice(conditions_space)
            resolved_cond = self._resolve_conditions([new_condition_template], indicator_map)
            if resolved_cond:
                if logic_to_mutate not in params:
                    params[logic_to_mutate] = {"operator": "AND", "conditions": []}
                params[logic_to_mutate]["conditions"].append(resolved_cond[0])
                return True
        return False

    def _mutate_remove_condition(self, strategy: GeneratedStrategy) -> bool:
        """从买入或卖出逻辑中移除一个条件。"""
        params = strategy.parameters
        logic_to_mutate = secrets.choice(["buy_logic", "sell_logic"])

        if (
            not params.get(logic_to_mutate)
            or not params[logic_to_mutate].get("conditions")
            or len(params[logic_to_mutate]["conditions"]) <= 1
        ):
            return False  # 至少保留一个条件

        conditions = params[logic_to_mutate]["conditions"]
        condition_to_remove = secrets.choice(conditions)
        conditions.remove(condition_to_remove)
        return True

    def _mutate_add_indicator(self, strategy: GeneratedStrategy) -> bool:
        """向策略中添加一个新指标。"""
        params = strategy.parameters
        available_indicators = list(self.search_space["indicators"].keys())
        if not available_indicators:
            return False

        indicator_name = secrets.choice(available_indicators)
        indicator_space = self.search_space["indicators"][indicator_name]

        instance_id = f"{indicator_name.lower()}_{len(params.get('indicators', []))}"
        new_indicator = {"name": indicator_name, "id": instance_id}
        for param_name, values in indicator_space.items():
            new_indicator[param_name] = secrets.choice(values)

        if "indicators" not in params:
            params["indicators"] = []
        params["indicators"].append(new_indicator)
        return True

    def _mutate_remove_indicator(self, strategy: GeneratedStrategy) -> bool:
        """从策略中移除一个指标（并清理相关逻辑）。"""
        params = strategy.parameters
        indicators = params.get("indicators")
        if not indicators or len(indicators) <= 1:  # 至少保留一个指标
            return False

        indicator_to_remove = secrets.choice(indicators)
        indicators.remove(indicator_to_remove)
        # 后续的 _validate_and_repair_conditions 会处理悬空的逻辑
        return True

    def _get_indicator_map(self, params: dict) -> dict:
        """辅助函数：从参数字典中构建指标名称到ID列表的映射。"""
        indicator_map = {}
        for ind_cfg in params.get("indicators", []):
            name = ind_cfg.get("name")
            if name not in indicator_map:
                indicator_map[name] = []
            indicator_map[name].append(ind_cfg["id"])
        return indicator_map

    def _mutate_env_affinity(self, strategy: GeneratedStrategy) -> bool:
        """对环境亲和度进行变异。"""
        if not strategy.env_affinity:
            return False

        env_labels = list(strategy.env_affinity.keys())
        if len(env_labels) < 2:
            return False  # 至少需要两个环境才能进行有意义的变异

        # 随机选择两个环境，交换它们的亲和度分数
        env1, env2 = random.sample(env_labels, 2)

        # 或者更柔和的变异：从一个环境的亲和度中取一小部分，加到另一个环境中
        amount_to_shift = strategy.env_affinity[env1] * random.uniform(0.1, 0.5)
        strategy.env_affinity[env1] -= amount_to_shift
        strategy.env_affinity[env2] += amount_to_shift

        # 重新归一化以确保总和为1
        total_affinity = sum(strategy.env_affinity.values())
        if total_affinity > 0:
            for env in strategy.env_affinity:
                strategy.env_affinity[env] /= total_affinity

        return True

    def _validate_and_repair_conditions(self, conditions: list, available_indicator_ids: set) -> list:
        """验证并修复条件，确保所有引用的指标实例都存在。"""
        repaired_conditions = []
        for cond in conditions:
            # 条件是一个元组，例如 ('rsi_1', '<', 30) 或 ('macd_2', '>', 'rsi_1')
            left_id = cond[0]
            right_val = cond[2]

            # 验证左侧指标ID
            left_id_valid = left_id in available_indicator_ids

            # 验证右侧（如果它也是一个指标ID）
            right_id_valid = True
            if isinstance(right_val, str) and any(char.isdigit() for char in right_val):  # 简单判断是否为ID
                if right_val not in available_indicator_ids:
                    right_id_valid = False

            if left_id_valid and right_id_valid:
                repaired_conditions.append(cond)
            # else:
            #   可以添加更复杂的修复逻辑，例如替换为随机的有效指标

        return repaired_conditions

    def crossover(self, parent1: GeneratedStrategy, parent2: GeneratedStrategy, child_id: str) -> GeneratedStrategy:
        """
        对两个父策略进行交叉操作，生成一个新的子策略。
        支持均匀交叉和两-点交叉，并随机选择一种方式。

        :param parent1: 第一个父策略。
        :param parent2: 第二个父策略。
        :param child_id: 子策略的ID。
        :return: 一个新的、经过交叉的 GeneratedStrategy 实例。
        """
        params1 = parent1.parameters
        params2 = parent2.parameters

        child_params = {
            "indicators": [],
            "buy_logic": {"operator": "AND", "conditions": []},
            "sell_logic": {"operator": "AND", "conditions": []},
        }

        # 随机选择交叉方法：uniform 或 two_point
        crossover_method = random.choice(["uniform", "two_point"])

        # 1. 交叉指标
        indicators1 = params1.get("indicators", [])
        indicators2 = params2.get("indicators", [])
        if crossover_method == "uniform":
            child_params["indicators"] = self._uniform_crossover(indicators1, indicators2)
        else:  # two_point
            child_params["indicators"] = self._two_point_crossover(indicators1, indicators2)

        # 获取所有可用指标的ID集合，用于后续验证
        available_indicator_ids = {ind["id"] for ind in child_params["indicators"]}

        # 2. 交叉买入逻辑
        buy_conditions1 = params1.get("buy_logic", {}).get("conditions", [])
        buy_conditions2 = params2.get("buy_logic", {}).get("conditions", [])
        if crossover_method == "uniform":
            raw_buy_conditions = self._uniform_crossover(buy_conditions1, buy_conditions2)
        else:  # two_point
            raw_buy_conditions = self._two_point_crossover(buy_conditions1, buy_conditions2)
        child_params["buy_logic"]["conditions"] = self._validate_and_repair_conditions(
            raw_buy_conditions, available_indicator_ids
        )

        # 3. 交叉卖出逻辑
        sell_conditions1 = params1.get("sell_logic", {}).get("conditions", [])
        sell_conditions2 = params2.get("sell_logic", {}).get("conditions", [])
        if crossover_method == "uniform":
            raw_sell_conditions = self._uniform_crossover(sell_conditions1, sell_conditions2)
        else:  # two_point
            raw_sell_conditions = self._two_point_crossover(sell_conditions1, sell_conditions2)
        child_params["sell_logic"]["conditions"] = self._validate_and_repair_conditions(
            raw_sell_conditions, available_indicator_ids
        )

        # 4. 交叉环境亲和度 (随机选择一个父代)
        if random.random() < 0.5:
            child_env_affinity = copy.deepcopy(parent1.env_affinity)
        else:
            child_env_affinity = copy.deepcopy(parent2.env_affinity)

        # 如果交叉后没有有效的买入或卖出条件，则认为交叉失败，返回其中一个父代的副本
        if not child_params["buy_logic"]["conditions"] or not child_params["sell_logic"]["conditions"]:
            return copy.deepcopy(random.choice([parent1, parent2]))

        strategy_content = {
            "class": "autogen.generated_strategy.GeneratedStrategy",
            "symbols": self.search_space.get("symbols", ["AAPL", "GOOG"]),
            "params": child_params,
        }

        return GeneratedStrategy(
            strategy_id=child_id,
            content=strategy_content,  # 修复：移除str()转换
            language="python",
            parameters=child_params,
            env_affinity=child_env_affinity,
            creation_timestamp=datetime.utcnow(),
            last_updated_timestamp=datetime.utcnow(),
        )

    def _uniform_crossover(self, list1: list, list2: list) -> list:
        """对两个列表执行均匀交叉。"""
        child = []
        len1, len2 = len(list1), len(list2)
        max_len = max(len1, len2)
        for i in range(max_len):
            if i < len1 and i < len2:
                # 如果两个父代都有此位置的元素，则随机选择一个
                child.append(copy.deepcopy(random.choice([list1[i], list2[i]])))
            elif i < len1:
                # 只在父代1中存在
                if random.random() < 0.5:  # 50%的概率包含
                    child.append(copy.deepcopy(list1[i]))
            elif i < len2:
                # 只在父代2中存在
                if random.random() < 0.5:  # 50%的概率包含
                    child.append(copy.deepcopy(list2[i]))
        return child

    def _two_point_crossover(self, list1: list, list2: list) -> list:
        """对两个列表执行两点交叉。"""
        len1, len2 = len(list1), len(list2)
        if len1 == 0 or len2 == 0:
            return copy.deepcopy(list1 or list2)

        cxpoint1 = random.randint(0, min(len1, len2))
        cxpoint2 = random.randint(cxpoint1, min(len1, len2))

        child = list1[:cxpoint1] + list2[cxpoint1:cxpoint2] + list1[cxpoint2:]
        return [copy.deepcopy(item) for item in child]
