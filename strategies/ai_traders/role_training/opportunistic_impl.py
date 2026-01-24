"""
文件路径：strategies/ai_traders/role_training/opportunistic_impl.py
文件名：opportunistic_impl.py
主要职责：机会主义训练引擎的重方法实现抽取（降低单文件体积/复杂度；不改变业务语义）。
"""

import logging
import time
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
import torch
from torch import nn, optim

from indicators import (
    DataPreprocessing,
    FeatureEngineering,
    TechnicalIndicators,
    safe_divide,
)

from ..unified_training_engine import TrainingConfig, TrainingResult

logger = logging.getLogger("strategies.ai_traders.role_training_engines")


def _opportunistic_feature_engineering(self, data: pd.DataFrame) -> pd.DataFrame:
    """机会主义特征工程

    使用共享工具函数创建短期机会相关特征：
    1. 高频波动率指标
    2. 均值回归信号
    3. 异常检测特征
    4. 微观结构指标
    """
    logger.info("开始机会主义特征工程")

    # 确保数据副本，避免修改原始数据
    data = data.copy()

    # 1. 高频波动率特征 - 使用共享工具函数
    if "close" in data.columns:
        # 多时间框架波动率
        volatility_features = TechnicalIndicators.calculate_volatility(
            data["close"],
            windows=[5, 10, 20],
            method="std",
        )
        for vol_col, vol_series in volatility_features.items():
            data[vol_col] = vol_series

        # 实现波动率
        data["realized_volatility"] = TechnicalIndicators.calculate_realized_volatility(
            data["close"],
            window=20,
        )

    # 2. 均值回归指标 - 使用共享工具函数
    if "close" in data.columns:
        # 布林带
        upper_band, middle_band, lower_band = TechnicalIndicators.calculate_bollinger_bands(
            data["close"],
            period=20,
            std_dev=2,
        )
        data["bb_upper"] = upper_band
        data["bb_middle"] = middle_band
        data["bb_lower"] = lower_band
        data["bb_position"] = safe_divide(data["close"] - lower_band, upper_band - lower_band)
        data["bb_squeeze"] = safe_divide(upper_band - lower_band, middle_band)

        # RSI均值回归
        data["rsi"] = TechnicalIndicators.calculate_rsi(data["close"], period=14)
        data["rsi_oversold"] = (data["rsi"] < 30).astype(int)
        data["rsi_overbought"] = (data["rsi"] > 70).astype(int)

    # 3. 异常检测特征 - 使用共享工具函数
    if "close" in data.columns:
        # 价格异常
        data["price_anomaly"] = FeatureEngineering.detect_anomalies(
            data["close"],
            method="zscore",
            threshold=2.5,
            window=20,
        )

        # 成交量异常
        if "volume" in data.columns:
            data["volume_anomaly"] = FeatureEngineering.detect_anomalies(
                data["volume"],
                method="zscore",
                threshold=2.0,
                window=20,
            )

    # 4. 短期动量和反转信号 - 使用共享工具函数
    if "close" in data.columns:
        # 短期ROC
        roc_features = TechnicalIndicators.calculate_roc(data["close"], periods=[1, 2, 3, 5])
        for roc_col, roc_series in roc_features.items():
            data[roc_col] = roc_series

        # 威廉指标
        if "high" in data.columns and "low" in data.columns:
            data["williams_r"] = TechnicalIndicators.calculate_williams_r(
                data["high"],
                data["low"],
                data["close"],
                period=14,
            )

    # 5. 微观结构特征 - 使用共享工具函数
    if "high" in data.columns and "low" in data.columns and "close" in data.columns:
        # 真实波动幅度
        data["true_range"] = TechnicalIndicators.calculate_true_range(
            data["high"],
            data["low"],
            data["close"],
        )

        # ATR
        data["atr"] = TechnicalIndicators.calculate_atr(
            data["high"],
            data["low"],
            data["close"],
            period=14,
        )

        # 价格效率
        data["price_efficiency"] = safe_divide(
            abs(data["close"] - data["close"].shift(10)),
            data["true_range"].rolling(10).sum(),
        )

    # 6. 数据预处理 - 使用共享工具函数
    data = DataPreprocessing.handle_missing_values(data, method="forward_fill")
    # 强化学习训练对 NaN/inf 极其敏感：这里做一次最终清洗，避免数值不稳定。
    data = data.replace([np.inf, -np.inf], np.nan).fillna(0.0)

    logger.info(f"机会主义特征工程完成，特征维度: {data.shape[1]}")
    return data



