"""
动态仓位管理策略，根据市场环境和风控目标，在不同复杂度的策略间切换。
- **Phase 1: Multi-Armed Bandit (MAB)** - 探索期，快速试验不同仓位分布的有效性。
- **Phase 2: Constrained Optimization** - 稳定期，在满足风控限制（如最大回撤）
    的前提下，最大化夏普比率。
- **Phase 3: Actor-Critic RL** - 进化期，使用强化学习动态调整仓位，适应复杂市场模型。

核心组件:
- **DynamicPositionManager**: 策略管理器，负责根据阶段（Phase）切换和调整仓位策略。
- **RiskHardFence**: 风控硬标，提供独立的、基于规则的风控检查，作为所有策略的最后一道防线。
"""

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

# ==============================================================================
# 配置与数据结构
# ==============================================================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


@dataclass
class PositionConfig:
    """通用仓位策略配置"""

    min_position: float = 0.05
    max_position: float = 0.95
    risk_aversion: float = 0.5  # 风险厌恶系数


@dataclass
class MABConfig(PositionConfig):
    """MAB策略配置"""

    n_actions: int = 10  # 仓位划分的样本数
    epsilon: float = 0.1  # Epsilon-greedy策略的探索率


@dataclass
class ConstrainedConfig(PositionConfig):
    """约束优化策略配置"""

    target_sharpe_ratio: float = 1.5
    max_drawdown_limit: float = 0.15
    learning_rate: float = 0.01


@dataclass
class ActorCriticConfig(PositionConfig):
    """Actor-Critic策略配置"""

    actor_lr: float = 0.001
    critic_lr: float = 0.005
    gamma: float = 0.99  # 折扣因子
    state_dims: int = 6  # 状态特征维度


# ==============================================================================
# 风控硬标
# ==============================================================================


class RiskHardFence:
    """
    独立的风控硬标，提供基于规则的最终仓位检查。
    """

    @staticmethod
    def validate_position(
        position: float, market_data: dict, max_pos: float, min_pos: float
    ) -> float:
        """
        根据市场极端情况进行仓位调整。
        Args:
            position: 策略设计的仓位。
            market_data: 包含'volatility', 'liquidity_ratio'等指标的市场数据。
            max_pos: 最大允许仓位。
            min_pos: 最小允许仓位。
        Returns:
            经过风控调整后的仓位。
        """
        # 市场恐慌时，强制降低仓位
        if market_data.get("vix", 1.0) > 30:
            logger.warning("VIX 指数过高，触发恐慌性市场风控")
            position = min(position, 0.3)  # 硬顶

        # 流动性枯竭时，限制仓位
        if market_data.get("liquidity_ratio", 1.0) < 0.5:
            logger.warning("市场流动性不足，触发风控")
            position = min(position, 0.5)

        # 最终确保仓位在允许范围内
        return np.clip(position, min_pos, max_pos)


# ==============================================================================
# 仓位策略基类
# ==============================================================================


class BasePositionStrategy(ABC):
    """仓位策略的抽象基类"""

    def __init__(self, config: PositionConfig):
        self.config = config

    @abstractmethod
    def get_position(self, market_data: dict) -> float:
        """根据市场数据计算设计仓位"""
        pass

    @abstractmethod
    def update(self, reward: float, market_data: dict) -> None:
        """根据奖励信号更新策略"""
        pass


# ==============================================================================
# Phase 1: Multi-Armed Bandit (MAB) 策略
# ==============================================================================


class MABPositionStrategy(BasePositionStrategy):
    """
    使用Epsilon-Greedy多臂老虎机算法决定仓位。
    每个 "臂" 代表一个独立的仓位分布。
    """

    def __init__(self, config: MABConfig):
        super().__init__(config)
        self.config: MABConfig
        self.actions = np.linspace(
            self.config.min_position, self.config.max_position, self.config.n_actions
        )
        self.counts = [0] * self.config.n_actions
        self.values = [0.0] * self.config.n_actions
        self.last_action_index: int | None = None

    def get_position(self, market_data: dict) -> float:
        """探索或利用以选择最优仓位"""
        if np.random.rand() < self.config.epsilon:
            # 探索
            self.last_action_index = np.random.randint(0, self.config.n_actions)
        else:
            # 利用
            self.last_action_index = np.argmax(self.values)
        return self.actions[self.last_action_index]

    def update(self, reward: float, market_data: dict) -> None:
        """更新被选中的臂的值估计"""
        if self.last_action_index is None:
            return
        idx = self.last_action_index
        self.counts[idx] += 1
        n = self.counts[idx]
        old_value = self.values[idx]
        # 增量更新
        self.values[idx] = old_value + (reward - old_value) / n
        self.last_action_index = None  # 重置


