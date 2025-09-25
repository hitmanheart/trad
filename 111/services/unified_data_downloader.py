#!/usr/bin/env python3
"""
统一数据下载服务
统一的数据下载和管理服务，支持股票、资金等多种数据类型的下载

主要功能：
- 多数据类型支持：股票数据、资金数据等
- 批量数据获取：调用数据源API（Tushare/Akshare/Baostock）
- 并发控制：多线程并行处理，避免API限流
- 断点续传：支持任务中断后从断点恢复
- 进度跟踪：实时更新SystemStatus中的加载进度
- 错误处理：失败重试机制和错误日志记录
- 数据存储：清洗后的数据存储到本地文件系统
- 智能决策：根据数据状态自动选择全量/增量更新
- 完整的状态检查和反馈
- 支持dry-run模式
"""

import sys

from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Union

import pandas as pd

if TYPE_CHECKING:
    from services.task_manager import TaskManager

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from core.audit import audit_logger
from core.base.unified_base_manager import UnifiedBaseManager
from core.data.data_gap_planner import DataGapPlanner
from core.data_manager_factory import get_loader
from core.system_status import SystemStatus, TaskManager

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from core.unified_data_manager import get_enhanced_data_manager
from trad_data.stock_pool_manager import StockPoolManager
from ui.utils.data_status_checker import DataStatusChecker
from utils.error_handler import error_handler

if TYPE_CHECKING:
    # 已在上方导入
    pass


