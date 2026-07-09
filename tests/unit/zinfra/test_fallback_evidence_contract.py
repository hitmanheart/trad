"""Fallback evidence type-boundary tests."""

# 文件路径：tests/unit/zinfra/test_fallback_evidence_contract.py
# 文件名：test_fallback_evidence_contract.py
# 文件职责：验证 fallback evidence 证据 JSON 写入保持明确 payload 契约。

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import get_type_hints

from zinfra.utils.fallback_evidence import fallback_counters_path, write_fallback_evidence


def test_fallback_evidence_annotations_do_not_regress() -> None:
    hints = get_type_hints(write_fallback_evidence)

    assert hints["counters"] == Mapping[str, int]
    assert hints["runtime_dir"] == Path | None
    assert hints["return"] is type(None)


def test_write_fallback_evidence_preserves_modules_payload(tmp_path: Path) -> None:
    write_fallback_evidence(
        module_key="demo.module",
        counters={"fallback": 2},
        runtime_dir=tmp_path,
    )

    path = fallback_counters_path(runtime_dir=tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["schema_version"] == 1
    assert payload["modules"]["demo.module"] == {"fallback": 2}
