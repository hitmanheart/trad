"""
动态学习仓位策略
Phase 1-3渐进式实现：从Multi-Armed Bandit到Actor-Critic RL

设计原则：
1. 先简单后复杂，确保每个阶段都有回退机制
2. 严格消费风控输出，不自建风控逻辑
3. 支持环境切换档位，有单日|Δposition|限幅机制
"""

import json
import logging

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Optional

import numpy as np

from strategies.risk.risk_manager import RiskManager

logger = logging.getLogger(__name__)


@dataclass
class PositionConfig:
    """仓位配置数据结构"""

    environment: str  # TREND_UP, TREND_DOWN, SHOCK, etc.
    base_position: float  # 基础仓位比例
    max_position: float = 1.0  # 最大仓位比例
    min_position: float = 0.0  # 最小仓位比例
    daily_limit: float = 0.2  # 单日|Δposition|限幅


class BasePositionStrategy(ABC):
    """仓位策略基类"""

    @abstractmethod
    def get_position(self, market_data: Dict, risk_signal: Dict) -> float:
        """获取当前建议仓位"""

    @abstractmethod
    def update(self, reward: float, market_data: Dict) -> None:
        """根据奖励更新策略"""


class MABPositionStrategy(BasePositionStrategy):
    """
    Phase 1: Multi-Armed Bandit仓位策略
    固定λ，探索不同仓位档位
    """

    def __init__(self, config: PositionConfig, arms: Optional[list] = None):
        self.config = config
        self.arms = arms or [0.2, 0.4, 0.6, 0.8, 1.0]  # 预设仓位档位
        self.n_arms = len(self.arms)

        # Bandit参数
        self.counts = [0] * self.n_arms  # 每个臂的尝试次数
        self.values = [0.0] * self.n_arms  # 每个臂的平均奖励
        self.epsilon = 0.1  # 探索率

        logger.info(f"MAB策略初始化完成，仓位档位: {self.arms}")

    def get_position(self, market_data: Dict, risk_signal: Dict) -> float:
        """根据Bandit算法选择仓位"""
        if np.random.random() < self.epsilon:
            # 探索：随机选择
            arm_idx = np.random.randint(self.n_arms)
        else:
            # 利用：选择最佳臂
            arm_idx = np.argmax(self.values)

        selected_position = self.arms[arm_idx]
        self.last_arm_idx = arm_idx

        # 应用风控限制
        risk_limit = risk_signal.get("max_position", 1.0)
        final_position = min(selected_position, risk_limit, self.config.max_position)

        # 单日限幅检查
        if hasattr(self, "last_position"):
            delta = abs(final_position - self.last_position)
            if delta > self.config.daily_limit:
                direction = 1 if final_position > self.last_position else -1
                final_position = self.last_position + direction * self.config.daily_limit

        self.last_position = final_position
        return final_position

    def update(self, reward: float, market_data: Dict) -> None:
        """更新Bandit参数"""
        if hasattr(self, "last_arm_idx"):
            arm_idx = self.last_arm_idx
            self.counts[arm_idx] += 1
            n = self.counts[arm_idx]
            self.values[arm_idx] = ((n - 1) * self.values[arm_idx] + reward) / n


