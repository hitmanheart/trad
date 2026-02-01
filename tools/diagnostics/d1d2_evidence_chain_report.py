#!/usr/bin/env python3
"""
文件路径: tools/diagnostics/d1d2_evidence_chain_report.py
文件名: d1d2_evidence_chain_report.py
主要功能/职责: 生成 D1/D2 “证据链完整性”facts-only 报告（不跑回测、不下载数据）。

输出:
- runtime_data/d1d2_evidence_chain_last.json
- runtime_data/d1d2_evidence_chain_history/d1d2_evidence_chain_<ts>_<run_id>.json

报告聚合的 SSOT 证据包括:
- 选股快照: runtime_data/stock_selection_history/<as_of>_stock_selection_by_trader.json（含 universe_exclusions）
- 交易计划: reports/trader_plans/<as_of>/trading_plan_default.json（含 diagnostics.universe_exclusions / executable_orders.summary）
- 离线评估: runtime_data/trading_plan_offline_eval_last.json（含 inputs.plan_diagnostics_window_end）
"""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from zservices.trading.calendar_service import get_calendar_service

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "d1d2_evidence_chain_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "d1d2_evidence_chain_history"


def _utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _pick_latest_trading_day_dir(plan_root: Path) -> tuple[str | None, dict[str, Any]]:
    diag: dict[str, Any] = {"facts_only": True, "plan_root": str(plan_root.as_posix())}
    if not plan_root.exists():
        diag["status"] = "error"
        diag["reason"] = "plan_root_missing"
        return None, diag

    days: list[str] = []
    for p in plan_root.iterdir():
        if not p.is_dir():
            continue
        s = p.name.strip()
        if len(s) != 10:
            continue
        # naive ISO date check
        try:
            _ = datetime.fromisoformat(s)
        except Exception:
            continue
        days.append(s)
    days = sorted(days)
    diag["available_days"] = list(days[-10:])

    if not days:
        diag["status"] = "error"
        diag["reason"] = "no_plan_day_dirs"
        return None, diag

    requested = days[-1]
    diag["requested_latest_dir_day"] = requested

    try:
        cal = get_calendar_service()
    except Exception as exc:
        diag["status"] = "fallback"
        diag["reason"] = f"calendar_unavailable:{exc}"
        return requested, diag

    for d in reversed(days):
        try:
            if cal.is_trading_day(d):
                diag["status"] = "success"
                diag["reason"] = "latest_trading_day_in_dirs"
                diag["resolved_window_end_day"] = d
                return d, diag
        except Exception:
            continue

    diag["status"] = "fallback"
    diag["reason"] = "no_trading_day_confirmed_in_dirs"
    diag["resolved_window_end_day"] = requested
    return requested, diag


