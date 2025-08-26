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
        context = self.data[idx : idx + self.context_length]
        target = self.data[idx + self.context_length : idx + self.context_length + self.prediction_length]
        # 转换为PyTorch张量 (序列长度, 特征数)
        context = torch.tensor(context, dtype=torch.float32)
        target = torch.tensor(target, dtype=torch.float32)
        return context, target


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
        context = self.data[idx : idx + self.context_length]
        target = self.data[idx + self.context_length : idx + self.context_length + self.prediction_length]
        # 转换为PyTorch张量 (序列长度, 特征数)
        context = torch.tensor(context, dtype=torch.float32)
        target = torch.tensor(target, dtype=torch.float32)
        return context, target


# 兼容旧接口：保留旧类名
class Market15minDataset(MarketMinuteDataset):
    pass
