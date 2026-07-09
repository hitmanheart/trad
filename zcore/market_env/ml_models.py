#!/usr/bin/env python3
"""市场环境ML模型模块 - ZCore层
实现KMeans+Transformer架构的市场环境判断模型
"""

import logging
import pickle
from abc import ABC, abstractmethod
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import TypeAlias, cast

import numpy as np
import torch
from sklearn.cluster import KMeans
from sklearn.metrics import calinski_harabasz_score, silhouette_score
from sklearn.preprocessing import RobustScaler, StandardScaler
from torch import nn, optim
from torch.utils.data import DataLoader, Dataset

from share.types.market_environment_types import (
    MarketEnvironment,
)

logger = logging.getLogger(__name__)
JsonDict = dict[str, object]

Scaler: TypeAlias = StandardScaler | RobustScaler
MARKET_ENV_MODEL_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    FloatingPointError,
)


@contextmanager
def _torch_pickle_cpu_map_location():
    """Map torch storages to CPU while unpickling CUDA-saved legacy model files."""
    if torch.cuda.is_available():
        yield
        return

    original_restore_location = torch.serialization.default_restore_location

    def _restore_location(storage, location):  # noqa: ANN001
        if isinstance(location, str) and location.startswith("cuda"):
            return original_restore_location(storage, "cpu")
        return original_restore_location(storage, location)

    torch.serialization.default_restore_location = _restore_location
    try:
        yield
    finally:
        torch.serialization.default_restore_location = original_restore_location


def _float_metric(metrics_data: Mapping[str, object], key: str) -> float:
    value = metrics_data[key]
    if isinstance(value, bool):
        raise TypeError(f"metrics {key} must be numeric")
    if isinstance(value, int | float):
        return float(value)
    raise TypeError(f"metrics {key} must be numeric")


@dataclass
class ModelConfig:
    """模型配置"""

    # KMeans配置
    n_clusters: int = 5  # 聚类数量
    kmeans_random_state: int = 42  # 随机种子
    kmeans_max_iter: int = 300  # 最大迭代次数

    # Transformer配置
    d_model: int = 64  # 模型维度
    nhead: int = 8  # 注意力头数
    num_layers: int = 3  # 层数
    dim_feedforward: int = 256  # 前馈网络维度
    dropout: float = 0.1  # Dropout率

    # 训练配置
    sequence_length: int = 20  # 序列长度
    batch_size: int = 32  # 批次大小
    learning_rate: float = 0.001  # 学习率
    num_epochs: int = 100  # 训练轮数
    early_stopping_patience: int = 10  # 早停耐心值

    # 数据预处理配置
    scaler_type: str = "robust"  # 标准化类型: standard/robust
    feature_selection_ratio: float = 0.8  # 特征选择比例

    # 模型保存配置
    model_save_dir: str = "models/market_env"  # 模型保存目录
    model_version: str = "v1.0"  # 模型版本


@dataclass
class ModelMetrics:
    """模型评估指标"""

    silhouette_score: float  # 轮廓系数
    calinski_harabasz_score: float  # CH指数
    inertia: float  # 簇内平方和
    transformer_loss: float  # Transformer损失
    accuracy: float  # 分类准确率
    training_time: float  # 训练时间（秒）
    timestamp: datetime  # 时间戳


class MarketDataset(Dataset):
    """市场数据集"""

    def __init__(
        self,
        features: np.ndarray,
        labels: np.ndarray | None = None,
        sequence_length: int = 20,
    ) -> None:
        self.features = features
        self.labels = labels
        self.sequence_length = sequence_length

        # 创建序列
        self.sequences = []
        self.sequence_labels = []

        for i in range(len(features) - sequence_length + 1):
            seq = features[i : i + sequence_length]
            self.sequences.append(seq)

            if labels is not None:
                # 使用序列最后一个标签作为目标
                self.sequence_labels.append(labels[i + sequence_length - 1])

    def __len__(self) -> int:
        return len(self.sequences)

    def __getitem__(self, idx: int) -> torch.Tensor | tuple[torch.Tensor, torch.Tensor]:
        sequence = torch.FloatTensor(self.sequences[idx])

        if self.labels is not None:
            label = torch.LongTensor([self.sequence_labels[idx]])
            return sequence, label.squeeze()  # 移除多余的维度
        return sequence


