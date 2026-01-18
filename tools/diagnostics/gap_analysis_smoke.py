#!/usr/bin/env python3
"""
文件路径：scripts/testing/smoke_gap_analysis_fix.py
文件名：smoke_gap_analysis_fix.py
主要职责：手工冒烟验证缺口分析服务能否正确读取元数据中的已下载数据。
"""
import json
from datetime import datetime
from pathlib import Path

from config.path_manager import get_path_manager
from share.types import DataType as GapDataType
from zservices.data.gap_analysis_service import GapAnalysisService


def _resolve_stock_meta_json_path() -> Path:
    pm = get_path_manager()
    candidates = [
        # 测试隔离优先（test_unified/metadata/...）
        pm.get_data_dir("metadata") / "stock.meta.json",
        # 兼容历史生产口径（unified/metadata/...）
        pm.get_trad_data_root() / "unified" / "metadata" / "stock.meta.json",
        # 兜底：相对路径（通常为宿主机挂载路径）
        Path("trad_data/unified/metadata/stock.meta.json"),
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def test_metadata_reading():
    """测试元数据读取"""
    print("=" * 60)
    print("测试1: 验证元数据格式")
    print("=" * 60)

    meta_path = _resolve_stock_meta_json_path()
    with open(meta_path, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    symbol_index = metadata.get('symbol_index', {})
    test_symbols = ['000001.SZ', '600000.SH', '300085.SZ']

    for symbol in test_symbols:
        if symbol in symbol_index:
            symbol_data = symbol_index[symbol]
            print(f"\n{symbol}:")
            print(f"  类型: {type(symbol_data).__name__}")
            print(f"  start_date: {symbol_data.get('start_date')}")
            print(f"  end_date: {symbol_data.get('end_date')}")
            print(f"  record_count: {symbol_data.get('record_count')}")

            # 测试日期转换
            start_date = symbol_data.get('start_date')
            end_date = symbol_data.get('end_date')

            if start_date and len(start_date) == 8:
                start_formatted = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:8]}"
                end_formatted = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:8]}"
                print(f"  转换后: {start_formatted} ~ {end_formatted}")

    print("\n" + "=" * 60)
    print("测试2: 测试缺口分析服务")
    print("=" * 60)

    # 初始化缺口分析服务
    gap_service = GapAnalysisService()
    gap_service.start()

    try:
        # 测试单个标的的缺口检测
        test_symbol = '000001.SZ'
        print(f"\n测试标的: {test_symbol}")
        print(f"查询日期范围: 2022-10-20 ~ 2025-10-20 (近3年)")

        # 调用analyze_gaps
        result = gap_service.analyze_gaps(
            symbols=[test_symbol],
            data_type=GapDataType.STOCK,
            use_full_market=False,
            force_refresh=True,
            start_date="2022-10-20",
            end_date="2025-10-20",
        )

        print(f"\n缺口分析结果:")
        print(f"  总标的数: {result.total_symbols}")
        print(f"  总缺口数: {result.total_gaps}")
        print(f"  预估时间: {result.estimated_time_minutes:.2f} 分钟")
        print(f"  预估数据量: {result.estimated_volume_mb} MB")
        print(f"  门控决策: {result.gate_decision.value}")
        print(f"  门控消息: {result.gate_message}")

        if result.gaps:
            print(f"\n缺口详情 (前5个):")
            for i, gap in enumerate(result.gaps[:5], 1):
                print(f"  {i}. {gap.symbol}: {gap.start_date} ~ {gap.end_date} ({gap.gap_days}天)")
                print(f"     状态: {gap.metadata.get('status', 'unknown')}")

        # 判断修复是否成功
        print("\n" + "=" * 60)
        if result.total_gaps == 0:
            print("✅ 修复成功！缺口分析正确识别到已下载的数据")
        elif result.total_gaps < 10:
            print("✅ 修复成功！仅有少量合理缺口（可能是最近几天的数据）")
        else:
            print("⚠️ 仍有较多缺口，需要进一步调查")
            # 检查缺口状态
            metadata_unavailable = sum(
                1 for gap in result.gaps
                if gap.metadata.get('status') == 'metadata_unavailable'
            )
            if metadata_unavailable > 0:
                print(f"   其中 {metadata_unavailable} 个是'元数据未知'状态")

    finally:
        gap_service.stop()


if __name__ == "__main__":
    test_metadata_reading()