class ConstrainedPositionStrategy(BasePositionStrategy):
    """
    Phase 2: 约束优化策略
    对偶λ在线调整
    """

    def __init__(self, config: PositionConfig):
        self.config = config
        self.lambda_param = 0.5  # 初始对偶变量
        self.learning_rate = 0.01
        self.position_history = []
        self.reward_history = []

    def get_position(self, market_data: Dict, risk_signal: Dict) -> float:
        """基于约束优化计算仓位"""
        # 计算预期收益和风险
        expected_return = market_data.get("expected_return", 0.0)
        expected_risk = market_data.get("expected_risk", 0.1)

        # 约束优化：最大化收益 - λ*风险
        target_position = max(0, (expected_return - self.lambda_param * expected_risk))

        # 应用风控和配置限制
        risk_limit = risk_signal.get("max_position", 1.0)
        final_position = max(self.config.min_position, min(target_position, risk_limit, self.config.max_position))

        # 单日限幅
        if self.position_history:
            delta = abs(final_position - self.position_history[-1])
            if delta > self.config.daily_limit:
                direction = 1 if final_position > self.position_history[-1] else -1
                final_position = self.position_history[-1] + direction * self.config.daily_limit

        self.position_history.append(final_position)
        return final_position

    def update(self, reward: float, market_data: Dict) -> None:
        """在线更新对偶变量λ"""
        self.reward_history.append(reward)

        if len(self.reward_history) > 10:  # 有足够历史数据
            recent_risk = np.std(self.reward_history[-10:])
            target_risk = 0.05  # 目标风险水平

            # 梯度更新λ
            gradient = recent_risk - target_risk
            self.lambda_param = max(0.01, self.lambda_param + self.learning_rate * gradient)


class ActorCriticPositionStrategy(BasePositionStrategy):
    """
    Phase 3: Actor-Critic RL策略
    仅训练仓位头部，保持策略结构固定
    """

    def __init__(self, config: PositionConfig, state_dim: int = 10):
        self.config = config
        self.state_dim = state_dim

        # Actor网络（仓位决策）
        self.actor_weights = np.random.randn(state_dim) * 0.01
        self.critic_weights = np.random.randn(state_dim) * 0.01

        self.gamma = 0.95  # 折扣因子
        self.actor_lr = 0.001
        self.critic_lr = 0.01

        self.memory = []
        self.max_memory = 1000

    def _get_state_features(self, market_data: Dict) -> np.ndarray:
        """提取状态特征"""
        features = [
            market_data.get("trend_strength", 0.0),
            market_data.get("volatility", 0.1),
            market_data.get("volume_ratio", 1.0),
            market_data.get("rsi", 50.0) / 100.0,
            market_data.get("macd_signal", 0.0),
            # 添加更多特征...
        ]
        return np.array(features[: self.state_dim])

    def get_position(self, market_data: Dict, risk_signal: Dict) -> float:
        """Actor网络输出仓位"""
        state = self._get_state_features(market_data)

        # Actor输出
        raw_position = np.tanh(np.dot(state, self.actor_weights))
        target_position = (raw_position + 1) / 2  # 映射到[0,1]

        # 应用限制
        risk_limit = risk_signal.get("max_position", 1.0)
        final_position = max(self.config.min_position, min(target_position, risk_limit, self.config.max_position))

        # 单日限幅
        if self.memory:
            last_pos = self.memory[-1]["position"] if self.memory else 0.5
            delta = abs(final_position - last_pos)
            if delta > self.config.daily_limit:
                direction = 1 if final_position > last_pos else -1
                final_position = last_pos + direction * self.config.daily_limit

        # 存储状态用于训练
        self.memory.append({"state": state, "position": final_position, "timestamp": datetime.now()})

        # 限制内存大小
        if len(self.memory) > self.max_memory:
            self.memory.pop(0)

        return final_position

    def update(self, reward: float, market_data: Dict) -> None:
        """更新Actor-Critic网络"""
        if len(self.memory) < 2:
            return

        # 获取最近的状态和动作
        recent = self.memory[-2:]
        state = recent[0]["state"]
        action = recent[0]["position"]
        next_state = recent[1]["state"]

        # Critic更新
        current_value = np.dot(state, self.critic_weights)
        next_value = np.dot(next_state, self.critic_weights)
        td_error = reward + self.gamma * next_value - current_value

        self.critic_weights += self.critic_lr * td_error * state

        # Actor更新
        actor_grad = (action - 0.5) * state * td_error  # 简化的策略梯度
        self.actor_weights += self.actor_lr * actor_grad


