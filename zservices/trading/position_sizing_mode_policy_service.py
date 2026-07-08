"""
文件路径：zservices/trading/position_sizing_mode_policy_service.py
文件名：position_sizing_mode_policy_service.py
文件职责：
- fix-RL-1（建议2）：把“仓位模式 A/B 对照结果”变成一个可落盘、可审计的 policy SSOT，供治理读板、周评审和 `mode_requested=auto` 的显式请求读取。

我们想做什么（目标）：
- 为 `PositionSizing auto` 提供可审计的模式选择证据（`kelly_cap_only vs bayes_kelly`），而不是靠人拍板。
- 注意：这不等于“当前正式默认已经启用 auto”；当前正式默认配置仍以 `market_regime_position_overlay_v1` 为准，除非后续重新签出。

为什么要做（贴近炒股赚钱）：
- “更稳/更赚”不是口号，必须用历史回放的同口径指标做门禁（Gate，门禁=最低合格线），并且把选择理由数字化展示。

做完如何判断有没有用（验收）：
- `runtime_data/position_sizing_mode_policy_last.json` 能稳定生成；
- 里面必须包含：窗口跨度、有效样本数、收益/回撤差值、选择结论（mode_selected）与原因（reason + reason_metrics）。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path

from zservices.trading.position_sizing_mode_governance_contract import (
    get_position_sizing_mode_governance_contract,
)

JsonDict = dict[str, object]

RUNTIME_DIR = Path("runtime_data")

OUT_LAST = RUNTIME_DIR / "position_sizing_mode_policy_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "position_sizing_mode_policy_history"


def _default_compare_usage_contract() -> JsonDict:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            "position_sizing_mode_offline_compare_batch 默认只回答历史归因/反事实对照；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


def _policy_usage_contract(*, source_compare_usage_contract: Mapping[str, object]) -> JsonDict:
    return {
        "result_usage_scope": "position_sizing_mode_auto_policy_only",
        "current_promote_guidance": "not_general_current_promote_evidence",
        "usage_note": (
            "本 policy 只用于 PositionSizing auto 模式在 kelly_cap_only / bayes_kelly 之间做受治理选择；"
            "其上游 compare 源结果仍属于历史归因证据，不能单独替代 formal-current 或 current-aligned replay。"
        ),
        "source_compare_usage_contract": dict(source_compare_usage_contract),
        "facts_only": True,
    }


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return _as_dict(obj) if isinstance(obj, Mapping) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _dict_at(row: Mapping[str, object], key: str) -> JsonDict:
    return _as_dict(row.get(key))


def _try_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(str(v).strip())
    except (TypeError, ValueError, OverflowError):
        return None


def _float_or_default(value: object, default: float) -> float:
    parsed = _try_float(value)
    return float(default) if parsed is None else float(parsed)


def _int_or_default(value: object, default: int) -> int:
    try:
        if value is None or value == "":
            return int(default)
        return int(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _mean(xs: list[float]) -> float | None:
    if not xs:
        return None
    return float(sum(float(x) for x in xs) / float(len(xs)))


def _age_days(*, as_of_date: str, window_end_latest: str) -> int | None:
    try:
        a = date.fromisoformat(str(as_of_date))
        w = date.fromisoformat(str(window_end_latest))
        return int((a - w).days)
    except ValueError:
        return None


def get_position_sizing_mode_policy_defaults() -> JsonDict:
    contract = get_position_sizing_mode_governance_contract()
    policy = _dict_at(contract, "policy")
    return {
        "mode_a": str(policy.get("mode_a") or "kelly_cap_only"),
        "mode_b": str(policy.get("mode_b") or "bayes_kelly"),
        "min_valid_windows": _int_or_default(policy.get("min_valid_windows"), 8),
        "min_delta_total_return": _float_or_default(policy.get("min_delta_total_return"), 0.0),
        "max_drawdown_worsen_allowed": _float_or_default(policy.get("max_drawdown_worsen_allowed"), 0.0),
        "max_age_days": _int_or_default(policy.get("max_age_days"), 21),
    }


def generate_position_sizing_mode_policy_report(
    *,
    compare_batch_last_path: str = "runtime_data/position_sizing_mode_offline_compare_batch_last.json",
    mode_a: str | None = None,
    mode_b: str | None = None,
    # Gate parameters (human chooses objective once; system applies every week)
    min_valid_windows: int | None = None,
    min_delta_total_return: float | None = None,
    max_drawdown_worsen_allowed: float | None = None,
    # Stale guard: do not trust policy if latest evidence is too old vs as_of_date.
    max_age_days: int | None = None,
    as_of_date: str | None = None,
    write: bool = True,
    context: Mapping[str, object] | None = None,
) -> JsonDict:
    """
    Output SSOT:
    - runtime_data/position_sizing_mode_policy_last.json
    - runtime_data/position_sizing_mode_policy_history/{window_end}_{runid}_position_sizing_mode_policy.json
    """

    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()
    ctx = _as_dict(context)
    defaults = get_position_sizing_mode_policy_defaults()
    mode_a_eff = str(mode_a or defaults["mode_a"])
    mode_b_eff = str(mode_b or defaults["mode_b"])
    min_valid_windows_eff = _int_or_default(
        defaults["min_valid_windows"] if min_valid_windows is None else min_valid_windows,
        8,
    )
    min_delta_total_return_eff = _float_or_default(
        defaults["min_delta_total_return"] if min_delta_total_return is None else min_delta_total_return,
        0.0,
    )
    max_drawdown_worsen_allowed_eff = _float_or_default(
        defaults["max_drawdown_worsen_allowed"]
        if max_drawdown_worsen_allowed is None
        else max_drawdown_worsen_allowed,
        0.0,
    )
    max_age_days_eff = _int_or_default(defaults["max_age_days"] if max_age_days is None else max_age_days, 21)

    p = Path(str(compare_batch_last_path))
    batch = _try_read_json(p)
    usage_contract = batch.get("usage_contract") if isinstance(batch, Mapping) else None
    source_compare_usage_contract = (
        _as_dict(usage_contract)
        if isinstance(usage_contract, Mapping)
        else _default_compare_usage_contract()
    )

    inputs: JsonDict = {
        "compare_batch_last_path": str(p).replace("\\", "/"),
        "mode_a": str(mode_a_eff),
        "mode_b": str(mode_b_eff),
        "max_age_days": int(max_age_days_eff),
        "as_of_date": str(as_of_date or ""),
        "context": ctx,
    }
    evidence: JsonDict = {
        "window_end_min": None,
        "window_end_max": None,
        "n_total": 0,
        "n_ok_or_skipped": 0,
        "n_valid_metrics": 0,
        "mean_delta_total_return": None,
        "mean_delta_max_drawdown": None,
        "mean_delta_trade_count": None,
        "win_rate_by_total_return": None,
        "drawdown_improve_rate": None,
    }
    decision: JsonDict = {
        "mode_selected": str(mode_a_eff),
        "reason": "no_evidence",
        "reason_metrics": {},
    }
    diagnostics: JsonDict = {
        "status": "no_data",
        "reason": "compare_batch_missing_or_invalid",
        "ready_for_governed_enforce": False,
        "stale_by_as_of_date": None,
        "facts_only": True,
    }
    artifacts: JsonDict = {}
    out: JsonDict = {
        "schema_version": 1,
        "schema_id": "position_sizing_mode_policy_v1",
        "run_id": run_id,
        "generated_at": generated_at,
        "status": "no_data",
        "objective": {
            # 用户已确认：净收益最大化（扣费后），但回撤不能更差（或只能更差不超过阈值）。
            "name": "maximize_total_return_after_costs_subject_to_drawdown_constraint",
            "constraint": {
                "max_drawdown_worsen_allowed": float(max_drawdown_worsen_allowed_eff),
            },
        },
        "gate": {
            "min_valid_windows": int(min_valid_windows_eff),
            "min_delta_total_return": float(min_delta_total_return_eff),
        },
        "inputs": inputs,
        "evidence": evidence,
        "decision": decision,
        "diagnostics": diagnostics,
        "usage_contract": _policy_usage_contract(source_compare_usage_contract=source_compare_usage_contract),
        "artifacts": artifacts,
        "facts_only": True,
    }

    if not isinstance(batch, Mapping):
        if write:
            OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
            hist = OUT_HIST_DIR / f"unknown_{run_id}_position_sizing_mode_policy.json"
            artifacts["last"] = str(OUT_LAST).replace("\\", "/")
            artifacts["history"] = str(hist).replace("\\", "/")
            _safe_write_json(OUT_LAST, out)
            _safe_write_json(hist, out)
        return out

    batch_inputs = _dict_at(batch, "inputs")
    batch_mode_a = str(batch_inputs.get("mode_a") or "").strip()
    batch_mode_b = str(batch_inputs.get("mode_b") or "").strip()
    if (batch_mode_a and batch_mode_a != mode_a_eff) or (batch_mode_b and batch_mode_b != mode_b_eff):
        out["status"] = "partial_error"
        diagnostics["status"] = "degraded"
        diagnostics["reason"] = "compare_batch_mode_mismatch"
        diagnostics["ready_for_governed_enforce"] = False
        diagnostics["compare_batch_modes"] = {
            "mode_a": batch_mode_a or None,
            "mode_b": batch_mode_b or None,
        }
        decision["reason"] = "compare_batch_mode_mismatch"
        decision["reason_metrics"] = {
            "expected_mode_a": str(mode_a_eff),
            "expected_mode_b": str(mode_b_eff),
            "actual_mode_a": batch_mode_a or None,
            "actual_mode_b": batch_mode_b or None,
        }
        decision["reason_human"] = (
            "compare batch mode mismatch; "
            f"expected={mode_a_eff}->{mode_b_eff}; actual={batch_mode_a or 'unknown'}->{batch_mode_b or 'unknown'}; "
            f"selected={mode_a_eff} (fail_closed)"
        )
        if write:
            OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
            hist = OUT_HIST_DIR / f"unknown_{run_id}_position_sizing_mode_policy.json"
            artifacts["last"] = str(OUT_LAST).replace("\\", "/")
            artifacts["history"] = str(hist).replace("\\", "/")
            _safe_write_json(OUT_LAST, out)
            _safe_write_json(hist, out)
        return out

    items = _as_list(batch.get("items"))
    evidence["n_total"] = int(len(items))
    ok_items: list[JsonDict] = []
    for item in items:
        row = _as_dict(item)
        if row.get("status") in ("ok", "skipped"):
            ok_items.append(row)
    evidence["n_ok_or_skipped"] = int(len(ok_items))

    # Collect valid deltas.
    rets: list[float] = []
    dds: list[float] = []
    tcs: list[float] = []
    window_ends: list[str] = []
    for x in ok_items:
        we = str(x.get("window_end") or "").strip()
        if we:
            window_ends.append(we)
        r = _try_float(x.get("delta_total_return"))
        dd = _try_float(x.get("delta_max_drawdown"))
        tc = _try_float(x.get("delta_trade_count"))
        if r is None or dd is None or tc is None:
            continue
        rets.append(float(r))
        dds.append(float(dd))
        tcs.append(float(tc))

    evidence["n_valid_metrics"] = int(len(rets))
    if window_ends:
        evidence["window_end_min"] = min(window_ends)
        evidence["window_end_max"] = max(window_ends)

    evidence["mean_delta_total_return"] = _mean(rets)
    evidence["mean_delta_max_drawdown"] = _mean(dds)
    evidence["mean_delta_trade_count"] = _mean(tcs)

    evidence["win_rate_by_total_return"] = (
        float(sum(1 for x in rets if float(x) > 0.0) / float(len(rets))) if rets else None
    )
    # 注意：max_drawdown 通常为负值；delta=b-a。delta>0 表示回撤改善（更接近 0）。
    evidence["drawdown_improve_rate"] = (
        float(sum(1 for x in dds if float(x) > 0.0) / float(len(dds))) if dds else None
    )

    # Stale guard.
    if as_of_date is None or str(as_of_date).strip() == "":
        as_of_date_eff = str(evidence["window_end_max"] or "")  # best-effort
    else:
        as_of_date_eff = str(as_of_date)
    inputs["as_of_date"] = str(as_of_date_eff)

    stale = None
    age = None
    if evidence["window_end_max"]:
        age = _age_days(as_of_date=str(as_of_date_eff), window_end_latest=str(evidence["window_end_max"]))
        if age is not None:
            stale = bool(age > int(max_age_days_eff))
    diagnostics["stale_by_as_of_date"] = bool(stale) if stale is not None else None
    if age is not None:
        diagnostics["stale_age_days"] = int(age)

    # Decision (only two-mode selection for now).
    mean_ret = _try_float(evidence["mean_delta_total_return"])
    mean_dd = _try_float(evidence["mean_delta_max_drawdown"])

    can_decide = (int(len(rets)) >= int(min_valid_windows_eff)) and (stale is False or stale is None)

    mode_selected = str(mode_a_eff)
    decision_reason = "default_to_mode_a"
    reason_metrics: JsonDict = {
        "window_end_min": evidence["window_end_min"],
        "window_end_max": evidence["window_end_max"],
        "n_total": evidence["n_total"],
        "n_ok_or_skipped": evidence["n_ok_or_skipped"],
        "n_valid_metrics": evidence["n_valid_metrics"],
        "mean_delta_total_return": mean_ret,
        "mean_delta_max_drawdown": mean_dd,
        "min_valid_windows": int(min_valid_windows_eff),
        "min_delta_total_return": float(min_delta_total_return_eff),
        "max_drawdown_worsen_allowed": float(max_drawdown_worsen_allowed_eff),
        "as_of_date": str(as_of_date_eff),
        "stale": stale,
        "stale_age_days": age,
    }

    if not can_decide:
        decision_reason = "insufficient_or_stale_evidence"
    else:
        # Constraint: drawdown must not be worse than allowed threshold.
        # mean_dd is delta (b-a). If negative, b has worse drawdown.
        dd_ok = (mean_dd is not None) and (float(mean_dd) >= -float(max_drawdown_worsen_allowed_eff))
        ret_ok = (mean_ret is not None) and (float(mean_ret) >= float(min_delta_total_return_eff))
        if dd_ok and ret_ok:
            mode_selected = str(mode_b_eff)
            decision_reason = "mode_b_wins_objective_under_constraint"
        else:
            decision_reason = "mode_b_fails_objective_or_constraint"
            reason_metrics["dd_ok"] = bool(dd_ok)
            reason_metrics["ret_ok"] = bool(ret_ok)

    decision["mode_selected"] = str(mode_selected)
    decision["reason"] = str(decision_reason)
    decision["reason_metrics"] = dict(reason_metrics)

    # A simple "ready" signal: policy is usable (not stale, has enough valid windows).
    diagnostics["ready_for_governed_enforce"] = bool(can_decide)
    diagnostics["status"] = "ok" if can_decide else "degraded"
    diagnostics["reason"] = str(decision_reason)
    out["status"] = "ok" if can_decide else "partial_error"

    # Human-readable reason (UI friendly, numeric).
    def _pct(x: float | None) -> str:
        if x is None:
            return "NA"
        return f"{x * 100:.2f}%"

    decision["reason_human"] = (
        f"objective=max_return_after_costs; constraint: dd_worsen_allowed<={_pct(float(max_drawdown_worsen_allowed_eff))}; "
        f"valid={int(len(rets))}/{int(len(items))} windows; "
        f"window_end={evidence['window_end_min']}→{evidence['window_end_max']}; "
        f"mean_delta_return={_pct(mean_ret)}; mean_delta_dd={_pct(mean_dd)} (positive=drawdown_improved); "
        f"selected={mode_selected} ({decision_reason})"
    )

    if write:
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        window_end = str(evidence["window_end_max"] or "unknown")
        hist = OUT_HIST_DIR / f"{window_end}_{run_id}_position_sizing_mode_policy.json"
        artifacts["last"] = str(OUT_LAST).replace("\\", "/")
        artifacts["history"] = str(hist).replace("\\", "/")
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(hist, out)

    return out


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "get_position_sizing_mode_policy_defaults",
    "generate_position_sizing_mode_policy_report",
]
