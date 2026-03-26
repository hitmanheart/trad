"""
文件路径：tests/tools/test_backfill_unified_metadata_ssot_rebuild.py
文件名：test_backfill_unified_metadata_ssot_rebuild.py
主要功能/职责：
- 验证 backfill_unified_metadata_ssot 采用“rebuild-from-scratch”语义：
  - 能修复历史 meta.json 的 storage_mode 错误
  - 能用 raw 事实重建正确 index（例如 margin=date_based -> date_index）
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def _load_tool_module() -> object:
    tool_path = Path("tools/diagnostics/backfill_unified_metadata_ssot.py").resolve()
    spec = importlib.util.spec_from_file_location("backfill_unified_metadata_ssot", str(tool_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Python 3.14+：dataclasses 处理 string annotations 时会从 sys.modules 查找 __module__，
    # 因此需要在 exec_module 前注册，避免出现 NoneType.__dict__ 错误。
    sys.modules[str(spec.name)] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def test_backfill_rebuilds_wrong_storage_mode_to_ssot(tmp_path: Path, monkeypatch) -> None:
    raw_root = tmp_path / "raw"
    meta_root = tmp_path / "meta"
    raw_root.mkdir(parents=True, exist_ok=True)
    meta_root.mkdir(parents=True, exist_ok=True)

    # Arrange a margin raw snapshot (date-based) under SSOT path.
    daily_dir = raw_root / "stock" / "margin" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    (daily_dir / "margin_20260201.csv").write_text(
        "trade_date,x\n20260201,1\n",
        encoding="utf-8",
    )

    # Arrange a wrong meta.json (symbol_based) to simulate historical corruption.
    wrong = {
        "data_type": "MARGIN",
        "storage_mode": "symbol_based",
        "version": "1.0",
        "created_at": "2026-02-14T00:00:00",
        "last_updated": "2026-02-14T00:00:00",
        "config": {},
        "statistics": {},
        "symbol_index": {
            "20260201": {
                "file_path": None,
                "record_count": 0,
                "file_size_kb": 0,
                "downloaded": True,
            }
        },
    }
    (meta_root / "margin.meta.json").write_text(json.dumps(wrong, ensure_ascii=False, indent=2), encoding="utf-8")

    tool = _load_tool_module()

    # Act: run tool main() with argv patched.
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "backfill_unified_metadata_ssot.py",
            "--raw-root",
            str(raw_root),
            "--metadata-root",
            str(meta_root),
            "--data-types",
            "margin",
            "--sample-n",
            "0",
        ],
    )
    assert tool.main() == 0  # type: ignore[attr-defined]

    # Assert: meta rebuilt to date_based with date_index and correct file_path.
    fixed = json.loads((meta_root / "margin.meta.json").read_text(encoding="utf-8"))
    assert fixed.get("storage_mode") == "date_based"
    idx = fixed.get("date_index") or {}
    assert "20260201" in idx
    entry = idx["20260201"]
    assert isinstance(entry, dict)
    assert str(entry.get("file_path") or "").endswith("stock/margin/daily/margin_20260201.csv")
    assert entry.get("downloaded") is True
