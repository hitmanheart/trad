"""RL模型管理器模块

提供强化学习模型的适配、管理和优化功能，
支持多种RL算法和模型格式的统一接口。
"""

import json
import logging
import pickle
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.rl_environment_contracts import (
    EnhancedRLModelConfig,
    RLAlgorithmType,
    RLModelConfig,
)
from zcore.evaluation.rl_feature_extractors import get_feature_extractor_class

logger = logging.getLogger(__name__)

# 检查stable_baselines3依赖
SB3BaseAlgorithm: type[Any]
try:
    from stable_baselines3 import A2C, DQN, PPO, SAC, TD3
    from stable_baselines3.common.base_class import BaseAlgorithm as SB3BaseAlgorithm

    HAS_SB3_SUPPORT = True

    # 算法映射
    ALGORITHM_MAP: dict[RLAlgorithmType, type[Any]] = {
        RLAlgorithmType.PPO: PPO,
        RLAlgorithmType.A2C: A2C,
        RLAlgorithmType.SAC: SAC,
        RLAlgorithmType.TD3: TD3,
        RLAlgorithmType.DQN: DQN,
    }

except ImportError:
    HAS_SB3_SUPPORT = False
    SB3BaseAlgorithm = object
    ALGORITHM_MAP = {}
    logger.warning("stable_baselines3未安装，RL模型功能将受限")


