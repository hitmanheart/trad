"""
文件路径：tests/unit/test_formal_plan_day_resolution.py
文件名：test_formal_plan_day_resolution.py
文件职责：保护正式计划日期解析只认"真正有计划文件的目录"，避免空目录误伤最新窗口。
"""

from __future__ import annotations

from pathlib import Path

from zservices.preflight.review_case_pack_service import _resolve_as_of_date as resolve_case_as_of_date
from zservices.preflight.trading_plan_briefing_service import _resolve_as_of_date as resolve_brief_as_of_date
from zservices.trading.trading_plan_offline_evaluation_service import _list_plan_days


def test_list_plan_days_ignores_empty_day_directories(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2026-04-17").mkdir(parents=True)
    (plan_root / "2026-04-17" / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    (plan_root / "2026-04-20").mkdir(parents=True)

    out = _list_plan_days(plan_root)

    assert [item.isoformat() for item in out] == ["2026-04-17"]


def test_trading_plan_brief_resolve_as_of_date_skips_empty_latest_dir(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2026-04-17").mkdir(parents=True)
    (plan_root / "2026-04-17" / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    (plan_root / "2026-04-20").mkdir(parents=True)

    out = resolve_brief_as_of_date(plan_root=plan_root, as_of_date=None)

    assert out == "2026-04-17"


def test_review_case_pack_resolve_as_of_date_skips_empty_latest_dir(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2026-04-17").mkdir(parents=True)
    (plan_root / "2026-04-17" / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    (plan_root / "2026-04-20").mkdir(parents=True)

    out = resolve_case_as_of_date(plan_root=plan_root, as_of_date=None)

    assert out == "2026-04-17"


def test_formal_plan_day_resolution_skips_day_with_only_baseline_and_final(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2026-04-17").mkdir(parents=True)
    (plan_root / "2026-04-17" / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    latest_dir = plan_root / "2026-04-20"
    latest_dir.mkdir(parents=True)
    (latest_dir / "trading_plan_baseline.json").write_text("{}", encoding="utf-8")
    (latest_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")

    assert resolve_brief_as_of_date(plan_root=plan_root, as_of_date=None) == "2026-04-17"
    assert resolve_case_as_of_date(plan_root=plan_root, as_of_date=None) == "2026-04-17"
