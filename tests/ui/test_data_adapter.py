import pandas as pd

from ui.utils.data_adapter import (
    DashboardMetrics,
    get_dashboard_metrics,
    get_recent_trades,
    get_stock_pool_overview,
)


def test_metrics_provider_injection_basic():
    def provider():
        return {
            "today_return_pct": 2.5,
            "today_return_delta_pct": 1.2,
            "portfolio_value": 125000,
            "portfolio_value_delta": 3200,
            "todays_trades": 15,
            "todays_trades_delta": 5,
            "win_rate_pct": 68.0,
            "win_rate_delta_pct": 2.0,
        }

    metrics: DashboardMetrics = get_dashboard_metrics(provider)
    disp = metrics.to_display()
    assert disp["today_return"]["value"] == "2.5%"
    assert disp["today_return"]["delta"] == "+1.2%"
    assert disp["portfolio_value"]["value"].startswith("¥")
    assert disp["todays_trades"]["value"].endswith("笔")
    assert disp["win_rate"]["value"] == "68.0%"


def test_metrics_provider_type_conversion():
    # 混合字符串与数字，验证安全转换
    def provider():
        return {
            "today_return_pct": "3.0",
            "portfolio_value": "100000",
            "todays_trades": "7",
        }

    metrics = get_dashboard_metrics(provider)
    disp = metrics.to_display()
    assert disp["today_return"]["value"] == "3.0%"
    assert disp["portfolio_value"]["value"].startswith("¥100,000")
    assert disp["todays_trades"]["value"] == "7笔"


def test_stock_pool_overview_fetcher_order_and_fill():
    df = pd.DataFrame(
        {
            "股票代码": ["000001"],
            "股票名称": ["平安银行"],
            "最新价": [12.5],
            # 缺少 涨跌幅、市值 列，函数应补齐
        }
    )
    out = get_stock_pool_overview(fetcher=lambda: df)
    assert list(out.columns) == ["股票代码", "股票名称", "最新价", "涨跌幅", "市值"]
    assert len(out) == 1


def test_recent_trades_fetcher_columns():
    df = pd.DataFrame(
        {
            "时间": ["09:30"],
            "股票": ["000001"],
            "操作": ["买入"],
            "价格": [12.3],
            "数量": [1000],
        }
    )
    out = get_recent_trades(fetcher=lambda: df)
    assert list(out.columns) == ["时间", "股票", "操作", "价格", "数量"]
    assert out.iloc[0]["股票"] == "000001"


def test_default_empty_returns_without_files(monkeypatch, tmp_path):
    # 确保默认路径不存在
    # 通过切换当前工作目录到临时目录，使 data/* 默认不存在
    monkeypatch.chdir(tmp_path)
    # 默认无数据：应返回空DataFrame与空指标
    stock = get_stock_pool_overview()
    trades = get_recent_trades()
    metrics = get_dashboard_metrics()
    assert stock.empty
    assert trades.empty
    disp = metrics.to_display()
    assert disp["today_return"]["value"] == "-"
    assert disp["portfolio_value"]["value"] == "-"
