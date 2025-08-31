import json
import os

from datetime import datetime
from typing import Any, Dict, Union

import numpy as np
import pandas as pd

from stable_baselines3 import PPO, SAC
from stable_baselines3.common.evaluation import evaluate_policy

from core.governance.version_control import get_git_commit_hash
from core.logging.log_config import get_logger
from strategies.ai_traders.base_trader import BaseEnvTrader
from trad_data.loader.data_loader import DataLoader

from .trader_stable import TradingEnv

logger = get_logger(__name__)


class OpportunisticTrader(BaseEnvTrader):
    """
    机会型交易员，专注于高盈亏比和高确定性的交易机会。
    继承自 BaseEnvTrader，利用其标准化的工作流程。
    """

    def __init__(self, config: Dict[str, Any], **kwargs):
        """
        初始化机会型交易员。

        Args:
            config (Dict[str, Any]): 交易员配置字典，包含trader_id、version等参数
        """
        super().__init__(config=config)
        self.model = None
        self.is_trained = False
        self._data_loader = None

        # 从kwargs中提取并设置属性，以满足测试期望
        self.ticker = kwargs.get("ticker")
        self.market_index = kwargs.get("market_index")
        self.sector_index = kwargs.get("sector_index")
        self.use_ensemble = kwargs.get("use_ensemble")
        self.models = {}  # 测试用例期望存在此属性

        logger.info(f"机会型交易员 {self.trader_id} (版本: {self.version}) 已初始化。")

    @property
    def data_loader(self):
        if self._data_loader is None:
            # Lazy initialization of DataLoader
            self._data_loader = DataLoader()
        return self._data_loader

    def prepare_data(self, **kwargs) -> pd.DataFrame:
        """
        准备训练数据，支持多种股票的数据获取。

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

        logger.info(f"为股票 {stock_code} 准备数据，时间范围: {start_date} 到 {end_date}")

        # 从数据加载器获取数据
        df = self.data_loader.get_stock_data(stock_code, start_date, end_date, "qfq")

        if df.empty:
            logger.error(f"无法获取股票 {stock_code} 的数据")
            raise ValueError(f"无法获取股票数据: {stock_code}")

        # 重命名列以包含股票代码
        df = df.rename(
            columns={
                "open": f"{stock_code}_open",
                "high": f"{stock_code}_high",
                "low": f"{stock_code}_low",
                "close": f"{stock_code}_close",
                "volume": f"{stock_code}_volume",
            }
        )

        self.data = df
        logger.info(f"数据准备完成，共 {len(self.data)} 条记录")
        return self.data

    def create_environment(self, data: pd.DataFrame, **kwargs) -> TradingEnv:
        """
        根据数据创建并返回一个交易环境。

        Args:
            data (pd.DataFrame): 包含市场数据的DataFrame。
            **kwargs: 其他参数

        Returns:
            TradingEnv: 配置好的交易环境实例。
        """
        self.data = data
        env_config = self.config.get("environment", {})
        window_size = env_config.get("window_size", 60)

        # 从配置中获取交易范围
        scope_config = self.config.get("trading_scope", {})
        series_codes = scope_config.get("series_codes", [])

        if not series_codes:
            raise ValueError("配置文件中未定义 'series_codes'。")

        # 检查数据中是否存在所有需要的列
        required_cols = []
        for code in series_codes:
            required_cols.extend([f"{code}_open", f"{code}_high", f"{code}_low", f"{code}_close", f"{code}_volume"])

        missing_cols = [col for col in required_cols if col not in data.columns]
        if missing_cols:
            logger.error(f"数据中缺少以下必要的列: {missing_cols}")
            raise ValueError("无法创建环境，因为缺少必要的数据列。")

        return TradingEnv(data=data, window_size=window_size, series_codes=series_codes, **env_config.get("params", {}))

    def train_model(self, data: pd.DataFrame, **kwargs) -> Union[PPO, SAC, None]:
        """
        训练交易模型。

        Args:
            data (pd.DataFrame): 训练数据
            **kwargs: 其他参数

        Returns:
            Union[PPO, SAC, None]: 训练好的强化学习模型，如果训练失败则返回None
        """
        self.data = data
        self.train(data, **kwargs)
        return self.model

    def train(self, data: pd.DataFrame, force_retrain: bool = False):
        """
        训练交易模型。

        Args:
            data (pd.DataFrame): 用于训练的行情数据。
            force_retrain (bool): 是否强制重新训练，即使已有训练好的模型。
        """
        if self.is_trained and not force_retrain:
            logger.info(f"交易员 {self.trader_id} 已有训练好的模型，将跳过训练。")
            return

        logger.info(f"开始为交易员 {self.trader_id} 训练模型...")
        self.env = self._create_environment(data)

        model_config = self.config.get("model", {})
        algorithm = model_config.get("algorithm", "PPO").upper()
        train_params = model_config.get("train_params", {})

        if algorithm == "PPO":
            self.model = PPO("MlpPolicy", self.env, verbose=0, **train_params.get("ppo", {}))
        elif algorithm == "SAC":
            self.model = SAC("MlpPolicy", self.env, verbose=0, **train_params.get("sac", {}))
        else:
            raise ValueError(f"不支持的算法: {algorithm}")

        total_timesteps = model_config.get("total_timesteps", 20000)
        self.model.learn(total_timesteps=total_timesteps)

        self.is_trained = True
        logger.info(f"交易员 {self.trader_id} 模型训练完成。")
        self.save_model()

    def predict(self, data: pd.DataFrame) -> np.ndarray:
        """
        使用训练好的模型进行预测。

        Args:
            data (pd.DataFrame): 用于预测的最新市场数据。

        Returns:
            np.ndarray: 模型预测的动作。
        """
        if not self.is_trained or self.model is None:
            raise RuntimeError("模型尚未训练或加载，无法进行预测。")

        predict_env = self._create_environment(data)
        obs, _ = predict_env.reset()

        action, _ = self.model.predict(obs, deterministic=True)
        return action

    def generate_trading_signals(self, data: pd.DataFrame) -> dict:
        """
        生成交易信号。

        Args:
            data (pd.DataFrame): 最新的市场数据。

        Returns:
            dict: 包含交易信号的字典。
        """
        if not self.is_trained:
            try:
                self.load_model(data)
            except FileNotFoundError:
                logger.info("未找到预训练模型，将开始新的训练...")
                self.train(data)

        if not self.model:
            logger.error("模型未能成功加载或训练，无法生成信号。")
            return {}

        actions = self.predict(data)
        signals = self._actions_to_signals(actions)

        return signals

    def _actions_to_signals(self, actions: np.ndarray) -> dict:
        """
        将模型输出的动作转换为标准化的交易信号。
        """
        signals = {}
        series_codes = self.config["trading_scope"]["series_codes"]

        for i, action in enumerate(actions):
            stock_code = series_codes[i]
            target_position = 0.0

            if action == 1:
                target_position = 1.0
            elif action == 2:
                target_position = -1.0

            if target_position != 0.0:
                signals[stock_code] = {"target_position": target_position}

        return signals

    def _get_model_path(self) -> str:
        """获取模型的保存路径。"""
        model_dir = self.config.get("model", {}).get("model_dir", "models/opportunistic")
        os.makedirs(model_dir, exist_ok=True)
        return os.path.join(model_dir, f"{self.trader_id}_{self.version}.zip")

    def save_model(self):
        """保存训练好的模型。"""
        if self.model is None:
            logger.error("没有模型可供保存。")
            return

        model_path = self._get_model_path()
        self.model.save(model_path)

        metadata = {
            "trader_id": self.trader_id,
            "version": self.version,
            "saved_at": datetime.now().isoformat(),
            "git_commit_hash": get_git_commit_hash(),
            "config": self.config,
        }
        meta_path = model_path.replace(".zip", "_meta.json")
        with open(meta_path, "w") as f:
            json.dump(metadata, f, indent=4)

        logger.info(f"模型已保存至: {model_path}")
        logger.info(f"模型元数据已保存至: {meta_path}")

    def load_model(self, data: pd.DataFrame):
        """
        加载预训练模型。
        """
        model_path = self._get_model_path()
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"模型文件不存在: {model_path}")

        logger.info(f"从 {model_path} 加载模型...")
        algorithm = self.config.get("model", {}).get("algorithm", "PPO").upper()

        temp_env = self._create_environment(data)

        if algorithm == "PPO":
            self.model = PPO.load(model_path, env=temp_env)
        elif algorithm == "SAC":
            self.model = SAC.load(model_path, env=temp_env)
        else:
            raise ValueError(f"不支持的算法: {algorithm}")

        self.is_trained = True
        logger.info("模型加载成功。")

    def evaluate(self, data: pd.DataFrame, n_eval_episodes: int = 10):
        """
        评估模型的性能。
        """
        if not self.is_trained:
            try:
                self.load_model(data)
            except FileNotFoundError:
                logger.error("没有可用的模型，无法执行评估。")
                return

        eval_env = self._create_environment(data)
        mean_reward, std_reward = evaluate_policy(self.model, eval_env, n_eval_episodes=n_eval_episodes)

        logger.info(f"评估结果 ({n_eval_episodes} 回合):")
        logger.info(f"  - 平均奖励: {mean_reward:.2f} +/- {std_reward:.2f}")

        self.analyze_performance(eval_env)


if __name__ == "__main__":
    # 为了简化演示，这里创建一些虚拟数据
    # 在实际应用中，您需要从您的数据源加载真实数据
    num_days = 500
    series_codes = ["stock1", "stock2"]
    data = pd.DataFrame()
    for code in series_codes:
        data[f"{code}_open"] = np.random.rand(num_days) * 100 + 10
        data[f"{code}_high"] = data[f"{code}_open"] + np.random.rand(num_days) * 5
        data[f"{code}_low"] = data[f"{code}_open"] - np.random.rand(num_days) * 5
        data[f"{code}_close"] = data[f"{code}_open"] + (np.random.rand(num_days) - 0.5) * 10
        data[f"{code}_volume"] = np.random.randint(10000, 50000, size=num_days)
    data.index = pd.to_datetime(pd.date_range(start="2022-01-01", periods=num_days))

    # 创建一个示例配置文件路径
    config_dir = "configs/traders"
    os.makedirs(config_dir, exist_ok=True)
    config_path = os.path.join(config_dir, "opportunistic_trader_config.json")

    # 创建示例配置
    config_data = {
        "trader_id": "opportunistic_001",
        "version": "1.0",
        "environment": {
            "window_size": 30,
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
                }
            },
        },
        "pnl_analysis": {"risk_free_rate": 0.02},
    }

    with open(config_path, "w") as f:
        json.dump(config_data, f, indent=4)

    # 1. 初始化交易员
    trader = OpportunisticTrader(
        trader_id=config_data["trader_id"], version=config_data["version"], config_path=config_path
    )

    # 2. 准备训练数据（这里使用全部数据）
    train_data = data

    # 3. 训练模型
    trader.train(train_data)

    # 4. 准备预测数据（例如，最后 60 天的数据）
    predict_data = data.tail(60)

    # 5. 生成交易信号
    trading_signals = trader.generate_trading_signals(predict_data)
    logger.info(f"生成的交易信号: \n{json.dumps(trading_signals, indent=4)}")

    # 6. 评估模型性能
    # 在一个单独的数据集上进行评估会更稳健
    eval_data = data.tail(200)  # 使用最后200天作为评估
    trader.evaluate(eval_data, n_eval_episodes=5)

    # 7. 演示加载模型
    logger.info("--- 演示加载已保存的模型 ---")
    new_trader = OpportunisticTrader(
        trader_id=config_data["trader_id"], version=config_data["version"], config_path=config_path
    )
    # 加载模型，而不是重新训练
    new_trader.load_model(predict_data)
    loaded_signals = new_trader.generate_trading_signals(predict_data)
    logger.info(f"加载模型后生成的交易信号: \n{json.dumps(loaded_signals, indent=4)}")

    # 比较两次信号是否一致
    if trading_signals == loaded_signals:
        logger.info("原始模型和加载后的模型生成了相同的信号，验证通过！")
    else:
        logger.error("警告：原始模型和加载后的模型生成的信号不一致！")
