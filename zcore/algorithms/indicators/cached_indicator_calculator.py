"""带缓存的技术指标计算器

在基础技术指标计算器的基础上,增加智能缓存机制,提升重复计算的性能
支持多级缓存策略、缓存失效管理、缓存统计等功能
"""

import hashlib
import json
import os
import pickle
from datetime import datetime, timedelta
from typing import Any

# 延迟导入pandas，避免导入错误
# import pandas as pd

# 简化导入,避免循环依赖
ICacheManager = None
IDataManager = None
IIndicatorCalculator = object
TechnicalIndicatorCalculator = None

try:
    from .technical_indicator_calculator import TechnicalIndicatorCalculator
except ImportError:
    TechnicalIndicatorCalculator = None


class CachedIndicatorCalculator:
    """带缓存的技术指标计算器

    通过装饰器式包装基础计算器,增加智能缓存功能
    - 基于数据内容和参数的智能缓存键生成
    - 支持TTL(生存时间)的缓存失效机制
    - 缓存命中率统计和性能监控
    - 支持外部缓存管理器注入
    """

    def __init__(
        self,
        base_calculator = None,
        cache_manager = None,
        cache_ttl: int = 3600,  # 缓存1小时
        enable_cache: bool = True,
    ) -> None:
        """初始化带缓存的技术指标计算器

        Args:
            base_calculator: 基础计算器实例
            cache_manager: 缓存管理器实例
            cache_ttl: 缓存生存时间(秒)
            enable_cache: 是否启用缓存

        """
        # 创建基础计算器实例(如果可用)
        if base_calculator:
            self._base_calculator = base_calculator
        else:
            # 总是使用SimpleIndicatorCalculator作为基础计算器
            self._base_calculator = SimpleIndicatorCalculator()

        self._cache_manager = cache_manager
        self.cache_ttl = cache_ttl
        self.enable_cache = enable_cache
        self.cache_dir = "cache/indicators"  # 文件缓存目录

        # 缓存统计
        self._cache_stats = {"hits": 0, "misses": 0, "errors": 0, "total_requests": 0}

        # 如果没有外部缓存管理器,使用简单的文件缓存
        if self.enable_cache and not self._cache_manager:
            self._init_file_cache()

    def _init_file_cache(self) -> None:
        """初始化文件缓存"""
        os.makedirs(self.cache_dir, exist_ok=True)

    @property
    def data_manager(self):
        """获取数据管理器实例"""
        if self._base_calculator and hasattr(self._base_calculator, "data_manager"):
            return self._base_calculator.data_manager
        return None

    def set_data_manager(self, data_manager: Any) -> None:
        """设置数据管理器实例"""
        if self._base_calculator and hasattr(self._base_calculator, "set_data_manager"):
            self._base_calculator.set_data_manager(data_manager)

    def calculate_single_indicator(
        self,
        data: Any,
        config: dict[str, Any],
    ) -> Any:
        """计算单个技术指标(带缓存)

        Args:
            data: 股票数据DataFrame
            config: 指标配置

        Returns:
            指标计算结果

        """
        self._cache_stats["total_requests"] += 1

        if not self.enable_cache or not self._base_calculator:
            if self._base_calculator and hasattr(
                self._base_calculator, "calculate_single_indicator",
            ):
                return self._base_calculator.calculate_single_indicator(data, config)
            # 如果没有基础计算器,返回空结果
            # 安全导入pandas
            try:
                import pandas as pd
                return pd.DataFrame()
            except ImportError:
                return []

        # 生成缓存键
        cache_key = self._generate_cache_key(data, config)

        # 尝试从缓存获取
        cached_result = self._get_from_cache(cache_key)
        if cached_result is not None:
            self._cache_stats["hits"] += 1
            return cached_result

        # 缓存未命中,重新计算
        self._cache_stats["misses"] += 1
        try:
            if self._base_calculator and hasattr(
                self._base_calculator, "calculate_single_indicator",
            ):
                result = self._base_calculator.calculate_single_indicator(data, config)
            else:
                # 如果没有基础计算器,返回空结果
                # 安全导入pandas
                try:
                    import pandas as pd
                    result = pd.DataFrame()
                except ImportError:
                    result = []
            # 保存到缓存
            self._save_to_cache(cache_key, result)
            return result
        except Exception:
            self._cache_stats["errors"] += 1
            raise

    def calculate_multiple_indicators(
        self,
        data: Any,
        configs: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """计算多个技术指标(带缓存)

        Args:
            data: 股票数据DataFrame
            configs: 指标配置列表

        Returns:
            指标名到计算结果的映射

        """
        results = {}
        for config in configs:
            try:
                result = self.calculate_single_indicator(data, config)
                results[config["name"]] = result
            except Exception:
                # 记录错误但继续处理其他指标
                # 安全导入pandas
                try:
                    import pandas as pd
                    results[config["name"]] = pd.DataFrame()
                except ImportError:
                    results[config["name"]] = []
        return results

    def calculate_batch_indicators(
        self,
        symbols: list[str],
        configs: list[dict[str, Any]],
        start_date = None,
        end_date = None,
        max_workers: int = 4,
    ) -> dict[str, dict[str, Any]]:
        """批量计算多个标的的技术指标(带缓存)

        Args:
            symbols: 股票代码列表
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期
            max_workers: 最大并行工作线程数

        Returns:
            {symbol: {indicator_name: IndicatorResult}} 嵌套字典

        """
        if self._base_calculator and hasattr(self._base_calculator, "calculate_batch_indicators"):
            return self._base_calculator.calculate_batch_indicators(
                symbols,
                configs,
                start_date,
                end_date,
                max_workers,
            )
        # 如果没有基础计算器,返回空字典
        return {}

    def get_available_indicators(self) -> list[str]:
        """获取可用的技术指标列表

        Returns:
            可用指标名称列表

        """
        if self._base_calculator and hasattr(self._base_calculator, "get_available_indicators"):
            return self._base_calculator.get_available_indicators()
        return []

    def validate_indicator_config(self, config) -> bool:
        """验证指标配置是否有效

        Args:
            config: 指标配置

        Returns:
            配置是否有效

        """
        if self._base_calculator and hasattr(self._base_calculator, "validate_indicator_config"):
            return self._base_calculator.validate_indicator_config(config)
        return True

    def clear_cache(self, symbol = None, indicator = None) -> bool:
        """清理指标缓存

        Args:
            symbol: 指定的股票代码,None表示清理所有缓存
            indicator: 指定的指标,None表示清理所有指标

        Returns:
            清理是否成功

        """
        try:
            if self._cache_manager:
                if symbol:
                    # 清理特定股票的缓存
                    pattern = f"indicator:{symbol}:*"
                    if hasattr(self._cache_manager, "delete_by_pattern"):
                        self._cache_manager.delete_by_pattern(pattern)
                else:
                    # 清理所有指标缓存
                    pattern = "indicator:*"
                    if hasattr(self._cache_manager, "delete_by_pattern"):
                        self._cache_manager.delete_by_pattern(pattern)
            else:
                # 使用文件缓存
                self._clear_file_cache(symbol)
            print("缓存清理完成: {}".format("所有" if symbol is None else symbol))
            return True
        except Exception as e:
            print(f"清理缓存失败: {e}")
            return False

    def calculate_indicator(
        self,
        data: Any,
        indicator_name: str,
        **params: Any,
    ) -> Any:
        """计算指定名称的技术指标

        Args:
            data: 股票数据DataFrame
            indicator_name: 指标名称
            **params: 指标参数

        Returns:
            指标计算结果

        """
        config = {"name": indicator_name, "parameters": params}
        return self.calculate_single_indicator(data, config)

    def calculate_combined_indicators(
        self,
        data: Any,
        configs: list[dict[str, Any]],
    ) -> Any:
        """计算多个技术指标并合并到一个DataFrame

        Args:
            data: 股票数据DataFrame
            configs: 指标配置列表

        Returns:
            包含所有指标的合并DataFrame

        """
        # 安全导入pandas
        try:
            result_data = data.copy()
            for config in configs:
                indicator_name = config["name"]
                params = config.get("parameters", {})
                try:
                    indicator_result = self.calculate_indicator(data, indicator_name, **params)
                    # 合并指标结果到主DataFrame
                    for col in indicator_result.columns:
                        if col not in data.columns:  # 避免覆盖原始数据
                            result_data[col] = indicator_result[col]
                except Exception as e:
                    print(f"计算指标 {indicator_name} 失败: {e}")
            return result_data
        except ImportError:
            # 如果没有pandas，返回原始数据
            return data

    def get_indicator_info(self, indicator_name: str) -> dict[str, Any]:
        """获取指标详细信息

        Args:
            indicator_name: 指标名称

        Returns:
            指标信息字典

        """
        if self._base_calculator and hasattr(self._base_calculator, "get_indicator_info"):
            return self._base_calculator.get_indicator_info(indicator_name)
        return {}

    def register_indicator(
        self,
        name: str,
        calculator_func,
        description: str = "",
        default_params = None,
    ) -> bool:
        """注册自定义技术指标

        Args:
            name: 指标名称
            calculator_func: 计算函数
            description: 指标描述
            default_params: 默认参数

        Returns:
            注册是否成功

        """
        if self._base_calculator and hasattr(self._base_calculator, "register_indicator"):
            return self._base_calculator.register_indicator(
                name,
                calculator_func,
                description,
                default_params,
            )
        return False

    def validate_indicator_params(self, indicator_name: str, params) -> bool:
        """验证指标参数有效性

        Args:
            indicator_name: 指标名称
            params: 参数字典

        Returns:
            参数是否有效

        """
        if self._base_calculator and hasattr(self._base_calculator, "validate_indicator_params"):
            return self._base_calculator.validate_indicator_params(indicator_name, params)
        return True

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典

        """
        stats: dict[str, Any] = self._cache_stats.copy()
        # 计算命中率(使用浮点数)
        total = float(stats["total_requests"])
        if total > 0:
            stats["hit_rate"] = float(stats["hits"]) / total
            stats["miss_rate"] = float(stats["misses"]) / total
            stats["error_rate"] = float(stats["errors"]) / total
        else:
            stats["hit_rate"] = 0.0
            stats["miss_rate"] = 0.0
            stats["error_rate"] = 0.0

        # 添加缓存管理器统计信息
        if self._cache_manager and hasattr(self._cache_manager, "get_stats"):
            try:
                cache_stats = self._cache_manager.get_stats()
                stats.update(cache_stats)
            except Exception:
                pass
        return stats

    def _generate_cache_key(self, data: Any, config: dict[str, Any]) -> str:
        """生成缓存键

        Args:
            data: 股票数据DataFrame
            config: 指标配置

        Returns:
            缓存键字符串

        """
        # 使用数据的哈希值和配置参数生成缓存键
        # 安全导入hashlib和json
        try:
            import pandas as pd
            data_hash = hashlib.sha256(
                pd.util.hash_pandas_object(data, index=True).values,
            ).hexdigest()[:16]
        except (ImportError, Exception):
            # 如果无法计算哈希，使用简单的方法
            data_hash = str(hash(str(data)))[:16]

        config_str = json.dumps(
            {"name": config["name"], "parameters": config.get("parameters", {})},
            sort_keys=True,
        )
        config_hash = hashlib.sha256(config_str.encode()).hexdigest()[:16]
        return "indicator:{}:{}:{}".format(config["name"], data_hash, config_hash)

    def _get_from_cache(self, cache_key: str):
        """从缓存获取结果

        Args:
            cache_key: 缓存键

        Returns:
            缓存的结果,不存在或过期时返回None

        """
        try:
            if self._cache_manager:
                cached_data = self._cache_manager.get(cache_key)
                if cached_data:
                    return pickle.loads(cached_data)
            else:
                return self._get_from_file_cache(cache_key)
        except Exception as e:
            print(f"从缓存获取数据失败: {e}")
        return None

    def _save_to_cache(self, cache_key: str, result: Any) -> None:
        """保存结果到缓存

        Args:
            cache_key: 缓存键
            result: 计算结果

        """
        try:
            if self._cache_manager:
                serialized_data = pickle.dumps(result)
                self._cache_manager.set(cache_key, serialized_data, ttl=self.cache_ttl)
            else:
                self._save_to_file_cache(cache_key, result)
        except Exception as e:
            print(f"保存到缓存失败: {e}")

    def _get_from_file_cache(self, cache_key: str):
        """从文件缓存获取结果"""
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")
        if not os.path.exists(cache_file):
            return None

        # 检查文件是否过期
        file_time = datetime.fromtimestamp(os.path.getmtime(cache_file))
        if datetime.now() - file_time > timedelta(seconds=self.cache_ttl):
            try:
                os.remove(cache_file)
            except OSError:
                pass
            return None

        try:
            with open(cache_file, "rb") as f:
                return pickle.load(f)
        except Exception:
            # 缓存文件损坏,删除它
            try:
                os.remove(cache_file)
            except OSError:
                pass
            return None

    def _save_to_file_cache(self, cache_key: str, result: Any) -> None:
        """保存结果到文件缓存"""
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")
        try:
            with open(cache_file, "wb") as f:
                pickle.dump(result, f)
        except Exception as e:
            print(f"保存文件缓存失败: {e}")

    def _clear_file_cache(self, symbol = None) -> None:
        """清理文件缓存"""
        if not os.path.exists(self.cache_dir):
            return

        for filename in os.listdir(self.cache_dir):
            if filename.endswith(".pkl"):
                if symbol is None or filename.startswith(f"indicator:{symbol}:"):
                    cache_file = os.path.join(self.cache_dir, filename)
                    try:
                        os.remove(cache_file)
                    except OSError:
                        pass

    def health_check(self) -> dict[str, Any]:
        """健康检查

        Returns:
            健康检查结果字典

        """
        health_status = {
            "status": "healthy",
            "cache_enabled": self.enable_cache,
            "cache_manager_available": self._cache_manager is not None,
            "base_calculator_available": self._base_calculator is not None,
            "cache_stats": self.get_cache_stats(),
            "available_indicators": len(self.get_available_indicators()),
            "timestamp": datetime.now().isoformat(),
        }

        # 检查基础计算器健康状态
        if self._base_calculator and hasattr(self._base_calculator, "health_check"):
            try:
                base_health = self._base_calculator.health_check()
                health_status["base_calculator_health"] = base_health
                if base_health.get("status") != "healthy":
                    health_status["status"] = "degraded"
            except Exception:
                # 如果调用失败，不改变健康状态
                pass

        # 检查缓存管理器健康状态
        if self._cache_manager and hasattr(self._cache_manager, "health_check"):
            try:
                cache_health = self._cache_manager.health_check()
                health_status["cache_manager_health"] = cache_health
                if cache_health.get("status") != "healthy":
                    health_status["status"] = "degraded"
            except Exception:
                # 如果调用失败，不改变健康状态
                pass

        return health_status

    def warm_cache(
        self,
        symbols: list[str],
        configs: list[dict[str, Any]],
        start_date = None,
        end_date = None,
    ) -> None:
        """热缓存

        Args:
            symbols: 股票代码列表
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期

        """
        if not self.data_manager:
            print("热缓存需要设置数据管理器")
            return

        print(f"开始热缓存 {len(symbols)} 个标的 {len(configs)} 个指标")
        for symbol in symbols:
            try:
                data = self.data_manager.get_stock_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                )
                if data is not None and not data.empty:
                    for config in configs:
                        self.calculate_single_indicator(data, config)
            except Exception as e:
                print(f"预热 {symbol} 缓存失败: {e}")
        print("缓存预热完成")


class SimpleIndicatorCalculator:
    """简单的指标计算器实现，用于替代抽象类"""

    def __init__(self):
        """初始化简单指标计算器"""
        self.data_manager = None

    def calculate_single_indicator(self, data: Any, config: dict[str, Any]) -> Any:
        """计算单个技术指标
        
        Args:
            data: 股票数据
            config: 指标配置
            
        Returns:
            指标计算结果

        """
        # 安全导入pandas
        try:
            import pandas as pd
            return pd.DataFrame()
        except ImportError:
            return []

    def get_available_indicators(self) -> list[str]:
        """获取可用的技术指标列表
        
        Returns:
            可用指标名称列表

        """
        return []

    def validate_indicator_config(self, config) -> bool:
        """验证指标配置是否有效
        
        Args:
            config: 指标配置
            
        Returns:
            配置是否有效

        """
        return True

    def health_check(self) -> dict[str, Any]:
        """健康检查
        
        Returns:
            健康检查结果字典

        """
        return {"status": "healthy"}

    def set_data_manager(self, data_manager: Any) -> None:
        """设置数据管理器实例"""
        self.data_manager = data_manager

    def calculate_batch_indicators(
        self,
        symbols: list[str],
        configs: list[dict[str, Any]],
        start_date = None,
        end_date = None,
        max_workers: int = 4,
    ) -> dict[str, dict[str, Any]]:
        """批量计算多个标的的技术指标
        
        Args:
            symbols: 股票代码列表
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期
            max_workers: 最大并行工作线程数
            
        Returns:
            {symbol: {indicator_name: IndicatorResult}} 嵌套字典

        """
        return {}

    def get_indicator_info(self, indicator_name: str) -> dict[str, Any]:
        """获取指标详细信息
        
        Args:
            indicator_name: 指标名称
            
        Returns:
            指标信息字典

        """
        return {}

    def register_indicator(
        self,
        name: str,
        calculator_func,
        description: str = "",
        default_params = None,
    ) -> bool:
        """注册自定义技术指标
        
        Args:
            name: 指标名称
            calculator_func: 计算函数
            description: 指标描述
            default_params: 默认参数
            
        Returns:
            注册是否成功

        """
        return True

    def validate_indicator_params(self, indicator_name: str, params) -> bool:
        """验证指标参数有效性
        
        Args:
            indicator_name: 指标名称
            params: 参数字典
            
        Returns:
            参数是否有效

        """
        return True