class TransformerClassifier(nn.Module):
    """Transformer分类器"""

    def __init__(
        self,
        input_dim: int,
        num_classes: int,
        config: ModelConfig,
    ) -> None:
        super().__init__()

        self.input_dim = input_dim
        self.num_classes = num_classes
        self.config = config

        # 输入投影层
        self.input_projection = nn.Linear(input_dim, config.d_model)

        # 位置编码
        self.pos_encoding = self._create_positional_encoding(
            config.sequence_length,
            config.d_model,
        )

        # Transformer编码器
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=config.d_model,
            nhead=config.nhead,
            dim_feedforward=config.dim_feedforward,
            dropout=config.dropout,
            batch_first=True,
        )

        self.transformer = nn.TransformerEncoder(
            encoder_layer,
            num_layers=config.num_layers,
        )

        # 分类头
        self.classifier = nn.Sequential(
            nn.Linear(config.d_model, config.d_model // 2),
            nn.ReLU(),
            nn.Dropout(config.dropout),
            nn.Linear(config.d_model // 2, num_classes),
        )

        # 初始化权重
        self._init_weights()

    def _create_positional_encoding(self, max_len: int, d_model: int) -> torch.Tensor:
        """创建位置编码"""
        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)

        div_term = torch.exp(
            torch.arange(0, d_model, 2).float() * (-np.log(10000.0) / d_model),
        )

        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)

        return pe.unsqueeze(0)

    def _init_weights(self):
        """初始化权重"""
        for module in self.modules():
            if isinstance(module, nn.Linear):
                nn.init.xavier_uniform_(module.weight)
                if module.bias is not None:
                    nn.init.zeros_(module.bias)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """前向传播"""
        batch_size, seq_len, _ = x.shape

        # 输入投影
        x = self.input_projection(x)

        # 添加位置编码
        x = x + self.pos_encoding[:, :seq_len, :].to(x.device)

        # Transformer编码
        x = self.transformer(x)

        # 使用最后一个时间步的输出进行分类
        x = x[:, -1, :]

        # 分类
        output = self.classifier(x)

        return output


