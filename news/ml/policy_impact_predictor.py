"""
LSTM政策影响预测模型
基于历史政策-市场反应的时序预测模型
"""

import json
import logging
import pickle

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim

from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler

logger = logging.getLogger(__name__)


class LSTMPolicyImpactModel(nn.Module):
    """LSTM政策影响预测模型"""

    def __init__(
        self,
        input_size: int = 10,
        hidden_size: int = 64,
        num_layers: int = 2,
        output_size: int = 1,
        dropout: float = 0.2,
    ):
        super().__init__()

        self.hidden_size = hidden_size
        self.num_layers = num_layers

        # LSTM层
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0,
            bidirectional=False,
        )

        # 全连接层
        self.fc = nn.Sequential(nn.Linear(hidden_size, 32), nn.ReLU(), nn.Dropout(dropout), nn.Linear(32, output_size))

    def forward(self, x):
        # x shape: (batch_size, seq_len, input_size)
        lstm_out, (hidden, cell) = self.lstm(x)

        # 使用最后一个时间步的输出
        last_output = lstm_out[:, -1, :]  # (batch_size, hidden_size)

        # 通过全连接层
        output = self.fc(last_output)  # (batch_size, output_size)

        return output


class PolicyImpactFeatureEngineer:
    """政策影响特征工程"""

    def __init__(self):
        self.feature_columns = [
            "sentiment_score",  # 情感得分
            "keyword_strength",  # 关键词强度
            "source_authority",  # 来源权威性
            "policy_category",  # 政策类别
            "sector_relevance",  # 行业相关性
            "market_context",  # 市场环境
            "volatility_index",  # 波动率指数
            "liquidity_impact",  # 流动性影响
            "time_decay_factor",  # 时间衰减因子
            "historical_response",  # 历史响应模式
        ]

    def extract_features(self, policy_data: Dict) -> np.ndarray:
        """提取政策特征"""
        features = []

        for col in self.feature_columns:
            value = policy_data.get(col, 0.0)
            features.append(float(value))

        return np.array(features)

    def create_sequence_features(self, policy_history: List[Dict], window_size: int = 7) -> np.ndarray:
        """创建时序特征序列"""
        sequences = []

        for i in range(len(policy_history) - window_size + 1):
            window = policy_history[i : i + window_size]
            sequence_features = []

            for policy in window:
                features = self.extract_features(policy)
                sequence_features.append(features)

            sequences.append(sequence_features)

        return np.array(sequences)


