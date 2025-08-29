import random

from collections import deque

import numpy as np

# 尝试导入 TensorFlow；若不可用则进入轻量级 Numpy 回退实现
try:
    from tensorflow.keras import layers, models, optimizers  # type: ignore

    TF_AVAILABLE = True
except Exception:  # 宽松兜底，任何导入异常都视为不可用
    layers = models = optimizers = None  # 占位，防止名称未定义
    TF_AVAILABLE = False

from core.logging.log_config import get_logger


class RLAgent:
    """
    强化学习代理：用于交易策略的学习和进化
    - 当 TensorFlow 可用时，使用 Keras 构建 DQN 模型
    - 当 TensorFlow 不可用时，使用轻量级 Numpy 线性近似作为回退实现（保持接口一致）
    """

    def __init__(self, state_size, action_size, config=None):
        self.state_size = state_size
        self.action_size = action_size
        self.config = config or {
            "gamma": 0.95,  # 折扣因子
            "epsilon": 1.0,  # 探索率
            "epsilon_min": 0.01,
            "epsilon_decay": 0.995,
            "learning_rate": 0.001,
            "batch_size": 64,
            "memory_size": 10000,
        }
        self.logger = get_logger("RLAgent")
        self.memory = deque(maxlen=self.config["memory_size"])  # 经验回放池
        self.failed_actions = []  # 存储失败的动作（用于重加权学习）

        # 根据 TF 可用性选择实现
        self._use_tf = bool(TF_AVAILABLE)
        if self._use_tf:
            # Keras 模型
            self.model = self._build_model()
            self.target_model = self._build_model()
        else:
            # Numpy 回退模型（轻量级、无依赖）
            self.logger.warn("TensorFlow 未安装，RLAgent 将使用轻量级 Numpy 回退实现（功能受限）")
            self.model = _SimpleQModel(self.state_size, self.action_size, self.config["learning_rate"])  # type: ignore
            self.target_model = _SimpleQModel(self.state_size, self.action_size, self.config["learning_rate"])  # type: ignore

        self.update_target_model()

    # ---------------------------- Keras 路径 ----------------------------
    def _build_model(self):
        """
        构建深度学习模型（仅当 TF 可用）
        """
        if not self._use_tf:
            # 在回退模式下不应调用；但为了稳健，直接返回占位
            return None
        model = models.Sequential()
        model.add(layers.Dense(64, activation="relu", input_shape=(self.state_size,)))
        model.add(layers.Dense(32, activation="relu"))
        model.add(layers.Dense(16, activation="relu"))
        model.add(layers.Dense(self.action_size, activation="linear"))
        model.compile(loss="mse", optimizer=optimizers.Adam(learning_rate=self.config["learning_rate"]))
        return model

    def update_target_model(self):
        """
        更新目标网络
        - TF 模式：拷贝权重
        - 回退模式：浅拷贝参数
        """
        if self._use_tf:
            self.target_model.set_weights(self.model.get_weights())  # type: ignore[attr-defined]
        else:
            # Numpy 回退：复制权重参数
            self.target_model.set_weights(self.model.get_weights())  # type: ignore[attr-defined]

    # ---------------------------- 经验与决策 ----------------------------
    def remember(self, state, action, reward, next_state, done, is_failure=False):
        """
        存储经验到回放缓冲区
        :param is_failure: 是否标记为失败经验
        """
        self.memory.append((state, action, reward, next_state, done))
        if is_failure:
            self.failed_actions.append((state, action, reward, next_state, done))
            # 对失败经验进行额外存储，限制失败经验池大小，避免无限增长
            if len(self.failed_actions) > 1000:
                self.failed_actions.pop(0)

    def act(self, state):
        """
        根据当前状态选择动作（ε-贪心）
        - 在回退模式下 predict 由线性近似器实现，维持接口一致
        """
        if np.random.rand() <= self.config["epsilon"]:
            return random.randrange(self.action_size)  # noqa: S311
        # 统一使用模型的 predict 接口
        act_values = self.model.predict(state, verbose=0)
        return int(np.argmax(act_values[0]))

    def replay(self):
        """
        从经验回放中学习
        - TF 模式：按原逻辑以 Keras 拟合
        - 回退模式：以 Numpy 进行一阶梯度更新，保证训练循环不报错
        """
        if len(self.memory) < self.config["batch_size"]:
            return

        # 从普通经验和失败经验中采样
        batch_size = min(self.config["batch_size"], len(self.memory))
        failure_take = min(10, len(self.failed_actions))  # 至少 10 个失败经验（若有）
        normal_batch_size = max(0, batch_size - failure_take)
        normal_experiences = random.sample(self.memory, normal_batch_size) if normal_batch_size > 0 else []
        failure_experiences = random.sample(self.failed_actions, failure_take) if failure_take > 0 else []
        minibatch = normal_experiences + failure_experiences

        if self._use_tf:
            # Keras 训练路径
            for state, action, reward, next_state, done in minibatch:
                target = self.model.predict(state, verbose=0)
                if done:
                    target[0][action] = reward
                else:
                    a = self.model.predict(next_state, verbose=0)
                    t = self.target_model.predict(next_state, verbose=0)
                    target[0][action] = reward + self.config["gamma"] * t[0][np.argmax(a[0])]
                self.model.fit(state, target, epochs=1, verbose=0)
        else:
            # Numpy 回退训练路径（简化版 DQN 更新）
            for state, action, reward, next_state, done in minibatch:
                # 预测当前 Q 值
                q_current = self.model.predict(state, verbose=0)
                q_target = q_current.copy()
                if done:
                    q_target[0][action] = reward
                else:
                    q_next_online = self.model.predict(next_state, verbose=0)
                    q_next_target = self.target_model.predict(next_state, verbose=0)
                    best_next = int(np.argmax(q_next_online[0]))
                    q_target[0][action] = reward + self.config["gamma"] * float(q_next_target[0][best_next])
                # 一步拟合
                self.model.fit(state, q_target, epochs=1, verbose=0)

        # 衰减探索率
        if self.config["epsilon"] > self.config["epsilon_min"]:
            self.config["epsilon"] *= self.config["epsilon_decay"]

    def load(self, name):
        """
        加载模型权重
        - 回退模式下不支持持久化，打印告警而不抛错
        """
        try:
            if self._use_tf:
                self.model.load_weights(name)
                self.target_model.load_weights(name)
                self.logger.info(f"Loaded model weights from {name}")
            else:
                self.logger.warn("Numpy 回退模式下不支持加载权重，跳过 load()")
        except Exception as e:
            self.logger.error(f"Failed to load model weights: {e}")

    def save(self, name):
        """
        保存模型权重
        - 回退模式下不支持持久化，打印告警而不抛错
        """
        try:
            if self._use_tf:
                self.model.save_weights(name)
                self.logger.info(f"Saved model weights to {name}")
            else:
                self.logger.warn("Numpy 回退模式下不支持保存权重，跳过 save()")
        except Exception as e:
            self.logger.error(f"Failed to save model weights: {e}")


