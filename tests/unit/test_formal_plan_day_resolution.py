"""
文件路径：tests/unit/test_formal_plan_day_resolution.py
文件名：test_formal_plan_day_resolution.py
文件职责：保护不同正式计划消费者对日期解析的当前契约，避免把 final-only、workflow-visible 和任意计划文件统计混为一谈。
"""

from __future__ import annotations

from pathlib import Path

from zservices.preflight.review_case_pack_service import _resolve_as_of_date as resolve_case_as_of_date
from zservices.preflight.trading_plan_briefing_service import _resolve_as_of_date as resolve_brief_as_of_date
from zservices.trading.trading_plan_offline_evaluation_service import _list_plan_days


def test_list_plan_days_accepts_any_trading_plan_artifact(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    old_day = plan_root / "2026-04-17"
    old_day.mkdir(parents=True)
    (old_day / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    latest_dir = plan_root / "2026-04-20"
    latest_dir.mkdir(parents=True)
    (latest_dir / "trading_plan_baseline.json").write_text("{}", encoding="utf-8")

    out = _list_plan_days(plan_root)

    assert [item.isoformat() for item in out] == ["2026-04-17", "2026-04-20"]


def test_trading_plan_brief_resolve_as_of_date_ignores_legacy_default_without_final(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    legacy_day = plan_root / "2026-04-17"
    legacy_day.mkdir(parents=True)
    (legacy_day / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    latest_dir = plan_root / "2026-04-20"
    latest_dir.mkdir(parents=True)
    (latest_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")

    out = resolve_brief_as_of_date(plan_root=plan_root, as_of_date=None)

    assert out == "2026-04-20"


def test_review_case_pack_resolve_as_of_date_ignores_retired_default_only_sample(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    legacy_day = plan_root / "2026-04-17"
    legacy_day.mkdir(parents=True)
    (legacy_day / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    latest_dir = plan_root / "2026-04-20"
    latest_dir.mkdir(parents=True)
    (latest_dir / "trading_plan_baseline.json").write_text("{}", encoding="utf-8")

    out = resolve_case_as_of_date(plan_root=plan_root, as_of_date=None)

    assert out == "2026-04-20"


def test_review_case_pack_prefers_latest_final_over_older_legacy_default(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    legacy_day = plan_root / "2026-04-17"
    legacy_day.mkdir(parents=True)
    (legacy_day / "trading_plan_default.json").write_text("{}", encoding="utf-8")
    latest_dir = plan_root / "2026-04-20"
    latest_dir.mkdir(parents=True)
    (latest_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")

    out = resolve_case_as_of_date(plan_root=plan_root, as_of_date=None)

    assert out == "2026-04-20"
