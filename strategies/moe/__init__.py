#!/usr/bin/env python3
"""MoE选股器模块 (Mixture of Experts Stock Selector)

重要说明（为“交易计划生成/治理链路”减依赖）：
- 当前正式代码只需要 `strategies.moe.interfaces` 的类型定义，以及少量隔离保留的 expert 兼容实现；
- 历史 `gating_network / moe_coordinator / moe_metrics_collector` 已物理删除；
- 当前仓内正式调用也不再依赖 `strategies.moe` 包根导出运行时对象；
- 因此本 __init__ 必须保持“轻量可导入 + 不暴露运行时入口”，避免后续再把包根误当成正式运行面。

做法：
- 不在 import-time 直接导入任何运行时对象；
- 包根只保留元数据；
- 若确需引用仍保留的兼容模块，必须显式从子模块导入。
"""

from __future__ import annotations

# 版本信息
__version__ = "1.0.0"
__author__ = "MoE Development Team"
__description__ = "基于专家混合模型的智能选股系统"


def __dir__() -> list[str]:  # pragma: no cover
    return sorted(list(globals().keys()))


__all__: list[str] = []
