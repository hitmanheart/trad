"""
文件路径：tests/unit/test_run_light_formal_vs_raw_compare_standard.py
文件名：test_run_light_formal_vs_raw_compare_standard.py
文件职责：验证标准入口只转发 fair25d-reference 归因。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import run_light_formal_vs_raw_compare_standard as module


def test_standard_entry_requires_and_forwards_fair25d_reference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        module,
        "generate_fair25d_raw_formal_attribution",
        lambda **kwargs: calls.append(kwargs) or {"status": "ok"},
    )
    monkeypatch.setattr(module, "bootstrap_fair25d_attribution_services", lambda: None)

    assert module.main(["--fair25d-replay-report", "reference.json", "--label", "today"]) == 0
    assert calls[0]["fair25d_replay_report"] == "reference.json"
    assert calls[0]["sandbox_root"] == Path("temp/light_formal_vs_raw_compare") / "today"


def test_standard_entry_rejects_non_temp_parent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="sandbox-parent"):
        module.main(["--fair25d-replay-report", "reference.json", "--sandbox-parent", "reports"])


def test_standard_entry_forwards_research_only_seat_cap_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        module,
        "generate_fair25d_raw_formal_attribution",
        lambda **kwargs: calls.append(kwargs) or {"status": "ok"},
    )
    monkeypatch.setattr(module, "bootstrap_fair25d_attribution_services", lambda: None)

    assert (
        module.main(
            [
                "--fair25d-replay-report",
                "reference.json",
                "--raw-capital-scope",
                "seat_cap",
            ]
        )
        == 0
    )
    assert calls[0]["raw_capital_scope"] == "seat_cap"
