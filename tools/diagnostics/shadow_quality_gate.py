#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/shadow_quality_gate.py
文件名：shadow_quality_gate.py
文件职责：
- 将 shadow/paper window replay 的产物（summary.json + offline_eval_shadow.json）固化为“可门禁/可看板”的事实口径。
- 以 `docs/quality/shadow_baseline.json` 为 SSOT，提供 no-regression Gate：
  - 主指标：C（风险调整后收益，这里以 sharpe_ratio 为准）
  - 约束：稳定性/胜率代理（empty_plan_days + max_drawdown + daily_win_rate）

设计取向（与当前阶段一致）：
- 避免拍脑袋阈值：用“基线不回退”替代绝对门槛。
- 口径尽量简单、可落地、可复现；不引入外网依赖，不改业务逻辑。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

_STATUS = Literal["PASS", "WARN", "BLOCK"]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _safe_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _today_ymd() -> str:
    return _dt.date.today().isoformat()


def _float(x: Any) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except (TypeError, ValueError, OverflowError):
        return None


def _ratio_pos(values: list[float]) -> float | None:
    if not values:
        return None
    wins = sum(1 for v in values if float(v) > 0.0)
    return wins / float(len(values))


def _extract_shadow_summary(summary: dict[str, Any]) -> dict[str, Any]:
    win = summary.get("window") if isinstance(summary.get("window"), dict) else {}
    stats = summary.get("stats") if isinstance(summary.get("stats"), dict) else {}
    return {
        "window": {
            "start": str(win.get("start") or ""),
            "end": str(win.get("end") or ""),
            "trading_days": int(win.get("trading_days") or 0),
        },
        "stats": {
            "ok_days": int(stats.get("ok_days") or 0),
            "failed_days": int(stats.get("failed_days") or 0),
            "empty_plan_days": int(stats.get("empty_plan_days") or 0),
            "error_plan_days": int(stats.get("error_plan_days") or 0),
            "shortfall_days": int(stats.get("shortfall_days") or 0),
            "total_orders": int(stats.get("total_orders") or 0),
        },
    }


@dataclass(frozen=True)
class SeriesMetrics:
    key: str
    sharpe_ratio: float | None
    total_return: float | None
    max_drawdown: float | None
    volatility: float | None
    trade_count: int | None
    daily_win_rate: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "sharpe_ratio": self.sharpe_ratio,
            "total_return": self.total_return,
            "max_drawdown": self.max_drawdown,
            "volatility": self.volatility,
            "trade_count": self.trade_count,
            "daily_win_rate": self.daily_win_rate,
        }


def _extract_series_metrics(offline_eval: dict[str, Any], key: str) -> SeriesMetrics:
    results = offline_eval.get("results") if isinstance(offline_eval.get("results"), dict) else {}
    item = results.get(key) if isinstance(results, dict) else None
    if not isinstance(item, dict):
        return SeriesMetrics(key=key, sharpe_ratio=None, total_return=None, max_drawdown=None, volatility=None, trade_count=None, daily_win_rate=None)

    cand = item.get("candidate") if isinstance(item.get("candidate"), dict) else {}
    mets = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
    raw = cand.get("raw") if isinstance(cand.get("raw"), dict) else {}
    daily = raw.get("daily_returns")
    daily_returns: list[float] = []
    if isinstance(daily, list):
        for v in daily:
            fv = _float(v)
            if fv is None:
                continue
            daily_returns.append(float(fv))

    trade_count = mets.get("trade_count")
    tc: int | None
    try:
        tc = int(trade_count) if trade_count is not None else None
    except (TypeError, ValueError, OverflowError):
        tc = None

    return SeriesMetrics(
        key=key,
        sharpe_ratio=_float(mets.get("sharpe_ratio")),
        total_return=_float(mets.get("total_return")),
        max_drawdown=_float(mets.get("max_drawdown")),
        volatility=_float(mets.get("volatility")),
        trade_count=tc,
        daily_win_rate=_ratio_pos(daily_returns),
    )


def _cmp_ge(actual: float | None, base: float | None, eps: float) -> bool:
    if actual is None or base is None:
        return False
    return float(actual) + float(eps) >= float(base)


