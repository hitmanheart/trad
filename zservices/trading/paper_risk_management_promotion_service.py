"""
文件路径：zservices/trading/paper_risk_management_promotion_service.py
文件名：paper_risk_management_promotion_service.py
主要功能/职责：paper lane 风控 overrides 周频晋升（scheduled-only）。

设计原则：
- 只影响 paper（通过 runtime_data/paper_active/ 生效），不改写 git 跟踪的生产配置；
- 必须 evidence 驱动：输入来自 paper 研究域监控事实（默认 runtime_data/paper_trading_last.json），不是正式账户 SSOT；
- 必须可审计/可回滚：输出 last + history，并记录输入 run_id/窗口；
- 训练/评估缺数据时不“失败污染”：返回 skipped + 记录告警原因（由上游调度器消费）。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from config.unified_config_v2 import get_risk_management_config
from zservices.governance.manual_review_ack_service import is_acknowledged
from zservices.governance.manual_review_item_ids import paper_risk_management_promotion_item_id

RUNTIME_DIR = Path("runtime_data")
ACTIVE_DIR = RUNTIME_DIR / "paper_active"
HIST_DIR = ACTIVE_DIR / "paper_risk_management_promotion_history"

PAPER_TRADING_LAST_PATH = RUNTIME_DIR / "paper_trading_last.json"
ACTIVE_OVERRIDE_PATH = ACTIVE_DIR / "risk_management_overrides.json"
STATE_LAST_PATH = ACTIVE_DIR / "paper_risk_management_promotion_last.json"

CONFIG_PATH = Path("config/system/paper_risk_management_promotion_config.json")

JsonDict = dict[str, object]


def _now_utc_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return dict(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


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
    except (OSError, TypeError, ValueError):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _safe_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, int | float | str):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _safe_int(value: object, default: int = 0) -> int:
    if not isinstance(value, int | float | str):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _load_config() -> JsonDict:
    """Load static config (git-tracked). Missing file is allowed (fallback defaults)."""
    default: JsonDict = {
        "schema_version": 1,
        "enabled": True,
        "scope": "paper_only",
        "schedule": "weekly_after_trading_plan_offline_eval",
        # Evidence gate: require enough replay days.
        "min_portfolio_days": 20,
        # Conservative tightening tiers based on realized max drawdown (abs value).
        "dd_mid_abs": 0.10,
        "dd_high_abs": 0.15,
        "max_position_size_cap_mid": 0.10,
        "max_position_size_cap_high": 0.08,
    }

    raw = _safe_read_json_dict(CONFIG_PATH)
    if isinstance(raw, dict) and raw:
        out = dict(default)
        out.update(dict(raw))
        return out
    return dict(default)


def _extract_paper_metrics(paper_last: Mapping[str, object]) -> tuple[bool, JsonDict, str]:
    """Return (ok, metrics, reason). metrics is a small dict with normalized numbers."""
    if not isinstance(paper_last, dict) or not paper_last:
        return False, {}, "paper_last_invalid"

    result = _as_dict(paper_last.get("result"))
    mb = _as_dict(result.get("metrics_basic"))
    if not bool(mb.get("success")):
        return False, {}, str(mb.get("reason") or "paper_metrics_basic_failed")

    ph = result.get("portfolio_history")
    portfolio_days = int(len(ph) - 1) if isinstance(ph, list) and len(ph) >= 2 else 0

    max_drawdown = _safe_float(mb.get("max_drawdown"), 0.0)
    sharpe = _safe_float(mb.get("sharpe_ratio"), 0.0)
    total_return = _safe_float(mb.get("total_return"), 0.0)

    return True, {
        "portfolio_days": int(portfolio_days),
        "max_drawdown": float(max_drawdown),
        "abs_max_drawdown": float(abs(max_drawdown)),
        "sharpe_ratio": float(sharpe),
        "total_return": float(total_return),
    }, ""


def maybe_apply_paper_risk_management_promotion(
    *,
    paper_last_path: str | None = None,
    active_overrides_path: str | None = None,
    state_last_path: str | None = None,
    config_path: str | None = None,
    base_params: Mapping[str, object] | None = None,
    write: bool = True,
) -> JsonDict:
    """Weekly paper-only risk overrides promotion entry.

    Default evidence input:
    - runtime_data/paper_trading_last.json (generated by trading_plan_offline_evaluation_service)
    """
    cfg = _load_config()
    if config_path is not None:
        try:
            raw = _safe_read_json_dict(Path(config_path))
            if isinstance(raw, dict) and raw:
                merged = dict(cfg)
                merged.update(dict(raw))
                cfg = merged
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass

    enabled = bool(cfg.get("enabled"))
    paper_p = Path(paper_last_path) if paper_last_path else PAPER_TRADING_LAST_PATH
    active_p = Path(active_overrides_path) if active_overrides_path else ACTIVE_OVERRIDE_PATH
    state_p = Path(state_last_path) if state_last_path else STATE_LAST_PATH

    inputs: JsonDict = {
        "config_path": str(Path(config_path) if config_path else CONFIG_PATH).replace("\\", "/"),
        "paper_last_path": str(paper_p).replace("\\", "/"),
        "active_overrides_path": str(active_p).replace("\\", "/"),
        "state_last_path": str(state_p).replace("\\", "/"),
    }
    artifacts: JsonDict = {}
    out: JsonDict = {
        "run_id": uuid.uuid4().hex[:12],
        "generated_at": _now_utc_iso(),
        "status": "skipped",
        "inputs": inputs,
        "gates": {},
        "decision": {},
        "artifacts": artifacts,
        "metrics": {},
    }

    if not enabled:
        out["decision"] = {"apply": False, "reason": "disabled"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    paper_last = _safe_read_json_dict(paper_p)
    ok_metrics, metrics, m_reason = _extract_paper_metrics(paper_last or {})
    out["metrics"] = dict(metrics) if metrics else {}
    if not ok_metrics:
        out["decision"] = {"apply": False, "reason": f"paper_metrics_unavailable:{m_reason}"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    min_days = _safe_int(cfg.get("min_portfolio_days"), 20)
    portfolio_days = _safe_int(metrics.get("portfolio_days"), 0)
    if portfolio_days < min_days:
        out["gates"] = {"ok": False, "reasons": [f"insufficient_portfolio_days:{portfolio_days}<{min_days}"]}
        out["decision"] = {"apply": False, "reason": "insufficient_portfolio_days"}
        if write:
            _atomic_write_json(state_p, out)
        return out

    # Base params from SSOT unless explicitly provided by caller (tests).
    base: JsonDict = dict(base_params) if base_params is not None else dict(get_risk_management_config().__dict__)
    base_max_pos = _safe_float(base.get("max_position_size"), 0.0)

    abs_dd = _safe_float(metrics.get("abs_max_drawdown"), 0.0)
    dd_high = _safe_float(cfg.get("dd_high_abs"), 0.15)
    dd_mid = _safe_float(cfg.get("dd_mid_abs"), 0.10)
    cap_high = _safe_float(cfg.get("max_position_size_cap_high"), 0.08)
    cap_mid = _safe_float(cfg.get("max_position_size_cap_mid"), 0.10)

    tier = "normal"
    cap = base_max_pos
    if abs_dd >= dd_high:
        tier = "dd_high"
        cap = min(base_max_pos, cap_high)
    elif abs_dd >= dd_mid:
        tier = "dd_mid"
        cap = min(base_max_pos, cap_mid)

    # Always write max_position_size (sync) to make the SSOT explicit and auditable.
    params: JsonDict = {}
    if cap > 0.0:
        params["max_position_size"] = float(cap)

    # Idempotency: if the previous state already consumed the same input and produced same params, skip.
    prev = _safe_read_json_dict(state_p)
    prev_inputs = _as_dict(prev.get("inputs") if prev is not None else None)
    prev_params = None
    try:
        prev_active = _safe_read_json_dict(active_p)
        if isinstance(prev_active, dict):
            prev_params = prev_active.get("params")
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        prev_params = None

    paper_run_id = str((paper_last or {}).get("run_id") or "")
    inputs["paper_run_id"] = paper_run_id
    inputs["window_end"] = str((paper_last or {}).get("window_end") or "")
    out["gates"] = {"ok": True, "tier": tier}
    decision: JsonDict = {
        "apply": True,
        "reason": "paper_risk_promotion",
        "tier": tier,
        "base_max_position_size": float(base_max_pos),
        "effective_max_position_size": _safe_float(params.get("max_position_size"), 0.0),
    }
    out["decision"] = decision
    artifacts["active_overrides"] = str(active_p).replace("\\", "/")

    already = False
    try:
        if isinstance(prev_inputs, dict) and str(prev_inputs.get("paper_run_id") or "") == paper_run_id:
            if isinstance(prev_params, dict) and dict(prev_params) == dict(params):
                already = True
    except (TypeError, ValueError, AttributeError):
        already = False

    if already:
        out["status"] = "skipped"
        decision["apply"] = False
        decision["reason"] = "already_applied_for_paper_run"
        if write:
            _atomic_write_json(state_p, out)
        return out

    active_payload: JsonDict = {
        "schema_version": _safe_int(cfg.get("schema_version"), 1),
        "scope": str(cfg.get("scope") or "paper_only"),
        "generated_at": out["generated_at"],
        "reason": str(decision.get("reason") or ""),
        "inputs": {
            "paper_last_path": str(paper_p).replace("\\", "/"),
            "paper_run_id": paper_run_id,
            "window_end": inputs.get("window_end"),
            "config_path": str(Path(config_path) if config_path else CONFIG_PATH).replace("\\", "/"),
            "tier": tier,
        },
        "params": dict(params),
    }

    out["status"] = "applied" if write else "dry_run"
    # Step-2 强流程（paper-only）：必须人工 ack 才允许写入 paper_active overrides。
    window_end = str(inputs.get("window_end") or "unknown")
    item_id = paper_risk_management_promotion_item_id(window_end=window_end)
    acked = bool(is_acknowledged(item_id=item_id))
    out["manual_review"] = {
        "required": True,
        "item_id": str(item_id),
        "acked": bool(acked),
        "ack_service_ssot": "runtime_data/manual_review_ack.json",
    }
    out["proposed"] = {
        "active_override_path": str(active_p).replace("\\", "/"),
        "params": dict(params),
        "tier": tier,
    }
    if not acked:
        out["status"] = "pending_review"
        decision["apply"] = False
        decision["reason"] = "awaiting_manual_ack"
        if write:
            _atomic_write_json(state_p, out)
            try:
                HIST_DIR.mkdir(parents=True, exist_ok=True)
                suffix = window_end.replace(":", "_")
                hist = HIST_DIR / f"{suffix}_{out['run_id']}_paper_risk_management_promotion_pending.json"
                hist_payload = dict(out)
                hist_payload["active_override_snapshot"] = active_payload
                _atomic_write_json(hist, hist_payload)
                artifacts["history"] = str(hist).replace("\\", "/")
            except (OSError, TypeError, ValueError):
                pass
        return out

    if write:
        _atomic_write_json(active_p, active_payload)
        _atomic_write_json(state_p, out)
        try:
            HIST_DIR.mkdir(parents=True, exist_ok=True)
            suffix = window_end.replace(":", "_")
            hist = HIST_DIR / f"{suffix}_{out['run_id']}_paper_risk_management_promotion.json"
            hist_payload = dict(out)
            hist_payload["active_override_snapshot"] = active_payload
            _atomic_write_json(hist, hist_payload)
            artifacts["history"] = str(hist).replace("\\", "/")
        except (OSError, TypeError, ValueError):
            pass

    return out


__all__ = [
    "ACTIVE_OVERRIDE_PATH",
    "STATE_LAST_PATH",
    "PAPER_TRADING_LAST_PATH",
    "maybe_apply_paper_risk_management_promotion",
]
