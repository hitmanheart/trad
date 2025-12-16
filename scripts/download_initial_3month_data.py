#!/usr/bin/env python3
"""下载初始3个月数据 - 建立元数据基础

此脚本用于首次下载真实数据，以便：
1. 建立元数据索引（symbol_index）
2. 验证数据量估算参数
3. 验证缺口分析逻辑
4. 支持后续的增量更新

日期范围：2025-07-19 到 2025-10-19 (3个月)

使用方法:
    python scripts/download_initial_3month_data.py
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

# 确保项目根目录在 sys.path 中
sys.path.insert(0, str(Path(__file__).parent.parent))

from share.types import DataType
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.data.unified_symbol_service import get_unified_symbol_service
from zservices.data.download_facade import DataDownloadFacade
from zservices.data.unified_download_service import UnifiedDataDownloadService
from zinfra.base.audit import generate_trace_id, audit_logger

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ========== 10种数据类型配置 ==========
DATA_TYPES_CONFIG = [
    # 核心数据（3种）
    {"data_type": DataType.STOCK, "name": "股票日线数据", "priority": 1},
    {"data_type": DataType.INDEX_DAILY, "name": "指数日线数据", "priority": 1},
    {"data_type": DataType.FUND_DATA, "name": "资金数据", "priority": 1},

    # 增强数据（4种）
    {"data_type": DataType.STOCK_TECHNICAL, "name": "技术指标数据", "priority": 2},
    {"data_type": DataType.DRAGON_TIGER_LIST, "name": "龙虎榜数据", "priority": 2},
    {"data_type": DataType.ENHANCED_MONEY_FLOW, "name": "增强资金流数据", "priority": 2},
    {"data_type": DataType.INSTITUTIONAL_FLOW, "name": "机构资金流数据", "priority": 2},

    # 基本面数据（3种）
    {"data_type": DataType.STOCK_FUNDAMENTAL, "name": "基本面指标数据", "priority": 3},
    {"data_type": DataType.STOCK_BASIC, "name": "股票基本信息", "priority": 3},
    {"data_type": DataType.SHARE_CAPITAL, "name": "股本结构数据", "priority": 3},
]


def get_target_symbols():
    """获取目标股票和指数列表

    Returns:
        tuple: (stock_symbols, index_symbols)
    """
    logger.info("=" * 80)
    logger.info("步骤1: 获取股票和指数列表")
    logger.info("=" * 80)

    try:
        # 获取股票列表
        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager()
        if not spm.is_initialized:
            spm.initialize()

        stock_pool = spm.get_stock_pool(lightweight=True)
        stock_symbols = stock_pool["symbol"].tolist() if not stock_pool.empty else []
        logger.info(f"✅ 获取股票列表成功: {len(stock_symbols)} 只")

        # 获取指数列表
        symbol_service = get_unified_symbol_service()
        index_result = symbol_service.get_index_symbols()
        index_symbols = index_result.symbols if index_result and index_result.symbols else []
        logger.info(f"✅ 获取指数列表成功: {len(index_symbols)} 个")

        return stock_symbols, index_symbols

    except Exception as e:
        logger.error(f"❌ 获取标的列表失败: {e}", exc_info=True)
        return [], []


def download_data_by_type(
    service: UnifiedDataDownloadService,
    data_type: DataType,
    symbols: list[str],
    start_date: str,
    end_date: str,
    trace_id: str,
) -> dict:
    """下载指定类型的数据

    Args:
        service: 下载服务实例
        data_type: 数据类型
        symbols: 标的列表
        start_date: 开始日期
        end_date: 结束日期
        trace_id: 追踪ID

    Returns:
        dict: 下载结果
    """
    logger.info(f"\n{'='*60}")
    logger.info(f"开始下载: {data_type.value}")
    logger.info(f"标的数量: {len(symbols)}")
    logger.info(f"日期范围: {start_date} 至 {end_date}")
    logger.info(f"{'='*60}")

    try:
        # 记录审计日志
        audit_logger.log(
            stage="initial_data_download",
            event=f"download_started_{data_type.value}",
            data={
                "data_type": data_type.value,
                "symbols_count": len(symbols),
                "date_range": f"{start_date} ~ {end_date}",
            },
            trace_id=trace_id,
        )

        # 执行下载
        download_start = datetime.now()
        result = service.download_data(
            data_type=data_type,
            symbols=symbols,
            date_range=(start_date, end_date),
        )
        download_duration = (datetime.now() - download_start).total_seconds()

        # 记录结果
        logger.info(f"\n下载完成:")
        logger.info(f"  状态: {result.status}")
        logger.info(f"  总标的数: {result.total_symbols}")
        logger.info(f"  成功标的数: {result.completed_symbols}")
        logger.info(f"  失败标的数: {len(result.failed_symbols)}")
        logger.info(f"  耗时: {download_duration:.1f} 秒")

        if result.failed_symbols:
            logger.warning(f"  失败标的: {result.failed_symbols[:10]}...")

        # 记录审计日志
        audit_logger.log(
            stage="initial_data_download",
            event=f"download_completed_{data_type.value}",
            data={
                "status": result.status,
                "total_symbols": result.total_symbols,
                "completed_symbols": result.completed_symbols,
                "failed_count": len(result.failed_symbols),
                "duration_seconds": download_duration,
            },
            trace_id=trace_id,
        )

        return {
            "success": result.status == "completed",
            "data_type": data_type.value,
            "total": result.total_symbols,
            "completed": result.completed_symbols,
            "failed": len(result.failed_symbols),
            "duration": download_duration,
        }

    except Exception as e:
        logger.error(f"❌ 下载失败: {e}", exc_info=True)

        # 记录审计日志
        audit_logger.log(
            stage="initial_data_download",
            event=f"download_failed_{data_type.value}",
            data={"error": str(e)},
            trace_id=trace_id,
            level="ERROR",
        )

        return {
            "success": False,
            "data_type": data_type.value,
            "error": str(e),
        }


def main():
    """主函数"""
    logger.info("\n\n" + "=" * 80)
    logger.info("开始下载初始3个月数据 (2025-07-19 至 2025-10-19)")
    logger.info("=" * 80 + "\n")

    # 生成追踪ID
    trace_id = generate_trace_id()
    logger.info(f"追踪ID: {trace_id}\n")

    # 记录任务开始
    script_start = datetime.now()
    audit_logger.log(
        stage="initial_data_download",
        event="script_started",
        data={
            "start_date": "2025-07-19",
            "end_date": "2025-10-19",
            "data_types_count": len(DATA_TYPES_CONFIG),
        },
        trace_id=trace_id,
    )

    # 步骤1: 获取标的列表
    stock_symbols, index_symbols = get_target_symbols()

    if not stock_symbols and not index_symbols:
        logger.error("❌ 无法获取标的列表，退出")
        return 1

    # 步骤2: 初始化下载服务
    logger.info("\n" + "=" * 80)
    logger.info("步骤2: 初始化下载服务")
    logger.info("=" * 80)

    service = UnifiedDataDownloadService(
        enable_task_management=True,
        enable_progress_tracking=True,
    )
    logger.info("✅ 下载服务初始化完成\n")

    # 步骤3: 按优先级下载10种数据类型
    logger.info("=" * 80)
    logger.info("步骤3: 开始下载10种数据类型")
    logger.info("=" * 80)

    results = []

    # 按优先级排序
    sorted_configs = sorted(DATA_TYPES_CONFIG, key=lambda x: x["priority"])

    for config in sorted_configs:
        data_type = config["data_type"]
        name = config["name"]

        # 根据数据类型选择标的列表
        if data_type == DataType.INDEX_DAILY:
            symbols = index_symbols
        else:
            symbols = stock_symbols

        if not symbols:
            logger.warning(f"⚠️ {name}: 无标的列表，跳过")
            continue

        # 执行下载
        result = download_data_by_type(
            service=service,
            data_type=data_type,
            symbols=symbols,
            start_date="2025-07-19",
            end_date="2025-10-19",
            trace_id=trace_id,
        )

        results.append(result)

    # 步骤4: 汇总结果
    logger.info("\n\n" + "=" * 80)
    logger.info("步骤4: 下载结果汇总")
    logger.info("=" * 80)

    total_duration = (datetime.now() - script_start).total_seconds()
    success_count = sum(1 for r in results if r.get("success", False))
    failed_count = len(results) - success_count

    logger.info(f"\n总览:")
    logger.info(f"  总耗时: {total_duration / 60:.1f} 分钟")
    logger.info(f"  成功类型: {success_count}/{len(results)}")
    logger.info(f"  失败类型: {failed_count}/{len(results)}")

    logger.info(f"\n详细结果:")
    for result in results:
        if result.get("success"):
            logger.info(
                f"  ✅ {result['data_type']}: "
                f"{result['completed']}/{result['total']} 标的成功, "
                f"耗时 {result['duration']:.1f}秒"
            )
        else:
            logger.info(
                f"  ❌ {result['data_type']}: "
                f"{result.get('error', '未知错误')}"
            )

    # 记录审计日志
    audit_logger.log(
        stage="initial_data_download",
        event="script_completed",
        data={
            "total_duration_minutes": total_duration / 60,
            "success_count": success_count,
            "failed_count": failed_count,
            "results": results,
        },
        trace_id=trace_id,
    )

    logger.info("\n" + "=" * 80)
    logger.info("初始数据下载完成！")
    logger.info("=" * 80 + "\n")

    return 0 if failed_count == 0 else 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        logger.warning("\n用户中断下载")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\n脚本执行失败: {e}", exc_info=True)
        sys.exit(1)
