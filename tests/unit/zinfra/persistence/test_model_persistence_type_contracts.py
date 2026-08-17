"""
文件路径：tests/unit/zinfra/persistence/test_model_persistence_type_contracts.py
文件名：test_model_persistence_type_contracts.py
文件职责：验证模型持久化 metadata/listing 类型契约收窄不改变基础行为。
"""

from __future__ import annotations

import inspect
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence
from zinfra.persistence.i_model_persistence import IModelPersistence, ModelPersistenceError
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


def test_mongodb_update_metadata_uses_atomic_nested_field_updates() -> None:
    persistence = MongoDBModelPersistence.__new__(MongoDBModelPersistence)
    persistence.exists = lambda _model_id: True
    result = MagicMock(matched_count=1, modified_count=1)
    collection = MagicMock()
    collection.update_one.return_value = result
    persistence._collection_or_raise = lambda: collection

    persistence.update_metadata("m1", {"score": 2.0})

    update = collection.update_one.call_args.args[1]
    assert update["$set"]["metadata.score"] == 2.0
    assert "metadata" not in update["$set"]
    assert "model_id" not in update["$set"]


def test_mongodb_update_metadata_fails_closed_when_document_is_not_matched() -> None:
    persistence = MongoDBModelPersistence.__new__(MongoDBModelPersistence)
    persistence.exists = lambda _model_id: True
    result = MagicMock(matched_count=0, modified_count=0)
    collection = MagicMock()
    collection.update_one.return_value = result
    persistence._collection_or_raise = lambda: collection
    persistence.get_metadata = lambda _model_id: {"model_id": "m1", "metadata": {"score": 1.0}}

    with pytest.raises(ModelPersistenceError, match="元数据更新失败"):
        persistence.update_metadata("m1", {"score": 2.0})
