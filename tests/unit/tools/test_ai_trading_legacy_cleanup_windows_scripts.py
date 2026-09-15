"""
文件路径：tests/unit/tools/test_ai_trading_legacy_cleanup_windows_scripts.py
文件名：test_ai_trading_legacy_cleanup_windows_scripts.py
文件职责：锁定一次性 legacy 清理任务的 SYSTEM、时间、Docker 和自停用契约。
"""

from __future__ import annotations

from pathlib import Path


def _root() -> Path:
    return Path(__file__).resolve().parents[3]


def test_existing_data_health_registration_is_weekday_system_task() -> None:
    text = (_root() / "tools/windows/register_ai_data_health_tasks.ps1").read_text(encoding="utf-8")

    assert 'DailyTaskName = "trad-ai-data-health-daily"' in text
    assert 'DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "21:00"' in text
    assert 'New-ScheduledTaskPrincipal -UserId "SYSTEM"' in text
    assert "Grant-ScheduledTaskReadExecute" in text
    assert "run_ai_data_health_host.ps1" in text


def test_daily_runner_always_revalidates_cleanup_receipt_in_docker() -> None:
    text = (_root() / "tools/windows/run_ai_data_health_host.ps1").read_text(encoding="utf-8")

    assert "docker compose exec -T app" in text
    assert "run_ai_trading_legacy_cleanup.py" in text
    assert "legacy_cleanup_completed.json" not in text
    assert '$Mode -eq "daily"' in text
    assert "legacy_cleanup_blocked" in text
    assert "throw \"legacy_cleanup" not in text
