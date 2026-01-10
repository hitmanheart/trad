"""
文件路径：zservices/ai/rl_training_scheduler.py
文件名：rl_training_scheduler.py
主要功能：migration shim（恢复 legacy import surface）

注意：当前仍为 shim，不执行真实 RL 训练；但会落盘“可回放事实”（run_id/manifest/history），
用于后续 Phase C 的可复现闭环。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any


def _is_test_env() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("UNITTEST_RUNNING"))


def _make_run_id(*, trader_type: str) -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    pid = os.getpid()
    safe_trader = "".join(ch for ch in trader_type if ch.isalnum() or ch in ("_", "-"))
    return f"rl_{safe_trader}_{ts}_{pid}"


def _write_manifest(*, run_dir: Path, payload: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _append_training_history(*, runtime_dir: Path, entry: dict[str, Any]) -> None:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    path = runtime_dir / "training_history.json"

    history: list[dict[str, Any]] = []
    if path.exists():
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else []
        if isinstance(obj, list):
            history = [x for x in obj if isinstance(x, dict)]

    history.append(entry)
    if len(history) > 200:
        history = history[-200:]

    path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_scheduled_training_task(
    *,
    trader_type: str,
    window_days: int | None = None,
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> bool:
    """调度器入口（shim）。

    当前阶段：
    - 仅保证导入不崩溃 + 明确 fail-fast（返回 False）；
    - 同时落盘可回放事实（run_id/manifest/training_history），为 Phase C 训练闭环做准备。

    强约束：不得在此处生成任何合成行情/假训练结果。
    """

    if _is_test_env():
        return False

    meta = dict(extra_metadata or {})

    # 可复现：seed 允许缺省，但必须显式落盘；真实训练接入后应以此 seed 驱动采样/探索。
    seed = meta.get("seed")
    try:
        seed_int: int | None = int(seed) if seed is not None else None
    except (TypeError, ValueError):
        seed_int = None

    try:
        runtime_dir = Path("runtime_data")
        run_id = _make_run_id(trader_type=str(trader_type))
        run_dir = runtime_dir / "training_runs" / run_id

        manifest: dict[str, Any] = {
            "run_id": run_id,
            "created_at": datetime.now().isoformat(),
            "status": "not_implemented",
            "trainer": "rl_training_scheduler_shim",
            "trader_type": str(trader_type),
            "window_days": window_days,
            "trigger_source": trigger_source,
            "seed": seed_int,
            "seed_source": "metadata" if seed_int is not None else "missing",
            "message": "rl_training_scheduler shim: RL 训练 runtime 未接入",
            "metadata": meta,
        }
        _write_manifest(run_dir=run_dir, payload=manifest)

        entry: dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "status": "not_implemented",
            "trader_type": str(trader_type),
            "window_days": window_days,
            "trigger_source": trigger_source,
            "run_id": run_id,
            "run_dir": str(run_dir).replace("\\", "/"),
            "manifest_path": str((run_dir / "manifest.json")).replace("\\", "/"),
            "message": "rl_training_scheduler shim: RL 训练 runtime 未接入",
            "metadata": meta,
        }
        _append_training_history(runtime_dir=runtime_dir, entry=entry)
    except Exception:
        return False

    return False


__all__ = ["run_scheduled_training_task"]
