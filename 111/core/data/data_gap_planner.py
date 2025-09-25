import logging
import os

from typing import TYPE_CHECKING, Callable, Dict, List, Optional

import pandas as pd

from config import get_config

if TYPE_CHECKING:
    from config.config_manager import ConfigManager

logger = logging.getLogger(__name__)


class DataGapPlanner:
    """
    计算数据缺口下载计划（最小可用实现）。
    约定：
    - 仅以“交易日列表”的连续性判断缺口段，不按自然日拆分（周末/节假日不在交易日列表中）。
    - coverage_map 结构：{ symbol: {"segments": [{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}, ...]} }
    - 支持外部注入交易日函数 calendar_provider(start, end) -> List[str]；若未注入则回退为工作日近似（Mon-Fri）。
    """

    def __init__(
        self,
        config_manager: Optional["ConfigManager"] = None,
        calendar_provider: Optional[Callable[[str, str], List[str]]] = None,
    ) -> None:
        if config_manager:
            self.cm = config_manager
            self.config = getattr(self.cm, "get_config", lambda: {})()
        else:
            self.config = get_config()
            self.cm = None
        self.calendar_provider = calendar_provider

    def plan(
        self,
        window_start: str,
        window_end: str,
        coverage_map: Dict[str, Dict],
        symbols: Optional[List[str]] = None,
        trading_days: Optional[List[str]] = None,
        trace_id: Optional[str] = None,
    ) -> Dict[str, List[Dict[str, str]]]:
        """生成每个标的的缺口下载计划。
        参数：
        - window_start/window_end: 全局时间窗口（YYYY-MM-DD）
        - coverage_map: {symbol: {"segments":[{"start":"YYYY-MM-DD","end":"YYYY-MM-DD"}, ...]}}
        - symbols: 可选，仅为这些标的生成计划；若为空则对 coverage_map 的键集合生成
        - trading_days: 可选，直接传入交易日列表（YYYY-MM-DD）；优先级最高
        - trace_id: 预留参数（此最小实现不做审计写入）
        """
        # 入口 Guard 校验
        if not window_start or not window_end:
            logger.warning("DataGapPlanner.plan: 缺少时间窗口，返回空计划。")
            return {}
        if window_start > window_end:
            logger.warning("DataGapPlanner.plan: 时间窗口非法（start>end），返回空计划。")
            return {}
        if not isinstance(coverage_map, dict):
            logger.warning("DataGapPlanner.plan: coverage_map 类型非法，返回空计划。")
            return {}

        # 目标标的集合
        target_symbols = list(symbols) if symbols else sorted(coverage_map.keys())
        if not target_symbols:
            return {}

        # 获取交易日
        if trading_days is None:
            trading_days = self._get_trading_days(window_start, window_end)
        trading_days = self._normalize_dates(trading_days)
        trading_days = [d for d in trading_days if window_start <= d <= window_end]
        trading_days.sort()
        if not trading_days:
            logger.info("DataGapPlanner.plan: 窗口内无交易日，返回空计划。")
            return {}

        # 计算缺口
        plan: Dict[str, List[Dict[str, str]]] = {}
        for sym in target_symbols:
            cov = coverage_map.get(sym) or {}
            segs = cov.get("segments") or []
            # 1) 计算被覆盖的交易日集合（与窗口相交部分）
            covered_days: set[str] = set()
            for seg in segs:
                s = self._normalize_date(seg.get("start"))
                e = self._normalize_date(seg.get("end"))
                if not s or not e or s > e:
                    continue
                # 将覆盖区间与窗口相交后映射到交易日
                seg_start = max(s, trading_days[0])
                seg_end = min(e, trading_days[-1])
                if seg_start > seg_end:
                    continue
                for d in trading_days:
                    if seg_start <= d <= seg_end:
                        covered_days.add(d)

            # 2) 在交易日序列上寻找未覆盖连续区间
            missing: List[Dict[str, str]] = []
            in_gap = False
            gap_start: Optional[str] = None
            for i, d in enumerate(trading_days):
                if d not in covered_days and not in_gap:
                    in_gap = True
                    gap_start = d
                elif d in covered_days and in_gap:
                    # 关闭段，结束日在前一交易日
                    prev_d = trading_days[i - 1] if i > 0 else gap_start
                    if gap_start and prev_d and gap_start <= prev_d:
                        missing.append({"start": gap_start, "end": prev_d})
                    in_gap = False
                    gap_start = None

            # 尾段闭合
            if in_gap and gap_start:
                missing.append({"start": gap_start, "end": trading_days[-1]})

            if missing:
                plan[sym] = missing
        return plan

    def analyze_gaps(self, symbols: List[str], window_start: str = None, window_end: str = None) -> List[Dict]:
        """分析指定股票的数据缺口

        Args:
            symbols: 股票代码列表
            window_start: 分析窗口开始日期，默认为3年前
            window_end: 分析窗口结束日期，默认为今天

        Returns:
            List[Dict]: 缺口列表，每个包含symbol、start_date、end_date
        """
        if not symbols:
            return []

        # 设置默认时间窗口（3年）
        if not window_end:
            window_end = pd.Timestamp.now().strftime("%Y-%m-%d")
        if not window_start:
            start_date = pd.Timestamp.now() - pd.DateOffset(years=3)
            window_start = start_date.strftime("%Y-%m-%d")

        # 获取数据覆盖状态
        coverage_map = self._get_data_coverage(symbols, window_start, window_end)

        # 生成缺口计划
        gap_plan = self.plan(
            window_start=window_start, window_end=window_end, coverage_map=coverage_map, symbols=symbols
        )

        # 转换为列表格式，使用trigger_gap_based_download期望的格式
        gaps = []
        for symbol, gap_segments in gap_plan.items():
            for segment in gap_segments:
                gaps.append({"symbol": symbol, "date_range": {"start": segment["start"], "end": segment["end"]}})

        return gaps

    def _get_data_coverage(self, symbols: List[str], start_date: str, end_date: str) -> Dict[str, Dict]:
        """获取股票数据覆盖状态

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict: 覆盖状态映射 {symbol: {"segments": [{"start": date, "end": date}]}}
        """
        coverage_map = {}
        import os

        import pandas as pd

        try:
            # 从配置获取数据目录
            data_dir = self.config.get("data_dir", "/app/trad_data/unified")
            logger.info(f"数据目录: {data_dir}")

            for symbol in symbols:
                # 构建正确的文件路径：raw/stock/daily/目录下查找匹配的文件
                stock_dir = os.path.join(data_dir, "raw", "stock", "daily")

                # 查找匹配的数据文件（可能有多个时间段的文件）
                matching_files = []
                if os.path.exists(stock_dir):
                    for filename in os.listdir(stock_dir):
                        if filename.startswith(f"{symbol}.") and filename.endswith("_daily.csv"):
                            matching_files.append(os.path.join(stock_dir, filename))

                if matching_files:
                    try:
                        all_segments = []

                        # 处理所有匹配的文件
                        for file_path in matching_files:
                            try:
                                # 检查文件大小
                                file_size = os.path.getsize(file_path)
                                if file_size == 0:
                                    logger.warning(f"股票 {symbol} 数据文件为空: {file_path}")
                                    continue

                                # 读取数据文件，获取日期范围
                                df = pd.read_csv(file_path)
                                logger.debug(f"股票 {symbol} 数据文件读取成功，文件: {file_path}，行数: {len(df)}")

                                if df.empty:
                                    logger.warning(f"股票 {symbol} 数据文件无数据: {file_path}")
                                    continue

                                if "date" not in df.columns:
                                    logger.warning(
                                        f"股票 {symbol} 数据文件缺少date列: {file_path}, 列名: {list(df.columns)}"
                                    )
                                    continue

                                # 获取数据的实际日期范围
                                try:
                                    df["date"] = pd.to_datetime(df["date"])
                                    min_date = df["date"].min().strftime("%Y-%m-%d")
                                    max_date = df["date"].max().strftime("%Y-%m-%d")

                                    logger.debug(
                                        f"股票 {symbol} 文件 {file_path} 数据日期范围: {min_date} 到 {max_date}"
                                    )

                                    # 只包含与查询窗口相交的部分
                                    actual_start = max(min_date, start_date)
                                    actual_end = min(max_date, end_date)

                                    if actual_start <= actual_end:
                                        all_segments.append({"start": actual_start, "end": actual_end})
                                        logger.debug(
                                            f"股票 {symbol} 文件 {file_path} 有效覆盖范围: {actual_start} "
                                            f"到 {actual_end}"
                                        )
                                    else:
                                        logger.debug(f"股票 {symbol} 文件 {file_path} 数据与查询窗口无交集")
                                except Exception as date_error:
                                    logger.warning(f"股票 {symbol} 文件 {file_path} 日期解析失败: {date_error}")
                                    continue

                            except Exception as file_error:
                                logger.warning(f"读取股票 {symbol} 数据文件失败: {file_path}, 错误: {file_error}")
                                continue

                        # 设置覆盖状态
                        coverage_map[symbol] = {"segments": all_segments}
                        logger.debug(f"股票 {symbol} 总共找到 {len(all_segments)} 个数据段")

                    except Exception as e:
                        logger.warning(f"处理股票 {symbol} 数据文件失败: {e}")
                        coverage_map[symbol] = {"segments": []}
                else:
                    # 文件不存在，无覆盖
                    logger.debug(f"股票 {symbol} 数据文件不存在，目录: {stock_dir}")
                    coverage_map[symbol] = {"segments": []}

        except Exception as e:
            logger.error(f"获取数据覆盖状态失败: {e}")
            # 返回空覆盖状态，表示所有数据都需要下载
            for symbol in symbols:
                coverage_map[symbol] = {"segments": []}

        return coverage_map

    def _get_fund_data_coverage(self, symbols: List[str], start_date: str, end_date: str) -> Dict[str, Dict]:
        """获取资金数据覆盖状态
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            
        Returns:
            Dict: 覆盖状态映射 {symbol: {"segments": [{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}]}}
        """
        from pathlib import Path
        
        coverage_map = {}
        
        try:
            # 资金数据根目录
            fund_data_root = Path("/app/trad_data/unified/raw/fund")
            
            for symbol in symbols:
                all_segments = []
                
                # 检查股票的资金数据目录
                symbol_dir = fund_data_root / symbol
                if symbol_dir.exists() and symbol_dir.is_dir():
                    try:
                        # 扫描资金数据文件
                        fund_files = list(symbol_dir.glob("*.csv"))
                        
                        for file_path in fund_files:
                            try:
                                # 检查文件大小
                                file_size = os.path.getsize(file_path)
                                if file_size == 0:
                                    logger.warning(f"资金数据文件为空: {file_path}")
                                    continue
                                
                                # 读取数据文件，获取日期范围
                                df = pd.read_csv(file_path)
                                logger.debug(f"资金数据文件读取成功，文件: {file_path}，行数: {len(df)}")
                                
                                if df.empty:
                                    logger.warning(f"资金数据文件无数据: {file_path}")
                                    continue
                                
                                # 查找日期列
                                date_column = None
                                for col in ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"]:
                                    if col in df.columns:
                                        date_column = col
                                        break
                                
                                if not date_column:
                                    logger.warning(f"资金数据文件缺少日期列: {file_path}, 列名: {list(df.columns)}")
                                    continue
                                
                                # 获取数据的实际日期范围
                                try:
                                    df[date_column] = pd.to_datetime(df[date_column])
                                    min_date = df[date_column].min().strftime("%Y-%m-%d")
                                    max_date = df[date_column].max().strftime("%Y-%m-%d")
                                    
                                    logger.debug(f"资金数据文件 {file_path} 日期范围: {min_date} 到 {max_date}")
                                    
                                    # 只包含与查询窗口相交的部分
                                    actual_start = max(min_date, start_date)
                                    actual_end = min(max_date, end_date)
                                    
                                    if actual_start <= actual_end:
                                        all_segments.append({"start": actual_start, "end": actual_end})
                                        logger.debug(
                                            f"资金数据文件 {file_path} 有效覆盖范围: "
                                            f"{actual_start} 到 {actual_end}"
                                        )
                                    else:
                                        logger.debug(f"资金数据文件 {file_path} 与查询窗口无交集")
                                        
                                except Exception as date_error:
                                    logger.warning(f"资金数据文件 {file_path} 日期解析失败: {date_error}")
                                    continue
                                    
                            except Exception as file_error:
                                logger.warning(f"读取资金数据文件失败: {file_path}, 错误: {file_error}")
                                continue
                        
                        # 设置覆盖状态
                        coverage_map[symbol] = {"segments": all_segments}
                        logger.debug(f"股票 {symbol} 资金数据总共找到 {len(all_segments)} 个数据段")
                        
                    except Exception as e:
                        logger.warning(f"处理股票 {symbol} 资金数据文件失败: {e}")
                        coverage_map[symbol] = {"segments": []}
                else:
                    # 目录不存在，无覆盖
                    logger.debug(f"股票 {symbol} 资金数据目录不存在: {symbol_dir}")
                    coverage_map[symbol] = {"segments": []}
                    
        except Exception as e:
            logger.error(f"获取资金数据覆盖状态失败: {e}")
            # 返回空覆盖状态，表示所有数据都需要下载
            for symbol in symbols:
                coverage_map[symbol] = {"segments": []}
                
        return coverage_map

    def analyze_fund_gaps(self, symbols: List[str], window_start: str = None, window_end: str = None) -> List[Dict]:
        """分析指定股票的资金数据缺口
        
        Args:
            symbols: 股票代码列表
            window_start: 分析窗口开始日期，默认为3年前
            window_end: 分析窗口结束日期，默认为今天
            
        Returns:
            List[Dict]: 缺口列表，每个包含symbol、date_range
        """
        if not symbols:
            return []
            
        # 设置默认时间窗口（3年）
        if not window_end:
            window_end = pd.Timestamp.now().strftime("%Y-%m-%d")
        if not window_start:
            start_date = pd.Timestamp.now() - pd.DateOffset(years=3)
            window_start = start_date.strftime("%Y-%m-%d")
            
        # 获取资金数据覆盖状态
        coverage_map = self._get_fund_data_coverage(symbols, window_start, window_end)
        
        # 生成缺口计划
        gap_plan = self.plan(
            window_start=window_start,
            window_end=window_end,
            coverage_map=coverage_map,
            symbols=symbols
        )
        
        # 转换为列表格式
        gaps = []
        for symbol, gap_segments in gap_plan.items():
            for segment in gap_segments:
                gaps.append({
                    "symbol": symbol,
                    "date_range": {
                        "start": segment["start"],
                        "end": segment["end"]
                    }
                })
                
        return gaps

    # -------------------- 内部工具方法 --------------------
    def _get_trading_days(self, start_date: str, end_date: str) -> List[str]:
        """获取交易日列表（YYYY-MM-DD）。优先：
        1) 注入 calendar_provider；2) 工作日近似（Mon-Fri）。
        """
        # 外部注入
        if self.calendar_provider:
            try:
                days = self.calendar_provider(start_date, end_date) or []
                return self._normalize_dates(days)
            except Exception as e:
                logger.error(f"calendar_provider 调用失败，降级到本地实现: {e}")

        # 工作日近似
        try:
            rng = pd.bdate_range(
                start=start_date, 
                end=end_date, 
                freq="C", 
                weekmask="Mon Tue Wed Thu Fri"
            )
            return [d.strftime("%Y-%m-%d") for d in rng]
        except Exception:
            return []

    @staticmethod
    def _normalize_date(d: Optional[str]) -> Optional[str]:
        if not d:
            return None
        s = str(d).strip()
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            return s
        if len(s) == 8 and s.isdigit():
            # YYYYMMDD -> YYYY-MM-DD
            return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
        try:
            return pd.to_datetime(s).strftime("%Y-%m-%d")
        except Exception:
            return None

    @classmethod
    def _normalize_dates(cls, days: Optional[List[str]]) -> List[str]:
        if not days:
            return []
        out: List[str] = []
        for d in days:
            nd = cls._normalize_date(d)
            if nd:
                out.append(nd)
        # 去重排序
        return sorted(set(out))