def _cmp_le(actual: float | None, base: float | None, eps: float) -> bool:
    if actual is None or base is None:
        return False
    return float(actual) <= float(base) + float(eps)


def _calc_status(blocks: list[str], warns: list[str]) -> _STATUS:
    if blocks:
        return "BLOCK"
    if warns:
        return "WARN"
    return "PASS"


def init_baseline(*, summary_path: Path, offline_eval_path: Path, out_path: Path) -> dict[str, Any]:
    summary = _extract_shadow_summary(_read_json(summary_path))
    offline_eval = _read_json(offline_eval_path)

    # 默认只固化 horizon=20 的 5 个 trader（含 default/team），与当前“C+稳定性约束”对齐。
    required_series = [
        "stable__20",
        "trend__20",
        "opportunistic__20",
        "explorer__20",
        "default__20",
    ]
    series: dict[str, Any] = {}
    for k in required_series:
        series[k] = _extract_series_metrics(offline_eval, k).to_dict()

    baseline = {
        "file_path": str(out_path).replace("\\", "/"),
        "file_name": out_path.name,
        "purpose": "Shadow window quality baseline gate (no-regression). Primary=C(sharpe_ratio), Constraints=stability(empty_plan_days/max_drawdown/daily_win_rate).",
        "schema_version": 1,
        "generated_at": _today_ymd(),
        "baseline_run": {
            "window": summary.get("window"),
            "sources": {
                "shadow_summary": str(summary_path).replace("\\", "/"),
                "offline_eval_shadow": str(offline_eval_path).replace("\\", "/"),
            },
        },
        # 极小 epsilon：主要用于浮点误差；避免引入“拍脑袋阈值”。
        "eps": {
            "metric": 1e-6,
        },
        "required_series": required_series,
        "summary_stats_baseline": summary.get("stats"),
        "series_metrics_baseline": series,
    }
    _safe_write_json(out_path, baseline)
    return baseline


