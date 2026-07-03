"""
文件路径：tests/unit/zservices/providers/test_distribution_risk_feature_provider.py
文件名：test_distribution_risk_feature_provider.py
文件职责：验证 distribution_risk feature provider 的只读 history 读取与 stock_df attach 语义。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import SupportsFloat, SupportsIndex, SupportsInt

import pandas as pd

from share.contracts.distribution_risk_contracts import (
    DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS as CONTRACT_DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS,
)
from zservices.providers.distribution_risk_feature_provider import (
    DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS,
    DistributionRiskFeatureProvider,
)


def _datetime_index(index: object) -> pd.DatetimeIndex:
    assert isinstance(index, pd.DatetimeIndex)
    return index


def _scalar_float(value: object) -> float:
    assert isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex)
    return float(value)


def _scalar_int(value: object) -> int:
    assert isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex)
    return int(value)


def _write_fact(path: Path, *, trade_date: str, symbol: str, risk_score: float, confidence_score: float, risk_level: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "as_of_date": trade_date,
                "fact_map": {
                    symbol: {
                        "risk_score": risk_score,
                        "confidence_score": confidence_score,
                        "risk_level": risk_level,
                        "dragon_tiger_sell_pressure_score": round(risk_score / 10.0, 4),
                        "market_confirmation_score": round(confidence_score / 10.0, 4),
                    }
                },
            }
        ),
        encoding="utf-8",
    )


def test_distribution_risk_feature_provider_re_exports_contract_columns() -> None:
    assert DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS == CONTRACT_DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS


def test_distribution_risk_feature_provider_attaches_history_features(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    history_dir = runtime_root / "distribution_risk_fact_history"
    _write_fact(
        history_dir / "20260527__demo.json",
        trade_date="2026-05-27",
        symbol="AAA.SZ",
        risk_score=40.0,
        confidence_score=20.0,
        risk_level="medium",
    )
    _write_fact(
        history_dir / "20260528__demo.json",
        trade_date="2026-05-28",
        symbol="AAA.SZ",
        risk_score=70.0,
        confidence_score=50.0,
        risk_level="high",
    )
    _write_fact(
        history_dir / "20260529__demo.json",
        trade_date="2026-05-29",
        symbol="AAA.SZ",
        risk_score=90.0,
        confidence_score=80.0,
        risk_level="critical",
    )

    provider = DistributionRiskFeatureProvider(runtime_root=runtime_root)
    stock_df = pd.DataFrame(
        {
            "close": [10.0, 10.5, 11.0],
        },
        index=pd.to_datetime(["2026-05-27", "2026-05-28", "2026-05-29"]),
    )

    out = provider.attach_distribution_risk_features_to_stock_df(
        stock_df=stock_df,
        symbol="AAA.SZ",
    )

    assert list(_datetime_index(out.index).strftime("%Y-%m-%d")) == ["2026-05-27", "2026-05-28", "2026-05-29"]
    assert _scalar_float(out.loc[pd.Timestamp("2026-05-27"), "distribution_risk_score"]) == 40.0
    assert _scalar_float(out.loc[pd.Timestamp("2026-05-28"), "rolling_3d_distribution_risk_score_mean"]) == 55.0
    assert _scalar_float(out.loc[pd.Timestamp("2026-05-29"), "rolling_3d_distribution_risk_score_mean"]) == 200.0 / 3.0
    assert _scalar_float(out.loc[pd.Timestamp("2026-05-29"), "rolling_3d_distribution_risk_score_max"]) == 90.0
    assert _scalar_float(out.loc[pd.Timestamp("2026-05-29"), "rolling_3d_confidence_score_mean"]) == 50.0
    assert _scalar_int(out.loc[pd.Timestamp("2026-05-29"), "rolling_3d_high_or_critical_days"]) == 2
