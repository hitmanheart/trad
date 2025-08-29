import importlib
import inspect
import json
import os
import re

from datetime import datetime
from typing import Any, Dict, List, Optional

from core.audit import audit_logger, generate_trace_id
from core.governance.canary_policy import SharpeRatioPolicy
from strategies.base_trader import BaseTrader
from strategies.capital.canary_manager import CanaryManager
from strategies.rl_strategy_adapter import RLStrategyAdapter
from utils.log_config import get_logger

logger = get_logger(__name__)


class StrategyManager:
    """
    策略管理器，负责发现、加载、管理和融合项目中的所有交易策略。
    支持冠军/挑战者模式下的灰度发布。
    """

    def __init__(self, config: Dict[str, Any], data_cache: Any, strategy_dir: Optional[str] = None, load_strategies: bool = True):
        """
        初始化策略管理器。

        Args:
            config (Dict[str, Any]): 策略管理器的配置。
            data_cache (Any): 数据缓存实例。
            strategy_dir (Optional[str]): 包含策略实现的目录路径。
            load_strategies (bool): 是否在初始化时加载所有策略实例。
        """
        self.strategy_dir = strategy_dir
        self.full_config = config
        self.data_cache = data_cache
        self.strategies: Dict[str, BaseTrader] = {}
        self.champion_strategy: BaseTrader | None = None
        self.challenger_strategy: BaseTrader | None = None
        self.canary_manager: CanaryManager | None = None
        self.registry_path = self.full_config.get('strategy_registry_path', 'config/strategy_registry.json')

        # 初始化策略配置列表和字典
        self.strategies_config_list = []
        self.strategies_config_dict = {}

        # 从配置中获取策略列表
        strategies_config = self.full_config.get('strategies', [])

        # 处理策略配置
        for item in strategies_config:
            if isinstance(item, str):  # 如果是文件路径
                try:
                    # 构建绝对路径（如果是相对路径）
                    if not os.path.isabs(item):
                        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
                        full_path = os.path.join(base_dir, item)
                    else:
                        full_path = item

                    # 读取策略配置文件
                    with open(full_path, encoding='utf-8') as f:
                        strategy_config = json.load(f)
                        if 'name' in strategy_config:
                            self.strategies_config_list.append(strategy_config)
                            self.strategies_config_dict[strategy_config['name']] = strategy_config
                except Exception as e:
                    logger.error(f"加载策略配置文件失败 {item}: {e}")
            elif isinstance(item, dict) and 'name' in item:  # 如果是直接的配置字典
                self.strategies_config_list.append(item)
                self.strategies_config_dict[item['name']] = item

        if load_strategies:
            self._load_strategies()

    def list_strategies(self) -> List[str]:
        """返回当前加载的所有策略的名称列表。"""
        return list(self.strategies.keys())

    def _to_snake_case(self, name: str) -> str:
        """Converts a PascalCase name to snake_case."""
        s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', name)
        return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()

    def _load_strategies(self) -> None:
        """
        动态发现并加载所有在配置中启用的策略。
        从注册表加载冠军/挑战者配置，并初始化CanaryManager。
        """
        # 加载所有在配置中定义的策略
        for strategy_config in self.strategies_config_list:
            strategy_name = strategy_config.get('name')
            if not strategy_name:
                logger.warning("发现一个没有'name'的策略配置，已跳过。")
                continue

            instance = self._load_single_strategy(strategy_name, strategy_config)
            if instance:
                self.strategies[strategy_name] = instance

        # 从策略注册表加载灰度配置
        registry = self._read_registry()
        if not registry:
            return

        env = self.full_config.get('environment', 'production')
        env_config = registry.get('environments', {}).get(env, {})

        champion_id = env_config.get('champion_strategy_id')
        # 简化处理，只取第一个挑战者
        challenger_id = next((c['id'] for c in env_config.get('challenger_strategies', []) if c.get('status') == 'active'), None)

        if champion_id and challenger_id:
            self.champion_strategy = self.strategies.get(champion_id)
            self.challenger_strategy = self.strategies.get(challenger_id)

            if self.champion_strategy and self.challenger_strategy:
                canary_config = self.full_config.get('canary_config', {})

                # 动态加载和实例化灰度策略
                policy_name = canary_config.get('policy', 'SharpeRatioPolicy')
                policy_config = canary_config.get('policy_config', {})

                try:
                    # 使用 globals() 从当前模块的全局作用域中查找策略类
                    PolicyClass = globals()[policy_name]
                    canary_policy = PolicyClass(policy_config)
                    logger.info(f"成功加载灰度策略: {policy_name}")
                except KeyError:
                    logger.error(f"未找到指定的灰度策略类: {policy_name}。将回退到默认的 SharpeRatioPolicy。")
                    canary_policy = SharpeRatioPolicy(policy_config)

                self.canary_manager = CanaryManager(
                    champion_strategy_id=champion_id,
                    challenger_strategy_id=challenger_id,
                    policy=canary_policy,
                    config=canary_config
                )
                logger.info(f"灰度模式已激活 (环境: {env})：冠军 '{champion_id}', 挑战者 '{challenger_id}', 策略: {policy_name}")
            else:
                logger.error(f"无法在已加载的策略中找到注册表定义的冠军/挑战者: C='{champion_id}', H='{challenger_id}'")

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
                logger.info(f"正在加载RL策略: {strategy_name}")
                # 使用 RLStrategyAdapter 来包装和加载RL策略
                adapter = RLStrategyAdapter(strategy_config=strategy_config, data_cache=self.data_cache)
                try:
                    adapter.initialize()
                    logger.info(f"RL策略 {strategy_name} 加载并实例化成功。")
                except Exception as e:
                    logger.warning(f"RL策略 {strategy_name} 初始化失败，但仍返回适配器实例: {e}")
                return adapter

            elif strategy_type == 'standard':
                class_path = strategy_config.get('class')
                if class_path and '.' in class_path:
                    # Handle fully qualified class path
                    try:
                        module_name, class_name = class_path.rsplit('.', 1)
                    except ValueError:
                        logger.error(f"策略 '{strategy_name}' 的 'class' 配置 '{class_path}' 格式无效。")
                        return None
                else:
                    # Fallback to original logic for locally defined strategies
                    module_name_inferred = self._to_snake_case(strategy_name)
                    module_name = strategy_config.get('module', f"strategies.{module_name_inferred}")
                    class_name = class_path or strategy_name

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
        # 优先使用target_position字段（如果存在）
        if 'target_position' in decision:
            return decision['target_position']

        # 回退到action字段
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
        允许负值表示卖空仓位。
        """
        # Simple sum-up, can be replaced with more complex logic
        # e.g., weighted average, meta-strategy decision, etc.
        # 不再限制在[0,1]范围内，允许负值表示卖空
        fused = signals.copy()  # 直接使用加权得分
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

    def _read_registry(self) -> Dict:
        """安全地读取策略注册表文件。"""
        try:
            with open(self.registry_path) as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning(f"策略注册表文件未找到: {self.registry_path}。返回空配置。")
            return {}
        except json.JSONDecodeError:
            logger.error(f"解析策略注册表文件失败: {self.registry_path}。返回空配置。")
            return {}

    def _write_registry(self, registry: Dict) -> bool:
        """安全地写入策略注册表文件。"""
        try:
            with open(self.registry_path, 'w', encoding='utf-8') as f:
                json.dump(registry, f, indent=4, ensure_ascii=False)
            logger.info(f"策略注册表已成功更新: {self.registry_path}")
            return True
        except OSError as e:
            logger.error(f"写入策略注册表文件失败: {e}")
            return False

    def get_champion_strategy_id(self, env_tag: str) -> Optional[str]:
        """获取指定环境下冠军策略的ID。"""
        registry = self._read_registry()
        return registry.get("environments", {}).get(env_tag, {}).get("champion_strategy_id")

    def get_challenger_strategy_ids(self, env_tag: str) -> List[str]:
        """获取指定环境下所有活跃挑战者策略的ID列表。"""
        registry = self._read_registry()
        env_config = registry.get("environments", {}).get(env_tag, {})
        challengers = env_config.get("challenger_strategies", [])
        return [c['id'] for c in challengers if c.get('status') == 'active']

    def _promote_challenger_in_registry(self, registry: Dict, challenger_id: str, env_tag: str) -> Dict | None:
        """
        在给定的注册表字典中，将指定的挑战者策略提升为新的冠军策略。
        这是一个纯函数，不执行任何 I/O 操作。

        Args:
            registry (Dict): 要修改的策略注册表字典。
            challenger_id (str): 要提升的挑战者策略的 ID。
            env_tag (str): 目标环境。

        Returns:
            Dict | None: 如果成功，返回修改后的注册表字典；否则返回 None。
        """
        env_config = registry.get("environments", {}).get(env_tag)
        if not env_config:
            logger.error(f"环境 '{env_tag}' 在注册表中未找到。")
            return None

        challengers = env_config.get("challenger_strategies", [])
        
        challenger_found = False
        for challenger in challengers:
            if challenger.get("id") == challenger_id and challenger.get("status") == "active":
                challenger_found = True
                break

        if not challenger_found:
            logger.error(f"在环境 '{env_tag}' 中未找到ID为 '{challenger_id}' 的活跃挑战者。")
            return None

        # 从挑战者列表中移除已晋升的策略
        env_config["challenger_strategies"] = [c for c in challengers if c.get("id") != challenger_id]


        previous_champion_id = env_config.get("champion_strategy_id")
        env_config["champion_strategy_id"] = challenger_id
        env_config["previous_champion_id"] = previous_champion_id
        env_config["last_promotion_date"] = datetime.utcnow().isoformat()

        # 记录晋升历史
        history = env_config.setdefault("history", [])
        history.append({
            "type": "PROMOTION",
            "promoted_strategy_id": challenger_id,
            "previous_champion_id": previous_champion_id,
            "timestamp": env_config["last_promotion_date"]
        })

        logger.info(f"策略 '{challenger_id}' 已在内存中被提升为 '{env_tag}' 环境的新冠军，替换了 '{previous_champion_id}'")
        return registry

    def promote_challenger_to_champion(self, challenger_id: str, env_tag: str) -> bool:
        """将指定的挑战者策略提升为新的冠军策略（读取、修改、写入）。"""
        registry = self._read_registry()
        if not registry:
            return False

        updated_registry = self._promote_challenger_in_registry(registry, challenger_id, env_tag)
        if not updated_registry:
            return False

        return self._write_registry(updated_registry)

    def demote_champion_to_disabled(self, champion_id: str, reason: str, env_tag: str) -> bool:
        """
        将现任冠军策略降级，并从挑战者中提升一个新冠军。
        此操作是原子的（一次读取，一次写入）。
        """
        registry = self._read_registry()
        if not registry:
            return False

        env_config = registry.get("environments", {}).get(env_tag)
        if not env_config or env_config.get("champion_strategy_id") != champion_id:
            logger.error(f"环境 '{env_tag}' 中当前的冠军策略不是 '{champion_id}'。")
            return False

        # 找到一个活跃的挑战者来晋升
        active_challengers = self.get_challenger_strategy_ids(env_tag)
        if not active_challengers:
            logger.error(f"无法降级冠军 '{champion_id}'，因为没有活跃的挑战者可以接替。")
            return False

        new_champion_id = active_challengers[0]
        logger.warning(f"冠军策略 '{champion_id}' 因 '{reason}' 将被降级。新冠军将是 '{new_champion_id}'")

        # 在内存中晋升新的冠军
        registry_after_promotion = self._promote_challenger_in_registry(registry, new_champion_id, env_tag)
        if not registry_after_promotion:
             logger.error(f"在内存中将 '{new_champion_id}' 晋升为新冠军失败。")
             return False

        # 在更新后的注册表中记录降级信息
        env_config_after_promotion = registry_after_promotion["environments"][env_tag]
        env_config_after_promotion.setdefault("demoted_champions", []).append({
            "id": champion_id,
            "demotion_date": datetime.utcnow().isoformat(),
            "reason": reason
        })

        audit_logger.log(
            stage="strategy_management",
            event="champion_demoted",
            data={"champion_id": champion_id, "reason": reason, "new_champion": new_champion_id, "env": env_tag}
        )

        return self._write_registry(registry_after_promotion)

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

    def _to_snake_case(self, name: str) -> str:
        """将驼峰命名转换为蛇形命名。"""
        s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', name)
        return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()



    def add_challenger(self, strategy_id: str, strategy_class: str, parameters: Dict[str, Any], performance_metrics: Dict[str, Any], env_tag: str = 'default'):
        """
        动态添加一个新的挑战者策略。
        这包括创建配置、加载策略实例、更新策略注册表。
        """
        logger.info(f"Attempting to add new challenger '{strategy_id}' based on class '{strategy_class}'")

        # 1. 创建策略配置
        module_name = self._to_snake_case(strategy_class)
        strategy_config = {
            "enabled": True,
            "type": "standard",
            "module": f"strategies.{module_name}",
            "class": strategy_class,
            "parameters": parameters,
            "performance": performance_metrics,
            "role": "challenger",
            "created_at": datetime.utcnow().isoformat()
        }

        # 2. 加载策略实例
        instance = self._load_single_strategy(strategy_id, strategy_config)
        if not instance:
            logger.error(f"Failed to load new challenger strategy '{strategy_id}'. Aborting.")
            return False

        # 3. 将新策略添加到管理器
        self.strategies[strategy_id] = instance
        self.strategies_config_dict[strategy_id] = strategy_config
        logger.info(f"Successfully loaded and added new challenger strategy '{strategy_id}'.")

        # 4. 更新策略注册表
        try:
            registry = self._read_registry()

            if "strategies" not in registry:
                registry["strategies"] = {}
            registry["strategies"][strategy_id] = strategy_config

            env_config = registry.get("environments", {}).get(env_tag, {})
            if "challenger_strategies" not in env_config:
                env_config["challenger_strategies"] = []

            if not any(c['id'] == strategy_id for c in env_config["challenger_strategies"]):
                env_config["challenger_strategies"].append({"id": strategy_id, "status": "active"})

            if "environments" not in registry:
                registry["environments"] = {}
            registry["environments"][env_tag] = env_config

            self._write_registry(registry)
            logger.info(f"Successfully updated strategy registry with new challenger '{strategy_id}'.")
            return True
        except Exception as e:
            logger.error(f"Failed to update strategy registry for challenger '{strategy_id}': {e}", exc_info=True)
            if strategy_id in self.strategies:
                del self.strategies[strategy_id]
            if strategy_id in self.strategies_config_dict:
                del self.strategies_config_dict[strategy_id]
            return False
