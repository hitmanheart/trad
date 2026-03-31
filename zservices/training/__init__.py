"""ZServices Training Module - 训练服务模块。

说明：
- 这里只暴露当前仍在仓内维护的训练服务导出面；
- 历史 `training_orchestrator` 已退役，不再通过包级导出面对外暴露；
- 为避免 `import zservices.training` 在包导入阶段直接失败，本模块采用延迟导入。
"""

from __future__ import annotations

from importlib import import_module

_TRAINING_SERVICE_EXPORTS: set[str] = {
    "TrainingService",
    "TrainingServiceStatus",
    "TrainingRequest",
    "TrainingResponse",
}

__all__ = sorted(_TRAINING_SERVICE_EXPORTS)


def __getattr__(name: str):
    if name in _TRAINING_SERVICE_EXPORTS:
        module = import_module(".training_service", __name__)
        return getattr(module, name)

    raise AttributeError(name)


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(__all__))