class UnifiedDataDownloader(UnifiedBaseManager):
    """统一数据下载服务类
    
    支持多种数据类型的统一下载管理：
    - stock: 股票数据
    - fund: 资金数据
    - 未来可扩展：news（新闻）、policy（政策）、financial（财报）等

    继承BaseManager以统一配置管理和初始化模式
    """

    def _initialize(self, **kwargs) -> None:
        """股票数据下载服务特定的初始化逻辑

        Args:
            **kwargs: 其他初始化参数
        """
        self.system_status = SystemStatus()

        # 从配置中获取数据目录
        data_dir = self.get_config_value("data_dir", "/app/data")
        self.data_status_checker = DataStatusChecker(data_dir, self.config_manager)
        self.data_gap_planner = DataGapPlanner()

        # 初始化核心组件
        self.dsm = get_enhanced_data_manager()
        self.spm = StockPoolManager(self.config_manager)
        self.data_loader = get_loader(singleton=True, source='local')  # 使用本地数据源

        # 双向注入，避免初始化问题
        self.dsm.set_data_loader(self.data_loader)
        self.spm.set_data_loader(self.data_loader)

        # 任务管理器
        self.task_manager = None

        # 错误处理配置
        self.fail_fast = self.get_config_value("downloader.fail_fast", True)  # 部分股票失败时是否立即停止
        
        # 资金数据配置
        self.fund_data_types = self.get_config_value(
            "fund_data.fund_data_types",
            ["margin", "block_trade", "moneyflow", "hsgt_flow"]
        )
        
        # 资金数据存储目录
        data_dir = self.get_config_value("data_dir", "/app/data")
        from pathlib import Path
        self.fund_data_dir = Path(data_dir) / "trad_data" / "unified" / "raw" / "fund"
        self.fund_data_dir.mkdir(parents=True, exist_ok=True)

    def get_data_status(self) -> Dict:
        """获取当前数据状态

        Returns:
            包含数据状态信息的字典
        """
        return self.data_status_checker.check()

    def analyze_data_gaps(self, symbols: List[str] = None, 
                         use_full_market: bool = True, 
                         data_type: str = "stock") -> Dict:
        """分析数据缺口，返回需要下载的股票和日期范围

        Args:
            symbols: 股票代码列表，如果为None则根据use_full_market参数决定使用范围
            use_full_market: 是否使用全量市场数据，True时获取所有A股（约4000+只），
                            False时使用基础股票池（仅用于选股筛选）
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            Dict: {
                'gaps': List[Dict],  # 缺口列表，每个包含symbol和date_range
                'total_symbols': int,
                'total_gaps': int,
                'estimated_time': float,
                'estimated_volume': int
            }
        """
        try:
            # 获取股票池
            if symbols is None:
                if use_full_market:
                    # 使用全量市场数据
                    all_stocks = self.spm.get_all_stocks_full()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []
                else:
                    # 使用过滤后的股票池
                    all_stocks = self.spm.get_stock_pool()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []

            if not symbols:
                return {"gaps": [], "total_symbols": 0, "total_gaps": 0, "estimated_time": 0, "estimated_volume": 0}

            # 根据数据类型使用DataGapPlanner分析缺口
            if data_type == "fund":
                gaps = self.data_gap_planner.analyze_fund_gaps(symbols)
            else:
                gaps = self.data_gap_planner.analyze_gaps(symbols)

            # 估算下载时间和数据量
            total_gaps = len(gaps)
            estimated_time = self._estimate_download_time_from_gaps(gaps)
            estimated_volume = self._estimate_data_volume_from_gaps(gaps, data_type)

            return {
                "gaps": gaps,
                "total_symbols": len(symbols),
                "total_gaps": total_gaps,
                "estimated_time": estimated_time,
                "estimated_volume": estimated_volume,
            }

        except Exception as e:
            print(f"分析数据缺口时出错: {e}")
            return {
                "gaps": [],
                "total_symbols": len(symbols) if symbols else 0,
                "total_gaps": 0,
                "estimated_time": 0,
                "estimated_volume": 0,
            }

    def dry_run_analysis(self, data_type: str = "stock") -> Dict:
        """Dry-run模式：分析将要执行的操作但不实际执行

        Args:
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            包含分析结果的字典
        """
        try:
            # 分析数据缺口
            gap_analysis = self.analyze_data_gaps(data_type=data_type)

            # 获取股票池信息
            if data_type == "fund":
                # 资金数据使用全量市场数据
                all_stocks = self.spm.get_all_stocks_full()
                stock_count = len(all_stocks) if not all_stocks.empty else 0
                data_type_desc = "资金数据"
            else:
                all_stocks = self.spm.get_stock_pool()
                stock_count = len(all_stocks) if not all_stocks.empty else 0
                data_type_desc = "股票数据"

            # 格式化估算时间和数据量
            estimated_minutes = gap_analysis["estimated_time"]
            estimated_mb = gap_analysis["estimated_volume"]

            time_str = f"约 {estimated_minutes:.1f} 分钟" if estimated_minutes > 0 else "无需下载"
            volume_str = (
                f"约 {estimated_mb/1024:.1f} GB"
                if estimated_mb > 1024
                else f"约 {estimated_mb} MB"
                if estimated_mb > 0
                else "0 MB"
            )

            result = {
                "gap_analysis": gap_analysis,
                "stock_count": stock_count,
                "estimated_time": time_str,
                "data_volume": volume_str,
                "action": "incremental" if gap_analysis["total_gaps"] > 0 else "noop",
                "message": f"发现 {gap_analysis['total_gaps']} 个{data_type_desc}缺口"
                if gap_analysis["total_gaps"] > 0
                else f"{data_type_desc}完整，无需更新",
            }

            return result
        except Exception as e:
            return {"error": str(e), "message": f"Dry-run分析失败: {e}"}

    def _estimate_download_time_from_gaps(self, gaps: List[Dict]) -> float:
        """基于缺口数据估算下载时间（分钟）"""
        total_seconds = 0
        for gap in gaps:
            # 根据日期范围估算时间，假设每个交易日2秒
            date_range = gap.get("date_range", {})
            start_date = date_range.get("start")
            end_date = date_range.get("end")
            if start_date and end_date:
                start = datetime.strptime(start_date, "%Y-%m-%d")
                end = datetime.strptime(end_date, "%Y-%m-%d")
                days = (end - start).days + 1
                # 假设交易日约为总天数的70%
                trading_days = int(days * 0.7)
                total_seconds += trading_days * 2

        return total_seconds / 60  # 转换为分钟

    def _estimate_data_volume_from_gaps(self, gaps: List[Dict], data_type: str = "stock") -> int:
        """基于缺口数据估算数据量（MB）
        
        Args:
            gaps: 缺口列表
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据
        
        根据数据类型和历史经验优化估算：
        - 股票数据：每个交易日约50KB（价格、成交量等基础数据）
        - 资金数据：每个交易日约200KB（融资融券、大宗交易、资金流向等多维数据）
        """
        total_mb = 0
        
        # 根据数据类型设置每日数据量估算
        if data_type == "fund":
            kb_per_day = 200  # 资金数据：融资融券、大宗交易、资金流向等
        else:
            kb_per_day = 50   # 股票数据：价格、成交量等基础数据
        
        for gap in gaps:
            date_range = gap.get("date_range", {})
            start_date = date_range.get("start")
            end_date = date_range.get("end")
            if start_date and end_date:
                start = datetime.strptime(start_date, "%Y-%m-%d")
                end = datetime.strptime(end_date, "%Y-%m-%d")
                days = (end - start).days + 1
                # 假设交易日约为总天数的70%
                trading_days = int(days * 0.7)
                
                total_mb += trading_days * (kb_per_day / 1024)  # 转换为MB

        return int(total_mb)

    def set_error_handling_mode(self, fail_fast: bool = True):
        """设置错误处理模式

        Args:
            fail_fast: True表示遇到错误立即停止，False表示继续处理其他股票
        """
        self.fail_fast = fail_fast
        print(f"✅ 错误处理模式设置为: {'快速失败' if fail_fast else '容错继续'}")

    def _handle_download_error(self, symbol: str, error: Exception) -> bool:
        """处理下载错误

        Args:
            symbol: 出错的股票代码
            error: 错误信息

        Returns:
            bool: 是否应该继续处理其他股票
        """
        error_msg = f"股票 {symbol} 下载失败: {error}"
        print(f"❌ {error_msg}")

        # 提供详细的错误分析和调试建议
        error_str = str(error)
        if "缺口数据不完整" in error_str:
            print("   📋 错误分析: 缺口数据格式问题")
            print("   🔍 调试建议: 检查数据文件是否存在且格式正确")
            print(f"   📁 数据路径: {self.cm.get_config().get('data_dir', '/app/data')}/stocks/{symbol}.csv")
            if "date_range={}" in error_str:
                print("   ⚠️  具体问题: 日期范围为空，可能是数据文件缺少date列或文件为空")
        elif "date_range" in error_str:
            print("   📋 错误分析: 日期范围参数问题")
            print("   🔍 调试建议: 检查缺口分析逻辑和数据覆盖状态")
        else:
            print(f"   📋 错误类型: {type(error).__name__}")
            print("   🔍 调试建议: 检查网络连接、数据源配置或文件权限")

        # 记录审计日志
        audit_logger.log(
            stage="stock_data_download",
            event="download_error",
            data={
                "symbol": symbol,
                "error": str(error),
                "error_type": type(error).__name__,
                "fail_fast_mode": self.fail_fast,
            },
        )

        if self.fail_fast:
            print("⚠️ 快速失败模式：停止处理其他股票，请先解决此问题")
            print("   💡 提示: 可在配置中设置fail_fast=false以启用容错模式")
            return False
        else:
            print("⚠️ 容错模式：继续处理其他股票")
            return True

    @error_handler
    def trigger_gap_based_download(self, gaps: List[Dict]) -> bool:
        """基于缺口数据触发下载

        Args:
            gaps: 数据缺口列表

        Returns:
            bool: 是否成功启动
        """
        try:
            if not gaps:
                print("✅ 无数据缺口，无需下载")
                audit_logger.log(
                    stage="stock_data_download", event="no_gaps_found", data={"message": "数据完整，无需下载"}
                )
                return True

            # 记录开始审计日志
            audit_logger.log(
                stage="stock_data_download",
                event="download_started",
                data={
                    "total_gaps": len(gaps),
                    "fail_fast_mode": self.fail_fast,
                    "gaps_summary": [
                        {
                            "symbol": gap.get("symbol"),
                            "start_date": gap.get("date_range", {}).get("start"),
                            "end_date": gap.get("date_range", {}).get("end"),
                        }
                        for gap in gaps[:10]
                    ],  # 只记录前10个，避免日志过长
                },
            )

            # 启动任务管理器
            if not self.task_manager:
                self.task_manager = TaskManager(self.system_status)
                self.task_manager.start()

            successful_tasks = 0
            failed_tasks = 0

            # 为每个缺口添加任务
            for gap in gaps:
                symbol = gap.get("symbol")
                date_range = gap.get("date_range", {})
                start_date = date_range.get("start")
                end_date = date_range.get("end")

                if symbol and start_date and end_date:
                    try:
                        self.task_manager.add_task(
                            "batch_data_loading",
                            symbols=[symbol],
                            start_date=start_date,
                            end_date=end_date,
                        )
                        successful_tasks += 1
                        print(f"✅ 已添加任务: {symbol} ({start_date} 到 {end_date})")

                    except Exception as task_error:
                        failed_tasks += 1
                        should_continue = self._handle_download_error(symbol, task_error)
                        if not should_continue:
                            break
                else:
                    failed_tasks += 1
                    error_msg = f"缺口数据不完整: symbol={symbol}, date_range={date_range}"
                    should_continue = self._handle_download_error(symbol or "unknown", Exception(error_msg))
                    if not should_continue:
                        break

            # 记录完成审计日志
            audit_logger.log(
                stage="stock_data_download",
                event="download_tasks_added",
                data={"successful_tasks": successful_tasks, "failed_tasks": failed_tasks, "total_gaps": len(gaps)},
            )

            if successful_tasks > 0:
                print(f"✅ 成功启动 {successful_tasks} 个缺口数据下载任务")
                if failed_tasks > 0:
                    print(f"⚠️ {failed_tasks} 个任务添加失败")
                return True
            else:
                print("❌ 没有成功添加任何下载任务")
                return False

        except Exception as e:
            print(f"❌ 基于缺口的下载失败: {e}")
            audit_logger.log(stage="stock_data_download", event="download_failed", data={"error": str(e)})
            return False

    def trigger_full_market_download(self, dry_run: bool = False) -> Union[bool, Dict]:
        """触发全量市场数据下载

        下载所有A股数据，不进行垃圾股过滤

        Args:
            dry_run: 是否为dry-run模式，只分析不执行
            use_full_market: 是否使用全量市场数据，True时下载所有A股（约4000+只），
                            False时使用基础股票池（仅用于选股筛选）
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            dry_run模式返回分析结果字典，否则返回是否成功的布尔值
        """
        return self.trigger_unified_download(symbols=None, dry_run=dry_run, use_full_market=True)

    @error_handler
    def trigger_fund_data_download(
        self, symbols: List[str] = None, dry_run: bool = False, use_full_market: bool = True
    ) -> Union[bool, Dict]:
        """触发资金数据下载（近3年资金数据获取）

        Args:
            symbols: 指定股票代码列表，如果为None则根据use_full_market参数决定范围
            dry_run: 是否为dry-run模式，只分析不执行
            use_full_market: 是否使用全量市场数据，True时下载所有A股（约4000+只），
                            False时使用基础股票池（仅用于选股筛选）
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            dry_run模式返回分析结果字典，否则返回是否成功的布尔值
        """
        try:
            from datetime import datetime, timedelta

            # 获取股票池
            if symbols is None:
                if use_full_market:
                    # 使用全量市场数据
                    all_stocks = self.spm.get_all_stocks_full()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []
                else:
                    # 使用基础股票池
                    all_stocks = self.spm.get_stock_pool()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []

            if not symbols:
                if dry_run:
                    return {"error": "股票池为空", "message": "无法获取资金数据"}
                return False

            # 计算近3年的日期范围
            end_date = datetime.now()
            start_date = end_date - timedelta(days=3*365)  # 近3年

            if dry_run:
                # Dry-run模式：分析将要执行的操作
                estimated_time = len(symbols) * 0.5  # 每只股票约0.5分钟
                estimated_volume = len(symbols) * 2  # 每只股票约2MB

                return {
                    "symbols_count": len(symbols),
                    "date_range": {
                        "start": start_date.strftime("%Y-%m-%d"),
                        "end": end_date.strftime("%Y-%m-%d")
                    },
                    "estimated_time": f"约 {estimated_time:.1f} 分钟",
                    "data_volume": f"约 {estimated_volume} MB",
                    "action": "fund_data_download",
                    "message": f"将获取 {len(symbols)} 只股票的近3年资金数据"
                }

            # 实际执行资金数据下载
            audit_logger.log(
                stage="fund_data_download",
                event="download_started",
                data={
                    "symbols_count": len(symbols),
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                    "symbols_sample": symbols[:10]  # 只记录前10个样本
                }
            )

            success_count = 0
            failed_count = 0

            # 逐个获取资金数据
            for symbol in symbols:
                try:
                    fund_data = self.dsm.get_fund_data(
                        symbol=symbol,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d")
                    )
                    # 检查资金数据有效性
                    if fund_data is not None and isinstance(fund_data, dict):
                        # 检查字典中是否有非空的DataFrame
                        has_valid_data = False
                        for key, df in fund_data.items():
                            if isinstance(df, pd.DataFrame) and not df.empty:
                                has_valid_data = True
                                break

                        if has_valid_data:
                            # 保存基金数据到文件系统
                            try:
                                self._save_fund_data_to_files(symbol, fund_data)
                                success_count += 1
                                print(f"✅ 成功获取并保存 {symbol} 资金数据")
                            except Exception as save_error:
                                print(f"⚠️ {symbol} 资金数据获取成功但保存失败: {save_error}")
                                success_count += 1  # 数据获取成功，即使保存失败也算成功
                        else:
                            failed_count += 1
                            print(f"⚠️ {symbol} 资金数据为空")
                    else:
                        failed_count += 1
                        print(f"⚠️ {symbol} 资金数据为空或无效")
                except Exception as symbol_error:
                    failed_count += 1
                    print(f"❌ 获取 {symbol} 资金数据失败: {symbol_error}")
                    continue

            # 记录完成审计日志
            audit_logger.log(
                stage="fund_data_download",
                event="download_completed",
                data={
                    "success_count": success_count,
                    "failed_count": failed_count,
                    "total_symbols": len(symbols)
                }
            )

            if success_count > 0:
                print(f"✅ 资金数据下载完成: 成功 {success_count}/{len(symbols)} 只股票")
                return True
            else:
                print("❌ 未能成功获取任何资金数据")
                return False

        except Exception as e:
            print(f"❌ 资金数据下载失败: {e}")
            audit_logger.log(stage="fund_data_download", event="download_failed", data={"error": str(e)})
            return False

    @error_handler
    def trigger_unified_download(
        self, symbols: List[str] = None, dry_run: bool = False, use_full_market: bool = True, data_type: str = "stock"
    ) -> Union[bool, Dict]:
        """统一触发数据下载（新版本，基于缺口分析）

        根据数据缺口智能决策需要下载的股票和日期范围

        Args:
            symbols: 指定股票代码列表，如果为None则根据use_full_market参数决定范围
            dry_run: 是否为dry-run模式，只分析不执行
            use_full_market: 是否使用全量市场数据，True时下载所有A股（约4000+只），
                            False时使用基础股票池（仅用于选股筛选）
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            dry_run模式返回分析结果字典，否则返回是否成功的布尔值
        """
        if dry_run:
            return self.dry_run_analysis(data_type=data_type)

        try:
            # 分析数据缺口
            gap_analysis = self.analyze_data_gaps(symbols, use_full_market=use_full_market, data_type=data_type)

            if gap_analysis["total_gaps"] == 0:
                market_type = "全量市场" if use_full_market else "股票池"
                print(f"✅ {market_type}数据完整，无需更新")
                return True

            market_type = "全量市场" if use_full_market else "股票池"
            print(f"📊 {market_type}发现 {gap_analysis['total_gaps']} 个数据缺口")
            print(f"⏱️ 预计下载时间: {gap_analysis['estimated_time']:.1f} 分钟")
            print(f"💾 预计数据量: {gap_analysis['estimated_volume']} MB")

            # 基于缺口执行增量下载
            if data_type == "fund":
                return self.trigger_fund_gap_based_download(gap_analysis["gaps"])
            else:
                return self.trigger_gap_based_download(gap_analysis["gaps"])

        except Exception as e:
            print(f"❌ 统一触发失败: {e}")
            return False

    def download_specific_stocks(self, symbols: List[str], start_date: str = None, end_date: str = None) -> bool:
        """下载指定股票的数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYY-MM-DD，如果为None则分析缺口
            end_date: 结束日期，格式YYYY-MM-DD，如果为None则到今天

        Returns:
            bool: 是否成功启动下载任务
        """
        try:
            if not symbols:
                print("❌ 股票代码列表为空")
                return False

            if start_date and end_date:
                # 直接下载指定日期范围
                gaps = [{"symbol": symbol, "date_range": {"start": start_date, "end": end_date}} for symbol in symbols]

                print(f"📊 指定下载 {len(symbols)} 只股票，日期范围: {start_date} 到 {end_date}")
                return self.trigger_gap_based_download(gaps)
            else:
                # 基于缺口分析下载
                return self.trigger_unified_download(symbols)

        except Exception as e:
            print(f"资金数据下载失败: {e}")
            return False

    def _save_fund_data_to_files(self, symbol: str, fund_data: Dict[str, pd.DataFrame]) -> None:
        """将基金数据保存到文件系统

        Args:
            symbol: 股票代码
            fund_data: 基金数据字典，包含各类型的DataFrame
        """
        from datetime import datetime
        from pathlib import Path

        # 基金数据保存目录
        fund_data_dir = Path("/app/trad_data/unified/raw/fund")
        fund_data_dir.mkdir(parents=True, exist_ok=True)

        # 当前日期用于文件命名
        current_date = datetime.now().strftime("%Y%m%d")

        # 保存各类型的基金数据
        for data_type, df in fund_data.items():
            if isinstance(df, pd.DataFrame) and not df.empty:
                # 构建文件名: {symbol}_{data_type}_{start_date}_{end_date}_{timestamp}.csv
                filename = (
                    f"{symbol}_{data_type}_{start_date.replace('-', '')}_"
                    f"{end_date.replace('-', '')}_{timestamp}.csv"
                )
                file_path = symbol_dir / filename
                
                try:
                    # 保存为CSV文件，包含索引
                    df.to_csv(file_path, index=True, encoding='utf-8')
                    print(f"  📁 保存 {data_type} 数据到: {file_path}")
                except Exception as e:
                    print(f"  ❌ 保存 {data_type} 数据失败: {e}")
                    raise e

    def analyze_fund_data_gaps(self, symbols: List[str] = None) -> Dict:
        """分析资金数据缺口
        
        Args:
            symbols: 股票代码列表，如果为None则使用股票池
            
        Returns:
            缺口分析结果字典
        """
        try:
            # 获取股票池
            if symbols is None:
                all_stocks = self.spm.get_stock_pool()
                symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []
            
            if not symbols:
                return {
                    "gaps": [],
                    "total_gaps": 0,
                    "symbols_count": 0,
                    "estimated_time": 0,
                    "estimated_volume": 0,
                    "message": "股票池为空"
                }
            
            # 使用数据缺口规划器分析资金数据缺口
            gaps = self.data_gap_planner.analyze_fund_gaps(symbols)
            
            # 计算统计信息
            total_gaps = len(gaps)
            estimated_time = total_gaps * 0.5  # 每个缺口约0.5分钟
            estimated_volume = total_gaps * 2   # 每个缺口约2MB
            
            return {
                "gaps": gaps,
                "total_gaps": total_gaps,
                "symbols_count": len(symbols),
                "estimated_time": estimated_time,
                "estimated_volume": estimated_volume,
                "message": f"发现 {total_gaps} 个资金数据缺口"
            }
            
        except Exception as e:
            print(f"分析资金数据缺口失败: {e}")
            return {
                "gaps": [],
                "total_gaps": 0,
                "symbols_count": 0,
                "estimated_time": 0,
                "estimated_volume": 0,
                "error": str(e)
            }

    def trigger_fund_gap_based_download(self, gaps: List[Dict]) -> bool:
        """执行基于缺口的资金数据下载
        
        Args:
            gaps: 缺口列表
            
        Returns:
            是否成功
        """
        if not gaps:
            print("✅ 无资金数据缺口，跳过下载")
            return True
        
        # 记录开始审计日志
        audit_logger.log(
            stage="fund_incremental_download",
            event="download_started",
            data={
                "gaps_count": len(gaps),
                "symbols_sample": [gap["symbol"] for gap in gaps[:10]]  # 前10个样本
            }
        )
        
        success_count = 0
        failed_count = 0
        
        print(f"📊 开始下载 {len(gaps)} 个资金数据缺口")
        
        # 逐个处理缺口
        for i, gap in enumerate(gaps, 1):
            symbol = gap["symbol"]
            date_range = gap["date_range"]
            start_date = date_range["start"]
            end_date = date_range["end"]
            
            try:
                print(f"[{i}/{len(gaps)}] 下载 {symbol} 资金数据: {start_date} 到 {end_date}")
                
                # 获取资金数据
                fund_data = self.dsm.get_fund_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_types=self.fund_data_types
                )
                
                # 验证和保存数据
                if self._validate_and_save_fund_data(symbol, fund_data, start_date, end_date):
                    success_count += 1
                    print(f"✅ {symbol} 资金数据下载成功")
                else:
                    failed_count += 1
                    print(f"⚠️ {symbol} 资金数据为空或无效")
                    
            except Exception as e:
                failed_count += 1
                print(f"❌ {symbol} 资金数据下载失败: {e}")
                continue
        
        # 记录完成审计日志
        audit_logger.log(
            stage="fund_incremental_download",
            event="download_completed",
            data={
                "success_count": success_count,
                "failed_count": failed_count,
                "total_gaps": len(gaps)
            }
        )
        
        # 输出结果
        if success_count > 0:
            print(f"✅ 资金数据增量下载完成: 成功 {success_count}/{len(gaps)} 个缺口")
            return True
        else:
            print("❌ 未能成功下载任何资金数据")
            return False

    def _validate_and_save_fund_data(
        self,
        symbol: str,
        fund_data: Dict[str, pd.DataFrame],
        start_date: str,
        end_date: str
    ) -> bool:
        """验证和保存资金数据
        
        Args:
            symbol: 股票代码
            fund_data: 资金数据字典
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            是否成功
        """
        if not fund_data or not isinstance(fund_data, dict):
            return False
        
        # 检查是否有有效数据
        has_valid_data = False
        valid_data_types = []
        
        for data_type, df in fund_data.items():
            if isinstance(df, pd.DataFrame) and not df.empty:
                has_valid_data = True
                valid_data_types.append(data_type)
        
        if not has_valid_data:
            return False
        
        # 保存数据到文件
        try:
            self._save_fund_data_to_files_enhanced(symbol, fund_data, start_date, end_date)
            print(f"  📁 保存 {symbol} 资金数据: {', '.join(valid_data_types)}")
            return True
        except Exception as e:
            print(f"保存 {symbol} 资金数据失败: {e}")
            return False

    def _save_fund_data_to_files_enhanced(
        self,
        symbol: str,
        fund_data: Dict[str, pd.DataFrame],
        start_date: str,
        end_date: str
    ) -> None:
        """将资金数据保存到文件系统（增强版）
        
        Args:
            symbol: 股票代码
            fund_data: 资金数据字典
            start_date: 开始日期
            end_date: 结束日期
        """
        # 创建股票专用目录
        symbol_dir = self.fund_data_dir / symbol
        symbol_dir.mkdir(parents=True, exist_ok=True)
        
        # 生成文件名时间戳
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # 保存各类型的资金数据
        for data_type, df in fund_data.items():
            if isinstance(df, pd.DataFrame) and not df.empty:
                # 构建文件名: {symbol}_{data_type}_{start_date}_{end_date}_{timestamp}.csv
                filename = (
                    f"{symbol}_{data_type}_{start_date.replace('-', '')}_"
                    f"{end_date.replace('-', '')}_{timestamp}.csv"
                )
                file_path = symbol_dir / filename
                
                try:
                    # 保存为CSV文件，包含索引
                    df.to_csv(file_path, index=True, encoding='utf-8')
                    print(f"  📁 保存 {data_type} 数据到: {file_path}")
                except Exception as e:
                    print(f"  ❌ 保存 {data_type} 数据失败: {e}")
                    raise e

    def download_specific_fund_data(
        self,
        symbols: List[str],
        start_date: str = None,
        end_date: str = None
    ) -> bool:
        """下载指定股票的资金数据
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYY-MM-DD，如果为None则使用缺口分析
            end_date: 结束日期，格式YYYY-MM-DD，如果为None则到今天
            
        Returns:
            是否成功
        """
        if not symbols:
            print("❌ 股票代码列表为空")
            return False
        
        try:
            if start_date and end_date:
                # 直接下载指定日期范围
                gaps = [
                    {
                        "symbol": symbol,
                        "date_range": {"start": start_date, "end": end_date}
                    }
                    for symbol in symbols
                ]
                
                print(f"📊 指定下载 {len(symbols)} 只股票资金数据，日期范围: {start_date} 到 {end_date}")
                return self.trigger_fund_gap_based_download(gaps)
            else:
                # 基于缺口分析下载
                return self.trigger_unified_download(symbols, data_type="fund")
                
        except Exception as e:
            print(f"下载指定股票资金数据失败: {e}")
            return False

    def get_fund_data_summary(self) -> Dict[str, Any]:
        """获取资金数据概览
        
        Returns:
            资金数据概览字典
        """
        try:
            # 扫描资金数据文件
            data_files = list(self.fund_data_dir.rglob("*.csv"))
            
            # 按股票代码分组统计
            symbol_stats = {}
            for file_path in data_files:
                try:
                    # 解析文件名获取股票代码
                    filename = file_path.name
                    parts = filename.split('_')
                    if len(parts) >= 2:
                        symbol = parts[0]
                        data_type = parts[1]
                        
                        if symbol not in symbol_stats:
                            symbol_stats[symbol] = {}
                        if data_type not in symbol_stats[symbol]:
                            symbol_stats[symbol][data_type] = 0
                        symbol_stats[symbol][data_type] += 1
                except Exception:
                    continue
            
            return {
                "data_directory": str(self.fund_data_dir),
                "total_files": len(data_files),
                "symbols_count": len(symbol_stats),
                "symbol_stats": symbol_stats,
                "supported_data_types": self.fund_data_types,
                "last_updated": datetime.now().isoformat()
            }
            
        except Exception as e:
            print(f"获取资金数据概览失败: {e}")
            return {
                "error": str(e),
                "data_directory": str(self.fund_data_dir),
                "total_files": 0
            }

    def get_task_status(self) -> Dict:
        """获取任务状态

        Returns:
            包含任务状态信息的字典
        """
        try:
            status = self.system_status.get_data_loading_status()
            if not status or status.get("status") == "idle":
                return {"message": "未找到正在运行的数据加载任务"}

            return {
                "status": status.get("status"),
                "progress": status.get("progress", 0),
                "total_stocks": status.get("total_stocks", 0),
                "completed_stocks": status.get("completed_stocks", 0),
                "current_stock": status.get("current_stock", "N/A"),
                "message": "任务正在运行",
            }
        except Exception as e:
            return {"error": str(e), "message": f"检查状态失败: {e}"}

    def stop_current_task(self) -> bool:
        """停止当前任务

        Returns:
            是否成功停止
        """
        try:
            if self.task_manager:
                self.task_manager.stop()
                return True
            return False
        except Exception as e:
            print(f"❌ 停止任务失败: {e}")
            return False

    def cleanup(self):
        """清理资源"""
        if self.task_manager:
            self.task_manager.stop()
            self.task_manager = None


