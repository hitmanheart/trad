"""
文件路径：tests/unit/zservices/test_candidate_generation_config_per_trader.py
文件名：test_candidate_generation_config_per_trader.py
主要功能/职责：验证 CandidateGeneration per-trader 配置合并契约（不造假值，仅 dict merge）。
"""

from __future__ import annotations

from pathlib import Path

from zservices.trading.candidate_generation_config.index_service import (
    DEFAULT_CANDIDATE_GENERATION_VERSION_ID,
    CandidateGenerationConfigRegistry,
    load_effective_candidate_generation_config_readonly,
    resolve_candidate_generation_config_for_trader,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_resolve_candidate_generation_config_for_trader_merges_default_and_specific() -> None:
    base = {
        "score_field": "avg_amount_60d",
        "min_avg_amount_60d": 0.0,
        "per_trader": {
            "default": {
                "score_field": "float_mv",
                "min_avg_amount_60d": 1000.0,
            },
            "trend": {
                "min_return_20d": 0.05,
            },
        },
    }

    trend = resolve_candidate_generation_config_for_trader(base, trader_type="trend")
    assert trend["score_field"] == "float_mv"
    assert trend["min_avg_amount_60d"] == 1000.0
    assert trend["min_return_20d"] == 0.05

    stable = resolve_candidate_generation_config_for_trader(base, trader_type="stable")
    assert stable["score_field"] == "float_mv"
    assert stable["min_avg_amount_60d"] == 1000.0
    assert "min_return_20d" not in stable

    # 不应修改输入 dict
    assert base["score_field"] == "avg_amount_60d"


def test_generate_candidates_by_trader_exposes_role_contract_diagnostics() -> None:
    import pandas as pd

    from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
    from zservices.trading.candidate_generation_service import generate_candidates_by_trader

    request = CandidateGenerationRequest(
        as_of_date="2026-03-24",
        universe_symbols=["000001.SZ", "000002.SZ"],
        trader_types=["opportunistic", "explorer"],
        max_candidates_by_trader={"opportunistic": 2, "explorer": 2},
    )
    stock_pool = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "avg_amount_60d": [1000.0, 1000.0],
            "float_mv_billion": [20.0, 20.0],
            "return_20d": [0.18, -0.12],
            "volatility_20d": [0.30, 0.30],
        }
    )

    result = generate_candidates_by_trader(request, stock_pool=stock_pool, config={})
    per_trader = _require_object(result.diagnostics["per_trader"])
    opportunistic = _require_object(per_trader["opportunistic"])
    explorer = _require_object(per_trader["explorer"])

    assert opportunistic["role_contract_version"] == "controlled_offensive_v2"
    assert "受控进攻" in _require_text(opportunistic["role_identity"])
    assert "return_20d(asymmetric_positive_preference_v2)" in _require_texts(opportunistic["divergence_seed_fields"])
    assert explorer["role_contract_version"] == "explorer_repair_v1"
    assert "结构修复" in _require_text(explorer["role_identity"])
    assert "return_20d(repair_zone_preference)" in _require_texts(explorer["divergence_seed_fields"])


def test_candidate_generation_excludes_nonfinite_discovery_factors() -> None:
    import math

    import pandas as pd

    from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
    from zservices.trading.candidate_generation_service import generate_candidates_by_trader

    request = CandidateGenerationRequest(
        as_of_date="2026-09-30",
        universe_symbols=["000001.SZ", "000002.SZ"],
        trader_types=["trend"],
        max_candidates_by_trader={"trend": 2},
    )
    stock_pool = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "avg_amount_60d": [1000.0, 1000.0],
            "float_mv_billion": [20.0, 20.0],
            "return_20d": [math.nan, 0.10],
            "volatility_20d": [0.20, 0.20],
        }
    )

    result = generate_candidates_by_trader(request, stock_pool=stock_pool, config={})

    assert result.candidate_symbols_by_trader["trend"] == ["000002.SZ"]
    quality = _require_object(result.diagnostics["discovery_feature_quality"])
    assert quality["rows_dropped"] == 1


def test_candidate_generation_accepts_numpy_numeric_discovery_factors() -> None:
    import numpy as np
    import pandas as pd

    from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
    from zservices.trading.candidate_generation_service import generate_candidates_by_trader

    request = CandidateGenerationRequest(
        as_of_date="2026-09-30",
        universe_symbols=["000001.SZ"],
        trader_types=["trend"],
        max_candidates_by_trader={"trend": 1},
    )
    stock_pool = pd.DataFrame(
        {
            "symbol": np.array(["000001.SZ"]),
            "avg_amount_60d": np.array([1000], dtype=np.int64),
            "float_mv_billion": np.array([20.0], dtype=np.float32),
            "return_20d": np.array([0.10], dtype=np.float32),
            "volatility_20d": np.array([0.20], dtype=np.float32),
        }
    )

    result = generate_candidates_by_trader(request, stock_pool=stock_pool, config={})

    assert result.candidate_symbols_by_trader["trend"] == ["000001.SZ"]
    quality = _require_object(result.diagnostics["discovery_feature_quality"])
    assert quality["rows_dropped"] == 0


def test_candidate_generation_registry_bootstrap_uses_fix_fengge1_version(tmp_path: Path) -> None:
    reg = CandidateGenerationConfigRegistry(base_dir=str(tmp_path / "runtime_data"))
    reg.ensure_bootstrap_defaults(env_tag="global")
    current = reg.get_current("global") or {}
    assert str(current.get("version_id") or "") == DEFAULT_CANDIDATE_GENERATION_VERSION_ID


def test_candidate_generation_registry_bootstrap_does_not_rewrite_unchanged_data(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reg = CandidateGenerationConfigRegistry(base_dir=str(tmp_path / "runtime_data"))
    reg.ensure_bootstrap_defaults(env_tag="global")
    writes: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(reg, "_save", lambda env_tag, data: writes.append((env_tag, data)))

    reg.ensure_bootstrap_defaults(env_tag="global")

    assert writes == []


def test_candidate_generation_readonly_loader_does_not_bootstrap_registry(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.candidate_generation_config.index_service as index_service

    reg = CandidateGenerationConfigRegistry(base_dir=str(tmp_path / "runtime_data"))
    monkeypatch.setattr(index_service, "_get_default_candidate_generation_config_registry", lambda: reg)

    config, version_id = load_effective_candidate_generation_config_readonly({}, env_tag="global")

    assert config == {}
    assert version_id is None
    assert not (tmp_path / "runtime_data" / "candidate_generation_registry__global.json").exists()
