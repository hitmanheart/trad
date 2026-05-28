"""
文件路径：tests/tools/test_replay_sector_resonance_daily_history.py
文件名：test_replay_sector_resonance_daily_history.py
文件职责：验证 sector_resonance_daily_history 隔离重放工具的 dry-run 计划与显式写入边界。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools import replay_sector_resonance_daily_history as m


def _touch_ths_daily(root: Path, day: str) -> None:
    ymd = day.replace("-", "")
    target = root / "trad_data" / "unified" / "raw" / "sector" / "ths_daily" / "daily" / f"{ymd}_ths_daily.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("ts_code,name\n885001.TI,主题A\n", encoding="utf-8")


def test_build_replay_plan_uses_available_ths_daily_and_existing_history(tmp_path: Path) -> None:
    _touch_ths_daily(tmp_path, "2026-03-02")
    _touch_ths_daily(tmp_path, "2026-03-03")
    existing = tmp_path / "runtime_data" / "sector_resonance_daily_history" / "2026-03-02_sector_resonance_daily.json"
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text("{}", encoding="utf-8")

    out = m.build_replay_plan(
        start_date="2026-03-01",
        end_date="2026-03-03",
        member_window_segment="safe",
        root_dir=tmp_path,
    )

    assert out["mode"] == "dry_run"
    assert out["facts_only"] is True
    assert out["formal_use_allowed"] is False
    assert out["member_window_segment"] == "safe"
    assert out["available_trade_days"] == 2
    assert out["already_existing_history_days"] == 1
    assert out["planned_write_days"] == 2
    assert [x["as_of_date"] for x in out["planned"]] == ["2026-03-02", "2026-03-03"]
    assert out["planned"][0]["already_exists"] is True
    assert "2026-03-01" in out["missing_ths_daily_days"]
    assert "rl_observation_reward_action_label_serving" in out["must_not_read_as"]


def test_run_replay_dry_run_does_not_call_writer(tmp_path: Path, monkeypatch: Any) -> None:
    _touch_ths_daily(tmp_path, "2026-03-02")

    def _raise_if_called(**_kwargs: Any) -> None:
        raise AssertionError("writer should not be called in dry-run")

    monkeypatch.setattr(m, "generate_sector_resonance_daily_report", _raise_if_called)

    out = m.run_replay(
        start_date="2026-03-02",
        end_date="2026-03-02",
        member_window_segment="safe",
        write=False,
        root_dir=tmp_path,
    )

    assert out["mode"] == "dry_run"
    assert out["planned_write_days"] == 1


def test_run_replay_write_requires_explicit_write_and_calls_existing_service(tmp_path: Path, monkeypatch: Any) -> None:
    _touch_ths_daily(tmp_path, "2026-03-02")
    calls: list[dict[str, Any]] = []

    def _fake_generate_sector_resonance_daily_report(
        *,
        as_of_date: str | None = None,
        write: bool = False,
    ) -> dict[str, Any]:
        calls.append({"as_of_date": as_of_date, "write": write})
        return {"status": "ready", "source_trade_date": as_of_date}

    monkeypatch.setattr(m, "generate_sector_resonance_daily_report", _fake_generate_sector_resonance_daily_report)

    out = m.run_replay(
        start_date="2026-03-02",
        end_date="2026-03-02",
        member_window_segment="safe",
        write=True,
        root_dir=tmp_path,
    )

    assert out["mode"] == "write"
    assert out["written_days"] == 1
    assert calls == [{"as_of_date": "2026-03-02", "write": True}]


def test_main_dry_run_prints_json(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.chdir(tmp_path)
    _touch_ths_daily(tmp_path, "2026-03-02")

    exit_code = m.main(
        [
            "--start-date",
            "2026-03-02",
            "--end-date",
            "2026-03-02",
            "--member-window-segment",
            "safe",
            "--dry-run",
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "dry_run"
    assert payload["planned_write_days"] == 1
