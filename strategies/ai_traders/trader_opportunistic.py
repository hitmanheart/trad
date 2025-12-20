import logging
import os
from typing import Any

import numpy as np
import pandas as pd
from stable_baselines3 import PPO, SAC
from stable_baselines3.common.evaluation import evaluate_policy

from strategies.ai_traders.ai_base_trader import BaseEnvTrader
from strategies.ai_traders.trader_stable import TradingEnv

logger = logging.getLogger(__name__)


class OpportunisticTrader(BaseEnvTrader):
    """机会型交易员，专注于高盈亏比和高确定性的交易机会。
    继承自 BaseEnvTrader，利用其标准化的工作流程。
    """

    def __init__(self, config: dict[str, Any], **kwargs):
        """初始化机会型交易员。

        Args:
            config (Dict[str, Any]): 交易员配置字典，包含trader_id、version等参数

        """
        super().__init__(config=config)
        self.model = None
        self.is_trained = False
        self._data_loader = kwargs.get("data_loader")

        # 从kwargs中提取并设置属性，以满足测试期望
        self.ticker = kwargs.get("ticker")
        self.market_index = kwargs.get("market_index")
        self.sector_index = kwargs.get("sector_index")
        self.use_ensemble = kwargs.get("use_ensemble")
        self.models = {}  # 测试用例期望存在此属性

        # 集成新训练引擎
        self.training_engine = None
        try:
            from strategies.ai_traders.role_training_engines import OpportunisticTrainingEngine

            # 构建训练配置
            training_config = self._build_training_config_from_legacy(config)
            self.training_engine = OpportunisticTrainingEngine(config=training_config)

            # 注入 RL 环境工厂：训练引擎仅依赖 callable（不跨层依赖实现层）
            def _rl_env_factory(env_config):
                env_params = {}
                custom_params = getattr(env_config, "custom_params", None)
                if isinstance(custom_params, dict):
                    env_params = custom_params.get("environment", {}) or {}

                window_size = int(env_params.get("window_size", getattr(env_config, "lookback_window", 30)))
                initial_balance = float(env_params.get("initial_balance", getattr(env_config, "initial_capital", 100000)))

                trader_id = self.trader_id
                if isinstance(custom_params, dict):
                    trader_id = custom_params.get("trader_id", self.trader_id)

                enable_fundamental = bool(env_params.get("enable_fundamental", False))

                return TradingEnv(
                    data=getattr(env_config, "market_data"),
                    window_size=window_size,
                    initial_balance=initial_balance,
                    trader_id=trader_id,
                    enable_fundamental=enable_fundamental,
                )

            self.training_engine.set_rl_environment_factory(_rl_env_factory)
            logger.info(f"成功集成OpportunisticTrainingEngine到交易员 {self.trader_id}")
        except ImportError as e:
            logger.warning(f"无法导入OpportunisticTrainingEngine，将使用传统训练方式: {e}")
        except Exception as e:
            logger.error(f"初始化OpportunisticTrainingEngine失败: {e}")

    @property
    def data_loader(self):
        if self._data_loader is None:
            raise ValueError(
                "OpportunisticTrader.data_loader is not injected; pass `data_loader=` when constructing the trader."
            )
        return self._data_loader

    def prepare_data(self, **kwargs) -> pd.DataFrame:
        """准备训练数据，支持多种股票的数据获取。

        Args:
            **kwargs: 包含股票代码、开始日期、结束日期等参数

        Returns:
            pd.DataFrame: 合并后的多股票数据

        """
        stock_code = kwargs.get("stock_code")
        start_date = kwargs.get("start_date")
        end_date = kwargs.get("end_date")

        if not all([stock_code, start_date, end_date]):
            raise ValueError("必须提供 stock_code, start_date, end_date 参数")

        logger.info(f"为股票 {stock_code} 准备数据，时间范围: {start_date} "
                    f"到 {end_date}")

        df = self.data_loader.load_stock_data(
            symbol=stock_code,
            start_date=start_date,
            end_date=end_date,
        )

        if df.empty:
            logger.error(f"无法获取股票 {stock_code} 的数据")
            raise ValueError(f"无法获取股票数据: {stock_code}")

        # 重命名列以包含股票代码
        df = df.rename(
            columns={
                "high": f"{stock_code}_high",
                "low": f"{stock_code}_low",
                "close": f"{stock_code}_close",
                "volume": f"{stock_code}_volume",
            },
        )

        self.data = df
        logger.info(f"数据准备完成，共 {len(self.data)} 条记录")
        return self.data

    def create_environment(self, data: pd.DataFrame, **kwargs) -> TradingEnv:
        """根据数据创建并返回一个交易环境。

        Args:
            data (pd.DataFrame): 包含市场数据的DataFrame。
            **kwargs: 其他参数

        Returns:
            TradingEnv: 配置好的交易环境实例。

        """
        self.data = data
        trading_scope = self.config.get("trading_scope", {}) or {}
        series_codes = trading_scope.get("series_codes") or trading_scope.get("symbols")

        # 兼容：
        # - 旧格式可能提供带前缀列（如 000001_open）；此时做严格校验；
        # - 新/测试数据可能是标准 OHLCV 列（open/high/low/close/volume）；此时不强制 series_codes。
        if series_codes and any(f"{code}_close" in data.columns for code in series_codes):
            required_cols = []
            for code in series_codes:
                required_cols.extend(
                    [
                        f"{code}_open",
                        f"{code}_high",
                        f"{code}_low",
                        f"{code}_close",
                        f"{code}_volume",
                    ],
                )

            missing_cols = [col for col in required_cols if col not in data.columns]
            if missing_cols:
                logger.error(f"数据中缺少以下必要的列: {missing_cols}")
                raise ValueError("无法创建环境，因为缺少必要的数据列。")

        env_config = self.config.get("environment", {}).get("params", {})

        # 获取基本面分析配置
        enable_fundamental = self.config.get("enable_fundamental", True)
        # OpportunisticTrader启用基本面分析
        fundamental_weight = self.config.get("fundamental_weight", 0.2)
        # OpportunisticTrader权重调整为0.2

        # 获取估值偏差分析配置
        enable_valuation_deviation = self.config.get("enable_valuation_deviation", True)
        # 启用估值偏差分析

        # 构建TradingEnv支持的参数
        env_params = {
            "window_size": env_config.get("window_size", 30),
            "initial_balance": env_config.get("initial_balance", 100000),
            "trader_id": self.config.get("trader_id", "opportunistic_trader"),
        }

        # 添加基本面分析支持到环境参数
        if enable_fundamental and hasattr(self, "fundamental_analyzer"):
            env_params.update({
                "enable_fundamental": enable_fundamental,
                "fundamental_analyzer": self.fundamental_analyzer,
                "fundamental_weight": fundamental_weight,
                "enable_valuation_deviation": enable_valuation_deviation,
            })

        return TradingEnv(data=data, **env_params)

    def train_model(self, data: pd.DataFrame, **kwargs) -> PPO | SAC | None:
        """训练交易模型。

        Args:
            data (pd.DataFrame): 训练数据
            **kwargs: 其他参数

        Returns:
            Union[PPO, SAC, None]: 训练好的强化学习模型，如果训练失败则返回None

        """
        self.data = data
        self.train(data, **kwargs)
        return self.model

    def _build_training_config_from_legacy(self, config: dict[str, Any]):
        """从传统配置构建新的TrainingConfig

        Args:
            config: 传统配置字典

        Returns:
            TrainingConfig: 新的统一训练配置

        """
        from strategies.ai_traders.unified_training_engine import (
            ModelType,
            TrainingConfig,
            TrainingMode,
        )

        # 提取模型配置
        model_config = config.get("model", {})
        algorithm = model_config.get("algorithm", "PPO").upper()

        # 确定训练模式和模型类型
        if algorithm in ["PPO", "SAC", "A2C", "DQN"]:
            mode = TrainingMode.REINFORCEMENT_LEARNING
            model_type = ModelType.STABLE_BASELINES
        else:
            mode = TrainingMode.SUPERVISED_LEARNING
            model_type = ModelType.PYTORCH

        # 提取训练参数
        train_params = model_config.get("train_params", {})
        ppo_params = train_params.get("ppo", {})

        # 构建训练配置
        training_config = TrainingConfig(
            mode=mode,
            model_type=model_type,
            epochs=model_config.get("total_timesteps", 25000) // 1000,  # 转换为epochs
            batch_size=ppo_params.get("batch_size", 64),
            learning_rate=ppo_params.get("learning_rate", 0.0003),
            validation_split=0.2,
            early_stopping_patience=10,
            save_best_model=True,
            device="cpu",
            random_seed=42,
            custom_params={
                "algorithm": algorithm,
                "total_timesteps": model_config.get("total_timesteps", 25000),
                "train_params": train_params,
                "environment": config.get("environment", {}),
                "trading_scope": config.get("trading_scope", {}),
                "trader_id": config.get("trader_id", self.trader_id),
            },
        )

        return training_config

    def train(self, data: pd.DataFrame, force_retrain: bool = False):
        """训练交易模型。使用新训练引擎，但保持原有接口。

        Args:
            data (pd.DataFrame): 用于训练的行情数据。
            force_retrain (bool): 是否强制重新训练，即使已有训练好的模型。

        """
        if self.is_trained and not force_retrain:
            logger.info(f"交易员 {self.trader_id} 已有训练好的模型，将跳过训练。")
            return

        logger.info(f"开始为交易员 {self.trader_id} 训练模型...")

        # 优先使用新训练引擎
        if self.training_engine is not None:
            try:
                # 使用新训练引擎进行训练
                training_config = self._build_training_config_from_legacy(self.config)

                # 执行训练（训练引擎内部会按模式准备数据）
                result = self.training_engine.train(
                    raw_data=data,
                    custom_params=training_config.custom_params,
                )

                if result.success:
                    # 更新内部状态
                    self.model = result.model
                    self.is_trained = True
                    logger.info(f"交易员 {self.trader_id} 使用新训练引擎训练完成。")

                    # 保存训练结果
                    algorithm = training_config.custom_params.get("algorithm", "PPO")
                    timesteps = training_config.custom_params.get("total_timesteps", 25000)
                    self.auto_save_after_training({
                        "algorithm": algorithm,
                        "total_timesteps": timesteps,
                        "training_metrics": result.metrics,
                    })
                    return
                error_msg = result.error_message
                logger.warning(f"新训练引擎训练失败: {error_msg}，回退到传统训练方式")
            except Exception as e:
                logger.warning(f"新训练引擎执行失败: {e}，回退到传统训练方式")

        # 回退到传统训练方式
        self._legacy_train(data, force_retrain)

    def _legacy_train(self, data: pd.DataFrame, force_retrain: bool = False):
        """传统训练方式（保持向后兼容）

        Args:
            data (pd.DataFrame): 用于训练的行情数据。
            force_retrain (bool): 是否强制重新训练，即使已有训练好的模型。

        """
        self.env = self.create_environment(data)

        model_config = self.config.get("model", {})
        algorithm = model_config.get("algorithm", "PPO")
        total_timesteps = model_config.get("total_timesteps", 25000)
        train_params = model_config.get("train_params", {})

        if algorithm == "PPO":
            self.model = PPO("MlpPolicy", self.env, verbose=0, **train_params.get("ppo", {}))
        elif algorithm == "SAC":
            self.model = SAC("MlpPolicy", self.env, verbose=0, **train_params.get("sac", {}))
        else:
            raise ValueError(f"不支持的算法: {algorithm}")

        self.model.learn(total_timesteps=total_timesteps)
        self.is_trained = True
        logger.info(f"交易员 {self.trader_id} 传统训练方式完成。")
        # 使用BaseEnvTrader的统一持久化接口自动保存
        self.auto_save_after_training({"algorithm": algorithm, "total_timesteps": total_timesteps})

    def predict(self, data: pd.DataFrame) -> np.ndarray:
        """使用训练好的模型进行预测。

        Args:
            data (pd.DataFrame): 用于预测的最新市场数据。

        Returns:
            np.ndarray: 模型预测的动作。

        """
        if not self.is_trained or self.model is None:
            raise RuntimeError("模型尚未训练或加载，无法进行预测。")

        # Note: The environment for prediction should be consistent with training
        pred_env = self.create_environment(data)
        obs, _ = pred_env.reset()
        action, _ = self.model.predict(obs, deterministic=True)
        return action

    def generate_trading_signals(self, data: pd.DataFrame) -> dict:
        """生成交易信号。

        Args:
            data (pd.DataFrame): 最新的市场数据。

        Returns:
            dict: 包含交易信号的字典。

        """
        if not self.is_trained:
            try:
                self.load_model()
            except Exception as e:
                logger.info(f"未找到预训练模型，将开始新的训练: {e}")
                # 准备数据并训练
                prepared_data = self.prepare_data(data=data)
                self.train_model(prepared_data)

        if not self.model:
            logger.error("模型未能成功加载或训练，无法生成信号。")
            return {}

        # 创建环境并获取观察
        try:
            env = self.create_environment(data)
            obs = env.reset()

            # 使用模型预测
            actions, _ = self.predict(obs)
            signals = self._actions_to_signals(actions)
            return signals
        except Exception as e:
            logger.error(f"生成交易信号时出错: {e}")
            return {}

    def _actions_to_signals(self, actions: np.ndarray) -> dict:
        """将模型输出的动作转换为标准化的交易信号。
        """
        signals = {}
        series_codes = self.config.get("trading_scope", {}).get("series_codes", [])

        # This logic assumes a simplified action space.
        # You might need to adjust this based on your TradingEnv's action space definition.
        for i, stock_code in enumerate(series_codes):
            action = actions[i] if isinstance(actions, np.ndarray) and actions.ndim > 0 else actions
            target_position = 0.0
            if action == 1:  # Buy signal
                target_position = 1.0
            elif action == 2:  # Sell signal
                target_position = -1.0

            if target_position != 0.0:
                signals[stock_code] = {"target_position": target_position}

        return signals

    def _get_model_path(self) -> str:
        """获取模型的保存路径。"""
        model_dir = self.config.get("model", {}).get("model_dir", "models/opportunistic")
        return os.path.join(model_dir, f"{self.trader_id}_{self.version}.zip")

    # 注意：save_model 方法已迁移到 BaseEnvTrader
    # 使用统一的持久化接口：self.save_model(model_id, metadata)

    # 注意：load_model 方法已迁移到 BaseEnvTrader
    # 使用统一的持久化接口：self.load_model(model_id, model_cls)
    # 如需特定算法的模型类，可通过model_cls参数传入

    def evaluate(self, data: pd.DataFrame, n_eval_episodes: int = 10):
        """评估模型的性能。
        """
        if not self.is_trained:
            # 尝试加载默认模型ID的模型
            if not self.load_model():
                logger.error("没有可用的模型，无法执行评估。")
                return

        eval_env = self.create_environment(data)
        mean_reward, std_reward = evaluate_policy(self.model, eval_env,
                                                   n_eval_episodes=n_eval_episodes)

        logger.info(f"评估结果 ({n_eval_episodes} 回合):")
        logger.info(f"  - 平均奖励: {mean_reward:.2f} +/- {std_reward:.2f}")

        # self.analyze_performance(eval_env) # analyze_performance is not defined in BaseEnvTrader


