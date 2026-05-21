"""
Path: tests/zservices/training/test_rl_training_quality_gate.py
Role: Legacy dedicated quality gate contract test.
"""

from __future__ import annotations

import pytest


@pytest.mark.skip(reason="质量门禁元数据契约已由 tests/zservices/training/test_rl_training_runtime.py 覆盖；该旧用例依赖过时训练夹具。")
def test_quality_gate_metadata_present() -> None:
    assert True
