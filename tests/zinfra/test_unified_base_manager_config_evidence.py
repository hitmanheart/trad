"""
文件路径: tests/zinfra/test_unified_base_manager_config_evidence.py
文件名: test_unified_base_manager_config_evidence.py
主要功能/职责: 验证 UnifiedManager 对历史 config_manager.get_config 签名的降级路径保持行为不变，并 best-effort 写入证据计数。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import zinfra.base.unified_base_manager as ubm


class _DummyManager(ubm.UnifiedManager):
    def _initialize_impl(self) -> None:
        return None

    def _start_impl(self) -> None:
        return None

    def _stop_impl(self) -> None:
        return None


class _OldSignatureConfigManager:
    # Old signature: get_config(key)
    def __init__(self) -> None:
        self.config = {"from_attr": True}

    def get_config(self, key: str) -> dict[str, bool]:  # noqa: ARG002
        return self.config


def test_config_manager_old_signature_records_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    ubm._CONFIG_MANAGER_COMPAT_COUNTERS.clear()

    mgr = _DummyManager(
        name="dummy",
        config_manager=_OldSignatureConfigManager(),
        auto_initialize=False,
    )

    # Behavior remains unchanged: should fall back to attribute-based dict.
    assert mgr.full_config.get("from_attr") is True

    evidence_path = tmp_path / "runtime_data" / "legacy_fallback_counters.json"
    raw = json.loads(evidence_path.read_text(encoding="utf-8"))

    module_key = "zinfra.base.unified_base_manager.config_manager_compat"
    assert raw["schema_version"] == 1
    assert module_key in raw["modules"]
    assert raw["modules"][module_key]["get_config_type_error_old_signature"] >= 1