def _shrink_dict(d: dict[str, Any], *, keys: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in keys:
        if k in d:
            out[k] = d.get(k)
    return out


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="D1/D2 evidence chain facts-only report")
    p.add_argument(
        "--plan-root",
        default="reports/trader_plans",
        help="Plan root directory containing YYYY-MM-DD subdirs (default: reports/trader_plans)",
    )
    p.add_argument(
        "--offline-eval-last",
        default=str((Path("runtime_data") / "trading_plan_offline_eval_last.json").as_posix()),
        help="Offline-eval last json path (default: runtime_data/trading_plan_offline_eval_last.json)",
    )
    p.add_argument(
        "--as-of-date",
        default="",
        help="Explicit as_of_date (YYYY-MM-DD). If omitted, resolve from plan-root dirs and trading calendar.",
    )
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    plan_root = Path(str(args.plan_root))
    offline_path = Path(str(args.offline_eval_last))
    as_of_arg = str(args.as_of_date or "").strip()
    if as_of_arg:
        as_of = as_of_arg
        res_diag = {
            "facts_only": True,
            "plan_root": str(plan_root.as_posix()),
            "status": "explicit",
            "reason": "as_of_date_cli",
            "resolved_window_end_day": as_of,
        }
    else:
        as_of, res_diag = _pick_latest_trading_day_dir(plan_root)

    run_id = uuid.uuid4().hex[:12]
    payload: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "resolution": res_diag,
        "as_of_date": as_of,
        "evidence": {},
        "checks": {},
    }

    if not as_of:
        payload["checks"] = {"status": "error", "reason": "no_as_of_date"}
        _write(payload)
        return 1

    # --- selection snapshot ---
    snap_path = Path("runtime_data") / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json"
    snap = _try_read_json_dict(snap_path)
    if isinstance(snap, dict):
        ue = snap.get("universe_exclusions") if isinstance(snap.get("universe_exclusions"), dict) else None
        payload["evidence"]["stock_selection_snapshot"] = {
            "path": str(snap_path.as_posix()),
            "has_universe_exclusions": bool(isinstance(ue, dict)),
            "universe_exclusions": _shrink_dict(ue or {}, keys=("status", "excluded_total", "kept", "universe_size", "excluded_by_reason")),
        }
    else:
        payload["evidence"]["stock_selection_snapshot"] = {"path": str(snap_path.as_posix()), "missing": True}

    # --- plan artifact ---
    plan_path = plan_root / as_of / "trading_plan_default.json"
    plan = _try_read_json_dict(plan_path)
    if isinstance(plan, dict):
        diag = plan.get("diagnostics") if isinstance(plan.get("diagnostics"), dict) else {}
        ue2 = diag.get("universe_exclusions") if isinstance(diag.get("universe_exclusions"), dict) else None
        eo = diag.get("executable_orders") if isinstance(diag.get("executable_orders"), dict) else {}
        summ = eo.get("summary") if isinstance(eo.get("summary"), dict) else None
        payload["evidence"]["trading_plan_default"] = {
            "path": str(plan_path.as_posix()),
            "diagnostics": {
                "has_universe_exclusions": bool(isinstance(ue2, dict)),
                "universe_exclusions": _shrink_dict(ue2 or {}, keys=("status", "excluded_total", "kept", "universe_size", "excluded_by_reason")),
                "executable_orders": {
                    "status": eo.get("status"),
                    "reason": eo.get("reason"),
                    "has_summary": bool(isinstance(summ, dict)),
                    "summary": _shrink_dict(summ or {}, keys=("status", "reason_code", "order_count", "missing_price_count", "buy_order_count", "sell_order_count")),
                },
            },
        }
    else:
        payload["evidence"]["trading_plan_default"] = {"path": str(plan_path.as_posix()), "missing": True}

    # --- offline eval last ---
    off = _try_read_json_dict(offline_path)
    if isinstance(off, dict):
        inputs = off.get("inputs") if isinstance(off.get("inputs"), dict) else {}
        pd = inputs.get("plan_diagnostics_window_end") if isinstance(inputs.get("plan_diagnostics_window_end"), dict) else {}
        payload["evidence"]["offline_eval_last"] = {
            "path": str(offline_path.as_posix()),
            "window_end": off.get("window_end"),
            "has_plan_diagnostics_window_end": bool(pd),
            "plan_root": inputs.get("plan_root") if isinstance(inputs, dict) else None,
            "window_end_resolution": inputs.get("window_end_resolution") if isinstance(inputs, dict) else None,
        }
    else:
        payload["evidence"]["offline_eval_last"] = {"path": str(offline_path.as_posix()), "missing": True}

    # --- checks ---
    checks: dict[str, Any] = {"status": "success"}
    checks["plan_exists"] = bool(isinstance(plan, dict))
    checks["snapshot_exists"] = bool(isinstance(snap, dict))
    checks["offline_eval_exists"] = bool(isinstance(off, dict))
    checks["plan_diag_has_universe_exclusions"] = bool(isinstance(((plan or {}).get("diagnostics") or {}).get("universe_exclusions"), dict))
    eo = (((plan or {}).get("diagnostics") or {}).get("executable_orders") or {})
    checks["plan_diag_exec_has_summary"] = bool(isinstance(eo, dict) and isinstance(eo.get("summary"), dict))
    payload["checks"] = checks

    _write(payload)
    print("d1d2_evidence_chain_report ok")
    print(f"as_of_date {as_of}")
    print(f"wrote {OUT_LAST}")
    return 0


def _write(payload: dict[str, Any]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    OUT_LAST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    run_id = str(payload.get("run_id") or "noid")
    (OUT_HIST_DIR / f"d1d2_evidence_chain_{ts}_{run_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())
