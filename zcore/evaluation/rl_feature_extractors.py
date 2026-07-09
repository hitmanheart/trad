"""RL特征提取器模块

本模块定义了强化学习中使用的自定义特征提取器，
融合111目录的优秀设计，支持时序数据的深度特征提取。
"""

import torch
from gymnasium import spaces
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor
from torch import nn

ObservationSpace = spaces.Space[object]


def _observation_shape(observation_space: ObservationSpace) -> tuple[int, ...]:
    """Return a concrete observation shape required by the feature extractors."""
    shape = observation_space.shape
    if shape is None:
        raise ValueError("observation_space.shape is required")
    return tuple(int(item) for item in shape)


class ConvLSTMFeatureExtractor(BaseFeaturesExtractor):
    """时序数据的卷积-LSTM特征提取器

    融合111目录中TrendTrader的ConvLSTMFeatureExtractor设计，
    结合1D卷积层和LSTM层来捕获局部模式和时序依赖关系。

    主要特性：
    1. 支持多维度观测空间（1D/2D/3D）
    2. 1D卷积捕获局部特征模式
    3. LSTM捕获长期时序依赖
    4. 自适应处理不同输入维度

    Args:
        observation_space: 环境的观测空间
        features_dim: 提取的特征维度
        conv_channels: 卷积层输出通道数
        lstm_hidden_size: LSTM隐藏层大小
        lstm_num_layers: LSTM层数

    """

    def __init__(
        self,
        observation_space: ObservationSpace,
        features_dim: int = 128,
        conv_channels: int = 32,
        lstm_hidden_size: int = 64,
        lstm_num_layers: int = 2,
    ) -> None:
        super().__init__(observation_space, features_dim)
        self.observation_space = observation_space
        self.conv_channels = conv_channels
        self.lstm_hidden_size = lstm_hidden_size
        self.lstm_num_layers = lstm_num_layers
        shape = _observation_shape(observation_space)

        # 处理不同维度的observation_space
        if len(shape) == 1:
            # 1维observation_space: (feature_dim,) - 直接使用全连接层
            feature_size = shape[0]
            self.fc = nn.Linear(feature_size, features_dim)
            self.use_conv_lstm = False
        elif len(shape) == 2:
            # 2维observation_space: (window_size, feature_dim)
            self._window_size, feature_size = shape[0], shape[1]
            self._setup_conv_lstm_layers(feature_size, features_dim)
            self.use_conv_lstm = True
        else:
            # 3维observation_space: (batch_size, window_size, feature_dim)
            self._window_size, feature_size = shape[1], shape[2]
            self._setup_conv_lstm_layers(feature_size, features_dim)
            self.use_conv_lstm = True

    def _setup_conv_lstm_layers(self, feature_size: int, features_dim: int) -> None:
        """设置卷积和LSTM层"""
        # 1D卷积层：捕获局部特征模式
        self.conv1 = nn.Conv1d(
            in_channels=feature_size,
            out_channels=self.conv_channels,
            kernel_size=3,
            padding=1,
        )
        self.relu = nn.ReLU()

        # LSTM层：捕获时序依赖关系
        self.lstm = nn.LSTM(
            input_size=self.conv_channels,
            hidden_size=self.lstm_hidden_size,
            num_layers=self.lstm_num_layers,
            batch_first=True,
            dropout=0.1 if self.lstm_num_layers > 1 else 0,
        )

        # 全连接层：输出最终特征
        self.fc = nn.Linear(self.lstm_hidden_size, features_dim)

    def forward(self, observations: torch.Tensor) -> torch.Tensor:
        """前向传播

        Args:
            observations: 输入观测数据
                - 1D: (batch_size, feature_dim) 或 (feature_dim,)
                - 2D: (batch_size, window_size, feature_dim) 或 (window_size, feature_dim)
                - 3D: (batch_size, window_size, feature_dim)

        Returns:
            提取的特征张量: (batch_size, features_dim)

        """
        # 处理1维输入：直接全连接
        if not self.use_conv_lstm:
            if observations.dim() == 1:
                observations = observations.unsqueeze(0)  # 添加batch维度
            return self.fc(observations)

        # 处理2D/3D输入：Conv1D + LSTM
        # 确保输入是3维的 (batch_size, window_size, feature_dim)
        if observations.dim() == 2:
            observations = observations.unsqueeze(0)  # 添加batch维度

        # 转换为Conv1d格式: (batch_size, feature_dim, window_size)
        x = observations.permute(0, 2, 1)

        # 1D卷积：提取局部特征
        x = self.relu(self.conv1(x))

        # 转换回LSTM格式: (batch_size, window_size, conv_channels)
        x = x.permute(0, 2, 1)

        # LSTM：捕获时序依赖
        lstm_out, _ = self.lstm(x)

        # 取最后时间步的输出
        last_step_out = lstm_out[:, -1, :]

        # 全连接层：输出最终特征
        features = self.fc(last_step_out)
        return features


