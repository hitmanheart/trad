#!/usr/bin/env python3
"""策略管理器模块

负责发现、加载、管理和融合项目中的所有交易策略。
支持冠军/挑战者模式下的灰度发布。
"""

import importlib
import inspect
import json
import os
import re
from typing import TYPE_CHECKING, Any, Optional

from zinfra.base.audit import audit_logger, generate_trace_id
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.logging.log_config import get_logger

if TYPE_CHECKING:
    from strategies.base_trader import BaseTrader
    from strategies.capital.canary_manager import CanaryManager
    from zservices.events import MarketEvent, SignalEvent

logger = get_logger(__name__)

_LEGACY_STRATEGY_CLASS_PATH_MAP: dict[str, str] = {
    "autogen.generated_strategy.GeneratedStrategy": "zservices.autogen.generated_strategy.GeneratedStrategy",
}
_WARNED_LEGACY_CLASS_PATHS: set[str] = set()


def normalize_strategy_class_path(class_path: str | None) -> str | None:
    # 迁移期 class path 归一化（用于清理 legacy import surface）。
    if class_path is None:
        return None
    migrated = _LEGACY_STRATEGY_CLASS_PATH_MAP.get(class_path)
    if migrated is None:
        return class_path
    if class_path not in _WARNED_LEGACY_CLASS_PATHS:
        _WARNED_LEGACY_CLASS_PATHS.add(class_path)
        logger.warning(
            "Strategy class path 已迁移: %s -> %s (compat mapping; please update persisted configs)",
            class_path,
            migrated,
        )
    return migrated



