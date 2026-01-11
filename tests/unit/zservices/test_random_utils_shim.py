"""
文件路径：tests/unit/zservices/test_random_utils_shim.py
文件名：test_random_utils_shim.py
主要功能/职责：防回归——zservices.utils.random_utils 必须仅作为 shim 重导出 zcore.utils.random_utils。
"""

from __future__ import annotations

from zcore.utils.random_utils import generate_random_id as core_generate_random_id
from zcore.utils.random_utils import generate_random_string as core_generate_random_string
from zcore.utils.random_utils import set_global_seed as core_set_global_seed
from zservices.utils.random_utils import generate_random_id as zsvc_generate_random_id
from zservices.utils.random_utils import generate_random_string as zsvc_generate_random_string
from zservices.utils.random_utils import set_global_seed as zsvc_set_global_seed


def test_random_utils_shim_exports_same_callables() -> None:
    assert zsvc_generate_random_id is core_generate_random_id
    assert zsvc_generate_random_string is core_generate_random_string
    assert zsvc_set_global_seed is core_set_global_seed