# ---------------------------- 回退实现：Numpy 线性模型 ----------------------------
class _SimpleQModel:
    """
    轻量级 Q 函数近似器（线性模型 W, b）
    - 仅用于无 TensorFlow 环境下的回退
    - 提供与 Keras 模型近似的接口：predict/fit/get_weights/set_weights
    """

    def __init__(self, state_size: int, action_size: int, learning_rate: float = 0.01):
        self.state_size = state_size
        self.action_size = action_size
        self.learning_rate = float(max(1e-4, learning_rate))  # 避免为 0
        # 权重初始化为小值，稳定训练
        rng = np.random.default_rng(42)
        self.W = rng.normal(scale=0.01, size=(state_size, action_size))
        self.b = np.zeros((action_size,), dtype=float)

    def predict(self, state, verbose: int = 0):
        """
        预测 Q 值
        - state: (1, state_size)
        - 返回: (1, action_size)
        """
        # 简单线性变换：state @ W + b
        out = np.dot(state, self.W) + self.b
        # 保证二维输出形状与 Keras 对齐
        if out.ndim == 1:
            out = out.reshape(1, -1)
        return out

    def fit(self, state, target, epochs: int = 1, verbose: int = 0):
        """
        单步拟合（最小二乘的一阶梯度）：
        - 使用 SGD 将 (state @ W + b) 朝 target 逼近
        """
        # 计算梯度（MSE 对 W, b 的梯度）
        for _ in range(max(1, epochs)):
            pred = self.predict(state)
            error = pred - target  # 形状 (1, action_size)
            # dL/dW = state.T @ error
            grad_w = np.dot(state.T, error)
            grad_b = error.reshape(-1)
            # SGD 更新
            self.W -= self.learning_rate * grad_w
            self.b -= self.learning_rate * grad_b

    def get_weights(self):
        """与 Keras 接口对齐：返回可设置的权重列表"""
        return [self.W.copy(), self.b.copy()]

    def set_weights(self, weights):
        """与 Keras 接口对齐：从列表设置权重"""
        w, b = weights
        self.W = np.array(w, dtype=float, copy=True)
        self.b = np.array(b, dtype=float, copy=True)