# ==============================================================================
# Phase 2: 约束优化策略
# ==============================================================================


class ConstrainedPositionStrategy(BasePositionStrategy):
    """
    在满足风控限制（如夏普比率）的前提下，优化仓位。
    使用梯度上升法调整仓位以接近目标夏普比率。
    """

    def __init__(self, config: ConstrainedConfig):
        super().__init__(config)
        self.config: ConstrainedConfig
        self.current_position = (self.config.min_position + self.config.max_position) / 2
        self.position_history: list[float] = []
        self.reward_history: list[float] = []

    def get_position(self, market_data: dict) -> float:
        """返回当前仓位"""
        return self.current_position

    def update(self, reward: float, market_data: dict) -> None:
        """根据夏普比率与目标的差距，调整仓位"""
        self.position_history.append(self.current_position)
        self.reward_history.append(reward)

        if len(self.reward_history) < 20:  # 需要足够数据计算夏普比率
            return

        # 计算实际夏普比率
        returns = np.array(self.reward_history)
        mean_return = np.mean(returns)
        std_return = np.std(returns)
        current_sharpe = (mean_return / std_return) * np.sqrt(252) if std_return > 0 else 0

        # 计算梯度并更新仓位
        error = self.config.target_sharpe_ratio - current_sharpe
        gradient = error * self.config.learning_rate
        self.current_position += gradient
        self.current_position = np.clip(
            self.current_position, self.config.min_position, self.config.max_position
        )


# ==============================================================================
# Phase 3: Actor-Critic RL 策略
# ==============================================================================


class ActorCriticPositionStrategy(BasePositionStrategy):
    """
    使用Actor-Critic强化学习框架动态调整仓位。
    - Actor: 策略函数，决定在特定状态下采取的动作（仓位）。
    - Critic: 价值函数，评估状态的优劣，指导Actor学习。
    """

    def __init__(self, config: ActorCriticConfig):
        super().__init__(config)
        self.config: ActorCriticConfig
        self.actor_weights = np.random.rand(self.config.state_dims)
        self.critic_weights = np.random.rand(self.config.state_dims)
        self.last_state: np.ndarray | None = None
        self.last_action: float | None = None

    def _get_state(self, market_data: dict) -> np.ndarray:
        """从市场数据中提取状态特征"""
        # 标准化或归一化这些特征是非常重要的
        features = [
            market_data.get("expected_return", 0.0),
            market_data.get("trend_strength", 0.5),
            market_data.get("volatility", 0.2),
            market_data.get("volume_ratio", 1.0),
            market_data.get("rsi", 50) / 100.0,  # 归一化
            market_data.get("macd_signal", 0.0),
        ]
        return np.array(features)

    def get_position(self, market_data: dict) -> float:
        """Actor根据当前状态决定仓位"""
        state = self._get_state(market_data)
        # 线性策略，输出为仓位
        action = np.dot(state, self.actor_weights)
        # 添加随机噪声以探索
        action += np.random.normal(0, 0.1)
        position = np.clip(action, self.config.min_position, self.config.max_position)

        self.last_state = state
        self.last_action = position
        return position

    def update(self, reward: float, market_data: dict) -> None:
        """使用TD误差更新Actor和Critic的权重"""
        if self.last_state is None or self.last_action is None:
            return

        current_state = self._get_state(market_data)

        # Critic 更新
        v_last = np.dot(self.last_state, self.critic_weights)
        v_current = np.dot(current_state, self.critic_weights)
        td_error = reward + self.config.gamma * v_current - v_last
        self.critic_weights += self.config.critic_lr * td_error * self.last_state

        # Actor 更新
        self.actor_weights += self.config.actor_lr * td_error * self.last_state

        self.last_state = None
        self.last_action = None


# ==============================================================================
# 动态仓位管理器
# ==============================================================================


