"""ZServices Training Module - 训练服务模块。

说明：
- 正式训练入口固定为 `rl_training_runtime.py`、`lgbm_training_runtime.py`
  与 `tools/run_rl_training_from_schedule.py`。
- `rl_training_runtime_*` 是同一 runtime 的内部领域实现；不要为工具/UI
  新建平行 facade 或把它们合并回单体。
"""

from __future__ import annotations

__all__: list[str] = []


def __getattr__(name: str) -> object:
    raise AttributeError(name)


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(__all__))
