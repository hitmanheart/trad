import copy
import logging
import random
from datetime import datetime
from typing import Any

from zservices.autogen.generated_strategy import GeneratedStrategy

from .search_space import StrategySearchSpace

logger = logging.getLogger(__name__)


class StrategyGenerator:
    """
    负责根据预定义的组件,自动生成完整的交易策略配置
    """

    def __init__(
        self,
        search_space: StrategySearchSpace,
        *,
        symbols: list[str] | None = None,
        seed: int | None = None,
    ):
        """
        初始化生成器
        :param search_space: 一个定义了策略生成搜索空间的StrategySearchSpace对象
        """
        self._rng = random.Random(seed) if seed is not None else random.SystemRandom()
        # NOTE: symbols 必须显式提供（或由上游注入到 search_space）；禁止默认使用美股符号
        # 以免在 A 股业务链路中悄悄产出“看起来像真的”的假结果。
        self._symbols = list(symbols) if symbols is not None else None
        self.search_space = self._convert_search_space(search_space)

    def _get_symbols_or_raise(self) -> list[str]:
        symbols = self.search_space.get("symbols")
        if symbols is None:
            symbols = []
        if not isinstance(symbols, list) or not all(isinstance(s, str) and s for s in symbols):
            raise ValueError("autogen StrategyGenerator requires symbols: list[str] (non-empty strings)")
        if len(symbols) == 0:
            raise ValueError(
                "autogen StrategyGenerator requires explicit symbols (refusing to default to demo tickers)"
            )
        return symbols

    def _token_hex(self, nbytes: int = 4) -> str:
        bits = int(nbytes) * 8
        return f"{self._rng.getrandbits(bits):0{nbytes * 2}x}"

    def _convert_search_space(self, search_space_obj: StrategySearchSpace) -> dict:
        """将StrategySearchSpace对象转换为生成器期望的字典格式"""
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
            "symbols": list(self._symbols) if self._symbols is not None else [],
        }

    def _resolve_conditions(
        self, conditions_sample: list[tuple[str, str, Any]], indicator_map: dict[str, list[str]]
    ) -> list[tuple[str, str, Any]]:
        """解析条件中的指标引用"""
        resolved = []
        for cond in conditions_sample:
            indicator_name, operator, value_or_indicator = cond
            # 解析主指标
            if indicator_name not in indicator_map:
                continue  # 跳过不存在的指标
            instance_id = self._rng.choice(indicator_map[indicator_name])
            # 解析右侧值或指标
            if isinstance(value_or_indicator, str) and value_or_indicator in indicator_map:
                value_instance_id = self._rng.choice(indicator_map[value_or_indicator])
                resolved.append((instance_id, operator, value_instance_id))
            else:
                # 字面值
                resolved.append((instance_id, operator, value_or_indicator))
        return resolved

    def generate(self, strategy_id: str) -> GeneratedStrategy:
        """
        生成一个新的策略配置实例
        :param strategy_id: 新生成策略的唯一标识
        :return: 一个GeneratedStrategy数据类的实例
        """
        max_attempts = 100  # 最大尝试次数限制
        for _ in range(max_attempts):
            # 1. 生成指标实例配置
            num_indicators = self._rng.randrange(min(len(self.search_space["indicators"]), 5)) + 1
            indicator_names_to_use = self._rng.sample(
                list(self.search_space["indicators"].keys()), num_indicators
            )
            indicators_config = []
            indicator_map = {}
            for name in indicator_names_to_use:
                indicator_data = self.search_space["indicators"][name]
                instance_id = f"{name}_{self._token_hex(4)}"
                indicator_params = {
                    "name": name,
                    "id": instance_id,
                    "indicator_class": indicator_data.get("indicator_class"),
                }
                # 生成参数
                params_space = indicator_data.get("params", {})
                for param_name, values in params_space.items():
                    if not values:
                        continue
                    indicator_params[param_name] = self._rng.choice(values)

                # Optional: make the indicator output column explicit for deterministic evaluation.
                # This avoids guessing when indicators add multiple columns (e.g. MACD).
                try:
                    out_col = None
                    if name == "RSI" and "period" in indicator_params:
                        out_col = f"rsi_{int(indicator_params['period'])}"
                    elif name == "CCI" and "period" in indicator_params:
                        out_col = f"cci_{int(indicator_params['period'])}"
                    elif name == "MACD":
                        fp = int(indicator_params.get("fast_period", 12))
                        sp = int(indicator_params.get("slow_period", 26))
                        sig = int(indicator_params.get("signal_period", 9))
                        out_col = f"macd_{fp}_{sp}_{sig}"
                    if out_col:
                        indicator_params["output_column"] = out_col
                except Exception:
                    pass
                indicators_config.append(indicator_params)
                if name not in indicator_map:
                    indicator_map[name] = []
                indicator_map[name].append(instance_id)
            # 2. 生成买卖条件
            num_buy_conditions = (
                self._rng.randrange(len(self.search_space.get("buy_conditions", []))) + 1
            )
            num_sell_conditions = (
                self._rng.randrange(len(self.search_space.get("sell_conditions", []))) + 1
            )
            buy_conditions_sample = self._rng.sample(
                self.search_space.get("buy_conditions", []), num_buy_conditions
            )
            sell_conditions_sample = self._rng.sample(
                self.search_space.get("sell_conditions", []), num_sell_conditions
            )
            buy_conditions = self._resolve_conditions(buy_conditions_sample, indicator_map)
            sell_conditions = self._resolve_conditions(sell_conditions_sample, indicator_map)
            # 有有效条件才返回,否则继续尝试
            if buy_conditions and sell_conditions:
                # 构建策略内容
                strategy_content = {
                    "class": "zservices.autogen.generated_strategy.GeneratedStrategy",
                    "symbols": self._get_symbols_or_raise(),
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
                    symbols=self._get_symbols_or_raise(),
                )
        # 如果尝试了最大次数仍未成功
        logger.warning(
            f"Failed to generate valid strategy after {max_attempts} attempts, "
            "returning a simple one"
        )
        return GeneratedStrategy(
            parameters={
                "indicators": [],
                "buy_logic": {"operator": "AND", "conditions": []},
                "sell_logic": {"operator": "AND", "conditions": []},
            },
            symbols=self._get_symbols_or_raise(),
        )

    def mutate(self, strategy: GeneratedStrategy, max_retries: int = 10) -> GeneratedStrategy:
        """
        对给定的策略进行变异,生成一个新的策略配置实例
        :param strategy: 要变异的原始策略
        :param max_retries: 放弃之前尝试变异的次数
        :return: 一个新的、经过变异的GeneratedStrategy实例,如果失败则返回原始策略的副本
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
                list(mutation_operators.keys()), weights=list(mutation_operators.values()), k=1
            )[0]
            # 变异
            success = operator_func(mutated_strategy)
            if success:
                mutated_strategy.last_updated_timestamp = datetime.utcnow()
                # 验证并修复条件
                available_ids = [ind["id"] for ind in params.get("indicators", [])]
                if params.get("buy_logic", {}).get("conditions"):
                    params["buy_logic"]["conditions"] = self._validate_and_repair_conditions(
                        params["buy_logic"]["conditions"], available_ids
                    )
                if params.get("sell_logic", {}).get("conditions"):
                    params["sell_logic"]["conditions"] = self._validate_and_repair_conditions(
                        params["sell_logic"]["conditions"], available_ids
                    )
                # 确保逻辑不为空
                if params.get("buy_logic", {}).get("conditions") and params.get(
                    "sell_logic", {}
                ).get("conditions"):
                    # 更新内容
                    strategy_content = {
                        "class": "zservices.autogen.generated_strategy.GeneratedStrategy",
                        "symbols": self._get_symbols_or_raise(),
                        "params": params,
                    }
                    mutated_strategy.content = strategy_content
                    mutated_strategy.last_updated_timestamp = datetime.utcnow()
                    return mutated_strategy
        # 变异失败,返回原始策略副本
        strategy_content = {
            "class": "zservices.autogen.generated_strategy.GeneratedStrategy",
            "symbols": self._get_symbols_or_raise(),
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
        # 获取变异参数空间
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
        indicator_map = {}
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
        environments = ["stable", "trend", "opportunistic", "explorer"]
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
            affinity_scores = {env: self._rng.uniform(0, 1) for env in environments}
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
        # 生成参数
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
        self, conditions: list[tuple[str, str, Any]], available_ids: list[str]
    ) -> list[tuple[str, str, Any]]:
        """验证并修复条件中的指标引用"""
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
            # 如果是指标引用,验证被引指标是否存在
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
        """选择变异算子

        Args:
            individual: 个体策略
        Returns:
            变异算子名称
        """
        operators = ["mutate_parameter", "add_condition", "remove_condition"]
        return self._rng.choice(operators)

    def _execute_mutation(self, individual: GeneratedStrategy, operator: str) -> GeneratedStrategy:
        """执行变异操作
        Args:
            individual: 个体策略
            operator: 变异算子
        Returns:
            变异后的个体
        """
        try:
            # 这里应该根据operator调用相应的变异函数
            # 暂时返回个体作为占位实现
            logger.info(f"成功对个体{individual.strategy_id}执行变异操作")
            return individual
        except Exception as e:
            logger.error(f"变异操作失败,个体{individual.strategy_id},错误: {e}")
            return individual