def _execute_rl_training(self, config: TrainingConfig, **kwargs) -> TrainingResult:
    """执行强化学习训练 - 机会主义真实实现

    Args:
        config: 统一训练配置
        **kwargs: 额外参数，包括训练数据等

    Returns:
        TrainingResult: 训练结果

    """
    logger.info("开始机会主义强化学习训练（真实实现）")
    start_time = time.time()

    try:
        # 1. 参数提取和验证
        rl_params = self._extract_rl_params(config)
        training_data = kwargs.get("data")

        if training_data is None:
            raise ValueError("强化学习训练需要提供训练数据")

        # 2. 检查 stable-baselines3 依赖
        try:
            from stable_baselines3 import PPO, SAC
            from stable_baselines3.common.evaluation import evaluate_policy

            HAS_SB3_SUPPORT = True
        except ImportError:
            # Hard constraint: do not fabricate training success or metrics.
            # If SB3 is unavailable, fail-fast so the missing dependency is visible.
            raise NotImplementedError(
                "opportunistic RL training requires stable_baselines3; "
                "mock/simulated training is not allowed."
            ) from None

        # 3. 创建或获取环境
        # 兼容：上层可能同时以 positional 方式传入 training_data，且 kwargs 中也包含 data。
        # 这里移除 kwargs['data']，避免对 _create_rl_environment 重复传参。
        kwargs_for_env = dict(kwargs)
        kwargs_for_env.pop("data", None)
        env = kwargs.get("env") or self._create_rl_environment(training_data, **kwargs_for_env)
        if env is None:
            raise ValueError("无法创建强化学习环境")

        # 4. 选择算法并创建模型
        # TrainingConfig 本身不强制包含 algorithm 字段，算法通常来自 custom_params。
        algorithm = rl_params.get("algorithm") or config.custom_params.get("algorithm") or "PPO"
        if algorithm.upper() == "PPO":
            model = PPO(
                policy="MlpPolicy",
                env=env,
                learning_rate=rl_params.get("learning_rate", config.learning_rate),
                n_steps=rl_params.get("n_steps", 2048),
                batch_size=rl_params.get("batch_size", config.batch_size),
                n_epochs=rl_params.get("n_epochs", 10),
                gamma=rl_params.get("gamma", 0.99),
                gae_lambda=rl_params.get("gae_lambda", 0.95),
                clip_range=rl_params.get("clip_range", 0.2),
                ent_coef=rl_params.get("ent_coef", 0.01),  # 机会主义策略适度探索
                verbose=0,
                device=config.device,
                seed=config.random_seed,
            )
        elif algorithm.upper() == "SAC":
            model = SAC(
                policy="MlpPolicy",
                env=env,
                learning_rate=rl_params.get("learning_rate", config.learning_rate),
                buffer_size=rl_params.get("buffer_size", 1000000),
                batch_size=rl_params.get("batch_size", config.batch_size),
                tau=rl_params.get("tau", 0.005),
                gamma=rl_params.get("gamma", 0.99),
                train_freq=rl_params.get("train_freq", 1),
                gradient_steps=rl_params.get("gradient_steps", 1),
                verbose=0,
                device=config.device,
                seed=config.random_seed,
            )
        else:
            raise ValueError(f"不支持的强化学习算法: {algorithm}")

        # 5. 执行训练
        total_timesteps = rl_params.get("total_timesteps", 100000)
        logger.info(f"开始训练 {algorithm} 模型，总步数: {total_timesteps}")

        model.learn(total_timesteps=total_timesteps)

        # 6. 评估训练结果
        logger.info("评估训练好的模型")
        eval_episodes = rl_params.get("eval_episodes", 10)
        mean_reward, std_reward = evaluate_policy(
            model,
            env,
            n_eval_episodes=eval_episodes,
            deterministic=True,
        )

        # 7. 计算训练时间
        training_time = time.time() - start_time

        # 8. 构建训练指标
        metrics = {
            "algorithm": algorithm,
            "total_timesteps": total_timesteps,
            "mean_reward": float(mean_reward),
            "std_reward": float(std_reward),
            "training_time": training_time,
            "eval_episodes": eval_episodes,
            "opportunistic_focus": True,
            "learning_rate": float(rl_params.get("learning_rate", getattr(config, "learning_rate", 0.0))),
            "batch_size": int(rl_params.get("batch_size", getattr(config, "batch_size", 0))),
        }

        # 9. 构建训练历史（简化版）
        history = {
            "training_algorithm": algorithm,
            "training_timesteps": [float(total_timesteps)],
            "final_mean_reward": [float(mean_reward)],
            "final_std_reward": [float(std_reward)],
            "training_duration": [float(training_time)],
        }

        # 10. 模型持久化（如果配置了保存路径）
        model_path = None
        if hasattr(config, "model_save_path") and config.model_save_path:
            try:
                model_path = (
                    f"{config.model_save_path}/opportunistic_rl_"
                    f"{algorithm.lower()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                )
                model.save(model_path)
                logger.info(f"模型已保存到: {model_path}")
            except Exception as e:
                logger.warning(f"模型保存失败: {e}")

        logger.info(f"机会主义强化学习训练完成，平均奖励: {mean_reward:.4f} ± {std_reward:.4f}")

        return TrainingResult(
            success=True,
            model=model,
            model_path=model_path,
            metrics=metrics,
            history=history,
            metadata={
                "engine_type": "opportunistic",
                "training_mode": "rl",
                "algorithm": algorithm,
                "training_timestamp": datetime.now().isoformat(),
            },
        )

    except Exception as e:
        error_msg = f"机会主义强化学习训练失败: {e!s}"
        logger.error(error_msg, exc_info=True)
        return TrainingResult(
            success=False,
            error_message=error_msg,
            metrics={"error": str(e), "training_time": time.time() - start_time},
            metadata={"engine_type": "opportunistic", "training_mode": "rl"},
        )



def _execute_sl_training(
    self,
    config: TrainingConfig,
    train_loader: Any,
    val_loader: Any,
    **kwargs: Any,
) -> TrainingResult:
    """执行监督学习训练 - 机会主义真实实现

    Args:
        config: 统一训练配置
        train_loader: 训练数据加载器
        val_loader: 验证数据加载器
        **kwargs: 额外参数

    Returns:
        TrainingResult: 训练结果

    """
    from datetime import datetime

    logger.info("开始机会主义监督学习训练（真实实现）")
    start_time = time.time()

    try:
        # 1. 参数提取和验证
        sl_params = self._extract_sl_params(config)

        # 2. 创建或获取模型
        model = kwargs.get("model") or self.create_model(**kwargs)
        if model is None:
            raise ValueError("无法创建监督学习模型")

        # 3. 设置设备
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = model.to(device)

        # 4. 设置优化器和损失函数
        optimizer_name = str(sl_params.get("optimizer", "adam")).lower()
        if optimizer_name == "adam":
            optimizer = optim.Adam(
                model.parameters(),
                lr=float(sl_params.get("learning_rate", getattr(config, "learning_rate", 0.001))),
            )
        elif optimizer_name == "sgd":
            optimizer = optim.SGD(
                model.parameters(),
                lr=float(sl_params.get("learning_rate", getattr(config, "learning_rate", 0.001))),
                momentum=float(sl_params.get("momentum", 0.9)),
            )
        else:
            raise ValueError(f"不支持的优化器: {optimizer_name}")

        loss_function_name = str(sl_params.get("loss_function", "mse")).lower()
        if loss_function_name == "mse":
            criterion = nn.MSELoss()
        elif loss_function_name == "crossentropy":
            criterion = nn.CrossEntropyLoss()
        elif loss_function_name == "bce":
            criterion = nn.BCELoss()
        else:
            raise ValueError(f"不支持的损失函数: {loss_function_name}")

        # 5. 训练参数
        epochs = config.epochs
        early_stopping = sl_params.get("early_stopping", True)
        patience = sl_params.get("patience", 10)
        min_delta = sl_params.get("min_delta", 0.001)

        # 6. 训练历史记录
        train_losses = []
        val_losses = []
        train_accuracies = []
        val_accuracies = []

        best_val_loss = float("inf")
        patience_counter = 0
        best_model_state = None

        # 7. 训练循环
        logger.info(f"开始训练，总轮数: {epochs}")

        for epoch in range(epochs):
            # 训练阶段
            model.train()
            train_loss = 0.0
            train_correct = 0
            train_total = 0

            for _batch_idx, (data, target) in enumerate(train_loader):
                data, target = data.to(device), target.to(device)

                optimizer.zero_grad()
                output = model(data)
                loss = criterion(output, target)
                loss.backward()
                optimizer.step()

                train_loss += loss.item()

                # 计算准确率（如果是分类任务）
                if loss_function_name == "crossentropy":
                    _, predicted = torch.max(output.data, 1)
                    train_total += target.size(0)
                    train_correct += (predicted == target).sum().item()

            avg_train_loss = train_loss / len(train_loader)
            train_accuracy = train_correct / train_total if train_total > 0 else 0.0

            # 验证阶段
            model.eval()
            val_loss = 0.0
            val_correct = 0
            val_total = 0

            with torch.no_grad():
                for data, target in val_loader:
                    data, target = data.to(device), target.to(device)
                    output = model(data)
                    loss = criterion(output, target)
                    val_loss += loss.item()

                    # 计算验证准确率
                    if loss_function_name == "crossentropy":
                        _, predicted = torch.max(output.data, 1)
                        val_total += target.size(0)
                        val_correct += (predicted == target).sum().item()

            avg_val_loss = val_loss / len(val_loader)
            val_accuracy = val_correct / val_total if val_total > 0 else 0.0

            # 记录历史
            train_losses.append(avg_train_loss)
            val_losses.append(avg_val_loss)
            train_accuracies.append(train_accuracy)
            val_accuracies.append(val_accuracy)

            logger.info(
                f"Epoch {epoch + 1}/{epochs}: "
                f"Train Loss: {avg_train_loss:.6f}, Val Loss: {avg_val_loss:.6f}, "
                f"Train Acc: {train_accuracy:.4f}, Val Acc: {val_accuracy:.4f}",
            )

            # 早停检查
            if early_stopping:
                if avg_val_loss < best_val_loss - min_delta:
                    best_val_loss = avg_val_loss
                    patience_counter = 0
                    best_model_state = model.state_dict().copy()
                else:
                    patience_counter += 1

                if patience_counter >= patience:
                    logger.info(f"早停触发，在第 {epoch + 1} 轮停止训练")
                    break

        # 8. 恢复最佳模型
        if early_stopping and best_model_state is not None:
            model.load_state_dict(best_model_state)
            logger.info("已恢复验证损失最低的模型状态")

        # 9. 计算最终指标
        training_time = time.time() - start_time
        final_train_loss = train_losses[-1] if train_losses else 0.0
        final_val_loss = val_losses[-1] if val_losses else 0.0
        final_train_acc = train_accuracies[-1] if train_accuracies else 0.0
        final_val_acc = val_accuracies[-1] if val_accuracies else 0.0

        # 10. 构建训练指标
        metrics = {
            "train_loss": final_train_loss,
            "val_loss": final_val_loss,
            "train_accuracy": final_train_acc,
            "val_accuracy": final_val_acc,
            "epochs_trained": len(train_losses),
            "training_time": training_time,
            "best_val_loss": best_val_loss,
            "early_stopped": early_stopping and patience_counter >= patience,
            "opportunistic_focus": True,
            "optimizer": optimizer_name,
            "loss_function": loss_function_name,
            "learning_rate": sl_params.get("learning_rate", config.learning_rate),
        }

        # 11. 构建训练历史
        history = {
            "train_loss": train_losses,
            "val_loss": val_losses,
            "train_accuracy": train_accuracies,
            "val_accuracy": val_accuracies,
            "epochs_completed": len(train_losses),
            "training_duration": training_time,
        }

        # 12. 模型持久化（如果配置了保存路径）
        model_path = None
        if hasattr(config, "model_save_path") and config.model_save_path:
            try:
                model_path = (
                    f"{config.model_save_path}/opportunistic_sl_"
                    f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.pth"
                )
                torch.save(model.state_dict(), model_path)
                logger.info(f"模型已保存到: {model_path}")
            except Exception as e:
                logger.warning(f"模型保存失败: {e}")

        logger.info(
            f"机会主义监督学习训练完成，最终验证损失: {final_val_loss:.6f}, "
            f"验证准确率: {final_val_acc:.4f}",
        )

        return TrainingResult(
            success=True,
            model=model,
            model_path=model_path,
            metrics=metrics,
            history=history,
            metadata={
                "engine_type": "opportunistic",
                "training_mode": "sl",
                "optimizer": optimizer_name,
                "loss_function": loss_function_name,
                "training_timestamp": datetime.now().isoformat(),
            },
        )

    except Exception as e:
        error_msg = f"机会主义监督学习训练失败: {e!s}"
        logger.error(error_msg, exc_info=True)
        return TrainingResult(
            success=False,
            error_message=error_msg,
            metrics={"error": str(e), "training_time": time.time() - start_time},
            metadata={"engine_type": "opportunistic", "training_mode": "sl"},
        )
