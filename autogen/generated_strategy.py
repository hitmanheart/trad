# 文件路径: autogen/generated_strategy.py
# 文件名: generated_strategy.py
# 功能: 迁移期薄 shim——保留 import surface（autogen.generated_strategy.GeneratedStrategy），实际委托到 canonical（zservices.autogen.generated_strategy）。

from __future__ import annotations

from zservices.autogen.generated_strategy import GeneratedStrategy

__all__ = ["GeneratedStrategy"]