class IMarketEnvModel(ABC):
    """市场环境模型接口"""

    @abstractmethod
    def train(
        self,
        features: np.ndarray,
        labels: np.ndarray | None = None,
    ) -> ModelMetrics:
        """训练模型"""

    @abstractmethod
    def predict(self, features: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """预测"""

    @abstractmethod
    def save_model(self, filepath: str) -> None:
        """保存模型"""

    @abstractmethod
    def load_model(self, filepath: str) -> None:
        """加载模型"""

    @abstractmethod
    def get_model_info(self) -> JsonDict:
        """获取模型信息"""


class KMeansTransformerModel(IMarketEnvModel):
    """KMeans+Transformer组合模型"""

    def __init__(self, config: ModelConfig | None = None) -> None:
        self.config = config or ModelConfig()

        # 模型组件
        self.kmeans: KMeans | None = None
        self.transformer: TransformerClassifier | None = None
        self.scaler: Scaler | None = None

        # 训练状态
        self.is_trained = False
        self.feature_names: list[str] = []
        self.label_mapping: dict[int, MarketEnvironment] = {}
        self.metrics: ModelMetrics | None = None
        self.input_dim: int | None = None

        # 设备
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        logger.info("使用设备: %s", self.device)

    def train(
        self,
        features: np.ndarray,
        labels: np.ndarray | None = None,
    ) -> ModelMetrics:
        """训练模型"""
        start_time = datetime.now()

        try:
            # 数据预处理
            processed_features = self._preprocess_features(features)

            # 第一阶段：KMeans聚类
            logger.info("开始KMeans聚类训练...")
            kmeans_labels = self._train_kmeans(processed_features)

            # 第二阶段：Transformer分类
            logger.info("开始Transformer分类训练...")
            transformer_loss, accuracy = self._train_transformer(
                processed_features,
                kmeans_labels,
            )

            # 计算评估指标
            metrics = self._calculate_metrics(
                processed_features,
                kmeans_labels,
                transformer_loss,
                accuracy,
            )

            # 记录训练时间
            training_time = (datetime.now() - start_time).total_seconds()
            metrics.training_time = training_time

            self.metrics = metrics
            self.is_trained = True

            logger.info("模型训练完成，用时: %.2f秒", training_time)
            logger.info("轮廓系数: %.4f", metrics.silhouette_score)
            logger.info("Transformer准确率: %.4f", metrics.accuracy)

            return metrics

        except MARKET_ENV_MODEL_RECOVERABLE_EXCEPTIONS as e:
            logger.error("模型训练失败: %s", e)
            raise

    def _preprocess_features(self, features: np.ndarray) -> np.ndarray:
        """预处理特征"""
        # 初始化标准化器
        if self.config.scaler_type == "standard":
            self.scaler = StandardScaler()
        else:
            self.scaler = RobustScaler()

        # 标准化
        scaler = self.scaler
        if scaler is None:
            raise RuntimeError("Scaler is not initialized")
        processed_features = scaler.fit_transform(features)

        # 处理异常值
        processed_features = np.clip(processed_features, -5, 5)

        return processed_features

    def _train_kmeans(self, features: np.ndarray) -> np.ndarray:
        """训练KMeans模型"""
        self.kmeans = KMeans(
            n_clusters=self.config.n_clusters,
            random_state=self.config.kmeans_random_state,
            max_iter=self.config.kmeans_max_iter,
            n_init=10,
        )

        kmeans = self.kmeans
        if kmeans is None:
            raise RuntimeError("KMeans is not initialized")
        labels = kmeans.fit_predict(features)

        # 创建标签映射
        unique_labels = np.unique(labels)
        market_envs = list(MarketEnvironment)
        self.label_mapping = {
            int(label): market_envs[label % len(market_envs)] for label in unique_labels
        }

        return labels

    def _train_transformer(
        self,
        features: np.ndarray,
        labels: np.ndarray,
    ) -> tuple[float, float]:
        """训练Transformer模型"""
        # 创建数据集
        dataset = MarketDataset(
            features,
            labels,
            self.config.sequence_length,
        )

        # 数据不足时不训练 Transformer：保留 KMeans 聚类 + one-hot 概率兜底（predict 已支持）
        if len(dataset) < 2:
            logger.warning(
                "训练数据序列不足（dataset_len=%s, sequence_length=%s），跳过 Transformer 训练，回退到 KMeans one-hot 概率。",
                len(dataset),
                self.config.sequence_length,
            )
            self.input_dim = features.shape[1]
            self.transformer = None
            return 0.0, 0.0

        # 数据分割
        train_size = int(0.8 * len(dataset))
        val_size = len(dataset) - train_size
        if train_size <= 0:
            logger.warning(
                "训练数据不足以分割训练集（dataset_len=%s），跳过 Transformer 训练，回退到 KMeans one-hot 概率。",
                len(dataset),
            )
            self.input_dim = features.shape[1]
            self.transformer = None
            return 0.0, 0.0

        train_dataset, val_dataset = torch.utils.data.random_split(
            dataset,
            [train_size, val_size],
        )

        # 创建数据加载器
        train_loader = DataLoader(
            train_dataset,
            batch_size=self.config.batch_size,
            shuffle=True,
        )

        val_loader = DataLoader(
            val_dataset,
            batch_size=self.config.batch_size,
            shuffle=False,
        )

        # 初始化模型 - 保存input_dim到实例变量
        self.input_dim = features.shape[1]
        num_classes = self.config.n_clusters

        self.transformer = TransformerClassifier(
            self.input_dim,
            num_classes,
            self.config,
        ).to(self.device)

        # 优化器和损失函数
        transformer = self.transformer
        if transformer is None:
            raise RuntimeError("Transformer model is not initialized")
        optimizer = optim.Adam(
            transformer.parameters(),
            lr=self.config.learning_rate,
        )

        criterion = nn.CrossEntropyLoss()

        # 训练循环
        best_val_loss = float("inf")
        patience_counter = 0

        for epoch in range(self.config.num_epochs):
            # 训练阶段
            train_loss = self._train_epoch(
                train_loader,
                optimizer,
                criterion,
            )

            # 验证阶段
            val_loss, val_accuracy = self._validate_epoch(
                val_loader,
                criterion,
            )

            # 早停检查
            if val_loss < best_val_loss:
                best_val_loss = val_loss
                patience_counter = 0
            else:
                patience_counter += 1

                if patience_counter >= self.config.early_stopping_patience:
                    logger.info("早停于第%s轮", epoch + 1)
                    break

            if (epoch + 1) % 10 == 0:
                logger.info(
                    "Epoch %s/%s, Train Loss: %.4f, Val Loss: %.4f, Val Acc: %.4f",
                    epoch + 1,
                    self.config.num_epochs,
                    train_loss,
                    val_loss,
                    val_accuracy,
                )

        return best_val_loss, val_accuracy

    def _train_epoch(
        self,
        train_loader: DataLoader,
        optimizer: optim.Optimizer,
        criterion: nn.Module,
    ) -> float:
        """训练一个epoch"""
        transformer = self.transformer
        if transformer is None:
            raise RuntimeError("Transformer model is not initialized")
        transformer.train()
        total_loss = 0

        for batch_features, batch_labels in train_loader:
            batch_features = batch_features.to(self.device)
            batch_labels = batch_labels.to(self.device)  # 移除squeeze()，因为已在dataset中处理

            optimizer.zero_grad()

            outputs = transformer(batch_features)
            loss = criterion(outputs, batch_labels)

            loss.backward()
            optimizer.step()

            total_loss += loss.item()

        return total_loss / len(train_loader)

    def _validate_epoch(
        self,
        val_loader: DataLoader,
        criterion: nn.Module,
    ) -> tuple[float, float]:
        """验证一个epoch"""
        transformer = self.transformer
        if transformer is None:
            raise RuntimeError("Transformer model is not initialized")
        transformer.eval()
        total_loss = 0
        correct = 0
        total = 0

        with torch.no_grad():
            for batch_features, batch_labels in val_loader:
                batch_features = batch_features.to(self.device)
                batch_labels = batch_labels.to(self.device)  # 移除squeeze()，因为已在dataset中处理

                outputs = transformer(batch_features)
                loss = criterion(outputs, batch_labels)

                total_loss += loss.item()

                _, predicted = torch.max(outputs.data, 1)
                total += batch_labels.size(0)
                correct += (predicted == batch_labels).sum().item()

        accuracy = correct / total
        avg_loss = total_loss / len(val_loader)

        return avg_loss, accuracy

    def _calculate_metrics(
        self,
        features: np.ndarray,
        labels: np.ndarray,
        transformer_loss: float,
        accuracy: float,
    ) -> ModelMetrics:
        """计算评估指标"""
        # KMeans指标
        silhouette = silhouette_score(features, labels)
        calinski_harabasz = calinski_harabasz_score(features, labels)
        kmeans = self.kmeans
        if kmeans is None:
            raise RuntimeError("KMeans is not initialized")
        inertia = kmeans.inertia_

        return ModelMetrics(
            silhouette_score=silhouette,
            calinski_harabasz_score=calinski_harabasz,
            inertia=inertia,
            transformer_loss=transformer_loss,
            accuracy=accuracy,
            training_time=0,  # 将在外部设置
            timestamp=datetime.now(),
        )

    def predict(self, features: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """预测"""
        if not self.is_trained:
            raise ValueError("模型尚未训练")

        try:
            # 预处理特征
            scaler = self.scaler
            if scaler is None:
                raise RuntimeError("Scaler is not initialized")
            processed_features = scaler.transform(features)
            processed_features = np.clip(processed_features, -5, 5)

            # KMeans预测
            kmeans = self.kmeans
            if kmeans is None:
                raise RuntimeError("KMeans is not initialized")
            kmeans_labels = kmeans.predict(processed_features)

            # Transformer预测（若未训练/数据不足，则退回到 KMeans soft 概率）
            #
            # Why:
            # - The old one-hot fallback makes downstream probabilities look like 1.0 almost always.
            # - Soft probs derived from distances are deterministic; business confidence is computed
            #   later from the two-axis MarketEnv read, not from the five-label max alone.
            if self.transformer is not None and len(processed_features) >= self.config.sequence_length:
                transformer_probs = self._predict_transformer(processed_features)
            else:
                try:
                    # distances: [n_samples, n_clusters]
                    distances = np.asarray(kmeans.transform(processed_features), dtype=float)
                    # Use a robust temperature to avoid overflow/underflow.
                    finite = distances[np.isfinite(distances)]
                    temp = float(np.median(finite)) if finite.size else 1.0
                    if not np.isfinite(temp) or temp <= 1e-12:
                        temp = 1.0
                    scores = np.exp(-distances / temp)
                    row_sums = scores.sum(axis=1, keepdims=True)
                    with np.errstate(divide="ignore", invalid="ignore"):
                        probs = scores / row_sums
                    if probs.shape != (len(processed_features), int(self.config.n_clusters)) or not np.isfinite(
                        probs
                    ).all():
                        raise ValueError("invalid soft probs from kmeans distances")
                    transformer_probs = probs
                except (RuntimeError, TypeError, ValueError, FloatingPointError, AttributeError):
                    # Last-resort deterministic fallback (should be rare)
                    transformer_probs = np.eye(self.config.n_clusters)[kmeans_labels]

            return kmeans_labels, transformer_probs

        except MARKET_ENV_MODEL_RECOVERABLE_EXCEPTIONS as e:
            logger.error("预测失败: %s", e)
            raise

    def _predict_transformer(self, features: np.ndarray) -> np.ndarray:
        """Transformer预测"""
        transformer = self.transformer
        if transformer is None:
            raise RuntimeError("Transformer model is not initialized")
        transformer.eval()

        # 创建数据集（无标签）
        dataset = MarketDataset(features, None, self.config.sequence_length)
        dataloader = DataLoader(dataset, batch_size=self.config.batch_size)

        predictions = []

        with torch.no_grad():
            for batch_features in dataloader:
                batch_features = batch_features.to(self.device)
                outputs = transformer(batch_features)
                probs = torch.softmax(outputs, dim=1)
                predictions.append(probs.cpu().numpy())

        return np.vstack(predictions)

    def save_model(self, filepath: str) -> None:
        """保存模型"""
        if not self.is_trained:
            raise ValueError("模型尚未训练，无法保存")

        try:
            save_path = Path(filepath)
            save_path.parent.mkdir(parents=True, exist_ok=True)

            # 保存模型状态
            model_state = {
                "config": asdict(self.config),
                "kmeans": self.kmeans,
                "scaler": self.scaler,
                "label_mapping": self.label_mapping,
                "feature_names": self.feature_names,
                "input_dim": self.input_dim,  # 使用实例变量保存的input_dim
                "metrics": self._serialize_metrics(self.metrics) if self.metrics else None,
                "is_trained": self.is_trained,
                "timestamp": datetime.now().isoformat(),
            }

            # 保存Transformer模型
            if self.transformer is not None:
                model_state["transformer_state_dict"] = self.transformer.state_dict()

            # 保存到文件
            with open(filepath, "wb") as f:
                pickle.dump(model_state, f)

            logger.info("模型已保存到: %s", filepath)

        except MARKET_ENV_MODEL_RECOVERABLE_EXCEPTIONS as e:
            logger.error("模型保存失败: %s", e)
            raise

    def load_model(self, filepath: str) -> None:
        """加载模型"""
        try:
            with _torch_pickle_cpu_map_location():
                with open(filepath, "rb") as f:
                    model_state = pickle.load(f)

            # 恢复配置
            self.config = ModelConfig(**model_state["config"])

            # 恢复模型组件
            self.kmeans = model_state["kmeans"]
            self.scaler = model_state["scaler"]
            self.label_mapping = model_state["label_mapping"]
            self.feature_names = model_state["feature_names"]
            self.is_trained = model_state["is_trained"]

            # 恢复指标
            if model_state["metrics"]:
                self.metrics = self._deserialize_metrics(model_state["metrics"])

            # 恢复Transformer模型
            if "transformer_state_dict" in model_state:
                input_dim = model_state.get("input_dim")
                if input_dim is None:
                    # 向后兼容：如果没有保存input_dim，尝试从feature_names推导
                    input_dim = len(self.feature_names) if self.feature_names else 64

                self.input_dim = cast(int, input_dim)  # 保存到实例变量
                num_classes = self.config.n_clusters

                self.transformer = TransformerClassifier(
                    cast(int, input_dim),
                    num_classes,
                    self.config,
                ).to(self.device)

                transformer = self.transformer
                if transformer is None:
                    raise RuntimeError("Transformer model is not initialized")
                transformer.load_state_dict(model_state["transformer_state_dict"])

            logger.info("模型已从 %s 加载", filepath)

        except MARKET_ENV_MODEL_RECOVERABLE_EXCEPTIONS as e:
            logger.error("模型加载失败: %s", e)
            raise

    def get_model_info(self) -> JsonDict:
        """获取模型信息"""
        info: JsonDict = {
            "model_type": "KMeansTransformerModel",
            "version": self.config.model_version,
            "is_trained": self.is_trained,
            "config": asdict(self.config),
            "device": str(self.device),
        }

        if self.metrics:
            info["metrics"] = asdict(self.metrics)

        if self.feature_names:
            info["feature_names"] = self.feature_names
            info["num_features"] = len(self.feature_names)
            info["feature_count"] = len(self.feature_names)  # 添加feature_count字段

        if self.input_dim is not None:
            info["input_dim"] = self.input_dim
            if not self.feature_names:
                info["feature_count"] = self.input_dim  # 如果没有feature_names，使用input_dim

        if self.label_mapping:
            info["label_mapping"] = {str(k): v.value for k, v in self.label_mapping.items()}
            info["cluster_count"] = len(self.label_mapping)  # 添加cluster_count字段

        return info

    def _serialize_metrics(self, metrics: ModelMetrics) -> JsonDict:
        """序列化metrics对象"""
        metrics_dict: JsonDict = dict(asdict(metrics))
        metrics_dict["timestamp"] = metrics.timestamp.isoformat()
        return metrics_dict

    def _deserialize_metrics(self, metrics_data: Mapping[str, object]) -> ModelMetrics:
        """反序列化metrics对象"""
        timestamp_value = metrics_data["timestamp"]
        if not isinstance(timestamp_value, str):
            raise TypeError("metrics timestamp must be a string")
        return ModelMetrics(
            silhouette_score=_float_metric(metrics_data, "silhouette_score"),
            calinski_harabasz_score=_float_metric(metrics_data, "calinski_harabasz_score"),
            inertia=_float_metric(metrics_data, "inertia"),
            transformer_loss=_float_metric(metrics_data, "transformer_loss"),
            accuracy=_float_metric(metrics_data, "accuracy"),
            training_time=_float_metric(metrics_data, "training_time"),
            timestamp=datetime.fromisoformat(timestamp_value),
        )
