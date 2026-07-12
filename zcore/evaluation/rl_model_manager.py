"""RL模型管理器模块

提供强化学习模型的适配、管理和优化功能，
支持多种RL算法和模型格式的统一接口。
"""

import json
import logging
import pickle
from collections.abc import Mapping
from pathlib import Path
from typing import NotRequired, Protocol, TypedDict, cast

import pandas as pd

from share.contracts.rl_environment_contracts import (
    EnhancedRLModelConfig,
    RLAlgorithmType,
    RLModelConfig,
)
from zcore.evaluation.rl_feature_extractors import get_feature_extractor_class

logger = logging.getLogger(__name__)

JsonDict = dict[str, object]


class _EnhancedRLComparisonOverrides(TypedDict, total=False):
    """Comparison-only overrides; algorithm and model_name stay anchored to the parent config."""

    policy: NotRequired[str]
    learning_rate: NotRequired[float]
    batch_size: NotRequired[int]
    total_timesteps: NotRequired[int]
    n_steps: NotRequired[int]
    n_epochs: NotRequired[int]
    policy_kwargs: NotRequired[JsonDict]
    network_arch: NotRequired[JsonDict]
    features_extractor_class: NotRequired[str | None]
    features_extractor_kwargs: NotRequired[JsonDict]
    algorithm_kwargs: NotRequired[JsonDict]
    train_params: NotRequired[JsonDict]
    verbose: NotRequired[int]
    model_comparison: NotRequired[bool]
    comparison_models: NotRequired[list[JsonDict]]
    env_config: NotRequired[JsonDict]
    data_config: NotRequired[JsonDict]
    device: NotRequired[str]
    seed: NotRequired[int | None]
    save_path: NotRequired[str]

RL_MODEL_MANAGER_ADAPT_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
RL_MODEL_MANAGER_SAVE_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    pickle.PickleError,
)
RL_MODEL_MANAGER_ALGORITHM_LOAD_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)


def _json_dict_or_none(value: object) -> JsonDict | None:
    if not isinstance(value, Mapping) or not all(isinstance(key, str) for key in value):
        return None
    return {key: item for key, item in value.items()}


def _comparison_config_error(field_name: str) -> TypeError:
    return TypeError(f"invalid_comparison_model_config:{field_name}")


def _required_json_dict(value: object, *, field_name: str) -> JsonDict:
    result = _json_dict_or_none(value)
    if result is None:
        raise _comparison_config_error(field_name)
    return result


def _required_json_dict_list(value: object, *, field_name: str) -> list[JsonDict]:
    if not isinstance(value, list):
        raise _comparison_config_error(field_name)
    return [_required_json_dict(item, field_name=field_name) for item in value]


def _build_comparison_model_overrides(value: object) -> _EnhancedRLComparisonOverrides:
    if not isinstance(value, Mapping) or not all(isinstance(key, str) for key in value):
        raise _comparison_config_error("not_an_object")

    raw = _required_json_dict(value, field_name="not_an_object")
    allowed_keys = set(_EnhancedRLComparisonOverrides.__annotations__)
    unknown_keys = sorted(set(raw).difference(allowed_keys))
    if unknown_keys:
        raise _comparison_config_error(f"unknown_fields:{','.join(unknown_keys)}")

    overrides: _EnhancedRLComparisonOverrides = {}
    for field_name in ("policy", "device", "save_path"):
        if field_name in raw:
            field_value = raw[field_name]
            if not isinstance(field_value, str):
                raise _comparison_config_error(field_name)
            if field_name == "policy":
                overrides["policy"] = field_value
            elif field_name == "device":
                overrides["device"] = field_value
            else:
                overrides["save_path"] = field_value

    if "learning_rate" in raw:
        learning_rate = raw["learning_rate"]
        if not isinstance(learning_rate, int | float):
            raise _comparison_config_error("learning_rate")
        overrides["learning_rate"] = float(learning_rate)

    for field_name in ("batch_size", "total_timesteps", "n_steps", "n_epochs", "verbose"):
        if field_name in raw:
            field_value = raw[field_name]
            if not isinstance(field_value, int):
                raise _comparison_config_error(field_name)
            if field_name == "batch_size":
                overrides["batch_size"] = field_value
            elif field_name == "total_timesteps":
                overrides["total_timesteps"] = field_value
            elif field_name == "n_steps":
                overrides["n_steps"] = field_value
            elif field_name == "n_epochs":
                overrides["n_epochs"] = field_value
            else:
                overrides["verbose"] = field_value

    for field_name in (
        "policy_kwargs",
        "network_arch",
        "features_extractor_kwargs",
        "algorithm_kwargs",
        "train_params",
        "env_config",
        "data_config",
    ):
        if field_name not in raw:
            continue
        field_value = _required_json_dict(raw[field_name], field_name=field_name)
        if field_name == "policy_kwargs":
            overrides["policy_kwargs"] = field_value
        elif field_name == "network_arch":
            overrides["network_arch"] = field_value
        elif field_name == "features_extractor_kwargs":
            overrides["features_extractor_kwargs"] = field_value
        elif field_name == "algorithm_kwargs":
            overrides["algorithm_kwargs"] = field_value
        elif field_name == "train_params":
            overrides["train_params"] = field_value
        elif field_name == "env_config":
            overrides["env_config"] = field_value
        else:
            overrides["data_config"] = field_value

    if "features_extractor_class" in raw:
        extractor_class = raw["features_extractor_class"]
        if extractor_class is not None and not isinstance(extractor_class, str):
            raise _comparison_config_error("features_extractor_class")
        overrides["features_extractor_class"] = extractor_class
    if "model_comparison" in raw:
        model_comparison = raw["model_comparison"]
        if not isinstance(model_comparison, bool):
            raise _comparison_config_error("model_comparison")
        overrides["model_comparison"] = model_comparison
    if "comparison_models" in raw:
        overrides["comparison_models"] = _required_json_dict_list(
            raw["comparison_models"],
            field_name="comparison_models",
        )
    if "seed" in raw:
        seed = raw["seed"]
        if seed is not None and not isinstance(seed, int):
            raise _comparison_config_error("seed")
        overrides["seed"] = seed
    return overrides

