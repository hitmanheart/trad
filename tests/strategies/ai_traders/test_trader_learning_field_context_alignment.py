"""
文件路径：tests/strategies/ai_traders/test_trader_learning_field_context_alignment.py
文件名：test_trader_learning_field_context_alignment.py
文件职责：保护 4 个 trader 在统一 learning-fields hook 下，对 `sector / market_env` 上下文特征的最小读取口径一致，避免后续各接各的导致脑裂。

我们想做什么（目标）：
- 验证 `stable / trend / opportunistic / explorer` 在未依赖 shadow 产物时，也能统一吐出同一口径的技术+上下文特征快照。

为什么要做（贴近炒股赚钱）：
- 如果 trader 看到的板块和市场背景口径不一致，就会把“环境差异”误学成“交易能力差异”，后续很容易做出错误买卖计划。

做完如何判断有没有用（验收）：
- 4 个 trader 的 `technical_feature_snapshot` 都包含同一组 `sector_* / market_*` 核心字段，且 trader 自己的市场适配建议字段不缺失。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from unittest.mock import MagicMock

import pandas as pd
import pytest

from strategies.ai_traders.trader_explorer import ExplorerTrader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader


class _LearningFieldsTrader(Protocol):
    config: dict[str, object]
    logger: object

    def generate_learning_fields(
        self,
        ohlcv: pd.DataFrame,
        prediction: dict[str, object] | None = None,
        portfolio_context: dict[str, object] | None = None,
    ) -> dict[str, object]: ...


TraderFactory = Callable[[], _LearningFieldsTrader]


def _make_ohlcv_with_sector() -> pd.DataFrame:
    rows = []
    base = 10.0
    for idx in range(70):
        close = base + idx * 0.05
        rows.append(
            {
                "symbol": "000001.SZ",
                "open": close - 0.01,
                "high": close + 0.03,
                "low": close - 0.03,
                "close": close,
                "volume": 1_000_000 + idx * 1000,
                "sector_pct_change": 0.012,
                "sector_turnover_rate": 1.8,
                "sector_count": 7,
                "industry_net_amount": 123456789.0,
                "industry_net_amount_rate": 0.18,
                "concept_net_amount": 23456789.0,
                "concept_net_amount_rate": 0.07,
                "cyq_winner_rate": 0.61,
                "cyq_cost_50pct": 10.5,
                "cyq_cost_band_width": 1.8,
                "cyq_price_to_cost50": 0.06,
            }
        )
    return pd.DataFrame(rows)


def _portfolio_context() -> dict[str, object]:
    return {
        "market_env_snapshot": {
            "status": "success",
            "confidence": 0.92,
            "trend_strength": 0.66,
            "probability_distribution": {
                "high_volatility": 0.04,
                "low_volatility": 0.10,
                "trend_up": 0.70,
                "trend_down": 0.06,
                "neutral": 0.10,
            },
        },
    }


def _dict_or_empty(value: object) -> dict:
    return value if isinstance(value, dict) else {}


@pytest.mark.parametrize(
    ("trader_name", "factory"),
    [
        ("stable", lambda: StableTrader.__new__(StableTrader)),
        ("trend", lambda: TrendTrader({"position_size": 0.15})),
        ("opportunistic", lambda: OpportunisticTrader({"position_size": 0.10})),
        ("explorer", lambda: ExplorerTrader({"position_size": 0.12})),
    ],
)
def test_all_traders_emit_shared_contextual_learning_feature_snapshot(
    trader_name: str,
    factory: TraderFactory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    trader = factory()
    if trader_name == "stable":
        trader.config = {}
        trader.logger = MagicMock()

    out = trader.generate_learning_fields(
        _make_ohlcv_with_sector(),
        {"action": "buy", "position": 0.1, "confidence": 0.6},
        portfolio_context=_portfolio_context(),
    )

    tech = _dict_or_empty(out.get("technical_feature_snapshot"))
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0
    assert float(tech.get("sector_pct_change") or 0.0) == pytest.approx(0.012)
    assert float(tech.get("sector_turnover_rate") or 0.0) == pytest.approx(1.8)
    assert int(tech.get("sector_count") or 0) == 7
    assert float(tech.get("industry_net_amount") or 0.0) == pytest.approx(123456789.0)
    assert float(tech.get("industry_net_amount_rate") or 0.0) == pytest.approx(0.18)
    assert float(tech.get("concept_net_amount") or 0.0) == pytest.approx(23456789.0)
    assert float(tech.get("concept_net_amount_rate") or 0.0) == pytest.approx(0.07)
    assert float(tech.get("cyq_winner_rate") or 0.0) == pytest.approx(0.61)
    assert float(tech.get("cyq_cost_50pct") or 0.0) == pytest.approx(10.5)
    assert float(tech.get("cyq_cost_band_width") or 0.0) == pytest.approx(1.8)
    assert float(tech.get("cyq_price_to_cost50") or 0.0) == pytest.approx(0.06)
    assert str(tech.get("market_env_probability_top1") or "") == "trend_up"
    assert float(tech.get("market_env_probability_top1_probability") or 0.0) == pytest.approx(0.70)
    assert float(tech.get("market_env_probability_top2_margin") or 0.0) == pytest.approx(0.60)
    assert int(tech.get("market_env_probability_missing_flag") or 0) == 0
    assert "market_environment" not in tech
    assert "market_risk_level" not in tech
    assert "market_trend_direction" not in tech
    assert "market_volatility_state" not in tech
    assert float(tech.get("market_trend_strength") or 0.0) == pytest.approx(0.66)
    assert float(tech.get("market_env_confidence") or 0.0) == pytest.approx(0.92)
    assert "market_suggested_cap_factor" not in tech
    assert "market_adaptation_score" not in tech
    assert "market_recommended_position_size" not in tech
    assert "trader_intended_target_position" not in out
    assert "urgency" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out
