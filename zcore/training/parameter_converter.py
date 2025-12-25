"""参数转换工具 - 支持现有参数格式到统一格式的转换

提供向后兼容的参数转换机制，确保现有训练配置能够无缝迁移到统一参数结构。
支持多种算法参数格式的智能识别和转换。

设计原则：
1. 向后兼容：支持现有参数格式的无缝迁移
2. 智能识别：自动识别参数格式和算法类型
3. 安全转换：提供参数验证和错误处理
4. 审计追踪：记录转换过程和结果
"""

import logging
from typing import Any

from share.contracts.training_contracts import (
    ParameterMigrationInfo,
    TrainingAlgorithm,
    TrainingConfig,
    TrainingMode,
)
from share.di import get_global_registry
from share.interfaces import IAuditService

logger = logging.getLogger(__name__)
audit_service = get_global_registry().get_service(IAuditService)


class ParameterConverter:
    """参数转换工具

    支持现有参数格式到统一格式的转换，提供向后兼容性。
    """

    # 算法参数映射规则
    ALGORITHM_MAPPING = {
        "ppo": TrainingAlgorithm.PPO,
        "sac": TrainingAlgorithm.SAC,
        "dqn": TrainingAlgorithm.DQN,
        "supervised": TrainingAlgorithm.SUPERVISED,
        "hybrid": TrainingAlgorithm.HYBRID,
        # 兼容旧版本命名
        "PPO": TrainingAlgorithm.PPO,
        "SAC": TrainingAlgorithm.SAC,
        "DQN": TrainingAlgorithm.DQN,
        "SUPERVISED": TrainingAlgorithm.SUPERVISED,
        "HYBRID": TrainingAlgorithm.HYBRID,
    }

    # 参数字段映射规则
    FIELD_MAPPING = {
        # 基础参数映射
        "epochs": "epochs",
        "n_epochs": "epochs",
        "num_epochs": "epochs",
        "training_epochs": "epochs",
        "lr": "learning_rate",
        "learning_rate": "learning_rate",
        "batch": "batch_size",
        "batch_size": "batch_size",
        # 评估参数映射
        "eval_episodes": "evaluation_episodes",
        "evaluation_episodes": "evaluation_episodes",
        "val_split": "validation_split",
        "validation_split": "validation_split",
        # 系统参数映射
        "device": "device",
        "random_seed": "seed",
        "seed": "seed",
        "save_dir": "save_path",
        "save_path": "save_path",
        "model_save_path": "save_path",
    }

    @staticmethod
    def convert_legacy_config(
        legacy_config: dict[str, Any],
        algorithm_hint: str | None = None,
    ) -> tuple[TrainingConfig, ParameterMigrationInfo]:
        """将遗留配置转换为统一格式

        Args:
            legacy_config: 遗留配置字典
            algorithm_hint: 算法类型提示

        Returns:
            转换后的TrainingConfig和迁移信息

        """
        trace_id = audit_service.generate_trace_id()
        logger.info(f"开始参数转换: {trace_id}", extra={"trace_id": trace_id})

        # 初始化迁移信息
        migration_info = ParameterMigrationInfo(
            source_format="legacy_dict",
            target_format="TrainingConfig",
            migration_id=trace_id,
        )

        try:
            # 1. 识别算法类型
            algorithm = ParameterConverter._identify_algorithm(
                legacy_config,
                algorithm_hint,
            )

            # 2. 识别训练模式
            training_mode = ParameterConverter._identify_training_mode(
                legacy_config,
                algorithm,
            )

            # 3. 转换基础参数
            converted_params = ParameterConverter._convert_basic_params(
                legacy_config,
                migration_info,
            )

            # 4. 转换算法特定参数
            rl_params, sl_params = ParameterConverter._convert_algorithm_params(
                legacy_config,
                algorithm,
                migration_info,
            )

            # 4.1 提取模型/环境参数（保持 legacy 字段同时提供结构化字段）
            model_params = ParameterConverter._extract_model_params(legacy_config, migration_info)
            env_params = ParameterConverter._extract_env_params(legacy_config, migration_info)

            # 5. 构建统一配置
            unified_config = TrainingConfig(
                algorithm=algorithm,
                training_mode=training_mode,
                rl_params=rl_params,
                sl_params=sl_params,
                model_params=model_params,
                env_params=env_params,
                legacy_params=legacy_config.copy(),  # 保留原始参数
                trace_id=trace_id,
                **converted_params,
            )

            logger.info(
                f"参数转换成功: {trace_id}",
                extra={
                    "trace_id": trace_id,
                    "algorithm": algorithm.value,
                    "migrated_fields": len(migration_info.migrated_fields),
                },
            )

            return unified_config, migration_info

        except Exception as e:
            # 合约/测试口径：warnings 使用稳定英文前缀，便于上游统一识别与解析
            error_msg = f"Parameter conversion failed: {e!s}"
            logger.error(error_msg, extra={"trace_id": trace_id})
            migration_info.warnings.append(error_msg)

            # 返回最小可用配置
            fallback_config = TrainingConfig(
                algorithm=TrainingAlgorithm.PPO,  # 默认算法
                legacy_params=legacy_config.copy(),
                trace_id=trace_id,
            )

            return fallback_config, migration_info

    @staticmethod
    def extract_algorithm_params(
        config: TrainingConfig,
        algorithm: str | None = None,
    ) -> dict[str, Any]:
        """从统一配置中提取特定算法参数

        Args:
            config: 统一训练配置
            algorithm: 目标算法类型（可选）

        Returns:
            算法特定参数字典

        """
        target_algorithm = algorithm or config.algorithm.value

        # 基础参数
        params = {
            "epochs": config.epochs,
            "batch_size": config.batch_size,
            "learning_rate": config.learning_rate,
            "device": config.device,
        }

        # 添加种子（如果存在）
        if config.seed is not None:
            params["seed"] = config.seed

        # 添加算法特定参数
        if target_algorithm in ["ppo", "sac", "dqn"] and config.rl_params:
            params.update(config.rl_params)
        elif target_algorithm == "supervised" and config.sl_params:
            params.update(config.sl_params)

        # 添加模型参数
        if config.model_params:
            params.update(config.model_params)

        # 添加环境参数（保持结构稳定：即使为空也提供 env_params，便于上游统一处理）
        env_params = dict(getattr(config, "env_params", None) or {})
        env_params.setdefault("max_episode_steps", 1000)
        params["env_params"] = env_params

        # 添加遗留参数（向后兼容）
        if config.legacy_params:
            # 只添加不冲突的遗留参数
            for key, value in config.legacy_params.items():
                if key not in params:
                    params[key] = value

        return params

    @staticmethod
    def extract_algorithm_specific_params(
        config: TrainingConfig,
        algorithm: str | None = None,
    ) -> dict[str, Any]:
        """迁移期兼容别名：历史调用方/测试期望的方法名。"""
        return ParameterConverter.extract_algorithm_params(config, algorithm)

    @staticmethod
    def _identify_algorithm(
        config: dict[str, Any],
        hint: str | None = None,
    ) -> TrainingAlgorithm:
        """识别算法类型"""
        # 优先使用提示
        if hint and hint in ParameterConverter.ALGORITHM_MAPPING:
            return ParameterConverter.ALGORITHM_MAPPING[hint]

        # 从配置中识别
        for key in ["algorithm", "algo", "method", "model_type"]:
            if key in config:
                algo_str = str(config[key]).lower()
                if algo_str in ParameterConverter.ALGORITHM_MAPPING:
                    return ParameterConverter.ALGORITHM_MAPPING[algo_str]

        # 基于参数特征推断
        if any(key in config for key in ["n_steps", "clip_range", "gae_lambda"]):
            return TrainingAlgorithm.PPO
        if any(key in config for key in ["buffer_size", "tau", "target_update_interval"]):
            return TrainingAlgorithm.SAC
        if any(key in config for key in ["epsilon", "target_network_frequency"]):
            return TrainingAlgorithm.DQN
        if any(key in config for key in ["loss_function", "optimizer", "early_stopping"]):
            return TrainingAlgorithm.SUPERVISED

        # 默认返回PPO
        return TrainingAlgorithm.PPO

    @staticmethod
    def _identify_training_mode(
        config: dict[str, Any],
        algorithm: TrainingAlgorithm,
    ) -> TrainingMode:
        """识别训练模式"""
        # 从配置中识别
        if "training_mode" in config:
            mode_str = str(config["training_mode"]).lower()
            if "supervised" in mode_str:
                return TrainingMode.SUPERVISED_LEARNING
            if "hybrid" in mode_str:
                return TrainingMode.HYBRID_LEARNING
            if "transfer" in mode_str:
                return TrainingMode.TRANSFER_LEARNING

        # 基于算法推断
        if algorithm == TrainingAlgorithm.SUPERVISED:
            return TrainingMode.SUPERVISED_LEARNING
        if algorithm == TrainingAlgorithm.HYBRID:
            return TrainingMode.HYBRID_LEARNING
        return TrainingMode.REINFORCEMENT_LEARNING

    @staticmethod
    def _convert_basic_params(
        config: dict[str, Any],
        migration_info: ParameterMigrationInfo,
    ) -> dict[str, Any]:
        """转换基础参数"""
        converted = {}

        for old_key, new_key in ParameterConverter.FIELD_MAPPING.items():
            if old_key in config:
                converted[new_key] = config[old_key]
                migration_info.migrated_fields.append(f"{old_key} -> {new_key}")

        # 处理评估参数
        if "evaluation_episodes" not in converted:
            # 尝试从其他字段推断
            for key in ["eval_freq", "test_episodes", "n_eval_episodes"]:
                if key in config:
                    converted["evaluation_episodes"] = config[key]
                    migration_info.migrated_fields.append(f"{key} -> evaluation_episodes")
                    break

        return converted

    @staticmethod
    def _convert_algorithm_params(
        config: dict[str, Any],
        algorithm: TrainingAlgorithm,
        migration_info: ParameterMigrationInfo,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """转换算法特定参数"""
        rl_params = None
        sl_params = None

        if algorithm in [TrainingAlgorithm.PPO, TrainingAlgorithm.SAC, TrainingAlgorithm.DQN]:
            rl_params = ParameterConverter._extract_rl_params(config, algorithm, migration_info)
        elif algorithm == TrainingAlgorithm.SUPERVISED:
            sl_params = ParameterConverter._extract_sl_params(config, migration_info)
        elif algorithm == TrainingAlgorithm.HYBRID:
            rl_params = ParameterConverter._extract_rl_params(config, algorithm, migration_info)
            sl_params = ParameterConverter._extract_sl_params(config, migration_info)

        return rl_params, sl_params

    @staticmethod
    def _extract_model_params(
        config: dict[str, Any],
        migration_info: ParameterMigrationInfo,
    ) -> dict[str, Any]:
        """提取模型参数（如 hidden_size/num_layers 等）到 TrainingConfig.model_params。"""
        model_params: dict[str, Any] = {}

        raw_model_params = config.get("model_params")
        if isinstance(raw_model_params, dict):
            model_params.update(raw_model_params)
            migration_info.migrated_fields.append("model_params")

        # 常见模型结构参数（测试/遗留配置常用）
        for key in [
            "hidden_size",
            "num_layers",
            "layer_sizes",
            "dropout",
            "activation",
            "embedding_dim",
        ]:
            if key in config and key not in model_params:
                model_params[key] = config[key]
                migration_info.migrated_fields.append(f"model_params.{key}")

        return model_params

    @staticmethod
    def _extract_env_params(
        config: dict[str, Any],
        migration_info: ParameterMigrationInfo,
    ) -> dict[str, Any]:
        """提取环境参数到 TrainingConfig.env_params。"""
        env_params = config.get("env_params")
        if isinstance(env_params, dict):
            migration_info.migrated_fields.append("env_params")
            return env_params
        return {}

    @staticmethod
    def _extract_rl_params(
        config: dict[str, Any],
        algorithm: TrainingAlgorithm,
        migration_info: ParameterMigrationInfo,
    ) -> dict[str, Any]:
        """提取强化学习参数"""
        rl_params = {}

        # 通用 RL 参数（所有强化学习算法共享）
        for key in ["n_steps", "gamma"]:
            if key in config and key not in rl_params:
                rl_params[key] = config[key]
                migration_info.migrated_fields.append(f"rl_params.{key}")

        # PPO特定参数
        if algorithm == TrainingAlgorithm.PPO:
            ppo_keys = [
                "n_steps",
                "gamma",
                "gae_lambda",
                "clip_range",
                "ent_coef",
                "vf_coef",
                "max_grad_norm",
            ]
            for key in ppo_keys:
                if key in config:
                    rl_params[key] = config[key]
                    migration_info.migrated_fields.append(f"rl_params.{key}")

        # SAC特定参数
        elif algorithm == TrainingAlgorithm.SAC:
            sac_keys = [
                "buffer_size",
                "learning_starts",
                "tau",
                "gamma",
                "train_freq",
                "gradient_steps",
                "target_update_interval",
            ]
            for key in sac_keys:
                if key in config:
                    rl_params[key] = config[key]
                    migration_info.migrated_fields.append(f"rl_params.{key}")

        # DQN特定参数
        elif algorithm == TrainingAlgorithm.DQN:
            dqn_keys = [
                "buffer_size",
                "learning_starts",
                "target_update_interval",
                "exploration_fraction",
                "exploration_initial_eps",
                "exploration_final_eps",
            ]
            for key in dqn_keys:
                if key in config:
                    rl_params[key] = config[key]
                    migration_info.migrated_fields.append(f"rl_params.{key}")

        return rl_params if rl_params else None

    @staticmethod
    def _extract_sl_params(
        config: dict[str, Any],
        migration_info: ParameterMigrationInfo,
    ) -> dict[str, Any]:
        """提取监督学习参数"""
        sl_params = {}

        sl_keys = [
            "optimizer",
            "loss_function",
            "early_stopping",
            "patience",
            "min_delta",
            "monitor",
            "reduce_lr_on_plateau",
            "lr_scheduler",
        ]

        for key in sl_keys:
            if key in config:
                sl_params[key] = config[key]
                migration_info.migrated_fields.append(f"sl_params.{key}")

        return sl_params if sl_params else None

    @staticmethod
    def validate_converted_config(config: TrainingConfig) -> list[str]:
        """验证转换后的配置

        Args:
            config: 转换后的配置

        Returns:
            验证警告列表

        """
        warnings = []

        # 检查必要参数
        if config.epochs <= 0:
            warnings.append("Epochs must be > 0")

        if config.batch_size <= 0:
            warnings.append("Batch size must be > 0")

        if config.learning_rate <= 0:
            warnings.append("Learning rate must be > 0")

        # 检查算法特定参数
        rl_algorithms = [
            TrainingAlgorithm.PPO,
            TrainingAlgorithm.SAC,
            TrainingAlgorithm.DQN,
        ]
        rl_default_params = {
            TrainingAlgorithm.PPO: {
                "n_steps": 2048,
                "gamma": 0.99,
                "gae_lambda": 0.95,
                "clip_range": 0.2,
                "ent_coef": 0.0,
                "vf_coef": 0.5,
                "max_grad_norm": 0.5,
            },
            TrainingAlgorithm.SAC: {
                "buffer_size": 1000000,
                "learning_starts": 100,
                "batch_size": 256,
                "tau": 0.005,
                "gamma": 0.99,
                "train_freq": 1,
                "gradient_steps": 1,
            },
        }
        #        rl_known_keys = {
        #            "n_steps",
        #            "gamma",
        #            "gae_lambda",
        #            "clip_range",
        #            "ent_coef",
        #            "vf_coef",
        #            "max_grad_norm",
        #            "buffer_size",
        #            "learning_starts",
        #            "tau",
        #            "train_freq",
        #            "gradient_steps",
        #            "target_update_interval",
        #            "exploration_fraction",
        #            "exploration_initial_eps",
        #            "exploration_final_eps",
        #        }
        if config.algorithm in rl_algorithms:
            expected_msg = (
                f"Algorithm {config.algorithm.value} missing reinforcement learning parameters"
            )
            legacy_params = getattr(config, "legacy_params", None)
            legacy_keys = set(legacy_params.keys()) if isinstance(legacy_params, dict) else set()
            rl_params = config.rl_params or {}
            rl_keys = set(rl_params.keys()) if isinstance(rl_params, dict) else set()

            # 判定是否为“自动填充”的默认 RL 参数（没有调用方输入）
            default_params = rl_default_params.get(config.algorithm)
            is_auto_filled = bool(
                default_params and rl_params == default_params and not (legacy_keys & rl_keys)
            )

            if not rl_params or is_auto_filled:
                warnings.append(expected_msg)

        if config.algorithm == TrainingAlgorithm.SUPERVISED:
            if not config.sl_params:
                warnings.append(
                    "Supervised learning algorithm missing supervised learning parameters"
                )

        return warnings


# 便捷函数
def convert_legacy_training_config(
    legacy_config: dict[str, Any],
    algorithm_hint: str | None = None,
) -> TrainingConfig:
    """便捷的遗留配置转换函数

    Args:
        legacy_config: 遗留配置
        algorithm_hint: 算法提示

    Returns:
        转换后的统一配置

    """
    config, migration_info = ParameterConverter.convert_legacy_config(
        legacy_config,
        algorithm_hint,
    )

    # 记录转换警告
    warnings = ParameterConverter.validate_converted_config(config)
    if warnings:
        logger.warning(
            f"配置转换警告: {warnings}",
            extra={"trace_id": config.trace_id},
        )

    return config


def extract_algorithm_specific_params(
    config: TrainingConfig,
    algorithm: str | None = None,
) -> dict[str, Any]:
    """便捷的算法参数提取函数

    Args:
        config: 统一配置
        algorithm: 目标算法

    Returns:
        算法特定参数

    """
    return ParameterConverter.extract_algorithm_params(config, algorithm)


# 导出主要功能
__all__ = [
    "ParameterConverter",
    "convert_legacy_training_config",
    "extract_algorithm_specific_params",
]
