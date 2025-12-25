import logging
from datetime import datetime
from typing import Any

import torch  # type: ignore
from torch import nn
from torch.utils.data import DataLoader

from strategies.ai_traders.model_persistence_manager import get_model_persistence_manager

from .model_trainer import ModelTrainer

logger = logging.getLogger(__name__)


class ModelTrainerAdapter:
    """ModelTrainer的适配器类

    为news/ml/ModelTrainer提供统一模型操作和管理的全局适配接口，
    支持兼容性和异常容错的同时作用新的统一训练引擎架构。
    """

    def __init__(
        self,
        model: nn.Module,
        criterion: nn.Module,
        optimizer: torch.optim.Optimizer,  # type: ignore
        device: str = "cpu",
        trainer_id: str | None = None,
    ):
        """初始化ModelTrainer适配器。
        Args:
            model: PyTorch模型
            criterion: 损失函数
            optimizer: 优化器
            device: 设备
            trainer_id: 训练器ID，如果为None则自动生成
        """
        # 初始化ModelTrainer实例
        self._trainer: Any = ModelTrainer(model, device)
        self._criterion: nn.Module = criterion
        self._optimizer: torch.optim.Optimizer = optimizer  # type: ignore

        # 设置训练器ID
        self.trainer_id: str = (
            trainer_id or f"news_ml_trainer_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )

        # 初始化模型管理器实例
        self._model_manager = get_model_persistence_manager()

        # 训练配置
        self.training_config: dict[str, Any] = {
            "device": device,
            "model_type": type(model).__name__,
            "optimizer_type": type(optimizer).__name__,
            "criterion_type": type(criterion).__name__,
            "training_mode": "sl",  # supervised learning
            "version": "1.0.0",
        }

        logger.info(f"初始化ModelTrainer适配器: {self.trainer_id}")

    @property
    def model(self) -> nn.Module:
        """获取模型"""
        return self._trainer.model

    @property
    def criterion(self) -> nn.Module:
        """获取损失函数"""
        return self._criterion

    @property
    def optimizer(self) -> torch.optim.Optimizer:  # type: ignore
        """获取优化器"""
        return self._optimizer

    @property
    def device(self) -> str:
        """获取设备"""
        return self._trainer.device

    @property
    def training_history(self) -> dict[str, list[float]]:
        """获取训练历史"""
        return getattr(self._trainer, "training_history", {"train_loss": [], "val_loss": []})

    def train_epoch(self, train_loader: DataLoader, epoch: int) -> float:
        """训练一个epoch。
        Args:
            train_loader: 训练数据加载器
            epoch: 当前epoch数
        Returns:
            float: 平均训练损失
        """
        return self._trainer.train_epoch(train_loader, self._optimizer, self._criterion)

    def validate_epoch(self, val_loader: DataLoader, epoch: int) -> float:
        """验证一个epoch。
        Args:
            val_loader: 验证数据加载器
            epoch: 当前epoch数
        Returns:
            float: 平均验证损失
        """
        return self._trainer.validate_epoch(val_loader, self._criterion)

    def train(
        self,
        train_loader: DataLoader,
        val_loader: DataLoader,
        num_epochs: int,
        save_path: str | None = None,
        model_id: str | None = None,
        auto_save: bool = True,
        save_best_only: bool = True,
        patience: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """执行完整的训练流程。
        Args:
            train_loader: 训练数据加载器
            val_loader: 验证数据加载器
            num_epochs: 训练轮数
            save_path: 保存路径，如果指定则优先使用model_id
            model_id: 模型ID，如果为None则自动生成
            auto_save: 是否自动保存最佳模型
            save_best_only: 是否只保存最佳模型
            patience: 早停耐心值
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 训练结果

        """
        logger.info(f"开始训练: {self.trainer_id}, epochs={num_epochs}")

        # 更新训练配置
        config_update: dict[str, Any] = {
            "num_epochs": num_epochs,
            "auto_save": auto_save,
            "save_best_only": save_best_only,
            "patience": patience,
        }
        config_update.update(kwargs)
        self.training_config.update(config_update)

        best_val_loss = float("inf")
        best_epoch = 0
        patience_counter = 0
        epoch = 0  # 初始化epoch变量
        train_loss = 0.0  # 初始化train_loss变量
        val_loss = 0.0  # 初始化val_loss变量

        # 训练循环
        for epoch in range(num_epochs):
            # 训练一个epoch
            train_loss = self.train_epoch(train_loader, epoch)

            # 验证一个epoch
            val_loss = self.validate_epoch(val_loader, epoch)

            logger.info(
                f"Epoch {epoch + 1}/{num_epochs} - "
                f"Train Loss: {train_loss:.6f}, Val Loss: {val_loss:.6f}",
            )

            # 检查是否为最佳模型
            is_best = val_loss < best_val_loss
            if is_best:
                best_val_loss = val_loss
                best_epoch = epoch
                patience_counter = 0

                # 自动保存最佳模型
                if auto_save and (not save_best_only or is_best):
                    try:
                        save_model_id = model_id or f"{self.trainer_id}_epoch_{epoch + 1}"
                        self.save_model(
                            model_id=save_model_id,
                            training_metrics={
                                "train_loss": train_loss,
                                "val_loss": val_loss,
                                "best_val_loss": best_val_loss,
                                "epoch": epoch + 1,
                            },
                            is_production=False,
                            tags=["auto_save", "best_model" if is_best else "checkpoint"],
                        )
                        logger.info(f"模型已自动保存: {save_model_id}")
                    except Exception as e:
                        logger.warning(f"模型自动保存失败: {e}")
            else:
                patience_counter += 1

            # 早停检查
            if patience and patience_counter >= patience:
                logger.info(f"早停触发: 验证损失在{patience} 个epoch无改善")
                break

        # 返回训练结果
        training_result: dict[str, Any] = {
            "trainer_id": self.trainer_id,
            "total_epochs": epoch + 1,
            "best_epoch": best_epoch + 1,
            "best_val_loss": best_val_loss,
            "final_train_loss": train_loss,
            "final_val_loss": val_loss,
            "training_history": self.training_history,
            "early_stopped": patience_counter >= patience if patience else False,
        }

        logger.info(
            f"训练完成: {self.trainer_id}, "
            f"最佳验证损失: {best_val_loss:.6f} (epoch {best_epoch + 1})",
        )
        return training_result

    def save_model(
        self,
        model_id: str,
        training_metrics: dict[str, float] | None = None,
        validation_metrics: dict[str, float] | None = None,
        test_metrics: dict[str, float] | None = None,
        tags: list[str] | None = None,
        description: str | None = None,
        is_production: bool = False,
        **kwargs: Any,
    ) -> str:
        """保存模型及相关的元数据。
        Args:
            model_id: 模型ID
            training_metrics: 训练指标
            validation_metrics: 验证指标
            test_metrics: 测试指标
            tags: 标签
            description: 描述
            is_production: 是否为生产模型
            **kwargs: 其他参数

        Returns:
            str: 保存路径或标识符

        """
        try:
            result = self._model_manager.save_model(
                model=self.model,
                model_id=model_id,
                trainer_id=self.trainer_id,
                trainer_class=self.__class__.__name__,
                training_config=self.training_config,
                training_metrics=training_metrics or {},
                training_history=self.training_history,
                validation_metrics=validation_metrics or {},
                test_metrics=test_metrics or {},
                tags=tags or [],
                description=description,
                is_production=is_production,
            )

            logger.info(f"模型保存成功: {model_id}")
            return result

        except Exception as e:
            logger.error(f"模型保存失败: {model_id}, 错误: {e}")
            raise

    def load_model(
        self,
        model_id: str,
        device: str | None = None,
    ) -> tuple[nn.Module, dict[str, Any]]:
        """加载模型及相关元数据。
        Args:
            model_id: 模型ID
            device: 目标设备

        Returns:
            Tuple[nn.Module, Dict[str, Any]]: 模型对象和参数数据

        """
        try:
            model, metadata = self._model_manager.load_model(
                model_id=model_id,
                model_class=nn.Module,
                device=device or self.device,
            )

            # 更新当前模型
            self._trainer.model = model.to(self.device)  # type: ignore

            logger.info(f"模型加载成功: {model_id}")
            return model, metadata.to_dict()

        except Exception as e:
            logger.error(f"模型加载失败: {model_id}, 错误: {e}")
            raise

    def list_models(
        self,
        training_mode: str | None = None,
        tags: list[str] | None = None,
        is_production: bool | None = None,
    ) -> dict[str, dict[str, Any]]:
        """列出模型。
        Args:
            training_mode: 训练模式过滤
            tags: 标签过滤
            is_production: 是否生产模型过滤

        Returns:
            Dict[str, Dict[str, Any]]: 模型信息

        """
        try:
            models_metadata = self._model_manager.list_models(
                trainer_id=self.trainer_id,
                training_mode=training_mode,
                tags=tags,
                is_production=is_production,
            )

            # 转换为标准格式
            result: dict[str, dict[str, Any]] = {}
            for model_id, metadata in models_metadata.items():
                result[model_id] = metadata.to_dict()

            return result

        except Exception as e:
            logger.error(f"列出模型失败: {e}")
            return {}

    def delete_model(self, model_id: str) -> bool:
        """删除模型。
        Args:
            model_id: 模型ID

        Returns:
            bool: 删除是否成功

        """
        try:
            return self._model_manager.delete_model(model_id)
        except Exception as e:
            logger.error(f"删除模型失败: {model_id}, 错误: {e}")
            return False

    def cleanup_old_models(self, keep_count: int = 5) -> int:
        """清理旧模型。
        Args:
            keep_count: 保留模型数量
        Returns:
            int: 清理的模型数量
        """
        try:
            return self._model_manager.cleanup_old_models(
                trainer_id=self.trainer_id,
                keep_count=keep_count,
                keep_production=True,
            )
        except Exception as e:
            logger.error(f"清理旧模型失败: {e}")
            return 0

    def get_model_info(self, model_id: str) -> dict[str, Any] | None:
        """获取模型详细信息。
        Args:
            model_id: 模型ID

        Returns:
            Optional[Dict[str, Any]]: 模型信息

        """
        try:
            metadata = self._model_manager.get_model_info(model_id)
            return metadata.to_dict() if metadata else None
        except Exception as e:
            logger.error(f"获取模型信息失败: {model_id}, 错误: {e}")
            return None


# 辅助函数
def create_model_trainer_adapter(
    model: nn.Module,
    criterion: nn.Module,
    optimizer: torch.optim.Optimizer,  # type: ignore
    device: str = "cpu",
    trainer_id: str | None = None,
) -> ModelTrainerAdapter:
    """创建ModelTrainer适配器的辅助函数。
    Args:
        model: PyTorch模型
        criterion: 损失函数
        optimizer: 优化器
        device: 设备
        trainer_id: 训练器ID

    Returns:
        ModelTrainerAdapter: 适配器实例

    """
    return ModelTrainerAdapter(
        model=model,
        criterion=criterion,
        optimizer=optimizer,
        device=device,
        trainer_id=trainer_id,
    )
