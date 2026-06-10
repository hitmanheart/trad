"""
文件路径：zservices/accounting/trading_account_reset_service.py
文件名：trading_account_reset_service.py
文件职责：提供纸面账户完整重置的最小正式执行服务；负责归档正式账户与正式计划核心资产、写入新 epoch、播种空仓账户快照，并提供非账户核心证据的独立清理动作。
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from zinfra.utils.atomic_file_writer import AtomicFileWriter

from .account_snapshot_service import AccountSnapshotService

RESET_ARCHIVE_ROOT = Path("runtime_data") / "reset_archives"

_CORE_RESET_ARCHIVE_TARGETS: tuple[Path, ...] = (
    Path("reports") / "trader_plans",
    Path("runtime_data") / "accounting",
    Path("runtime_data") / "paper_trading_last.json",
    Path("runtime_data") / "paper_trading_history",
)

_NON_ACCOUNT_ARTIFACT_TARGETS: tuple[Path, ...] = (
    Path("runtime_data") / "paper_trading_feedback_last.json",
    Path("runtime_data") / "trading_plan_offline_eval_last.json",
    Path("runtime_data") / "trading_plan_offline_eval_history",
    Path("runtime_data") / "promotion_evidence_last.json",
    Path("runtime_data") / "profit_path_diagnostics_last.json",
    Path("runtime_data") / "profit_path_diagnostics_scene_last",
    Path("runtime_data") / "review",
    Path("runtime_data") / "context_hub",
    Path("runtime_data") / "production_aligned_replay_last.json",
)


def _safe_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    AtomicFileWriter.write_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        backup=False,
    )


def _copy_to_archive(src: Path, archive_root: Path) -> dict[str, Any] | None:
    if not src.exists():
        return None
    dst = archive_root / src.as_posix()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
        kind = "dir"
    else:
        shutil.copy2(src, dst)
        kind = "file"
    return {
        "kind": kind,
        "source": src.as_posix(),
        "archive_path": dst.as_posix(),
    }


def _remove_path(src: Path) -> None:
    if not src.exists():
        return
    resolved = src.resolve()
    cwd = Path.cwd().resolve()
    if not str(resolved).startswith(str(cwd)):
        raise RuntimeError(f"unsafe_reset_path:{src.as_posix()}")
    if src.is_dir():
        shutil.rmtree(src)
    else:
        src.unlink()


def _build_seed_paper_trading_payload(
    *,
    epoch_id: str,
    reset_at: str,
    initial_capital: float,
    timezone: str,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "status": "partial_data",
        "reasons": ["paper_window_too_short_after_epoch_reset"],
        "run_id": f"{epoch_id}_seed_paper",
        "window_end": str(reset_at),
        "generated_at": datetime.now(tz=ZoneInfo(timezone)).isoformat(timespec="seconds"),
        "purpose": "trading_account_reset_seed",
        "result": {
            "replay_available": False,
            "account_seed_source": "ssot(runtime_data/accounting/account_epoch.json)",
            "metrics": {
                "reason": "paper_window_too_short_after_epoch_reset",
                "portfolio_days": 1,
            },
            "portfolio_history": [
                {
                    "date": str(reset_at),
                    "cash": float(initial_capital),
                    "portfolio_value": float(initial_capital),
                    "positions": {},
                }
            ],
            "trade_history": [],
            "order_history": [],
        },
    }


def _archive_targets(
    *,
    archive_root: Path,
    targets: tuple[Path, ...],
) -> tuple[list[dict[str, Any]], list[str]]:
    archived: list[dict[str, Any]] = []
    removed: list[str] = []
    for target in list(dict.fromkeys(targets)):
        item = _copy_to_archive(target, archive_root)
        if item is None:
            continue
        archived.append(item)
        _remove_path(target)
        removed.append(target.as_posix())
    return archived, removed


def execute_trading_account_reset(
    *,
    reset_at: str,
    initial_capital: float,
    reason: str,
    request_id: str | None = None,
    timezone: str = "Asia/Shanghai",
) -> dict[str, Any]:
    reset_day = str(reset_at or "").strip()
    if not reset_day:
        raise ValueError("reset_at_required")
    _ = datetime.fromisoformat(reset_day)
    capital = float(initial_capital)
    if capital <= 0:
        raise ValueError("initial_capital_must_be_positive")

    now = datetime.now(tz=ZoneInfo(timezone))
    epoch_id = f"trading_reset_{now.strftime('%Y%m%d_%H%M%S')}"
    archive_root = RESET_ARCHIVE_ROOT / epoch_id
    if archive_root.exists():
        raise FileExistsError(f"archive_exists:{archive_root.as_posix()}")
    archive_root.mkdir(parents=True, exist_ok=False)

    # 正式 reset 只归档正式账户/正式计划主链资产；
    # review/context/offline_eval 等派生证据改为单独清理动作处理。
    archived, removed = _archive_targets(
        archive_root=archive_root,
        targets=_CORE_RESET_ARCHIVE_TARGETS,
    )

    accounting_dir = Path("runtime_data") / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    epoch_payload = {
        "schema_version": 1,
        "epoch_id": epoch_id,
        "reset_at": reset_day,
        "initial_capital": capital,
        "updated_at": now.isoformat(timespec="seconds"),
        "reason": str(reason or "").strip(),
        "request_id": str(request_id or "").strip(),
    }
    _write_json(accounting_dir / "account_epoch.json", epoch_payload)

    seed_payload = _build_seed_paper_trading_payload(
        epoch_id=epoch_id,
        reset_at=reset_day,
        initial_capital=capital,
        timezone=timezone,
    )
    _write_json(Path("runtime_data") / "paper_trading_last.json", seed_payload)

    account_config = AccountSnapshotService().try_build_account_config(as_of_date=reset_day)
    if not isinstance(account_config, dict):
        raise RuntimeError("account_config_seed_failed")
    _write_json(accounting_dir / "reset_seed_account_config.json", account_config)

    snapshot = _safe_read_json_dict(accounting_dir / "account_snapshot_last.json") or {}
    seat_ledger = _safe_read_json_dict(accounting_dir / "seat_ledger_last.json") or {}
    manifest = {
        "schema_version": 1,
        "status": "ok",
        "epoch_id": epoch_id,
        "reset_at": reset_day,
        "initial_capital": capital,
        "reason": str(reason or "").strip(),
        "request_id": str(request_id or "").strip(),
        "created_at": now.isoformat(timespec="seconds"),
        "archive_root": archive_root.as_posix(),
        "archived_count": len(archived),
        "archived": archived,
        "removed_paths": removed,
        "postcheck": {
            "snapshot_status": snapshot.get("status"),
            "snapshot_date": snapshot.get("as_of_date"),
            "cash": snapshot.get("cash"),
            "portfolio_value": snapshot.get("current_portfolio_value"),
            "positions_count": len(snapshot.get("positions") or {}),
            "seat_summary": seat_ledger.get("summary") if isinstance(seat_ledger, dict) else {},
        },
    }
    _write_json(archive_root / "reset_archive_manifest.json", manifest)
    return {
        **manifest,
        "account_config": account_config,
    }


def execute_non_account_artifact_cleanup(
    *,
    reason: str,
    request_id: str | None = None,
    timezone: str = "Asia/Shanghai",
) -> dict[str, Any]:
    now = datetime.now(tz=ZoneInfo(timezone))
    cleanup_id = f"trading_reset_cleanup_{now.strftime('%Y%m%d_%H%M%S')}"
    archive_root = RESET_ARCHIVE_ROOT / cleanup_id
    if archive_root.exists():
        raise FileExistsError(f"archive_exists:{archive_root.as_posix()}")
    archive_root.mkdir(parents=True, exist_ok=False)

    archived, removed = _archive_targets(
        archive_root=archive_root,
        targets=_NON_ACCOUNT_ARTIFACT_TARGETS,
    )
    manifest = {
        "schema_version": 1,
        "status": "ok",
        "cleanup_id": cleanup_id,
        "reason": str(reason or "").strip(),
        "request_id": str(request_id or "").strip(),
        "created_at": now.isoformat(timespec="seconds"),
        "archive_root": archive_root.as_posix(),
        "archived_count": len(archived),
        "archived": archived,
        "removed_paths": removed,
    }
    _write_json(archive_root / "cleanup_archive_manifest.json", manifest)
    return manifest


__all__ = ["execute_non_account_artifact_cleanup", "execute_trading_account_reset"]
