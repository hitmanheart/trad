#!/usr/bin/env python3
"""
文件路径：zservices/trading/trading_policy_tuning_batch_service.py
文件名：trading_policy_tuning_batch_service.py
文件职责：
- fix-RL-1 / Phase 1.6：TradingPolicy tuning batch canonical service（facts-only）。

目标（贴近赚钱，人话）：
- 用多窗口事实对照回答：是否“更敢买/更少留现金/更容易入场”能稳定更赚钱？
- 同时确保回撤/换手/成本不失控（否则实盘更容易亏钱）。

输出（SSOT）：
- runtime_data/trading_policy_tuning_batch_last.json（+ history）
  - 每个 window_end 记录 best(按 composite score) vs baseline(0,1,0) 的差值。
  - summary 给出均值/胜率，供后续 Gate 决策。
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

from zinfra.logging import get_logger

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "trading_policy_tuning_batch_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "trading_policy_tuning_batch_history"
OUT_ONE_DIR = RUNTIME_DIR / "trading_policy_tuning_one_history"
LOGGER = get_logger(__name__)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _json_dict(raw: Mapping[str, object]) -> JsonDict:
    return {str(key): value for key, value in raw.items()}


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return _json_dict(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    return _json_dict(value) if isinstance(value, dict) else {}


def _dict_list_or_empty(value: object) -> JsonRows:
    return [_json_dict(x) for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _try_float(x: object) -> float | None:
    if x is None or x == "":
        return None
    try:
        if isinstance(x, str | bytes | bytearray):
            return float(x)
        if isinstance(x, SupportsFloat):
            return float(x)
        if isinstance(x, SupportsIndex):
            return float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _mean(arr: list[float]) -> float | None:
    if not arr:
        return None
    return float(statistics.mean(arr))


def _rate(arr: list[bool]) -> float | None:
    if not arr:
        return None
    return float(sum(1 for x in arr if x) / len(arr))


def _parse_window_ends_file(path: str) -> list[str]:
    p = Path(path)
    if not p.exists():
        raise RuntimeError(f"window_ends_file_missing:{path}")
    out: list[str] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        s = str(line).strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return out


def _pick_baseline(results: Sequence[Mapping[str, object]]) -> JsonDict | None:
    for r in results:
        c = _dict_or_empty(r.get("candidate"))
        if (
            _try_float(c.get("cash_shift")) == 0.0
            and _try_float(c.get("turnover_scale")) == 1.0
            and _try_float(c.get("entry_delta_shift")) == 0.0
        ):
            return _json_dict(r)
    return None


def _extract_candidate_metrics(row: Mapping[str, object] | None) -> JsonDict | None:
    if row is None:
        return None
    cand = _dict_or_empty(row.get("candidate"))
    mb = _dict_or_empty(row.get("metrics_basic"))
    ex = _dict_or_empty(row.get("execution_diagnostics"))
    cash = _dict_or_empty(ex.get("cash_utilization"))
    return {
        "candidate": {
            "cash_shift": _try_float(cand.get("cash_shift")),
            "turnover_scale": _try_float(cand.get("turnover_scale")),
            "entry_delta_shift": _try_float(cand.get("entry_delta_shift")),
        },
        "score": _try_float(row.get("score")),
        "metrics_basic": {
            "total_return": _try_float(mb.get("total_return")),
            "max_drawdown": _try_float(mb.get("max_drawdown")),
            "trade_count": _try_float(mb.get("trade_count")),
        },
        "cash_utilization": {
            "avg_cash_ratio": _try_float(cash.get("avg_cash_ratio")),
            "avg_invested_ratio": _try_float(cash.get("avg_invested_ratio")),
        },
        "turnover_ratio": _try_float(row.get("turnover_ratio")),
        "facts_only": True,
    }


def generate_trading_policy_tuning_batch_report(
    *,
    plan_root: str = "reports/position_sizing_mode_compare/plans_b",
    window_ends_file: str,
    horizon_trading_days: int = 60,
    cash_shift_options: str = "-0.05,0.0,0.05",
    turnover_scale_options: str = "0.8,1.0,1.2",
    entry_delta_shift_options: str = "-0.03,0.0,0.03",
    max_candidates: int = 27,
    out_last: str | None = None,
    out_hist_dir: str | None = None,
    out_one_dir: str | None = None,
    resume: bool = False,
    continue_on_error: bool = False,
    print_json: bool = False,
) -> JsonDict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-root", default="reports/position_sizing_mode_compare/plans_b", help="包含大量日度 plan 的根目录")
    ap.add_argument("--window-ends-file", required=True, help="每行一个 window_end（YYYY-MM-DD），支持 # 注释")
    ap.add_argument("--horizon-trading-days", type=int, default=60)
    ap.add_argument(
        "--cash-shift-options",
        default="-0.05,0.0,0.05",
        help="TradingPolicy 调参候选：cash_shift 列表（逗号分隔 float），例如 -0.05,0,0.05",
    )
    ap.add_argument(
        "--turnover-scale-options",
        default="0.8,1.0,1.2",
        help="TradingPolicy 调参候选：turnover_scale 列表（逗号分隔 float），例如 0.8,1.0,1.2",
    )
    ap.add_argument(
        "--entry-delta-shift-options",
        default="-0.03,0.0,0.03",
        help="TradingPolicy 调参候选：entry_delta_shift 列表（逗号分隔 float），例如 -0.03,0,0.03",
    )
    ap.add_argument("--max-candidates", type=int, default=27, help="最多候选数（用于 safety cap；<=0 则按 1 处理）")
    ap.add_argument(
        "--out-last",
        default=str(OUT_LAST).replace("\\", "/"),
        help="输出 SSOT（last）路径；默认会覆盖 runtime_data/trading_policy_tuning_batch_last.json",
    )
    ap.add_argument(
        "--out-hist-dir",
        default=str(OUT_HIST_DIR).replace("\\", "/"),
        help="输出 history 目录；默认 runtime_data/trading_policy_tuning_batch_history/",
    )
    ap.add_argument(
        "--out-one-dir",
        default=str(OUT_ONE_DIR).replace("\\", "/"),
        help="输出 one_history 目录（用于 resume/复用）；默认 runtime_data/trading_policy_tuning_one_history/",
    )
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--continue-on-error", action="store_true")
    ap.add_argument("--print-json", action="store_true", help="打印完整 batch JSON（调试用）")
    args = argparse.Namespace(
        plan_root=str(plan_root),
        window_ends_file=str(window_ends_file),
        horizon_trading_days=int(horizon_trading_days),
        cash_shift_options=str(cash_shift_options),
        turnover_scale_options=str(turnover_scale_options),
        entry_delta_shift_options=str(entry_delta_shift_options),
        max_candidates=int(max_candidates),
        out_last=str(out_last or str(OUT_LAST).replace("\\", "/")),
        out_hist_dir=str(out_hist_dir or str(OUT_HIST_DIR).replace("\\", "/")),
        out_one_dir=str(out_one_dir or str(OUT_ONE_DIR).replace("\\", "/")),
        resume=bool(resume),
        continue_on_error=bool(continue_on_error),
        print_json=bool(print_json),
    )

    window_ends = _parse_window_ends_file(str(args.window_ends_file))
    if not window_ends:
        raise RuntimeError("window_ends_empty")

    from zservices.trading.trading_plan_offline_evaluation_service import TradingPolicyTuningConfig, generate_trading_policy_tuning_report

    plan_root_path = str(args.plan_root)
    hz = int(args.horizon_trading_days)
    cash_shift_values = tuple(float(x.strip()) for x in str(args.cash_shift_options).split(",") if str(x).strip())
    turnover_scale_values = tuple(float(x.strip()) for x in str(args.turnover_scale_options).split(",") if str(x).strip())
    entry_delta_shift_values = tuple(float(x.strip()) for x in str(args.entry_delta_shift_options).split(",") if str(x).strip())
    tuning_cfg = TradingPolicyTuningConfig(
        horizon_trading_days=int(hz),
        cash_shift_options=cash_shift_values,
        turnover_scale_options=turnover_scale_values,
        entry_delta_shift_options=entry_delta_shift_values,
        max_candidates=int(max(1, int(args.max_candidates))),
    )

    out_last_path = Path(str(args.out_last))
    out_hist_path_dir = Path(str(args.out_hist_dir))
    out_one_path_dir = Path(str(args.out_one_dir))
    out_hist_path_dir.mkdir(parents=True, exist_ok=True)
    out_one_path_dir.mkdir(parents=True, exist_ok=True)

    batch_id = uuid.uuid4().hex[:8]
    started_at = _utc_now_iso()

    items: JsonRows = []
    d_ret: list[float] = []
    d_dd: list[float] = []
    d_cash: list[float] = []
    win_ret: list[bool] = []
    n_reused = 0

    for idx, we in enumerate(window_ends, start=1):
        we = str(we).strip()
        if not we:
            continue

        if bool(args.resume):
            hits = list(out_one_path_dir.glob(f"{we}_*_trading_policy_tuning_one.json"))
            if hits:
                hit = hits[-1]
                reused = _safe_read_json_dict(hit)
                if isinstance(reused, dict) and reused.get("schema_id") == "trading_policy_tuning_one_v1":
                    base_m = _dict_or_empty(reused.get("baseline")) or None
                    best_m = _dict_or_empty(reused.get("best")) or None
                    delta = _dict_or_empty(reused.get("delta_best_minus_baseline"))
                    dr = _try_float(delta.get("total_return"))
                    dd = _try_float(delta.get("max_drawdown"))
                    dc = _try_float(delta.get("avg_cash_ratio"))
                    items.append(
                        {
                            "window_end": we,
                            "status": "ok",
                            "reused": True,
                            "best": best_m,
                            "baseline": base_m,
                            "delta_total_return": dr,
                            "delta_max_drawdown": dd,
                            "delta_avg_cash_ratio": dc,
                            "hist_path": str(hit).replace("\\", "/"),
                        }
                    )
                    n_reused += 1
                    if dr is not None:
                        d_ret.append(float(dr))
                        win_ret.append(bool(float(dr) > 0))
                    if dd is not None:
                        d_dd.append(float(dd))
                    if dc is not None:
                        d_cash.append(float(dc))
                    LOGGER.info(
                        "batch_progress %s/%s window_end=%s action=reuse reason=resume_hit",
                        idx,
                        len(window_ends),
                        we,
                    )
                    continue

                items.append(
                    {
                        "window_end": we,
                        "status": "skipped",
                        "reason": "resume_hit_unreadable",
                        "hist_path": str(hit).replace("\\", "/"),
                    }
                )
                LOGGER.info(
                    "batch_progress %s/%s window_end=%s action=skip reason=resume_hit_unreadable",
                    idx,
                    len(window_ends),
                    we,
                )
                continue

        try:
            rep = generate_trading_policy_tuning_report(
                plan_root=plan_root_path,
                horizon_trading_days=hz,
                window_end=str(we),
                write=False,
                tuning=tuning_cfg,
            )
            results = _dict_list_or_empty(rep.get("results"))
            raw_best = rep.get("best")
            best = _json_dict(raw_best) if isinstance(raw_best, dict) else None
            baseline = _pick_baseline(results)

            best_m = _extract_candidate_metrics(best)
            base_m = _extract_candidate_metrics(baseline) if baseline is not None else None

            dr = None
            dd = None
            dc = None
            if best_m and base_m:
                best_metrics = _dict_or_empty(best_m.get("metrics_basic"))
                base_metrics = _dict_or_empty(base_m.get("metrics_basic"))
                best_cash = _dict_or_empty(best_m.get("cash_utilization"))
                base_cash = _dict_or_empty(base_m.get("cash_utilization"))
                br = _try_float(best_metrics.get("total_return"))
                ar = _try_float(base_metrics.get("total_return"))
                if br is not None and ar is not None:
                    dr = float(br - ar)

                bd = _try_float(best_metrics.get("max_drawdown"))
                ad = _try_float(base_metrics.get("max_drawdown"))
                if bd is not None and ad is not None:
                    dd = float(bd - ad)

                bc = _try_float(best_cash.get("avg_cash_ratio"))
                ac = _try_float(base_cash.get("avg_cash_ratio"))
                if bc is not None and ac is not None:
                    dc = float(bc - ac)

            one: JsonDict = {
                "schema_id": "trading_policy_tuning_one_v1",
                "generated_at": _utc_now_iso(),
                "facts_only": True,
                "inputs": {
                    "plan_root": plan_root_path,
                    "window_end": str(we),
                    "horizon_trading_days": int(hz),
                    "tuning_grid_options": {
                        "cash_shift_options": [float(x) for x in cash_shift_values],
                        "turnover_scale_options": [float(x) for x in turnover_scale_values],
                        "entry_delta_shift_options": [float(x) for x in entry_delta_shift_values],
                        "max_candidates": int(max(1, int(args.max_candidates))),
                    },
                },
                "status": str(rep.get("status") or "ok"),
                "tuning": {
                    "summary": rep.get("summary"),
                    "window_start": _dict_or_empty(rep.get("inputs")).get("window_start"),
                },
                "baseline": base_m,
                "best": best_m,
                "delta_best_minus_baseline": {"total_return": dr, "max_drawdown": dd, "avg_cash_ratio": dc},
            }
            one_path = out_one_path_dir / f"{we}_{batch_id}_trading_policy_tuning_one.json"
            _safe_write_json(one_path, one)

            items.append(
                {
                    "window_end": we,
                    "status": "ok",
                    "best": best_m,
                    "baseline": base_m,
                    "delta_total_return": dr,
                    "delta_max_drawdown": dd,
                    "delta_avg_cash_ratio": dc,
                    "hist_path": str(one_path).replace("\\", "/"),
                }
            )

            if dr is not None:
                d_ret.append(float(dr))
                win_ret.append(bool(float(dr) > 0))
            if dd is not None:
                d_dd.append(float(dd))
            if dc is not None:
                d_cash.append(float(dc))

            LOGGER.info(
                "batch_progress %s/%s window_end=%s action=run delta_return=%s",
                idx,
                len(window_ends),
                we,
                dr,
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            items.append({"window_end": we, "status": "error", "error": repr(exc)})
            LOGGER.exception(
                "batch_progress %s/%s window_end=%s action=error error=%r",
                idx,
                len(window_ends),
                we,
                exc,
            )
            if not bool(args.continue_on_error):
                raise

    ended_at = _utc_now_iso()
    batch: JsonDict = {
        "schema_id": "trading_policy_tuning_batch_v1",
        "batch_id": str(batch_id),
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "status": "ok" if all((x.get("status") in ("ok", "skipped")) for x in items) else "partial",
        "inputs": {
            "plan_root": plan_root_path,
            "window_ends": list(window_ends),
            "horizon_trading_days": int(hz),
            "tuning_grid_options": {
                "cash_shift_options": [float(x) for x in cash_shift_values],
                "turnover_scale_options": [float(x) for x in turnover_scale_values],
                "entry_delta_shift_options": [float(x) for x in entry_delta_shift_values],
                "max_candidates": int(max(1, int(args.max_candidates))),
            },
            "resume": bool(args.resume),
            "continue_on_error": bool(args.continue_on_error),
        },
        "timing": {"started_at_utc": started_at, "ended_at_utc": ended_at},
        "summary": {
            "n_total": int(len(window_ends)),
            "n_ok": int(sum(1 for x in items if x.get("status") == "ok")),
            "n_reused": int(n_reused),
            "n_skipped": int(sum(1 for x in items if x.get("status") == "skipped")),
            "n_error": int(sum(1 for x in items if x.get("status") == "error")),
            "mean_delta_total_return": _mean(d_ret),
            "win_rate_by_total_return": _rate(win_ret),
            "mean_delta_max_drawdown": _mean(d_dd),
            "mean_delta_avg_cash_ratio": _mean(d_cash),
        },
        "items": list(items),
        "notes": [
            "本 batch 为 facts-only 证据汇总：不修改生产参数/不写 paper_active。",
            "delta_* 为 best(按 composite score) 相对 baseline(0,1,0) 的差值。max_drawdown 通常为负数；delta<0 表示回撤更差。",
            "win_rate_by_total_return 的分母为 n_ok（只统计 ok 窗口；skipped/error 不计入胜率）。",
        ],
    }

    # Always write SSOT: this is monitoring-only and expected to be consumed by humans/tools.
    _safe_write_json(out_last_path, batch)
    hist_path = out_hist_path_dir / f"{batch_id}_trading_policy_tuning_batch.json"
    _safe_write_json(hist_path, batch)
    batch["artifacts"] = {
        "out_last": str(out_last_path).replace("\\", "/"),
        "out_hist": str(hist_path).replace("\\", "/"),
        "out_one_dir": str(out_one_path_dir).replace("\\", "/"),
    }

    if bool(args.print_json):
        sys.stdout.write(json.dumps(batch, ensure_ascii=False, indent=2) + "\n")
    else:
        summ = _dict_or_empty(batch.get("summary"))
        sys.stdout.write(
            " ".join(
                [
                    "trading_policy_tuning_batch_done",
                    f"n={summ.get('n_ok')}/{summ.get('n_total')}",
                    f"mean_delta_return={summ.get('mean_delta_total_return')}",
                    f"win_rate={summ.get('win_rate_by_total_return')}",
                    f"out_last={out_last_path.as_posix()}",
                ]
            )
            + "\n"
        )
    return batch


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-root", default="reports/position_sizing_mode_compare/plans_b", help="包含大量日度 plan 的根目录")
    ap.add_argument("--window-ends-file", required=True, help="每行一个 window_end（YYYY-MM-DD），支持 # 注释")
    ap.add_argument("--horizon-trading-days", type=int, default=60)
    ap.add_argument("--cash-shift-options", default="-0.05,0.0,0.05")
    ap.add_argument("--turnover-scale-options", default="0.8,1.0,1.2")
    ap.add_argument("--entry-delta-shift-options", default="-0.03,0.0,0.03")
    ap.add_argument("--max-candidates", type=int, default=27)
    ap.add_argument("--out-last", default=str(OUT_LAST).replace("\\", "/"))
    ap.add_argument("--out-hist-dir", default=str(OUT_HIST_DIR).replace("\\", "/"))
    ap.add_argument("--out-one-dir", default=str(OUT_ONE_DIR).replace("\\", "/"))
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--continue-on-error", action="store_true")
    ap.add_argument("--print-json", action="store_true")
    args = ap.parse_args()
    generate_trading_policy_tuning_batch_report(
        plan_root=str(args.plan_root),
        window_ends_file=str(args.window_ends_file),
        horizon_trading_days=int(args.horizon_trading_days),
        cash_shift_options=str(args.cash_shift_options),
        turnover_scale_options=str(args.turnover_scale_options),
        entry_delta_shift_options=str(args.entry_delta_shift_options),
        max_candidates=int(args.max_candidates),
        out_last=str(args.out_last),
        out_hist_dir=str(args.out_hist_dir),
        out_one_dir=str(args.out_one_dir),
        resume=bool(args.resume),
        continue_on_error=bool(args.continue_on_error),
        print_json=bool(args.print_json),
    )
    return 0


__all__ = [
    "RUNTIME_DIR",
    "OUT_LAST",
    "OUT_HIST_DIR",
    "OUT_ONE_DIR",
    "generate_trading_policy_tuning_batch_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
