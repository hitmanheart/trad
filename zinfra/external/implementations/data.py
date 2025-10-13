"""数据管理实现模块

提供CSV数据管理器的具体实现
"""

from pathlib import Path

import pandas as pd


class CsvDataManager:
    """CSV数据管理�?""
    
    def __init__(self, data_path: str | None = None):
        self.data_path = data_path
        self._data_cache: dict[str, pd.DataFrame] = {}
        
    def load_data(self, path: str, **kwargs) -> pd.DataFrame:
        """加载CSV数据文件"""
        data_file = Path(path)
        if data_file.exists():
            df = pd.read_csv(data_file, **kwargs)
            self._data_cache[str(data_file)] = df
            return df
        else:
            raise FileNotFoundError(f"数据文件不存�? {path}")
    
    def get_data(self, key: str) -> pd.DataFrame | None:
        """获取缓存的数�?""
        return self._data_cache.get(key)
    
    def save_data(self, data: pd.DataFrame, path: str, **kwargs) -> None:
        """保存数据到CSV文件"""
        data.to_csv(path, index=False, **kwargs)
        self._data_cache[path] = data
    
    def clear_cache(self) -> None:
        """清理数据缓存"""
        self._data_cache.clear()
    
    def list_cached_data(self) -> list[str]:
        """列出缓存的数据键"""
        return list(self._data_cache.keys())
