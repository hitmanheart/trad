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
from collections.abc import Mapping
from typing import TypedDict

JsonDict = dict[str, object]


class ModelArtifactMetadata(TypedDict, total=False):
    """模型产物元信息的共享返回边界。

    仅固定跨层消费者实际识别的稳定键；底层存储可继续携带额外 JSON-like 字段。
    """

    model_key: str
    artifact_id: str
    id: str
    model_id: str
    metadata: JsonDict


class IModelArtifactStore(ABC):
    """模型产物存储接口。"""

    @abstractmethod
    def save_model(
        self,
        *,
        model_key: str,
        model_obj: object,
        metadata: Mapping[str, object] | None = None,
    ) -> str:
        """保存模型产物并返回 artifact_id。"""

    @abstractmethod
    def load_model(self, *, artifact_id: str) -> object:
        """加载模型产物。"""

    @abstractmethod
    def update_metadata(
        self,
        *,
        artifact_id: str,
        metadata: Mapping[str, object],
    ) -> None:
        """合并更新已保存模型的元数据；失败时必须抛错。"""

    @abstractmethod
    def list_models(self, *, prefix: str | None = None) -> list[ModelArtifactMetadata]:
        """列出模型产物元信息。"""
