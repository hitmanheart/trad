import logging

from typing import Any, Dict, Optional

import torch

from torch import nn
from torch.utils.data import DataLoader

logger = logging.getLogger(__name__)

class ModelTrainer:
    """模型训练器基类，提供通用的训练和验证逻辑。"""
    
    def __init__(self, model: nn.Module, device: str = 'cpu'):
        """
        初始化训练器。
        
        Args:
            model: 待训练的 PyTorch 模型。
            device: 训练设备 ('cpu' 或 'cuda')。
        """
        self.model = model.to(device)
        self.device = device
        self.best_val_loss = float('inf')
    
    def train_epoch(self, train_loader: DataLoader, optimizer, criterion) -> float:
        """
        训练一个 epoch。
        
        Args:
            train_loader: 训练数据加载器。
            optimizer: 优化器。
            criterion: 损失函数。
        
        Returns:
            该 epoch 的平均训练损失。
        """
        self.model.train()
        total_loss = 0.0
        for batch_idx, (data, target) in enumerate(train_loader):
            data, target = data.to(self.device), target.to(self.device)
            optimizer.zero_grad()
            output = self.model(data)
            loss = criterion(output, target)
            loss.backward()
            optimizer.step()
            total_loss += loss.item()
        
        avg_loss = total_loss / len(train_loader)
        logger.info(f"Train Epoch: Average loss: {avg_loss:.6f}")
        return avg_loss
    
    def validate_epoch(self, val_loader: DataLoader, criterion) -> float:
        """
        验证一个 epoch。
        
        Args:
            val_loader: 验证数据加载器。
            criterion: 损失函数。
        
        Returns:
            该 epoch 的平均验证损失。
        """
        self.model.eval()
        total_loss = 0.0
        with torch.no_grad():
            for data, target in val_loader:
                data, target = data.to(self.device), target.to(self.device)
                output = self.model(data)
                loss = criterion(output, target)
                total_loss += loss.item()
        
        avg_loss = total_loss / len(val_loader)
        logger.info(f"Validation: Average loss: {avg_loss:.6f}")
        return avg_loss
    
    def train(self, train_loader: DataLoader, val_loader: DataLoader,
              optimizer, criterion, epochs: int,
              save_best: bool = True, save_path: Optional[str] = None) -> Dict[str, Any]:
        """
        执行完整的训练循环。
        
        Args:
            train_loader: 训练数据加载器。
            val_loader: 验证数据加载器。
            optimizer: 优化器。
            criterion: 损失函数。
            epochs: 训练轮数。
            save_best: 是否保存验证损失最低的模型。
            save_path: 保存最佳模型的路径（如果 save_best 为 True）。
        
        Returns:
            包含训练历史的字典。
        """
        history = {'train_loss': [], 'val_loss': []}
        
        for epoch in range(1, epochs + 1):
            logger.info(f"Epoch {epoch}/{epochs}")
            
            train_loss = self.train_epoch(train_loader, optimizer, criterion)
            val_loss = self.validate_epoch(val_loader, criterion)
            
            history['train_loss'].append(train_loss)
            history['val_loss'].append(val_loss)
            
            # 保存最佳模型
            if save_best and val_loss < self.best_val_loss:
                self.best_val_loss = val_loss
                if save_path:
                    torch.save(self.model.state_dict(), save_path)
                    logger.info(f"Best model saved to {save_path} (val_loss: {val_loss:.6f})")
        
        return history
