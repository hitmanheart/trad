import random

from typing import Any, Dict

from autogen.search_space import StrategySearchSpace, get_default_search_space


class StrategyGenerator:
    """从给定的搜索空间中生成随机的策略配置。"""

    def __init__(self, search_space: StrategySearchSpace):
        self.search_space = search_space

    def generate_random_strategy(self, name: str) -> Dict[str, Any]:
        """
        生成一个随机的策略配置字典。

        Args:
            name (str): 生成的策略的名称。

        Returns:
            Dict[str, Any]: 一个符合 config.json 格式的策略配置字典。
        """
        # 随机选择一个入场信号
        entry_indicator_space = random.choice(self.search_space.entry_signals)
        entry_params = self._get_random_params(entry_indicator_space.parameters)

        # 随机选择一个出场信号
        exit_indicator_space = random.choice(self.search_space.exit_signals)
        exit_params = self._get_random_params(exit_indicator_space.parameters)

        # 随机选择一个止损规则
        stop_loss_param = None
        if self.search_space.stop_loss_rules:
            stop_loss_space = random.choice(self.search_space.stop_loss_rules)
            stop_loss_param = {stop_loss_space.name: random.choice(stop_loss_space.range)}

        strategy_config = {
            "name": name,
            "class": "GeneratedStrategy",  # 将来可以动态生成或指向一个通用模板
            "module": "autogen.generated_strategy",
            "enabled": True,
            "params": {
                "entry_rule": {
                    "indicator": entry_indicator_space.name,
                    "indicator_class": entry_indicator_space.indicator_class,
                    "params": entry_params,
                },
                "exit_rule": {
                    "indicator": exit_indicator_space.name,
                    "indicator_class": exit_indicator_space.indicator_class,
                    "params": exit_params,
                },
                "stop_loss": stop_loss_param,
            },
        }
        return strategy_config

    def _get_random_params(self, param_spaces) -> Dict[str, Any]:
        """从参数空间列表中为每个参数随机选择一个值。"""
        params = {}
        for param_space in param_spaces:
            params[param_space.name] = random.choice(param_space.range)
        return params


# --- 示例用法 ---
def main():
    """演示如何使用 StrategyGenerator。"""
    search_space = get_default_search_space()
    generator = StrategyGenerator(search_space)

    for i in range(3):
        random_strategy = generator.generate_random_strategy(f"GeneratedStrategy_{i+1}")
        import json

        print(json.dumps(random_strategy, indent=4))


if __name__ == "__main__":
    main()
