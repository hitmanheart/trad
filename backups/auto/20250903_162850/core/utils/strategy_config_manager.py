from typing import Any, Dict

import yaml


class StrategyConfigManager:
"""
    pass
一个简单的配置管理器，用于读写YAML文件。
"""

    def __init__(self, config_path: str = "config/strategies.yml"):
        self.config_path = config_path

        def load_strategy_config(self) -> Dict[str, Any]:
"""
从YAML文件加载策略配置。
"""
            try:
                with open(self.config_path, encoding="utf-8") as f:
return yaml.safe_load(f)
                    except FileNotFoundError:
return {}

                        def update_strategy_config(self, config: Dict[str, Any]):
"""
将更新后的策略配置写入YAML文件。
"""
                            with open(self.config_path, "w", encoding="utf-8") as f:
                                yaml.dump(config, f, allow_unicode=True, default_flow_style=False)
