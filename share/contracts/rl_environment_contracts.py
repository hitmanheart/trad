"""RL环境与模型管理契约定义

本模块定义了强化学习环境创建、模型管理等专用契约，
为RL评估提供标准化的环境和模型适配接口。
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

import pandas as pd

JsonDict = dict[str, object]


def _json_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _str_value(value: object, default: str) -> str:
    return str(value) if isinstance(value, str) and value else default


def _float_value(value: object, default: float) -> float:
    if isinstance(value, int | float):
        return float(value)
    return default


def _int_value(value: object, default: int) -> int:
    if isinstance(value, int):
        return int(value)
    return default


class RLEnvironmentType(Enum):
    """RL环境类型枚举"""

    TRADING = "trading_env"  # 交易环境
    PORTFOLIO = "portfolio_env"  # 投资组合环境
    MARKET_MAKING = "market_making_env"  # 做市商环境
    ARBITRAGE = "arbitrage_env"  # 套利环境


class RLAlgorithmType(Enum):
    """RL算法类型枚举"""

    PPO = "ppo"  # Proximal Policy Optimization
    A2C = "a2c"  # Advantage Actor-Critic
    TD3 = "td3"  # Twin Delayed Deep Deterministic Policy Gradient
    DQN = "dqn"  # Deep Q-Network
    DDPG = "ddpg"  # Deep Deterministic Policy Gradient


@dataclass
class RLEnvironmentConfig:
    """RL环境配置契约

    定义创建RL环境所需的标准化配置参数。
    支持不同类型的交易环境和自定义参数。

    Attributes:
        env_type: 环境类型
        market_data: 市场数据DataFrame
        initial_capital: 初始资金
        transaction_cost: 交易成本比例
        max_position: 最大持仓比例
        lookback_window: 历史数据窗口大小
        features: 特征列名列表
        reward_scaling: 奖励缩放因子
        action_space_type: 动作空间类型（discrete/continuous）
        state_normalization: 是否进行状态归一化
        custom_params: 自定义环境参数

    """

    # 基础配置
    env_type: RLEnvironmentType = RLEnvironmentType.TRADING
    market_data: pd.DataFrame = field(default_factory=pd.DataFrame)

    # 交易配置
    initial_capital: float = 100000.0
    transaction_cost: float = 0.001
    max_position: float = 1.0

    # 环境配置
    lookback_window: int = 30
    features: list[str] = field(default_factory=list)
    reward_scaling: float = 1.0

    # 空间配置
    action_space_type: str = "discrete"  # discrete or continuous
    state_normalization: bool = True

    # 自定义参数
    custom_params: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        """后初始化验证"""
        # 验证初始资金
        if self.initial_capital <= 0:
            raise ValueError("initial_capital must be positive")

        # 验证交易成本
        if not 0 <= self.transaction_cost <= 1:
            raise ValueError("transaction_cost must be between 0 and 1")

        # 验证最大持仓
        if not 0 <= self.max_position <= 1:
            raise ValueError("max_position must be between 0 and 1")

        # 验证历史窗口
        if self.lookback_window <= 0:
            raise ValueError("lookback_window must be positive")


@dataclass
class RLModelConfig:
    """RL模型配置契约

    定义RL模型创建和管理所需的标准化配置参数。
    支持不同算法类型和超参数配置。

    Attributes:
        algorithm: RL算法类型
        policy: 策略网络类型
        learning_rate: 学习率
        batch_size: 批次大小
        buffer_size: 经验回放缓冲区大小
        gamma: 折扣因子
        tau: 软更新系数
        exploration_noise: 探索噪声
        policy_kwargs: 策略网络参数
        algorithm_kwargs: 算法特定参数
        device: 计算设备（cpu/cuda）
        seed: 随机种子

    """

    # 算法配置
    algorithm: RLAlgorithmType = RLAlgorithmType.PPO
    policy: str = "MlpPolicy"

    # 训练超参数
    learning_rate: float = 3e-4
    batch_size: int = 64
    buffer_size: int = 100000
    gamma: float = 0.99
    tau: float = 0.005

    # 探索配置
    exploration_noise: float = 0.1

    # 网络配置
    policy_kwargs: JsonDict = field(default_factory=dict)
    algorithm_kwargs: JsonDict = field(default_factory=dict)

    # 系统配置
    device: str = "auto"
    seed: int | None = None

    def __post_init__(self) -> None:
        """后初始化验证"""
        # 验证学习率
        if not 0 < self.learning_rate <= 1:
            raise ValueError("learning_rate must be between 0 and 1")

        # 验证批次大小
        if self.batch_size <= 0:
            raise ValueError("batch_size must be positive")

        # 验证缓冲区大小
        if self.buffer_size <= 0:
            raise ValueError("buffer_size must be positive")

        # 验证折扣因子
        if not 0 <= self.gamma <= 1:
            raise ValueError("gamma must be between 0 and 1")

        # 验证软更新系数
        if not 0 <= self.tau <= 1:
            raise ValueError("tau must be between 0 and 1")


@dataclass
class EnhancedRLModelConfig:
    """增强RL模型配置契约 - 融合111目录标准

    基于111目录的优秀设计，提供更强大的RL模型配置能力。
    支持多算法配置、自定义网络架构、高级训练参数等。

    主要增强功能：
    1. 支持多模型并行训练和比较（如111目录中的两个PPO模型对比）
    2. 集成ConvLSTMFeatureExtractor等自定义网络架构
    3. 支持111目录的policy_kwargs标准（features_extractor_class等）
    4. 兼容111目录的配置格式和参数命名
    5. 支持基本面数据集成和多维特征提取

    Attributes:
        # 核心算法配置
        algorithm: RL算法类型（PPO/A2C/TD3/DQN等）
        policy: 策略网络类型（MlpPolicy/CnnPolicy等）
        model_name: 模型名称标识

        # 训练超参数（111目录标准）
        learning_rate: 学习率
        batch_size: 批次大小
        total_timesteps: 总训练步数
        n_steps: PPO/A2C每次更新的步数
        n_epochs: PPO训练轮数

        # 网络架构配置（111目录增强）
        policy_kwargs: 策略网络参数，支持features_extractor_class
        network_arch: 网络架构配置（隐藏层等）
        features_extractor_class: 自定义特征提取器类名
        features_extractor_kwargs: 特征提取器参数

        # 高级训练配置
        algorithm_kwargs: 算法特定参数
        train_params: 训练参数字典（111目录格式）
        verbose: 训练日志详细程度

        # 多模型支持
        model_comparison: 是否启用多模型比较
        comparison_models: 对比模型配置列表

        # 环境和数据配置
        env_config: 环境配置参数
        data_config: 数据配置参数

        # 系统配置
        device: 计算设备
        seed: 随机种子
        save_path: 模型保存路径

    """

    # 核心算法配置
    algorithm: RLAlgorithmType = RLAlgorithmType.PPO
    policy: str = "MlpPolicy"
    model_name: str = "enhanced_rl_model"

    # 训练超参数（111目录标准）
    learning_rate: float = 3e-4
    batch_size: int = 64
    total_timesteps: int = 100000
    n_steps: int = 2048  # PPO/A2C专用
    n_epochs: int = 10  # PPO专用

    # 网络架构配置（111目录增强）
    policy_kwargs: JsonDict = field(default_factory=dict)
    network_arch: JsonDict = field(default_factory=lambda: {"pi": [64, 64], "vf": [64, 64]})
    features_extractor_class: str | None = None
    features_extractor_kwargs: JsonDict = field(default_factory=dict)

    # 高级训练配置
    algorithm_kwargs: JsonDict = field(default_factory=dict)
    train_params: JsonDict = field(default_factory=dict)
    verbose: int = 1

    # 多模型支持
    model_comparison: bool = False
    comparison_models: list[JsonDict] = field(default_factory=list)

    # 环境和数据配置
    env_config: JsonDict = field(default_factory=dict)
    data_config: JsonDict = field(default_factory=dict)

    # 系统配置
    device: str = "auto"
    seed: int | None = None
    save_path: str = "./models"

    def __post_init__(self) -> None:
        """后初始化验证和配置处理"""
        # 基础参数验证
        if not 0 < self.learning_rate <= 1:
            raise ValueError("learning_rate must be between 0 and 1")

        if self.batch_size <= 0:
            raise ValueError("batch_size must be positive")

        if self.total_timesteps <= 0:
            raise ValueError("total_timesteps must be positive")

        # 处理111目录标准的policy_kwargs
        self._process_policy_kwargs()

        # 处理网络架构配置
        self._process_network_arch()

        # 处理训练参数
        self._process_train_params()

    def _process_policy_kwargs(self) -> None:
        """处理111目录标准的policy_kwargs配置"""
        # 如果指定了自定义特征提取器
        if self.features_extractor_class:
            self.policy_kwargs["features_extractor_class"] = self.features_extractor_class
            if self.features_extractor_kwargs:
                self.policy_kwargs["features_extractor_kwargs"] = self.features_extractor_kwargs

        # 合并网络架构到policy_kwargs
        if self.network_arch and "net_arch" not in self.policy_kwargs:
            self.policy_kwargs["net_arch"] = self.network_arch

    def _process_network_arch(self) -> None:
        """处理网络架构配置，兼容111目录格式"""
        # 如果network_arch包含pi和vf键，转换为stable_baselines3格式
        if isinstance(self.network_arch, dict) and "pi" in self.network_arch:
            # 转换为stable_baselines3的net_arch格式
            self.policy_kwargs["net_arch"] = [
                dict(
                    pi=self.network_arch["pi"],
                    vf=self.network_arch.get("vf", self.network_arch["pi"]),
                ),
            ]

    def _process_train_params(self) -> None:
        """处理训练参数，兼容111目录的train_params格式"""
        if self.train_params:
            # 从train_params中提取算法特定参数
            algo_name = self.algorithm.value.lower()
            if algo_name in self.train_params:
                algo_params = self.train_params[algo_name]
                # 合并到algorithm_kwargs
                self.algorithm_kwargs.update(_json_dict(algo_params))

    @classmethod
    def from_111_config(cls, config_dict: Mapping[str, object]) -> "EnhancedRLModelConfig":
        """从111目录格式的配置创建EnhancedRLModelConfig

        Args:
            config_dict: 111目录格式的配置字典

        Returns:
            EnhancedRLModelConfig实例

        """
        # 提取模型配置
        models_config = _json_dict(config_dict.get("models"))
        default_model_type = _str_value(models_config.get("default_model_type"), "PPO")
        model_config = _json_dict(models_config.get(default_model_type))

        # 创建配置实例
        enhanced_config = cls(
            algorithm=RLAlgorithmType(default_model_type.lower()),
            policy=_str_value(model_config.get("policy"), "MlpPolicy"),
            learning_rate=_float_value(model_config.get("learning_rate"), 3e-4),
            batch_size=_int_value(model_config.get("batch_size"), 64),
            total_timesteps=_int_value(config_dict.get("total_timesteps"), 100000),
            policy_kwargs=_json_dict(model_config.get("policy_kwargs")),
            verbose=_int_value(model_config.get("verbose"), 1),
            train_params=_json_dict(config_dict.get("train_params")),
            env_config=_json_dict(config_dict.get("env_config")),
            data_config=_json_dict(config_dict.get("data_config")),
        )

        return enhanced_config

    def to_stable_baselines3_kwargs(self) -> JsonDict:
        """转换为stable_baselines3模型初始化参数

        Returns:
            适用于stable_baselines3模型的参数字典

        """
        kwargs = {
            "policy": self.policy,
            "learning_rate": self.learning_rate,
            "batch_size": self.batch_size,
            "verbose": self.verbose,
            "device": self.device,
            "seed": self.seed,
        }

        # 添加算法特定参数
        if self.algorithm in [RLAlgorithmType.PPO, RLAlgorithmType.A2C]:
            kwargs.update(
                {
                    "n_steps": self.n_steps,
                    "n_epochs": self.n_epochs,
                }
            )

        # 添加policy_kwargs
        if self.policy_kwargs:
            kwargs["policy_kwargs"] = self.policy_kwargs.copy()

        # 添加其他算法参数
        kwargs.update(self.algorithm_kwargs)

        return kwargs


@dataclass
class RLTrainingConfig:
    """RL训练配置契约

    定义RL模型训练过程的标准化配置参数。
    包含训练步数、评估频率、保存策略等。

    Attributes:
        total_timesteps: 总训练步数
        eval_freq: 评估频率
        n_eval_episodes: 评估轮数
        save_freq: 模型保存频率
        log_interval: 日志记录间隔
        early_stopping: 是否启用早停
        patience: 早停耐心值
        min_improvement: 最小改进阈值
        checkpoint_dir: 检查点保存目录
        tensorboard_log: TensorBoard日志目录

    """

    # 训练配置
    total_timesteps: int = 100000
    eval_freq: int = 10000
    n_eval_episodes: int = 10

    # 保存配置
    save_freq: int = 50000
    log_interval: int = 1000

    # 早停配置
    early_stopping: bool = False
    patience: int = 10
    min_improvement: float = 0.01

    # 路径配置
    checkpoint_dir: str = "./checkpoints"
    tensorboard_log: str | None = None

    def __post_init__(self) -> None:
        """后初始化验证"""
        # 验证训练步数
        if self.total_timesteps <= 0:
            raise ValueError("total_timesteps must be positive")

        # 验证评估频率
        if self.eval_freq <= 0:
            raise ValueError("eval_freq must be positive")

        # 验证评估轮数
        if self.n_eval_episodes <= 0:
            raise ValueError("n_eval_episodes must be positive")

        # 验证早停参数
        if self.early_stopping:
            if self.patience <= 0:
                raise ValueError("patience must be positive when early_stopping is enabled")
            if self.min_improvement <= 0:
                raise ValueError("min_improvement must be positive when early_stopping is enabled")