class StrategyManager(UnifiedBaseManager):
    """策略管理器，负责发现、加载、管理和融合项目中的所有交易策略。
    支持冠军/挑战者模式下的灰度发布。
    """

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "strategy_registry_path": "config/strategy_registry.json",
            "strategies": [],
            "enable_canary": False,
            "canary_config": {},
        }

    def _initialize(
        self,
        data_cache: Any,
        strategy_dir: str | None = None,
        load_strategies: bool = True,
        **kwargs,
    ) -> None:
        """初始化策略管理器。

        Args:
            data_cache (Any): 数据缓存实例。
            strategy_dir (Optional[str]): 包含策略实现的目录路径。
            load_strategies (bool): 是否在初始化时加载所有策略实例。
            **kwargs: 其他初始化参数

        """
        logger.info(f"传入的config: {self.config}")
        logger.info(f"传入的data_cache: {data_cache}")
        logger.info(f"传入的strategy_dir: {strategy_dir}")
        logger.info(f"传入的load_strategies: {load_strategies}")

        self.strategy_dir = strategy_dir or "strategies"
        self.data_cache = data_cache
        self.strategies: dict[str, BaseTrader] = {}
        self.champion_strategy: BaseTrader | None = None
        self.challenger_strategy: BaseTrader | None = None
        self.canary_manager: CanaryManager | None = None
        self.challenger_configs: list[dict[str, Any]] = []
        logger.info("StrategyManager属性初始化完成。")

        self.registry_path = self.get_config_value("strategy_registry_path")
        logger.info(f"registry_path: {self.registry_path}")

        self.strategies_config_list = []
        self.strategies_config_dict = {}
        logger.info("策略配置列表和字典初始化完成。")

        strategies_config = self.get_config_value("strategies")
        logger.info(f"传入的策略配置: {strategies_config}")

        # 处理不同格式的strategies配置
        if isinstance(strategies_config, dict):
            # 如果是字典格式，转换为列表格式
            for strategy_name, strategy_data in strategies_config.items():
                if isinstance(strategy_data, dict):
                    strategy_data["name"] = strategy_name
                    self.strategies_config_list.append(strategy_data)
                    self.strategies_config_dict[strategy_name] = strategy_data
                    logger.info(f"添加策略配置字典: {strategy_name}")
        elif isinstance(strategies_config, list):
            # 如果是列表格式，按原逻辑处理
            for item in strategies_config:
                logger.info(f"处理策略配置项: {item}, 类型: {type(item)}")
                if isinstance(item, str):
                    try:
                        full_path = item
                        if not os.path.isabs(item):
                            full_path = os.path.join(os.getcwd(), item)

                        with open(full_path, encoding="utf-8") as f:
                            strategy_config = json.load(f)
                            self.strategies_config_list.append(strategy_config)
                            self.strategies_config_dict[strategy_config["name"]] = strategy_config
                    except Exception as e:
                        logger.error(f"加载策略配置文件失败 {item}: {e}")
                elif isinstance(item, dict) and "name" in item:
                    self.strategies_config_list.append(item)
                    self.strategies_config_dict[item["name"]] = item
                    logger.info(f"添加策略配置字典: {item['name']}")
                else:
                    logger.warning(f"无效的策略配置项: {item}")
        else:
            logger.warning(f"无效的strategies配置格式: {type(strategies_config)}，期望dict或list")

        logger.info(f"处理后的策略配置列表: {self.strategies_config_list}")
        logger.info(f"处理后的策略配置字典: {self.strategies_config_dict}")

        if load_strategies:
            logger.info("开始加载策略...")
            try:
                self._load_strategies()
                logger.info("策略加载完成。")
            except Exception as e:
                logger.error(f"策略加载过程中出现异常: {e}", exc_info=True)
                raise
        else:
            logger.info("跳过策略加载。")

        logger.info("StrategyManager构造函数执行完成。")
        logger.info(f"最终加载的策略数量: {len(self.strategies)}")
        logger.info(f"最终加载的策略列表: {list(self.strategies.keys())}")

    def _get_default_config(self) -> dict[str, Any]:
        """获取StrategyManager的默认配置

        Returns:
            默认配置字典

        """
        return {
            "strategy_registry_path": "config/strategy_registry.json",
            "strategies": [],  # 默认为空列表
            "canary": {
                "enabled": False,
            },
        }

    def list_strategies(self) -> list[str]:
        """返回当前加载的所有策略的名称列表。"""
        return list(self.strategies.keys())

    def _to_snake_case(self, name: str) -> str:
        """Converts a PascalCase name to snake_case."""
        s1 = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
        return re.sub("([a-z0-9])([A-Z])", r"\1_\2", s1).lower()

    def _load_strategies(self) -> None:
        """动态发现并加载所有在配置中启用的策略。
        从注册表加载冠军/挑战者配置，并初始化CanaryManager。
        """
        logger.info("开始执行_load_strategies方法。")
        logger.info(f"策略配置列表: {self.strategies_config_list}")

        for strategy_config in self.strategies_config_list:
            strategy_name = strategy_config.get("name")
            if not strategy_name:
                logger.warning("发现一个没有'name'的策略配置，已跳过。")
                continue

            instance = self._load_single_strategy(strategy_name, strategy_config)
            if instance:
                self.strategies[strategy_name] = instance

        logger.info(f"已加载的策略: {list(self.strategies.keys())}")
        logger.info("_load_strategies方法执行完成。")

        # 灰度发布相关逻辑
        self._setup_canary()

    def _setup_canary(self):
        """设置灰度发布"""
        # 此处添加从注册表加载灰度配置的逻辑

    def _load_single_strategy(
        self,
        strategy_name: str,
        strategy_config: dict[str, Any],
    ) -> Optional["BaseTrader"]:
        """加载单个策略实例。"""
        if not strategy_config.get("enabled", False):
            logger.info(f"策略 {strategy_name} 已被禁用，跳过加载。")
            return None

        strategy_type = strategy_config.get("type", "standard")
        class_path = strategy_config.get("class")

        class_path = normalize_strategy_class_path(class_path)

        try:
            if strategy_type == "rl":
                logger.info(f"正在加载RL策略: {strategy_name}")
                from strategies.rl_strategy_adapter import RLStrategyAdapter

                adapter = RLStrategyAdapter(strategy_config, self.data_cache)
                try:
                    adapter.initialize()
                    logger.info(f"RL策略 {strategy_name} 加载并实例化成功。")
                    return adapter
                except Exception as e:
                    logger.warning(f"RL策略 {strategy_name} 初始化失败: {e}")
                    return adapter

            elif strategy_type == "standard":
                logger.info(f"开始加载标准策略: {strategy_name}")
                if not class_path or "." not in class_path:
                    logger.error(
                        f"策略 '{strategy_name}' 的 'class' 配置 '{class_path}' 格式无效。",
                    )
                    return None

                module_name, class_name = class_path.rsplit(".", 1)
                logger.info(
                    f"解析 class_path 得到 module_name: {module_name}, class_name: {class_name}",
                )

                try:
                    module = importlib.import_module(module_name)
                    logger.info(f"成功导入模块: {module_name}")
                except ImportError as e:
                    logger.error(f"导入模块 {module_name} 失败: {e}", exc_info=True)
                    return None

                try:
                    strategy_class = getattr(module, class_name)
                    logger.info(f"成功获取策略类: {class_name}")
                except AttributeError:
                    logger.error(f"在模块 {module_name} 中未找到策略类 {class_name}。")
                    return None

                # 实例化策略
                try:
                    init_args = {}
                    params = inspect.signature(strategy_class.__init__).parameters

                    if class_name == "GeneratedStrategy" and "parameters" in params:
                        if "parameters" in strategy_config:
                            init_args["parameters"] = strategy_config["parameters"]
                            logger.info("为 GeneratedStrategy 设置 'parameters' 参数")
                        else:
                            logger.error("GeneratedStrategy 构造函数中缺少 'parameters' 参数。")
                            return None

                    if "symbols" in params:
                        init_args["symbols"] = strategy_config.get("symbols", [])
                        logger.info(f"为策略 {strategy_name} 设置 'symbols' 参数")

                    if "strategy_config" in params:
                        init_args["strategy_config"] = strategy_config
                        logger.info(f"为策略 {strategy_name} 设置 strategy_config 参数")
                    elif "config" in params:  # 兼容旧版
                        init_args["config"] = strategy_config
                        logger.info(f"为策略 {strategy_name} 设置 config 参数")

                    if "data_cache" in params:
                        init_args["data_cache"] = self.data_cache
                        logger.info(f"为策略 {strategy_name} 设置 data_cache 参数")

                    instance = strategy_class(**init_args)
                    logger.info(f"策略 {strategy_name} 实例化成功。")

                    instance.initialize()
                    logger.info(f"策略 {strategy_name} 初始化成功")
                    return instance
                except Exception as e:
                    logger.error(f"实例化或初始化策略 {strategy_name} 失败: {e}", exc_info=True)
                    return None
            else:
                logger.error(f"未知的策略类型 '{strategy_type}' for strategy {strategy_name}")
                return None

        except Exception as e:
            logger.error(f"加载策略 {strategy_name} 过程中发生未知错误: {e}", exc_info=True)
            return None

    def get_strategy(self, name: str) -> Optional["BaseTrader"]:
        """根据名称获取策略实例。"""
        return self.strategies.get(name)

    def get_challenger_configs(self) -> list[str]:
        """返回当前加载的所有挑战者策略的名称列表。"""
        return [config["id"] for config in self.challenger_configs]

    def add_challenger_strategy(
        self,
        name: str,
        strategy_class: str,
        parameters: dict[str, Any],
        parent_strategy: str,
        generation_report: dict[str, Any],
    ) -> None:
        """添加一个新的挑战者策略。"""
        challenger_id = generation_report.get("best_individual", {}).get("id", name)

        # 创建挑战者配置
        base_config = self.strategies_config_dict.get(parent_strategy, {})
        challenger_config = {
            "id": challenger_id,
            "name": name,
            "class": strategy_class,
            "type": "standard",
            "enabled": True,
            "parameters": parameters,
            "parent": parent_strategy,
            "symbols": base_config.get("symbols", []),
        }

        # 加载并注册策略实例
        instance = self._load_single_strategy(name, challenger_config)
        if instance:
            self.strategies[name] = instance
            self.challenger_configs.append(challenger_config)
            logger.info(f"成功加载并注册新的挑战者策略: {name} (ID: {challenger_id})")
            self._update_registry()
        else:
            logger.error(f"加载挑战者策略 {name} 失败。")

    def _update_registry(self):
        """更新策略注册表文件。"""
        try:
            registry_data = {
                "champion": self.champion_strategy.name if self.champion_strategy else None,
                "challengers": self.challenger_configs,
            }
            with open(self.registry_path, "w", encoding="utf-8") as f:
                json.dump(registry_data, f, indent=4)
            logger.info(f"策略注册表已更新: {self.registry_path}")
        except Exception as e:
            logger.error(f"更新策略注册表失败: {e}", exc_info=True)

    def remove_strategy(self, strategy_id: str) -> bool:
        """移除一个策略。"""
        if strategy_id in self.strategies:
            del self.strategies[strategy_id]
            if strategy_id in self.strategies_config_dict:
                del self.strategies_config_dict[strategy_id]
            self.strategies_config_list = [
                s for s in self.strategies_config_list if s.get("name") != strategy_id
            ]
            logger.info(f"策略 {strategy_id} 已被移除。")
            return True
        logger.warning(f"尝试移除一个不存在的策略: {strategy_id}")
        return False

    def generate_signals(self, event: "MarketEvent") -> list["SignalEvent"]:
        """为所有激活的策略生成交易信号。"""
        all_signals = []
        trace_id = generate_trace_id()

        if self.canary_manager and self.champion_strategy and self.challenger_strategy:
            # 灰度模式
            signals = self.canary_manager.generate_signals(
                event,
                self.champion_strategy,
                self.challenger_strategy,
            )
            all_signals.extend(signals)
        else:
            # 标准模式
            for strategy_name, strategy in self.strategies.items():
                if strategy.is_active():
                    try:
                        signals = strategy.generate_signals(event)
                        if signals:
                            all_signals.extend(signals)
                            audit_logger.info(
                                f"策略 {strategy_name} 生成了{len(signals)} 个信号",
                                extra={
                                    "trace_id": trace_id,
                                    "strategy": strategy_name,
                                    "event_time": event.timestamp,
                                },
                            )
                    except Exception as e:
                        logger.error(f"策略 {strategy_name} 生成信号时出错: {e}", exc_info=True)

        return all_signals