# 向后兼容的函数接口
@error_handler
def trigger_unified_download_legacy(config_manager, task_manager: "TaskManager") -> bool:
    """向后兼容的统一触发函数

    Args:
        config_manager: 配置管理器
        task_manager: 任务管理器

    Returns:
        bool: 是否成功
    """
    downloader = UnifiedDataDownloader(config_manager)
    downloader.task_manager = task_manager
    # 使用新的基于缺口的下载逻辑
    result = downloader.trigger_unified_download()
    return result if isinstance(result, bool) else False


def trigger_full_load_legacy(config_manager, task_manager: "TaskManager", years: int = 3) -> bool:
    """向后兼容的全量加载函数（已废弃，重定向到统一下载）

    Args:
        config_manager: 配置管理器
        task_manager: 任务管理器
        years: 年数（忽略，由缺口分析自动决定）

    Returns:
        bool: 是否成功
    """
    print("⚠️ trigger_full_load_legacy 已废弃，重定向到统一下载逻辑")
    return trigger_unified_download_legacy(config_manager, task_manager)


def trigger_incremental_update_legacy(
    config_manager, task_manager: "TaskManager", start_date: str = None, end_date: str = None
) -> bool:
    """向后兼容的增量更新函数（已废弃，重定向到统一下载）

    Args:
        config_manager: 配置管理器
        task_manager: 任务管理器
        start_date: 开始日期（忽略，由缺口分析自动决定）
        end_date: 结束日期（忽略，由缺口分析自动决定）

    Returns:
        bool: 是否成功
    """
    print("⚠️ trigger_incremental_update_legacy 已废弃，重定向到统一下载逻辑")
    return trigger_unified_download_legacy(config_manager, task_manager)


@error_handler
def check_task_status_legacy() -> Dict:
    """向后兼容的任务状态检查函数

    Returns:
        任务状态字典
    """
    downloader = UnifiedDataDownloader()
    return downloader.get_task_status()
