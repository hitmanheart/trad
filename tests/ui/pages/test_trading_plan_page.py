from __future__ import annotations

import json
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from zui.pages.trading_plan_page import TradingPlanPage


def test_trading_plan_page_no_ui_signal_generation_methods() -> None:
    page = TradingPlanPage()
    assert not hasattr(page, "_generate_trading_signals")
    assert not hasattr(page, "_generate_trading_plan")


def _make_price_frame(*, start: float, returns: list[float]) -> object:
    import pandas as pd

    close = [float(start)]
    for r in returns:
        close.append(close[-1] * (1.0 + float(r)))
    close = close[1:]
    high = [c * 1.01 for c in close]
    low = [c * 0.99 for c in close]
    vol = [1_000_000.0 for _ in close]
    return pd.DataFrame({"close": close, "high": high, "low": low, "volume": vol})


def test_trading_plan_page_market_env_multi_uses_local_index_data() -> None:
    from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

    bull_df = _make_price_frame(
        start=100.0,
        returns=[0.012, -0.004] * 20,
    )
    sideways_df = _make_price_frame(
        start=100.0,
        returns=[0.008, -0.008] * 20,
    )

    class _StubUDM:
        def load_index_data(self, *, symbol: str, start_date: str, end_date: str):  # noqa: ANN001
            _ = start_date
            _ = end_date
            if symbol == "000001.SH":
                return bull_df
            if symbol == "000300.SH":
                return sideways_df
            return None

    page = TradingPlanPage()
    page._market_env_judge = MarketEnvJudgeService()

    with patch("zinfra.persistence.unified_data_manager.get_unified_data_manager", return_value=_StubUDM()):
        envs = page._get_market_environment_multi()

    assert [t for (t, _) in envs] == ["上证综指（000001.SH）", "沪深300（000300.SH）"]

    e1 = envs[0][1]
    e2 = envs[1][1]
    assert e1.get("environment") in {
        "牛市",
        "熊市",
        "上升趋势",
        "下降趋势",
        "震荡市",
        "高波动",
        "低波动",
        "中性",
    }
    assert e2.get("environment") in {
        "牛市",
        "熊市",
        "上升趋势",
        "下降趋势",
        "震荡市",
        "高波动",
        "低波动",
        "中性",
    }
    assert e1.get("volatility") in {"高", "中等", "低"}
    assert e2.get("volatility") in {"高", "中等", "低"}
    assert "confidence" not in e1
    assert "confidence" not in e2
    assert "suggested_action" not in e1
    assert "suggested_action" not in e2
    assert isinstance(e1.get("features"), dict)
    assert isinstance(e2.get("features"), dict)


def test_trading_plan_page_generate_uses_generation_service(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    plan_root = tmp_path / "reports" / "trader_plans"
    snapshot_path = tmp_path / "runtime_data" / "stock_selection_history" / "dummy_stock_selection_by_trader.json"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text("{}", encoding="utf-8")

    def _fake_generate_trading_plan_for_date(*, as_of_date, trader_types, account_config, output_dir, plan_inputs, prefer_governed_output):  # noqa: ANN001
        _ = account_config
        _ = prefer_governed_output
        assert trader_types is None
        assert isinstance(plan_inputs, dict) and "default" in plan_inputs
        cp = (plan_inputs.get("default") or {}).get("candidate_pool") or {}
        sp = (cp.get("stock_selection_snapshot_paths") or {}).get("runtime_history") or ""
        assert str(sp) == str(snapshot_path.as_posix())
        out = Path(output_dir)
        assert out.name == as_of_date
        assert out.parent.name == "trader_plans"
        out.mkdir(parents=True, exist_ok=True)
        (out / "trading_plan_default.json").write_text(
            json.dumps(
                {
                    "plan_metadata": {"as_of_date": as_of_date, "trader_type": "default"},
                    "trading_plan": {"orders": [], "status": "no_signals", "reason": "test"},
                    "signals": [],
                    "diagnostics": {"test": True},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    with patch("zui.pages.trading_plan_page.st") as mock_st:
        mock_st.session_state = SimpleNamespace()
        mock_st.spinner.return_value = nullcontext()
        mock_st.error.return_value = None
        mock_st.success.return_value = None
        mock_st.caption.return_value = None
        mock_st.markdown.return_value = None

        with patch(
            "zui.pages.trading_plan_page._load_latest_stock_selection_snapshot",
            return_value={"_snapshot_path": str(snapshot_path.as_posix())},
        ):
            with patch(
                "zservices.trading.trading_plan_generation_service.generate_trading_plan_for_date",
                side_effect=_fake_generate_trading_plan_for_date,
            ) as mock_generate:
                page = TradingPlanPage()
                page._workflow_plan_root = lambda: plan_root  # type: ignore[method-assign]

                with patch.object(page, "_render_plan") as mock_render_plan:
                    default_total_value = float(
                        TradingPlanGenerationConfig().total_value_default
                    )
                    page._generate_and_display_plan(
                        plan_date=date(2026, 1, 7),
                        portfolio={
                            "total_value": default_total_value,
                            "available_cash": default_total_value,
                            "position_value": 0.0,
                            "current_position_ratio": 0.0,
                            "positions": {},
                        },
                    )
                    assert mock_generate.called
                    mock_render_plan.assert_called_once()
