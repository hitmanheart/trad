"""
文件路径: zservices/preflight/d1d2_evidence_chain_service.py
文件名: d1d2_evidence_chain_service.py
主要功能/职责:
- 生成 D1/D2 "证据链完整性" facts-only 报告（不跑回测、不下载数据）。
- 供调度器/工具脚本复用：同一份逻辑，避免脑裂。

输出（write=True 时）:
- runtime_data/d1d2_evidence_chain_last.json
- runtime_data/d1d2_evidence_chain_history/d1d2_evidence_chain_<ts>_<run_id>.json
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import TypedDict

from share.utils.utc_time import utc_now
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_shared import (
    resolve_current_formal_team_plan_path,
)

RUNTIME_DIR = Path("runtime_data")
_STOCK_SELECTION_HISTORY_DIR = "stock_selection_history"
OUT_LAST = RUNTIME_DIR / "d1d2_evidence_chain_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "d1d2_evidence_chain_history"

# 硬失败（fail-fast）要求：缺失任一项都可能污染后续 SSOT/评估结论。
HARD_REQUIRED_CHECKS: tuple[str, ...] = (
    "plan_exists",
    "snapshot_exists",
    "plan_diag_has_universe_exclusions",
    "plan_diag_exec_has_summary",
    # D2: 成本口径必须可追溯（否则评估/晋升/调参会"口径不一致"且难以解释）。
    "plan_metadata_has_cost_model",
    "plan_cost_model_has_transaction_cost_rate",
)

# 软失败（warning）要求：周度证据不应在每日强制存在。
SOFT_OPTIONAL_CHECKS: tuple[str, ...] = ("offline_eval_exists",)


JsonObject = dict[str, object]


class D1D2EvidenceChainReport(TypedDict):
    run_id: str
    generated_at: str
    facts_only: bool
    resolution: JsonObject
    as_of_date: str | None
    evidence: dict[str, JsonObject]
    checks: JsonObject


class D1D2EvidenceChainIssueSummary(TypedDict):
    hard_failed: bool
    hard_missing: list[str]
    warnings: list[str]
    as_of_date: object
    output_path: str


def _utc_now_iso() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _try_read_json_dict(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _dict_or_empty(value: object) -> JsonObject:
    return dict(value) if isinstance(value, dict) else {}


def _shrink_dict(d: Mapping[str, object], *, keys: tuple[str, ...]) -> JsonObject:
    out: JsonObject = {}
    for k in keys:
        if k in d:
            out[k] = d.get(k)
    return out


def _pick_latest_trading_day_dir(plan_root: Path) -> tuple[str | None, JsonObject]:
    diag: JsonObject = {"facts_only": True, "plan_root": str(plan_root.as_posix())}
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
        try:
            _ = datetime.fromisoformat(s)
        except ValueError:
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
    except (ImportError, AttributeError, RuntimeError) as exc:
        diag["status"] = "degraded_read"
        diag["reason"] = f"calendar_unavailable:{exc}"
        diag["business_read"] = "交易日历服务不可用；当前只回退到目录最新日做只读检查，不代表正式窗口解析正确。"
        return requested, diag

    for d in reversed(days):
        try:
            if cal.is_trading_day(d):
                diag["status"] = "success"
                diag["reason"] = "latest_trading_day_in_dirs"
                diag["resolved_window_end_day"] = d
                return d, diag
        except (AttributeError, TypeError, ValueError):
            continue

    diag["status"] = "degraded_read"
    diag["reason"] = "no_trading_day_confirmed_in_dirs"
    diag["resolved_window_end_day"] = requested
    diag["business_read"] = "目录里未确认到交易日；当前只按最新目录做只读检查，不代表正式窗口解析正确。"
    return requested, diag


def _resolve_as_of_date(*, plan_root: Path, as_of_date: str | None) -> tuple[str | None, JsonObject]:
    """解析有效 as_of_date。

    规则（保守，避免周末/节假日 UI 触发导致误报）：
    - 如果显式传入 as_of_date 且它是交易日：直接使用（缺计划应 hard-fail）。
    - 如果显式传入 as_of_date 但它不是交易日：回退到 plan_root 中的最新交易日目录。
    - 如果未传入：从 plan_root 目录解析最新交易日目录。
    """
    as_of_arg = str(as_of_date or "").strip()
    if not as_of_arg:
        return _pick_latest_trading_day_dir(plan_root)

    # 仅当能确认"非交易日"时回退；否则保守使用显式值。
    try:
        cal = get_calendar_service()
        if not cal.is_trading_day(as_of_arg):
            resolved, inner_diag = _pick_latest_trading_day_dir(plan_root)
            diag2: JsonObject = {
                "facts_only": True,
                "plan_root": str(plan_root.as_posix()),
                "status": "degraded_read_from_explicit_non_trading_day",
                "reason": "explicit_as_of_is_non_trading_day",
                "requested_as_of_date": as_of_arg,
                "resolved_window_end_day": resolved,
                "business_read": "显式 as_of_date 不是交易日；当前只回退到目录最新交易日做只读检查，不代表正式窗口已自动纠正。",
                "inner": inner_diag,
            }
            return resolved, diag2
    except (ImportError, AttributeError, RuntimeError):
        pass

    diag: JsonObject = {
        "facts_only": True,
        "plan_root": str(plan_root.as_posix()),
        "status": "explicit",
        "reason": "as_of_date",
        "resolved_window_end_day": as_of_arg,
    }
    return as_of_arg, diag


def _write_report(payload: D1D2EvidenceChainReport) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    OUT_LAST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ts = utc_now().strftime("%Y%m%d_%H%M%S")
    run_id = str(payload.get("run_id") or "noid")
    (OUT_HIST_DIR / f"d1d2_evidence_chain_{ts}_{run_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def generate_d1d2_evidence_chain_report(
    *,
    plan_root: str = "reports/trader_plans",
    offline_eval_last: str | None = None,
    as_of_date: str | None = None,
    write: bool = True,
) -> D1D2EvidenceChainReport:
    """生成 D1/D2 facts-only 证据链报告。

    注意：
    - 不触发数据下载/回测；
    - 仅读取 SSOT 文件并输出 facts-only 诊断。
    """
    plan_root_p = Path(str(plan_root))

    as_of, res_diag = _resolve_as_of_date(plan_root=plan_root_p, as_of_date=as_of_date)
    offline_source: JsonObject = {}
    configured_offline_path = str(offline_eval_last or "").strip()
    offline_path: Path | None = Path(configured_offline_path) if configured_offline_path else None
    offline_payload: JsonObject | None = None
    current_resolver_used = False
    if offline_path is None and as_of:
        try:
            from zservices.trading.trading_plan_generation_service import (
                resolve_current_research_fair25d_evidence,
            )

            offline_source = resolve_current_research_fair25d_evidence(
                as_of_date=str(as_of),
                trader_types=["stable", "trend", "opportunistic", "explorer"],
                evaluation_target_source="formal_current",
                horizon=25,
                primary_reason="d1d2_evidence_chain",
            )
            current_resolver_used = True
            resolved_path = str(offline_source.get("offline_eval_report_path") or "").strip()
            if str(offline_source.get("status") or "") == "ok" and resolved_path:
                offline_path = Path(resolved_path)
                raw_payload = offline_source.get("offline_eval_payload")
                if isinstance(raw_payload, dict):
                    offline_payload = {key: value for key, value in raw_payload.items() if isinstance(key, str)}
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
            current_resolver_used = True
            offline_source = {
                "status": "missing",
                "reason": "current_fair25d_resolver_error",
            }
    run_id = uuid.uuid4().hex[:12]
    payload: D1D2EvidenceChainReport = {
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
        if write:
            _write_report(payload)
        return payload

    # --- selection snapshot ---
    snap_path = RUNTIME_DIR / _STOCK_SELECTION_HISTORY_DIR / f"{as_of}_stock_selection_by_trader.json"
    snap = _try_read_json_dict(snap_path)
    if isinstance(snap, dict):
        ue = _dict_or_empty(snap.get("universe_exclusions"))
        payload["evidence"]["stock_selection_snapshot"] = {
            "path": str(snap_path.as_posix()),
            "has_universe_exclusions": bool(ue),
            "universe_exclusions": _shrink_dict(
                ue,
                keys=("status", "excluded_total", "kept", "universe_size", "excluded_by_reason"),
            ),
        }
    else:
        payload["evidence"]["stock_selection_snapshot"] = {
            "path": str(snap_path.as_posix()),
            "missing": True,
        }

    # --- plan artifact ---
    plan_dir = plan_root_p / str(as_of)
    plan_path = resolve_current_formal_team_plan_path(plan_dir)
    if plan_path is None:
        payload["evidence"]["current_formal_team_plan"] = {
            "path": str((plan_dir / "trading_plan_final.json").as_posix()),
            "missing": True,
        }
        plan = None
        resolved_plan_path = plan_dir / "trading_plan_final.json"
    else:
        resolved_plan_path = plan_path
        plan = _try_read_json_dict(resolved_plan_path)
    if isinstance(plan, dict):
        plan_path_text = str(resolved_plan_path.as_posix())
        diag = _dict_or_empty(plan.get("diagnostics"))
        pm = _dict_or_empty(plan.get("plan_metadata"))
        cm = _dict_or_empty(pm.get("cost_model"))
        ue2 = _dict_or_empty(diag.get("universe_exclusions"))
        eo = _dict_or_empty(diag.get("executable_orders"))
        summ = _dict_or_empty(eo.get("summary"))
        payload["evidence"]["current_formal_team_plan"] = {
            "path": plan_path_text,
            "plan_metadata": {
                "as_of_date": pm.get("as_of_date"),
                "trader_type": pm.get("trader_type"),
                "cost_model": _shrink_dict(
                    cm,
                    keys=("model_id", "commission", "slippage", "transaction_cost_rate", "source"),
                ),
            },
            "diagnostics": {
                "has_universe_exclusions": bool(ue2),
                "universe_exclusions": _shrink_dict(
                    ue2,
                    keys=("status", "excluded_total", "kept", "universe_size", "excluded_by_reason"),
                ),
                "executable_orders": {
                    "status": eo.get("status"),
                    "reason": eo.get("reason"),
                    "has_summary": bool(summ),
                    "summary": _shrink_dict(
                        summ,
                        keys=(
                            "status",
                            "reason_code",
                            "order_count",
                            "missing_price_count",
                            "buy_order_count",
                            "sell_order_count",
                        ),
                    ),
                },
            },
        }
    else:
        payload["evidence"]["current_formal_team_plan"] = {
            "path": str(resolved_plan_path.as_posix()),
            "missing": True,
        }

    # --- offline eval last ---
    off = (
        offline_payload
        if current_resolver_used
        else (_try_read_json_dict(offline_path) if offline_path is not None else None)
    )
    if isinstance(off, dict):
        inputs = _dict_or_empty(off.get("inputs"))
        pd = _dict_or_empty(inputs.get("plan_diagnostics_window_end"))
        payload["evidence"]["offline_eval_last"] = {
            "path": str(offline_path.as_posix()) if offline_path is not None else "",
            "source": offline_source,
            "window_end": off.get("window_end"),
            "has_plan_diagnostics_window_end": bool(pd),
            "plan_root": inputs.get("plan_root"),
            "window_end_resolution": inputs.get("window_end_resolution"),
        }
    else:
        payload["evidence"]["offline_eval_last"] = {
            "path": str(offline_path.as_posix()) if offline_path is not None else "",
            "source": offline_source,
            "missing": True,
        }

    # --- checks ---
    checks: JsonObject = {"status": "success"}
    checks["plan_exists"] = bool(isinstance(plan, dict))
    checks["snapshot_exists"] = bool(isinstance(snap, dict))
    checks["offline_eval_exists"] = bool(isinstance(off, dict))
    plan_checks = _dict_or_empty(plan)
    diagnostics_checks = _dict_or_empty(plan_checks.get("diagnostics"))
    checks["plan_diag_has_universe_exclusions"] = bool(
        isinstance(diagnostics_checks.get("universe_exclusions"), dict)
    )
    eo2 = _dict_or_empty(diagnostics_checks.get("executable_orders"))
    checks["plan_diag_exec_has_summary"] = bool(isinstance(eo2, dict) and isinstance(eo2.get("summary"), dict))
    pm2 = _dict_or_empty(plan_checks.get("plan_metadata"))
    cm2 = _dict_or_empty(pm2.get("cost_model"))
    checks["plan_metadata_has_cost_model"] = bool(isinstance(cm2, dict))
    checks["plan_cost_model_has_transaction_cost_rate"] = bool(
        cm2.get("transaction_cost_rate") is not None
    )
    payload["checks"] = checks

    if write:
        _write_report(payload)
    return payload


def summarize_d1d2_evidence_chain_issues(report: Mapping[str, object]) -> D1D2EvidenceChainIssueSummary:
    """把 report['checks'] 转为"硬失败/软失败"的可执行结论（给调度器/UI 消费）。"""
    checks = _dict_or_empty(report.get("checks"))
    hard_missing: list[str] = []
    warnings: list[str] = []

    for k in HARD_REQUIRED_CHECKS:
        if not bool(checks.get(k)):
            hard_missing.append(str(k))

    for k in SOFT_OPTIONAL_CHECKS:
        if not bool(checks.get(k)):
            warnings.append(str(k))

    return {
        "hard_failed": bool(hard_missing),
        "hard_missing": hard_missing,
        "warnings": warnings,
        "as_of_date": report.get("as_of_date"),
        "output_path": str(OUT_LAST.as_posix()),
    }
