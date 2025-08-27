import importlib
import inspect
import os
import json
import re
from typing import Any, Dict, List, Optional

from core.audit import audit_logger, generate_trace_id
from strategies.base_trader import BaseTrader, TraderStatus
from strategies.capital.canary_manager import CanaryManager
from strategies.rl_strategy_adapter import RLStrategyAdapter
from utils.log_config import get_logger

logger = get_logger(__name__)


class StrategyManager:
    """
    策略管理器，负责发现、加载、管理和融合项目中的所有交易策略。
    支持冠军/挑战者模式下的灰度发布。
    """

    def __init__(self, strategy_dir: str, config: Dict[str, Any], data_cache: Any):
        """
        初始化策略管理器。

        Args:
            strategy_dir (str): 包含策略实现的目录路径。
            config (Dict[str, Any]): 策略管理器的配置，包括策略启用/禁用、资金分配等。
            data_cache (Any): 数据缓存实例。
        """
        self.strategy_dir = strategy_dir
        self.full_config = config
        self.data_cache = data_cache
        self.strategies_config_list = self.full_config.get('strategies', [])
        self.strategies_config_dict = {
            cfg['name']: cfg for cfg in self.strategies_config_list if 'name' in cfg
        }
        self.strategies: Dict[str, BaseTrader] = {}
        self.champion_strategy: BaseTrader | None = None
        self.challenger_strategy: BaseTrader | None = None
        self.canary_manager: CanaryManager | None = None
        self._load_strategies()

    def _to_snake_case(self, name: str) -> str:
        """Converts a PascalCase name to snake_case."""
        s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', name)
        return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()

    def _load_strategies(self) -> None:
        """
        动态发现并加载所有在配置中启用的策略。
        从注册表加载冠军/挑战者配置，并初始化CanaryManager。
        """
        # 加载所有在主配置中定义的策略
        for strategy_config in self.strategies_config_list:
            strategy_name = strategy_config.get('name')
            if not strategy_name:
                logger.warning("发现一个没有'name'的策略配置，已跳过。")
                continue
            
            instance = self._load_single_strategy(strategy_name, strategy_config)
            if instance:
                self.strategies[strategy_name] = instance

        # 从策略注册表加载灰度配置
        registry_path = self.full_config.get('strategy_registry_path', 'config/strategy_registry.json')
        try:
            with open(registry_path, 'r') as f:
                registry = json.load(f)
            
            env = self.full_config.get('environment', 'production')
            env_config = registry.get('environments', {}).get(env, {})
            
            champion_id = env_config.get('champion_strategy_id')
            # 简化处理，只取第一个挑战者
            challenger_id = next((c['id'] for c in env_config.get('challenger_strategies', []) if c['status'] == 'active'), None)

            if champion_id and challenger_id:
                self.champion_strategy = self.strategies.get(champion_id)
                self.challenger_strategy = self.strategies.get(challenger_id)
                
                if self.champion_strategy and self.challenger_strategy:
                    canary_config = self.full_config.get('canary_config', {})
                    self.canary_manager = CanaryManager(
                        champion_strategy_id=champion_id,
                        challenger_strategy_id=challenger_id,
                        config=canary_config
                    )
                    logger.info(f"灰度模式已激活 (环境: {env})：冠军 '{champion_id}', 挑战者 '{challenger_id}'")
                else:
                    logger.error(f"无法在已加载的策略中找到注册表定义的冠军/挑战者: C='{champion_id}', H='{challenger_id}'")
        except FileNotFoundError:
            logger.warning(f"策略注册表文件未找到: {registry_path}。将仅使用主配置中的策略。")
        except Exception as e:
            logger.error(f"加载或解析策略注册表失败: {e}", exc_info=True)

    def _load_single_strategy(self, strategy_name: str, strategy_config: Dict[str, Any]) -> BaseTrader | None:
        """
        加载单个策略实例。
        """
        if not strategy_config.get('enabled', False):
            logger.info(f"策略 {strategy_name} 已被禁用，跳过加载。")
            return None

        try:
            strategy_type = strategy_config.get('type', 'standard') # Default to standard

            if strategy_type == 'rl':
                # Placeholder for RL strategy loading logic
                logger.info(f"正在加载RL策略: {strategy_name}")
                # ... RL-specific loading logic ...
                return None # Not implemented yet
            
            elif strategy_type == 'standard':
                module_name_inferred = self._to_snake_case(strategy_name)
                module_name = strategy_config.get('module', f"strategies.{module_name_inferred}")
                class_name = strategy_config.get('class', strategy_name)

                logger.info(f"正在加载标准策略: {strategy_name} from {module_name}.{class_name}")
                
                strategy_module = importlib.import_module(module_name)
                StrategyClass = getattr(strategy_module, class_name)

                init_signature = inspect.signature(StrategyClass.__init__)
                params = init_signature.parameters

                init_args = {}
                if 'strategy_config' in params:
                    init_args['strategy_config'] = strategy_config
                elif 'config' in params: # 兼容旧版
                    init_args['config'] = strategy_config
                else:
                    logger.error(f"策略类 {class_name} 的构造函数缺少 'strategy_config' 或 'config' 参数。")
                    return None

                if 'data_cache' in params:
                    init_args['data_cache'] = self.data_cache
                
                instance = StrategyClass(**init_args)
                instance.initialize()  # 初始化策略，将状态从 CREATED -> INITIALIZED
                logger.info(f"策略 {strategy_name} 加载并实例化成功。")
                return instance
            else:
                logger.error(f"未知的策略类型 '{strategy_type}' for strategy {strategy_name}")
                return None

        except ImportError:
            logger.error(f"加载策略模块 {module_name} 失败。请确保文件存在且路径正确。")
            return None
        except AttributeError:
            logger.error(f"在模块 {module_name} 中未找到策略类 {class_name}。")
            return None
        except Exception as e:
            logger.error(f"加载策略 {strategy_name} 失败: {e}", exc_info=True)
            return None

    def fuse_decisions(self, data: Dict[str, Any], market_data: 'MarketData', execution_context: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
        """
        从所有启用的策略中获取交易决策，并进行融合。
        在灰度模式下，会根据 execution_context 中的 account_tag 决定使用哪个策略。

        Args:
            data (Dict[str, Any]): 最新的市场数据快照。
            market_data (MarketData): 完整的市场数据对象，用于访问历史。
            execution_context (Optional[Dict[str, Any]]): 执行上下文，包含 account_tag 等信息。

        Returns:
            Dict[str, float]: 融合后的最终交易信号。
        """
        trace_id = generate_trace_id()
        execution_context = execution_context or {}
        account_tag = execution_context.get('account_tag')

        audit_logger.log(
            stage="decision_fusion",
            event="fusion_started",
            trace_id=trace_id,
            data={"market_data_snapshot": data, "execution_context": execution_context}
        )

        all_signals: Dict[str, float] = {}
        individual_decisions = {}
        strategies_to_run = {}

        if self.canary_manager and self.champion_strategy and self.challenger_strategy:
            if account_tag == 'challenger':
                strategies_to_run = {self.canary_manager.challenger_strategy_id: self.challenger_strategy}
                logger.info(f"[TraceID: {trace_id}] 灰度运行(挑战者账户): {self.canary_manager.challenger_strategy_id}")
            else:
                strategies_to_run = {self.canary_manager.champion_strategy_id: self.champion_strategy}
                logger.info(f"[TraceID: {trace_id}] 灰度运行(冠军账户): {self.canary_manager.champion_strategy_id}")
        else:
            strategies_to_run = self.strategies
            logger.info(f"[TraceID: {trace_id}] 正常模式运行，策略数: {len(strategies_to_run)}")

        for name, strategy in strategies_to_run.items():
            strategy_config = self.strategies_config_dict.get(name, {})
            symbols = strategy_config.get('symbols') # Can be None
            weight = strategy_config.get('weight', 1.0)

            if not symbols:
                logger.warning(f"策略 {name} 没有配置 'symbols'，将应用于所有可用标的。")
                # Extract symbols from the top level of the market_data DataFrame multi-index
                if market_data and not market_data.data.empty:
                    symbols = market_data.data.columns.get_level_values(0).unique().tolist()
                else:
                    logger.warning(f"无法从空的market_data中推断标的列表，跳过策略 {name}。")
                    continue

            try:
                decision = strategy.make_decision(data, market_data, execution_context)
                logger.info(f"Strategy {name} returned decision: {decision}")
                individual_decisions[name] = decision

                if decision and 'signals' in decision and isinstance(decision['signals'], dict):
                    for symbol, signal_details in decision['signals'].items():
                        if symbol not in symbols:
                            logger.warning(f"策略 {name} 为未授权的标的 {symbol} 生成了信号，已忽略。")
                            continue

                        position = self._convert_decision_to_position(signal_details)
                        logger.info(f"Converted to position: {position} with weight {weight} for symbol {symbol}")

                        if position is not None:
                            all_signals.setdefault(symbol, 0.0)
                            all_signals[symbol] += position * weight
            
            except Exception as e:
                logger.error(f"策略 {name} 在决策时发生错误: {e}", exc_info=True)
                individual_decisions[name] = {"error": str(e)}

        # ... (rest of the method remains the same)
        # Final fusion logic
        final_signals = self._apply_fusion_logic(all_signals)

        audit_logger.log(
            stage="decision_fusion",
            event="fusion_completed",
            trace_id=trace_id,
            data={"individual_decisions": individual_decisions, "fused_signals": final_signals}
        )

        return final_signals

    def _convert_decision_to_position(self, decision: Dict[str, Any]) -> float | None:
        """
        将策略的详细决策转换为目标仓位比例。
        """
        action = decision.get('action')
        if action == 'buy':
            return decision.get('target_position', 1.0)  # 默认为满仓买入
        elif action == 'sell':
            return 0.0  # 卖出即清仓
        elif action == 'hold':
            return None # 保持现有仓位，返回None表示无操作
        return None

    def _apply_fusion_logic(self, signals: Dict[str, float]) -> Dict[str, float]:
        """
        应用融合逻辑，此处为简单求和，未来可扩展。
        确保仓位在 [0, 1] 范围内。
        """
        # Simple sum-up, can be replaced with more complex logic
        # e.g., weighted average, meta-strategy decision, etc.
        fused = {symbol: max(0.0, min(1.0, pos)) for symbol, pos in signals.items()}
        logger.info(f"Fused signals: {fused}")
        return fused

    def get_strategy(self, name: str) -> Optional[BaseTrader]:
        """
        获取指定名称的策略实例。
        """
        return self.strategies.get(name)

    def get_all_strategies(self) -> Dict[str, BaseTrader]:
        """
        获取所有已加载的策略实例。
        """
        return self.strategies

    def update_strategy_parameters(self, strategy_name: str, parameters: Dict[str, Any]) -> bool:
        """
        动态更新策略参数。
        """
        strategy = self.get_strategy(strategy_name)
        if strategy:
            logger.info(f"正在更新策略 {strategy_name} 的参数: {parameters}")
            return strategy.update_parameters(parameters)
        logger.error(f"尝试更新一个不存在的策略: {strategy_name}")
        return False