#!/usr/bin/env python3
"""
文件路径：zservices/market_env/data_adapters.py
文件名：data_adapters.py
文件职责：
- 板块数据适配/分析（SSOT：ths_daily/ths_index）。

设计约束：
- 全仓统一口径：不再支持 legacy 概念/行业 DataFrame 入口；
- 输出结构只依赖 share 层的类型（SectorHeatInfo），避免上层再做“字段映射”导致口径漂移。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from share.types.market_environment_types import SectorHeatInfo
from zinfra.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SectorAnalysisConfig:
    """板块热度计算配置（SSOT：ths_daily）。"""

    price_weight: float = 0.6
    volume_weight: float = 0.4
    high_heat_threshold: float = 5.0
    medium_heat_threshold: float = 2.0


class SectorHeatAnalyzer:
    """板块热度分析器（SSOT：ths_daily）。"""

    def __init__(self, config: SectorAnalysisConfig | None = None) -> None:
        self.config = config or SectorAnalysisConfig()

    def analyze_sector_heat(
        self,
        sector_daily_data: pd.DataFrame,
        timestamp: datetime | None = None,
        *,
        ts_code_to_name: dict[str, str] | None = None,
    ) -> list[SectorHeatInfo]:
        """分析板块热度（输入必须是 ths_daily 口径）。

        Required columns:
        - ts_code
        - pct_change (or pct_chg for historical test data)
        - vol (or volume for historical test data)
        """
        _ = timestamp  # reserved for future use

        if sector_daily_data is None or sector_daily_data.empty:
            logger.warning("sector_daily_data 为空")
            return []

        df = sector_daily_data.copy()
        name_col = "ts_code" if "ts_code" in df.columns else None
        pct_col = "pct_change" if "pct_change" in df.columns else ("pct_chg" if "pct_chg" in df.columns else None)
        vol_col = "vol" if "vol" in df.columns else ("volume" if "volume" in df.columns else None)
        if not name_col or not pct_col or not vol_col:
            logger.error(
                "缺少必要列：ts_code=%s pct=%s vol=%s (available=%s)",
                name_col,
                pct_col,
                vol_col,
                list(df.columns),
            )
            return []

        # Normalize to canonical columns used by the scoring helpers.
        df["pct_chg"] = pd.to_numeric(df[pct_col], errors="coerce")
        df["_vol"] = pd.to_numeric(df[vol_col], errors="coerce")
        df = df.dropna(subset=["pct_chg", "_vol"])
        if df.empty:
            return []

        df["volume_rank"] = df["_vol"].rank(ascending=False, pct=True)

        out: list[SectorHeatInfo] = []
        for _, row in df.iterrows():
            try:
                ts_code = str(row.get("ts_code") or "").strip()
                if not ts_code:
                    continue
                heat_score = self._calculate_heat_score(row)
                heat_level = self._determine_heat_level(heat_score)
                heat_rank = self._calculate_heat_rank(row, df)
                name = ts_code_to_name.get(ts_code) if (ts_code_to_name and ts_code) else None

                out.append(
                    SectorHeatInfo(
                        ts_code=ts_code,
                        name=name,
                        heat_score=float(heat_score),
                        heat_level=str(heat_level),
                        price_change_pct=float(row["pct_chg"]),
                        volume_rank=float(heat_rank),
                        trend_signal="neutral",
                        macd_signal=None,
                    )
                )
            except (TypeError, ValueError, KeyError, AttributeError) as exc:
                logger.error("分析板块热度失败: %s", exc)
                continue

        out.sort(key=lambda x: x.heat_score, reverse=True)
        return out

    def _calculate_heat_score(self, row: pd.Series) -> float:
        """计算热度得分（依赖 canonical 列：pct_chg / volume_rank）。"""
        try:
            price_score = float(row["pct_chg"]) * float(self.config.price_weight)
            volume_score = (1 - float(row["volume_rank"])) * 10 * float(self.config.volume_weight)
            heat_score = price_score + volume_score
            return max(0.0, float(heat_score))
        except (TypeError, ValueError, KeyError):
            return 0.0

    def _determine_heat_level(self, heat_score: float) -> str:
        if heat_score >= float(self.config.high_heat_threshold):
            return "high"
        if heat_score >= float(self.config.medium_heat_threshold):
            return "medium"
        return "low"

    def _calculate_heat_rank(self, row: pd.Series, all_rows: pd.DataFrame) -> float:
        """计算热度排名（1=最高）。"""
        try:
            tmp = all_rows.copy()
            tmp["heat_score"] = tmp["pct_chg"] * float(self.config.price_weight) + (1 - tmp["volume_rank"]) * 10 * float(
                self.config.volume_weight
            )
            concept_heat = self._calculate_heat_score(row)
            rank = (tmp["heat_score"] > concept_heat).sum() / len(tmp)
            return float(1.0 - rank)
        except (TypeError, ValueError, KeyError, ZeroDivisionError):
            return 0.0
