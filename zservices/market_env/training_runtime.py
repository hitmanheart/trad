# 文件路径：zservices/market_env/training_runtime.py
# 文件名：training_runtime.py
# 主要职责：MarketEnv 训练运行时（Phase C 迁移期 shim）。
#
# 约束：
# - 只做“可回放事实落盘”（manifest/history），不产生任何假训练产物；
# - 不触网取数；不使用随机/合成行情；
# - 后续要接入真实训练时，必须以本地 SSOT 数据源为唯一输入，并把产物路径/版本写入同一份 manifest。

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class MarketEnvTrainingRunManifest:
    """MarketEnv 训练运行清单（facts-only）。"""

    job_id: str
    created_at_utc: str
    status: str  # not_implemented | running | completed | failed
    window_days: int
    index_universe: list[str] | None
    as_of_date: str | None
    sampling_strategy: str | None
    trigger_source: str
    metadata: dict[str, Any]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _append_history(history_path: Path, entry: dict[str, Any], max_keep: int = 200) -> None:
    history: list[dict[str, Any]]
    if history_path.exists():
        try:
            history = json.loads(history_path.read_text(encoding="utf-8"))
            if not isinstance(history, list):
                history = []
        except Exception:
            history = []
    else:
        history = []

    history.append(entry)
    if len(history) > max_keep:
        history = history[-max_keep:]

    history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def run_scheduled_market_env_training_job(
    *,
    window_days: int = 365,
    index_universe: list[str] | None = None,
    as_of_date: str | None = None,
    sampling_strategy: str | None = None,
    trigger_source: str = "manual",
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """触发一次 MarketEnv 离线训练任务（迁移期 shim：仅落盘事实，不做假训练）。"""

    job_id = f"market_env_{uuid.uuid4().hex[:12]}"
    base_dir = Path("runtime_data") / "market_env_training_runs" / job_id
    _ensure_dir(base_dir)

    manifest = MarketEnvTrainingRunManifest(
        job_id=job_id,
        created_at_utc=_utc_now_iso(),
        status="not_implemented",
        window_days=int(window_days),
        index_universe=index_universe,
        as_of_date=as_of_date,
        sampling_strategy=sampling_strategy,
        trigger_source=str(trigger_source),
        metadata=dict(extra_metadata or {}),
    )

    manifest_path = base_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(asdict(manifest), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    history_path = Path("runtime_data") / "market_env_training_history.json"
    _ensure_dir(history_path.parent)
    _append_history(
        history_path,
        {
            "job_id": job_id,
            "created_at_utc": manifest.created_at_utc,
            "status": manifest.status,
            "window_days": manifest.window_days,
            "index_universe": manifest.index_universe,
            "as_of_date": manifest.as_of_date,
            "sampling_strategy": manifest.sampling_strategy,
            "trigger_source": manifest.trigger_source,
            "run_dir": str(base_dir),
            "manifest_path": str(manifest_path),
        },
    )

    return {
        "success": False,
        "status": "not_implemented",
        "job_id": job_id,
        "version_id": None,
        "run_dir": str(base_dir),
        "manifest_path": str(manifest_path),
        "error": (
            "MarketEnv 训练运行时尚未接入真实训练闭环；当前仅落盘可回放的训练任务事实。"
            "后续应接入本地 SSOT 指数/市场特征数据，产出模型版本并写入同一份 manifest。"
        ),
    }
