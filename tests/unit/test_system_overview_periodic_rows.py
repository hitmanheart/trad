"""
文件路径：tests/unit/test_system_overview_periodic_rows.py
文件名：test_system_overview_periodic_rows.py
文件职责：验证系统概览页会展示新的股性周训前补缺与 LGBM 周度正式训练，避免 UI 继续漏展示关键周期任务。
"""

from __future__ import annotations

import pytest

from zui.pages import system_overview_page as page


def test_periodic_rows_include_stock_behavior_prepare_and_lgbm_weekly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    history_entries: list[dict[str, object]] = [
        {
            "task_type": "stock_behavior_weekly_prepare",
            "status": "completed",
            "started_at": "2026-03-28T01:30:00Z",
            "completed_at": "2026-03-28T01:36:00Z",
            "_file": "demo_prepare.json",
            "metadata": {
                "workflow_id": "weekly_lgbm_training_20260328_013000",
                "stock_behavior_weekly_prepare": {
                    "latest_trade_date": "20260327",
                    "prepared_start_date": "20260314",
                    "prepared_end_date": "20260327",
                    "refreshed_days": 2,
                    "missing_days": 0,
                },
            },
        },
        {
            "task_type": "lgbm_weekly_training",
            "status": "completed",
            "started_at": "2026-03-28T01:36:00Z",
            "completed_at": "2026-03-28T02:10:00Z",
            "_file": "demo_lgbm.json",
            "metadata": {
                "workflow_id": "weekly_lgbm_training_20260328_013000",
                "lgbm_weekly_training": {
                    "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
                    "feature_set_version": "stock_selection_features_v6_sector_top3",
                    "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
                    "success_trader_count": 4,
                    "trader_count": 4,
                    "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
                    "style_fit_shadow_maintenance": {
                        "status": "supervised_shadow_pending_refresh_wait_daily_stock_selection"
                    },
                },
            },
        },
    ]
    schedule = {"stock_selection_lgbm_weekly_workflow": "30 1 * * sat"}

    automation_rows = page._build_periodic_non_training_workbench_rows(
        schedule=schedule,
        history_entries=history_entries,
    )
    training_rows = page._build_periodic_workbench_rows(
        schedule=schedule,
        history_entries=history_entries,
    )

    prepare_row = next(row for row in automation_rows if row["job_key"] == "stock_behavior_weekly_prepare")
    assert prepare_row["cron"] == "30 1 * * sat"
    assert "补齐=2" in str(prepare_row["last_result_summary"])

    lgbm_row = next(row for row in training_rows if row["job_key"] == "lgbm_weekly_training")
    assert lgbm_row["cron"] == "30 1 * * sat"
    assert "Trader=4/4" in str(lgbm_row["last_result_summary"])
    assert "style_fit=supervised_shadow_pending_refresh_wait_daily_stock_selection" in str(lgbm_row["last_result_summary"])
    assert "待正式日选刷新" in str(lgbm_row["last_result_summary"])


def test_daily_stock_selection_summary_shows_style_fit_shadow_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    history_entries: list[dict[str, object]] = [
        {
            "task_type": "stock_selection",
            "status": "completed",
            "started_at": "2026-04-17T01:30:00Z",
            "completed_at": "2026-04-17T01:35:00Z",
            "_file": "demo_stock_selection.json",
            "metadata": {
                "workflow_id": "daily_workflow_20260417_013000",
                "step_name": "stock_selection",
                "style_fit_shadow_refresh": {
                    "status": "ok",
                    "fit_trader_count": 2,
                    "mismatch_trader_count": 1,
                },
            },
        }
    ]
    schedule = {"daily_workflow": "30 1 * * 1-5"}

    automation_rows = page._build_periodic_non_training_workbench_rows(
        schedule=schedule,
        history_entries=history_entries,
    )

    stock_row = next(row for row in automation_rows if row["job_key"] == "daily_stock_selection")
    assert "shadow=ok" in str(stock_row["last_result_summary"])
    assert "fit=2" in str(stock_row["last_result_summary"])
