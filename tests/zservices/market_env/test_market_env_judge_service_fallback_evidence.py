"""
文件路径: tests/zservices/market_env/test_market_env_judge_service_fallback_evidence.py
文件名: test_market_env_judge_service_fallback_evidence.py
主要功能/职责: 验证 MarketEnvJudgeService 在输入缺失/无效时保持回退语义不变，并 best-effort 写入 legacy fallback 证据。
"""

from __future__ import annotations

import json

import pandas as pd

from share.types.market_environment_types import MarketEnvironment
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


def test_market_env_judge_service_records_evidence_on_empty_index_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    # Ensure deterministic evidence output:
    # the production code only writes on power-of-two counters to avoid I/O storms.
    # When running the full test suite, other tests may have already incremented the
    # module-level counters, so we reset them here.
    import zservices.market_env.market_env_judge_service_heavy_mixin as heavy

    monkeypatch.setattr(heavy, "_FALLBACK_COUNTERS", {}, raising=False)

    svc = MarketEnvJudgeService()
    out = svc.judge_market_state(index_data=pd.DataFrame())

    # Business behavior must remain stable: empty input falls back to NEUTRAL.
    assert out.environment == MarketEnvironment.NEUTRAL

    evidence_path = tmp_path / "runtime_data" / "legacy_fallback_counters.json"
    raw = json.loads(evidence_path.read_text(encoding="utf-8"))

    module_key = "zservices.market_env.market_env_judge_service"
    assert raw["schema_version"] == 1
    assert module_key in raw["modules"]
    assert raw["modules"][module_key]["index_data_empty"] == 1
