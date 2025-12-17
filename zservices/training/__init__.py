"""ZServices Training Module - 训练服务模块。

说明：
- 当前仓库可能不存在 `training_orchestrator.py` 等编排器实现文件；
- 为避免 `import zservices.training` 在包导入阶段直接失败，本模块采用延迟导入；
- 缺失的组件在“被显式引用”时应抛出明确异常（非静默降级）。
"""

from __future__ import annotations

from importlib import import_module

_TRAINING_SERVICE_EXPORTS: set[str] = {
    "TrainingService",
    "TrainingServiceStatus",
    "TrainingRequest",
    "TrainingResponse",
}

_TRAINING_ORCHESTRATOR_EXPORTS: set[str] = {
    "DependencyType",
    "OrchestrationPlan",
    "OrchestrationStatus",
    "StageExecution",
    "TaskPriority",
    "TrainingOrchestrator",
    "TrainingStage",
}

__all__ = sorted(_TRAINING_SERVICE_EXPORTS | _TRAINING_ORCHESTRATOR_EXPORTS)


def __getattr__(name: str):
    if name in _TRAINING_SERVICE_EXPORTS:
        module = import_module(".training_service", __name__)
        return getattr(module, name)

    if name in _TRAINING_ORCHESTRATOR_EXPORTS:
        try:
            module = import_module(".training_orchestrator", __name__)
        except ModuleNotFoundError as e:
            raise ModuleNotFoundError(
                "zservices.training.training_orchestrator is not available in this repo; "
                "fix by adding the module or removing orchestrator exports from zservices.training."
            ) from e
        return getattr(module, name)

    raise AttributeError(name)


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(__all__))
