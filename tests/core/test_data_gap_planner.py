from datetime import datetime, timedelta

from core.data.data_gap_planner import DataGapPlanner


def _make_trading_days(start: str, end: str):
    """生成[start, end]之间的模拟交易日（周一至周五）。"""
    d0 = datetime.strptime(start, "%Y-%m-%d")
    d1 = datetime.strptime(end, "%Y-%m-%d")
    days = []
    cur = d0
    while cur <= d1:
        if cur.weekday() < 5:  # 0-4 为工作日
            days.append(cur.strftime("%Y-%m-%d"))
        cur += timedelta(days=1)
    return days


def test_gap_planner_empty_and_full_coverage(monkeypatch):
    planner = DataGapPlanner()
    # 非法窗口与空交易日
    assert planner.plan("", "2024-01-10", {}) == {}
    assert planner.plan("2024-01-10", "2024-01-01", {}) == {}
    assert planner.plan("2024-01-01", "2024-01-01", {}, trading_days=[]) == {}
    # 全覆盖：无缺口
    trading_days = [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
    ]
    coverage = {"000001.SZ": {"segments": [{"start": "2024-01-02", "end": "2024-01-05"}]}}
    plan = planner.plan(
        "2024-01-02", "2024-01-05", coverage, trading_days=trading_days, symbols=["000001.SZ"], trace_id="T1"
    )
    assert plan == {}


def test_gap_planner_multiple_segments_and_edges():
    planner = DataGapPlanner()
    # 跨周末的交易日（不包含周末本身）
    trading_days = [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
        "2024-01-08",
        "2024-01-09",
    ]
    coverage = {
        # 覆盖中间两天
        "000001.SZ": {"segments": [{"start": "2024-01-03", "end": "2024-01-04"}]},
        # 覆盖最后两天
        "000002.SZ": {"segments": [{"start": "2024-01-08", "end": "2024-01-09"}]},
    }
    plan = planner.plan(
        "2024-01-02", "2024-01-09", coverage, trading_days=trading_days, symbols=["000001.SZ", "000002.SZ"]
    )
    # 000001.SZ 缺口：2024-01-02，和 2024-01-05~2024-01-09（按交易日连续合并）
    assert plan["000001.SZ"] == [
        {"start": "2024-01-02", "end": "2024-01-02"},
        {"start": "2024-01-05", "end": "2024-01-09"},
    ]
    # 000002.SZ 缺口：2024-01-02 ~ 2024-01-05
    assert plan["000002.SZ"] == [
        {"start": "2024-01-02", "end": "2024-01-05"},
    ]


def test_gap_planner_filter_non_trading_days():
    planner = DataGapPlanner()
    # 自定义交易日（跳过 01-04 模拟非交易日/停牌）
    custom_days = [
        "2024-01-02",
        "2024-01-03",
        "2024-01-05",
    ]
    coverage = {
        "000001.SZ": {
            "segments": [{"start": "2024-01-02", "end": "2024-01-03"}],
        }
    }
    plan = planner.plan(
        "2024-01-02", "2024-01-05", coverage, trading_days=custom_days, symbols=["000001.SZ"], trace_id="T2"
    )
    # 期望仅 2024-01-05 为缺口（01-04 不在交易日列表中被忽略）
    assert plan["000001.SZ"] == [{"start": "2024-01-05", "end": "2024-01-05"}]
