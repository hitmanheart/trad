"""
文件路径：tests/unit/test_trade_switches_page_copy.py
文件名：test_trade_switches_page_copy.py
文件职责：保护交易开关页的关键口径文案，避免 UI 再把"信号融合开关"误讲成"最终仓位/最终预算/最终收益开关"。
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from zui.pages import trade_switches_page as trade_switches_page_module
from zui.pages.trade_switches_page import (
    _build_default_plan_readable_snapshot,
    _build_runtime_fact_rows,
    _build_switch_rows,
    _get_raw_config,
    _load_latest_default_plan,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def test_market_env_weight_policy_mode_is_not_shown_as_formal_switch() -> None:
    rows = _build_switch_rows(raw_cfg={})

    assert all(r.switch_id != "trading_plan_generation.market_env_weight_policy_mode" for r in rows)
    assert all(r.switch_id != "trading_plan_generation.market_env_weight_policy_min_samples" for r in rows)
    assert all(r.switch_id != "trading_plan_generation.market_env_weight_policy_clip" for r in rows)
    assert all(r.switch_id != "trading_plan_generation.market_env_weight_policy_max_window_end_lag_days" for r in rows)


def test_page_header_states_fixed_equal_seat_funding() -> None:
    source = Path("zui/pages/trade_switches_page.py").read_text(encoding="utf-8")

    assert "Team Gate 正式资金固定四席各 25%" in source
    assert "fair25d/offline_eval 仅作研究表现和执行归因" in source
    assert "Team Gate 权重按 fair25d/offline_eval" not in source


def test_local_market_preflight_copy_marks_fixed_production_guardrail() -> None:
    rows = _build_switch_rows(raw_cfg={})
    target = next(r for r in rows if r.switch_id == "trading_plan_generation.enable_local_market_data_preflight")

    assert "缺数据/短历史过多时 fail-fast" in target.effect
    assert "当前生产固定路线=True" in target.notes
    assert "不建议关闭" in target.notes


def test_default_plan_readable_snapshot_uses_chinese_rows_and_order_preview() -> None:
    out = _build_default_plan_readable_snapshot(
        "2026-05-20",
        {
            "trading_plan": {
                "status": "no_signals",
                "total_value": 12345.67,
                "orders": [
                    {
                        "symbol": "000001.SZ",
                        "action": "buy",
                        "quantity": 100,
                        "price": 12.3,
                        "value": 1230,
                        "reason": "stable signal",
                    }
                ],
            },
            "diagnostics": {
                "team_gate": {
                    "scope": "default_team",
                    "weights_source_mode": "production_equal_seat",
                    "weights_by_trader": {
                        "stable": 0.25,
                        "trend": 0.25,
                        "opportunistic": 0.25,
                        "explorer": 0.25,
                    },
                }
            },
            "trade_gate": {"status": "pass"},
        },
        stock_name_map={"000001.SZ": "平安银行"},
        formal_plan_status={"today_formal_plan_status_kind": "recovered_after_failed_daily_workflow"},
    )

    summary = _require_object_rows(out["summary_rows"])
    assert {"项目", "当前事实", "人话说明"} <= set(summary[0])
    assert "正式团队计划日期" in _require_text(next(row for row in summary if row["项目"] == "计划日期")["人话说明"])
    assert next(row for row in summary if row["项目"] == "正式状态")["当前事实"] == "recovered_after_failed_daily_workflow"
    assert next(row for row in summary if row["项目"] == "计划状态")["当前事实"] == "没有新的交易信号"
    assert "stable=25.0%" in next(row for row in summary if row["项目"] == "Trader 权重")["当前事实"]
    assert next(row for row in summary if row["项目"] == "权重来源模式")["当前事实"] == "production_equal_seat"
    assert "原始字段：production_equal_seat" in _require_text(
        next(row for row in summary if row["项目"] == "权重来源模式")["人话说明"]
    )
    assert next(row for row in summary if row["项目"] == "Team Gate 作用范围")["当前事实"] == "默认团队计划"
    assert next(row for row in summary if row["项目"] == "Trade Gate")["当前事实"] == "通过"
    assert all(row["项目"] != "MarketEnv 是否改权重" for row in summary)
    order_rows = _require_object_rows(out["order_rows"])
    assert order_rows[0]["股票代码"] == "000001.SZ"
    assert order_rows[0]["股票名称"] == "平安银行"
    assert order_rows[0]["金额"] == "1,230.00"
    raw_snapshot = _require_object(out["raw_snapshot"])
    assert raw_snapshot["plan_status"] == "no_signals"


def test_runtime_fact_rows_are_chinese_and_include_ssot_paths() -> None:
    rows = _build_runtime_fact_rows(
        policy={"status": "ok", "window_end_latest": "2026-05-17", "generated_at": "2026-05-18T01:00:00"},
        offline_eval={"status": "completed", "window_end": "2026-05-17", "generated_at": "2026-05-18T02:00:00"},
        weights=None,
    )

    assert rows[0]["事实项"] == "MarketEnv 权重策略"
    assert rows[0]["状态"] == "已退役"
    assert "fair25d" in rows[0]["人话说明"]
    assert rows[1]["状态"] == "已完成"
    assert rows[2]["事实项"] == "当前融合权重"
    assert rows[2]["状态"] == "正式四席等权"
    assert rows[2]["SSOT"] == "production_equal_seat_budget_v1"
    assert rows[2]["状态"] == "正式四席等权"


def test_get_raw_config_logs_warning_and_falls_back_on_failure() -> None:
    error = RuntimeError("boom")

    with (
        patch("config.unified_config_v2.get_raw_config_data", side_effect=error),
        patch.object(trade_switches_page_module.logger, "warning") as mock_warning,
    ):
        out = _get_raw_config()

    assert out == {}
    mock_warning.assert_called_once_with("读取 raw config 失败: %s", error)


def test_load_latest_default_plan_skips_baseline_only_day(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    baseline_only = reports_root / "2026-06-28"
    baseline_only.mkdir(parents=True, exist_ok=True)
    (baseline_only / "trading_plan_baseline.json").write_text(
        json.dumps({"trading_plan": {"status": "ok"}}, ensure_ascii=False),
        encoding="utf-8",
    )

    formal_day = reports_root / "2026-06-27"
    formal_day.mkdir(parents=True, exist_ok=True)
    (formal_day / "trading_plan_final.json").write_text(
        json.dumps({"trading_plan": {"status": "ok", "orders": []}}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)

    day, plan, _status = _load_latest_default_plan()

    assert day == "2026-06-27"
    assert isinstance(plan, dict)