class MultiScaleFeatureExtractor(BaseFeaturesExtractor):
    """多尺度特征提取器

    使用多个不同尺度的卷积核来捕获不同时间范围的特征，
    适用于需要同时关注短期和长期模式的交易场景。

    Args:
        observation_space: 环境的观测空间
        features_dim: 提取的特征维度
        kernel_sizes: 卷积核尺寸列表
        channels_per_scale: 每个尺度的通道数

    """

    def __init__(
        self,
        observation_space: ObservationSpace,
        features_dim: int = 128,
        kernel_sizes: list[int] | None = None,
        channels_per_scale: int = 16,
    ) -> None:
        super().__init__(observation_space, features_dim)

        if kernel_sizes is None:
            kernel_sizes = [3, 5, 7]  # 短期、中期、长期模式

        self.kernel_sizes = kernel_sizes
        self.channels_per_scale = channels_per_scale
        shape = _observation_shape(observation_space)

        # 处理输入维度
        if len(shape) == 1:
            raise ValueError("MultiScaleFeatureExtractor requires at least 2D input")
        if len(shape) == 2:
            self.window_size, self.feature_size = shape
        else:
            self.window_size, self.feature_size = (
                shape[1],
                shape[2],
            )

        # 创建多尺度卷积层
        self.conv_layers = nn.ModuleList()
        for kernel_size in kernel_sizes:
            conv = nn.Conv1d(
                in_channels=self.feature_size,
                out_channels=channels_per_scale,
                kernel_size=kernel_size,
                padding=kernel_size // 2,
            )
            self.conv_layers.append(conv)

        self.relu = nn.ReLU()

        # 全局平均池化和全连接层
        total_channels = len(kernel_sizes) * channels_per_scale
        self.global_avg_pool = nn.AdaptiveAvgPool1d(1)
        self.fc = nn.Linear(total_channels, features_dim)

    def forward(self, observations: torch.Tensor) -> torch.Tensor:
        """前向传播"""
        # 确保输入是3维的
        if observations.dim() == 2:
            observations = observations.unsqueeze(0)

        # 转换为Conv1d格式: (batch_size, feature_dim, window_size)
        x = observations.permute(0, 2, 1)

        # 多尺度卷积特征提取
        scale_features = []
        for conv_layer in self.conv_layers:
            scale_feat = self.relu(conv_layer(x))
            # 全局平均池化: (batch_size, channels, 1)
            pooled_feat = self.global_avg_pool(scale_feat)
            # 展平: (batch_size, channels)
            pooled_feat = pooled_feat.squeeze(-1)
            scale_features.append(pooled_feat)

        # 拼接所有尺度的特征
        combined_features = torch.cat(scale_features, dim=1)

        # 全连接层输出最终特征
        features = self.fc(combined_features)
        return features


class AttentionFeatureExtractor(BaseFeaturesExtractor):
    """注意力机制特征提取器

    使用自注意力机制来动态关注重要的时间步和特征，
    适用于需要灵活关注不同时间点的交易策略。

    Args:
        observation_space: 环境的观测空间
        features_dim: 提取的特征维度
        attention_heads: 注意力头数
        hidden_dim: 隐藏层维度

    """

    def __init__(
        self,
        observation_space: ObservationSpace,
        features_dim: int = 128,
        attention_heads: int = 4,
        hidden_dim: int = 64,
    ) -> None:
        super().__init__(observation_space, features_dim)
        shape = _observation_shape(observation_space)

        # 处理输入维度
        if len(shape) == 1:
            raise ValueError("AttentionFeatureExtractor requires at least 2D input")
        if len(shape) == 2:
            self.window_size, self.feature_size = shape
        else:
            self.window_size, self.feature_size = (
                shape[1],
                shape[2],
            )

        self.attention_heads = attention_heads
        self.hidden_dim = hidden_dim

        # 输入投影层
        self.input_projection = nn.Linear(self.feature_size, hidden_dim)

        # 多头自注意力层
        self.multihead_attention = nn.MultiheadAttention(
            embed_dim=hidden_dim,
            num_heads=attention_heads,
            batch_first=True,
        )

        # 层归一化
        self.layer_norm = nn.LayerNorm(hidden_dim)

        # 输出层
        self.output_projection = nn.Linear(hidden_dim, features_dim)

    def forward(self, observations: torch.Tensor) -> torch.Tensor:
        """前向传播"""
        # 确保输入是3维的
        if observations.dim() == 2:
            observations = observations.unsqueeze(0)

        # 输入投影: (batch_size, window_size, hidden_dim)
        x = self.input_projection(observations)

        # 自注意力机制
        attn_output, _ = self.multihead_attention(x, x, x)

        # 残差连接和层归一化
        x = self.layer_norm(x + attn_output)

        # 全局平均池化：对时间维度求平均
        # (batch_size, window_size, hidden_dim) -> (batch_size, hidden_dim)
        pooled_features = x.mean(dim=1)

        # 输出投影
        features = self.output_projection(pooled_features)
        return features


# 特征提取器注册表
FEATURE_EXTRACTOR_REGISTRY: dict[str, type[BaseFeaturesExtractor]] = {
    "ConvLSTMFeatureExtractor": ConvLSTMFeatureExtractor,
    "MultiScaleFeatureExtractor": MultiScaleFeatureExtractor,
    "AttentionFeatureExtractor": AttentionFeatureExtractor,
}


def get_feature_extractor_class(name: str) -> type[BaseFeaturesExtractor]:
    """根据名称获取特征提取器类

    Args:
        name: 特征提取器名称

    Returns:
        特征提取器类

    Raises:
        ValueError: 如果特征提取器名称不存在

    """
    if name not in FEATURE_EXTRACTOR_REGISTRY:
        available_extractors = list(FEATURE_EXTRACTOR_REGISTRY.keys())
        raise ValueError(f"Unknown feature extractor: {name}. Available: {available_extractors}")

    return FEATURE_EXTRACTOR_REGISTRY[name]


def create_feature_extractor(
    name: str,
    observation_space: ObservationSpace,
    features_dim: int = 128,
    **kwargs,
) -> BaseFeaturesExtractor:
    """创建特征提取器实例

    Args:
        name: 特征提取器名称
        observation_space: 观测空间
        features_dim: 特征维度
        **kwargs: 其他参数

    Returns:
        特征提取器实例

    """
    extractor_class = get_feature_extractor_class(name)
    return extractor_class(observation_space, features_dim, **kwargs)
