"""配置管理实现模块

提供JSON和YAML配置管理器的具体实现"""

import json
from pathlib import Path
from typing import Any

import yaml


class JsonConfigManager:
    """JSON配置管理�?""
    
    def __init__(self, config_path: str | None = None):
        self.config_path = config_path
        self._config_data: dict[str, Any] = {}
        
    def load_config(self, path: str) -> dict[str, Any]:
        """加载JSON配置文件"""
        config_file = Path(path)
        if config_file.exists():
            with open(config_file, encoding='utf-8') as f:
                self._config_data = json.load(f)
        return self._config_data
    
    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置�?""
        return self._config_data.get(key, default)
    
    def set_config(self, key: str, value: Any) -> None:
        """设置配置�?""
        self._config_data[key] = value
    
    def save_config(self, path: str | None = None) -> None:
        """保存配置到文�?""
        save_path = path or self.config_path
        if save_path:
            with open(save_path, 'w', encoding='utf-8') as f:
                json.dump(self._config_data, f, indent=2, ensure_ascii=False)


class YamlConfigManager:
    """YAML配置管理�?""
    
    def __init__(self, config_path: str | None = None):
        self.config_path = config_path
        self._config_data: dict[str, Any] = {}
        
    def load_config(self, path: str) -> dict[str, Any]:
        """加载YAML配置文件"""
        config_file = Path(path)
        if config_file.exists():
            with open(config_file, encoding='utf-8') as f:
                self._config_data = yaml.safe_load(f) or {}
        return self._config_data
    
    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置�?""
        return self._config_data.get(key, default)
    
    def set_config(self, key: str, value: Any) -> None:
        """设置配置�?""
        self._config_data[key] = value
    
    def save_config(self, path: str | None = None) -> None:
        """保存配置到文�?""
        save_path = path or self.config_path
        if save_path:
            with open(save_path, 'w', encoding='utf-8') as f:
                yaml.dump(self._config_data, f, default_flow_style=False, 
                         allow_unicode=True, indent=2)
