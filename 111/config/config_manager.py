"""旧版配置管理器 - 为保持向后兼容而保留

该模块提供了一个简单的配置管理器，用于加载和访问配置信息。
"""

import json
import os

from typing import Any, Dict, Optional


class ConfigManager:
    """配置管理器类
    
    提供对配置文件的加载和访问功能，保持向后兼容性。
    """
    
    def __init__(self, config_path: str = "config/config.json"):
        """初始化配置管理器
        
        Args:
            config_path: 配置文件路径
        """
        self.config_path = config_path
        self._config = self._load_config()
    
    def _load_config(self) -> Dict[str, Any]:
        """加载配置文件
        
        Returns:
            配置字典
        """
        if os.path.exists(self.config_path):
            with open(self.config_path, encoding='utf-8') as f:
                return json.load(f)
        return {}
    
    def get_config(self, key: Optional[str] = None, default: Any = None) -> Any:
        """获取配置项
        
        Args:
            key: 配置项键名，如果为None则返回完整配置
            default: 默认值
            
        Returns:
            配置项值或完整配置
        """
        if key is None:
            return self._config
        return self._config.get(key, default)
