"""
文件路径：tests/tools/test_submit_team_gate_long_window_compare_request.py
文件名：test_submit_team_gate_long_window_compare_request.py
文件职责：验证 Team Gate 长窗 compare 请求提交工具只写 canonical inbox，不发明第二套协议。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest

from tools.submit_team_gate_long_window_compare_request import _resolve_cli_trader_types, submit_team_gate_long_window_compare_request


def _read_json_dict(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return cast(dict[str, object], data)


def _payload(obj: dict[str, object]) -> dict[str, object]:
    payload = obj.get("payload")
    assert isinstance(payload, dict)
    return cast(dict[str, object], payload)


def test_resolve_cli_trader_types_drops_default_four_traders_when_preset_present() -> None:
    traders = _resolve_cli_trader_types(
        traders_csv="stable,trend,opportunistic,explorer",
        preset="opportunistic_held_add_c2",
    )
    assert traders is None


def test_submit_team_gate_long_window_compare_request_supports_opportunistic_held_add_c2_preset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    req = submit_team_gate_long_window_compare_request(
        sandbox_root="temp/opportunistic_held_add_c2/18m_run1",
        months=18,
        end_date="2026-03-06",
        update_every_trading_days=5,
        warmup_trading_days=60,
        trader_types=None,
        source="cli:team_gate_long_window_compare",
        base_dir="runtime_data/task_requests",
        preset="opportunistic_held_add_c2",
        full_research_reason="发布前需要一次正式长窗研究留痕",
        confirm_full_research=True,
    )

    rid = str(req.get("request_id") or "")
    inbox_path = Path("runtime_data/task_requests/inbox") / f"{rid}.json"
    obj = _read_json_dict(inbox_path)
    payload = _payload(obj)
    assert payload.get("trader_types") == ["opportunistic"]
    assert payload.get("request_purpose") == "opportunistic_held_add_c2"
    assert payload.get("request_preset") == "opportunistic_held_add_c2"
    assert payload.get("resume") is True
    assert payload.get("reuse_existing_artifacts") is True
    assert obj.get("source") == "cli:team_gate_long_window_compare:opportunistic_held_add_c2"


def test_submit_team_gate_long_window_compare_request_rejects_conflicting_preset_traders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="仅允许 trader_types=opportunistic"):
        submit_team_gate_long_window_compare_request(
            sandbox_root="temp/opportunistic_held_add_c2/18m_run1",
            trader_types=["stable", "opportunistic"],
            base_dir="runtime_data/task_requests",
            preset="opportunistic_held_add_c2",
        )


def test_submit_team_gate_long_window_compare_request_writes_inbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    req = submit_team_gate_long_window_compare_request(
        sandbox_root="temp/team_gate_apply_18m/run1",
        months=18,
        end_date="2026-03-06",
        update_every_trading_days=5,
        warmup_trading_days=60,
        trader_types=["stable", "trend"],
        source="test",
        base_dir="runtime_data/task_requests",
        full_research_reason="需要一次正式 Team Gate 长窗研究",
        confirm_full_research=True,
    )

    rid = str(req.get("request_id") or "")
    inbox_path = Path("runtime_data/task_requests/inbox") / f"{rid}.json"
    assert inbox_path.exists()

    obj = _read_json_dict(inbox_path)
    payload = _payload(obj)
    assert obj.get("request_type") == "team_gate_long_window_compare"
    assert payload.get("sandbox_root") == "temp/team_gate_apply_18m/run1"
    assert payload.get("trader_types") == ["stable", "trend"]
    assert payload.get("full_research_reason") == "需要一次正式 Team Gate 长窗研究"
    assert payload.get("operator_acknowledged_heavy_run") is True
    assert payload.get("resume") is True
    assert payload.get("reuse_existing_artifacts") is True
    assert "预计" in str(payload.get("estimated_duration_hint") or "")


def test_submit_team_gate_long_window_compare_request_supports_modes_and_resume_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    req = submit_team_gate_long_window_compare_request(
        sandbox_root="temp/opportunistic_held_add_c2/decision_fast_run1",
        trader_types=["opportunistic"],
        mode="decision_fast",
        resume=True,
        reuse_existing_artifacts=True,
        stop_after_stage="generate_per_trader_plans",
        base_dir="runtime_data/task_requests",
    )

    rid = str(req.get("request_id") or "")
    inbox_path = Path("runtime_data/task_requests/inbox") / f"{rid}.json"
    obj = _read_json_dict(inbox_path)
    payload = _payload(obj)
    assert payload.get("mode") == "decision_fast"
    assert payload.get("resume") is True
    assert payload.get("reuse_existing_artifacts") is True
    assert payload.get("stop_after_stage") == "generate_per_trader_plans"


def test_submit_team_gate_long_window_compare_request_rejects_full_research_without_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="必须先说明启动原因"):
        submit_team_gate_long_window_compare_request(
            sandbox_root="temp/team_gate_apply_18m/run2",
            trader_types=["stable"],
            base_dir="runtime_data/task_requests",
            confirm_full_research=True,
        )


def test_submit_team_gate_long_window_compare_request_rejects_full_research_without_confirm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="显式传入 --confirm-full-research"):
        submit_team_gate_long_window_compare_request(
            sandbox_root="temp/team_gate_apply_18m/run2",
            trader_types=["stable"],
            base_dir="runtime_data/task_requests",
            full_research_reason="需要一次正式长窗研究",
        )
