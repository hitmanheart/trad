"""
文件路径：tools/audit_trading_plan_exposure.py
文件名：audit_trading_plan_exposure.py
主要功能/职责：审计近 N 个交易日的 default/team plan 与 MarketEnv/TradingPolicy 的一致性（facts-only）。

目标（赚钱语义、避免误导）：
- 轻仓/空仓在熊市/高风险/缺好标的时可能是正确行为，本工具不把“现金多”默认当成错误；
- 仅输出可行动的异常样例：例如 risk_level=high 但 plan_sum_target_position 持续接近满仓。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _sum_target_position(signals: Any) -> float:
    if not isinstance(signals, list):
        return 0.0
    s = 0.0
    for row in signals:
        if not isinstance(row, dict):
            continue
        try:
            v = float(row.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
            v = 0.0
        if v > 0.0:
            s += v
    return float(s)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _extract_market_env(diagnostics: dict[str, Any]) -> dict[str, Any]:
    me = _as_dict(diagnostics.get("market_env"))
    return {
        "status": str(me.get("status") or "").strip().lower() or "unknown",
        "as_of_date": me.get("as_of_date"),
        "index_symbol": me.get("index_symbol"),
        "environment": me.get("environment"),
        "trend_direction": me.get("trend_direction"),
        "volatility_state": me.get("volatility_state"),
        "confidence": me.get("confidence"),
        "risk_level": me.get("risk_level"),
        "reason": me.get("reason"),
        "warnings": me.get("warnings") if isinstance(me.get("warnings"), list) else None,
    }


def _extract_trading_policy(diagnostics: dict[str, Any]) -> dict[str, Any]:
    pol = _as_dict(diagnostics.get("trading_policy"))
    budgets = _as_dict(pol.get("budgets"))
    return {
        "status": str(pol.get("status") or "").strip().lower() or "unknown",
        "policy_version": pol.get("policy_version"),
        "risk_level": pol.get("risk_level"),
        "target_cash_ratio": budgets.get("target_cash_ratio"),
        "max_daily_turnover_buy": budgets.get("max_daily_turnover_buy"),
        "max_daily_turnover_sell": budgets.get("max_daily_turnover_sell"),
    }


def _derive_trading_policy_from_market_env(
    *,
    market_env: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Derive TradingPolicy params deterministically (facts-only), without mutating plan files."""
    diag: dict[str, Any] = {"status": "skipped"}
    if not isinstance(market_env, dict) or not market_env:
        diag["reason"] = "market_env_missing"
        return None, diag

    try:
        from zservices.trading.trading_policy_service import derive_policy_params

        params, pol_diag, _cfg = derive_policy_params(market_env_evidence=dict(market_env))
        derived = {
            "status": "success",
            "policy_version": str(params.policy_version),
            "risk_level": str(params.risk_level),
            "target_cash_ratio": float(params.target_cash_ratio),
            "max_daily_turnover_buy": float(params.max_daily_turnover_buy),
            "max_daily_turnover_sell": float(params.max_daily_turnover_sell),
            "entry_delta_score": float(params.entry_delta_score),
            "facts_only": True,
            "source": "derived_from_market_env+config(system/trading_policy_config.json)",
        }
        diag = {"status": "success", "derive_diag": dict(pol_diag)}
        return derived, diag
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError) as exc:
        diag = {"status": "failed", "reason": str(exc)}
        return None, diag


