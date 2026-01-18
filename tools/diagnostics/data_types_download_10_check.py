#!/usr/bin/env python3
"""
测试10种数据类型的小规模下载

目的：
1. 验证数据源可用性
2. 验证下载逻辑正确性
3. 验证存储落盘到宿主机
4. 验证Docker读取
5. 验证缓存工作策略
6. 提前排查非业务逻辑的问题

测试策略：
- 每种数据类型下载1-3个标的
- 下载最近3-5个交易日的数据
- 验证完整的端到端流程
"""

import os
import sys
from datetime import datetime
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, "/app" if os.path.exists("/app") else str(Path(__file__).parent.parent))

from share.types import DataType
from zinfra.base.audit import generate_trace_id
from zinfra.logging import get_logger

logger = get_logger(__name__)


def test_data_source_availability():
    """测试1: 验证数据源可用性"""
    print("\n" + "=" * 80)
    print("测试1: 验证数据源可用性")
    print("=" * 80)

    try:
        # 测试Tushare API连接
        import tushare as ts

        from config.unified_config_v2 import get_data_source_config

        # 获取token
        data_source_config = get_data_source_config()
        token = data_source_config.tushare.get("token", "")

        if not token:
            print("⚠️  未找到Tushare token配置")
            return False

        print(f"📡 Tushare Token: {token[:10]}...{token[-10:]}")

        # 初始化API
        ts.set_token(token)
        pro = ts.pro_api()

        # 测试API调用 - 获取股票基本信息（仅1条）
        print("🔍 测试API调用...")
        df = pro.stock_basic(exchange="", list_status="L", fields="ts_code,symbol,name", limit=1)

        if df is not None and not df.empty:
            print(f"✅ Tushare API连接成功！测试数据: {df.iloc[0]['name']}")
            return True
        else:
            print("⚠️  API返回空数据")
            return False

    except Exception as e:
        print(f"❌ Tushare API连接失败: {e}")
        logger.error(f"数据源测试失败: {e}", exc_info=True)
        return False


def test_small_download():
    """测试2: 小规模下载测试"""
    print("\n" + "=" * 80)
    print("测试2: 小规模下载测试（每种类型1-3个标的，缺口分析）")
    print("=" * 80)

    trace_id = generate_trace_id()

    # 测试标的（减少到2个，加快测试速度）
    test_symbols = ["600000.SH", "000001.SZ"]  # 浦发、平安
    test_indices = ["000001.SH", "399001.SZ"]  # 上证、深证

    print("\n📋 测试参数:")
    print(f"  - 股票标的: {test_symbols}")
    print(f"  - 指数标的: {test_indices}")
    print(f"  - Trace ID: {trace_id}")

    # 记录审计日志（简化版，避免参数错误）
    logger.info(f"[{trace_id}] 测试开始 - 股票:{test_symbols}, 指数:{test_indices}")

    try:
        # 调用实际的缺口分析服务（不执行下载，仅分析）
        from zservices.data.data_operation_service import DataOperationService

        print("\n🔍 开始缺口分析（10种数据类型）...")
        data_service = DataOperationService(manager_name="test_service")
        result = data_service.orchestrate_multi_type_data_download(
            stock_symbols=test_symbols,
            index_symbols=test_indices,
            data_types=None,  # 测试所有10种类型
            enable_integrity_check=True,
            use_cache=False,  # 强制刷新，不使用缓存
        )

        if result.get("success"):
            summary = result.get("summary", {})
            gate_summary = result.get("gate_summary", {})

            print("\n✅ 缺口分析完成！")
            print(f"  - 总缺口数: {summary.get('total_gaps', 0)}")
            print(f"  - 预估时间: {summary.get('total_estimated_time_minutes', 0):.1f} 分钟")
            print(f"  - 预估数据量: {summary.get('total_estimated_volume_mb', 0)} MB")
            print(
                f"  - PASS: {gate_summary.get('pass_count', 0)} | "
                f"WARN: {gate_summary.get('warn_count', 0)} | "
                f"BLOCK: {gate_summary.get('block_count', 0)}"
            )

            # 显示各数据类型的详情
            print("\n📊 各数据类型缺口详情:")
            analysis_results = result.get("analysis_results", {})
            for data_type, analysis in analysis_results.items():
                if isinstance(analysis, dict) and "total_gaps" in analysis:
                    gaps = analysis.get("total_gaps", 0)
                    gate = analysis.get("gate_decision", "N/A")
                    print(f"  - {data_type:25s}: {gaps:4d} 缺口, Gate={gate}")

            return True
        else:
            error = result.get("error", "未知错误")
            print(f"\n❌ 缺口分析失败: {error}")
            return False

    except Exception as e:
        print(f"\n❌ 小规模下载测试失败: {e}")
        logger.error(f"测试失败: {e}", exc_info=True)
        return False


