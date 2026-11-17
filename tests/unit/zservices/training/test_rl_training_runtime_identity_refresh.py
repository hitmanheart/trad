"""File path: tests/unit/zservices/training/test_rl_training_runtime_identity_refresh.py
File name: test_rl_training_runtime_identity_refresh.py
File responsibility: verify final candidate identity refresh before policy RAW replay.
"""

import json
from pathlib import Path

import pandas as pd

from share.contracts.market_env_contracts import D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    _refresh_candidate_lane_identity_snapshot,
)


def test_refresh_candidate_lane_identity_snapshot_updates_only_matching_candidate(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text("final-manifest", encoding="utf-8")
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "rl_incumbents": {
                    "by_trader": {
                        "stable": {
                            "artifact_id": "candidate",
                            "manifest_content_identity": {
                                "status": "ok",
                                "path": str(manifest_path),
                                "size_bytes": 1,
                                "content_digest": "stale",
                            },
                            "model_content_identity": {},
                            "metadata_content_identity": {},
                        },
                        "trend": {
                            "artifact_id": "incumbent",
                            "manifest_content_identity": {
                                "status": "ok",
                                "path": str(manifest_path),
                                "size_bytes": 1,
                                "content_digest": "leave-me",
                            },
                            "model_content_identity": {},
                            "metadata_content_identity": {},
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    _refresh_candidate_lane_identity_snapshot(
        snapshot_path=snapshot_path,
        trader_type="stable",
        artifact_id="candidate",
    )

    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    stable = payload["rl_incumbents"]["by_trader"]["stable"]
    trend = payload["rl_incumbents"]["by_trader"]["trend"]
    assert stable["manifest_content_identity"]["content_digest"] != "stale"
    assert stable["identity_refresh"]["status"] == "refreshed_before_replay"
    assert trend["manifest_content_identity"]["content_digest"] == "leave-me"


def test_research_bound_market_env_fallback_is_run_local_and_content_bound(
    tmp_path: Path, monkeypatch: object,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.trading.replay import index_service
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        build_replay_bound_market_env_identity,
    )

    monkeypatch.chdir(tmp_path)  # type: ignore[attr-defined]
    monkeypatch.setattr(  # type: ignore[attr-defined]
        index_service,
        "_load_replay_generation_base_config",
        lambda: type("Config", (), {"candidate_ohlcv_lookback_days": 7})(),
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "research_model_v1",
                    "market_env_features": {"index_symbol": "000001.SH", "lookback_days": 20},
                    "observation_contract": {"feature_group_counts": {"market_env": 1}},
                }
            }
        ),
        encoding="utf-8",
    )
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps({"incumbents": {"stable": {"manifest_path": str(manifest_path)}}}),
        encoding="utf-8",
    )
    calendar = pd.read_csv(
        facts._resolve_trading_calendar_path(), dtype={"cal_date": str, "is_open": str}
    )
    calendar_dates = pd.to_datetime(calendar["cal_date"], format="%Y%m%d", errors="coerce")
    open_days = calendar.loc[
        (calendar["is_open"].astype(str) == "1")
        & (calendar_dates >= pd.Timestamp("2025-09-01"))
        & (calendar_dates <= pd.Timestamp("2026-01-08")),
        "cal_date",
    ]
    dates = pd.DatetimeIndex(
        pd.to_datetime(open_days, format="%Y%m%d"), name="trade_date"
    )
    frame = pd.DataFrame(
        {
            "market_env_model_version_id": "research_model_v1",
            **{name: 0.2 for name in D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES},
        },
        index=dates,
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        facts,
        "load_bound_market_env_daily_facts_frame",
        lambda **_kwargs: (pd.DataFrame(), {"status": "bound_range_not_covered_end"}),
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        facts,
        "build_market_env_daily_facts_frame_for_model_version",
        lambda **_kwargs: (frame, {"status": "ready", "pointer_updated": False}),
    )
    bound_frames: dict[tuple[str, str], pd.DataFrame] = {}
    identity = build_replay_bound_market_env_identity(
        registry_path=str(registry_path),
        trader_types=["stable"],
        plan_dates=["2026-01-07", "2026-01-08"],
        bound_frames=bound_frames,
        allow_research_bound_facts=True,
    )
    assert identity["stable"]["model_version_id"] == "research_model_v1"
    assert identity["stable"]["frame"]["sha256"]
    assert ("000001.SH", "research_model_v1") in bound_frames
    assert not (tmp_path / "market_env_daily_facts_last.json").exists()