def audit_trading_plan_exposure(
    *,
    plan_root: str,
    days: int,
    warn_high_risk_full_exposure_threshold: float,
) -> dict[str, Any]:
    root = Path(plan_root)
    if not root.exists():
        raise RuntimeError(f"plan_root not found: {root}")

    # Only consider days that have default plan (team plan). This keeps semantics clean.
    day_dirs: list[Path] = []
    for p in sorted([x for x in root.iterdir() if x.is_dir()]):
        if resolve_current_formal_team_plan_path(p) is not None:
            day_dirs.append(p)

    if not day_dirs:
        raise RuntimeError("no_default_plan_days_found")

    day_dirs = day_dirs[-int(max(1, days)) :]

    rows: list[dict[str, Any]] = []
    high_risk_full_exposure: list[dict[str, Any]] = []
    missing_policy_days: list[str] = []
    embedded_policy_days: list[str] = []
    derived_policy_days: list[str] = []
    policy_unavailable_days: list[str] = []
    missing_market_env_days: list[str] = []

    for ddir in day_dirs:
        day = ddir.name
        plan_path = resolve_current_formal_team_plan_path(ddir)
        payload = _try_read_json_dict(plan_path) if isinstance(plan_path, Path) else None
        payload = payload or {}
        diagnostics = _as_dict(payload.get("diagnostics"))
        me = _extract_market_env(diagnostics)
        pol = _extract_trading_policy(diagnostics)
        s = _sum_target_position(payload.get("signals"))

        # Policy coverage: prefer embedded facts; if missing/invalid, derive deterministically for audit only.
        pol_source = "embedded" if str(pol.get("status") or "") == "success" else "missing"
        pol_effective = dict(pol)
        pol_derive_diag: dict[str, Any] | None = None
        if pol_source != "embedded":
            if str(me.get("status") or "") == "success":
                derived, ddiag = _derive_trading_policy_from_market_env(market_env=me)
                pol_derive_diag = dict(ddiag)
                if isinstance(derived, dict) and str(derived.get("status") or "") == "success":
                    pol_effective = dict(derived)
                    pol_source = "derived"
            else:
                missing_market_env_days.append(str(day))
                pol_source = "unavailable"

        row = {
            "as_of_date": str(day),
            "plan_sum_target_position": float(s),
            "plan_signal_count": int(len(payload.get("signals") or []) if isinstance(payload.get("signals"), list) else 0),
            "market_env": dict(me),
            "trading_policy": dict(pol_effective),
            "trading_policy_source": str(pol_source),
            "trading_policy_derive_diag": dict(pol_derive_diag) if isinstance(pol_derive_diag, dict) else None,
            "facts_only": True,
        }
        rows.append(row)

        if str(pol_source) == "embedded":
            embedded_policy_days.append(str(day))
        elif str(pol_source) == "derived":
            derived_policy_days.append(str(day))
        elif str(pol_source) == "unavailable":
            policy_unavailable_days.append(str(day))
        else:
            missing_policy_days.append(str(day))

        # Only flag as "need attention" when the policy/evidence explicitly says high risk,
        # and the plan is near full exposure. This is not always wrong, but should be reviewable.
        risk = str(pol_effective.get("risk_level") or me.get("risk_level") or "").strip().lower()
        if risk == "high" and float(s) >= float(warn_high_risk_full_exposure_threshold):
            high_risk_full_exposure.append(
                {
                    "as_of_date": str(day),
                    "risk_level": str(risk),
                    "plan_sum_target_position": float(s),
                    "environment": me.get("environment"),
                    "confidence": me.get("confidence"),
                }
            )

    return {
        "facts_only": True,
        "generated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "inputs": {
            "plan_root": str(root).replace("\\", "/"),
            "days": int(len(day_dirs)),
            "warn_high_risk_full_exposure_threshold": float(warn_high_risk_full_exposure_threshold),
        },
        "counts": {
            "days_scanned": int(len(rows)),
            "days_policy_embedded_success": int(len(embedded_policy_days)),
            "days_policy_derived": int(len(derived_policy_days)),
            "days_policy_unavailable": int(len(policy_unavailable_days)),
            "days_policy_missing_or_invalid": int(len(missing_policy_days)),
            "days_missing_market_env_for_derivation": int(len(missing_market_env_days)),
            "high_risk_full_exposure_days": int(len(high_risk_full_exposure)),
        },
        "high_risk_full_exposure_sample": list(high_risk_full_exposure[:10]),
        "missing_trading_policy_days_sample": list(missing_policy_days[:10]),
        "derived_policy_days_sample": list(derived_policy_days[:10]),
        "policy_unavailable_days_sample": list(policy_unavailable_days[:10]),
        "rows": rows,
    }


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--days", type=int, default=20)
    parser.add_argument("--warn-high-risk-full-exposure-threshold", type=float, default=0.85)
    parser.add_argument("--write-ssot", action="store_true", help="write runtime_data/audits/*.json")
    args = parser.parse_args()

    out = audit_trading_plan_exposure(
        plan_root=str(args.plan_root),
        days=int(args.days),
        warn_high_risk_full_exposure_threshold=float(args.warn_high_risk_full_exposure_threshold),
    )

    counts = _as_dict(out.get("counts"))
    print(
        "[audit_trading_plan_exposure] "
        f"days={counts.get('days_scanned')} "
        f"policy_embedded={counts.get('days_policy_embedded_success')} "
        f"policy_derived={counts.get('days_policy_derived')} "
        f"policy_unavailable={counts.get('days_policy_unavailable')} "
        f"high_risk_full_exposure={counts.get('high_risk_full_exposure_days')}"
    )

    if args.write_ssot:
        rt = Path("runtime_data") / "audits"
        last = rt / "trading_plan_exposure_audit_last.json"
        run_id = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        hist = rt / "trading_plan_exposure_audit_history" / f"{run_id}.json"
        _safe_write_json(last, out)
        _safe_write_json(hist, out)
        print(f"[ssot] last={last.as_posix()}")
        print(f"[ssot] history={hist.as_posix()}")


if __name__ == "__main__":
    main()
