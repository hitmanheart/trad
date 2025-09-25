#!/usr/bin/env python3
"""
统一符号解析器

消除服务层中重复的符号获取逻辑，提供统一的符号解析接口。
"""


import pandas as pd

from core.audit import audit_logger
from core.services.universe_resolver import AssetType, UniverseResolver
from trad_data.stock_pool_factory import get_configured_stock_pool_manager


class SymbolResolver:
    """统一符号解析器
    
    提供统一的符号获取和解析功能，消除重复代码。
    """
    
    def __init__(self, config_manager):
        """初始化符号解析器
        
        Args:
            config_manager: 配置管理器
        """
        self.config_manager = config_manager
        
        # 延迟初始化组件
        self._universe_resolver = None
        self._stock_pool_manager = None
    
    def _get_universe_resolver(self) -> UniverseResolver:
        """获取宇宙解析器（延迟初始化）"""
        if self._universe_resolver is None:
            self._universe_resolver = UniverseResolver(self.config_manager)
        return self._universe_resolver
    
    def _get_stock_pool_manager(self):
        """获取股票池管理器（延迟初始化）"""
        if self._stock_pool_manager is None:
            self._stock_pool_manager = get_configured_stock_pool_manager(self.config_manager)
        return self._stock_pool_manager
    
    def resolve_symbols(
        self, 
        symbols: list[str] | None = None,
        data_type: str = "stock",
        use_full_market: bool = False
    ) -> list[str]:
        """解析符号列表
        
        Args:
            symbols: 指定的符号列表，如果为None则根据data_type获取
            data_type: 数据类型 ("stock", "fund", "index")
            use_full_market: 是否使用全市场数据
            
        Returns:
            解析后的符号列表
        """
        try:
            # 如果指定了符号，直接返回
            if symbols:
                audit_logger.info(
                    "使用指定符号列表",
                    extra={
                        "stage": "symbol_resolution",
                        "symbol_count": len(symbols),
                        "data_type": data_type,
                    }
                )
                return symbols
            
            # 根据数据类型获取符号
            if data_type == "stock":
                return self._resolve_stock_symbols(use_full_market)
            elif data_type == "fund":
                return self._resolve_fund_symbols()
            elif data_type == "index":
                return self._resolve_index_symbols()
            else:
                raise ValueError(f"不支持的数据类型: {data_type}")
                
        except Exception as e:
            audit_logger.error(
                "符号解析失败",
                extra={
                    "stage": "symbol_resolution",
                    "data_type": data_type,
                    "use_full_market": use_full_market,
                    "error": str(e),
                }
            )
            raise e
    
    def _resolve_stock_symbols(self, use_full_market: bool = False) -> list[str]:
        """解析股票符号
        
        Args:
            use_full_market: 是否使用全市场数据
            
        Returns:
            股票符号列表
        """
        try:
            if use_full_market:
                # 使用宇宙解析器获取全市场股票
                universe_resolver = self._get_universe_resolver()
                symbols = universe_resolver.get_symbols_by_type(AssetType.STOCK)
                
                audit_logger.info(
                    "获取全市场股票符号",
                    extra={
                        "stage": "symbol_resolution",
                        "symbol_count": len(symbols),
                        "source": "universe_resolver",
                    }
                )
                
                return symbols
            else:
                # 使用股票池管理器获取过滤后的股票
                spm = self._get_stock_pool_manager()
                stock_pool = spm.get_stock_pool(lightweight=True)
                
                if stock_pool.empty:
                    audit_logger.warning(
                        "股票池为空",
                        extra={
                            "stage": "symbol_resolution",
                            "source": "stock_pool_manager",
                        }
                    )
                    return []
                
                symbols = stock_pool['symbol'].tolist()
                
                audit_logger.info(
                    "获取股票池符号",
                    extra={
                        "stage": "symbol_resolution",
                        "symbol_count": len(symbols),
                        "source": "stock_pool_manager",
                    }
                )
                
                return symbols
                
        except Exception as e:
            audit_logger.error(
                "股票符号解析失败",
                extra={
                    "stage": "symbol_resolution",
                    "use_full_market": use_full_market,
                    "error": str(e),
                }
            )
            raise e
    
    def _resolve_fund_symbols(self) -> list[str]:
        """解析资金符号（基于股票池）
        
        Returns:
            资金符号列表
        """
        try:
            # 资金数据基于股票池
            spm = self._get_stock_pool_manager()
            stock_pool = spm.get_stock_pool(lightweight=True)
            
            if stock_pool.empty:
                audit_logger.warning(
                    "股票池为空，无法获取资金符号",
                    extra={
                        "stage": "symbol_resolution",
                        "data_type": "fund",
                    }
                )
                return []
            
            symbols = stock_pool['symbol'].tolist()
            
            audit_logger.info(
                "获取资金符号（基于股票池）",
                extra={
                    "stage": "symbol_resolution",
                    "symbol_count": len(symbols),
                    "data_type": "fund",
                }
            )
            
            return symbols
            
        except Exception as e:
            audit_logger.error(
                "资金符号解析失败",
                extra={
                    "stage": "symbol_resolution",
                    "data_type": "fund",
                    "error": str(e),
                }
            )
            raise e
    
    def _resolve_index_symbols(self) -> list[str]:
        """解析指数符号
        
        Returns:
            指数符号列表
        """
        try:
            # 使用宇宙解析器获取指数
            universe_resolver = self._get_universe_resolver()
            symbols = universe_resolver.get_symbols_by_type(AssetType.INDEX)
            
            audit_logger.info(
                "获取指数符号",
                extra={
                    "stage": "symbol_resolution",
                    "symbol_count": len(symbols),
                    "data_type": "index",
                }
            )
            
            return symbols
            
        except Exception as e:
            audit_logger.error(
                "指数符号解析失败",
                extra={
                    "stage": "symbol_resolution",
                    "data_type": "index",
                    "error": str(e),
                }
            )
            raise e
    
    def get_stock_pool_overview(self) -> pd.DataFrame:
        """获取股票池概览
        
        Returns:
            股票池概览DataFrame
        """
        try:
            spm = self._get_stock_pool_manager()
            stock_pool = spm.get_stock_pool(lightweight=False)  # 获取完整信息
            
            audit_logger.info(
                "获取股票池概览",
                extra={
                    "stage": "symbol_resolution",
                    "stock_count": len(stock_pool) if not stock_pool.empty else 0,
                }
            )
            
            return stock_pool
            
        except Exception as e:
            audit_logger.error(
                "获取股票池概览失败",
                extra={
                    "stage": "symbol_resolution",
                    "error": str(e),
                }
            )
            raise e
    
    def diagnose_empty_stock_pool(self) -> dict:
        """诊断空股票池问题
        
        Returns:
            诊断结果字典
        """
        try:
            spm = self._get_stock_pool_manager()
            
            # 获取原始股票池（无过滤）
            raw_pool = spm.get_stock_pool(lightweight=True)
            
            # 获取配置信息
            config = spm.config_manager.get_stock_pool_config() if hasattr(spm, 'config_manager') else {}
            
            diagnosis = {
                "raw_pool_size": len(raw_pool) if not raw_pool.empty else 0,
                "config": config,
                "filters_applied": [],
                "recommendations": []
            }
            
            if raw_pool.empty:
                diagnosis["recommendations"].append("检查基础数据源是否可用")
                diagnosis["recommendations"].append("验证数据库连接和表结构")
            else:
                diagnosis["recommendations"].append("检查过滤条件是否过于严格")
                diagnosis["recommendations"].append("验证股票池配置参数")
            
            audit_logger.info(
                "股票池诊断完成",
                extra={
                    "stage": "symbol_resolution",
                    "raw_pool_size": diagnosis["raw_pool_size"],
                    "recommendations_count": len(diagnosis["recommendations"]),
                }
            )
            
            return diagnosis
            
        except Exception as e:
            audit_logger.error(
                "股票池诊断失败",
                extra={
                    "stage": "symbol_resolution",
                    "error": str(e),
                }
            )
            return {
                "error": str(e),
                "recommendations": ["检查系统配置和依赖服务"]
            }