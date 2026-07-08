# 文件路径：tests/unit/zservices/preflight/test_readout_index_service.py
# 文件名：test_readout_index_service.py
# 文件职责：回归保护 preflight/readout canonical 入口的最小调度契约。

from __future__ import annotations

from typing import Any

import pytest

import zservices.preflight.readout.index_service as index_service


def test_generate_review_readout_artifact_dispatches_to_requested_generator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(("cloud_review_payload", dict(kwargs)))
        return {"status": "ok", "source": "fake"}

    monkeypatch.setattr(index_service, "generate_cloud_review_payload", _fake_generator)

    out = index_service.generate_review_readout_artifact(
        artifact_kind="cloud_review_payload",
        input_root="runtime_data",
        output_root="runtime_data/test",
        write=False,
    )

    assert out == {"status": "ok", "source": "fake"}
    assert calls == [
        (
            "cloud_review_payload",
            {
                "input_root": "runtime_data",
                "output_root": "runtime_data/test",
                "write": False,
            },
        )
    ]


def test_generate_review_readout_artifact_dispatches_trading_plan_brief(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "source": "brief"}

    monkeypatch.setattr(index_service, "generate_trading_plan_briefing_report", _fake_generator)

    out = index_service.generate_review_readout_artifact(
        artifact_kind="trading_plan_brief",
        plan_root="reports/trader_plans",
        output_root="runtime_data/test",
        write=True,
    )

    assert out == {"status": "ok", "source": "brief"}
    assert calls == [
        {
            "plan_root": "reports/trader_plans",
            "output_root": "runtime_data/test",
            "write": True,
        }
    ]


def test_generate_review_readout_artifact_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unsupported_review_readout_artifact_kind"):
        index_service.generate_review_readout_artifact(artifact_kind="unknown")


def test_readout_index_reexports_redis_readout_cache_surface(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(index_service, "readout_cache_get_json", lambda _key: {"status": "cached"})

    assert index_service.CATALOG_UI_MODEL_KEY_PREFIX.startswith("trad:readout_cache_v1:")
    assert index_service.readout_cache_get_json("demo") == {"status": "cached"}
    assert callable(index_service.readout_cache_set_json)
    assert callable(index_service.readout_cache_delete)
    assert callable(index_service.probe_readout_cache_keys)


def test_readout_index_reexports_weekly_evidence_progress_surface(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_generator(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ok", "source": "weekly_progress"}

    monkeypatch.setattr(index_service, "generate_weekly_evidence_progress_report", _fake_generator)

    out = index_service.generate_weekly_evidence_progress_report(min_weeks_target=6, write=False)

    assert out == {"status": "ok", "source": "weekly_progress"}
    assert calls == [{"min_weeks_target": 6, "write": False}]
    assert index_service.WEEKLY_EVIDENCE_PROGRESS_OUT_LAST.name == "weekly_evidence_progress_last.json"
