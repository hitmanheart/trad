"""
文件路径：zservices/trading/trading_policy_chain_evidence_service.py
文件名：trading_policy_chain_evidence_service.py
主要功能/职责：
- 生成“offline_eval -> policy_tuning -> paper_auto_evolution -> paper_active TradingPolicy”的链路证据（facts-only）。
- 不修改任何交易/训练行为，只落盘 SSOT 供治理/排障与可复现消费。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

JsonDict = dict[str, object]

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "trading_policy_chain_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "trading_policy_chain_history"

POLICY_TUNING_LAST = RUNTIME_DIR / "trading_policy_tuning_last.json"
ACK_SSOT = RUNTIME_DIR / "manual_review_ack.json"


def _utc_now_iso() -> str:
    now = datetime.now(tz=timezone.utc)
    return now.replace(microsecond=0).isoformat()


def _safe_read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists() or not path.is_file():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw)
        return {str(key): value for key, value in obj.items()} if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None


def _sha256_file(path: Path) -> str | None:
    try:
        if not path.exists() or not path.is_file():
            return None
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def generate_trading_policy_chain_evidence_report(
    *,
    offline_eval_path: str | Path | None = None,
    write: bool = True,
) -> JsonDict:
    """Generate facts-only TradingPolicy chain evidence report."""
    # Imports kept inside to avoid unnecessary import costs / cycles.
    try:
        from zservices.trading.paper_auto_evolution_service import ACTIVE_POLICY_PATH, STATE_LAST_PATH
    except (ImportError, AttributeError):
        ACTIVE_POLICY_PATH = RUNTIME_DIR / "paper_active" / "trading_policy_config.json"
        STATE_LAST_PATH = RUNTIME_DIR / "paper_auto_evolution_state_last.json"

    if offline_eval_path is not None:
        offline_path = Path(str(offline_eval_path))
        fair25d_source: JsonDict = {
            "status": "explicit",
            "reason": "explicit_historical_diagnostic",
            "offline_eval_report_path": offline_path.as_posix(),
        }
    else:
        try:
            from zservices.trading.trading_plan_generation_service import (
                resolve_current_research_fair25d_evidence,
            )

            fair25d_source = resolve_current_research_fair25d_evidence(
                as_of_date="9999-12-31",
                trader_types=["stable", "trend", "opportunistic", "explorer"],
                evaluation_target_source="formal_current",
                horizon=25,
                primary_reason="trading_policy_chain_readonly_summary",
            )
        except (ImportError, OSError, RuntimeError, TypeError, ValueError):
            fair25d_source = {
                "status": "missing",
                "reason": "current_fair25d_resolver_error",
            }
        offline_path = Path(str(fair25d_source.get("offline_eval_report_path") or ""))
    offline_eval_payload = fair25d_source.get("offline_eval_payload")
    offline = (
        _safe_read_json_dict(offline_path)
        if str(fair25d_source.get("status") or "") == "explicit"
        else (
            {
                str(key): value
                for key, value in offline_eval_payload.items()
            }
            if str(fair25d_source.get("status") or "") == "ok"
            and isinstance(offline_eval_payload, Mapping)
            else None
        )
    )
    tuning = _safe_read_json_dict(POLICY_TUNING_LAST)
    evo = _safe_read_json_dict(Path(str(STATE_LAST_PATH)))
    active = _safe_read_json_dict(Path(str(ACTIVE_POLICY_PATH)))
    ack = _safe_read_json_dict(ACK_SSOT)

    offline_window_end = str(offline.get("window_end") if isinstance(offline, dict) else "") if offline else ""
    tuning_window_end = str(tuning.get("window_end") if isinstance(tuning, dict) else "") if tuning else ""
    evo_window_end = str(evo.get("window_end") if isinstance(evo, dict) else "") if evo else ""

    best_raw = tuning.get("best") if tuning else None
    best = {str(key): value for key, value in best_raw.items()} if isinstance(best_raw, dict) else None
    best_cand_raw = best.get("candidate") if best is not None else None
    best_cand = (
        {str(key): value for key, value in best_cand_raw.items()}
        if isinstance(best_cand_raw, dict)
        else None
    )
    acked_items = ack.get("acked_items") if ack else None
    acked_items_count = len(acked_items) if isinstance(acked_items, list) else 0

    out: JsonDict = {
        "run_id": "trading_policy_chain_last",
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "inputs": {
            "offline_eval_last_path": offline_path.as_posix() if offline else None,
            "offline_eval_source": dict(fair25d_source),
            "policy_tuning_last_path": str(POLICY_TUNING_LAST).replace("\\", "/"),
            "paper_auto_evolution_state_last_path": str(Path(str(STATE_LAST_PATH))).replace("\\", "/"),
            "paper_active_policy_path": str(Path(str(ACTIVE_POLICY_PATH))).replace("\\", "/"),
            "manual_ack_ssot": str(ACK_SSOT).replace("\\", "/"),
        },
        "offline_eval": {
            "status": "present" if offline else "missing",
            "window_end": offline_window_end,
        },
        "policy_tuning": {
            "status": "present" if tuning else "missing",
            "window_end": tuning_window_end,
            "best": best,
        },
        "paper_auto_evolution": {
            "status": "present" if evo else "missing",
            "window_end": evo_window_end,
            "decision": evo.get("decision") if isinstance(evo, dict) else None,
            "gates": evo.get("gates") if isinstance(evo, dict) else None,
            # paper_auto_evolution_service uses `manual_review` (not `manual_ack`).
            "manual_review": (evo.get("manual_review") if isinstance(evo, dict) else None),
        },
        "paper_active_policy": {
            "status": "present" if active else "missing",
            "sha256": _sha256_file(Path(str(ACTIVE_POLICY_PATH))),
            "policy_window_end": str(active.get("window_end") or "") if isinstance(active, dict) else "",
            "candidate": best_cand,
        },
        "manual_ack": {
            "status": "present" if ack else "missing",
            "items_count": int(acked_items_count),
        },
        "consistency": {
            "offline_eval_vs_tuning_window_end_equal": bool(offline_window_end and offline_window_end == tuning_window_end)
            if tuning_window_end
            else None,
            "tuning_vs_evolution_window_end_equal": bool(tuning_window_end and tuning_window_end == evo_window_end)
            if evo_window_end
            else None,
        },
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        suffix = (offline_window_end or tuning_window_end or evo_window_end or "unknown").replace(":", "_")
        _safe_write_json(OUT_HIST_DIR / f"{suffix}_trading_policy_chain.json", out)

    return out


__all__ = ["OUT_LAST", "OUT_HIST_DIR", "generate_trading_policy_chain_evidence_report"]
