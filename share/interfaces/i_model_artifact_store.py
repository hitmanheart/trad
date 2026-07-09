#!/usr/bin/env python3
"""模型产物存储接口定义。

目的：
- 训练域通过接口保存/加载模型产物，避免直接依赖 zinfra.persistence 等实现层；
- 保持接口尽量稳定，支持后续逐步替换底层存储（FS/Mongo/对象存储等）。

Author: AI Assistant
Date: 2025-12-17
"""

from __future__ import annotations

from abc import ABC, abstractmethod

JsonDict = dict[str, object]


class IModelArtifactStore(ABC):
    """模型产物存储接口。"""

    @abstractmethod
    def save_model(
        self,
        *,
        model_key: str,
        model_obj: object,
        metadata: dict[str, object] | None = None,
    ) -> str:
        """保存模型产物并返回 artifact_id。"""

    @abstractmethod
    def load_model(self, *, artifact_id: str) -> object:
        """加载模型产物。"""

    @abstractmethod
    def list_models(self, *, prefix: str | None = None) -> list[JsonDict]:
        """列出模型产物元信息。"""
