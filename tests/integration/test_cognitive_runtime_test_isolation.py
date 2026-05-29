"""
文件路径：tests/integration/test_cognitive_runtime_test_isolation.py
文件名：test_cognitive_runtime_test_isolation.py
文件职责：验证认知层服务在测试态默认只写 `runtime_data/test/*`，不会污染正式 latest 指针。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from zservices.market_env.model_feature_contract import get_market_env_model_feature_names
from zservices.market_env.regime_similarity_service import generate_market_env_regime_similarity_report
from zservices.preflight.review_case_pack_service import generate_review_case_pack_report
from zservices.preflight.review_memory_service import generate_review_memory_report
from zservices.preflight.strategy_quality_service import generate_strategy_quality_report
from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report


class _IdentityScaler:
    def transform(self, values: Any) -> Any:
        return values


_MARKET_ENV_PROBABILITY_JSON = (
    '{"high_volatility":0.05,"low_volatility":0.15,'
    '"trend_up":0.65,"trend_down":0.05,"neutral":0.10}'
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_cognitive_services_write_only_to_runtime_data_test(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    feature_names = list(get_market_env_model_feature_names())
    frame = pd.DataFrame(
        [
            {"trade_date": "2026-03-01", "market_env_model_version_id": "demo_v1", "market_env_probability_distribution_json": _MARKET_ENV_PROBABILITY_JSON, "market_trend_direction": "sideways", "market_trend_strength": 0.1, "market_volatility_state": "medium", **{name: 0.1 for name in feature_names}},
            {"trade_date": "2026-03-03", "market_env_model_version_id": "demo_v1", "market_env_probability_distribution_json": _MARKET_ENV_PROBABILITY_JSON, "market_trend_direction": "up", "market_trend_strength": 0.5, "market_volatility_state": "low", **{name: 0.2 for name in feature_names}},
        ]
    )
    csv_path = tmp_path / "runtime_data" / "market_env_daily_facts" / "demo.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(csv_path, index=False)
    _write_json(tmp_path / "runtime_data" / "market_env_daily_facts_last.json", {"model_feature_profile": "index_core_v2", "model_feature_count": len(feature_names), "files_by_index_symbol": {"000001.SH": {"path": "runtime_data/market_env_daily_facts/demo.csv"}}})
    _write_json(tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json", {"trading_plan": {"orders": [], "status": "ok"}, "trade_gate": {"trade_enabled": True}, "diagnostics": {"market_env": {}, "team_seat_budget": {"seats": {}}, "market_env_trader_suggestion": {"suggestions": {}}}})
    _write_json(tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", {"stock_selection_by_trader": {"stable": {"selected_symbols": ["600001.SH"]}}})
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "summary": "ok", "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 5}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {"action_items": []}})
    monkeypatch.setattr("zservices.market_env.regime_similarity_service._load_scaler", lambda *_args, **_kwargs: (_IdentityScaler(), "identity"))

    generate_market_env_regime_similarity_report(as_of_date=as_of, write=True)
    generate_trading_plan_briefing_report(as_of_date=as_of, write=True)
    generate_review_case_pack_report(as_of_date=as_of, write=True)
    generate_review_memory_report(as_of_date=as_of, write=True)
    generate_strategy_quality_report(as_of_date=as_of, write=True)

    assert (tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json").exists()
    assert (tmp_path / "runtime_data" / "test" / "trading_plan_brief_last.json").exists()
    assert (tmp_path / "runtime_data" / "test" / "review" / "review_case_pack_last.json").exists()
    assert (tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json").exists()
    assert (tmp_path / "runtime_data" / "test" / "review" / "strategy_quality_last.json").exists()
    assert not (tmp_path / "runtime_data" / "market_env_regime_similarity_last.json").exists()
    assert not (tmp_path / "runtime_data" / "trading_plan_brief_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "review_case_pack_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "review_memory_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "strategy_quality_last.json").exists()
