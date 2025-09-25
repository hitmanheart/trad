"""基础数据加载器抽象类

本模块定义了项目中所有数据加载器的统一基础类，整合了缓存管理、
错误处理、数据验证等通用功能，避免重复实现。
"""

import hashlib
import logging
import os
import pickle

from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

import pandas as pd

# 导入统一缓存接口
try:
    from core.cache.cache_interface import CacheInterface
except ImportError:
    # 向后兼容：如果接口不存在，创建一个空基类
    class CacheInterface:
        pass

# 导入基础管理器
try:
    from core.base.enhanced_base_manager import EnhancedBaseManager
except ImportError:
    # 向后兼容：如果基础管理器不存在，创建一个空基类
    class EnhancedBaseManager:
        def __init__(self, *args, **kwargs):
            pass
        def get_config_value(self, key: str, default=None):
            return default


class BaseDataLoader(EnhancedBaseManager, ABC):
    """数据加载器抽象基类
    
    提供统一的数据加载接口，包括：
    - 缓存管理（本地文件缓存）
    - 错误处理和重试机制
    - 数据验证和清洗
    - 性能监控和统计
    - 配置管理
    
    所有具体的数据加载器都应继承此类并实现_load_from_source方法。
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """初始化数据加载器
        
        Args:
            config: 配置字典
            **kwargs: 其他初始化参数
        """
        super().__init__(config, **kwargs)
        
        # 设置日志
        self.logger = logging.getLogger(self.__class__.__name__)
        
        # 缓存配置
        self.cache_enabled = self.get_config_value("cache_enabled", True)
        self.cache_dir = self.get_config_value("cache_dir", "./cache/data")
        self.cache_expiry_hours = self.get_config_value("cache_expiry_hours", 24)
        
        # 确保缓存目录存在
        if self.cache_enabled:
            self._ensure_cache_dir()
        
        # 缓存统计
        self.cache_stats = {
            "hits": 0,
            "misses": 0,
            "errors": 0,
            "saves": 0
        }
        
        # 数据验证配置
        self.required_columns = self.get_config_value("required_columns", [])
        self.numeric_columns = self.get_config_value(
            "numeric_columns",
            ["open", "high", "low", "close", "volume"]
        )
        
        # 重试配置
        self.max_retries = self.get_config_value("max_retries", 3)
        self.retry_delay = self.get_config_value("retry_delay", 1.0)

    def _ensure_cache_dir(self) -> None:
        """确保缓存目录存在"""
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
        except Exception as e:
            self.logger.warning(f"创建缓存目录失败: {e}")
            self.cache_enabled = False

    def load_data(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        **kwargs
    ) -> Optional[pd.DataFrame]:
        """加载数据的主入口方法
        
        实现了完整的缓存逻辑：先尝试从缓存加载，如果缓存未命中则从数据源加载并缓存。
        
        Args:
            symbol: 数据标识符（股票代码、指数代码等）
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            加载的数据DataFrame，失败时返回None
        """
        try:
            # 生成缓存键
            cache_key = self._generate_cache_key(symbol, start_date, end_date, **kwargs)
            
            # 尝试从缓存加载
            if self.cache_enabled:
                cached_data = self._load_from_cache(cache_key)
                if cached_data is not None:
                    self.cache_stats["hits"] += 1
                    self.logger.debug(f"缓存命中: {symbol}")
                    return cached_data
                else:
                    self.cache_stats["misses"] += 1
            
            # 从数据源加载
            data = self._load_with_retry(symbol, start_date, end_date, **kwargs)
            
            if data is not None and not data.empty:
                # 验证和清洗数据
                data = self._validate_and_clean_data(data)
                
                # 保存到缓存
                if self.cache_enabled:
                    self._save_to_cache(cache_key, data)
                    self.cache_stats["saves"] += 1
                
                self.logger.info(f"成功加载数据: {symbol}, 行数: {len(data)}")
                return data
            else:
                self.logger.warning(f"未能加载数据: {symbol}")
                return None
                
        except Exception as e:
            self.cache_stats["errors"] += 1
            self.logger.error(f"加载数据失败 {symbol}: {e}")
            return None

    def _load_with_retry(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        **kwargs
    ) -> Optional[pd.DataFrame]:
        """带重试机制的数据加载
        
        Args:
            symbol: 数据标识符
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            加载的数据DataFrame
        """
        import time
        
        last_exception = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._load_from_source(symbol, start_date, end_date, **kwargs)
            except Exception as e:
                last_exception = e
                if attempt < self.max_retries:
                    self.logger.warning(
                        f"加载数据失败 {symbol} (尝试 {attempt + 1}/{self.max_retries + 1}): {e}"
                    )
                    time.sleep(self.retry_delay * (attempt + 1))  # 指数退避
                else:
                    self.logger.error(
                        f"加载数据最终失败 {symbol} (已尝试 {self.max_retries + 1} 次): {e}"
                    )
        
        if last_exception:
            raise last_exception
        return None

    @abstractmethod
    def _load_from_source(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        **kwargs
    ) -> Optional[pd.DataFrame]:
        """从数据源加载数据的抽象方法
        
        子类必须实现此方法来定义具体的数据加载逻辑
        
        Args:
            symbol: 数据标识符
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            加载的数据DataFrame
        """
        pass

    def _generate_cache_key(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        **kwargs
    ) -> str:
        """生成缓存键
        
        Args:
            symbol: 数据标识符
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            缓存键字符串
        """
        # 创建包含所有参数的字符串
        key_parts = [self.__class__.__name__, symbol]
        if start_date:
            key_parts.append(f"start_{start_date}")
        if end_date:
            key_parts.append(f"end_{end_date}")
        
        # 添加其他参数（排序确保一致性）
        for k, v in sorted(kwargs.items()):
            if v is not None:  # 忽略None值
                key_parts.append(f"{k}_{v}")
        
        # 生成哈希
        key_string = "_".join(str(part) for part in key_parts)
        return hashlib.md5(key_string.encode()).hexdigest()

    def _load_from_cache(self, cache_key: str) -> Optional[pd.DataFrame]:
        """从缓存加载数据
        
        Args:
            cache_key: 缓存键
            
        Returns:
            缓存的数据DataFrame或None
        """
        try:
            cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")
            
            if not os.path.exists(cache_file):
                return None
            
            # 检查缓存是否过期
            file_time = datetime.fromtimestamp(os.path.getmtime(cache_file))
            if datetime.now() - file_time > timedelta(hours=self.cache_expiry_hours):
                os.remove(cache_file)
                return None
            
            # 加载缓存数据
            with open(cache_file, 'rb') as f:
                return pickle.load(f)
                
        except Exception as e:
            self.logger.warning(f"加载缓存失败 {cache_key}: {e}")
            return None

    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:
        """保存数据到缓存
        
        Args:
            cache_key: 缓存键
            data: 要缓存的数据
        """
        try:
            cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")
            with open(cache_file, 'wb') as f:
                pickle.dump(data, f)
        except Exception as e:
            self.logger.warning(f"保存缓存失败 {cache_key}: {e}")

    def _validate_and_clean_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """验证和清洗数据
        
        Args:
            data: 要验证的数据
            
        Returns:
            验证后的数据
            
        Raises:
            ValueError: 当数据无效时
        """
        if data is None or data.empty:
            raise ValueError("数据为空")
        
        # 检查必需的列
        if self.required_columns:
            missing_columns = [col for col in self.required_columns if col not in data.columns]
            if missing_columns:
                self.logger.warning(f"缺少必需的列: {missing_columns}")
        
        # 转换数值列的数据类型
        for col in self.numeric_columns:
            if col in data.columns:
                data[col] = pd.to_numeric(data[col], errors='coerce')
        
        # 移除包含NaN的行
        initial_rows = len(data)
        data = data.dropna()
        if len(data) < initial_rows:
            self.logger.info(f"移除了 {initial_rows - len(data)} 行包含NaN的数据")
        
        return data

    def clear_cache(self) -> None:
        """清空缓存"""
        try:
            if os.path.exists(self.cache_dir):
                for file in os.listdir(self.cache_dir):
                    if file.endswith('.pkl'):
                        os.remove(os.path.join(self.cache_dir, file))
                self.logger.info("缓存已清空")
        except Exception as e:
            self.logger.error(f"清空缓存失败: {e}")

    def get_cache_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息
        
        Returns:
            缓存统计字典
        """
        total_requests = self.cache_stats["hits"] + self.cache_stats["misses"]
        hit_rate = self.cache_stats["hits"] / total_requests if total_requests > 0 else 0
        
        return {
            **self.cache_stats,
            "total_requests": total_requests,
            "hit_rate": hit_rate
        }

    # 向后兼容的别名方法
    def get_data(self, *args, **kwargs) -> Optional[pd.DataFrame]:
        """get_data的别名方法，保持向后兼容性"""
        return self.load_data(*args, **kwargs)

    def fetch_data(self, *args, **kwargs) -> Optional[pd.DataFrame]:
        """fetch_data的别名方法，保持向后兼容性"""
        return self.load_data(*args, **kwargs)

    def __repr__(self) -> str:
        """返回数据加载器的字符串表示"""
        stats = self.get_cache_stats()
        return f"{self.__class__.__name__}(hit_rate={stats['hit_rate']:.2%}, total_requests={stats['total_requests']})"
