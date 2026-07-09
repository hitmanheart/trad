"""策略配置管理器模块"""

from collections.abc import Mapping
from pathlib import Path

import yaml

JsonDict = dict[str, object]


class StrategyConfigManager:
    """一个简单的配置管理器，用于读写YAML文件"""

    def __init__(self, config_path: str = "config/strategies.yml") -> None:
        """初始化配置管理器

        Args:
            config_path: 配置文件路径

        """
        self.config_path = config_path

    def load_strategy_config(self) -> JsonDict:
        """从YAML文件加载策略配置"""
        try:
            config_file = Path(self.config_path)
            with config_file.open(encoding="utf-8") as f:
                payload = yaml.safe_load(f)
                return {str(key): value for key, value in payload.items()} if isinstance(payload, dict) else {}
        except FileNotFoundError:
            return {}

    def update_strategy_config(self, config: Mapping[object, object]) -> None:
        """更新策略配置到YAML文件"""
        config_file = Path(self.config_path)
        config_file.parent.mkdir(parents=True, exist_ok=True)
        with config_file.open("w", encoding="utf-8") as f:
            yaml.dump(dict(config), f, default_flow_style=False, allow_unicode=True)
