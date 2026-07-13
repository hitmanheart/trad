"""
文件路径：share/utils/json_mapping.py
文件名：json_mapping.py
文件职责：提供跨层复用的 JSON 映射归一化纯函数，不承载领域校验或业务默认值。
"""

from __future__ import annotations

from collections.abc import Mapping

JsonDict = dict[str, object]


def as_json_dict(value: object) -> JsonDict:
    """复制 Mapping 并把键规范为字符串；非 Mapping 返回空字典。"""
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def as_json_dict_from_dict(value: object) -> JsonDict:
    """只复制内建 dict 并把键规范为字符串；其他输入返回空字典。"""
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}
