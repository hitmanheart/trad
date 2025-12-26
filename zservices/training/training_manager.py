# 文件路径: zservices/training/training_manager.py
# 文件名: training_manager.py
# 主要功能: 桥接到 strategies.training_manager.TrainingManager，兼容旧导入路径。

from strategies.training_manager import TrainingManager  # noqa: F401

__all__ = ["TrainingManager"]
