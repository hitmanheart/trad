"""LSTM政策影响预测模型

基于历史政策-市场反应的时序预测模型
"""

import json
import logging
from pathlib import Path
from typing import Any

# 可选依赖导入
try:
    import numpy as np
    import torch
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import MinMaxScaler, StandardScaler
    from torch import nn, optim

    HAS_ML_LIBS = True
except ImportError:
    HAS_ML_LIBS = False
    np = None  # type: ignore[assignment]
    torch = None  # type: ignore[assignment]
    nn = None  # type: ignore[assignment]
    optim = None  # type: ignore[assignment]
    train_test_split = None  # type: ignore[assignment]
    MinMaxScaler = None  # type: ignore[assignment]
    StandardScaler = None  # type: ignore[assignment]

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class LSTMPolicyImpactModel(nn.Module):
    """LSTM政策影响预测模型"""

    def __init__(
        self,
        input_size: int,
        hidden_size: int = 64,
        num_layers: int = 2,
        output_size: int = 1,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.hidden_size = hidden_size
        self.num_layers = num_layers

        self.lstm = nn.LSTM(input_size, hidden_size, num_layers, batch_first=True, dropout=dropout)
        self.fc = nn.Sequential(
            nn.Linear(hidden_size, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, output_size),
            nn.Sigmoid(),  # 限制输出在0-1
        )

    def forward(self, x):
        lstm_out, _ = self.lstm(x)
        last_hidden_state = lstm_out[:, -1, :]
        output = self.fc(last_hidden_state)
        return output


class PolicyImpactFeatureEngineer:
    """政策影响特征工程"""

    def __init__(self):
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

    def extract_features(self, policy_data: dict) -> np.ndarray:
        """从政策数据中提取特征"""
        features = [float(policy_data.get(col, 0.0)) for col in self.feature_columns]
        return np.array(features)

    def create_sequence_features(
        self,
        policy_history: list[dict],
        window_size: int = 7,
    ) -> np.ndarray:
        """从政策历史中创建序列特征"""
        sequences = []
        for i in range(len(policy_history) - window_size + 1):
            window = policy_history[i : i + window_size]
            sequence_features = [self.extract_features(p) for p in window]
            sequences.append(sequence_features)
        return np.array(sequences)


class PolicyImpactPredictor:
    """政策影响预测器"""

    def __init__(self, model_path: str | None = None):
        self.model_path = Path(model_path or "models/policy_impact/lstm_predictor")
        self.model: LSTMPolicyImpactModel | None = None
        self.feature_engineer = PolicyImpactFeatureEngineer()
        self.scaler = StandardScaler()
        self.sequence_scaler = MinMaxScaler()

        self.input_size = len(self.feature_engineer.feature_columns)
        self.hidden_size = 64
        self.num_layers = 2
        self.window_size = 7

        self.load_model()

    def load_model(self):
        """加载训练好的模型"""
        model_file = self.model_path / "model.pth"
        scaler_file = self.model_path / "scaler.json"

        if model_file.exists() and scaler_file.exists():
            try:
                self.model = LSTMPolicyImpactModel(
                    self.input_size,
                    self.hidden_size,
                    self.num_layers,
                )
                self.model.load_state_dict(torch.load(model_file, map_location="cpu"))
                self.model.eval()

                with open(scaler_file) as f:
                    scaler_data = json.load(f)
                    self.scaler = StandardScaler()
                    self.scaler.mean_ = np.array(scaler_data["mean_"])
                    self.scaler.scale_ = np.array(scaler_data["scale_"])
                logger.info(f"模型已从 {self.model_path} 加载")
            except Exception as e:
                logger.error(f"模型加载失败: {e}")
                self.model = None
        else:
            logger.warning("模型或scaler文件不存在，无法加载")
            self.model = None

    def _prepare_data(self, policy_sequence: list[dict]) -> torch.Tensor | None:
        """准备数据用于预测"""
        if len(policy_sequence) < self.window_size:
            logger.warning("数据窗口大小不足，无法预测?")
            return None

        sequence_window = policy_sequence[-self.window_size :]
        features = np.array([self.feature_engineer.extract_features(p) for p in sequence_window])
        features_scaled = self.scaler.transform(features)
        features_tensor = torch.FloatTensor(features_scaled).unsqueeze(
            0,
        )  # (1, window_size, input_size)
        return features_tensor

    def predict_impact(self, policy_sequence: list[dict]) -> dict[str, Any]:
        """预测政策影响"""
        if not policy_sequence or self.model is None:
            return self._fallback_prediction(policy_sequence)

        data_tensor = self._prepare_data(policy_sequence)
        if data_tensor is None:
            return self._fallback_prediction(policy_sequence)

        try:
            with torch.no_grad():
                prediction = self.model(data_tensor)
                impact_score = prediction.item()

            return {
                "predicted_impact": impact_score,
                "confidence": self._calculate_confidence(policy_sequence),
                "direction": "positive" if impact_score > 0.5 else "negative",
                "magnitude": abs(impact_score - 0.5) * 2,
                "model_used": "lstm",
            }
        except Exception as e:
            logger.error(f"LSTM预测失败: {e}")
            return self._fallback_prediction(policy_sequence)

    def _fallback_prediction(self, policy_sequence: list[dict] | None = None) -> dict[str, Any]:
        """回退预测，使用规则"""
        if not policy_sequence:
            return {
                "predicted_impact": 0.5,
                "confidence": 0.1,
                "direction": "neutral",
                "magnitude": 0.0,
                "model_used": "fallback",
            }

        latest_policy = policy_sequence[-1]
        sentiment = latest_policy.get("sentiment_score", 0.5)
        strength = latest_policy.get("keyword_strength", 0.5)
        authority = latest_policy.get("source_authority", 0.5)

        impact_score = (sentiment * 0.6) + (strength * 0.2) + (authority * 0.2)
        impact_score = np.clip(impact_score, 0, 1)

        return {
            "predicted_impact": impact_score,
            "confidence": 0.4,  # 回退预测置信度
            "direction": "positive" if impact_score > 0.5 else "negative",
            "magnitude": abs(impact_score - 0.5) * 2,
            "model_used": "fallback_rule_based",
        }

    def _calculate_confidence(self, policy_sequence: list[dict]) -> float:
        """计算预测置信度"""
        if not policy_sequence:
            return 0.3

        # 示例计算置信度，使用数据质量作为参考
        sentiments = [p.get("sentiment_score", 0.5) for p in policy_sequence[-self.window_size :]]
        consistency = 1 - np.std(sentiments)
        data_quality = np.mean(
            [p.get("source_authority", 0.5) for p in policy_sequence[-self.window_size :]],
        )

        confidence = 0.6 * data_quality + 0.4 * consistency
        return min(1.0, confidence)


class PolicyDataGenerator:
    """政策数据生成器"""

    def __init__(self):
        self.feature_engineer = PolicyImpactFeatureEngineer()

    def generate_synthetic_data(
        self,
        num_samples: int,
        window_size: int,
    ) -> tuple[np.ndarray, np.ndarray]:
        """生成合成数据"""
        num_features = len(self.feature_engineer.feature_columns)
        x_data = np.random.rand(num_samples, window_size, num_features)
        y_data = np.random.rand(num_samples, 1)

        # 生成标签
        for i in range(num_samples):
            sentiment_seq = x_data[i, :, 0]
            strength_seq = x_data[i, :, 1]
            # 计算标签，使用情感和强度的加权平均
            y_data[i] = np.clip(np.mean(sentiment_seq) * 0.7 + np.mean(strength_seq) * 0.3, 0, 1)

        return x_data, y_data


def train_model(
    data_generator: PolicyDataGenerator,
    model_save_path: Path,
    num_epochs: int = 20,
    batch_size: int = 32,
    learning_rate: float = 0.001,
):
    """训练LSTM模型"""
    logger.info("开始训练模型..")
    model_save_path.mkdir(parents=True, exist_ok=True)

    # 1. 生成数据
    x_data, y_data = data_generator.generate_synthetic_data(num_samples=1000, window_size=7)

    # 2. 数据标准化
    scaler = StandardScaler()
    x_reshaped = x_data.reshape(-1, x_data.shape[2])
    x_scaled_reshaped = scaler.fit_transform(x_reshaped)
    x_scaled = x_scaled_reshaped.reshape(x_data.shape)

    # 3. 数据分割
    x_train, x_test, y_train, y_test = train_test_split(
        x_scaled,
        y_data,
        test_size=0.2,
        random_state=42,
    )

    # 4. 创建Tensor
    x_train_tensor = torch.FloatTensor(x_train)
    y_train_tensor = torch.FloatTensor(y_train)
    x_test_tensor = torch.FloatTensor(x_test)
    y_test_tensor = torch.FloatTensor(y_test)

    # 5. 创建模型、损失函数和优化器
    input_size = x_data.shape[2]
    model = LSTMPolicyImpactModel(input_size=input_size)
    criterion = nn.MSELoss()
    optimizer = optim.Adam(model.parameters(), lr=learning_rate)

    # 6. 训练循环
    for epoch in range(num_epochs):
        model.train()
        optimizer.zero_grad()
        outputs = model(x_train_tensor)
        loss = criterion(outputs, y_train_tensor)
        loss.backward()
        optimizer.step()

        if (epoch + 1) % 5 == 0:
            logger.info(f"Epoch [{epoch + 1}/{num_epochs}], Loss: {loss.item():.4f}")

    # 7. 评估模型
    model.eval()
    with torch.no_grad():
        test_outputs = model(x_test_tensor)
        test_loss = criterion(test_outputs, y_test_tensor)
        logger.info(f"测试损失: {test_loss.item():.4f}")

    # 8. 保存模型和scaler
    torch.save(model.state_dict(), model_save_path / "model.pth")
    scaler_data = {
        "mean_": scaler.mean_.tolist(),
        "scale_": scaler.scale_.tolist(),
    }
    with open(model_save_path / "scaler.json", "w") as f:
        json.dump(scaler_data, f)

    logger.info(f"模型已保存到 {model_save_path}")
    return {"final_test_loss": test_loss.item()}


# 主函数，用于测试
if __name__ == "__main__":
    if not HAS_ML_LIBS:
        print("缺少必要的机器学习库，跳过测试")
        exit(0)

    # 1. 训练一个模型实例
    model_path = Path("models/policy_impact/lstm_predictor_test")
    data_gen = PolicyDataGenerator()
    training_info = train_model(data_gen, model_path, num_epochs=10)
    print(f"训练完成，最终测试损失: {training_info['final_test_loss']:.4f}")

    # 2. 使用训练好的模型进行预测
    predictor = PolicyImpactPredictor(model_path=str(model_path))

    # 3. 构建模拟的政策序列
    np.random.seed(42)
    mock_policy_sequence = []
    for _ in range(10):
        mock_policy_sequence.append(
            {
                "sentiment_score": np.random.uniform(0.2, 0.8),
                "keyword_strength": np.random.uniform(0.3, 0.9),
                "source_authority": np.random.uniform(0.5, 1.0),
                "policy_category": np.random.randint(0, 5),
                "sector_relevance": np.random.uniform(0.1, 1.0),
                "market_context": np.random.uniform(0.4, 0.6),
                "volatility_index": np.random.uniform(0.1, 0.4),
                "liquidity_impact": np.random.uniform(0.2, 0.7),
                "time_decay_factor": 1.0,
                "historical_response": 0.7,
            },
        )

    # 4. 进行预测
    prediction = predictor.predict_impact(mock_policy_sequence)

    print("\n预测结果:")
    for key, value in prediction.items():
        print(f"{key}: {value}")
