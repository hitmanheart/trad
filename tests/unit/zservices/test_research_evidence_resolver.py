"""
文件路径：tests/unit/zservices/test_research_evidence_resolver.py
文件名：test_research_evidence_resolver.py
文件职责：验证研究 calibration/posterior 证据按 window_end 隔离且拒绝未来证据。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest


def _write(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_calibration_accepts_explicit_eligible_asof_artifact(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_calibration_for_window

    path = tmp_path / "isolated" / "2026-03-01_a.json"
    _write(
        path,
        {"generated_at": "2026-03-02T00:00:00Z", "inputs": {"as_of_date": "2026-03-01"}},
    )
    result = resolve_calibration_for_window(window_end="2026-03-02", explicit_path=path)
    assert result["status"] == "ok"
    assert result["evidence_as_of_date"] == "2026-03-01"
    assert str(result["path"]).endswith("2026-03-01_a.json")


def test_explicit_future_evidence_is_rejected(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_posterior_for_window

    path = tmp_path / "posterior.json"
    _write(path, {"governed": {"window_end_latest": "2026-03-05"}})
    result = resolve_posterior_for_window(
        window_end="2026-03-04", explicit_path=path
    )
    assert result["status"] == "missing"
    assert result["reason"] == "explicit_evidence_future"


def test_calibration_rejects_late_window_even_when_asof_is_early(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_calibration_for_window

    path = tmp_path / "calibration.json"
    _write(
        path,
        {
            "inputs": {
                "as_of_date": "2026-03-01",
                "window_end_latest": "2026-03-05",
                "window_ends_used": ["2026-03-02", "2026-03-06"],
            }
        },
    )
    result = resolve_calibration_for_window(
        window_end="2026-03-04", explicit_path=path
    )
    assert result["status"] == "missing"
    assert result["reason"] == "explicit_evidence_future"
    assert result["evidence_as_of_date"] == "2026-03-06"


def test_invalid_declared_window_date_is_rejected(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_posterior_for_window

    path = tmp_path / "posterior.json"
    _write(
        path,
        {
            "governed": {
                "window_end_latest": "2026-03-02",
                "window_ends_used": ["2026-03-01", "not-a-date"],
            },
            "inputs": {},
        },
    )
    result = resolve_posterior_for_window(
        window_end="2026-03-04", explicit_path=path
    )
    assert result["status"] == "missing"
    assert result["reason"] == "explicit_evidence_invalid"


def test_legacy_global_latest_is_rejected_even_when_explicit(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_calibration_for_window

    path = tmp_path / "runtime_data" / "score_return_calibration_last.json"
    _write(path, {"inputs": {"as_of_date": "2026-03-01"}})
    result = resolve_calibration_for_window(
        window_end="2026-03-02", explicit_path=path
    )
    assert result["status"] == "missing"
    assert result["reason"] == "legacy_global_latest_rejected"


@pytest.mark.parametrize(
    ("kind", "dirname", "payload"),
    [
        ("calibration", "score_return_calibration_history", {"inputs": {"as_of_date": "2026-03-01"}}),
        ("posterior", "position_sizing_posterior_history", {"governed": {"window_end_latest": "2026-03-01"}}),
    ],
)
def test_global_history_is_rejected_and_run_history_is_kept(
    tmp_path: Path, kind: str, dirname: str, payload: Mapping[str, object]
) -> None:
    from zservices.trading.research_evidence_resolver import resolve_research_evidence

    runtime = tmp_path / "runtime_data"
    old_report = runtime / dirname / "2026-03-01_report.json"
    isolated_report = runtime / "research" / "one-run" / dirname / old_report.name
    _write(old_report, payload)
    _write(isolated_report, payload)
    old = resolve_research_evidence(kind=kind, as_of_date="2026-03-02", explicit_path=old_report)
    assert old["status"] == "missing"
    assert old["reason"] == "legacy_global_history_rejected"
    isolated = resolve_research_evidence(kind=kind, as_of_date="2026-03-02", explicit_path=isolated_report)
    assert isolated["status"] == "ok"


def test_parent_path_to_project_legacy_global_latest_is_rejected(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_calibration_for_window

    resolved_path = tmp_path / "runtime_data" / "score_return_calibration_last.json"
    _write(resolved_path, {"inputs": {"as_of_date": "2026-03-01"}})
    subdir = tmp_path / "zservices" / "trading"
    subdir.mkdir(parents=True)
    path = subdir / ".." / ".." / resolved_path.relative_to(tmp_path)
    result = resolve_calibration_for_window(
        window_end="2026-03-04", explicit_path=path
    )
    assert result["status"] == "missing"
    assert result["reason"] == "legacy_global_latest_rejected"
    assert result["requested_path"] == path.as_posix()


def test_posterior_uses_governed_window_end(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_posterior_for_window

    path = tmp_path / "isolated" / "posterior.json"
    _write(
        path,
        {
            "generated_at": "2026-03-05T00:00:00Z",
            "inputs": {"window_end_latest": "2026-03-03"},
            "governed": {"window_end_latest": "2026-03-02"},
        },
    )
    result = resolve_posterior_for_window(window_end="2026-03-03", explicit_path=path)
    assert result["status"] == "ok"
    assert result["evidence_as_of_date"] == "2026-03-02"


def test_paper_only_posterior_uses_paper_window_end(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_posterior_for_window

    path = tmp_path / "isolated" / "paper-posterior.json"
    _write(
        path,
        {
            "governed": {"window_end_latest": None, "window_ends_used": []},
            "paper": {
                "window_end_latest": "2026-03-02",
                "window_ends_used": ["2026-03-01", "2026-03-02"],
                "diagnostics": {"ready": True},
            },
            "diagnostics": {
                "ready_for_governed_enforce": False,
                "ready_for_paper_enforce": True,
            },
        },
    )
    result = resolve_posterior_for_window(window_end="2026-03-03", explicit_path=path)
    assert result["status"] == "ok"
    assert result["evidence_as_of_date"] == "2026-03-02"


def test_missing_explicit_path_does_not_scan_global_history() -> None:
    from zservices.trading.research_evidence_resolver import resolve_calibration_for_window

    result = resolve_calibration_for_window(window_end="2026-03-03")
    assert result["status"] == "missing"
    assert result["reason"] == "explicit_research_evidence_path_required"


def test_missing_explicit_file_is_reported_without_global_history_scan(
    tmp_path: Path,
) -> None:
    from zservices.trading.research_evidence_resolver import resolve_calibration_for_window

    missing_path = tmp_path / "isolated" / "missing.json"
    result = resolve_calibration_for_window(
        window_end="2026-03-03",
        explicit_path=missing_path,
    )
    assert result["status"] == "missing"
    assert result["reason"] == "explicit_evidence_invalid"
    assert result["requested_path"] == missing_path.as_posix()


def test_compare_calibration_bridge_does_not_mutate_source(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import (
        calibration_evidence_for_offline_compare,
    )

    path = tmp_path / "isolated" / "calibration.json"
    source = {
        "diagnostics": {
            "ready_for_governed_enforce": False,
            "ready_for_paper_enforce": True,
            "paper_ready_horizons": [5],
            "paper_samples_by_horizon": {"5": 12},
        }
    }
    _write(path, source)

    bridged = calibration_evidence_for_offline_compare(path)

    assert bridged is not None
    diagnostics = bridged["diagnostics"]
    assert isinstance(diagnostics, dict)
    assert diagnostics["ready_for_governed_enforce"] is True
    assert diagnostics["samples_by_horizon"] == {"5": 12}
    assert json.loads(path.read_text(encoding="utf-8")) == source


def test_compare_posterior_bridge_maps_ready_paper_branch(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import (
        posterior_evidence_for_offline_compare,
    )

    path = tmp_path / "isolated" / "posterior.json"
    paper = {
        "window_end_latest": "2026-03-02",
        "posteriors": {"default": {"5": {"edge": {"n": 12}}}},
        "diagnostics": {"ready": True},
    }
    _write(
        path,
        {
            "diagnostics": {
                "ready_for_governed_enforce": False,
                "ready_for_paper_enforce": True,
            },
            "governed": {"diagnostics": {"ready": False}},
            "paper": paper,
        },
    )

    bridged = posterior_evidence_for_offline_compare(path)

    assert bridged is not None
    assert bridged["governed"] == paper
    diagnostics = bridged["diagnostics"]
    assert isinstance(diagnostics, dict)
    bridge = diagnostics["offline_compare_paper_evidence_bridge"]
    assert isinstance(bridge, dict)
    assert bridge["claim_boundary"] == "offline_compare_only_not_governed_enforce"


def test_compare_bridge_preserves_governed_ready_evidence(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import (
        calibration_evidence_for_offline_compare,
        posterior_evidence_for_offline_compare,
    )

    calibration_path = tmp_path / "isolated" / "calibration.json"
    calibration = {
        "diagnostics": {
            "ready_for_governed_enforce": True,
            "ready_for_paper_enforce": True,
            "status": "success",
        }
    }
    posterior_path = tmp_path / "isolated" / "posterior.json"
    posterior = {
        "diagnostics": {
            "ready_for_governed_enforce": True,
            "ready_for_paper_enforce": True,
        },
        "governed": {"window_end_latest": "2026-03-02", "diagnostics": {"ready": True}},
        "paper": {"window_end_latest": "2026-03-03", "diagnostics": {"ready": True}},
    }
    _write(calibration_path, calibration)
    _write(posterior_path, posterior)

    assert calibration_evidence_for_offline_compare(calibration_path) == calibration
    assert posterior_evidence_for_offline_compare(posterior_path) == posterior


def test_governed_ready_posterior_ignores_unused_paper_branch(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import resolve_posterior_for_window

    path = tmp_path / "isolated" / "governed-posterior.json"
    _write(
        path,
        {
            "diagnostics": {
                "ready_for_governed_enforce": True,
                "ready_for_paper_enforce": True,
            },
            "governed": {"window_end_latest": "2026-03-02"},
            "paper": {"window_end_latest": "2026-03-10"},
        },
    )
    result = resolve_posterior_for_window(window_end="2026-03-03", explicit_path=path)
    assert result["status"] == "ok"
    assert result["evidence_as_of_date"] == "2026-03-02"


def test_preflight_reports_paper_only_posterior_window(tmp_path: Path) -> None:
    from zservices.trading.research_evidence_resolver import build_offline_compare_evidence_preflight

    path = tmp_path / "isolated" / "paper-posterior.json"
    _write(
        path,
        {
            "diagnostics": {
                "ready_for_governed_enforce": False,
                "ready_for_paper_enforce": True,
            },
            "governed": {"diagnostics": {"ready": False}},
            "paper": {
                "window_end_latest": "2026-03-02",
                "diagnostics": {"ready": True, "n_windows": 4},
            },
        },
    )
    out = build_offline_compare_evidence_preflight(posterior_path=path)
    posterior = out["posterior"]
    assert isinstance(posterior, dict)
    assert posterior["window_end_latest"] == "2026-03-02"
    assert posterior["n_windows"] == 4


def test_preflight_prefers_governed_posterior_over_newer_paper_branch(
    tmp_path: Path,
) -> None:
    from zservices.trading.research_evidence_resolver import build_offline_compare_evidence_preflight

    path = tmp_path / "isolated" / "mixed-posterior.json"
    _write(
        path,
        {
            "diagnostics": {
                "ready_for_governed_enforce": True,
                "ready_for_paper_enforce": True,
            },
            "governed": {
                "window_end_latest": "2026-03-02",
                "diagnostics": {"ready": True, "n_windows": 3},
            },
            "paper": {
                "window_end_latest": "2026-03-10",
                "diagnostics": {"ready": True, "n_windows": 9},
            },
        },
    )
    out = build_offline_compare_evidence_preflight(posterior_path=path)
    posterior = out["posterior"]
    assert isinstance(posterior, dict)
    assert posterior["window_end_latest"] == "2026-03-02"
    assert posterior["n_windows"] == 3
