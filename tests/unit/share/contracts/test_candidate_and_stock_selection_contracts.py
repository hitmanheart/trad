"""
文件路径：tests/unit/share/contracts/test_candidate_and_stock_selection_contracts.py
文件名：test_candidate_and_stock_selection_contracts.py
文件职责：验证候选生成与选股契约的只读 Mapping 输入边界和稳定序列化输出。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import get_type_hints

from share.contracts.candidate_generation_contracts import (
    CandidateGenerationRequest,
    CandidateGenerationResult,
)
from share.contracts.stock_selection_contracts import StockSelectionRequest, StockSelectionResult


def test_candidate_generation_contract_accepts_readonly_mapping_inputs() -> None:
    hints = get_type_hints(CandidateGenerationRequest)
    result_hints = get_type_hints(CandidateGenerationResult)
    request = CandidateGenerationRequest(
        as_of_date="2026-07-08",
        universe_symbols=["000001.SZ"],
        trader_types=["stable"],
        market_env=MappingProxyType({"regime": "trend_up", "confidence": 0.7}),
        stock_selector_version_id="selector_demo",
        stock_selector_manifest_path="runtime_data/stock_selection_lgbm_ranker/demo.json",
        feature_set_id="features_demo",
        prediction_run_id="prediction_demo",
    )
    result = CandidateGenerationResult(
        request=request,
        base_trade_date="2026-07-08",
        diagnostics=MappingProxyType({"status": "ready"}),
    )

    assert hints["market_env"] == Mapping[str, object] | None
    assert result_hints["diagnostics"] == Mapping[str, object]
    assert request.to_dict()["market_env"] == {"regime": "trend_up", "confidence": 0.7}
    assert request.to_dict()["stock_selector_version_id"] == "selector_demo"
    assert request.to_dict()["prediction_run_id"] == "prediction_demo"
    assert result.to_dict()["diagnostics"] == {"status": "ready"}


def test_stock_selection_contract_accepts_readonly_mapping_inputs() -> None:
    hints = get_type_hints(StockSelectionRequest)
    result_hints = get_type_hints(StockSelectionResult)
    request = StockSelectionRequest(
        trader_type="stable",
        as_of_date="2026-07-08",
        market_context=MappingProxyType({"market": "neutral"}),
        symbol_config=MappingProxyType({"max_symbols": 5}),
    )
    result = StockSelectionResult(
        request=request,
        selected_symbols=["000001.SZ"],
        ranked_symbols=["000001.SZ", "000002.SZ"],
        ranked_scores=[0.9, 0.2],
        diagnostics=MappingProxyType({"source": "selector_payload"}),
    )

    assert hints["market_context"] == Mapping[str, object] | None
    assert hints["symbol_config"] == Mapping[str, object] | None
    assert result_hints["diagnostics"] == Mapping[str, object]
    assert result_hints["ranked_symbols"] == list[str]
    assert result_hints["ranked_scores"] == list[float]
    assert request.to_dict()["market_context"] == {"market": "neutral"}
    assert request.to_dict()["symbol_config"] == {"max_symbols": 5}
    assert result.to_dict()["diagnostics"] == {"source": "selector_payload"}
    assert result.to_dict()["ranked_symbols"] == ["000001.SZ", "000002.SZ"]
    assert result.to_dict()["ranked_scores"] == [0.9, 0.2]
