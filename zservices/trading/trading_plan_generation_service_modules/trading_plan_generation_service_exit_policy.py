"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_exit_policy.py
文件名：trading_plan_generation_service_exit_policy.py
文件职责：Phase 1（ExitPolicy）— 基于校准层证据，对目标仓位做“只减不增”的退出/减仓（可回放、可审计）。

设计目标（贴近赚钱）：
- 把“为什么建议卖/不卖”写成数字化证据（bucket mean/p10/p90 + 样本量），避免黑盒；
- 先高性价比：只做 cap-down（target_position 只允许减少或归零），不允许放大仓位；
- 证据不足必须 fail-closed：回落 shadow 并显式 reason，禁止静默。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CALIB_LAST = Path("runtime_data") / "score_return_calibration_last.json"
_RECOVERABLE_ACK_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)

# --- 默认阈值（可回放、可解释；后续再用离线对照调参） ---
# 若校准桶的保守下界(p10)很差，建议 exit；证据不足以 exit 时允许 reduce（止损护栏语义：宁可先降风险）。
EXIT_P10_THRESHOLD = -0.03
REDUCE_TO_FRACTION = 0.50
MIN_BUCKET_SAMPLES_FALLBACK = 20
MIN_BUCKET_SAMPLES_REDUCE_MIN = 10


def _try_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _clamp01(x: float) -> float:
    return float(max(0.0, min(1.0, float(x))))


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _pick_score_from_signal(signal: dict[str, Any], *, score_fields: list[str]) -> tuple[float, str] | None:
    for k in score_fields:
        v = _try_float(signal.get(k))
        if v is None:
            continue
        return _clamp01(float(v)), str(k)
    return None


def _bucket_id(lo: float, hi: float, *, is_last: bool) -> str:
    return f"[{lo:.2f},{hi:.2f}]" if is_last else f"[{lo:.2f},{hi:.2f})"


def _find_bucket(*, score: float, edges: list[float]) -> tuple[str, float, float] | None:
    if not edges or len(edges) < 2:
        return None
    s = _clamp01(float(score))
    for i in range(len(edges) - 1):
        lo = float(edges[i])
        hi = float(edges[i + 1])
        is_last = i == (len(edges) - 2)
        ok = (lo <= s <= hi) if is_last else (lo <= s < hi)
        if ok:
            return _bucket_id(lo, hi, is_last=is_last), lo, hi
    return None


def _default_ack_item_id(*, window_end: str, horizon_days: int) -> str:
    we = str(window_end or "").strip() or "unknown"
    return f"exit_policy:{we}:{int(horizon_days)}"