class PolicyImpactPredictor:
    """政策影响预测器"""

    def __init__(self, model_path: Optional[str] = None):
        self.model_path = model_path or "models/policy_impact/lstm_predictor"
        self.model = None
        self.feature_engineer = PolicyImpactFeatureEngineer()
        self.scaler = StandardScaler()
        self.sequence_scaler = MinMaxScaler()

        # 模型参数
        self.input_size = 10
        self.hidden_size = 64
        self.num_layers = 2
        self.window_size = 7

        self.load_model()

    def load_model(self):
        """加载训练好的模型"""
        try:
            model_file = Path(self.model_path) / "lstm_model.pth"
            if model_file.exists():
                logger.info(f"加载LSTM模型: {model_file}")

                self.model = LSTMPolicyImpactModel(
                    input_size=self.input_size, hidden_size=self.hidden_size, num_layers=self.num_layers
                )

                self.model.load_state_dict(torch.load(model_file, map_location="cpu"))
                self.model.eval()

                # 加载标准化器
                scaler_file = Path(self.model_path) / "scaler.pkl"
                if scaler_file.exists():
                    with open(scaler_file, "rb") as f:
                        self.scaler = pickle.load(f)

            else:
                logger.warning("模型文件不存在，使用回退方案")
                self.model = None

        except Exception as e:
            logger.error(f"模型加载失败: {e}")
            self.model = None

    def prepare_prediction_data(self, policy_sequence: List[Dict]) -> np.ndarray:
        """准备预测数据"""
        if len(policy_sequence) < self.window_size:
            # 填充不足的数据
            padding_needed = self.window_size - len(policy_sequence)
            padding = [policy_sequence[0]] * padding_needed
            policy_sequence = padding + policy_sequence

        # 创建特征序列
        features = []
        for policy in policy_sequence[-self.window_size :]:
            feature_vector = self.feature_engineer.extract_features(policy)
            features.append(feature_vector)

        features = np.array(features)

        # 标准化
        if hasattr(self.scaler, "mean_"):
            features_scaled = self.scaler.transform(features.reshape(-1, features.shape[-1]))
            features_scaled = features_scaled.reshape(features.shape)
        else:
            features_scaled = features

        return features_scaled

    def predict_impact(self, policy_sequence: List[Dict]) -> Dict[str, float]:
        """预测政策影响"""
        if not policy_sequence:
            return self._fallback_prediction()

        try:
            # 准备数据
            features = self.prepare_prediction_data(policy_sequence)

            if self.model is not None:
                # LSTM预测
                features_tensor = torch.FloatTensor(features).unsqueeze(0)  # 添加batch维度

                with torch.no_grad():
                    prediction = self.model(features_tensor)
                    impact_score = float(torch.sigmoid(prediction[0][0]))

                confidence = self._calculate_confidence(policy_sequence)

                return {
                    "predicted_impact": impact_score,
                    "confidence": confidence,
                    "direction": "positive" if impact_score > 0.5 else "negative",
                    "magnitude": abs(impact_score - 0.5) * 2,
                    "model_used": "lstm",
                }
            else:
                # 回退到基于规则的预测
                return self._fallback_prediction(policy_sequence)

        except Exception as e:
            logger.error(f"预测失败: {e}")
            return self._fallback_prediction()

    def _fallback_prediction(self, policy_sequence: Optional[List[Dict]] = None) -> Dict[str, float]:
        """回退预测方案"""
        if policy_sequence:
            latest_policy = policy_sequence[-1]
            sentiment = latest_policy.get("sentiment_score", 0)
            keyword_strength = latest_policy.get("keyword_strength", 0)

            # 基于规则的预测
            base_impact = min(1.0, abs(sentiment) * 0.8 + keyword_strength * 0.3)
            impact_score = 0.5 + (base_impact * 0.5 if sentiment > 0 else -base_impact * 0.5)

            confidence = min(0.7, abs(sentiment) * 0.4 + keyword_strength * 0.2 + 0.3)
        else:
            impact_score = 0.5
            confidence = 0.3

        return {
            "predicted_impact": impact_score,
            "confidence": confidence,
            "direction": "positive" if impact_score > 0.5 else "negative",
            "magnitude": abs(impact_score - 0.5) * 2,
            "model_used": "fallback",
        }

    def _calculate_confidence(self, policy_sequence: List[Dict]) -> float:
        """计算预测置信度"""
        if not policy_sequence:
            return 0.3

        latest_policy = policy_sequence[-1]

        # 基于数据质量的置信度
        sentiment_confidence = abs(latest_policy.get("sentiment_score", 0))
        keyword_confidence = latest_policy.get("keyword_strength", 0)
        source_confidence = latest_policy.get("source_authority", 0.5)

        # 基于序列长度的置信度
        sequence_confidence = min(1.0, len(policy_sequence) / self.window_size)

        # 综合置信度
        confidence = (
            sentiment_confidence * 0.3 + keyword_confidence * 0.2 + source_confidence * 0.2 + sequence_confidence * 0.3
        )

        return min(1.0, confidence)


class PolicyDataGenerator:
    """政策数据生成器 - 用于训练数据准备"""

    def __init__(self):
        self.policy_types = [
            "货币政策",
            "财政政策",
            "产业政策",
            "监管政策",
            "税收政策",
            "贸易政策",
            "科技政策",
            "环保政策",
        ]
        self.feature_columns = [
            "sentiment_score",
            "keyword_strength",
            "source_authority",
            "policy_category",
            "sector_relevance",
            "market_context",
            "volatility_index",
            "liquidity_impact",
            "time_decay_factor",
            "historical_response",
        ]

    def generate_training_data(self, num_samples: int = 1000) -> Tuple[np.ndarray, np.ndarray]:
        """生成训练数据"""
        data = []
        labels = []

        for _ in range(num_samples):
            # 模拟政策数据
            policy = {
                "sentiment_score": np.random.uniform(-1, 1),
                "keyword_strength": np.random.uniform(0, 1),
                "source_authority": np.random.uniform(0.3, 1.0),
                "policy_category": np.random.choice(self.policy_types),
                "sector_relevance": np.random.uniform(0, 1),
                "market_context": np.random.uniform(-0.5, 0.5),
                "volatility_index": np.random.uniform(0.1, 0.8),
                "liquidity_impact": np.random.uniform(0, 0.5),
                "time_decay_factor": np.random.uniform(0.5, 1.0),
                "historical_response": np.random.uniform(-0.5, 0.5),
            }

            # 生成标签（模拟真实影响）
            impact = (
                policy["sentiment_score"] * 0.4
                + policy["keyword_strength"] * 0.3
                + policy["source_authority"] * 0.2
                + policy["sector_relevance"] * 0.1
            )

            # 归一化到0-1
            impact_normalized = (impact + 1) / 2
            labels.append(impact_normalized)

            # 提取特征
            features = []
            for key in self.feature_columns:
                features.append(policy[key])
            data.append(features)

        return np.array(data), np.array(labels)


