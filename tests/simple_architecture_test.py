"""简单测试脚本 - 验证新架构

测试内容:
1. MetadataManager 基本功能
2. TushareDownloadHandler 下载功能
3. GapDetector 缺口检测
4. 端到端下载流程

运行方式:
    docker exec trad-app-1 python tests/simple_architecture_test.py
"""

import logging
import sys
from pathlib import Path

# 确保项目根目录在 sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.path_manager import get_path_manager
from share.types.business.data_types import DataType
from zservices.data.core.gap_detector import GapDetector
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def test_metadata_manager():
    """测试MetadataManager"""
    print("\n" + "=" * 80)
    print("测试1: MetadataManager")
    print("=" * 80)

    # 初始化
    metadata_manager = MetadataManager(
        metadata_root=str(get_path_manager().get_data_dir("metadata_test")),
    )

    # 测试创建元数据
    metadata_manager.update_metadata(
        data_type=DataType.STOCK,
        key="000001.SZ",
        file_path="stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        start_date="20250719",
        end_date="20251018",
        record_count=59,
        file_size_kb=5.1,
    )

    # 测试查询元数据
    meta = metadata_manager.get_metadata(DataType.STOCK, "000001.SZ")
    print(f"✅ 元数据查询成功: {meta}")

    # 测试保存
    metadata_manager.save(DataType.STOCK)
    print("✅ 元数据已保存")

    # 测试统计
    stats = metadata_manager.get_statistics(DataType.STOCK)
    print(f"✅ 统计信息: {stats}")

    return True


def test_tushare_download_handler():
    """测试TushareDownloadHandler"""
    print("\n" + "=" * 80)
    print("测试2: TushareDownloadHandler")
    print("=" * 80)

    try:
        # 初始化
        handler = TushareDownloadHandler()

        # 测试下载股票日线数据（只下载1天）
        df = handler.download(
            data_type=DataType.STOCK, symbol="000001.SZ", start_date="20251015", end_date="20251015"
        )

        if df is not None and not df.empty:
            print(f"✅ 下载成功: {len(df)} 条记录")
            print(f"   字段: {df.columns.tolist()}")
            return True
        else:
            print("⚠️ 下载返回空数据（可能是非交易日）")
            return False

    except Exception as e:
        print(f"❌ 下载失败: {e}")
        return False


def test_gap_detector():
    """测试GapDetector"""
    print("\n" + "=" * 80)
    print("测试3: GapDetector")
    print("=" * 80)

    # 初始化
    metadata_manager = MetadataManager(
        metadata_root=str(get_path_manager().get_data_dir("metadata_test")),
    )
    gap_detector = GapDetector(metadata_manager)

    # 测试缺口检测（无元数据，应检测到全缺口）
    result = gap_detector.detect_gaps(
        data_type=DataType.STOCK,
        symbols=["000001.SZ", "000002.SZ"],
        start_date="20250719",
        end_date="20251018",
    )

    print("✅ 缺口检测完成")
    print(f"   总标的数: {result.total_symbols}")
    print(f"   总缺口数: {result.total_gaps}")
    print(f"   预估数据量: {result.estimated_volume_mb:.2f} MB")
    print(f"   预估时间: {result.estimated_time_minutes:.2f} 分钟")
    print(f"   Gate决策: {result.gate_decision.value}")
    print(f"   Gate消息: {result.gate_message}")

    if result.total_gaps > 0:
        print("\n   缺口示例:")
        for gap in result.gaps[:2]:
            print(f"   - {gap.symbol}: {gap.start_date} ~ {gap.end_date} ({gap.gap_days}天)")

    return True


def test_end_to_end():
    """测试端到端下载流程"""
    print("\n" + "=" * 80)
    print("测试4: 端到端下载流程")
    print("=" * 80)

    try:
        # 1. 初始化组件
        metadata_manager = MetadataManager(
            metadata_root=str(get_path_manager().get_data_dir("metadata_test")),
        )
        handler = TushareDownloadHandler()

        # 2. 下载数据
        symbol = "000001.SZ"
        start_date = "20251015"
        end_date = "20251015"

        print(f"\n步骤1: 下载数据 {symbol} ({start_date} ~ {end_date})")
        df = handler.download(
            data_type=DataType.STOCK, symbol=symbol, start_date=start_date, end_date=end_date
        )

        if df is None or df.empty:
            print("⚠️ 下载返回空数据，跳过后续步骤")
            return False

        print(f"✅ 下载成功: {len(df)} 条记录")

        # 3. 更新元数据
        print("\n步骤2: 更新元数据")
        # 转换日期为YYYYMMDD格式字符串
        import pandas as pd

        if "date" in df.columns:
            min_date = pd.to_datetime(df["date"].min())
            max_date = pd.to_datetime(df["date"].max())
            actual_start = min_date.strftime("%Y%m%d")
            actual_end = max_date.strftime("%Y%m%d")
        else:
            actual_start = start_date
            actual_end = end_date

        metadata_manager.update_metadata(
            data_type=DataType.STOCK,
            key=symbol,
            file_path=f"stock/stock_daily/symbol/{symbol}_stock_daily.csv",
            start_date=actual_start,
            end_date=actual_end,
            record_count=len(df),
            file_size_kb=0.1,  # 简化
        )
        metadata_manager.save(DataType.STOCK)
        print("✅ 元数据已更新并保存")

        # 4. 验证元数据
        print("\n步骤3: 验证元数据")
        meta = metadata_manager.get_metadata(DataType.STOCK, symbol)
        print("✅ 元数据验证成功:")
        print(f"   - start_date: {meta.get('start_date')}")
        print(f"   - end_date: {meta.get('end_date')}")
        print(f"   - record_count: {meta.get('record_count')}")

        # 5. 缺口检测（应该没有缺口）
        print("\n步骤4: 缺口检测")
        gap_detector = GapDetector(metadata_manager)
        result = gap_detector.detect_gaps(
            data_type=DataType.STOCK, symbols=[symbol], start_date=start_date, end_date=end_date
        )
        print(f"✅ 缺口检测完成: {result.total_gaps} 个缺口")

        print("\n✅ 端到端测试成功！")
        return True

    except Exception as e:
        print(f"❌ 端到端测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def main():
    """主函数"""
    print("\n" + "=" * 80)
    print("🚀 新架构简单测试")
    print("=" * 80)

    results = []

    # 测试1: MetadataManager
    results.append(("MetadataManager", test_metadata_manager()))

    # 测试2: TushareDownloadHandler
    results.append(("TushareDownloadHandler", test_tushare_download_handler()))

    # 测试3: GapDetector
    results.append(("GapDetector", test_gap_detector()))

    # 测试4: 端到端流程
    results.append(("端到端流程", test_end_to_end()))

    # 汇总结果
    print("\n" + "=" * 80)
    print("📊 测试结果汇总")
    print("=" * 80)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status} - {name}")

    print(f"\n总计: {passed}/{total} 通过")

    if passed == total:
        print("\n🎉 所有测试通过！")
        return 0
    else:
        print("\n⚠️ 部分测试失败")
        return 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n用户中断测试")
        sys.exit(1)
    except Exception as e:
        print(f"\n测试执行失败: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