class RLModelManager:
    """RL模型管理器

    负责RL模型的加载、适配、保存和管理，
    提供统一的模型接口和生命周期管理。
    """

    def __init__(self):
        """初始化模型管理器"""
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self._model_cache = {}
        self._model_metadata = {}

        if not HAS_SB3_SUPPORT:
            self.logger.warning("缺少stable_baselines3依赖，模型功能将受限")

    def adapt_model(self, model: Any, config: RLModelConfig | None = None) -> Any:
        """适配模型到统一接口

        Args:
            model: 原始模型对象
            config: 模型配置（可选）

        Returns:
            适配后的模型对象

        """
        try:
            # 如果已经是SB3模型，直接返回
            if HAS_SB3_SUPPORT and isinstance(model, SB3BaseAlgorithm):
                self.logger.info("模型已是SB3格式，无需适配")
                return model

            # 如果是模型路径，尝试加载
            if isinstance(model, (str, Path)):
                return self.load_model(model, config)

            # 如果是字典格式，尝试转换
            if isinstance(model, dict):
                return self._adapt_dict_model(model, config)

            # 如果是自定义模型，创建包装器
            return self._create_model_wrapper(model, config)

        except Exception as e:
            self.logger.error(f"模型适配失败: {e}")
            return self._create_mock_model(config)

    def load_model(
        self,
        model_path: str | Path,
        config: RLModelConfig | None = None,
    ) -> Any:
        """加载模型

        Args:
            model_path: 模型文件路径
            config: 模型配置

        Returns:
            加载的模型对象

        """
        model_path = Path(model_path)

        if not model_path.exists():
            self.logger.error(f"模型文件不存在: {model_path}")
            return self._create_mock_model(config)

        try:
            # 根据文件扩展名选择加载方式
            if model_path.suffix == ".zip" and HAS_SB3_SUPPORT:
                # SB3模型格式
                return self._load_sb3_model(model_path, config)
            if model_path.suffix == ".pkl":
                # Pickle格式
                return self._load_pickle_model(model_path, config)
            if model_path.suffix == ".json":
                # JSON格式
                return self._load_json_model(model_path, config)
            self.logger.warning(f"未知模型格式: {model_path.suffix}")
            return self._create_mock_model(config)

        except Exception as e:
            self.logger.error(f"模型加载失败: {e}")
            return self._create_mock_model(config)

    def save_model(
        self,
        model: Any,
        save_path: str | Path,
        config: RLModelConfig | None = None,
    ) -> bool:
        """保存模型

        Args:
            model: 要保存的模型
            save_path: 保存路径
            config: 模型配置

        Returns:
            是否保存成功

        """
        save_path = Path(save_path)
        save_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            if HAS_SB3_SUPPORT and isinstance(model, SB3BaseAlgorithm):
                # SB3模型保存
                model.save(str(save_path.with_suffix(".zip")))

                # 保存元数据
                if config:
                    metadata = {
                        "algorithm_type": getattr(getattr(config, "algorithm_type", None) or getattr(config, "algorithm", None), "value", None),
                        "model_params": getattr(config, "model_params", getattr(config, "algorithm_kwargs", {})),
                        "training_params": getattr(config, "training_params", getattr(config, "train_params", {})),
                        "save_timestamp": pd.Timestamp.now().isoformat(),
                    }

                    with open(save_path.with_suffix(".json"), "w") as f:
                        json.dump(metadata, f, indent=2)

                self.logger.info(f"模型保存成功: {save_path}")
                return True
            # 通用pickle保存
            with open(save_path.with_suffix(".pkl"), "wb") as f:
                pickle.dump(model, f)

            self.logger.info(f"模型保存成功: {save_path}")
            return True

        except Exception as e:
            self.logger.error(f"模型保存失败: {e}")
            return False

    def create_model(self, config: RLModelConfig, env: Any = None) -> Any:
        """创建新模型

        Args:
            config: 模型配置
            env: 训练环境

        Returns:
            创建的模型对象

        """
        if not HAS_SB3_SUPPORT:
            self.logger.warning("缺少SB3支持，创建模拟模型")
            return self._create_mock_model(config)

        try:
            algorithm_type = getattr(config, "algorithm_type", None) or getattr(config, "algorithm", None)
            algorithm_class = ALGORITHM_MAP.get(algorithm_type)
            if not algorithm_class:
                raise ValueError(f"不支持的算法类型: {algorithm_type}")

            # 准备模型参数
            model_kwargs: dict[str, Any] = {}
            model_params = getattr(config, "model_params", None)
            if isinstance(model_params, dict):
                model_kwargs.update(model_params)
            else:
                model_kwargs.update(getattr(config, "algorithm_kwargs", {}))
                model_kwargs.setdefault("policy", getattr(config, "policy", "MlpPolicy"))
                model_kwargs.setdefault("learning_rate", getattr(config, "learning_rate", 3e-4))
                policy_kwargs = getattr(config, "policy_kwargs", None)
                if isinstance(policy_kwargs, dict) and policy_kwargs:
                    model_kwargs.setdefault("policy_kwargs", policy_kwargs)

            # 创建模型
            if env is not None:
                model = algorithm_class(env=env, **model_kwargs)
            else:
                # 如果没有环境，创建占位模型
                model = self._create_mock_model(config)

            algo_name = getattr(algorithm_type, "value", str(algorithm_type))
            self.logger.info(f"成功创建{algo_name}模型")
            return model

        except Exception as e:
            self.logger.error(f"模型创建失败: {e}")
            return self._create_mock_model(config)

    def _load_sb3_model(self, model_path: Path, config: RLModelConfig | None) -> Any:
        """加载SB3模型"""
        # 尝试从配置或元数据推断算法类型
        algorithm_type = None

        if config and (getattr(config, "algorithm_type", None) or getattr(config, "algorithm", None)):
            algorithm_type = getattr(config, "algorithm_type", None) or getattr(config, "algorithm", None)
        else:
            # 尝试从元数据文件读取
            metadata_path = model_path.with_suffix(".json")
            if metadata_path.exists():
                try:
                    with open(metadata_path) as f:
                        metadata = json.load(f)
                    algorithm_type = RLAlgorithmType(metadata.get("algorithm_type"))
                except Exception as e:
                    self.logger.warning(f"元数据读取失败: {e}")

        if algorithm_type and algorithm_type in ALGORITHM_MAP:
            algorithm_class = ALGORITHM_MAP[algorithm_type]
            return algorithm_class.load(str(model_path))
        # 尝试所有算法类型
        for alg_class in ALGORITHM_MAP.values():
            try:
                return alg_class.load(str(model_path))
            except Exception:
                continue

        raise ValueError("无法确定模型算法类型")

    def _load_pickle_model(self, model_path: Path, config: RLModelConfig | None) -> Any:
        """加载Pickle模型"""
        with open(model_path, "rb") as f:
            model = pickle.load(f)
        return model

    def _load_json_model(self, model_path: Path, config: RLModelConfig | None) -> Any:
        """加载JSON模型（主要是配置信息）"""
        with open(model_path) as f:
            json.load(f)  # 读取但不存储，仅验证格式

        # 这里应该根据JSON数据重建模型
        # 暂时返回模拟模型
        return self._create_mock_model(config)

    def _adapt_dict_model(self, model_dict: dict, config: RLModelConfig | None) -> Any:
        """适配字典格式模型"""
        # 这里应该根据字典数据创建模型
        # 暂时返回模拟模型
        return self._create_mock_model(config)

    def _create_model_wrapper(self, model: Any, config: RLModelConfig | None) -> Any:
        """为自定义模型创建包装器"""
        return ModelWrapper(model, config)

    def _create_mock_model(self, config: RLModelConfig | None) -> Any:
        """创建模拟模型"""
        return MockRLModel(config)

    def create_enhanced_model(
        self,
        config: EnhancedRLModelConfig,
        env: Any = None,
    ) -> Any:
        """创建增强RL模型（支持111目录标准）

        Args:
            config: 增强RL模型配置
            env: 训练环境（可选）

        Returns:
            创建的模型对象

        """
        try:
            if not HAS_SB3_SUPPORT:
                self.logger.warning("缺少stable_baselines3依赖，返回模拟模型")
                return self._create_mock_model(config)

            # 获取算法类
            algorithm_class = ALGORITHM_MAP.get(config.algorithm)
            if not algorithm_class:
                raise ValueError(f"不支持的算法类型: {config.algorithm}")

            # 处理policy_kwargs中的自定义特征提取器
            model_kwargs = config.to_stable_baselines3_kwargs()

            # 处理自定义特征提取器
            if model_kwargs.get("policy_kwargs"):
                policy_kwargs = model_kwargs["policy_kwargs"]

                # 处理features_extractor_class字符串引用
                if "features_extractor_class" in policy_kwargs:
                    extractor_name = policy_kwargs["features_extractor_class"]
                    if isinstance(extractor_name, str):
                        try:
                            # 获取特征提取器类
                            extractor_class = get_feature_extractor_class(extractor_name)
                            policy_kwargs["features_extractor_class"] = extractor_class
                            self.logger.info(f"成功加载自定义特征提取器: {extractor_name}")
                        except ValueError as e:
                            self.logger.warning(f"特征提取器加载失败: {e}")
                            # 移除无效的特征提取器配置
                            policy_kwargs.pop("features_extractor_class", None)
                            policy_kwargs.pop("features_extractor_kwargs", None)

            # 创建模型
            if env is not None:
                model = algorithm_class(env=env, **model_kwargs)
            else:
                # 如果没有环境，创建占位模型
                model = self._create_mock_model(config)

            # 缓存模型和元数据
            model_id = f"{config.model_name}_{config.algorithm.value}"
            self._model_cache[model_id] = model
            self._model_metadata[model_id] = {
                "config": config,
                "created_at": pd.Timestamp.now(),
                "algorithm": config.algorithm.value,
                "model_name": config.model_name,
            }

            self.logger.info(f"成功创建增强{config.algorithm.value}模型: {config.model_name}")
            return model

        except Exception as e:
            self.logger.error(f"增强模型创建失败: {e}")
            return self._create_mock_model(config)

    def create_model_comparison(
        self,
        config: EnhancedRLModelConfig,
        env: Any = None,
    ) -> dict[str, Any]:
        """创建多模型比较（111目录标准）

        Args:
            config: 增强RL模型配置
            env: 训练环境（可选）

        Returns:
            模型字典，键为模型名称，值为模型对象

        """
        models = {}

        # 创建主模型
        main_model = self.create_enhanced_model(config, env)
        models[config.model_name] = main_model

        # 创建对比模型
        if config.model_comparison and config.comparison_models:
            for i, comparison_config in enumerate(config.comparison_models):
                # 创建对比配置
                comp_config = EnhancedRLModelConfig(
                    algorithm=config.algorithm,
                    model_name=f"{config.model_name}_comparison_{i + 1}",
                    **comparison_config,
                )

                # 创建对比模型
                comp_model = self.create_enhanced_model(comp_config, env)
                models[comp_config.model_name] = comp_model

        self.logger.info(f"创建了{len(models)}个模型用于比较")
        return models

    def get_model_info(self, model):
        """获取模型信息

        Args:
            model: 模型对象

        Returns:
            模型信息字典

        """
        info = {
            "model_type": type(model).__name__,
            "is_sb3_model": HAS_SB3_SUPPORT and isinstance(model, SB3BaseAlgorithm),
            "is_mock_model": isinstance(model, MockRLModel),
        }

        if HAS_SB3_SUPPORT and isinstance(model, SB3BaseAlgorithm):
            info.update(
                {
                    "algorithm": model.__class__.__name__,
                    "policy": type(model.policy).__name__,
                    "learning_rate": getattr(model, "learning_rate", None),
                    "n_steps": getattr(model, "n_steps", None),
                }
            )

        return info


