import importlib
import inspect
import os
from typing import Any, Dict, List

from strategies.base_trader import BaseTrader, TraderStatus
from strategies.rl_strategy_adapter import RLStrategyAdapter
from utils.log_config import get_logger

logger = get_logger(__name__)


class StrategyManager:
    """
    策略管理器，负责发现、加载、管理和融合项目中的所有交易策略。
    """

    def __init__(self, strategy_dir: str, config: Dict[str, Any]):
        """
        初始化策略管理器。

        Args:
            strategy_dir (str): 包含策略实现的目录路径。
            config (Dict[str, Any]): 策略管理器的配置，包括策略启用/禁用、资金分配等。
        """
        self.strategy_dir = strategy_dir
        self.config = config.get('strategies', {})
        self.strategies = self._load_strategies()

    def _load_strategies(self) -> Dict[str, BaseTrader]:
        """
        动态发现并加载所有在配置中启用的策略。
        支持直接加载 BaseTrader 子类和通过适配器加载RL策略。
        """
        loaded_strategies: Dict[str, BaseTrader] = {}
        
        # 遍历配置文件中定义的每个策略
        for strategy_name, strategy_config in self.config.items():
            if not strategy_config.get('enabled', False):
                logger.info(f"策略 {strategy_name} 已被禁用，跳过加载。")
                continue

            try:
                strategy_type = strategy_config.get('type')

                if strategy_type == 'rl':
                    adapter_class_str = strategy_config.get('adapter_class')
                    if not adapter_class_str:
                        logger.error(f"RL策略 '{strategy_name}' 的配置中缺少 'adapter_class'。")
                        continue

                    # 动态导入并实例化适配器
                    adapter_module_path, adapter_class_name = adapter_class_str.rsplit('.', 1)
                    adapter_module = importlib.import_module(adapter_module_path)
                    adapter_class_obj = getattr(adapter_module, adapter_class_name)
                    
                    # 创建适配器实例
                    adapter_instance = adapter_class_obj(config=strategy_config)
                    adapter_instance.initialize()  # 初始化适配器
                    loaded_strategies[strategy_name] = adapter_instance
                    logger.info(f"成功加载并实例化了RL策略 '{strategy_name}' (适配器: {adapter_class_name})。")
                
                elif strategy_type == 'standard' or strategy_type is None: # 默认为标准策略
                    # 动态导入并实例化 BaseTrader 子类
                    module_path = strategy_config.get('module')
                    class_name = strategy_config.get('class')
                    
                    if not module_path or not class_name:
                        logger.error(f"策略 {strategy_name} 的配置缺少 'module' 或 'class' 字段。")
                        continue

                    module = importlib.import_module(module_path)
                    StrategyClass = getattr(module, class_name)

                    if not issubclass(StrategyClass, BaseTrader):
                        logger.error(f"类 {class_name} 不是 BaseTrader 的子类。")
                        continue
                        
                    strategy_instance = StrategyClass(config=strategy_config)
                    strategy_instance.initialize()  # 初始化策略
                    loaded_strategies[strategy_name] = strategy_instance
                    logger.info(f"成功加载并初始化标准策略: {strategy_name}")

            except Exception as e:
                logger.error(f"加载策略 {strategy_name} 失败: {e}", exc_info=True)

        return loaded_strategies

    def fuse_decisions(self, data: Dict[str, Any]) -> Dict[str, float]:
        """
        从所有启用的策略中获取交易决策，并进行融合。
        为每个策略的每个相关标的独立调用决策逻辑。

        Args:
            data (Dict[str, Any]): 最新的市场数据，key为标的代码，value为该标的的数据。

        Returns:
            Dict[str, float]: 融合后的最终交易信号，key为标的代码，value为目标仓位。
        """
        all_signals: Dict[str, float] = {}
        
        for name, strategy in self.strategies.items():
            strategy_config = self.config.get(name, {})
            symbols = strategy_config.get('symbols', [])
            weight = strategy_config.get('weight', 0)

            if not symbols or weight == 0:
                logger.warning(f"策略 {name} 没有配置有效的 symbols 或 weight，跳过决策。")
                continue

            # 遍历该策略负责的所有标的
            for symbol in symbols:
                # 检查该标的是否在本次市场数据中
                if symbol not in data:
                    logger.debug(f"市场数据中不包含标的 {symbol}，跳过策略 {name} 对其的决策。")
                    continue

                try:
                    # 获取该标的专属的市场数据
                    # 注意：这里假设 make_decision 接受的数据格式是单个标的的数据
                    symbol_specific_data = data[symbol]
                    
                    decision = strategy.make_decision(symbol_specific_data)
                    logger.info(f"Strategy {name} for symbol {symbol} returned decision: {decision}")
                    
                    position = self._convert_decision_to_position(decision)
                    logger.info(f"Converted to position: {position} with weight {weight} for symbol {symbol}")

                    if position is not None:
                        if symbol not in all_signals:
                            all_signals[symbol] = 0.0
                        # 应用加权仓位
                        all_signals[symbol] += position * weight
                
                except Exception as e:
                    logger.error(f"策略 {name} 为标的 {symbol} 生成决策失败: {e}", exc_info=True)

        return all_signals

    def _convert_decision_to_position(self, decision: Dict[str, Any]) -> float | None:
        """
        将策略的决策输出转换为标准化的目标仓位 (-1.0 到 1.0)。
        -1.0: 全仓做空
         0.0: 空仓
         1.0: 全仓做多
        """
        action = decision.get('action')
        if 'target_position' in decision:
            return float(decision['target_position'])
        elif action == 'buy':
            return 1.0
        elif action == 'sell':
            return -1.0
        elif action == 'hold':
            return 0.0
        
        return None # 未知或不支持的决策格式

    def get_strategy(self, name: str) -> BaseTrader | None:
        """
        获取已加载的策略实例。

        Args:
            name (str): 策略名称。

        Returns:
            BaseTrader | None: 策略实例，如果未找到则返回 None。
        """
        return self.strategies.get(name)

    def list_strategies(self) -> List[str]:
        """
        列出所有已加载的策略。

        Returns:
            List[str]: 策略名称列表。
        """
        return list(self.strategies.keys())