if __name__ == "__main__":
    # 为了简化演示，这里创建一些虚拟数据
    # 在实际应用中，您需要从您的数据源加载真实数据
    num_days = 252
    series_codes = ["stock_A", "stock_B"]
    data = pd.DataFrame()
    for code in series_codes:
        opens = 100 + np.random.randn(num_days).cumsum()
        data[f"{code}_open"] = opens
        data[f"{code}_high"] = data[f"{code}_open"] + np.random.rand(num_days) * 5
        data[f"{code}_low"] = data[f"{code}_open"] - np.random.rand(num_days) * 5
        data[f"{code}_close"] = data[f"{code}_open"] + (np.random.rand(num_days) - 0.5) * 10
        data[f"{code}_volume"] = np.random.randint(10000, 50000, size=num_days)
    data.index = pd.to_datetime(pd.date_range(start="2022-01-01", periods=num_days))

    # 创建示例配置
    config = {
        "trader_id": "opportunistic_001",
        "version": "1.0",
        "environment": {
            "params": {"initial_balance": 100000, "commission": 0.001, "slippage": 0.001},
        },
        "trading_scope": {"series_codes": series_codes},
        "model": {
            "algorithm": "PPO",
            "total_timesteps": 25000,
            "model_dir": "models/opportunistic",
            "train_params": {
                "ppo": {
                    "n_steps": 2048,
                    "batch_size": 64,
                    "n_epochs": 10,
                    "gamma": 0.99,
                    "gae_lambda": 0.95,
                    "clip_range": 0.2,
                    "ent_coef": 0.01,
                },
            },
        },
        "pnl_analysis": {"risk_free_rate": 0.02},
    }

    # 1. 初始化交易员
    trader = OpportunisticTrader(config=config)

    # 2. 准备训练数据（这里使用全部数据）
    # In a real scenario, you might prepare data differently
    train_data = data.copy()

    # 3. 训练模型
    trader.train(data=train_data)

    # 4. 准备预测数据（例如，最后 60 天的数据）
    predict_data = data.tail(60).copy()

    # 5. 生成交易信号
    trading_signals = trader.generate_trading_signals(data=predict_data)
    logger.info(f"生成的交易信号: {trading_signals}")

    # 6. 评估模型性能
    # 在一个单独的数据集上进行评估会更稳健
    trader.evaluate(data=predict_data, n_eval_episodes=5)

    # 7. 演示加载模型
    logger.info("--- 演示加载已保存的模型 ---")
    loaded_trader = OpportunisticTrader(config=config)
    # 加载模型，而不是重新训练
    loaded_signals = loaded_trader.generate_trading_signals(data=predict_data)
    logger.info(f"从加载的模型生成的交易信号: {loaded_signals}")

    # 比较两次信号是否一致
    if trading_signals == loaded_signals:
        logger.info("原始模型和加载后的模型生成了相同的信号，验证通过！")
    else:
        logger.error("警告：原始模型和加载后的模型生成的信号不一致！")
