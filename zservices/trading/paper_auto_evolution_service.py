"""
文件路径：zservices/trading/paper_auto_evolution_service.py
文件名：paper_auto_evolution_service.py
主要功能/职责：paper lane 自动进化（周频）：基于离线评估/调参证据，自动把 `更优候选` 落地到 paper_active SSOT。

设计原则：
- 只影响 paper（通过 runtime_data/paper_active/ 生效），不改写 git 跟踪的生产配置；
- 必须有闸门（最小样本/提升幅度/回撤不恶化/换手不爆炸）；
- 必须可回滚/可审计：输出 last + history。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

from zservices.governance.manual_review_ack_service import is_acknowledged
from zservices.governance.manual_review_item_ids import paper_auto_evolution_item_id
from zservices.preflight.paper_trading_feedback_service import load_paper_feedback_gate_config

RUNTIME_DIR = Path("runtime_data")
ACTIVE_DIR = RUNTIME_DIR / "paper_active"
HIST_DIR = ACTIVE_DIR / "paper_auto_evolution_history"

TUNING_LAST_PATH = RUNTIME_DIR / "trading_policy_tuning_last.json"
ACTIVE_POLICY_PATH = ACTIVE_DIR / "trading_policy_config.json"
STATE_LAST_PATH = ACTIVE_DIR / "paper_auto_evolution_last.json"
RAW_SNAPSHOT_COVERAGE_LAST = RUNTIME_DIR / "raw_snapshot_coverage_last.json"
PAPER_FEEDBACK_LAST = RUNTIME_DIR / "paper_trading_feedback_last.json"
REQUIRED_OPEN_DAY_GAP_REPAIR_LAST = RUNTIME_DIR / "required_open_day_snapshot_gap_repair_last.json"

CONFIG_PATH = Path("config/system/paper_auto_evolution_config.json")
JsonDict = dict[str, object]


def _now_utc_iso() -> str:
    # timezone-aware UTC (avoid datetime.utcnow() deprecation)
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return dict(cast(JsonDict, obj)) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _safe_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return dict(cast(JsonDict, value))


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        if not isinstance(value, str | bytes | bytearray | int | float):
            return default
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _float_or_none(value: object) -> float | None:
    try:
        if value is None:
            return None
        if not isinstance(value, str | bytes | bytearray | int | float):
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_int(value: object, default: int = 0) -> int:
    try:
        if value is None:
            return default
        if not isinstance(value, str | bytes | bytearray | int):
            return default
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _atomic_write_json(path: Path, payload: Mapping[str, object]) -> None:
    try:
        from zinfra.utils.atomic_file_writer import AtomicFileWriter

        path.parent.mkdir(parents=True, exist_ok=True)
        AtomicFileWriter.write_text(
            path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            backup=False,
        )
    except (ImportError, OSError, TypeError, ValueError, AttributeError):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _norm_day_yyyymmdd(value: object) -> str:
    s = str(value or "").strip().replace("-", "")[:8]
    return s if len(s) == 8 and s.isdigit() else ""


def _read_required_open_day_gap_repair_gate(*, window_end: str | None) -> JsonDict:
    obj = _safe_read_json_dict(REQUIRED_OPEN_DAY_GAP_REPAIR_LAST)
    target_day = _norm_day_yyyymmdd(window_end)
    if not isinstance(obj, dict) or not obj:
        return {
            "status": "missing",
            "path": str(REQUIRED_OPEN_DAY_GAP_REPAIR_LAST).replace("\\", "/"),
            "window_end_day": target_day or None,
            "window_end_matches": False,
            "missing_required_end_day_keys": [],
            "current_window_end_missing_required": None,
        }
    end_day = _norm_day_yyyymmdd(obj.get("end_day") or obj.get("end_date"))
    keys = obj.get("missing_required_end_day_keys")
    keys_out = [str(x) for x in keys if str(x).strip()] if isinstance(keys, list) else []
    matches = bool(target_day and end_day and target_day == end_day)
    return {
        "status": str(obj.get("status") or "unknown"),
        "path": str(REQUIRED_OPEN_DAY_GAP_REPAIR_LAST).replace("\\", "/"),
        "window_end_day": target_day or None,
        "repair_end_day": end_day or None,
        "window_end_matches": bool(matches),
        "missing_required_end_day_keys": list(keys_out),
        "current_window_end_missing_required": bool(matches and keys_out),
    }


def _load_config() -> JsonDict:
    """Load static config (git-tracked). Missing file is allowed (fallback defaults)."""
    default: JsonDict = {
        "schema_version": 1,
        "enabled": False,
        "scope": "paper_only",
        "schedule": "weekly_after_trading_plan_offline_eval",
        "min_portfolio_days": 20,
        "early_days_threshold": 60,
        "min_rel_improve": 0.05,
        "min_rel_improve_early": 0.10,
        "max_turnover_ratio_rel": 1.15,
        "max_drawdown_worsen_abs": 0.002,
        "apply_trading_policy": True,
    }

    raw = _safe_read_json_dict(CONFIG_PATH)
    if isinstance(raw, dict) and raw:
        out = dict(default)
        out.update(dict(raw))
        return out
    return dict(default)


@dataclass(frozen=True)
class _GateInputs:
    portfolio_days: int
    best_score: float
    baseline_score: float
    best_turnover_ratio: float
    baseline_turnover_ratio: float
    best_max_drawdown: float
    baseline_max_drawdown: float


def _find_baseline_row(results: Sequence[Mapping[str, object]]) -> JsonDict | None:
    for r in results:
        if not isinstance(r, dict):
            continue
        c = _safe_dict(r.get("candidate"))
        cash_shift = _float_or_none(c.get("cash_shift") or 0.0)
        turnover_scale = _float_or_none(c.get("turnover_scale") or 0.0)
        entry_delta_shift = _float_or_none(c.get("entry_delta_shift") or 0.0)
        if cash_shift is None or turnover_scale is None or entry_delta_shift is None:
            continue
        if cash_shift == 0.0 and turnover_scale == 1.0 and entry_delta_shift == 0.0:
            return _safe_dict(r)
    return None


def _extract_gate_inputs(*, best: Mapping[str, object], baseline: Mapping[str, object]) -> _GateInputs | None:
    best_score = _float_or_none(best.get("score") or 0.0)
    base_score = _float_or_none(baseline.get("score") or 0.0)
    if best_score is None or base_score is None:
        return None

    best_exec = _safe_dict(best.get("execution_diagnostics"))
    portfolio_days = _safe_int(best_exec.get("portfolio_days"), 0)

    def _md(row: Mapping[str, object]) -> float:
        mb = _safe_dict(row.get("metrics_basic"))
        return _safe_float(mb.get("max_drawdown"), 0.0)

    def _to(row: Mapping[str, object]) -> float:
        return _safe_float(row.get("turnover_ratio"), 0.0)

    return _GateInputs(
        portfolio_days=int(portfolio_days),
        best_score=float(best_score),
        baseline_score=float(base_score),
        best_turnover_ratio=float(_to(best)),
        baseline_turnover_ratio=float(_to(baseline)),
        best_max_drawdown=float(_md(best)),
        baseline_max_drawdown=float(_md(baseline)),
    )


def _passes_gates(*, cfg: Mapping[str, object], g: _GateInputs) -> tuple[bool, JsonDict]:
    reasons: list[str] = []

    min_days = _safe_int(cfg.get("min_portfolio_days"), 20)
    early_days = _safe_int(cfg.get("early_days_threshold"), 60)
    if int(g.portfolio_days) < int(min_days):
        reasons.append(f"insufficient_portfolio_days:{g.portfolio_days}<{min_days}")

    base = float(g.baseline_score)
    best = float(g.best_score)
    rel_improve = 0.0
    if abs(base) > 1e-12:
        rel_improve = float((best - base) / abs(base))
    else:
        rel_improve = 1.0 if best > 0.0 else 0.0

    if int(g.portfolio_days) < int(early_days):
        min_rel = _safe_float(cfg.get("min_rel_improve_early"), 0.10)
        tier = "early"
    else:
        min_rel = _safe_float(cfg.get("min_rel_improve"), 0.05)
        tier = "normal"

    if rel_improve < float(min_rel):
        reasons.append(f"insufficient_rel_improve:{rel_improve:.6f}<{min_rel} (tier={tier})")

    # Drawdown: values are typically negative. Worsen means abs(dd) grows.
    dd_best = float(g.best_max_drawdown)
    dd_base = float(g.baseline_max_drawdown)
    dd_worsen = float(abs(dd_best) - abs(dd_base))
    max_dd_worsen = _safe_float(cfg.get("max_drawdown_worsen_abs"), 0.002)
    if dd_worsen > float(max_dd_worsen):
        reasons.append(f"drawdown_worsened:{dd_worsen:.6f}>{max_dd_worsen}")

    # Turnover ratio: must not explode vs baseline.
    to_best = float(g.best_turnover_ratio)
    to_base = float(g.baseline_turnover_ratio)
    to_rel = float(to_best / to_base) if to_base > 1e-12 else (1.0 if to_best <= 0.0 else 999.0)
    max_to_rel = _safe_float(cfg.get("max_turnover_ratio_rel"), 1.15)
    if to_rel > float(max_to_rel):
        reasons.append(f"turnover_exploded:{to_rel:.6f}>{max_to_rel}")

    ok = not reasons
    diag = {
        "ok": bool(ok),
        "reasons": list(reasons),
        "metrics": {
            "portfolio_days": int(g.portfolio_days),
            "baseline_score": float(base),
            "best_score": float(best),
            "rel_improve": float(rel_improve),
            "baseline_max_drawdown": float(dd_base),
            "best_max_drawdown": float(dd_best),
            "drawdown_worsen_abs": float(dd_worsen),
            "baseline_turnover_ratio": float(to_base),
            "best_turnover_ratio": float(to_best),
            "turnover_ratio_rel": float(to_rel),
            "tier": str(tier),
        },
        "thresholds": {
            "min_portfolio_days": int(min_days),
            "early_days_threshold": int(early_days),
            "min_rel_improve": _safe_float(cfg.get("min_rel_improve"), 0.05),
            "min_rel_improve_early": _safe_float(cfg.get("min_rel_improve_early"), 0.10),
            "max_drawdown_worsen_abs": float(max_dd_worsen),
            "max_turnover_ratio_rel": float(max_to_rel),
        },
    }
    return bool(ok), diag


def _build_decision_evidence(*, window_end: str, gates: Mapping[str, object] | None) -> JsonDict:
    """把 `为什么建议切换/不切换` 数字化，便于 UI 展示与人工复核。

    人话：你需要能一眼看到 `回测用了多久的数据 + 提升了多少 + 风险是否变差 + 换手是否失控`。
    """
    g = _safe_dict(gates)
    m = _safe_dict(g.get("metrics"))
    t = _safe_dict(g.get("thresholds"))
    return {
        "window_end": str(window_end or "").strip() or None,
        "portfolio_days": _safe_int(m.get("portfolio_days"), 0) if str(m.get("portfolio_days") or "").strip() else None,
        "baseline_score": m.get("baseline_score"),
        "best_score": m.get("best_score"),
        "rel_improve": m.get("rel_improve"),
        "baseline_max_drawdown": m.get("baseline_max_drawdown"),
        "best_max_drawdown": m.get("best_max_drawdown"),
        "drawdown_worsen_abs": m.get("drawdown_worsen_abs"),
        "baseline_turnover_ratio": m.get("baseline_turnover_ratio"),
        "best_turnover_ratio": m.get("best_turnover_ratio"),
        "turnover_ratio_rel": m.get("turnover_ratio_rel"),
        "tier": m.get("tier"),
        "thresholds": dict(t),
        "gate_reasons": list(_safe_list(g.get("reasons"))),
        "gate_ok": bool(g.get("ok")) if "ok" in g else None,
    }


def _format_reason_human(*, decision_reason: str, evidence: Mapping[str, object]) -> str:
    """尽量用 `带数字的人话` 描述，不依赖外部 UI 格式化。"""
    we = str(evidence.get("window_end") or "unknown")
    pdays = evidence.get("portfolio_days")
    base = evidence.get("baseline_score")
    best = evidence.get("best_score")
    rel = evidence.get("rel_improve")
    dd_base = evidence.get("baseline_max_drawdown")
    dd_best = evidence.get("best_max_drawdown")
    dd_w = evidence.get("drawdown_worsen_abs")
    to_base = evidence.get("baseline_turnover_ratio")
    to_best = evidence.get("best_turnover_ratio")
    to_rel = evidence.get("turnover_ratio_rel")
    tier = evidence.get("tier")

    parts: list[str] = []
    parts.append(f"证据窗口_end={we}")
    if isinstance(pdays, int) and pdays > 0:
        parts.append(f"样本天数={pdays}")
    if base is not None and best is not None and rel is not None:
        base_v = _float_or_none(base)
        best_v = _float_or_none(best)
        rel_v = _float_or_none(rel)
        if base_v is not None and best_v is not None and rel_v is not None:
            parts.append(f"score: {base_v:.6f}->{best_v:.6f} (相对提升={rel_v*100:.2f}%)")
    if dd_base is not None and dd_best is not None and dd_w is not None:
        # drawdown_worsen_abs>0 表示更差；<=0 表示更好/不变
        dd_base_v = _float_or_none(dd_base)
        dd_best_v = _float_or_none(dd_best)
        dd_w_v = _float_or_none(dd_w)
        if dd_base_v is not None and dd_best_v is not None and dd_w_v is not None:
            parts.append(
                f"最大回撤: {dd_base_v*100:.2f}%->{dd_best_v*100:.2f}% (恶化_abs={dd_w_v*100:.2f}%)"
            )
    if to_base is not None and to_best is not None and to_rel is not None:
        to_base_v = _float_or_none(to_base)
        to_best_v = _float_or_none(to_best)
        to_rel_v = _float_or_none(to_rel)
        if to_base_v is not None and to_best_v is not None and to_rel_v is not None:
            parts.append(
                f"换手比: {to_base_v:.3f}->{to_best_v:.3f} (倍率={to_rel_v:.3f}x)"
            )
    if tier:
        parts.append(f"门禁层级={tier}")
    if decision_reason:
        parts.append(f"decision={decision_reason}")
    return "；".join(parts)


def maybe_apply_paper_auto_evolution(
    *,
    tuning_path: str | None = None,
    active_policy_path: str | None = None,
    state_last_path: str | None = None,
    force_rerun: bool = False,
    write: bool = True,
) -> JsonDict:
    """Weekly paper auto-evolution entry.

    Returns a summary dict suitable for scheduler task metadata (auditable, not huge).
    """

    cfg = _load_config()
    enabled = bool(cfg.get("enabled"))

    tuning_p = Path(tuning_path) if tuning_path else TUNING_LAST_PATH
    active_p = Path(active_policy_path) if active_policy_path else ACTIVE_POLICY_PATH
    state_p = Path(state_last_path) if state_last_path else STATE_LAST_PATH

    inputs: JsonDict = {
        "config_path": str(CONFIG_PATH).replace("\\", "/"),
        "tuning_path": str(tuning_p).replace("\\", "/"),
        "active_policy_path": str(active_p).replace("\\", "/"),
        "state_last_path": str(state_p).replace("\\", "/"),
        "force_rerun": bool(force_rerun),
    }
    out: JsonDict = {
        "run_id": uuid.uuid4().hex[:12],
        "generated_at": _now_utc_iso(),
        "status": "skipped",
        "inputs": inputs,
        "decision": {},
        "artifacts": {},
    }

    if not enabled:
        out["decision"] = {"apply": False, "reason": "disabled"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    # 数据缺口硬门禁（paper-only）：若 raw snapshot 覆盖审计已存在且显示 required 缺口，
    # 则先记录事实；是否阻断需在拿到当前 window_end 后，结合 required_open_day gap repair
    # 的 `当前尾端是否仍缺` 一起判定，避免被历史旧缺口永久误伤。
    raw_snapshot_missing_required_total = 0
    raw_snapshot_status = ""
    try:
        cov = _safe_read_json_dict(RAW_SNAPSHOT_COVERAGE_LAST)
        if isinstance(cov, dict) and cov:
            inputs["raw_snapshot_coverage_audit_path"] = str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/")
            raw_snapshot_status = str(cov.get("status") or "")
            inputs["raw_snapshot_coverage_status"] = raw_snapshot_status
            summ = _safe_dict(cov.get("summary"))
            raw_snapshot_missing_required_total = _safe_int(summ.get("missing_required_total"), 0)
            inputs["raw_snapshot_coverage_missing_required_total"] = raw_snapshot_missing_required_total
            if raw_snapshot_status != "success":
                out["decision"] = {"apply": False, "reason": "raw_snapshot_coverage_audit_not_success"}
                out["status"] = "skipped"
                if write:
                    _atomic_write_json(state_p, out)
                return out
    except (OSError, TypeError, ValueError, AttributeError):
        # evidence-only guard; do not block paper evolution if audit is missing/broken
        pass

    # Paper self-feedback gate（paper-only）：若已存在 paper_trading_feedback_last.json 且显示
    # 非 ok / 计划链路覆盖不足，则跳过自动进化，避免用 `不可回放/链路有缺口` 的反馈驱动进化。
    try:
        pf_cfg = load_paper_feedback_gate_config()
        pf_min_cov = float(pf_cfg.get("min_plan_coverage_ratio", 0.90) or 0.90)
        pf_min_days = int(pf_cfg.get("min_portfolio_days", 20) or 20)
        pf_enforce_missing = bool(pf_cfg.get("enforce_missing_feedback", False))

        if pf_enforce_missing and not PAPER_FEEDBACK_LAST.exists():
            inputs["paper_trading_feedback_path"] = str(PAPER_FEEDBACK_LAST).replace("\\", "/")
            inputs["paper_trading_feedback_status"] = "missing"
            inputs["paper_trading_feedback_enforce_missing"] = True
            out["decision"] = {"apply": False, "reason": "paper_trading_feedback_missing"}
            out["status"] = "skipped"
            if write:
                _atomic_write_json(state_p, out)
            return out

        pf = _safe_read_json_dict(PAPER_FEEDBACK_LAST)
        if isinstance(pf, dict) and pf:
            inputs["paper_trading_feedback_path"] = str(PAPER_FEEDBACK_LAST).replace("\\", "/")
            p_status = str(pf.get("status") or "")
            inputs["paper_trading_feedback_status"] = p_status
            summ = _safe_dict(pf.get("summary"))
            cov_ratio_full = summ.get("plan_coverage_ratio")
            cov_ratio_recent = summ.get("plan_coverage_ratio_recent_60d")
            cov_ratio = cov_ratio_recent if cov_ratio_recent is not None else cov_ratio_full
            cov_src = "recent_60d" if cov_ratio_recent is not None else "full_window"
            inputs["paper_trading_plan_coverage_ratio_used"] = cov_ratio
            inputs["paper_trading_plan_coverage_ratio_source"] = cov_src
            inputs["paper_trading_plan_coverage_ratio_full"] = cov_ratio_full
            inputs["paper_trading_plan_coverage_ratio_recent_60d"] = cov_ratio_recent
            pdays = _safe_int(summ.get("portfolio_days"), 0)
            inputs["paper_trading_portfolio_days"] = pdays
            inputs["paper_trading_feedback_min_plan_coverage_ratio"] = float(pf_min_cov)
            inputs["paper_trading_feedback_min_portfolio_days"] = int(pf_min_days)

            if p_status and p_status != "ok":
                out["decision"] = {"apply": False, "reason": f"paper_trading_feedback_not_ok:{p_status}"}
                out["status"] = "skipped"
                if write:
                    _atomic_write_json(state_p, out)
                return out

            try:
                cov_ratio_value = _float_or_none(cov_ratio)
                if cov_ratio_value is not None and cov_ratio_value < float(pf_min_cov):
                    out["decision"] = {
                        "apply": False,
                        "reason": f"paper_plan_chain_gap:{cov_ratio_value:.6f}<{float(pf_min_cov):.6f} (cov_src={cov_src})",
                    }
                    out["status"] = "skipped"
                    if write:
                        _atomic_write_json(state_p, out)
                    return out
            except (TypeError, ValueError, OverflowError):
                out["decision"] = {"apply": False, "reason": "paper_trading_feedback_invalid_coverage"}
                out["status"] = "skipped"
                if write:
                    _atomic_write_json(state_p, out)
                return out

            if pdays > 0 and pdays < int(pf_min_days):
                out["decision"] = {
                    "apply": False,
                    "reason": f"paper_trading_feedback_insufficient_days:{pdays}<{int(pf_min_days)}",
                }
                out["status"] = "skipped"
                if write:
                    _atomic_write_json(state_p, out)
                return out
    except (OSError, TypeError, ValueError, AttributeError):
        pass

    report = _safe_read_json_dict(tuning_p)
    if not isinstance(report, dict):
        out["status"] = "error"
        out["decision"] = {"apply": False, "reason": "tuning_report_missing_or_invalid"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    window_end = str(report.get("window_end") or "").strip()
    out["window_end"] = window_end
    required_gap_gate = _read_required_open_day_gap_repair_gate(window_end=window_end)
    inputs["required_open_day_gap_repair"] = dict(required_gap_gate)

    if bool(required_gap_gate.get("window_end_matches")):
        if bool(required_gap_gate.get("current_window_end_missing_required")):
            keys = [str(x) for x in _safe_list(required_gap_gate.get("missing_required_end_day_keys")) if str(x)]
            out["decision"] = {"apply": False, "reason": f"raw_snapshot_coverage_end_day_missing:{','.join(keys)}"}
            out["status"] = "skipped"
            if write:
                _atomic_write_json(state_p, out)
            return out
    elif raw_snapshot_status == "success" and int(raw_snapshot_missing_required_total or 0) > 0:
        out["decision"] = {"apply": False, "reason": f"raw_snapshot_coverage_missing_required:{int(raw_snapshot_missing_required_total)}"}
        out["status"] = "skipped"
        if write:
            _atomic_write_json(state_p, out)
        return out

    if str(report.get("status") or "").strip().lower() != "ok":
        out["status"] = "skipped"
        out["decision"] = {"apply": False, "reason": f"tuning_status_not_ok:{report.get('status')}"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    # Idempotency: do not apply twice for the same window_end.
    last_state = _safe_read_json_dict(state_p)
    if (not bool(force_rerun)) and isinstance(last_state, dict) and str(last_state.get("window_end") or "").strip() == window_end:
        last_dec = _safe_dict(last_state.get("decision"))
        if bool(last_dec.get("apply")):
            out["status"] = "skipped"
            out["decision"] = {"apply": False, "reason": "already_applied_for_window_end"}
            if write:
                _atomic_write_json(state_p, out)
            return out

    best = _safe_dict(report.get("best"))
    results_raw = _safe_list(report.get("results"))
    results = [r for r in results_raw if isinstance(r, dict)]
    baseline = _find_baseline_row(results)

    if not best or not baseline:
        out["status"] = "error"
        out["decision"] = {"apply": False, "reason": "missing_best_or_baseline"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    g = _extract_gate_inputs(best=best, baseline=baseline)
    if g is None:
        out["status"] = "error"
        out["decision"] = {"apply": False, "reason": "gate_input_parse_error"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    ok, gates = _passes_gates(cfg=cfg, g=g)
    out["gates"] = dict(gates)

    if not ok:
        out["status"] = "skipped"
        evidence = _build_decision_evidence(window_end=window_end, gates=gates)
        out["decision"] = {
            "apply": False,
            "reason": "gates_failed",
            "reason_human": _format_reason_human(decision_reason="gates_failed", evidence=evidence),
            "evidence": evidence,
        }
        if write:
            _atomic_write_json(state_p, out)
        return out

    # Build policy override from the best candidate.
    cand = _safe_dict(best.get("candidate"))
    cash_shift = _float_or_none(cand.get("cash_shift") or 0.0)
    turnover_scale = _float_or_none(cand.get("turnover_scale") or 1.0)
    entry_delta_shift = _float_or_none(cand.get("entry_delta_shift") or 0.0)
    if cash_shift is None or turnover_scale is None or entry_delta_shift is None:
        out["status"] = "error"
        out["decision"] = {"apply": False, "reason": "candidate_parse_error"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    if not bool(cfg.get("apply_trading_policy", True)):
        out["status"] = "skipped"
        out["decision"] = {"apply": False, "reason": "apply_trading_policy_disabled"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    try:
        from zservices.trading.trading_plan_offline_evaluation_service import (
            _build_policy_override_from_base,
            _try_load_trading_policy_config_ssot,
        )

        base_cfg = _try_load_trading_policy_config_ssot()
        override_cfg = _build_policy_override_from_base(
            base_cfg=base_cfg,
            cash_shift=float(cash_shift),
            turnover_scale=float(turnover_scale),
            entry_delta_shift=float(entry_delta_shift),
        )

        # Make paper-active version readable and stable.
        pv = str(override_cfg.get("policy_version") or "tp_policy_v1")
        override_cfg["policy_version"] = f"{pv}_paper_auto_{window_end or 'unknown'}"

    except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        out["status"] = "error"
        out["decision"] = {"apply": False, "reason": f"build_override_error:{exc}"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    # Step-2 强流程（paper-only）：即便 gates 已通过，也必须先人工 ack，才允许写入 paper_active。
    # 注意：ack 仅记录 `人已审核`，不会触发任何生产链路切换。
    item_id = paper_auto_evolution_item_id(window_end=window_end or "unknown")
    acked = bool(is_acknowledged(item_id=item_id))
    out["manual_review"] = {
        "required": True,
        "item_id": str(item_id),
        "acked": bool(acked),
        "ack_service_ssot": "runtime_data/manual_review_ack.json",
    }
    out["proposed_policy"] = {
        "policy_version": str(override_cfg.get("policy_version") or ""),
        "cash_shift": float(cash_shift),
        "turnover_scale": float(turnover_scale),
        "entry_delta_shift": float(entry_delta_shift),
    }
    if not acked:
        out["status"] = "pending_review"
        evidence = _build_decision_evidence(window_end=window_end, gates=gates)
        out["decision"] = {
            "apply": False,
            "reason": "awaiting_manual_ack",
            "reason_human": _format_reason_human(decision_reason="awaiting_manual_ack", evidence=evidence),
            "evidence": evidence,
        }
        if write:
            _atomic_write_json(state_p, out)
            try:
                HIST_DIR.mkdir(parents=True, exist_ok=True)
                hist = HIST_DIR / f"{window_end or 'unknown'}_{out['run_id']}_paper_auto_evolution.json"
                _atomic_write_json(hist, out)
                out["artifacts"] = {
                    "state_last": str(state_p).replace("\\", "/"),
                    "history": str(hist).replace("\\", "/"),
                }
            except (OSError, TypeError, ValueError, AttributeError):
                out["artifacts"] = {"state_last": str(state_p).replace("\\", "/")}
        return out

    out["status"] = "applied"
    evidence = _build_decision_evidence(window_end=window_end, gates=gates)
    out["decision"] = {
        "apply": True,
        "reason": "applied",
        "reason_human": _format_reason_human(decision_reason="applied", evidence=evidence),
        "evidence": evidence,
        "policy": {
            "cash_shift": float(cash_shift),
            "turnover_scale": float(turnover_scale),
            "entry_delta_shift": float(entry_delta_shift),
        },
    }
    out["baseline"] = {
        "score": float(g.baseline_score),
        "max_drawdown": float(g.baseline_max_drawdown),
        "turnover_ratio": float(g.baseline_turnover_ratio),
    }
    out["best"] = {
        "score": float(g.best_score),
        "max_drawdown": float(g.best_max_drawdown),
        "turnover_ratio": float(g.best_turnover_ratio),
    }

    if write:
        _atomic_write_json(active_p, dict(override_cfg))
        _atomic_write_json(state_p, out)
        try:
            HIST_DIR.mkdir(parents=True, exist_ok=True)
            hist = HIST_DIR / f"{window_end or 'unknown'}_{out['run_id']}_paper_auto_evolution.json"
            _atomic_write_json(hist, out)
            out["artifacts"] = {
                "active_policy": str(active_p).replace("\\", "/"),
                "history": str(hist).replace("\\", "/"),
            }
        except (OSError, TypeError, ValueError, AttributeError):
            out["artifacts"] = {"active_policy": str(active_p).replace("\\", "/")}

    return out


__all__ = [
    "maybe_apply_paper_auto_evolution",
    "ACTIVE_POLICY_PATH",
    "STATE_LAST_PATH",
    "TUNING_LAST_PATH",
]
