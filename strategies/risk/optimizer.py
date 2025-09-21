# 风险参数优化器模块
import os
import random
from collections import deque

import torch
import torch.nn as nn
import torch.optim as optim

from core.exceptions import TradingSystemError as TradingSystemException, handle_exception
from core.logging.log_config import get_logger, log_exception


# 定义一个简单的神经网络模型
class RiskOptimizerModel(nn.Module):
    def __init__(self, input_size=5, output_size=3):
        super().__init__()
        self.fc1 = nn.Linear(input_size, 128)
        self.fc2 = nn.Linear(128, 64)
        self.fc3 = nn.Linear(64, output_size)
        self.relu = nn.ReLU()
        self.sigmoid = nn.Sigmoid()

    def forward(self, x):
        x = self.relu(self.fc1(x))
        x = self.relu(self.fc2(x))
        x = self.sigmoid(self.fc3(x))
        return x


class RiskParameterOptimizer:
    """
    风险参数优化器，基于强化学习模型优化风险参数
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.model: RiskOptimizerModel | None = None
        self.train_history: list[dict] = []
        self.best_params: dict = {}
        self.initialized = False
        self.logger = get_logger("risk_optimizer")
        self.logger.info("初始化风险参数优化器")
        self._initialize()

    def _initialize(self):
        """
        初始化优化器
        """
        try:
            model_path = "models/risk_optimizer_model.pth"
            if os.path.exists(model_path):
                try:
                    self.model = torch.load(model_path)
                    self.logger.info(f"加载预训练模型: {model_path}")
                except Exception as e:
                    log_exception(e, self.logger, {"model_path": model_path})
                    self.model = None

            if self.model is None:
                self.model = RiskOptimizerModel()
                self.logger.info("创建新的风险优化器模型")

            self.optimizer = optim.Adam(self.model.parameters(), lr=0.001)
            self.criterion = nn.MSELoss()
            self.memory = deque(maxlen=10000)
            self.gamma = 0.95  # 折扣因子
            self.epsilon = 1.0  # 探索率
            self.epsilon_min = 0.01
            self.epsilon_decay = 0.995
            self.batch_size = 32
            self.initialized = True

        except ImportError as e:
            handle_exception(TradingSystemException(f"导入依赖失败: {e}", 5001), self.logger)
            self.initialized = False
        except Exception as e:
            handle_exception(
                TradingSystemException(f"初始化风险优化器失败: {e}", 5002), self.logger
            )
            self.initialized = False

    def train(
        self,
        state: list[float],
        action: list[float],
        reward: float,
        next_state: list[float],
        done: bool,
    ):
        """
        训练模型
        :param state: 当前状态
        :param action: 采取的行为
        :param reward: 奖励
        :param next_state: 下一个状态
        :param done: 是否结束
        """
        if not self.initialized:
            self.logger.warning("优化器未初始化，无法训练")
            return

        try:
            self.memory.append((state, action, reward, next_state, done))

            if len(self.memory) > self.batch_size:
                minibatch = random.sample(self.memory, self.batch_size)

                states = torch.tensor([i[0] for i in minibatch], dtype=torch.float32)
                actions = torch.tensor([i[1] for i in minibatch], dtype=torch.float32)
                rewards = torch.tensor([i[2] for i in minibatch], dtype=torch.float32)
                next_states = torch.tensor([i[3] for i in minibatch], dtype=torch.float32)
                dones = torch.tensor([i[4] for i in minibatch], dtype=torch.float32)

                target = rewards + self.gamma * torch.max(self.model(next_states), dim=1)[0] * (
                    1 - dones
                )

                current_q = self.model(states).gather(1, actions.long().unsqueeze(1)).squeeze(1)

                loss = self.criterion(current_q, target)

                self.optimizer.zero_grad()
                loss.backward()
                self.optimizer.step()

                if self.epsilon > self.epsilon_min:
                    self.epsilon *= self.epsilon_decay

                self.train_history.append({"loss": loss.item(), "epsilon": self.epsilon})
                self.logger.debug(
                    f"训练批次完成，损失: {loss.item():.4f}, 探索率: {self.epsilon:.4f}"
                )

        except Exception as e:
            handle_exception(TradingSystemException(f"训练模型失败: {e}", 5003), self.logger)

    def predict(self, state: list[float]) -> list[float]:
        """
        预测最优风险参数
        :param state: 当前状态
        :return: 预测的风险参数
        """
        if not self.initialized:
            self.logger.warning("优化器未初始化，使用默认参数")
            return [0.02, 0.05, 0.1]

        try:
            with torch.no_grad():
                state_tensor = torch.tensor(state, dtype=torch.float32).unsqueeze(0)
                prediction = self.model(state_tensor)
                risk_params = prediction.squeeze(0).tolist()
                return risk_params

        except Exception as e:
            handle_exception(TradingSystemException(f"预测风险参数失败: {e}", 5004), self.logger)
            return [0.02, 0.05, 0.1]

    def save_model(self, path: str = "models/risk_optimizer_model.pth"):
        """
        保存模型
        :param path: 保存路径
        """
        if not self.initialized:
            self.logger.warning("优化器未初始化，无法保存模型")
            return

        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            torch.save(self.model, path)
            self.logger.info(f"模型保存成功: {path}")

        except Exception as e:
            handle_exception(
                TradingSystemException(f"保存模型失败: {e}", 5005, {"path": path}), self.logger
            )

    def load_model(self, path: str = "models/risk_optimizer_model.pth"):
        """
        加载模型
        :param path: 加载路径
        """
        try:
            if os.path.exists(path):
                self.model = torch.load(path)
                self.logger.info(f"模型加载成功: {path}")
                self.initialized = True
            else:
                self.logger.warning(f"模型文件不存在: {path}")

        except Exception as e:
            handle_exception(
                TradingSystemException(f"加载模型失败: {e}", 5006, {"path": path}), self.logger
            )
            self.initialized = False

    def get_optimizer_state(self) -> dict:
        """
        获取优化器状态
        :return: 优化器状态字典
        """
        return {
            "initialized": self.initialized,
            "epsilon": self.epsilon if self.initialized else None,
            "train_history": self.train_history,
            "best_params": self.best_params,
        }