class DynamicPositionManager:
    """
    管理不同阶段的仓位策略，并集成风控。
    """

    def __init__(self, phase: str = "phase1"):
        self.current_phase = phase
        self.config: dict[str, MABConfig | ConstrainedConfig | ActorCriticConfig] = {
            "phase1": MABConfig(),
            "phase2": ConstrainedConfig(),
            "phase3": ActorCriticConfig(),
        }
        self.strategy: BasePositionStrategy = self._init_strategy()

    def _init_strategy(self) -> BasePositionStrategy:
        """根据当前阶段初始化策略实例"""
        if self.current_phase == "phase1":
            return MABPositionStrategy(self.config["phase1"])  # type: ignore
        elif self.current_phase == "phase2":
            return ConstrainedPositionStrategy(self.config["phase2"])  # type: ignore
        elif self.current_phase == "phase3":
            return ActorCriticPositionStrategy(self.config["phase3"])  # type: ignore
        else:
            raise ValueError(f"无效的策略阶段 {self.current_phase}")

    def get_position(self, market_data: dict, environment: str) -> float:
        """
        获取最终仓位设计。
        1. 调用当前策略获取设计仓位。
        2. 应用风控硬标进行调整。
        """
        suggested_position = self.strategy.get_position(market_data)

        # 应用风控硬标
        final_position = RiskHardFence.validate_position(
            suggested_position,
            market_data,
            self.config[self.current_phase].max_position,
            self.config[self.current_phase].min_position,
        )

        logger.info(
            f"[{self.current_phase.upper()}/{environment}] 设计仓位: {suggested_position:.2f}, "
            f"风控后仓位 {final_position:.2f}"
        )
        return final_position

    def update_strategy(self, reward: float, market_data: dict) -> None:
        """更新当前策略"""
        self.strategy.update(reward, market_data)
        logger.info(f"策略已根据奖励{reward:.4f} 更新。")

    def switch_phase(self, phase: str) -> None:
        """切换到新的策略阶段"""
        if phase in ["phase1", "phase2", "phase3"]:
            self.current_phase = phase
            self.strategy = self._init_strategy()
            logger.info(f"策略已切换到 {phase} 阶段。")
        else:
            raise ValueError(f"无效的阶段 {phase}")

    def save_state(self, filepath: str) -> None:
        """保存管理器和策略的状态"""
        state = {
            "current_phase": self.current_phase,
            "config": {k: v.__dict__ for k, v in self.config.items()},
            "strategy_state": self._get_strategy_state(),
        }
        with open(filepath, "w") as f:
            json.dump(state, f, indent=2)
        logger.info(f"策略状态已保存至{filepath}")

    def _get_strategy_state(self) -> dict:
        """获取当前策略的内部状态"""
        if isinstance(self.strategy, MABPositionStrategy):
            return {"counts": self.strategy.counts, "values": self.strategy.values}
        elif isinstance(self.strategy, ConstrainedPositionStrategy):
            return {
                "current_position": self.strategy.current_position,
                "position_history": self.strategy.position_history,
                "reward_history": self.strategy.reward_history,
            }
        elif isinstance(self.strategy, ActorCriticPositionStrategy):
            return {
                "actor_weights": self.strategy.actor_weights.tolist(),
                "critic_weights": self.strategy.critic_weights.tolist(),
            }
        return {}

    def load_state(self, filepath: str) -> None:
        """从文件加载状态"""
        with open(filepath) as f:
            state = json.load(f)

        self.current_phase = state["current_phase"]
        # self.config = ... # 按需恢复配置
        self.strategy = self._init_strategy()
        self._set_strategy_state(state.get("strategy_state", {}))
        logger.info(f"策略状态已从{filepath} 加载。")

    def _set_strategy_state(self, strategy_state: dict) -> None:
        """设置当前策略的内部状态"""
        if isinstance(self.strategy, MABPositionStrategy) and "counts" in strategy_state:
            self.strategy.counts = strategy_state["counts"]
            self.strategy.values = strategy_state["values"]
        elif (
            isinstance(self.strategy, ConstrainedPositionStrategy)
            and "current_position" in strategy_state
        ):
            self.strategy.current_position = strategy_state["current_position"]
            self.strategy.position_history = strategy_state.get("position_history", [])
            self.strategy.reward_history = strategy_state.get("reward_history", [])
        elif (
            isinstance(self.strategy, ActorCriticPositionStrategy)
            and "actor_weights" in strategy_state
        ):
            self.strategy.actor_weights = np.array(strategy_state["actor_weights"])
            self.strategy.critic_weights = np.array(strategy_state["critic_weights"])


