"""
文件路径：tests/unit/tools/test_ai_data_health_windows_scripts.py
文件名：test_ai_data_health_windows_scripts.py
文件职责：锁定数据健康 Windows 任务的时间、SYSTEM 权限和统一 Docker runner 接线。
"""

from __future__ import annotations

from pathlib import Path


def _root() -> Path:
    return Path(__file__).resolve().parents[3]


def test_registration_script_has_daily_weekly_system_contract() -> None:
    text = (_root() / "tools/windows/register_ai_data_health_tasks.ps1").read_text(encoding="utf-8")

    assert 'New-ScheduledTaskPrincipal -UserId "SYSTEM"' in text
    assert 'DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "21:00"' in text
    assert 'DaysOfWeek Saturday -At "03:00"' in text
    assert 'daily_schedule = "weekdays 21:00"' in text
    assert "Grant-ScheduledTaskReadExecute" in text
    assert "run_ai_data_health_host.ps1" in text


def test_host_runner_reuses_docker_app_entrypoint() -> None:
    text = (_root() / "tools/windows/run_ai_data_health_host.ps1").read_text(encoding="utf-8")

    assert '[string]$ProjectRoot = ""' in text
    assert 'if ([string]::IsNullOrWhiteSpace($ProjectRoot))' in text
    assert '$ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\\..")).Path' in text
    assert "docker compose exec -T app" in text
    assert "run_ai_data_health_check.py" in text
    assert "data_health_end_day_invalid" in text
    assert "legacy_cleanup" not in text
