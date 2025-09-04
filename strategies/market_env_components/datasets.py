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

    def __getitem__(self, idx):
        # 提取上下文窗口和预测窗口
        context_end = idx + self.context_length
        prediction_end = context_end + self.prediction_length

        context = self.data[idx:context_end]
        prediction = self.data[context_end:prediction_end]

        # 转换为torch tensor
        context_tensor = torch.tensor(context.values, dtype=torch.float32)
        prediction_tensor = torch.tensor(prediction.values, dtype=torch.float32)

        return context_tensor, prediction_tensor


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
        context_end = idx + self.context_length
        prediction_end = context_end + self.prediction_length

        context = self.data.iloc[idx:context_end]
        prediction = self.data.iloc[context_end:prediction_end]

        # 转换为torch tensor
        context_tensor = torch.tensor(context.values, dtype=torch.float32)
        prediction_tensor = torch.tensor(prediction.values, dtype=torch.float32)

        return context_tensor, prediction_tensor


# 兼容旧接口：保留旧类名，但标注弃用
class Market15minDataset(MarketMinuteDataset):
    def __init__(self, *args, **kwargs):
        warnings.warn(
            "Market15minDataset 已弃用，请使用 MarketMinuteDataset 以支持通用分钟级频率。",
            DeprecationWarning,
            stacklevel=2,
        )
        super().__init__(*args, **kwargs)
