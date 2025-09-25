"""交易员管理器模块

负责管理和协调不同类型的AI交易员，包括稳健型、趋势型、机会型等交易员的创建、配置和访问。
"""

from typing import Any, Dict, Optional, Union

from core.logging.log_config import get_logger
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader

logger = get_logger(__name__)


class TraderManager:
    """交易员管理器
    
    负责管理和协调不同类型的AI交易员，提供统一的接口来创建、配置和访问交易员实例。
    """
    
    def __init__(self, config: Dict[str, Any]):
        """初始化交易员管理器
        
        Args:
            config: 配置字典，包含交易员的配置信息
        """
        self.config = config
        self.traders: Dict[str, Union[StableTrader, TrendTrader, OpportunisticTrader]] = {}
        self.logger = logger
        
        # 初始化默认交易员
        self._initialize_default_traders()
    
    def _initialize_default_traders(self):
        """初始化默认的交易员实例"""
        try:
            # 获取交易员配置
            trader_configs = self.config.get('traders', {})
            
            # 创建稳健型交易员
            if 'stable' in trader_configs:
                stable_config = trader_configs['stable']
                stable_config['trader_id'] = 'stable_trader'
                self.traders['stable'] = StableTrader(stable_config)
                self.logger.info("已创建稳健型交易员")
            
            # 创建趋势型交易员
            if 'trend' in trader_configs:
                trend_config = trader_configs['trend']
                trend_config['trader_id'] = 'trend_trader'
                self.traders['trend'] = TrendTrader(trend_config)
                self.logger.info("已创建趋势型交易员")
            
            # 创建机会型交易员
            if 'opportunistic' in trader_configs:
                opp_config = trader_configs['opportunistic']
                opp_config['trader_id'] = 'opportunistic_trader'
                self.traders['opportunistic'] = OpportunisticTrader(opp_config)
                self.logger.info("已创建机会型交易员")
            
            # 如果没有配置，创建默认交易员
            if not self.traders:
                self._create_default_traders()
                
        except Exception as e:
            self.logger.error(f"初始化交易员失败: {e}")
            # 创建默认交易员作为后备
            self._create_default_traders()
    
    def _create_default_traders(self):
        """创建默认配置的交易员"""
        try:
            # 默认稳健型交易员配置
            default_stable_config = {
                'trader_id': 'default_stable_trader',
                'version': '1.0.0',
                'model_type': 'PPO',
                'enable_fundamental': False
            }
            self.traders['default_trader'] = StableTrader(default_stable_config)
            self.traders['stable'] = self.traders['default_trader']
            
            # 默认趋势型交易员配置
            default_trend_config = {
                'trader_id': 'default_trend_trader',
                'version': '1.0.0',
                'model_type': 'PPO',
                'enable_fundamental': False
            }
            self.traders['trend'] = TrendTrader(default_trend_config)
            
            self.logger.info("已创建默认交易员配置")
            
        except Exception as e:
            self.logger.error(f"创建默认交易员失败: {e}")
    
    def get_trader(self, trader_name: str) -> Optional[Union[StableTrader, TrendTrader, OpportunisticTrader]]:
        """获取指定名称的交易员
        
        Args:
            trader_name: 交易员名称
            
        Returns:
            交易员实例，如果不存在则返回None
        """
        trader = self.traders.get(trader_name)
        if trader is None:
            self.logger.warning(f"未找到交易员: {trader_name}，可用的交易员: {list(self.traders.keys())}")
        return trader
    
    def add_trader(self, name: str, trader: Union[StableTrader, TrendTrader, OpportunisticTrader]):
        """添加新的交易员
        
        Args:
            name: 交易员名称
            trader: 交易员实例
        """
        self.traders[name] = trader
        self.logger.info(f"已添加交易员: {name}")
    
    def remove_trader(self, name: str) -> bool:
        """移除交易员
        
        Args:
            name: 交易员名称
            
        Returns:
            是否成功移除
        """
        if name in self.traders:
            del self.traders[name]
            self.logger.info(f"已移除交易员: {name}")
            return True
        else:
            self.logger.warning(f"尝试移除不存在的交易员: {name}")
            return False
    
    def list_traders(self) -> list[str]:
        """列出所有交易员名称
        
        Returns:
            交易员名称列表
        """
        return list(self.traders.keys())
    
    def get_trader_count(self) -> int:
        """获取交易员数量
        
        Returns:
            交易员数量
        """
        return len(self.traders)
    
    def get_all_traders(self) -> Dict[str, Union[StableTrader, TrendTrader, OpportunisticTrader]]:
        """获取所有交易员
        
        Returns:
            交易员字典
        """
        return self.traders.copy()
