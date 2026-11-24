"""
文件路径：tests/tools/test_backfill_unified_metadata_ssot_rebuild.py
文件名：test_backfill_unified_metadata_ssot_rebuild.py
主要功能/职责：
- 验证 backfill_unified_metadata_ssot 采用"rebuild-from-scratch"语义：
  - 能修复历史 meta.json 的 storage_mode 错误
  - 能用 raw 事实重建正确 index（例如 margin=date_based -> date_index）
"""

from __future__ import annotations

import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from tests.fixtures.common import JsonFileWriter
from tools.diagnostics import backfill_unified_metadata_ssot as tool


def test_backfill_rebuilds_wrong_storage_mode_to_ssot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    json_file_writer: JsonFileWriter,
) -> None:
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
    json_file_writer(meta_root / "margin.meta.json", wrong)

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
    assert tool.main() == 0

    # Assert: meta rebuilt to date_based with date_index and correct file_path.
    fixed = json.loads((meta_root / "margin.meta.json").read_text(encoding="utf-8"))
    assert fixed.get("storage_mode") == "date_based"
    idx = fixed.get("date_index") or {}
    assert "20260201" in idx
    entry = idx["20260201"]
    assert isinstance(entry, dict)
    assert str(entry.get("file_path") or "").endswith("stock/margin/daily/margin_20260201.csv")
    assert entry.get("downloaded") is True


@pytest.mark.parametrize("proof_matches", [None, True, False])
def test_backfill_preserves_margin_exchange_coverage_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    proof_matches: bool | None,
) -> None:
    raw_root = tmp_path / "raw"
    meta_root = tmp_path / "meta"
    daily_dir = raw_root / "stock" / "margin" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    meta_root.mkdir(parents=True, exist_ok=True)
    raw_file = daily_dir / "margin_20260201.csv"
    raw_file.write_text(
        "trade_date,symbol\n"
        "20260201,000001.SH\n"
        "20260201,000002.SZ\n"
        "20260201,920001.BJ\n",
        encoding="utf-8",
    )
    meta_file = meta_root / "margin.meta.json"
    publication = {
        "sha256": sha256(raw_file.read_bytes()).hexdigest() if proof_matches else "0" * 64,
        "committed_at_utc": "2026-02-02T01:45:00+00:00",
    }
    if proof_matches is not None:
        meta_file.write_text(json.dumps({
            "data_type": "margin",
            "storage_mode": "date_based",
            "date_index": {"20260201": {
                "file_path": raw_file.relative_to(raw_root).as_posix(),
                "snapshot_publication": publication,
            }},
        }), encoding="utf-8")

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
    assert tool.main() == 0

    fixed = json.loads(meta_file.read_text(encoding="utf-8"))
    entry = (fixed.get("date_index") or {}).get("20260201")
    assert isinstance(entry, dict)
    assert entry.get("exchange_coverage") == ["BJ", "SH", "SZ"]
    assert entry.get("expected_exchanges") == ["SH", "SZ", "BJ"]
    assert entry.get("missing_exchanges") == []
    assert entry.get("coverage_status") == "complete"
    assert entry.get("snapshot_publication") == (publication if proof_matches else None)
