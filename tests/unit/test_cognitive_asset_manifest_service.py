"""
文件路径：tests/unit/test_cognitive_asset_manifest_service.py
文件名：test_cognitive_asset_manifest_service.py
文件职责：保护认知资产清单服务的最小契约，避免新人 / 新 AI 又找错正式财富入口。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

from zservices.preflight.cognitive_asset_manifest_service import (
    _ASSET_SPECS,
    _extract_as_of_date,
    generate_cognitive_asset_manifest,
)


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_cognitive_asset_manifest_specs_are_typed() -> None:
    hints = get_type_hints(_extract_as_of_date)

    assert _ASSET_SPECS[0]["key"] == "review_case_pack"
    assert isinstance(_ASSET_SPECS[0]["snapshot_path"], Path)
    assert isinstance(_ASSET_SPECS[0]["history_dir"], Path)
    assert _ASSET_SPECS[0]["required"] is True
    assert hints["return"] is str


def test_generate_cognitive_asset_manifest_reads_formal_assets_and_writes_test_root(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "test"

    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-29", "source_lane": "real"}},
    )
    _write_json(
        input_root / "review" / "review_memory_last.json",
        {"as_of_date": "2026-03-29", "active_experience_warnings": [{"code": "x"}]},
    )
    _write_json(
        input_root / "review" / "strategy_quality_last.json",
        {"as_of_date": "2026-03-29", "summary": {"primary_focus_code": "x"}},
    )

    manifest = generate_cognitive_asset_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )

    assert manifest["status"] == "ok"
    assert manifest["read_only"] is True
    assert manifest["as_of_date"] == "2026-03-29"
    assert _require_texts(manifest["recommended_read_order"])[:3] == [
        "review_case_pack",
        "review_memory",
        "strategy_quality",
    ]
    assert manifest["missing_required_assets"] == []
    assert (output_root / "review" / "cognitive_asset_manifest_last.json").exists()
    assert not (input_root / "review" / "cognitive_asset_manifest_last.json").exists()


def test_generate_cognitive_asset_manifest_marks_missing_required_assets(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root / "test"

    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-29", "source_lane": "real"}},
    )

    manifest = generate_cognitive_asset_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )

    assert manifest["status"] == "missing_required_assets"
    assert manifest["missing_required_assets"] == ["review_memory", "strategy_quality"]
    assert (output_root / "review" / "cognitive_asset_manifest_last.json").exists()