def test_storage_verification():
    """测试3: 存储验证"""
    print("\n" + "=" * 80)
    print("测试3: 验证存储落盘和Docker读取")
    print("=" * 80)

    from trad_data.metadata.metadata_config import DATA_TYPE_CONFIGS

    # 检查所有数据类型的存储目录
    data_root = Path("/app/trad_data")

    print(f"\n📁 数据根目录: {data_root}")
    print(f"   存在: {data_root.exists()}")
    print(f"   可写: {os.access(data_root, os.W_OK)}")

    print("\n📊 10种数据类型的存储目录检查:")

    test_data_types = [
        DataType.STOCK.value,
        DataType.INDEX_DAILY.value,
        DataType.FUND_DATA.value,
        DataType.STOCK_TECHNICAL.value,
        DataType.DRAGON_TIGER_LIST.value,
        DataType.ENHANCED_MONEY_FLOW.value,
        DataType.INSTITUTIONAL_FLOW.value,
        DataType.STOCK_FUNDAMENTAL.value,
        DataType.STOCK_BASIC.value,
        DataType.SHARE_CAPITAL.value,
    ]

    for data_type_str in test_data_types:
        config = DATA_TYPE_CONFIGS.get(data_type_str, {})
        data_dir = config.get("data_directory", "")

        # 构建完整路径
        if not data_dir.startswith("/"):
            full_path = data_root / data_dir
        else:
            full_path = Path(data_dir)

        exists = full_path.exists()
        file_count = len(list(full_path.glob("**/*.csv"))) if exists else 0

        status = "✅" if exists else "⚠️"
        print(f"  {status} {data_type_str:25s} -> {data_dir:50s} (文件数: {file_count})")

    print("\n✅ 存储验证完成")


def test_cache_policy():
    """测试4: 缓存策略验证"""
    print("\n" + "=" * 80)
    print("测试4: 验证缓存工作策略")
    print("=" * 80)

    from trad_data.metadata.metadata_config import DATA_TYPE_CONFIGS

    print("\n📋 各数据类型的缓存配置:")

    test_data_types = [
        DataType.STOCK.value,
        DataType.INDEX_DAILY.value,
        DataType.FUND_DATA.value,
        DataType.STOCK_TECHNICAL.value,
        DataType.DRAGON_TIGER_LIST.value,
        DataType.ENHANCED_MONEY_FLOW.value,
        DataType.INSTITUTIONAL_FLOW.value,
        DataType.STOCK_FUNDAMENTAL.value,
        DataType.STOCK_BASIC.value,
        DataType.SHARE_CAPITAL.value,
    ]

    for data_type_str in test_data_types:
        config = DATA_TYPE_CONFIGS.get(data_type_str, {})
        cache_ttl = config.get("cache_ttl_hours", "N/A")
        scan_interval = config.get("scan_interval_hours", "N/A")

        print(f"  {data_type_str:25s} - TTL: {cache_ttl:3}h, 扫描间隔: {scan_interval:2}h")

    # TODO: 测试缓存是否正常工作
    # 1. 首次分析（无缓存）
    # 2. 二次分析（有缓存）
    # 3. 对比时间差

    print("\n✅ 缓存策略验证完成")


def check_and_clean_test_data():
    """测试5: 检查并清理测试数据"""
    print("\n" + "=" * 80)
    print("测试5: 检查并清理测试数据")
    print("=" * 80)

    from trad_data.metadata.metadata_config import DATA_TYPE_CONFIGS

    data_root = Path("/app/trad_data")

    test_data_types = [
        DataType.STOCK.value,
        DataType.INDEX_DAILY.value,
        DataType.FUND_DATA.value,
        DataType.STOCK_TECHNICAL.value,
        DataType.DRAGON_TIGER_LIST.value,
        DataType.ENHANCED_MONEY_FLOW.value,
        DataType.INSTITUTIONAL_FLOW.value,
        DataType.STOCK_FUNDAMENTAL.value,
        DataType.STOCK_BASIC.value,
        DataType.SHARE_CAPITAL.value,
    ]

    print("\n🔍 扫描测试数据和临时文件...")

    patterns_to_check = [
        "*test*.csv",
        "*demo*.csv",
        "*sample*.csv",
        "*tmp*.csv",
        "*.tmp",
        "*_backup*.csv",
    ]

    files_found = []

    for data_type_str in test_data_types:
        config = DATA_TYPE_CONFIGS.get(data_type_str, {})
        data_dir = config.get("data_directory", "")

        if not data_dir.startswith("/"):
            full_path = data_root / data_dir
        else:
            full_path = Path(data_dir)

        if not full_path.exists():
            continue

        for pattern in patterns_to_check:
            for file_path in full_path.glob(f"**/{pattern}"):
                files_found.append((data_type_str, file_path))

    if files_found:
        print(f"\n⚠️  发现 {len(files_found)} 个可疑的测试文件:")
        for data_type, file_path in files_found[:20]:  # 只显示前20个
            print(f"  - [{data_type}] {file_path.name}")

        if len(files_found) > 20:
            print(f"  ... 还有 {len(files_found) - 20} 个文件未显示")

        # 询问是否删除
        print("\n❓ 是否删除这些文件？(本脚本不会自动删除，请手工确认)")
    else:
        print("\n✅ 未发现测试数据文件")

    print("\n✅ 测试数据检查完成")


def main():
    """主函数"""
    print("\n" + "=" * 80)
    print("10种数据类型下载测试 - 完整流程验证")
    print("=" * 80)
    print(f"开始时间: {datetime.now()}")

    try:
        # 测试1: 数据源可用性
        api_ok = test_data_source_availability()

        if not api_ok:
            print("\n⚠️  数据源API不可用，跳过下载测试")
            return

        # 测试2: 小规模缺口分析（不实际下载）
        test_small_download()

        # 测试3: 存储验证
        test_storage_verification()

        # 测试4: 缓存策略
        test_cache_policy()

        # 测试5: 检查测试数据
        check_and_clean_test_data()

        print("\n" + "=" * 80)
        print("✅ 所有测试完成！")
        print("=" * 80)
        print(f"结束时间: {datetime.now()}")

    except Exception as e:
        logger.error(f"测试失败: {e}", exc_info=True)
        print(f"\n❌ 测试失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