# 检查stable_baselines3依赖
class SB3AlgorithmInstance(Protocol):
    """Minimum SB3 model surface used by this manager."""

    policy: object

    def save(self, path: str) -> None: ...


class SB3AlgorithmClass(Protocol):
    """Minimum SB3 algorithm class surface used for create/load."""

    def __call__(self, **kwargs: object) -> SB3AlgorithmInstance: ...

    def load(self, path: str) -> SB3AlgorithmInstance: ...


SB3BaseAlgorithm: type[SB3AlgorithmInstance]
try:
    from stable_baselines3 import A2C, DQN, PPO, TD3
    from stable_baselines3.common.base_class import BaseAlgorithm as _SB3BaseAlgorithm

    SB3BaseAlgorithm = cast(type[SB3AlgorithmInstance], _SB3BaseAlgorithm)

    HAS_SB3_SUPPORT = True

    # 算法映射
    ALGORITHM_MAP: dict[RLAlgorithmType, SB3AlgorithmClass] = {
        RLAlgorithmType.PPO: cast(SB3AlgorithmClass, PPO),
        RLAlgorithmType.A2C: cast(SB3AlgorithmClass, A2C),
        RLAlgorithmType.TD3: cast(SB3AlgorithmClass, TD3),
        RLAlgorithmType.DQN: cast(SB3AlgorithmClass, DQN),
    }

except ImportError:
    HAS_SB3_SUPPORT = False
    SB3BaseAlgorithm = cast(type[SB3AlgorithmInstance], object)
    ALGORITHM_MAP = {}
    logger.warning("stable_baselines3未安装，RL模型功能将受限")


