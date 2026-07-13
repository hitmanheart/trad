"""FileUtils object contract tests."""

# 文件路径：tests/unit/zinfra/test_file_utils_object_contract.py
# 文件名：test_file_utils_object_contract.py
# 文件职责：验证文件工具 JSON/YAML 与文件信息类型边界收窄后仍保持运行契约。

from __future__ import annotations

import inspect
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from share.exceptions.core_exceptions import FileSystemError
from zinfra.utils.file_utils import FileInfo, FileUtils, read_json, write_json


def test_file_utils_json_yaml_payloads_are_object_mappings(tmp_path: Path) -> None:
    file_utils = FileUtils()
    json_path = tmp_path / "payload.json"
    yaml_path = tmp_path / "payload.yaml"

    assert file_utils.write_json(json_path, {"name": "alpha", "nested": {"enabled": True}})
    assert file_utils.read_json(json_path) == {"name": "alpha", "nested": {"enabled": True}}

    assert file_utils.write_yaml(yaml_path, {"count": 3, "labels": ["a", "b"]})
    assert file_utils.read_yaml(yaml_path) == {"count": 3, "labels": ["a", "b"]}


def test_file_utils_rejects_non_object_json_root(tmp_path: Path) -> None:
    json_path = tmp_path / "list-root.json"
    json_path.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")

    with pytest.raises(FileSystemError):
        FileUtils().read_json(json_path)


def test_file_utils_file_info_contract(tmp_path: Path) -> None:
    file_path = tmp_path / "sample.txt"
    file_path.write_text("hello", encoding="utf-8")

    info: FileInfo = FileUtils().get_file_info(file_path)

    assert info["path"] == str(file_path)
    assert info["name"] == "sample.txt"
    assert info["size"] == 5
    assert info["is_file"] is True
    assert info["is_directory"] is False


def test_file_utils_global_functions_expose_object_mapping_boundary() -> None:
    write_data_param = inspect.signature(write_json).parameters["data"]

    assert write_data_param.annotation == Mapping[str, object]
    assert inspect.signature(read_json).return_annotation == dict[str, object]
