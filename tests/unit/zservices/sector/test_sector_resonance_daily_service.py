"""
文件路径：tests/unit/zservices/sector/test_sector_resonance_daily_service.py
文件名：test_sector_resonance_daily_service.py
文件职责：验证板块共振日级 facts-only research 产物写盘与边界纪律。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from zservices.sector.sector_resonance_daily_service import generate_sector_resonance_daily_report


def _json_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


class _DummyProvider:
    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        pass

    def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:
        idx = pd.to_datetime(["2026-05-13"])
        return pd.DataFrame(
            {
                "sector_heat_resonance_score": [0.42],
                "sector_breadth_ratio": [0.63],
                "sector_concentration_hhi": [0.27],
            },
            index=idx,
        )


def test_generate_sector_resonance_daily_report_writes_facts_only_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.sector.sector_resonance_daily_service.SectorFeatureProvider",
        _DummyProvider,
    )

    out = generate_sector_resonance_daily_report(as_of_date="2026-05-13", write=True)

    assert out["status"] == "ready"
    assert out["research_only"] is True
    assert out["facts_only"] is True
    assert out["formal_use_allowed"] is False
    latest = _json_object(out["latest"])
    assert latest["sector_heat_resonance_score"] == 0.42
    assert latest["sector_breadth_ratio"] == 0.63
    assert latest["sector_concentration_hhi"] == 0.27
    last_path = tmp_path / "runtime_data" / "sector_resonance_daily_last.json"
    manifest_path = tmp_path / "runtime_data" / "sector_resonance_daily_manifest_last.json"
    assert last_path.exists()
    assert manifest_path.exists()
    payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert payload["usage_boundary"] == "sector_resonance_daily_research_only"
    assert "trading_policy_input" in payload["must_not_read_as"]
