"""
文件路径：zservices/governance/manual_review_ack_service.py
文件名：manual_review_ack_service.py
主要功能/职责：
- 人工审核 ack 的 canonical 读写服务（SSOT：runtime_data/manual_review_ack.json）。
- 供 zservices 的 paper lane 自动落地动作做“强流程门禁”（必须 ack 才可 apply）。
- 供 zui 层调用（zui -> zservices 允许；反向禁止），避免 zservices 依赖 zui。

设计约束（来自 DESIGN.md / PROJECT_CONTRACTS）：
- facts-first：ack 仅记录“人已确认/已知悉”，不触发任何自动切换/晋升/拦截。
- 可回放：写入稳定 SSOT；并附加 append-only history（用于审计）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
ACK_PATH = RUNTIME_DIR / "manual_review_ack.json"

# Append-only history for replay/audit (evidence-only; no side effects).
ACK_HISTORY_JSONL = RUNTIME_DIR / "manual_review_ack_history.jsonl"

# Backward-compatible: keep promotion-specific history file (existing UI/tests may rely on it).
PROMOTION_ACK_HISTORY_JSONL = RUNTIME_DIR / "promotion_ack_history.jsonl"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Best-effort atomic write; fallback to normal write."""
    try:
        from zinfra.utils.atomic_file_writer import AtomicFileWriter

        path.parent.mkdir(parents=True, exist_ok=True)
        AtomicFileWriter.write_text(
            path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            backup=False,
        )
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _load_ack_payload() -> dict[str, Any]:
    payload = _safe_read_json_dict(ACK_PATH) or {}
    if not isinstance(payload, dict):
        payload = {}
    payload.setdefault("version", 1)
    ack = payload.get("ack")
    if not isinstance(ack, dict):
        payload["ack"] = {}
    return payload


def is_acknowledged(*, item_id: str) -> bool:
    payload = _load_ack_payload()
    ack = payload.get("ack")
    return isinstance(ack, dict) and str(item_id) in ack


def acknowledge(*, item_id: str, note: str | None = None, source: str | None = None) -> bool:
    """Record an ack (facts-only; MUST NOT trigger any automatic switching/promotion)."""
    try:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        payload = _load_ack_payload()
        ack = payload.setdefault("ack", {})
        if not isinstance(ack, dict):
            payload["ack"] = {}
            ack = payload["ack"]

        ack_at = _utc_now_iso()
        ack[str(item_id)] = {"ack_at": ack_at, "note": str(note or "")}
        _atomic_write_json(ACK_PATH, payload)

        # Append-only audit trail
        evt = {
            "item_id": str(item_id),
            "acked_at": ack_at,
            "note": str(note or ""),
            "source": str(source or ""),
        }
        try:
            _append_jsonl(ACK_HISTORY_JSONL, evt)
        except (OSError, TypeError, ValueError):
            pass

        # Backward-compatible promotion-only history
        try:
            if str(item_id).startswith("promotion_evidence:"):
                _append_jsonl(PROMOTION_ACK_HISTORY_JSONL, evt)
        except (OSError, TypeError, ValueError):
            pass

        return True
    except (OSError, TypeError, ValueError):
        return False


__all__ = [
    "ACK_PATH",
    "ACK_HISTORY_JSONL",
    "PROMOTION_ACK_HISTORY_JSONL",
    "acknowledge",
    "is_acknowledged",
]
