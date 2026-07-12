"""
文件路径：tests/unit/test_regime_similarity_service.py
文件名：test_regime_similarity_service.py
文件职责：验证历史相似环境服务复用 12 维特征、稳定写入测试隔离路径，并按距离排序输出。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from zservices.market_env.model_feature_contract import (
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2,
    get_market_env_model_feature_names,
)
from zservices.market_env.regime_similarity_service import generate_market_env_regime_similarity_report


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


class _IdentityScaler:
    def transform(self, values: Any) -> Any:
        return values


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_regime_similarity_report_reads_model_feature_columns_and_writes_test_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    feature_names = list(get_market_env_model_feature_names(profile=MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2))
    frame = pd.DataFrame(
        [
            {
                "trade_date": "2026-03-01",
                "market_env_model_version_id": "demo_v1",
                "market_env_probability_distribution_json": json.dumps(
                    {"trend_up": 0.2, "neutral": 0.6, "trend_down": 0.1},
                    ensure_ascii=False,
                ),
                **{name: 0.1 for name in feature_names},
            },
            {
                "trade_date": "2026-03-02",
                "market_env_model_version_id": "demo_v1",
                "market_env_probability_distribution_json": json.dumps(
                    {"trend_up": 0.7, "neutral": 0.2, "trend_down": 0.05},
                    ensure_ascii=False,
                ),
                **{name: 0.2 for name in feature_names},
            },
            {
                "trade_date": "2026-03-03",
                "market_env_model_version_id": "demo_v1",
                "market_env_probability_distribution_json": json.dumps(
                    {"trend_up": 0.72, "neutral": 0.18, "trend_down": 0.05},
                    ensure_ascii=False,
                ),
                **{name: 0.21 for name in feature_names},
            },
        ]
    )
    csv_path = tmp_path / "runtime_data" / "market_env_daily_facts" / "demo.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(csv_path, index=False)
    _write_json(
        tmp_path / "runtime_data" / "market_env_daily_facts_last.json",
        {
            "model_feature_profile": "index_core_v2",
            "model_feature_count": len(feature_names),
            "files_by_index_symbol": {"000001.SH": {"path": "runtime_data/market_env_daily_facts/demo.csv"}},
        },
    )
    monkeypatch.setattr("zservices.market_env.regime_similarity_service._load_scaler", lambda *_args, **_kwargs: (_IdentityScaler(), "identity"))

    out = generate_market_env_regime_similarity_report(as_of_date="2026-03-03", write=True, top_k=2)

    assert out["status"] == "ok"
    assert out["model_feature_count"] == len(feature_names)
    assert out["feature_names"] == feature_names
    similar_days = _require_object_rows(out["similar_days"])
    assert similar_days[0]["trade_date"] == "2026-03-02"
    assert similar_days[0]["probability_market_top1"] == "trend_up"
    assert similar_days[0]["probability_market_top1_probability"] == 0.7
    assert "market_environment" not in similar_days[0]
    assert _require_object(out["target_regime"])["probability_market_top1"] == "trend_up"
    assert (tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json").exists()
    assert not (tmp_path / "runtime_data" / "market_env_regime_similarity_last.json").exists()


def test_regime_similarity_report_fail_closed_when_feature_columns_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    csv_path = tmp_path / "runtime_data" / "market_env_daily_facts" / "demo.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "trade_date": "2026-03-03",
                "market_env_model_version_id": "demo_v1",
                "market_env_probability_distribution_json": json.dumps({"trend_up": 0.7}, ensure_ascii=False),
            }
        ]
    ).to_csv(csv_path, index=False)
    _write_json(
        tmp_path / "runtime_data" / "market_env_daily_facts_last.json",
        {
            "model_feature_profile": "index_core_v2",
            "model_feature_count": len(get_market_env_model_feature_names(profile=MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2)),
            "files_by_index_symbol": {"000001.SH": {"path": "runtime_data/market_env_daily_facts/demo.csv"}},
        },
    )

    out = generate_market_env_regime_similarity_report(as_of_date="2026-03-03", write=True)

    assert out["status"] == "missing_feature_columns"
    assert out["missing_feature_names"]
    assert (tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json").exists()
    history_files = list((tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_history").glob("2026-03-03__000001.SH__*.json"))
    assert history_files
