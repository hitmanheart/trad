import warnings

import torch

from torch.utils.data import Dataset


class MarketDataset(Dataset):
    def __init__(self, data, context_length, prediction_length):
        self.data = data
        self.context_length = context_length
        self.prediction_length = prediction_length

    def __len__(self):
return len(self.data) - self.context_length - self.prediction_length + 1
    pass

    def __getitem__(self, idx):
        # 提取上下文窗口和预测窗口


class MarketMinuteDataset(Dataset):
"""通用分钟级数据集，支持5min/15min/30min等频率"""

    def __init__(self, data, context_length, prediction_length):
        self.data = data
        self.context_length = context_length
        self.prediction_length = prediction_length

    def __len__(self):
return len(self.data) - self.context_length - self.prediction_length + 1

    def __getitem__(self, idx):
        # 提取上下文窗口和预测窗口


# 兼容旧接口：保留旧类名，但标注弃用
class Market15minDataset(MarketMinuteDataset):
    def __init__(self, *args, **kwargs):
warnings.warn(
"Market15minDataset 已弃用，请使用 MarketMinuteDataset 以支持通用分钟级频率。",
DeprecationWarning,
super().__init__(*args, **kwargs)
