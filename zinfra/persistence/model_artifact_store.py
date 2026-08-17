"""模型产物存储（Share 契约实现，zinfra 侧最小适配器）。

目标：
- 为训练域提供稳定的 `share.interfaces.IModelArtifactStore` 实现，避免训练域直接依赖
  `zinfra.persistence.*` 的具体持久化细节；
- 默认使用文件系统存储（显式默认，不做静默降级）；
- 当通过环境变量显式选择 MongoDB 且连接不可用时，应 fail-fast 抛错。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import cast

from share.interfaces import IModelArtifactStore, ModelArtifactMetadata


class ModelArtifactStore(IModelArtifactStore):
    """基于 zinfra.persistence.model_persistence_factory 的适配实现。"""

    def __init__(
        self,
        *,
        persistence_type: str | None = None,
        persistence_config: Mapping[str, object] | None = None,
        instance_name: str = "artifact_store",
    ) -> None:
        self._persistence_type = (
            persistence_type or os.getenv("MODEL_PERSISTENCE_TYPE") or "filesystem"
        ).lower()
        self._persistence_config = dict(persistence_config) if persistence_config else None
        self._instance_name = str(instance_name)
        self._persistence = None

    def _get_persistence(self):
        if self._persistence is not None:
            return self._persistence

        from zinfra.persistence.model_persistence_factory import resolve_model_persistence_factory

        factory = resolve_model_persistence_factory()

        if self._persistence_type in ("filesystem", "fs"):
            filesystem_config = dict(self._persistence_config or {})
            filesystem_config["instance_name"] = self._instance_name
            self._persistence = factory.get_filesystem_persistence(**filesystem_config)
            return self._persistence

        if self._persistence_type in ("mongodb", "mongo"):
            # 显式选择 Mongo：连接失败应直接抛错（fail-fast）
            self._persistence = factory.get_mongodb_persistence(
                **(self._persistence_config or {}),
            )
            return self._persistence

        if self._persistence_type in ("auto",):
            # AUTO 会在 Mongo 不可用时回落到 FS，属于"静默降级"风险；
            # 因此在该适配器里不允许使用 auto。
            raise ValueError(
                "MODEL_PERSISTENCE_TYPE=auto is not allowed; use filesystem or mongodb explicitly"
            )

        raise ValueError(f"unsupported MODEL_PERSISTENCE_TYPE: {self._persistence_type!r}")

    def save_model(
        self,
        *,
        model_key: str,
        model_obj: object,
        metadata: Mapping[str, object] | None = None,
    ) -> str:
        if not model_key:
            raise ValueError("model_key is required")
        persistence = self._get_persistence()
        return str(
            persistence.save_model(
                model_id=str(model_key),
                model=model_obj,
                metadata=dict(metadata) if metadata else None,
            )
        )

    def load_model(self, *, artifact_id: str) -> object:
        if not artifact_id:
            raise ValueError("artifact_id is required")
        persistence = self._get_persistence()
        return persistence.load_model(model_id=str(artifact_id))

    def update_metadata(
        self,
        *,
        artifact_id: str,
        metadata: Mapping[str, object],
    ) -> None:
        if not artifact_id:
            raise ValueError("artifact_id is required")
        self._get_persistence().update_metadata(
            model_id=str(artifact_id),
            metadata=dict(metadata),
        )

    def list_models(self, *, prefix: str | None = None) -> list[ModelArtifactMetadata]:
        persistence = self._get_persistence()
        raw = persistence.list_models()
        if not isinstance(raw, dict):
            return []

        result: list[ModelArtifactMetadata] = []
        for model_id, payload in raw.items():
            mid = str(model_id)
            if prefix and not mid.startswith(str(prefix)):
                continue
            item: dict[str, object] = {"model_id": mid}
            if isinstance(payload, dict):
                item.update(payload)
            result.append(cast(ModelArtifactMetadata, item))
        return result


__all__ = ["ModelArtifactStore"]
