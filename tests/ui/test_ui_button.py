#!/usr/bin/env python3
"""
测试UI按钮功能：获取近3年股票、基金、指数数据
"""

import sys
from typing import Any, cast

sys.path.insert(0, "/app")

from zinfra.base.audit import generate_trace_id
from zservices.data.data_operation_service import DataOperationService


def test_ui_button() -> None:
    """测试UI按钮点击功能"""

    # 创建DataOperationService实例
    data_service = cast(Any, DataOperationService)(manager_name="test_data_operation")

    # 测试UI按钮点击：获取近3年股票、基金、指数数据
    print("=== 测试UI按钮点击：获取近3年数据 ===")

    trace_id = generate_trace_id()

    # 获取股票和指数代码
    stock_symbols = ["000001.SZ", "000002.SZ", "600000.SH", "600036.SH", "000858.SZ"]
    index_symbols = ["000001.SH", "399001.SZ", "399006.SZ"]

    print(f"股票代码数量: {len(stock_symbols)}")
    print(f"指数代码数量: {len(index_symbols)}")
    print(f"跟踪ID: {trace_id}")

    # 执行数据分析和下载流程
    result = data_service.orchestrate_unified_data_analysis_and_download(
        stock_symbols=stock_symbols,
        index_symbols=index_symbols,
        enable_integrity_check=True,
        use_cache=False,
    )

    print("\n=== 分析结果 ===")
    print(f"成功: {result.get('success', False)}")

    if result.get("success"):
        analysis_results = result.get("analysis_results", {})
        download_needs = result.get("download_needs", {})
        summary = result.get("summary", {})

        print("\n--- 各类数据分析结果 ---")
        for data_type in ["stock", "fund_data", "index"]:
            if data_type in analysis_results:
                analysis = analysis_results[data_type]
                needs_download = download_needs.get(data_type, False)

                print(f"{data_type.upper()}数据:")
                print(f"  总缺口数: {analysis.total_gaps}")
                print(f"  需要下载: {needs_download}")

                if hasattr(analysis, "gate_decision"):
                    print(f"  Gate决策: {analysis.gate_decision.value}")
                    print(f"  Gate消息: {analysis.gate_message}")

                if hasattr(analysis, "estimated_time_minutes"):
                    print(f"  预计时间: {analysis.estimated_time_minutes}分钟")

                if hasattr(analysis, "estimated_volume_mb"):
                    print(f"  预计数据量: {analysis.estimated_volume_mb}MB")

                print(f"  分析对象类型: {type(analysis).__name__}")
                print(
                    f"  分析对象属性: "
                    f"{[attr for attr in dir(analysis) if not attr.startswith('_')]}"
                )

        print("\n--- 汇总信息 ---")
        print(f"总缺口数: {summary.get('total_gaps', 0)}")
        print(f"需要下载: {summary.get('needs_download', False)}")
        print(f"股票代码数: {summary.get('stock_symbols_count', 0)}")
        print(f"指数代码数: {summary.get('index_symbols_count', 0)}")
        print(f"分析时间: {result.get('timestamp', 'N/A')}")
    else:
        print(f"分析失败: {result.get('error', '未知错误')}")


if __name__ == "__main__":
    test_ui_button()
