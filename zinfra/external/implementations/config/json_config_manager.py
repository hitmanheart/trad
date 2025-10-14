"""JSON configuration manager implementation"""

import json
from pathlib import Path
from typing import Any


class JsonConfigManager:
    """JSON configuration manager"""

    def __init__(self, config_path: str | None = None):
        self.config_path = config_path
        self._config_data: dict[str, Any] = {}

    def load_config(self, path: str) -> dict[str, Any]:
        """Load JSON configuration file"""
        config_file = Path(path)
        if config_file.exists():
            with open(config_file, encoding='utf-8') as f:
                self._config_data = json.load(f)
        return self._config_data

    def get_config(self, key: str, default: Any = None) -> Any:
        """Get configuration value"""
        return self._config_data.get(key, default)

    def set_config(self, key: str, value: Any) -> None:
        """Set configuration value"""
        self._config_data[key] = value

    def save_config(self, path: str | None = None) -> None:
        """Save configuration to file"""
        save_path = path or self.config_path
        if save_path:
            with open(save_path, 'w', encoding='utf-8') as f:
                json.dump(self._config_data, f, indent=2, ensure_ascii=False)
