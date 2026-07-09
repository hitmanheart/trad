"""
文件路径：tests/unit/zinfra/persistence/test_model_persistence_type_contracts.py
文件名：test_model_persistence_type_contracts.py
文件职责：验证模型持久化 metadata/listing 类型契约收窄不改变基础行为。
"""

from __future__ import annotations

import inspect
from datetime import datetime

from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence
from zinfra.persistence.i_model_persistence import IModelPersistence
from zinfra.persistence.mongodb_model_persistence import MongoDBModelPersistence


def test_model_persistence_interface_uses_json_like_metadata_contract() -> None:
    assert (
        inspect.signature(IModelPersistence.save_model).parameters["metadata"].annotation
        == dict[str, object] | None
    )
    assert inspect.signature(IModelPersistence.get_metadata).return_annotation == dict[str, object]
    assert (
        inspect.signature(IModelPersistence.update_metadata).parameters["metadata"].annotation
        == dict[str, object]
    )
    assert (
        inspect.signature(IModelPersistence.list_models).parameters["filter_criteria"].annotation
        == dict[str, object] | None
    )
    assert (
        inspect.signature(IModelPersistence.get_model_versions).return_annotation
        == dict[str, dict[str, object]]
    )


def test_filesystem_model_metadata_save_does_not_mutate_caller_metadata(tmp_path) -> None:
    persistence = FileSystemModelPersistence(
        base_dir=tmp_path / "models",
        compress_models=False,
        auto_backup=False,
    )
    metadata: dict[str, object] = {"algo": "unit"}

    persistence.save_model({"weights": [1, 2, 3]}, "model_a", metadata=metadata)

    assert metadata == {"algo": "unit"}
    saved = persistence.get_metadata("model_a")
    assert saved["algo"] == "unit"
    assert saved["model_id"] == "model_a"
    assert saved["model_type"] == "dict"


def test_mongodb_metadata_document_normalizes_object_id_and_datetime() -> None:
    saved_at = datetime(2026, 7, 9, 8, 0, 0)

    out = MongoDBModelPersistence._metadata_document(
        {
            "_id": object(),
            "model_id": "m1",
            "saved_at": saved_at,
            "metadata": {"score": 1.0},
        }
    )

    assert isinstance(out["_id"], str)
    assert out["saved_at"] == "2026-07-09T08:00:00"
    assert out["metadata"] == {"score": 1.0}
