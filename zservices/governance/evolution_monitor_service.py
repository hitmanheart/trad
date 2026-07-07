"""
文件路径：zservices/governance/evolution_monitor_service.py
文件名：evolution_monitor_service.py
主要功能/职责：提供进化监控的 canonical 服务实现（本地 SSOT、可回放），供 Web/UI 与训练/进化链路读写。
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

import pandas as pd

from share.types.business_types import TraderType
from share.utils.runtime_parse_utils import JsonDict, normalize_trader_type, read_json_dict

PAPER_FEEDBACK_LAST = Path("runtime_data/paper_trading_feedback_last.json")
JsonRows = list[JsonDict]


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _extract_paper_feedback_summary() -> JsonDict:
    """Read paper self-feedback SSOT and return a small, UI-safe summary (facts-only)."""

    obj = read_json_dict(PAPER_FEEDBACK_LAST)
    if not isinstance(obj, dict) or not obj:
        return {"status": "missing", "path": str(PAPER_FEEDBACK_LAST).replace("\\", "/")}

    paper = _dict_value(obj.get("paper"))
    summ = _dict_value(obj.get("summary"))
    mb = _dict_value(obj.get("metrics_basic"))

    return {
        "status": str(obj.get("status") or "unknown"),
        "generated_at": obj.get("generated_at"),
        "path": str(PAPER_FEEDBACK_LAST).replace("\\", "/"),
        "window_end": paper.get("window_end"),
        "plan_coverage_ratio": summ.get("plan_coverage_ratio"),
        "portfolio_days": summ.get("portfolio_days"),
        "total_return": mb.get("total_return"),
        "max_drawdown": mb.get("max_drawdown"),
        "metrics_basic_success": mb.get("success"),
    }


@dataclass(frozen=True)
class EvolutionMonitorServiceConfig:
    """进化监控服务配置（最小稳定口径）。"""

    history_path: str = "runtime_data/evolution_monitor_history.json"
    schema_version: int = 1
    persist_every_write: bool = True


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _safe_float(
    value: object,
    default: float = 0.0,
) -> float:
    """将输入稳健收敛为 float，异常值回退到默认值。"""
    if value is None:
        return float(default)
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return float(default)
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(default)
    if math.isnan(parsed) or math.isinf(parsed):
        return float(default)
    return parsed


class EvolutionMonitorService:
    """进化监控服务（canonical）。

    目标：
    - 供 Web/UI：只读展示真实可追溯数据（无演示/模拟兜底）。
    - 供训练/进化链路：写入代际记录（facts），并可持久化为本地 SSOT。

    说明：
    - 当前 SSOT 采用 JSON 文件（单文件快照）便于个人使用与回放；后续可再演进为 DB。
    - 本服务不触网、不引入随机数，不推断交易语义，仅记录与汇总监控指标。
    """

    def __init__(self, *, config: EvolutionMonitorServiceConfig | None = None) -> None:
        self._cfg = config or EvolutionMonitorServiceConfig()

        # canonical archive (供 Web enhanced 可视化使用): trader_type -> generation -> list[record]
        self.performance_archive: dict[str, dict[int, JsonRows]] = {}
        self.current_generation: int = 0

        self._last_persist_at: str | None = None
        self._load_from_disk()

    # ---------------------------- write path (facts) ----------------------------

    def record_generation_performance(
        self,
        trader_type: TraderType | str,
        generation: int,
        performance_record: Mapping[str, object],
    ) -> None:
        """记录单条代际表现记录（facts-only）。"""
        tt = normalize_trader_type(trader_type)
        gen = int(generation)

        rec: JsonDict = dict(performance_record or {})
        rec.setdefault("generation", gen)
        rec.setdefault("trader_type", tt)

        ts = rec.get("timestamp")
        if isinstance(ts, datetime):
            rec["timestamp"] = ts.isoformat(timespec="seconds")
        elif isinstance(ts, str) and ts.strip():
            rec["timestamp"] = ts.strip()
        else:
            rec["timestamp"] = _now_iso()

        self.performance_archive.setdefault(tt, {}).setdefault(gen, []).append(rec)
        if gen > self.current_generation:
            self.current_generation = gen

        if bool(self._cfg.persist_every_write):
            self.persist()

    # ---------------------------- read path (UI/adapter) ----------------------------

    def get_fitness_history(self) -> pd.DataFrame:
        """返回适应度历史 DataFrame（供可视化组件直接使用）。"""
        rows: JsonRows = []
        for tt, gen_map in (self.performance_archive or {}).items():
            if not isinstance(gen_map, dict):
                continue
            for gen, records in gen_map.items():
                if not isinstance(records, list):
                    continue
                for rec in records:
                    if not isinstance(rec, dict):
                        continue
                    rows.append(
                        {
                            "generation": int(gen),
                            "trader_type": str(tt),
                            "strategy_name": str(rec.get("strategy_name", "") or ""),
                            "fitness": _safe_float(rec.get("fitness", 0.0)),
                            "total_return": _safe_float(rec.get("total_return", 0.0)),
                            "sharpe_ratio": _safe_float(rec.get("sharpe_ratio", 0.0)),
                            "win_rate": _safe_float(rec.get("win_rate", 0.0)),
                            "max_drawdown": _safe_float(rec.get("max_drawdown", 0.0)),
                            "profit_factor": _safe_float(rec.get("profit_factor", 0.0)),
                            "alpha": _safe_float(rec.get("alpha", 0.0)),
                            "beta": _safe_float(rec.get("beta", 0.0)),
                            "volatility": _safe_float(rec.get("volatility", 0.0)),
                            "novelty_score": _safe_float(rec.get("novelty_score", 0.0)),
                            "timestamp": rec.get("timestamp"),
                        },
                    )
        if not rows:
            return pd.DataFrame(
                columns=[
                    "generation",
                    "trader_type",
                    "strategy_name",
                    "fitness",
                    "total_return",
                    "sharpe_ratio",
                    "win_rate",
                    "max_drawdown",
                    "profit_factor",
                    "alpha",
                    "beta",
                    "volatility",
                    "novelty_score",
                    "timestamp",
                ]
            )
        return pd.DataFrame(rows)

    def get_fitness_trend(
        self,
        *,
        trader_types: list[TraderType] | None = None,
        generations: int = 50,
    ) -> pd.DataFrame:
        """返回指定窗口的适应度趋势（供 EvolutionDataAdapter 使用）。"""
        df = self.get_fitness_history()
        if df is None or df.empty:
            return pd.DataFrame()

        if trader_types:
            allowed = {normalize_trader_type(t) for t in trader_types}
            df = df[df["trader_type"].astype(str).str.lower().isin(allowed)]

        try:
            gens = sorted({int(x) for x in df["generation"].dropna().tolist()})
        except (TypeError, ValueError, OverflowError):
            gens = []
        if gens:
            keep = set(gens[-int(max(1, generations)) :])
            df = df[df["generation"].astype(int).isin(keep)]

        return df.sort_values(["generation", "trader_type"]).reset_index(drop=True)

    def get_kpi_report(self) -> pd.DataFrame:
        """返回部落 KPI 报告（契约字段匹配 EvolutionTribeKPI）。"""
        df = self.get_fitness_history()
        if df is None or df.empty:
            return pd.DataFrame(
                columns=[
                    "trader_type",
                    "avg_fitness",
                    "best_fitness",
                    "worst_fitness",
                    "fitness_std",
                    "generations_tracked",
                    "improvement_rate",
                    "stability_score",
                ]
            )

        # 以 trader_type 聚合（facts-only 指标，避免引入新业务规则）
        grouped = df.groupby("trader_type", dropna=False)
        rows: JsonRows = []
        for tt, g in grouped:
            fitness = pd.to_numeric(g["fitness"], errors="coerce").dropna()
            if fitness.empty:
                continue
            avg_f = float(fitness.mean())
            best_f = float(fitness.max())
            worst_f = float(fitness.min())
            std_f = float(fitness.std(ddof=0)) if len(fitness) > 1 else 0.0
            gens = sorted({int(x) for x in g["generation"].dropna().tolist()})
            gen_count = int(len(gens))

            # improvement_rate: 以"首尾平均适应度"作为简易事实口径（仅用于监控）
            try:
                by_gen = (
                    g.groupby("generation")["fitness"]
                    .mean()
                    .reset_index()
                    .sort_values("generation")
                )
                first = float(by_gen["fitness"].iloc[0])
                last = float(by_gen["fitness"].iloc[-1])
                improvement_rate = (last - first) / abs(first) if first != 0 else 0.0
            except (IndexError, TypeError, ValueError, ZeroDivisionError):
                improvement_rate = 0.0

            # stability_score: 0~1，std 越小越稳定（监控口径，不参与生产决策）
            stability_score = float(1.0 / (1.0 + max(0.0, std_f)))

            rows.append(
                {
                    "trader_type": str(tt),
                    "avg_fitness": avg_f,
                    "best_fitness": best_f,
                    "worst_fitness": worst_f,
                    "fitness_std": std_f,
                    "generations_tracked": gen_count,
                    "improvement_rate": float(improvement_rate),
                    "stability_score": float(stability_score),
                }
            )
        out = pd.DataFrame(rows)
        if out.empty:
            return out
        return out.sort_values(["avg_fitness", "best_fitness"], ascending=False).reset_index(
            drop=True
        )

    def get_evolution_summary(self, time_range: object | None = None) -> JsonDict:
        """返回概览摘要（供 Web 页面展示；字段兼容 EvolutionSummaryStats）。"""
        _ = time_range  # 当前实现仅提供"全量事实"的轻量汇总
        df = self.get_fitness_history()
        if df is None or df.empty:
            return {
                "total_generations": 0,
                "active_tribes": [],
                "best_overall_fitness": None,
                "best_tribe": None,
                "convergence_status": "no_data",
                "diversity_index": 0.0,
                "last_update": None,
                "current_generation": int(self.current_generation),
                "metadata": {"paper_trading_feedback": _extract_paper_feedback_summary()},
            }

        total_generations = int(df["generation"].nunique())
        active_tribes = sorted({str(x) for x in df["trader_type"].dropna().tolist()})
        best_overall_fitness = float(pd.to_numeric(df["fitness"], errors="coerce").max())
        try:
            best_tribe = (
                df.groupby("trader_type")["fitness"].mean().sort_values(ascending=False).index[0]
            )
            best_tribe = str(best_tribe)
        except (IndexError, TypeError, ValueError):
            best_tribe = None

        # diversity_index: 用活跃部落占比做简易可观测指标（不作为决策规则）
        try:
            total_known = max(1, len(list(TraderType)))
            diversity_index = float(len(active_tribes)) / float(total_known)
        except (TypeError, ValueError, ZeroDivisionError):
            diversity_index = 0.0

        # convergence_status: 基于最近 5 代的平均适应度方差（监控口径）
        convergence_status = "unknown"
        try:
            by_gen = (
                df.groupby("generation")["fitness"]
                .mean()
                .reset_index()
                .sort_values("generation")
            )
            recent = pd.to_numeric(by_gen["fitness"].tail(5), errors="coerce").dropna()
            if len(recent) < 3:
                convergence_status = "insufficient_data"
            else:
                var = float(recent.var(ddof=0))
                convergence_status = "converging" if var < 1e-4 else "evolving"
        except (TypeError, ValueError):
            convergence_status = "unknown"

        # last_update: 取最后一条记录的 timestamp（若为字符串直接透传）
        last_update = None
        try:
            ts = df["timestamp"].dropna().tolist()
            if ts:
                last_update = ts[-1]
        except (KeyError, TypeError, ValueError):
            last_update = None

        out: JsonDict = {
            "total_generations": total_generations,
            "active_tribes": active_tribes,
            "best_overall_fitness": best_overall_fitness,
            "best_tribe": best_tribe,
            "convergence_status": convergence_status,
            "diversity_index": diversity_index,
            "last_update": last_update,
            "current_generation": int(self.current_generation),
        }
        out["metadata"] = {"paper_trading_feedback": _extract_paper_feedback_summary()}
        return out

    # ---------------------------- persistence (SSOT) ----------------------------

    def persist(self) -> None:
        """将当前历史快照持久化到本地 SSOT 文件。"""
        path = Path(self._cfg.history_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        updated_at = _now_iso()
        payload = {
            "schema_version": int(self._cfg.schema_version),
            "updated_at": updated_at,
            "current_generation": int(self.current_generation),
            "performance_archive": {
                tt: {str(gen): list(records) for gen, records in (gen_map or {}).items()}
                for tt, gen_map in (self.performance_archive or {}).items()
            },
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self._last_persist_at = updated_at

    def _load_from_disk(self) -> None:
        path = Path(self._cfg.history_path)
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(raw, dict):
            return

        archive = raw.get("performance_archive") or {}
        if not isinstance(archive, dict):
            return

        loaded: dict[str, dict[int, JsonRows]] = {}
        current_gen = 0
        for tt, gen_map in archive.items():
            if not isinstance(gen_map, dict):
                continue
            tt_key = str(tt).strip().lower()
            out_gen_map: dict[int, JsonRows] = {}
            for gen_str, recs in gen_map.items():
                try:
                    gen = int(gen_str)
                except (TypeError, ValueError, OverflowError):
                    continue
                if not isinstance(recs, list):
                    continue
                out_gen_map[gen] = [_dict_value(r) for r in recs if isinstance(r, dict)]
                if gen > current_gen:
                    current_gen = gen
            if out_gen_map:
                loaded[tt_key] = out_gen_map

        self.performance_archive = loaded
        self.current_generation = int(current_gen)
        self._last_persist_at = str(raw.get("updated_at") or "") or None