def apply_exit_policy_to_signals(
    *,
    as_of_date: str,
    signals: dict[str, dict[str, Any]],
    apply_mode_requested: str = "enforce",
    horizon_days: int = 5,
    calibration_path: str | None = None,
    require_ack: bool = True,
    ack_item_id: str | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Apply ExitPolicy to signals (cap-down only) and return (signals_effective, diagnostics)."""
    # Fast-path: when explicitly disabled, do not touch calibration SSOT (avoid unnecessary IO / test coupling).
    req = str(apply_mode_requested or "").strip().lower()
    if req in {"off", "disabled", "false", "0"}:
        diag = {
            "facts_only": True,
            "apply_mode_requested": str(apply_mode_requested),
            "apply_mode_effective": "off",
            "status": "skipped",
            "reason": "disabled",
            "pending_ack": False,
            "ack_required": bool(require_ack),
            "ack_item_id": str(ack_item_id or "").strip() or None,
            "as_of_date": str(as_of_date),
            "horizon_days": int(horizon_days),
            "calibration_path": str(Path(str(calibration_path)) if calibration_path else CALIB_LAST).replace("\\", "/"),
            "calibration_status": "skipped",
            "calibration_reason": "disabled",
            "calibration_window_end": None,
            "calibration_window_start": None,
            "calibration_n_windows": None,
            "calibration_n_samples_total": None,
            "calibration_samples_by_horizon": None,
            "ready_for_governed_enforce": False,
            "horizon_overall_n_samples": 0,
            "effects": {"changed_symbols": [], "changed_symbols_count": 0},
            "per_symbol": {},
        }
        return dict(signals or {}), diag

    cal_path = Path(str(calibration_path)) if calibration_path else CALIB_LAST
    cal = _load_json_dict(cal_path)
    if not isinstance(cal, dict):
        diag = {
            "facts_only": True,
            "apply_mode_requested": str(apply_mode_requested),
            "apply_mode_effective": "shadow",
            "status": "skipped",
            "reason": "missing_score_return_calibration",
            "pending_ack": False,
            "ack_required": bool(require_ack),
            "ack_item_id": str(ack_item_id or "").strip() or None,
            "as_of_date": str(as_of_date),
            "horizon_days": int(horizon_days),
            "calibration_path": str(cal_path).replace("\\", "/"),
            "per_symbol": {},
            "effects": {"changed_symbols": [], "changed_symbols_count": 0},
        }
        return dict(signals or {}), diag

    diag0 = cal.get("diagnostics") if isinstance(cal.get("diagnostics"), dict) else {}
    ready = bool(diag0.get("ready_for_governed_enforce"))
    cal_status = str(diag0.get("status") or "").strip() or "unknown"
    cal_reason = str(diag0.get("reason") or "").strip()
    window_end = str(cal.get("window_end") or "").strip() or "unknown"
    cal_inputs = cal.get("inputs") if isinstance(cal.get("inputs"), dict) else {}
    # Evidence span: explicit fields preferred; otherwise derive from window_ends_used.
    cal_window_start = str(cal_inputs.get("window_start") or "").strip() or None
    if not cal_window_start:
        wes = cal_inputs.get("window_ends_used")
        if isinstance(wes, list) and wes:
            try:
                cal_window_start = str(sorted([str(x) for x in wes if str(x)])[0])
            except (TypeError, ValueError):
                cal_window_start = None

    effective = "shadow"
    status = "shadow"
    reason = "unknown"
    pending_ack = False

    if req in {"off", "disabled", "false", "0"}:
        effective = "off"
        status = "skipped"
        reason = "disabled"
    elif req in {"shadow"}:
        # Explicit observation mode: always shadow, never change signals.
        effective = "shadow"
        status = "shadow"
        reason = "shadow_requested"
    elif not ready:
        effective = "shadow"
        status = "shadow"
        reason = f"calibration_not_ready:{cal_status}:{cal_reason or 'unknown'}"
    else:
        # Optional ack gate (human only acknowledges awareness; no subjective decision).
        if bool(require_ack):
            need_id = str(ack_item_id or "").strip() or _default_ack_item_id(
                window_end=window_end,
                horizon_days=int(horizon_days),
            )
            try:
                from zservices.governance.manual_review_ack_service import is_acknowledged

                if not is_acknowledged(item_id=str(need_id)):
                    pending_ack = True
                    effective = "shadow"
                    status = "pending_ack"
                    reason = "pending_manual_ack"
                    ack_item_id = need_id
                else:
                    effective = "enforce"
                    status = "success"
                    reason = "ok"
                    ack_item_id = need_id
            except _RECOVERABLE_ACK_EXCEPTIONS as exc:
                pending_ack = True
                effective = "shadow"
                status = "pending_ack"
                reason = f"pending_manual_ack:ack_service_error:{exc}"
                ack_item_id = need_id
        else:
            effective = "enforce"
            status = "success"
            reason = "ok"

    # Resolve horizon block.
    hz = str(int(horizon_days))
    results = cal.get("results") if isinstance(cal.get("results"), dict) else {}
    dflt = results.get("default") if isinstance(results.get("default"), dict) else {}
    blk = dflt.get(hz) if isinstance(dflt.get(hz), dict) else {}
    edges = (
        blk.get("bucket_edges")
        if isinstance(blk.get("bucket_edges"), list)
        else ((cal.get("inputs") or {}) if isinstance(cal.get("inputs"), dict) else {}).get("bucket_edges")
    )
    edges2: list[float] = []
    if isinstance(edges, list):
        for x in edges:
            fx = _try_float(x)
            if fx is not None:
                edges2.append(float(fx))
    if len(edges2) < 2:
        edges2 = [0.0, 1.0]

    overall = blk.get("overall") if isinstance(blk.get("overall"), dict) else {}
    overall_n = int(overall.get("n_samples") or 0) if isinstance(overall, dict) else 0
    if req not in {"off", "disabled", "false", "0"} and ready and overall_n <= 0:
        # 典型原因：horizon exit_day 落在未来（不能偷看未来），因此该 horizon 暂无 realized 样本。
        effective = "shadow"
        status = "shadow"
        reason = "no_horizon_samples_yet"

    buckets = blk.get("buckets") if isinstance(blk.get("buckets"), list) else []
    by_bucket: dict[str, dict[str, Any]] = {}
    for b in buckets:
        if not isinstance(b, dict):
            continue
        bid = str(b.get("bucket_id") or "").strip()
        if bid:
            by_bucket[bid] = dict(b)

    stale = cal.get("stale_policy") if isinstance(cal.get("stale_policy"), dict) else {}
    min_bucket_samples_exit = int(stale.get("min_samples_per_bucket") or MIN_BUCKET_SAMPLES_FALLBACK)
    # Stop-loss guard discipline:
    # - "exit" requires stronger evidence (more samples).
    # - "reduce" is allowed with fewer samples, but ONLY when tail risk is already severe (p10 <= EXIT_P10_THRESHOLD).
    min_bucket_samples_reduce = max(int(MIN_BUCKET_SAMPLES_REDUCE_MIN), int(min_bucket_samples_exit) // 2)

    # Score fields: prefer stable 0..1 semantics.
    score_fields = ["policy_entry_score", "confidence", "team_score", "score", "signal_strength"]

    per_symbol: dict[str, Any] = {}
    updated: dict[str, dict[str, Any]] = {str(k): dict(v) for k, v in (signals or {}).items() if k and isinstance(v, dict)}
    changed_symbols: list[str] = []

    for sym, s in (signals or {}).items():
        if not sym or not isinstance(s, dict):
            continue
        picked = _pick_score_from_signal(s, score_fields=score_fields)
        if picked is None:
            per_symbol[str(sym)] = {
                "status": "skipped",
                "reason": "missing_score_fields",
                "score_fields_tried": list(score_fields),
            }
            continue
        score, score_source = picked
        binfo = _find_bucket(score=score, edges=edges2)
        if binfo is None:
            per_symbol[str(sym)] = {
                "status": "skipped",
                "reason": "bucket_not_found",
                "score": float(score),
                "score_source": str(score_source),
            }
            continue
        bid, lo, hi = binfo
        b = by_bucket.get(str(bid)) or {}
        n = int(b.get("n_samples") or 0) if isinstance(b, dict) else 0

        mean = _try_float(b.get("expected_net_return_mean") if isinstance(b, dict) else None)
        p10 = _try_float(b.get("expected_net_return_p10") if isinstance(b, dict) else None)

        action = "keep"
        action_reason = "default_keep"
        if n < int(min_bucket_samples_reduce):
            # Evidence too thin: fail-closed (do nothing).
            action = "keep"
            action_reason = "bucket_samples_too_few"
        else:
            # Route A (recommended for this phase): stop-loss guard by tail risk only.
            # Human meaning: do NOT "profit-take" based on mean<=0 here; that tends to sell too early and reduce total profit.
            if p10 is None:
                action = "keep"
                action_reason = "missing_tail_risk_p10"
            elif float(p10) <= float(EXIT_P10_THRESHOLD):
                if n >= int(min_bucket_samples_exit):
                    action = "exit"
                    action_reason = "p10_below_exit_threshold"
                else:
                    action = "reduce"
                    action_reason = "p10_below_exit_threshold_but_samples_insufficient_for_exit"
            else:
                action = "keep"
                action_reason = "tail_risk_not_triggered"

        before = _try_float(s.get("target_position"))
        after = before
        if before is not None and before > 0 and effective == "enforce":
            if action == "exit":
                after = 0.0
            elif action == "reduce":
                after = float(before) * float(REDUCE_TO_FRACTION)
            else:
                after = float(before)

            # Cap-down only guard.
            after = float(min(float(before), float(after)))
            if abs(float(after) - float(before)) > 1e-12:
                changed_symbols.append(str(sym))
                updated.setdefault(str(sym), dict(s))
                updated[str(sym)]["target_position"] = float(after)
                updated[str(sym)]["exit_policy_applied"] = True
                updated[str(sym)]["exit_policy_action"] = str(action)
                updated[str(sym)]["exit_policy_reason"] = str(action_reason)

        per_symbol[str(sym)] = {
            "status": "success" if n > 0 else "no_bucket_samples",
            "score": float(score),
            "score_source": str(score_source),
            "bucket_id": str(bid),
            "score_min": float(lo),
            "score_max": float(hi),
            "n_samples_bucket": int(n),
            "expected_net_return_mean": mean,
            "expected_net_return_p10": p10,
            "expected_net_return_p50": b.get("expected_net_return_p50") if isinstance(b, dict) else None,
            "expected_net_return_p90": b.get("expected_net_return_p90") if isinstance(b, dict) else None,
            "uncertainty_std": b.get("uncertainty_std") if isinstance(b, dict) else None,
            "uncertainty_se": b.get("uncertainty_se") if isinstance(b, dict) else None,
            "action_recommendation": str(action),
            "action_reason": str(action_reason),
            "thresholds": {
                "exit_p10_threshold": float(EXIT_P10_THRESHOLD),
                "reduce_to_fraction": float(REDUCE_TO_FRACTION),
                "min_bucket_samples_exit": int(min_bucket_samples_exit),
                "min_bucket_samples_reduce": int(min_bucket_samples_reduce),
            },
            "target_position_before": before,
            "target_position_after": after,
            "action_is_shadow_only": bool(effective != "enforce"),
        }

    # Human-readable summary: enable UI/ops to quickly sanity-check "did anything happen" without scanning per_symbol.
    # Keep this facts-only and deterministic (no sampling randomness).
    action_counts = {"keep": 0, "reduce": 0, "exit": 0, "skipped": 0, "unknown": 0}
    examples: dict[str, list[str]] = {"exit": [], "reduce": [], "keep": []}
    for sym, row in per_symbol.items():
        if not isinstance(row, dict):
            action_counts["unknown"] += 1
            continue
        st = str(row.get("status") or "").strip()
        act = str(row.get("action_recommendation") or "").strip().lower()
        if st == "skipped":
            action_counts["skipped"] += 1
            continue
        if act in {"keep", "reduce", "exit"}:
            action_counts[act] += 1
            if len(examples.get(act, [])) < 5:
                examples.setdefault(act, []).append(str(sym))
        else:
            action_counts["unknown"] += 1

    out_diag = {
        "facts_only": True,
        "apply_mode_requested": str(apply_mode_requested),
        "apply_mode_effective": str(effective),
        "status": str(status),
        "reason": str(reason),
        # 数字化 reason（人话：不是一句“ok”，而是把“为什么生效/为什么没生效”的关键数字写出来）
        "reason_details": {
            "calibration_status": str(cal_status),
            "calibration_reason": str(cal_reason),
            "calibration_ready_for_governed_enforce": bool(ready),
            "calibration_window_start": cal_window_start,
            "calibration_window_end": window_end,
            "calibration_age_days": diag0.get("age_days"),
            "calibration_n_windows": diag0.get("n_windows"),
            "calibration_n_samples_total": diag0.get("n_samples_total"),
            "horizon_overall_n_samples": int(overall_n),
            # Backward-compatible key: keep the old name but point it to the stricter (exit) threshold.
            "min_samples_per_bucket": int(min_bucket_samples_exit),
            "min_samples_per_bucket_exit": int(min_bucket_samples_exit),
            "min_samples_per_bucket_reduce": int(min_bucket_samples_reduce),
            "ack_required": bool(require_ack),
        },
        "pending_ack": bool(pending_ack),
        "ack_required": bool(require_ack),
        "ack_item_id": str(ack_item_id or "").strip() or None,
        "as_of_date": str(as_of_date),
        "horizon_days": int(horizon_days),
        "calibration_path": str(cal_path).replace("\\", "/"),
        "calibration_status": str(cal_status),
        "calibration_reason": str(cal_reason),
        "calibration_window_end": window_end,
        "calibration_window_start": cal_window_start,
        "calibration_n_windows": diag0.get("n_windows"),
        "calibration_n_samples_total": diag0.get("n_samples_total"),
        "calibration_samples_by_horizon": diag0.get("samples_by_horizon"),
        "ready_for_governed_enforce": bool(ready),
        "horizon_overall_n_samples": int(overall_n),
        "summary": {
            "n_symbols_total": int(len([k for k in (signals or {}).keys() if str(k).strip()])),
            "n_symbols_scored": int(len(per_symbol)),
            "action_counts": dict(action_counts),
            "examples": dict(examples),
            "changed_symbols_count": int(len(changed_symbols)),
        },
        "effects": {
            "changed_symbols": list(changed_symbols),
            "changed_symbols_count": int(len(changed_symbols)),
        },
        "per_symbol": dict(per_symbol),
    }
    return dict(updated), out_diag


def generate_exit_policy_diagnostics(
    *,
    as_of_date: str,
    signals: dict[str, dict[str, Any]],
    apply_mode_requested: str = "enforce",
    horizon_days: int = 5,
    calibration_path: str | None = None,
) -> dict[str, Any]:
    """Facts-only wrapper: generate diagnostics in shadow mode (no ack dependency, no signal changes)."""
    _sig2, diag = apply_exit_policy_to_signals(
        as_of_date=str(as_of_date),
        signals=dict(signals or {}),
        # Diagnostics endpoint should be stable and not depend on global ack state.
        apply_mode_requested="shadow",
        horizon_days=int(horizon_days),
        calibration_path=str(calibration_path) if calibration_path else None,
        require_ack=False,
        ack_item_id=None,
    )
    return dict(diag)


__all__ = [
    "CALIB_LAST",
    "apply_exit_policy_to_signals",
    "generate_exit_policy_diagnostics",
]
