"""
文件路径：tests/unit/zservices/preflight/test_rl_attribution_service.py
文件名：test_rl_attribution_service.py
文件职责：保护 RL 归因对 formal-current 与 policy_raw 研究证据通道的明确分离。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

import zservices.preflight.rl_attribution_service as service
from zservices.trading.production_aligned_replay_service import _canonical_payload_digest


def _short_window_quality_fixture() -> dict[str, Any]:
    main_window = {
        "status": "ready", "label_maturity_horizon_days": 12,
        "mature_signal_days": 20,
        "window_start": "2026-08-25", "window_end": "2026-09-21",
    }
    short_window = {
        **main_window, "mature_signal_days": 12, "requested_signal_days": 12,
        "window_start": "2026-09-04",
    }
    return {
        "as_of_date": "2026-10-16", "source": "stock_selection_history_live_scores",
        "metadata": {
            "stock_selector_version_id": "selector-current",
            "all_requested_traders_mature": False, "derived_readout_eligible": False,
            "rank_ic_unavailable_reason": "old_topk_only_rows",
            "short_mature_readout": {
                "requested_signal_days": 12,
                "window_by_trader": {"stable": short_window},
                "by_trader": {
                    "stable": {
                        "diagnostics": {
                            "mature_window": dict(short_window), "full_ranked_rows": True,
                        },
                        "rank_ic_by_horizon": {
                            "20d": {"ic_ir": -0.4, "rank_ic_mean": -0.03, "sample_days": 4},
                        },
                    },
                },
            },
        },
        "by_trader": {
            "stable": {
                "diagnostics": {"mature_window": main_window, "full_ranked_rows": False},
                "rank_ic_by_horizon": {},
            },
        },
    }


@pytest.mark.parametrize("short_ic_ir", [-0.4, 0.4])
def test_short_window_hint_reaches_existing_ui_without_changing_main_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, short_ic_ir: float,
) -> None:
    from zui.pages.system_overview_cognitive_readout_helpers import build_rl_attribution_trader_lines

    history = tmp_path / "stock_selection_quality_history"
    history.mkdir()
    quality = _short_window_quality_fixture()
    quality["metadata"]["short_mature_readout"]["by_trader"]["stable"]["rank_ic_by_horizon"]["20d"]["ic_ir"] = short_ic_ir
    current = history / "2026-10-16_live.json"
    current.write_text(json.dumps(quality), encoding="utf-8")
    older = history / "2026-10-15_complete.json"
    older.write_text(json.dumps({
        "as_of_date": "2026-10-15", "by_trader": {
            "stable": {"rank_ic_by_horizon": {"20d": {"ic_ir": -0.8}}},
        },
    }), encoding="utf-8")
    before = {p: p.read_bytes() for p in history.glob("*.json")}
    monkeypatch.setattr(service, "build_formal_evidence_summary", lambda *, input_root: (
        {"offline_eval": {"window_end": "2026-10-16"}, "promotion_evidence": {}}, {},
    ))
    monkeypatch.setattr(service, "_resolve_evidence_channel", lambda *, input_root, target_source: {
        "target_source": target_source, "status": "unavailable", "facts_only": True,
    })
    monkeypatch.setattr(service, "_read_channel_selector_version", lambda channel: "selector-current")
    for _ in range(2):
        result = service.generate_rl_attribution(input_root=tmp_path, output_root=tmp_path / "out", write=True)
        row = result["by_trader"]["stable"]
        assert result["evidence_paths"]["stock_selection_quality"] == current.as_posix()
        assert row["selection_quality_summary"]["status"] == "missing"
        assert row["root_cause_code"] == "evidence_still_incomplete"
        assert "短窗12个成熟信号日" in row["recommended_next_focus"]
        assert "2026-09-04..2026-09-21" in row["recommended_next_focus"]
        assert f"20d ICIR={short_ic_ir:.3f}" in row["recommended_next_focus"]
        assert "指标有效日4" in row["recommended_next_focus"]
        assert "仅作辅助" in row["recommended_next_focus"]
        persisted = json.loads((tmp_path / "out/rl_attribution_last.json").read_text())
        lines = build_rl_attribution_trader_lines(priority_items=[], by_trader=persisted["by_trader"])
        assert any("短窗12个成熟信号日" in line for line in lines)
    assert all(p.read_bytes() == raw for p, raw in before.items())
    quality["metadata"].pop("short_mature_readout")
    current.write_text(json.dumps(quality), encoding="utf-8")
    retried = service.generate_rl_attribution(input_root=tmp_path, output_root=tmp_path / "out")
    assert "短窗" not in retried["by_trader"]["stable"]["recommended_next_focus"]
    assert retried["root_cause_priority"] == result["root_cause_priority"]


@pytest.mark.parametrize("path,value", [
    (("as_of_date",), "2026-10-15"),
    (("as_of_date",), "2026-10-17"),
    (("as_of_date",), ""),
    (("source",), "candidate_history_live_scores"),
    (("metadata", "stock_selector_version_id"), "other-selector"),
    (("metadata", "short_mature_readout"), []),
    (("metadata", "short_mature_readout", "requested_signal_days"), True),
    (("metadata", "short_mature_readout", "window_by_trader", "stable", "window_end"), "2026-10-17"),
    (("metadata", "short_mature_readout", "window_by_trader", "stable", "mature_signal_days"), 0),
    (("metadata", "short_mature_readout", "window_by_trader", "stable", "label_maturity_horizon_days"), 5),
    (("metadata", "short_mature_readout", "by_trader", "stable", "diagnostics", "full_ranked_rows"), False),
    (("metadata", "short_mature_readout", "by_trader", "stable", "rank_ic_by_horizon", "20d", "ic_ir"), float("nan")),
    (("metadata", "short_mature_readout", "by_trader", "stable", "rank_ic_by_horizon", "20d", "rank_ic_mean"), float("inf")),
    (("metadata", "short_mature_readout", "by_trader", "stable", "rank_ic_by_horizon", "20d", "sample_days"), 0),
    (("metadata", "short_mature_readout", "by_trader", "stable", "rank_ic_by_horizon", "20d", "sample_days"), True),
    (("by_trader", "stable", "diagnostics", "mature_window", "status"), "insufficient_mature_signal_days"),
    (("by_trader", "stable", "diagnostics", "mature_window", "label_maturity_horizon_days"), None),
])
def test_short_window_hint_rejects_unavailable_or_mismatched_evidence(
    path: tuple[str, ...], value: object,
) -> None:
    quality = _short_window_quality_fixture()
    node = quality
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    main = service._build_selection_quality_summary(
        quality, "stable", expected_selector_version="selector-current", expected_as_of_date="2026-10-16",
    )
    assert service._build_short_selection_quality_hint(
        quality, "stable", main_summary=main,
        expected_selector_version="selector-current", expected_as_of_date="2026-10-16",
    ) == ""


def test_short_window_never_replaces_available_main_quality() -> None:
    quality = _short_window_quality_fixture()
    quality["by_trader"]["stable"]["rank_ic_by_horizon"] = {
        "20d": {"ic_ir": 0.4, "rank_ic_mean": 0.03},
    }
    quality["by_trader"]["stable"]["diagnostics"]["full_ranked_rows"] = True
    main = service._build_selection_quality_summary(
        quality, "stable", expected_selector_version="selector-current", expected_as_of_date="2026-10-16",
    )
    assert main["status"] == "supportive"
    assert service._build_short_selection_quality_hint(
        quality, "stable", main_summary=main,
        expected_selector_version="selector-current", expected_as_of_date="2026-10-16",
    ) == ""


def test_selection_quality_uses_mature_trader_when_other_trader_is_immature() -> None:
    payload = {
        "source": "stock_selection_history_live_scores",
        "metadata": {
            "all_requested_traders_mature": False,
            "derived_readout_eligible": True,
        },
        "by_trader": {
            "stable": {
                "diagnostics": {"mature_window": {"status": "ready"}},
                "rank_ic_by_horizon": {
                    "20d": {"ic_ir": -0.8, "rank_ic_mean": -0.2}
                },
            }
        },
    }

    result = service._build_selection_quality_summary(
        payload,
        "stable",
        expected_as_of_date="",
        expected_selector_version="",
    )

    assert result["status"] == "weak"
    assert "20d ICIR=-0.800" in result["headline"]


def test_selection_quality_keeps_immature_trader_unavailable() -> None:
    payload = {
        "source": "stock_selection_history_live_scores",
        "metadata": {
            "all_requested_traders_mature": False,
            "derived_readout_eligible": True,
        },
        "by_trader": {
            "explorer": {
                "diagnostics": {"mature_window": {"status": "insufficient_mature_signal_days"}},
                "rank_ic_by_horizon": {
                    "20d": {"ic_ir": 0.4, "rank_ic_mean": 0.1}
                },
            }
        },
    }

    result = service._build_selection_quality_summary(
        payload,
        "explorer",
        expected_as_of_date="",
        expected_selector_version="",
    )

    assert result["status"] == "missing"
    assert "标签尚未成熟" in result["headline"]


def test_selection_quality_accepts_mature_trader_from_partial_shared_snapshot() -> None:
    """共享 latest 未达四席资格时，成熟席位仍可做独立只读归因。"""

    result = service._build_selection_quality_summary(
        {
            "as_of_date": "2026-10-08",
            "window_end": "2026-09-22",
            "source": "stock_selection_history_live_scores",
            "metadata": {
                "all_requested_traders_mature": False,
                "derived_readout_eligible": False,
            },
            "by_trader": {
                "trend": {
                    "diagnostics": {"mature_window": {"status": "ready"}},
                    "rank_ic_by_horizon": {
                        "10d": {"ic_ir": -0.4, "rank_ic_mean": -0.03}
                    },
                }
            },
        },
        "trend",
        expected_as_of_date="2026-10-08",
        expected_selector_version="",
    )

    assert result["status"] == "weak"
    assert "10d ICIR=-0.400" in result["headline"]


def test_selection_quality_keeps_partial_snapshot_immature_seat_unavailable() -> None:
    result = service._build_selection_quality_summary(
        {
            "as_of_date": "2026-10-08",
            "source": "stock_selection_history_live_scores",
            "metadata": {
                "all_requested_traders_mature": False,
                "derived_readout_eligible": False,
            },
            "by_trader": {
                "explorer": {
                    "diagnostics": {
                        "mature_window": {
                            "status": "insufficient_mature_signal_days"
                        }
                    },
                    "rank_ic_by_horizon": {
                        "20d": {"ic_ir": 0.4, "rank_ic_mean": 0.1}
                    },
                }
            },
        },
        "explorer",
        expected_as_of_date="2026-10-08",
        expected_selector_version="",
    )

    assert result["status"] == "missing"
    assert "标签尚未成熟" in result["headline"]


def test_quality_history_resolver_skips_newer_topk_only_snapshot(tmp_path: Path) -> None:
    history = tmp_path / "stock_selection_quality_history"
    history.mkdir()
    (history / "2026-10-08_topk_only.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-10-08",
                "metadata": {
                    "rank_ic_unavailable_reason": "topk_only",
                },
                "by_trader": {"trend": {"rank_ic_by_horizon": {}}},
            }
        ),
        encoding="utf-8",
    )
    usable = history / "2026-09-30_partial_mature.json"
    usable.write_text(
        json.dumps(
            {
                "as_of_date": "2026-09-30",
                "metadata": {"rank_ic_unavailable_reason": ""},
                "by_trader": {
                    "trend": {"rank_ic_by_horizon": {"10d": {"ic_ir": -0.2}}}
                },
            }
        ),
        encoding="utf-8",
    )

    payload, path = service._resolve_selector_quality_snapshot(
        tmp_path,
        expected_as_of_date="2026-09-30",
    )

    assert payload is not None
    assert path.endswith(usable.name)


@pytest.mark.parametrize(
    "quality_date", [None, "", "2026-10-17", "2026-02-30", "20261016"],
)
def test_selection_quality_requires_known_matching_evaluation_date(quality_date: str | None) -> None:
    quality = {
        "as_of_date": quality_date,
        "window_end": "2026-10-16",
        "source": "stock_selection_history_live_scores",
        "by_trader": {
            "trend": {"rank_ic_by_horizon": {"10d": {"ic_ir": -0.4}}},
        },
    }

    summary = service._build_selection_quality_summary(
        quality, "trend", expected_as_of_date="2026-10-16",
    )

    assert summary["status"] == "missing"


@pytest.mark.parametrize("with_exact_history", [False, True])
def test_quality_history_resolver_does_not_choose_future_latest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_exact_history: bool,
) -> None:
    history = tmp_path / "stock_selection_quality_history"
    history.mkdir()
    quality = {
        "as_of_date": "2026-10-17",
        "source": "stock_selection_history_live_scores",
        "by_trader": {
            "trend": {"rank_ic_by_horizon": {"10d": {"ic_ir": -0.4}}},
        },
    }
    latest = tmp_path / "stock_selection_quality_last.json"
    latest.write_text(json.dumps(quality), encoding="utf-8")
    exact = history / "2026-10-16_exact.json"
    if with_exact_history:
        quality["as_of_date"] = "2026-10-16"
        exact.write_text(json.dumps(quality), encoding="utf-8")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}

    for _ in range(2):
        payload, path = service._resolve_selector_quality_snapshot(
            tmp_path, expected_as_of_date="2026-10-16",
        )
        if with_exact_history:
            assert payload is not None
            assert payload["as_of_date"] == "2026-10-16"
            assert path == exact.as_posix()
        else:
            assert payload is None
            assert path == ""
    monkeypatch.setattr(
        service, "build_formal_evidence_summary",
        lambda *, input_root: (
            {"offline_eval": {"window_end": "2026-10-16"}, "promotion_evidence": {}}, {},
        ),
    )
    monkeypatch.setattr(
        service, "_resolve_evidence_channel",
        lambda *, input_root, target_source: {
            "target_source": target_source, "status": "unavailable", "facts_only": True,
        },
    )
    output_root = tmp_path / "out"
    for _ in range(2):
        result = service.generate_rl_attribution(
            input_root=tmp_path, output_root=output_root, write=True,
        )
        assert result["as_of_date"] == "2026-10-16"
        assert result["window_end"] == "2026-10-16"
        assert result["evidence_paths"]["stock_selection_quality"] == (
            exact.as_posix() if with_exact_history else None
        )
        assert ("stock_selection_quality" in result["missing_inputs"]) is not with_exact_history
        trend = result["by_trader"]["trend"]
        assert trend["selection_quality_summary"]["status"] == (
            "weak" if with_exact_history else "missing"
        )
        assert trend["root_cause_code"] == (
            "selection_quality_weak" if with_exact_history else "evidence_still_incomplete"
        )
        assert json.loads((output_root / "rl_attribution_last.json").read_text()) == result
    assert all(p.read_bytes() == raw for p, raw in before.items())
    if not with_exact_history:
        quality["as_of_date"] = "2026-10-16"
        exact.write_text(json.dumps(quality), encoding="utf-8")
        recovered = service.generate_rl_attribution(
            input_root=tmp_path, output_root=output_root, write=True,
        )
        assert "stock_selection_quality" not in recovered["missing_inputs"]
        assert recovered["by_trader"]["trend"]["selection_quality_summary"]["status"] == "weak"
        assert recovered["evidence_paths"]["stock_selection_quality"] == exact.as_posix()


def _write_paired_replay_reports(tmp_path: Path) -> dict[str, str]:
    days = [
        (date(2026, 8, 17) + timedelta(days=offset)).isoformat()
        for offset in range(33)
        if (date(2026, 8, 17) + timedelta(days=offset)).weekday() < 5
    ]
    shared_body = {"execution_semantics": "t1_open", "commission": 0.00012}
    shared = {
        **shared_body,
        "status": "ok",
        "content_digest": _canonical_payload_digest(shared_body),
    }
    paths: dict[str, str] = {}
    for lane_id, target in (("F", "formal_current"), ("R", "policy_raw_seat_local")):
        plan_body = {"orders": [lane_id]}
        snapshot_root = tmp_path / f"{target}_selector_snapshots"
        snapshot_root.mkdir()
        selector_digest = hashlib.sha256()
        for day in days:
            name = f"{day}_stock_selection_by_trader.json"
            snapshot_payload = {
                "as_of_date": day,
                "generated_at": f"generated-{lane_id}",
                "trace_id": f"root-{lane_id}",
                "stock_selection_by_trader": {
                    "trend": {"symbols": ["000001.SZ"], "trace_id": f"nested-{lane_id}"}
                },
            }
            raw_snapshot = json.dumps(snapshot_payload, ensure_ascii=False).encode("utf-8")
            (snapshot_root / name).write_bytes(raw_snapshot)
            selector_digest.update(name.encode("utf-8"))
            selector_digest.update(b"\x00")
            selector_digest.update(raw_snapshot)
            selector_digest.update(b"\x00")
        declared_selector_digest = selector_digest.hexdigest()[:16]
        report = {
            "request": {
                "evaluation_trading_days": days,
                "replay_trading_days": days,
                "snapshot_root": snapshot_root.as_posix(),
                "selector_snapshot_content_digest": declared_selector_digest,
                "account_seed_content_digest": "same_initial_account",
            },
            "results": {
                "frozen_replay_input_digests": {
                    "selector_snapshot": {
                        "status": "ok",
                        "root": snapshot_root.as_posix(),
                        "file_count": len(days),
                        "content_digest": declared_selector_digest,
                    }
                },
                "current_incumbents_snapshot": {
                    "generated_at": lane_id,
                    "stock_selector": {"version_id": "same_selector"},
                    "rl_incumbents": {"trend": {"artifact_id": "same_model"}},
                },
                "lane_comparability_evidence": {
                    "lane_id": lane_id,
                    "shared_execution_condition_identity": shared,
                    "actual_execution_alignment": {"status": "ok"},
                    "lane_plan_set_identity": {
                        **plan_body,
                        "status": "ok",
                        "content_digest": _canonical_payload_digest(plan_body),
                    },
                },
            },
        }
        path = tmp_path / f"{target}_replay.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        paths[target] = path.as_posix()
    return paths


def test_replay_channels_allow_only_selector_runtime_metadata_differences(tmp_path: Path) -> None:
    paths = _write_paired_replay_reports(tmp_path)
    channels = [
        {"replay_last_path": paths[target]}
        for target in ("formal_current", "policy_raw_seat_local")
    ]

    assert service._replay_channels_are_comparable(channels[0], channels[1])


@pytest.mark.parametrize(
    "corruption",
    ["business_field", "raw_digest", "missing_file", "malformed_json", "malformed_dates"],
)
def test_replay_channels_reject_invalid_frozen_selector_evidence(
    tmp_path: Path,
    corruption: str,
) -> None:
    paths = _write_paired_replay_reports(tmp_path)
    raw_path = Path(paths["policy_raw_seat_local"])
    report = json.loads(raw_path.read_text(encoding="utf-8"))
    request = report["request"]
    selector_root = Path(report["results"]["frozen_replay_input_digests"]["selector_snapshot"]["root"])
    selector_path = selector_root / f"{request['replay_trading_days'][0]}_stock_selection_by_trader.json"
    if corruption == "business_field":
        payload = json.loads(selector_path.read_text(encoding="utf-8"))
        payload["stock_selection_by_trader"]["trend"]["symbols"] = ["600000.SH"]
        selector_path.write_text(json.dumps(payload), encoding="utf-8")
        digest = hashlib.sha256()
        for day in request["replay_trading_days"]:
            name = f"{day}_stock_selection_by_trader.json"
            digest.update(name.encode("utf-8"))
            digest.update(b"\x00")
            digest.update((selector_root / name).read_bytes())
            digest.update(b"\x00")
        request["selector_snapshot_content_digest"] = digest.hexdigest()[:16]
        report["results"]["frozen_replay_input_digests"]["selector_snapshot"]["content_digest"] = (
            digest.hexdigest()[:16]
        )
        raw_path.write_text(json.dumps(report), encoding="utf-8")
    elif corruption == "raw_digest":
        request["selector_snapshot_content_digest"] = "0" * 16
        report["results"]["frozen_replay_input_digests"]["selector_snapshot"]["content_digest"] = "0" * 16
        raw_path.write_text(json.dumps(report), encoding="utf-8")
    elif corruption == "malformed_dates":
        request["replay_trading_days"] = [{"invalid": "date"}]
        raw_path.write_text(json.dumps(report), encoding="utf-8")
    elif corruption == "missing_file":
        selector_path.unlink()
    else:
        selector_path.write_text("{broken", encoding="utf-8")

    channels = [
        {"replay_last_path": paths[target]}
        for target in ("formal_current", "policy_raw_seat_local")
    ]
    assert not service._replay_channels_are_comparable(channels[0], channels[1])


def test_rejected_formal_channel_does_not_turn_stale_blockers_into_rl_cause() -> None:
    summary = service._build_risk_control_summary(
        formal_channel={
            "target_source": "formal_current",
            "status": "rejected",
            "facts_only": True,
        },
        raw_channel={
            "target_source": "policy_raw_seat_local",
            "status": "ok",
            "facts_only": True,
        },
        trader_type="trend",
    )

    assert summary["status"] == "unavailable"
    assert "不能判断下游兑现差异" in summary["headline"]
    assert summary["cand_minus_eq_ret"] is None
    assert summary["recommendation_decision"] == ""


def test_research_offline_eval_channel_is_used_without_becoming_formal(
    tmp_path: Path,
    monkeypatch,
) -> None:
    report_path = tmp_path / "policy_raw_offline_eval.json"
    report_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-09-18T22:20:16+00:00",
                "window_end": "2026-09-18",
                "summary": "research fair25d",
                "results": {
                    "trend__25": {
                        "trader_type": "trend",
                        "horizon": 25,
                        "window_start": "2026-08-17",
                        "window_end": "2026-09-18",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {"total_return": -0.1},
                            "execution_diagnostics": {
                                "orders": {
                                    "total": 10,
                                    "rejected": 1,
                                    "cash_constrained_partial_fill": 0,
                                }
                            },
                        },
                        "baselines": {},
                        "candidate_governed": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    def fake_channel(*, input_root: Path, target_source: str):
        del input_root
        if target_source == "policy_raw_seat_local":
            return {
                "target_source": target_source,
                "status": "ok",
                "facts_only": True,
                "offline_eval_report_path": report_path.as_posix(),
                "offline_eval_payload": json.loads(report_path.read_text(encoding="utf-8")),
            }
        return {
            "target_source": target_source,
            "status": "rejected",
            "facts_only": True,
            "reason": "formal_current_unavailable",
        }

    monkeypatch.setattr(service, "_resolve_evidence_channel", fake_channel)
    monkeypatch.setattr(
        service,
        "build_formal_evidence_summary",
        lambda *, input_root: (
            {
                "offline_eval": None,
                "promotion_evidence": {},
                "stock_selection_quality": {},
            },
            {},
        ),
    )

    payload = service.generate_rl_attribution(
        input_root=tmp_path,
        output_root=tmp_path / "out",
        write=False,
    )

    assert payload["status"] == "partial_missing_inputs"
    assert payload["missing_inputs"] == ["stock_selection_quality"]
    assert payload["window_end"] == "2026-09-18"
    research = payload["research_evidence_summary"]
    assert research["status"] == "ok"
    assert research["source_channel"] == "policy_raw_seat_local"
    assert research["offline_eval"]["window_end"] == "2026-09-18"
    assert payload["evidence_channels"]["formal_current"]["status"] == "rejected"
    trend = payload["by_trader"]["trend"]
    assert trend["root_cause_code"] == "evidence_still_incomplete"
    assert trend["execution_quality_summary"]["status"] == "facts_only"
    assert (
        trend["execution_quality_summary"]["reason"]
        == "research_execution_facts_available"
    )
    assert (
        trend["execution_quality_summary"]["evidence_source"]
        == "research_policy_raw_seat_local"
    )
    assert "正式赚钱证据仍不足" in trend["current_claim_boundary"]
    assert "当前正式建议仍为" not in trend["current_claim_boundary"]
    assert payload["root_cause_priority"][0]["code"] == "evidence_still_incomplete"


def test_research_execution_quality_remains_facts_only(tmp_path: Path) -> None:
    report_path = tmp_path / "policy_raw_offline_eval.json"
    report_path.write_text(
        json.dumps(
            {
                "window_end": "2026-09-18",
                "results": {
                    "trend__25": {
                        "candidate": {
                            "execution_diagnostics": {
                                "orders": {
                                    "total": 10,
                                    "rejected": 2,
                                    "cash_constrained_partial_fill": 0,
                                }
                            }
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    summary = service._build_research_execution_quality_summary(
        channel={
            "target_source": "policy_raw_seat_local",
            "status": "ok",
            "facts_only": True,
            "offline_eval_report_path": report_path.as_posix(),
        },
        trader_type="trend",
    )

    assert summary["status"] == "facts_only"
    assert summary["reason"] == "research_execution_facts_available"
    assert summary["rejected_ratio"] == 0.2


def test_research_execution_quality_requires_orders_total(tmp_path: Path) -> None:
    report_path = tmp_path / "policy_raw_offline_eval.json"
    report_path.write_text(
        json.dumps(
            {
                "window_end": "2026-09-18",
                "results": {
                    "trend__25": {
                        "candidate": {
                            "execution_diagnostics": {
                                "orders": {
                                    "rejected": 0,
                                    "cash_constrained_partial_fill": 0,
                                }
                            }
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    summary = service._build_research_execution_quality_summary(
        channel={
            "target_source": "policy_raw_seat_local",
            "status": "ok",
            "facts_only": True,
            "offline_eval_report_path": report_path.as_posix(),
        },
        trader_type="trend",
    )

    assert summary["status"] == "insufficient_data"
    assert summary["reason"] == "research_orders_total_missing"


def test_current_fair25d_facts_ignore_ineligible_quality_and_stale_promotion(
    tmp_path: Path,
    monkeypatch,
) -> None:
    replay_paths = _write_paired_replay_reports(tmp_path)
    formal_path = tmp_path / "formal_current.json"
    raw_path = tmp_path / "policy_raw.json"
    for path, total_return, rejected in (
        (formal_path, 0.01, 0),
        (raw_path, -0.04, 1),
    ):
        path.write_text(
            json.dumps(
                {
                    "window_end": "2026-09-18",
                    "results": {
                        "trend__25": {
                            "candidate": {
                                "metrics": {"success": True, "total_return": total_return},
                                "execution_diagnostics": {
                                    "orders": {
                                        "total": 20,
                                        "rejected": rejected,
                                        "cash_constrained_partial_fill": 0,
                                    }
                                },
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    def fake_channel(*, input_root: Path, target_source: str):
        del input_root
        path = raw_path if target_source == "policy_raw_seat_local" else formal_path
        return {
            "target_source": target_source,
            "status": "ok",
            "facts_only": True,
            "offline_eval_report_path": path.as_posix(),
            "replay_last_path": replay_paths[target_source],
            "window_end": "2026-09-18",
        }

    monkeypatch.setattr(service, "_resolve_evidence_channel", fake_channel)
    monkeypatch.setattr(
        service,
        "build_formal_evidence_summary",
        lambda *, input_root: (
            {
                "offline_eval": {"window_end": "2026-09-18", "by_trader": {}},
                "promotion_evidence": {
                    "generated_at": "2026-08-15T18:40:26+00:00",
                    "recommendation": {
                        "decision": "propose_pause_and_investigate",
                        "blockers": ["paper_plan_chain_gap"],
                    },
                },
            },
            {},
        ),
    )
    (tmp_path / "stock_selection_quality_last.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-08-20",
                "window_end": "2026-08-20",
                "source": "ineligible_quality",
                "metadata": {
                    "derived_readout_eligible": False,
                    "all_requested_traders_mature": False,
                    "rank_ic_unavailable_reason": "selected_top_slice_only",
                },
                "by_trader": {
                    "trend": {
                        "rank_ic_by_horizon": {
                            "20d": {"ic_ir": -0.8, "rank_ic_mean": -0.2}
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "stock_selection_quality_regime_slice_last.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-08-20",
                "slice_rows": [],
            }
        ),
        encoding="utf-8",
    )

    payload = service.generate_rl_attribution(
        input_root=tmp_path,
        output_root=tmp_path / "out",
        write=False,
    )

    trend = payload["by_trader"]["trend"]
    assert trend["selection_quality_summary"]["status"] == "missing"
    assert "落后当前窗口" in trend["selection_quality_summary"]["headline"]
    assert trend["execution_quality_summary"]["status"] == "facts_only"
    assert trend["execution_quality_summary"]["evidence_source"] == "formal_current_offline_eval"
    assert trend["execution_quality_summary"]["rejected_ratio"] == 0.0
    assert trend["risk_control_summary"]["status"] == "facts_only"
    assert "+5.00pp" in trend["risk_control_summary"]["headline"]
    assert trend["regime_slice_summary"]["status"] == "missing"
    assert trend["root_cause_code"] == "evidence_still_incomplete"
    assert "propose_pause_and_investigate" not in trend["current_claim_boundary"]


@pytest.mark.parametrize(
    "mismatch",
    ["missing_report", "evaluation_trading_days", "selector_snapshot_content_digest",
     "account_seed_content_digest", "rl_incumbents", "shared_execution", "alignment"],
)
def test_same_end_date_does_not_allow_unpaired_channel_return_comparison(
    tmp_path: Path,
    mismatch: str,
) -> None:
    paths = _write_paired_replay_reports(tmp_path)
    raw_path = Path(paths["policy_raw_seat_local"])
    report = json.loads(raw_path.read_text(encoding="utf-8"))
    if mismatch == "missing_report":
        raw_path.unlink()
    else:
        if mismatch in {"evaluation_trading_days", "selector_snapshot_content_digest", "account_seed_content_digest"}:
            report["request"][mismatch] = "different"
        elif mismatch == "rl_incumbents":
            report["results"]["current_incumbents_snapshot"]["rl_incumbents"] = {"trend": {"artifact_id": "other"}}
        elif mismatch == "shared_execution":
            shared = report["results"]["lane_comparability_evidence"]["shared_execution_condition_identity"]
            shared["commission"] = 0.001
            shared["content_digest"] = _canonical_payload_digest({"execution_semantics": "t1_open", "commission": 0.001})
        else:
            report["results"]["lane_comparability_evidence"]["actual_execution_alignment"]["status"] = "incomplete"
        raw_path.write_text(json.dumps(report), encoding="utf-8")
    channels = []
    for target, value in (("formal_current", 0.01), ("policy_raw_seat_local", -0.04)):
        path = tmp_path / f"{target}_offline_eval.json"
        path.write_text(json.dumps({"window_end": "2026-09-18", "results": {
            "trend__25": {"candidate": {"metrics": {"total_return": value}}}
        }}), encoding="utf-8")
        channels.append({"target_source": target, "status": "ok", "facts_only": True,
                         "offline_eval_report_path": path.as_posix(), "replay_last_path": paths[target]})
    before = {path: path.read_bytes() for path in tmp_path.glob("*.json")}
    summary = service._build_risk_control_summary(
        formal_channel=channels[0], raw_channel=channels[1], trader_type="trend",
    )
    assert summary["status"] == "unavailable"
    assert "不能归因收益差异" in summary["headline"]
    assert {path: path.read_bytes() for path in tmp_path.glob("*.json")} == before


def test_regime_slice_accepts_mature_lag_instead_of_requiring_same_window_end() -> None:
    summary = service._build_regime_slice_summary(
        {
            "as_of_date": "2026-08-20",
            "slice_rows": [
                {
                    "trader_type": "trend",
                    "horizon": "20d",
                    "slice_kind": "market_env",
                    "slice_value": "up",
                    "ic_ir": 0.8,
                },
                {
                    "trader_type": "trend",
                    "horizon": "20d",
                    "slice_kind": "market_env",
                    "slice_value": "down",
                    "ic_ir": -0.8,
                },
            ],
        },
        "trend",
    )

    assert summary["status"] == "mixed"
    assert summary["best_slice"]["slice_value"] == "up"