class RLModelManager:
    """RL模型管理器

    负责RL模型的加载、适配、保存和管理，
    提供统一的模型接口和生命周期管理。
    """

    def __init__(self) -> None:
        """初始化模型管理器"""
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self._model_cache: dict[str, object] = {}
        self._model_metadata: dict[str, dict[str, object]] = {}

        if not HAS_SB3_SUPPORT:
            self.logger.warning("缺少stable_baselines3依赖，模型功能将受限")

    def adapt_model(self, model: object, config: RLModelConfig | None = None) -> object:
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

        except RL_MODEL_MANAGER_ADAPT_EXCEPTIONS as e:
            # Hard constraint (赚钱业务/证据链路): do not fabricate a "usable" model when
            # dependencies or artifacts are missing. Fail-fast so the issue is fixed at
            # the source.
            self.logger.error("模型适配失败（fail-fast）: %s", e)
            raise

    def load_model(
        self,
        model_path: str | Path,
        config: RLModelConfig | None = None,
    ) -> object:
        """加载模型

        Args:
            model_path: 模型文件路径
            config: 模型配置

        Returns:
            加载的模型对象

        """
        model_path = Path(model_path)

        if not model_path.exists():
            raise FileNotFoundError(f"模型文件不存在: {model_path}")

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
            self.logger.warning("未知模型格式: %s", model_path.suffix)
            raise ValueError(f"未知模型格式: {model_path.suffix}")

        except RL_MODEL_MANAGER_ADAPT_EXCEPTIONS as e:
            self.logger.error("模型加载失败（fail-fast）: %s", e)
            raise

    def save_model(
        self,
        model: object,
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

                self.logger.info("模型保存成功: %s", save_path)
                return True
            # 通用pickle保存
            with open(save_path.with_suffix(".pkl"), "wb") as f:
                pickle.dump(model, f)

            self.logger.info("模型保存成功: %s", save_path)
            return True

        except RL_MODEL_MANAGER_SAVE_EXCEPTIONS as e:
            self.logger.error("模型保存失败: %s", e)
            return False

    def create_model(self, config: RLModelConfig, env: object | None = None) -> object:
        """创建新模型

        Args:
            config: 模型配置
            env: 训练环境

        Returns:
            创建的模型对象

        """
        if not HAS_SB3_SUPPORT:
            raise RuntimeError("stable_baselines3未安装：禁止创建/返回模拟RL模型（fail-fast）")
        if env is None:
            raise ValueError("env is required to create an RL model (no placeholder model allowed)")

        try:
            algorithm_value = getattr(config, "algorithm_type", None) or getattr(
                config,
                "algorithm",
                None,
            )
            algorithm_type = algorithm_value if isinstance(algorithm_value, RLAlgorithmType) else None
            if algorithm_type is None:
                raise ValueError(f"不支持的算法类型: {algorithm_value}")
            algorithm_class = ALGORITHM_MAP.get(algorithm_type)
            if not algorithm_class:
                raise ValueError(f"不支持的算法类型: {algorithm_value}")

            # 准备模型参数
            model_kwargs: dict[str, object] = {}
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

            # 创建模型（生产/证据链路：禁止无环境占位模型）
            model = algorithm_class(env=env, **model_kwargs)

            algo_name = algorithm_type.value
            self.logger.info("成功创建%s模型", algo_name)
            return model

        except RL_MODEL_MANAGER_ADAPT_EXCEPTIONS as e:
            self.logger.error("模型创建失败（fail-fast）: %s", e)
            raise

    def _load_sb3_model(self, model_path: Path, config: RLModelConfig | None) -> object:
        """加载SB3模型"""
        # 尝试从配置或元数据推断算法类型
        algorithm_type: RLAlgorithmType | None = None

        if config and (getattr(config, "algorithm_type", None) or getattr(config, "algorithm", None)):
            algorithm_value = getattr(config, "algorithm_type", None) or getattr(
                config,
                "algorithm",
                None,
            )
            if isinstance(algorithm_value, RLAlgorithmType):
                algorithm_type = algorithm_value
        else:
            # 尝试从元数据文件读取
            metadata_path = model_path.with_suffix(".json")
            if metadata_path.exists():
                try:
                    with open(metadata_path) as f:
                        metadata = json.load(f)
                    algorithm_type = RLAlgorithmType(metadata.get("algorithm_type"))
                except (OSError, json.JSONDecodeError, TypeError, ValueError, KeyError) as e:
                    self.logger.warning("元数据读取失败: %s", e)

        if algorithm_type and algorithm_type in ALGORITHM_MAP:
            algorithm_class = ALGORITHM_MAP[algorithm_type]
            return algorithm_class.load(str(model_path))
        # 尝试所有算法类型
        for alg_class in ALGORITHM_MAP.values():
            try:
                return alg_class.load(str(model_path))
            except RL_MODEL_MANAGER_ALGORITHM_LOAD_EXCEPTIONS:
                continue

        raise ValueError("无法确定模型算法类型")

    def _load_pickle_model(self, model_path: Path, config: RLModelConfig | None) -> object:
        """加载Pickle模型"""
        with open(model_path, "rb") as f:
            model = pickle.load(f)
        return model

    def _load_json_model(self, model_path: Path, config: RLModelConfig | None) -> object:
        """加载JSON模型（主要是配置信息）"""
        with open(model_path) as f:
            json.load(f)  # 读取但不存储，仅验证格式

        # JSON 仅用于元数据/配置验证；重建模型需要明确实现与依赖（禁止返回模拟模型）。
        raise NotImplementedError("JSON模型重建未实现（禁止返回模拟模型）")

    def _adapt_dict_model(
        self,
        model_dict: dict[object, object],
        config: RLModelConfig | None,
    ) -> object:
        """适配字典格式模型"""
        # 字典模型适配需要明确实现（禁止返回模拟模型）。
        raise NotImplementedError("dict模型适配未实现（禁止返回模拟模型）")

    def _create_model_wrapper(self, model: object, config: RLModelConfig | None) -> object:
        """为自定义模型创建包装器"""
        return ModelWrapper(model, config)

    def create_enhanced_model(
        self,
        config: EnhancedRLModelConfig,
        env: object | None = None,
    ) -> object:
        """创建增强RL模型（支持111目录标准）

        Args:
            config: 增强RL模型配置
            env: 训练环境（可选）

        Returns:
            创建的模型对象

        """
        try:
            if not HAS_SB3_SUPPORT:
                raise RuntimeError(
                    "stable_baselines3未安装：增强RL模型不可用（禁止返回模拟模型）"
                )
            if env is None:
                raise ValueError(
                    "env is required for enhanced RL model creation (no placeholder allowed)"
                )

            # 获取算法类
            algorithm_class = ALGORITHM_MAP.get(config.algorithm)
            if not algorithm_class:
                raise ValueError(f"不支持的算法类型: {config.algorithm}")

            # 处理policy_kwargs中的自定义特征提取器
            model_kwargs = config.to_stable_baselines3_kwargs()

            # 处理自定义特征提取器
            policy_kwargs = _json_dict_or_none(model_kwargs.get("policy_kwargs"))
            if policy_kwargs:
                model_kwargs["policy_kwargs"] = policy_kwargs

                # 处理features_extractor_class字符串引用
                if "features_extractor_class" in policy_kwargs:
                    extractor_name = policy_kwargs["features_extractor_class"]
                    if isinstance(extractor_name, str):
                        try:
                            # 获取特征提取器类
                            extractor_class = get_feature_extractor_class(extractor_name)
                            policy_kwargs["features_extractor_class"] = extractor_class
                            self.logger.info("成功加载自定义特征提取器: %s", extractor_name)
                        except ValueError as e:
                            self.logger.warning("特征提取器加载失败: %s", e)
                            # 移除无效的特征提取器配置
                            policy_kwargs.pop("features_extractor_class", None)
                            policy_kwargs.pop("features_extractor_kwargs", None)

            # 创建模型（生产/证据链路：禁止无环境占位模型）
            model = algorithm_class(env=env, **model_kwargs)

            # 缓存模型和元数据
            model_id = f"{config.model_name}_{config.algorithm.value}"
            self._model_cache[model_id] = model
            self._model_metadata[model_id] = {
                "config": config,
                "created_at": pd.Timestamp.now(),
                "algorithm": config.algorithm.value,
                "model_name": config.model_name,
            }

            self.logger.info("成功创建增强%s模型: %s", config.algorithm.value, config.model_name)
            return model

        except RL_MODEL_MANAGER_ADAPT_EXCEPTIONS as e:
            self.logger.error("增强模型创建失败（fail-fast）: %s", e)
            raise

    def create_model_comparison(
        self,
        config: EnhancedRLModelConfig,
        env: object | None = None,
    ) -> dict[str, object]:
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
                comparison_overrides = _build_comparison_model_overrides(comparison_config)
                comp_config = EnhancedRLModelConfig(
                    algorithm=config.algorithm,
                    model_name=f"{config.model_name}_comparison_{i + 1}",
                    **comparison_overrides,
                )

                # 创建对比模型
                comp_model = self.create_enhanced_model(comp_config, env)
                models[comp_config.model_name] = comp_model

        self.logger.info("创建了%s个模型用于比较", len(models))
        return models

    def get_model_info(self, model: object) -> dict[str, object]:
        """获取模型信息

        Args:
            model: 模型对象

        Returns:
            模型信息字典

        """
        info = {
            "model_type": type(model).__name__,
            "is_sb3_model": HAS_SB3_SUPPORT and isinstance(model, SB3BaseAlgorithm),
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

    def __init__(self, model: object, config: RLModelConfig | None = None) -> None:
        """初始化包装器"""
        self.model = model
        self.config = config
        self.logger = logging.getLogger(f"{__name__}.ModelWrapper")

    def predict(self, observation: object, deterministic: bool = True) -> object:
        """预测动作"""
        if hasattr(self.model, "predict"):
            return self.model.predict(observation, deterministic=deterministic)
        if hasattr(self.model, "act"):
            return self.model.act(observation), None
        if callable(self.model):
            return self.model(observation), None
        # Hard constraint: do not fabricate actions. The caller must provide a real model.
        raise RuntimeError("模型缺少 predict/act/callable 接口：禁止随机动作兜底（fail-fast）")

    def learn(self, total_timesteps: int) -> object:
        """训练模型"""
        if hasattr(self.model, "learn"):
            return self.model.learn(total_timesteps)
        if hasattr(self.model, "train"):
            return self.model.train(total_timesteps)
        self.logger.warning("模型不支持训练")
        return self