def check_against_baseline(
    *,
    baseline_path: Path,
    summary_path: Path,
    offline_eval_path: Path,
    report_out: Path | None,
) -> dict[str, Any]:
    baseline = _read_json(baseline_path)
    eps_metric = float((baseline.get("eps") or {}).get("metric") or 1e-6)

    summary = _extract_shadow_summary(_read_json(summary_path))
    offline_eval = _read_json(offline_eval_path)

    blocks: list[str] = []
    warns: list[str] = []

    # 1) 稳定性/链路约束：shadow window 必须可跑通
    base_stats = baseline.get("summary_stats_baseline") if isinstance(baseline.get("summary_stats_baseline"), dict) else {}
    cur_stats = summary.get("stats") if isinstance(summary.get("stats"), dict) else {}

    # 硬门禁：失败/错误/shortfall 不允许从 baseline 变差（当前 baseline 预期为 0）
    for k in ["failed_days", "error_plan_days", "shortfall_days"]:
        b = _float(base_stats.get(k))
        a = _float(cur_stats.get(k))
        if b is None or a is None:
            blocks.append(f"missing_summary_stat:{k}")
        elif a > b + 1e-9:
            blocks.append(f"summary_stat_regressed:{k}: actual={a} baseline={b}")

    # 软门禁：empty_plan_days 不回退（它是稳定性代理；允许未来手动提升 baseline）
    b_empty = _float(base_stats.get("empty_plan_days"))
    a_empty = _float(cur_stats.get("empty_plan_days"))
    if b_empty is None or a_empty is None:
        warns.append("missing_summary_stat:empty_plan_days")
    elif a_empty > b_empty + 1e-9:
        blocks.append(f"summary_stat_regressed:empty_plan_days: actual={a_empty} baseline={b_empty}")

    # 2) C + 胜率/稳定性代理（horizon=20）
    required_series = baseline.get("required_series") if isinstance(baseline.get("required_series"), list) else []
    base_series = baseline.get("series_metrics_baseline") if isinstance(baseline.get("series_metrics_baseline"), dict) else {}

    series_report: dict[str, Any] = {}
    for key in [str(x) for x in required_series if isinstance(x, str) and x.strip()]:
        base_m = base_series.get(key) if isinstance(base_series.get(key), dict) else {}
        cur_m = _extract_series_metrics(offline_eval, key).to_dict()
        series_report[key] = {"baseline": base_m, "actual": cur_m, "checks": {}}

        # 主指标：sharpe_ratio（越大越好）
        ok_sharpe = _cmp_ge(_float(cur_m.get("sharpe_ratio")), _float(base_m.get("sharpe_ratio")), eps_metric)
        if not ok_sharpe:
            blocks.append(
                f"series_regressed:{key}:sharpe_ratio actual={cur_m.get('sharpe_ratio')} baseline={base_m.get('sharpe_ratio')}"
            )
        series_report[key]["checks"]["sharpe_ratio_ge_baseline"] = bool(ok_sharpe)

        # 约束：max_drawdown（越接近 0 越好；数值更大代表更小回撤）
        ok_mdd = _cmp_ge(_float(cur_m.get("max_drawdown")), _float(base_m.get("max_drawdown")), eps_metric)
        if not ok_mdd:
            blocks.append(
                f"series_regressed:{key}:max_drawdown actual={cur_m.get('max_drawdown')} baseline={base_m.get('max_drawdown')}"
            )
        series_report[key]["checks"]["max_drawdown_ge_baseline"] = bool(ok_mdd)

        # 约束：daily_win_rate（代理胜率；越大越好）
        base_win = _float(base_m.get("daily_win_rate"))
        cur_win = _float(cur_m.get("daily_win_rate"))
        if base_win is None or cur_win is None:
            warns.append(f"missing_daily_win_rate:{key}")
            series_report[key]["checks"]["daily_win_rate_ge_baseline"] = None
        else:
            ok_win = _cmp_ge(cur_win, base_win, eps_metric)
            if not ok_win:
                blocks.append(f"series_regressed:{key}:daily_win_rate actual={cur_win} baseline={base_win}")
            series_report[key]["checks"]["daily_win_rate_ge_baseline"] = bool(ok_win)

        # 辅助：volatility（越小越稳；不作为 hard gate，先 WARN）
        base_vol = _float(base_m.get("volatility"))
        cur_vol = _float(cur_m.get("volatility"))
        if base_vol is not None and cur_vol is not None:
            ok_vol = _cmp_le(cur_vol, base_vol, eps_metric)
            if not ok_vol:
                warns.append(f"series_warn:{key}:volatility_increased actual={cur_vol} baseline={base_vol}")
            series_report[key]["checks"]["volatility_le_baseline"] = bool(ok_vol)
        else:
            series_report[key]["checks"]["volatility_le_baseline"] = None

    status = _calc_status(blocks, warns)
    report = {
        "status": status,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "inputs": {
            "baseline": str(baseline_path).replace("\\", "/"),
            "shadow_summary": str(summary_path).replace("\\", "/"),
            "offline_eval_shadow": str(offline_eval_path).replace("\\", "/"),
        },
        "summary": summary,
        "series": series_report,
        "blocks": blocks,
        "warns": warns,
        "facts_only": True,
        "source": "tools/diagnostics/shadow_quality_gate.py",
    }
    if report_out is not None:
        _safe_write_json(report_out, report)
    return report


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["init-baseline", "check"], default="check")
    ap.add_argument("--baseline", default="docs/quality/shadow_baseline.json")
    ap.add_argument("--summary", required=True)
    ap.add_argument("--offline-eval", required=True)
    ap.add_argument("--out", default="")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    baseline_path = Path(str(args.baseline))
    summary_path = Path(str(args.summary))
    offline_eval_path = Path(str(args.offline_eval))
    out_path = Path(str(args.out)) if str(args.out).strip() else None

    if str(args.mode) == "init-baseline":
        baseline = init_baseline(summary_path=summary_path, offline_eval_path=offline_eval_path, out_path=baseline_path)
        print(json.dumps({"status": "ok", "baseline_path": str(baseline_path).replace("\\", "/"), "baseline": baseline}, ensure_ascii=False, indent=2))
        return 0

    rep = check_against_baseline(
        baseline_path=baseline_path,
        summary_path=summary_path,
        offline_eval_path=offline_eval_path,
        report_out=out_path,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep.get("status") in {"PASS", "WARN"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
