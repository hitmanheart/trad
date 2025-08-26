from typing import Any, Dict

import gymnasium as gym

from core.exceptions import TraderInitializationError
from strategies.base_trader import BaseTrader, TraderStatus
from utils.log_config import get_logger

logger = get_logger(__name__)


class RLStrategyAdapter(BaseTrader):
    """
    强化学习策略适配器。
    将一个基于 aymnasium.Env 的环境和一个预训练的RL模型封装成一个标准的 BaseTrader 策略。
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化RL策略适配器。
        实际的环境和模型加载被推迟到 `initialize` 方法中。
        """
        super().__init__(config)
        self.symbols = self.config.get("symbols", [])
        self.rl_env = None
        self.model = None
        self.obs = None

    def initialize(self):
        """
        通过创建环境和加载模型来初始化适配器。
        """
        super().initialize()  # Sets status to INITIALIZED
        try:
            self.rl_env = self._create_env()
            self.model = self._load_model()
            if self.rl_env and self.model:
                self.obs, _ = self.rl_env.reset()
                self.logger.info(f"RLStrategyAdapter '{self.name}' initialized successfully.")
            else:
                # 如果环境或模型未能创建/加载，则记录错误并转换到ERROR状态
                raise TraderInitializationError("Failed to create RL environment or load model.")
        except Exception as e:
            self.logger.error(f"Failed to initialize RLStrategyAdapter '{self.name}': {e}", exc_info=True)
            self._transition_to(TraderStatus.ERROR)
            raise TraderInitializationError(f"Error initializing RLStrategyAdapter '{self.name}'") from e

    def _create_env(self):
        """根据配置创建Gym环境。"""
        logger.error("RL环境创建逻辑 (_create_env) 尚未实现。")
        return None

    def _load_model(self):
        """根据配置加载预训练的RL模型。"""
        logger.error("RL模型加载逻辑 (_load_model) 尚未实现。")
        return None

    def _core_decision_logic(self, data: Any, portfolio: Any = None) -> Dict[str, Any]:
        """
        使用RL模型进行决策，并将其转换为标准决策格式。
        """
        if self.model is None:
            logger.warning(f"RL策略 '{self.name}' 的模型尚未加载。")
            return self.generate_empty_decision()

        # 从传入的 market_data 中动态提取最新的观测值
        # RL 策略通常需要一个全局的 obs，而不是按标的拆分的
        obs = data.get('obs')

        if obs is None:
            # 如果顶级没有 'obs'，则尝试从与此策略关联的第一个标的中寻找
            if self.symbols:
                asset_data = data.get(self.symbols[0])
                if isinstance(asset_data, dict):
                    obs = asset_data.get('obs')

        if obs is None:
            self.logger.warning(f"策略 '{self.name}' 无法在数据中找到 'obs'。")
            return self.generate_empty_decision()

        # 使用模型进行预测
        action, _ = self.model.predict(obs, deterministic=True)

        # 将模型的动作转换为标准化的决策字典
        if action == 1:  # Buy
            return {"action": "buy", "position": 1.0}
        elif action == 2:  # Sell
            return {"action": "sell", "position": -1.0}
        else:  # Hold or other actions
            return self.generate_empty_decision()

    def _validate_data(self, data: Dict[str, Any]) -> bool:
        """数据验证逻辑。对于RL适配器，可以简化或依赖于环境内部的验证。"""
        return True

    def _update_state(self, trade_decision: Dict[str, Any]):
        """状态更新逻辑。RL适配器的状态由其内部环境和模型管理。"""
        # 在RL环境中，状态通常在 `step` 函数后更新，这里可以留空或添加额外逻辑
        pass

    def _log_metrics(self, trade_decision: Dict[str, Any]):
        """记录适配器特有的指标。"""
        # 可以记录与RL相关的特定指标，例如动作分布等
        pass