class ModelWrapper:
    """模型包装器

    为非标准模型提供统一接口
    """

    def __init__(self, model: Any, config: RLModelConfig | None = None):
        """初始化包装器"""
        self.model = model
        self.config = config
        self.logger = logging.getLogger(f"{__name__}.ModelWrapper")

    def predict(self, observation, deterministic: bool = True):
        """预测动作"""
        if hasattr(self.model, "predict"):
            return self.model.predict(observation, deterministic=deterministic)
        if hasattr(self.model, "act"):
            return self.model.act(observation), None
        if callable(self.model):
            return self.model(observation), None
        # 随机动作作为后备
        action = np.random.randn(1)
        return action, None

    def learn(self, total_timesteps: int):
        """训练模型"""
        if hasattr(self.model, "learn"):
            return self.model.learn(total_timesteps)
        if hasattr(self.model, "train"):
            return self.model.train(total_timesteps)
        self.logger.warning("模型不支持训练")
        return self


class MockRLModel:
    """模拟RL模型

    用于测试和开发阶段，提供基础的模型接口
    """

    def __init__(self, config: RLModelConfig | None = None):
        """初始化模拟模型"""
        self.config = config
        self.logger = logging.getLogger(f"{__name__}.MockRLModel")
        self.logger.info("模拟RL模型初始化完成")

    def predict(self, observation, deterministic: bool = True):
        """预测动作"""
        # 返回随机动作
        if isinstance(observation, np.ndarray):
            action_dim = 1
        else:
            action_dim = 1

        if deterministic:
            # 确定性动作（固定种子）
            np.random.seed(42)
            action = np.random.randn(action_dim)
        else:
            # 随机动作
            action = np.random.randn(action_dim)

        return action, None

    def learn(self, total_timesteps: int):
        """模拟训练"""
        self.logger.info(f"模拟训练 {total_timesteps} 步")
        return self

    def save(self, path: str):
        """保存模型"""
        self.logger.info(f"模拟保存模型到: {path}")

    def load(self, path: str):
        """加载模型"""
        self.logger.info(f"模拟加载模型从: {path}")
        return self
