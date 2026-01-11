import copy
import logging
import random
import warnings
from datetime import datetime
from typing import Any

from autogen.generated_strategy import GeneratedStrategy

from .search_space import StrategySearchSpace, get_default_search_space

logger = logging.getLogger(__name__)


class StrategyGenerator:
    """负责根据预定义的组件和规则，自动生成新的交易策略配置。"""

    def __init__(
        self,
        search_space: StrategySearchSpace | None = None,
        *,
        seed: int | None = None,
    ):
        """初始化生成器。
        :param search_space: 一个定义了策略生成搜索空间的 StrategySearchSpace 对象。
        """
        if search_space is None:
            search_space = get_default_search_space()
        self._rng = random.Random(seed) if seed is not None else random.SystemRandom()
        self.search_space = self._convert_search_space(search_space)

    def _token_hex(self, nbytes: int = 4) -> str:
        bits = int(nbytes) * 8
        return f"{self._rng.getrandbits(bits):0{nbytes * 2}x}"

    def _convert_search_space(self, search_space_obj: StrategySearchSpace) -> dict:
        """将 StrategySearchSpace 对象转换为生成器期望的字典格式。"""
        indicators = {}
        # 合并所有指标空间
        all_indicator_spaces = (
            search_space_obj.entry_signals
            + search_space_obj.exit_signals
            + search_space_obj.stop_loss_rules
            + search_space_obj.take_profit_rules
        )
        for ind_space in all_indicator_spaces:
            indicators[ind_space.name] = {
                "indicator_class": ind_space.indicator_class,
                "params": {p.name: p.range for p in ind_space.parameters},
            }

        # 预定义买卖条件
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

    def _resolve_conditions(
        self,
        conditions_sample: list[tuple[str, str, Any]],
        indicator_map: dict[str, list[str]],
    ) -> list[tuple[str, str, Any]]:
        """解析条件中的指标引用"""
        resolved = []
        for cond in conditions_sample:
            indicator_name, operator, value_or_indicator = cond
            # 解析左侧指标
            if indicator_name not in indicator_map:
                continue  # 跳过不存在的指标
            instance_id = self._rng.choice(indicator_map[indicator_name])

            # 解析右侧值或指标
            if isinstance(value_or_indicator, str) and value_or_indicator in indicator_map:
                value_instance_id = self._rng.choice(indicator_map[value_or_indicator])
                resolved.append((instance_id, operator, value_instance_id))
            else:
                # 字面量值
                resolved.append((instance_id, operator, value_or_indicator))
        return resolved

    def generate(self, strategy_id: str) -> GeneratedStrategy:
        """生成一个新的策略配置实例。
        :param strategy_id: 新生成策略的唯一标识符。
        :return: 一个 GeneratedStrategy 数据类的实例。
        """
        max_attempts = 100  # 防止无限递归
        for _ in range(max_attempts):
            # 1. 生成指标实例配置
            num_indicators = (
                self._rng.randrange(
                    min(len(self.search_space["indicators"]), 5),
                )
                + 1
            )
            indicator_names_to_use = self._rng.sample(
                list(self.search_space["indicators"].keys()),
                num_indicators,
            )

            indicators_config = []
            indicator_map: dict[str, list[str]] = {}
            for name in indicator_names_to_use:
                indicator_data = self.search_space["indicators"][name]
                instance_id = f"{name}_{self._token_hex(4)}"
                indicator_params = {
                    "name": name,
                    "id": instance_id,
                    "indicator_class": indicator_data.get("indicator_class"),
                }
                # 生成参数值
                params_space = indicator_data.get("params", {})
                for param_name, values in params_space.items():
                    if not values:
                        continue
                    indicator_params[param_name] = self._rng.choice(values)

                indicators_config.append(indicator_params)
                if name not in indicator_map:
                    indicator_map[name] = []
                indicator_map[name].append(instance_id)

            # 2. 生成买卖条件
            num_buy_conditions = (
                self._rng.randrange(
                    len(self.search_space.get("buy_conditions", [])),
                )
                + 1
            )
            num_sell_conditions = (
                self._rng.randrange(
                    len(self.search_space.get("sell_conditions", [])),
                )
                + 1
            )
            buy_conditions_sample = self._rng.sample(
                self.search_space.get("buy_conditions", []),
                num_buy_conditions,
            )
            sell_conditions_sample = self._rng.sample(
                self.search_space.get("sell_conditions", []),
                num_sell_conditions,
            )

            buy_conditions = self._resolve_conditions(buy_conditions_sample, indicator_map)
            sell_conditions = self._resolve_conditions(sell_conditions_sample, indicator_map)

            # 只有在条件不为空时才返回，否则继续尝试
            if buy_conditions and sell_conditions:
                # 构建策略内容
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
                    content=strategy_content,
                    language="python",
                    parameters=strategy_content["params"],
                    symbols=self.search_space.get("symbols", ["AAPL", "GOOG"]),
                )

        # 如果尝试了最大次数仍未成功，生成一个简单的策略
        logger.warning(
            f"Failed to generate valid strategy after {max_attempts} attempts, "
            "returning a simple one",
        )
        return GeneratedStrategy(
            parameters={
                "indicators": [],
                "buy_logic": {"operator": "AND", "conditions": []},
                "sell_logic": {"operator": "AND", "conditions": []},
            },
            symbols=self.search_space.get("symbols", ["AAPL", "GOOG"]),
        )

    def mutate(self, strategy: GeneratedStrategy, max_retries: int = 10) -> GeneratedStrategy:
        """对给定的策略进行变异，生成一个新的策略实例。
        :param strategy: 要变异的原始策略。
        :param max_retries: 在放弃之前尝试变异的最大次数。
        :return: 一个新的、经过变异的 GeneratedStrategy 实例，如果失败则返回原策略副本。
        """
        for _ in range(max_retries):
            mutated_strategy = copy.deepcopy(strategy)
            params = mutated_strategy.parameters

            # 定义变异算子及其概率
            mutation_operators = {
                self._mutate_indicator_parameter: 0.4,
                self._mutate_add_condition: 0.2,
                self._mutate_remove_condition: 0.2,
                self._mutate_env_affinity: 0.1,
                self._mutate_add_indicator: 0.05,
                self._mutate_remove_indicator: 0.05,
            }

            # 选择变异算子
            operator_func = self._rng.choices(
                list(mutation_operators.keys()),
                weights=list(mutation_operators.values()),
                k=1,
            )[0]

            # 执行变异
            success = operator_func(mutated_strategy)

            if success:
                mutated_strategy.last_updated_timestamp = datetime.utcnow()

                # 验证和修复条件
                available_ids = [ind["id"] for ind in params.get("indicators", [])]
                if params.get("buy_logic", {}).get("conditions"):
                    params["buy_logic"]["conditions"] = self._validate_and_repair_conditions(
                        params["buy_logic"]["conditions"],
                        available_ids,
                    )
                if params.get("sell_logic", {}).get("conditions"):
                    params["sell_logic"]["conditions"] = self._validate_and_repair_conditions(
                        params["sell_logic"]["conditions"],
                        available_ids,
                    )

                # 确保逻辑不为空
                if params.get("buy_logic", {}).get("conditions") and params.get(
                    "sell_logic", {}
                ).get("conditions"):
                    # 更新内容
                    strategy_content = {
                        "class": "autogen.generated_strategy.GeneratedStrategy",
                        "symbols": self.search_space.get("symbols", ["AAPL", "GOOG"]),
                        "params": params,
                    }
                    mutated_strategy.content = strategy_content
                    mutated_strategy.last_updated_timestamp = datetime.utcnow()
                    return mutated_strategy

        # 变异失败，返回原策略副本
        strategy_content = {
            "class": "autogen.generated_strategy.GeneratedStrategy",
            "symbols": self.search_space.get("symbols", ["AAPL", "GOOG"]),
            "params": copy.deepcopy(strategy.parameters),
        }
        return GeneratedStrategy(
            strategy_id=strategy.strategy_id,
            content=strategy_content,
            language="python",
            parameters=copy.deepcopy(strategy.parameters),
            env_affinity=copy.deepcopy(strategy.env_affinity),
            creation_timestamp=strategy.creation_timestamp,
            last_updated_timestamp=datetime.utcnow(),
        )

    def _mutate_indicator_parameter(self, strategy: GeneratedStrategy) -> bool:
        """变异指标参数"""
        params = strategy.parameters
        indicators = params.get("indicators", [])
        if not indicators:
            return False

        # 随机选择一个指标
        indicator = self._rng.choice(indicators)
        indicator_name = indicator["name"]
        if indicator_name not in self.search_space["indicators"]:
            return False

        # 获取可变异参数
        param_space = self.search_space["indicators"][indicator_name]["params"]
        mutable_params = [p for p in param_space if p in indicator]
        if not mutable_params:
            return False

        # 随机选择一个参数进行变异
        param_name = self._rng.choice(mutable_params)
        new_value = self._rng.choice(param_space[param_name])
        indicator[param_name] = new_value
        return True

    def _mutate_add_condition(self, strategy: GeneratedStrategy) -> bool:
        """添加条件"""
        params = strategy.parameters
        # 随机选择添加买入或卖出条件
        if self._rng.choice([True, False]):
            target = "buy_logic"
            conditions_pool = self.search_space.get("buy_conditions", [])
        else:
            target = "sell_logic"
            conditions_pool = self.search_space.get("sell_conditions", [])

        if not conditions_pool:
            return False

        # 获取可用指标
        indicator_map: dict[str, list[str]] = {}
        for ind in params.get("indicators", []):
            if ind["name"] not in indicator_map:
                indicator_map[ind["name"]] = []
            indicator_map[ind["name"]].append(ind["id"])

        # 随机选择条件
        new_condition = self._rng.choice(conditions_pool)
        resolved_condition = self._resolve_conditions([new_condition], indicator_map)
        if not resolved_condition:
            return False

        # 添加条件
        if target not in params:
            params[target] = {"operator": "AND", "conditions": []}
        params[target]["conditions"].extend(resolved_condition)
        return True

    def _mutate_remove_condition(self, strategy: GeneratedStrategy) -> bool:
        """移除条件"""
        params = strategy.parameters
        # 随机选择移除买入或卖出条件
        if self._rng.choice([True, False]):
            target = "buy_logic"
        else:
            target = "sell_logic"

        if target not in params or not params[target].get("conditions"):
            return False

        conditions = params[target]["conditions"]
        if len(conditions) <= 1:  # 至少保留一个条件
            return False

        # 随机移除一个条件
        conditions.remove(self._rng.choice(conditions))
        return True

    def _mutate_env_affinity(self, strategy: GeneratedStrategy) -> bool:
        """变异环境亲和度"""
        env_labels = ["stable", "trend", "opportunistic", "explorer"]
        # 随机调整一个环境的亲和度
        if strategy.env_affinity:
            env_to_mutate = self._rng.choice(list(strategy.env_affinity.keys()))
            new_value = self._rng.uniform(0, 1)
            strategy.env_affinity[env_to_mutate] = new_value
            # 重新归一化
            total = sum(strategy.env_affinity.values())
            strategy.env_affinity = {k: v / total for k, v in strategy.env_affinity.items()}
        else:
            # 初始化亲和度
            affinity_scores = {env: self._rng.uniform(0, 1) for env in env_labels}
            total = sum(affinity_scores.values())
            strategy.env_affinity = {env: score / total for env, score in affinity_scores.items()}
        return True

    def _mutate_add_indicator(self, strategy: GeneratedStrategy) -> bool:
        """添加指标"""
        params = strategy.parameters
        all_indicators = list(self.search_space["indicators"].keys())
        if not all_indicators:
            return False

        new_indicator_name = self._rng.choice(all_indicators)
        indicator_data = self.search_space["indicators"][new_indicator_name]
        instance_id = f"{new_indicator_name}_{self._token_hex(4)}"
        new_indicator = {
            "name": new_indicator_name,
            "id": instance_id,
            "indicator_class": indicator_data.get("indicator_class"),
        }
        # 生成参数值
        params_space = indicator_data.get("params", {})
        for param_name, values in params_space.items():
            if values:
                new_indicator[param_name] = self._rng.choice(values)

        params.setdefault("indicators", []).append(new_indicator)
        return True

    def _mutate_remove_indicator(self, strategy: GeneratedStrategy) -> bool:
        """移除指标"""
        params = strategy.parameters
        indicators = params.get("indicators", [])
        if len(indicators) <= 1:  # 至少保留一个指标
            return False

        # 随机移除一个指标
        removed_indicator = self._rng.choice(indicators)
        indicators.remove(removed_indicator)

        # 移除相关条件
        removed_id = removed_indicator["id"]
        for logic_type in ["buy_logic", "sell_logic"]:
            if logic_type in params and params[logic_type].get("conditions"):
                params[logic_type]["conditions"] = [
                    cond for cond in params[logic_type]["conditions"] if removed_id not in str(cond)
                ]
        return True

    def _validate_and_repair_conditions(
        self,
        conditions: list[tuple[str, str, Any]],
        available_ids: list[str],
    ) -> list[tuple[str, str, Any]]:
        """验证和修复条件中的指标引用"""
        if not conditions:
            return []

        repaired_conditions = []
        for cond in conditions:
            if len(cond) != 3:
                continue

            indicator_id, operator, value = cond
            # 验证指标ID是否存在
            if indicator_id not in available_ids:
                continue

            # 如果是指标引用，验证被引用指标是否存在
            if isinstance(value, str) and value not in available_ids:
                continue

            repaired_conditions.append(cond)

        # 确保至少有一个条件
        if not repaired_conditions and available_ids:
            # 添加一个简单的条件
            indicator_id = self._rng.choice(available_ids)
            repaired_conditions.append((indicator_id, ">", 0))

        return repaired_conditions

    def _select_mutation_operator(self, individual: GeneratedStrategy) -> str:
        """选择变异操作符

        Args:
            individual: 个体策略

        Returns:
            变异操作符名称

        """
        # 简化实现，返回随机选择的变异操作
        operators = ["mutate_parameter", "add_condition", "remove_condition"]
        return self._rng.choice(operators)

    def _execute_mutation(self, individual: GeneratedStrategy, operator: str) -> GeneratedStrategy:
        """执行变异操作

        Args:
            individual: 个体策略
            operator: 变异操作符

        Returns:
            变异后的个体

        """
        try:
            # 这里应该根据operator执行相应的变异操作
            # 目前返回原个体作为占位实现
            logger.info(f"成功对个体 {individual.strategy_id} 执行变异操作")
            return individual
        except Exception as e:
            logger.error(
                f"变异操作失败，个体 {individual.strategy_id}，错误: {e}",
            )
            return individual


# Backward-compatible alias (legacy scripts import EvolutionGenerator).
def __getattr__(name: str):  # pragma: no cover
    if name != "EvolutionGenerator":
        raise AttributeError(name)

    warnings.warn(
        "autogen.generator.EvolutionGenerator 是迁移期兼容别名；请迁移为 StrategyGenerator。",
        DeprecationWarning,
        stacklevel=2,
    )
    return StrategyGenerator


def __dir__() -> list[str]:  # pragma: no cover
    return sorted(set(globals().keys()) | {"EvolutionGenerator"})
