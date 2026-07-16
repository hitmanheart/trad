"""
文件路径：tests/unit/share/test_runtime_parse_utils.py
文件名：test_runtime_parse_utils.py
文件职责：验证共享运行期安全解析 helper 的输入与降级语义。
"""

from __future__ import annotations

import numpy as np

from share.utils.runtime_parse_utils import safe_float


class _FloatLike:
    def __float__(self) -> float:
        return 2.5


def test_safe_float_accepts_python_numpy_and_float_protocol_values() -> None:
    assert safe_float(3) == 3.0
    assert safe_float("1.25") == 1.25
    assert safe_float(np.float64(4.5)) == 4.5
    assert safe_float(_FloatLike()) == 2.5


def test_safe_float_preserves_default_for_non_convertible_values() -> None:
    assert safe_float(None) is None
    assert safe_float({}, 0.5) == 0.5
    assert safe_float("not-a-number", 0.5) == 0.5