# ==============================================================================
# 全局实例与API (简化使用)
# ==============================================================================

_position_manager: DynamicPositionManager | None = None


def get_position_manager() -> DynamicPositionManager:
    """获取全局唯一的仓位管理器实例 (单例模式)"""
    global _position_manager
    if _position_manager is None:
        _position_manager = DynamicPositionManager()
    return _position_manager


def get_dynamic_position(market_data: dict, environment: str = "live") -> float:
    """外部简化接口：获取动态仓位设计"""
    manager = get_position_manager()
    return manager.get_position(market_data, environment)


def update_position_strategy(reward: float, market_data: dict) -> None:
    """外部简化接口：更新仓位策略"""
    manager = get_position_manager()
    manager.update_strategy(reward, market_data)


# ==============================================================================
# 独立执行与测试
# ==============================================================================

if __name__ == "__main__":
    # 模拟市场数据
    mock_market_data = {
        "expected_return": 0.05,
        "trend_strength": 0.7,
        "volatility": 0.15,
        "volume_ratio": 1.2,
        "rsi": 65,
        "macd_signal": 0.02,
        "vix": 20,
        "liquidity_ratio": 1.5,
    }

    # --- 测试 Phase 1: MAB ---
    print("\n" + "=" * 20 + " Testing Phase 1: MAB " + "=" * 20)
    manager = DynamicPositionManager(phase="phase1")
    for i in range(20):
        pos = manager.get_position(mock_market_data, environment="test")
        # 模拟一个简单的奖励函数
        reward = 1.0 if pos > 0.5 else -0.5
        reward += np.random.normal(0, 0.2)
        manager.update_strategy(reward, mock_market_data)
        if i % 5 == 0:
            print(f"Step {i}: Position={pos:.2f}, Reward={reward:.2f}")

    # --- 测试 Phase 2: Constrained Optimization ---
    print("\n" + "=" * 20 + " Testing Phase 2: Constrained Opt " + "=" * 20)
    manager.switch_phase("phase2")
    for i in range(50):
        pos = manager.get_position(mock_market_data, environment="test")
        # 模拟与仓位相关的奖励
        reward = (pos - 0.4) * 0.1 + np.random.normal(0, 0.05)
        manager.update_strategy(reward, mock_market_data)
        if i % 10 == 0:
            print(f"Step {i}: Position={pos:.2f}, Reward={reward:.2f}")

    # --- 测试 Phase 3: Actor-Critic ---
    print("\n" + "=" * 20 + " Testing Phase 3: Actor-Critic " + "=" * 20)
    manager.switch_phase("phase3")
    for i in range(50):
        pos = manager.get_position(mock_market_data, environment="test")
        reward = (mock_market_data["expected_return"] * pos) - (
            mock_market_data["volatility"] * pos**2
        )
        manager.update_strategy(reward, mock_market_data)
        if i % 10 == 0:
            print(f"Step {i}: Position={pos:.2f}, Reward={reward:.2f}")

    # --- 测试状态保存与加载 ---
    print("\n" + "=" * 20 + " Testing State Save/Load " + "=" * 20)
    state_filepath = "position_strategy_state.json"
    manager.save_state(state_filepath)

    # 创建新实例并加载状态
    new_manager = DynamicPositionManager()
    new_manager.load_state(state_filepath)

    print(f"Original manager phase: {manager.current_phase}")
    print(f"Loaded manager phase: {new_manager.current_phase}")

    pos1 = manager.get_position(mock_market_data, "test")
    pos2 = new_manager.get_position(mock_market_data, "test")
    print(f"Position from original manager: {pos1:.4f}")
    print(f"Position from loaded manager: {pos2:.4f}")
    # 注意：由于AC策略中的随机性，结果可能不完全相同，但权重已加载
    # 清理
    import os

    os.remove(state_filepath)
    print(f"Cleaned up {state_filepath}")