class DynamicPositionManager:
    """动态仓位管理器，支持三阶段切换"""

    def __init__(self, config_path: Optional[str] = None):
        self.config = self._load_config(config_path)
        self.current_phase = "phase1"  # 从Phase 1开始
        self.strategy = None
        self.risk_manager = RiskManager()
        self.trader_id = None  # 可选的交易员ID

        self._init_strategy()

    def _load_config(self, config_path: str) -> Dict[str, PositionConfig]:
        """加载仓位配置"""
        default_config = {
            "DEFAULT": PositionConfig("DEFAULT", 0.5, daily_limit=0.2),
            "TREND_UP": PositionConfig("TREND_UP", 0.8),
            "TREND_DOWN": PositionConfig("TREND_DOWN", 0.2),
            "SHOCK": PositionConfig("SHOCK", 0.3),
            "BULL": PositionConfig("BULL", 1.0),
            "BEAR": PositionConfig("BEAR", 0.1),
        }

        if config_path and os.path.exists(config_path):
            with open(config_path) as f:
                user_config = json.load(f)
                # 合并用户配置
                for env, cfg in user_config.items():
                    if env in default_config:
                        default_config[env].__dict__.update(cfg)

        return default_config

    def _init_strategy(self):
        """初始化当前阶段的策略"""
        base_config = PositionConfig("DEFAULT", 0.5)

        if self.current_phase == "phase1":
            self.strategy = MABPositionStrategy(base_config)
        elif self.current_phase == "phase2":
            self.strategy = ConstrainedPositionStrategy(base_config)
        elif self.current_phase == "phase3":
            self.strategy = ActorCriticPositionStrategy(base_config)

        logger.info(f"初始化{self.current_phase}策略: {type(self.strategy).__name__}")

    def get_position(self, market_data: Dict, environment: str) -> float:
        """获取当前建议仓位，集成5.3.9风控硬护栏"""
        try:
            # 获取当前环境配置
            config = self.config.get(environment, self.config["DEFAULT"])

            # 5.3.9 风控硬护栏检查
            if hasattr(self.risk_manager, "get_hard_risk_limits"):
                # 使用新的硬护栏接口
                hard_limits = self.risk_manager.get_hard_risk_limits(
                    market_data, trader_id=getattr(self, "trader_id", None)
                )

                # 构建风控信号
                risk_signal = {
                    "max_position": hard_limits["effective_position_limit"],
                    "allow_new_position": hard_limits["allow_new_position"],
                    "strategy_active": hard_limits["strategy_active"],
                    "risk_score": hard_limits["risk_score"],
                    "current_drawdown": hard_limits["current_drawdown"],
                    "consecutive_losses": hard_limits["consecutive_losses"],
                }

                # 检查硬护栏状态
                if not hard_limits["allow_new_position"]:
                    logger.warning("日度回撤熔断触发，禁止新开仓")
                    return 0.0

                if not hard_limits["strategy_active"]:
                    logger.warning("策略熔断触发，暂停交易")
                    return 0.0

                if hard_limits["effective_position_limit"] <= 0:
                    logger.warning("仓位限制为0，禁止交易")
                    return 0.0

                logger.debug(
                    f"风控硬护栏检查通过 - "
                    f"最大仓位: {hard_limits['effective_position_limit']:.4f}, "
                    f"风险评分: {hard_limits['risk_score']:.2f}, "
                    f"允许开仓: {hard_limits['allow_new_position']}"
                )
            else:
                # 兼容旧版本风控接口
                risk_signal = self.risk_manager.get_position_limits(market_data)

            # 获取仓位建议
            position = self.strategy.get_position(market_data, risk_signal)

            # 应用单日限幅
            if hasattr(self, "last_position"):
                delta = abs(position - self.last_position)
                if delta > config.daily_limit:
                    direction = 1 if position > self.last_position else -1
                    position = self.last_position + direction * config.daily_limit
                    logger.debug(f"应用单日限幅: 调整后仓位 {position:.4f}")

            self.last_position = position

            logger.info(
                f"环境: {environment}, 建议仓位: {position:.4f}, 风险限制: {risk_signal.get('max_position', 1.0):.4f}"
            )
            return position

        except Exception as e:
            logger.error(f"获取仓位失败: {e}")
            return 0.0

    def update_strategy(self, reward: float, market_data: Dict) -> None:
        """更新策略参数"""
        self.strategy.update(reward, market_data)

    def switch_phase(self, phase: str) -> None:
        """切换到新的阶段"""
        if phase in ["phase1", "phase2", "phase3"]:
            self.current_phase = phase
            self._init_strategy()
            logger.info(f"切换到{phase}阶段")
        else:
            raise ValueError(f"无效的阶段: {phase}")

    def save_state(self, filepath: str):
        """保存策略状态"""
        state = {
            "current_phase": self.current_phase,
            "strategy_type": type(self.strategy).__name__,
            "config": {k: v.__dict__ for k, v in self.config.items()},
        }

        if isinstance(self.strategy, MABPositionStrategy):
            state.update({"counts": self.strategy.counts, "values": self.strategy.values})
        elif isinstance(self.strategy, ConstrainedPositionStrategy):
            state.update(
                {
                    "lambda_param": self.strategy.lambda_param,
                    "position_history": self.strategy.position_history,
                    "reward_history": self.strategy.reward_history,
                }
            )
        elif isinstance(self.strategy, ActorCriticPositionStrategy):
            state.update(
                {
                    "actor_weights": self.strategy.actor_weights.tolist(),
                    "critic_weights": self.strategy.critic_weights.tolist(),
                }
            )

        with open(filepath, "w") as f:
            json.dump(state, f, indent=2)

    def load_state(self, filepath: str):
        """加载策略状态"""
        with open(filepath) as f:
            state = json.load(f)

        self.current_phase = state["current_phase"]
        self._init_strategy()

        # 恢复策略状态
        if isinstance(self.strategy, MABPositionStrategy) and "counts" in state:
            self.strategy.counts = state["counts"]
            self.strategy.values = state["values"]
        elif isinstance(self.strategy, ConstrainedPositionStrategy) and "lambda_param" in state:
            self.strategy.lambda_param = state["lambda_param"]
            self.strategy.position_history = state.get("position_history", [])
            self.strategy.reward_history = state.get("reward_history", [])
        elif isinstance(self.strategy, ActorCriticPositionStrategy) and "actor_weights" in state:
            self.strategy.actor_weights = np.array(state["actor_weights"])
            self.strategy.critic_weights = np.array(state["critic_weights"])


