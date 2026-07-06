"""
文件路径：zinfra/utils/run_receipts.py
文件名：run_receipts.py
文件职责：为长耗时工具/任务提供"开跑即落盘"的运行回执（runtime-only，非 SSOT）。

设计约束：
- 仅写入 runtime_data/tmp/ 下的可删文件；不作为业务事实来源，不参与任何交易/训练决策。
- best-effort：写失败也不能影响主流程（避免为了"记录"而中断训练/回测）。
- 原子写：先写 .tmp 再 replace，避免半写入 JSON 造成误判。
"""

from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Protocol

Stage = Literal["start", "finish", "exception"]
RunReceiptPayload = Mapping[str, object]


class RunReceiptWriter(Protocol):
    def __call__(
        self,
        *,
        tool: str,
        kind: str,
        stage: Stage,
        receipt_id: str | None = None,
        payload: RunReceiptPayload | None = None,
        root_dir: str = "runtime_data/tmp/run_receipts",
    ) -> str | None: ...


def _utc_now_iso_z() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _safe_token(s: str) -> str:
    s = str(s or "").strip().lower()
    s = re.sub(r"[^a-z0-9._-]+", "_", s)
    return s[:80] if len(s) > 80 else s


@dataclass(frozen=True)
class RunReceiptContext:
    tool: str
    kind: str
    stage: Stage
    receipt_id: str


def best_effort_write_run_receipt(
    *,
    tool: str,
    kind: str,
    stage: Stage,
    receipt_id: str | None = None,
    payload: RunReceiptPayload | None = None,
    root_dir: str = "runtime_data/tmp/run_receipts",
) -> str | None:
    """
    写入一条运行回执 JSON。

    返回：
      - 成功：写入路径（posix 字符串）
      - 失败：None
    """
    try:
        rid = str(receipt_id or "").strip() or uuid.uuid4().hex[:12]
        ctx = RunReceiptContext(
            tool=_safe_token(tool),
            kind=_safe_token(kind),
            stage=stage,
            receipt_id=_safe_token(rid),
        )

        out_dir = Path(str(root_dir))
        out_dir.mkdir(parents=True, exist_ok=True)

        ts = _utc_now_iso_z().replace(":", "").replace("-", "")
        name = f"{ts}__{ctx.tool}__{ctx.kind}__{ctx.stage}__{ctx.receipt_id}.json"
        path = out_dir / name

        body: dict[str, object] = {
            "status": "success",
            "facts_only": True,
            "note": "runtime-only run receipt; do not treat as SSOT",
            "receipt": {
                "tool": ctx.tool,
                "kind": ctx.kind,
                "stage": ctx.stage,
                "receipt_id": ctx.receipt_id,
                "written_at_utc": _utc_now_iso_z(),
                "hostname": os.environ.get("HOSTNAME"),  # container id in docker
                "pid": os.getpid(),
                "ppid": os.getppid(),
            },
            "payload": dict(payload or {}),
            "is_stub": False,
        }

        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(path)
        return str(path).replace("\\", "/")
    except (OSError, TypeError, ValueError):
        return None
