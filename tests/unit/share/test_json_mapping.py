"""
文件路径：tests/unit/share/test_json_mapping.py
文件名：test_json_mapping.py
文件职责：保护共享 JSON 映射归一化契约及等价本地实现不得回流。
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import MappingProxyType

from share.utils.json_mapping import as_json_dict, as_json_dict_from_dict


def test_as_json_dict_copies_mapping_and_normalizes_keys() -> None:
    source = {1: "one", "two": {"nested": True}}

    result = as_json_dict(source)

    assert result == {"1": "one", "two": {"nested": True}}
    assert result is not source
    assert as_json_dict([("one", 1)]) == {}


def test_as_json_dict_from_dict_preserves_strict_input_boundary() -> None:
    assert as_json_dict_from_dict({1: "one"}) == {"1": "one"}
    assert as_json_dict_from_dict(MappingProxyType({"one": 1})) == {}


def test_production_code_does_not_add_equivalent_local_json_dict_helpers() -> None:
    root = Path(__file__).resolve().parents[3]
    offenders: list[str] = []
    for directory in ("config", "share", "strategies", "trad_data", "zcore", "zinfra", "zservices", "zapi", "zui"):
        for path in (root / directory).rglob("*.py"):
            if path.as_posix().endswith("share/utils/json_mapping.py"):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef) or node.name != "_json_dict":
                    continue
                source = ast.unparse(node)
                has_mapping = "Mapping" in source
                has_raise = any(isinstance(item, ast.Raise) for item in ast.walk(node))
                has_string_key_copy = any(
                    isinstance(item, ast.DictComp)
                    and isinstance(item.key, ast.Call)
                    and isinstance(item.key.func, ast.Name)
                    and item.key.func.id == "str"
                    for item in ast.walk(node)
                )
                has_dict_guard = "isinstance" in source and "dict" in source
                has_plain_mapping_copy = "dict(" in source and has_mapping
                if not has_raise and (
                    (has_string_key_copy and (has_mapping or has_dict_guard))
                    or has_plain_mapping_copy
                ):
                    offenders.append(path.relative_to(root).as_posix())
    assert offenders == []
