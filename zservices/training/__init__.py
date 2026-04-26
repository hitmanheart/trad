"""ZServices Training Module - 训练服务模块。

说明：
- 包级不再暴露旧通用 TrainingService 导出面；
- 历史 `training_orchestrator` 已退役，不再通过包级导出面对外暴露；
- 正式 RL/LGBM 训练入口请直接导入对应 runtime / service 模块。
"""

from __future__ import annotations

__all__: list[str] = []


def __getattr__(name: str):
    raise AttributeError(name)


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(__all__))
