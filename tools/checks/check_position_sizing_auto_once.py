"""
文件路径：tools/checks/check_position_sizing_auto_once.py
文件名：check_position_sizing_auto_once.py
文件职责：
- 生成"单日隔离交易计划"，验证 PositionSizing 在 mode_requested=auto 下是否按 policy SSOT 选择 bayes_kelly，
  并且 diagnostics 里可解释、可追溯（facts-only，不改生产配置）。
- 注意：这是一条显式 `auto` 验证工具，不代表当前正式默认已经启用 `auto/Bayes`。

我们想做什么（目标）：
- 在真正上线前，用一次性工具把"auto 选择 + 实际生效模式"验收清楚。

为什么要做（贴近炒股赚钱）：
- bayes_kelly 是否更赚钱，最后必须落到"今天实际计划用的是什么仓位模式"，否则再多回测也可能没用到。

做完如何判断有没有用（验收）：
- 输出 JSON 摘要中：mode_requested=auto、mode_effective=bayes_kelly（或明确写出降级原因），并给出 policy 的数字化理由。
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig, generate_trading_plan_for_date
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path

PROTECTED_OUTPUT_ROOTS: tuple[tuple[str, Path], ...] = (
    ("formal_trading_plan_root", Path("reports/trader_plans")),
    ("formal_accounting_root", Path("runtime_data/accounting")),
)


def _load_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise SystemExit(f"json_object_expected:{path}")
    return obj


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
                "position_sizing_auto_check_out_root_points_to_formal_root:"
                f"parameter=out_root:"
                f"protected_root={protected_name}:"
                f"out_root={_display_path(out_root)}"
            )


def main() -> int:
    ap = argparse.ArgumentParser(description="Check PositionSizing auto-mode selection on one as_of_date (facts-only).")
    ap.add_argument("--as-of-date", required=True, help="YYYY-MM-DD")
    ap.add_argument(
        "--selection-snapshot-path",
        required=True,
        help="runtime_data/stock_selection_history/<YYYY-MM-DD>_stock_selection_by_trader.json",
    )
    ap.add_argument(
        "--out-root",
        default="reports/verify_position_sizing_auto",
        help="Isolated output root (default: reports/verify_position_sizing_auto)",
    )
    ap.add_argument("--apply-mode", default="enforce", help="shadow|enforce")
    ap.add_argument("--print-json", action="store_true", help="Print full summary JSON")
    args = ap.parse_args()

    as_of = str(args.as_of_date).strip()
    snap = Path(str(args.selection_snapshot_path))
    if not snap.exists():
        raise SystemExit(f"snapshot_not_found:{snap}")

    out_root = Path(str(args.out_root))
    _reject_protected_out_root(out_root)
    run_id = uuid.uuid4().hex[:8]
    out_dir = out_root / as_of / run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    plan_inputs = {
        "default": {
            "as_of_date": as_of,
            "trader_type": None,
            "candidate_pool": {
                "stock_selection_snapshot_paths": {
                    "runtime_history": str(snap).replace("\\", "/"),
                    "runtime_latest": str(snap).replace("\\", "/"),
                }
            },
        }
    }

    generate_trading_plan_for_date(
        as_of_date=as_of,
        trader_types=None,
        account_config={},
        output_dir=str(out_dir).replace("\\", "/"),
        plan_inputs=plan_inputs,
        config=TradingPlanGenerationConfig(
            local_market_data_max_behind_symbols=10,
            position_sizing_mode_requested_override="auto",
            position_sizing_apply_mode_requested_override=str(args.apply_mode).strip().lower(),
            position_sizing_candidate_behavior_allowed_override=True,
            exit_policy_apply_mode_requested_override="off",
        ),
        prefer_governed_output=False,
    )

    plan_path = resolve_current_formal_team_plan_path(out_dir) or (out_dir / "trading_plan_final.json")
    doc = _load_json(plan_path)
    diag = _dict_or_empty(doc.get("diagnostics"))
    ps = _dict_or_empty(diag.get("position_sizing"))
    ps_inputs = _dict_or_empty(ps.get("inputs"))
    trading_plan = _dict_or_empty(doc.get("trading_plan"))
    position_sizing_summary: dict[str, Any] = {
        "mode_requested": ps.get("mode_requested"),
        "mode_effective": ps.get("mode_effective"),
        "apply_mode_effective": ps.get("apply_mode_effective"),
        "status": ps.get("status"),
        "reason": ps.get("reason"),
        "mode_policy_status": ps_inputs.get("mode_policy_status"),
        "mode_policy_mode_selected": ps_inputs.get("mode_policy_mode_selected"),
        "mode_policy_reason": ps_inputs.get("mode_policy_reason"),
    }

    summary: dict[str, Any] = {
        "as_of_date": as_of,
        "run_id": run_id,
        "out_dir": str(out_dir).replace("\\", "/"),
        "plan_path": str(plan_path).replace("\\", "/"),
        "position_sizing": position_sizing_summary,
        "signals_count": len(doc.get("signals") or []) if isinstance(doc.get("signals"), list) else None,
        "trading_plan_status": trading_plan.get("status"),
    }

    _write_json(out_root / as_of / "verify_position_sizing_auto_last.json", summary)
    _write_json(out_root / as_of / f"verify_position_sizing_auto_{run_id}.json", summary)

    if bool(args.print_json):
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            "check_position_sizing_auto_done",
            f"as_of_date={as_of}",
            f"signals={summary.get('signals_count')}",
            f"mode_requested={position_sizing_summary.get('mode_requested')}",
            f"mode_effective={position_sizing_summary.get('mode_effective')}",
            f"policy_selected={position_sizing_summary.get('mode_policy_mode_selected')}",
            f"status={position_sizing_summary.get('status')}",
            f"reason={position_sizing_summary.get('reason')}",
            f"out_dir={summary.get('out_dir')}",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
