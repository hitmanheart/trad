"""
File: tools/checks/run_trading_plan_risk_obs.py
Purpose:
- Generate trading_plan artifacts in an isolated output dir while injecting an
  account_config derived from a manual ledger (SSOT-style), so we can observe:
  - whether risk_hard_limits is computed and recorded
  - whether risk_blocked behaves as expected

This is a convenience tool for operators/developers. It is safe to run multiple
times; it writes only under:
- runtime_data/test_unified/*
- reports/trader_plans_risk_obs/*
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

PROTECTED_OUTPUT_ROOTS: tuple[tuple[str, Path], ...] = (
    ("formal_trading_plan_root", Path("reports/trader_plans")),
    ("formal_accounting_root", Path("runtime_data/accounting")),
)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise SystemExit(f"json_object_expected:{path}")
    return obj


def _resolve_for_guard(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def _path_is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _display_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _reject_protected_out_root(out_root: Path) -> None:
    resolved_out_root = _resolve_for_guard(out_root)
    for protected_name, protected_root in PROTECTED_OUTPUT_ROOTS:
        resolved_protected_root = _resolve_for_guard(protected_root)
        if resolved_out_root == resolved_protected_root or _path_is_relative_to(resolved_out_root, resolved_protected_root):
            raise SystemExit(
                "trading_plan_risk_obs_out_root_points_to_formal_root:"
                f"parameter=out_root:"
                f"protected_root={protected_name}:"
                f"out_root={_display_path(out_root)}"
            )


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate isolated trading plans with injected account_config (risk obs).")
    ap.add_argument("--as-of-date", default="2026-01-16", help="As-of date (YYYY-MM-DD).")
    ap.add_argument(
        "--selection-history-path",
        default="runtime_data/stock_selection_history/2026-01-16_stock_selection_by_trader.json",
        help="Path to stock selection snapshot (history) JSON.",
    )
    ap.add_argument(
        "--selection-latest-path",
        default="runtime_data/stock_selection_by_trader.json",
        help="Path to stock selection snapshot (latest) JSON.",
    )
    ap.add_argument(
        "--out-root",
        default="reports/trader_plans_risk_obs",
        help="Output root directory for risk observation plans.",
    )
    ap.add_argument(
        "--run-id",
        default=None,
        help="Optional run id. When omitted, a random id is used to avoid state carry-over.",
    )
    ap.add_argument(
        "--initial-cash",
        type=float,
        default=100000.0,
        help="Initial cash used for the manual ledger (deposit).",
    )
    ap.add_argument(
        "--withdraw",
        type=float,
        default=20000.0,
        help="Withdraw amount to simulate a same-day loss (used in the second run).",
    )
    args = ap.parse_args()

    as_of_date = str(args.as_of_date)
    out_root = Path(str(args.out_root))
    _reject_protected_out_root(out_root)
    out_ok = out_root / as_of_date / "ok"
    out_loss = out_root / as_of_date / "loss"
    run_id = str(args.run_id) if args.run_id else uuid.uuid4().hex[:8]

    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
    from zservices.trading import trading_plan_generation_service as gen
    from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path

    # Isolated SSOT base dir (avoid polluting runtime_data/accounting).
    # Use a unique run_id to avoid state carry-over across multiple runs.
    base_dir = Path("runtime_data") / "test_unified" / "accounting_risk_obs" / as_of_date / run_id
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snap_paths = AccountSnapshotPaths(base_dir=base_dir)
    snap_svc = AccountSnapshotService(ledger=ledger, snapshot_paths=snap_paths, timezone="Asia/Shanghai")

    # Build plan_inputs with snapshot pointers (SSOT).
    plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {
                    "runtime_history": str(args.selection_history_path),
                    "runtime_latest": str(args.selection_latest_path),
                }
            }
        }
    }

    # 1) OK run: deposit only.
    ledger.append_event(
        {
            "event_id": f"risk_obs_deposit_{as_of_date}",
            "event_time": f"{as_of_date}T09:00:00",
            "type": "deposit",
            "payload": {"amount": float(args.initial_cash)},
        }
    )
    account_config_ok = snap_svc.try_build_account_config(as_of_date=as_of_date)
    if not isinstance(account_config_ok, dict):
        raise SystemExit("failed to build account_config for ok run")

    gen.generate_trading_plan_for_date(
        as_of_date=as_of_date,
        trader_types=None,
        account_config=account_config_ok,
        output_dir=str(out_ok),
        plan_inputs=plan_inputs,
        config=gen.TradingPlanGenerationConfig(enable_offline_eval_weights=False),
        prefer_governed_output=False,
    )

    # 2) Loss run: same-day withdraw (day_start stays at first snapshot value).
    ledger.append_event(
        {
            "event_id": f"risk_obs_withdraw_{as_of_date}",
            "event_time": f"{as_of_date}T14:00:00",
            "type": "withdraw",
            "payload": {"amount": float(args.withdraw)},
        }
    )
    account_config_loss = snap_svc.try_build_account_config(as_of_date=as_of_date)
    if not isinstance(account_config_loss, dict):
        raise SystemExit("failed to build account_config for loss run")

    gen.generate_trading_plan_for_date(
        as_of_date=as_of_date,
        trader_types=None,
        account_config=account_config_loss,
        output_dir=str(out_loss),
        plan_inputs=plan_inputs,
        config=gen.TradingPlanGenerationConfig(enable_offline_eval_weights=False),
        prefer_governed_output=False,
    )

    # Emit a minimal summary JSON (facts-only).
    ok_plan_path = resolve_current_formal_team_plan_path(out_ok) or (out_ok / "trading_plan_final.json")
    loss_plan_path = resolve_current_formal_team_plan_path(out_loss) or (out_loss / "trading_plan_final.json")
    ok_plan = _load_json(ok_plan_path)
    loss_plan = _load_json(loss_plan_path)

    def _rh(doc: dict[str, Any]) -> dict[str, Any] | None:
        diag = _dict_or_empty(doc.get("diagnostics"))
        port = _dict_or_empty(diag.get("portfolio"))
        rh = port.get("risk_hard_limits")
        return rh if isinstance(rh, dict) else None

    def _rr(doc: dict[str, Any]) -> dict[str, Any] | None:
        diag = _dict_or_empty(doc.get("diagnostics"))
        rr = diag.get("risk_recommendations")
        return rr if isinstance(rr, dict) else None

    ok_trading_plan = _dict_or_empty(ok_plan.get("trading_plan"))
    loss_trading_plan = _dict_or_empty(loss_plan.get("trading_plan"))
    summary: dict[str, Any] = {
        "as_of_date": as_of_date,
        "run_id": run_id,
        "out_ok": str(out_ok),
        "out_loss": str(out_loss),
        "ok": {
            "trading_plan_status": ok_trading_plan.get("status"),
            "risk_hard_limits": _rh(ok_plan),
            "risk_recommendations": _rr(ok_plan),
        },
        "loss": {
            "trading_plan_status": loss_trading_plan.get("status"),
            "risk_hard_limits": _rh(loss_plan),
            "risk_recommendations": _rr(loss_plan),
        },
    }
    _write_json(out_root / as_of_date / "risk_obs_summary_last.json", summary)
    _write_json(out_root / as_of_date / f"risk_obs_summary_{run_id}.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
