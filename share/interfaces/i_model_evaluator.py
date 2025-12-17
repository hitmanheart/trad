#!/usr/bin/env python3
"""模型评估器接口定义。

目的：
- 将训练域对评估能力的依赖收敛到 Share 契约；
- 评估输入输出必须使用 share.contracts 的统一结构。

Author: AI Assistant
Date: 2025-12-17
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationResult


class IModelEvaluator(ABC):
    """模型评估器接口。"""

    @abstractmethod
    def evaluate(
        self,
        *,
        config: EvaluationConfig,
        model_obj: object,
        trace_id: str | None = None,
    ) -> EvaluationResult:
        """评估模型并返回标准化结果。"""