class ModelTrainer:
    """模型训练器"""

    def __init__(self, model_path: str = "models/policy_impact"):
        self.model_path = Path(model_path)
        self.model_path.mkdir(parents=True, exist_ok=True)

        self.model = None
        self.scaler = StandardScaler()
        self.feature_engineer = PolicyImpactFeatureEngineer()
        self.data_generator = PolicyDataGenerator()

    def train_model(
        self, training_data: Optional[List[Dict]] = None, epochs: int = 50, batch_size: int = 32
    ) -> Dict[str, float]:
        """训练LSTM模型"""

        # 准备训练数据
        if training_data is None:
            generator = PolicyDataGenerator()
            X, y = generator.generate_training_data(2000)
        else:
            # 使用真实数据
            X, y = self._prepare_real_data(training_data)

        # 创建序列数据
        X_seq, y_seq = self._create_sequences(X, y)

        # 数据标准化
        X_scaled = self.scaler.fit_transform(X_seq.reshape(-1, X_seq.shape[-1])).reshape(X_seq.shape)

        # 划分训练集和测试集
        X_train, X_test, y_train, y_test = train_test_split(X_scaled, y_seq, test_size=0.2, random_state=42)

        # 转换为PyTorch张量
        X_train_tensor = torch.FloatTensor(X_train)
        y_train_tensor = torch.FloatTensor(y_train).unsqueeze(1)
        X_test_tensor = torch.FloatTensor(X_test)
        y_test_tensor = torch.FloatTensor(y_test).unsqueeze(1)

        # 创建数据加载器
        train_dataset = torch.utils.data.TensorDataset(X_train_tensor, y_train_tensor)
        train_loader = torch.utils.data.DataLoader(train_dataset, batch_size=batch_size, shuffle=True)

        # 初始化模型
        self.model = LSTMPolicyImpactModel(input_size=X_train.shape[-1], hidden_size=64, num_layers=2)

        # 训练配置
        criterion = nn.MSELoss()
        optimizer = optim.Adam(self.model.parameters(), lr=0.001)

        # 训练循环
        self.model.train()
        train_losses = []

        for epoch in range(epochs):
            epoch_loss = 0.0
            for batch_X, batch_y in train_loader:
                optimizer.zero_grad()
                outputs = self.model(batch_X)
                loss = criterion(outputs, batch_y)
                loss.backward()
                optimizer.step()
                epoch_loss += loss.item()

            avg_loss = epoch_loss / len(train_loader)
            train_losses.append(avg_loss)

            if epoch % 10 == 0:
                logger.info(f"Epoch {epoch}, Loss: {avg_loss:.4f}")

        # 评估模型
        self.model.eval()
        with torch.no_grad():
            test_outputs = self.model(X_test_tensor)
            test_loss = criterion(test_outputs, y_test_tensor)

        # 保存模型
        torch.save(self.model.state_dict(), self.model_path / "lstm_model.pth")

        # 保存标准化器
        with open(self.model_path / "scaler.pkl", "wb") as f:
            pickle.dump(self.scaler, f)

        # 保存训练信息
        training_info = {
            "final_train_loss": float(train_losses[-1]),
            "final_test_loss": float(test_loss),
            "epochs": epochs,
            "batch_size": batch_size,
            "input_size": X_train.shape[-1],
            "training_date": datetime.now().isoformat(),
        }

        with open(self.model_path / "training_info.json", "w") as f:
            json.dump(training_info, f, indent=2, ensure_ascii=False)

        return training_info

    def _create_sequences(self, X: np.ndarray, y: np.ndarray, window_size: int = 7) -> Tuple[np.ndarray, np.ndarray]:
        """创建序列数据"""
        sequences = []
        targets = []

        for i in range(len(X) - window_size):
            sequences.append(X[i : i + window_size])
            targets.append(y[i + window_size - 1])

        return np.array(sequences), np.array(targets)

    def _prepare_real_data(self, training_data: List[Dict]) -> Tuple[np.ndarray, np.ndarray]:
        """准备真实训练数据"""
        X = []
        y = []

        for data in training_data:
            features = self.feature_engineer.extract_features(data)
            impact = data.get("actual_impact", 0.5)

            X.append(features)
            y.append(impact)

        return np.array(X), np.array(y)


if __name__ == "__main__":
    # 测试训练器
    trainer = ModelTrainer()

    # 训练模型
    training_info = trainer.train_model(epochs=20)

    print("训练完成!")
    print(f"最终训练损失: {training_info['final_train_loss']:.4f}")
    print(f"最终测试损失: {training_info['final_test_loss']:.4f}")

    # 测试预测器
    predictor = PolicyImpactPredictor()

    # 模拟政策序列
    test_sequence = [
        {
            "sentiment_score": 0.8,
            "keyword_strength": 0.9,
            "source_authority": 0.95,
            "policy_category": "货币政策",
            "sector_relevance": 0.85,
            "market_context": 0.2,
            "volatility_index": 0.3,
            "liquidity_impact": 0.4,
            "time_decay_factor": 1.0,
            "historical_response": 0.7,
        }
    ]

    prediction = predictor.predict_impact(test_sequence)
    print("\n预测结果:")
    for key, value in prediction.items():
        print(f"{key}: {value}")
