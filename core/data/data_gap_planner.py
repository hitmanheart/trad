import logging

from typing import Callable, Dict, List, Optional

import pandas as pd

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
        config_manager: Optional[ConfigManager] = None,
        calendar_provider: Optional[Callable[[str, str], List[str]]] = None,
    ) -> None:
        self.cm = config_manager or ConfigManager()
        self.config = getattr(self.cm, "get_config", lambda: {})()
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
            rng = pd.bdate_range(start=start_date, end=end_date, freq="C", weekmask="Mon Tue Wed Thu Fri")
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