# 全局实例
_position_manager = None


def get_position_manager() -> DynamicPositionManager:
    """获取全局仓位管理器实例"""
    global _position_manager
    if _position_manager is None:
        _position_manager = DynamicPositionManager()
    return _position_manager


# 对外API
def get_dynamic_position(market_data: Dict, environment: str) -> float:
    """获取动态仓位建议的简化接口"""
    manager = get_position_manager()
    return manager.get_position(market_data, environment)


def update_position_strategy(reward: float, market_data: Dict) -> None:
    """更新仓位策略的简化接口"""
    manager = get_position_manager()
    manager.update_strategy(reward, market_data)


if __name__ == "__main__":
    # 测试代码
    manager = DynamicPositionManager()

    # 模拟测试数据
    test_data = {
        "expected_return": 0.05,
        "expected_risk": 0.1,
        "trend_strength": 0.7,
        "volatility": 0.15,
        "volume_ratio": 1.2,
        "rsi": 65,
        "macd_signal": 0.02,
    }

    # 测试不同环境
    environments = ["TREND_UP", "SHOCK", "BULL"]
    for env in environments:
        position = manager.get_position(test_data, env)
        print(f"环境: {env}, 建议仓位: {position:.2f}")

        # 模拟更新
        reward = np.random.normal(0.01, 0.02)
        manager.update_strategy(reward, test_data)

    # 保存状态
    manager.save_state("position_strategy_state.json")
