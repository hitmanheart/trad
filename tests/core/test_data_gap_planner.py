#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DataGapPlanner 测试模块

测试数据缺口规划器的核心功能，包括：
- 缺口检测逻辑
- 交易日过滤
- 边界条件处理
- 多段缺口合并
- analyze_gaps 方法集成测试
"""

import sys

from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd

# 添加项目根目录到路径
sys.path.insert(0, "/app")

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


def test_analyze_gaps_method():
    """测试 analyze_gaps 方法"""
    planner = DataGapPlanner()

    # 模拟数据覆盖状态
    with patch.object(planner, "_get_data_coverage") as mock_coverage:
        mock_coverage.return_value = {
            "000001": {"segments": [{"start": "2024-01-01", "end": "2024-01-10"}]},
            "000002": {"segments": [{"start": "2024-01-01", "end": "2024-01-05"}]},
        }

        # 模拟 plan 方法返回
        with patch.object(planner, "plan") as mock_plan:
            mock_plan.return_value = {
                "000001": [],  # 无缺口
                "000002": [{"start": "2024-01-06", "end": "2024-01-15"}],  # 有缺口
            }

            symbols = ["000001", "000002"]
            result = planner.analyze_gaps(symbols)

            # 验证结果格式
            assert isinstance(result, list)
            assert len(result) == 1  # 只有000002有缺口

            gap = result[0]
            assert gap["symbol"] == "000002"
            assert gap["date_range"]["start"] == "2024-01-06"
            assert gap["date_range"]["end"] == "2024-01-15"

            # 验证调用 - _get_data_coverage需要start_date和end_date参数
            mock_coverage.assert_called_once()
            mock_plan.assert_called_once()


def test_analyze_gaps_no_gaps():
    """测试 analyze_gaps 方法 - 无缺口情况"""
    planner = DataGapPlanner()

    with patch.object(planner, "_get_data_coverage") as mock_coverage:
        mock_coverage.return_value = {"000001": {"segments": [{"start": "2024-01-01", "end": "2024-01-31"}]}}

        with patch.object(planner, "plan") as mock_plan:
            mock_plan.return_value = {
                "000001": []  # 无缺口
            }

            result = planner.analyze_gaps(["000001"])

            # 验证无缺口结果
            assert isinstance(result, list)
            assert len(result) == 0


def test_get_data_coverage_method():
    """测试 _get_data_coverage 方法"""
    planner = DataGapPlanner()

    # 模拟文件系统和数据读取
    with patch("os.path.exists") as mock_exists, patch("os.listdir") as mock_listdir, patch(
        "os.path.getsize"
    ) as mock_getsize, patch("pandas.read_csv") as mock_read_csv:
        # 模拟目录存在
        mock_exists.return_value = True

        # 模拟目录中有匹配的文件
        mock_listdir.return_value = ["000001.20240101_20240103_daily.csv"]

        # 模拟文件大小
        mock_getsize.return_value = 1000

        # 模拟CSV数据
        mock_df = pd.DataFrame({"date": ["2024-01-01", "2024-01-02", "2024-01-03"], "close": [100, 101, 102]})
        mock_read_csv.return_value = mock_df

        symbols = ["000001"]
        start_date = "2024-01-01"
        end_date = "2024-01-31"
        result = planner._get_data_coverage(symbols, start_date, end_date)

        # 验证结果结构
        assert isinstance(result, dict)
        assert "000001" in result
        assert "segments" in result["000001"]

        segments = result["000001"]["segments"]
        assert len(segments) == 1
        assert segments[0]["start"] == "2024-01-01"
        assert segments[0]["end"] == "2024-01-03"


def test_get_data_coverage_file_not_exists():
    """测试 _get_data_coverage 方法 - 文件不存在"""
    planner = DataGapPlanner()

    with patch("os.path.exists") as mock_exists:
        # 模拟文件不存在
        mock_exists.return_value = False

        symbols = ["000001"]
        start_date = "2024-01-01"
        end_date = "2024-01-31"
        result = planner._get_data_coverage(symbols, start_date, end_date)

        # 验证无数据结果
        assert isinstance(result, dict)
        assert "000001" in result
        assert result["000001"]["segments"] == []
