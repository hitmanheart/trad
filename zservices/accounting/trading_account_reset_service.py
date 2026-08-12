"""
文件路径：zservices/accounting/trading_account_reset_service.py
文件名：trading_account_reset_service.py
文件职责：提供纸面账户完整重置的最小正式执行服务；负责归档正式账户、正式计划与账户相关 current readout，写入新 epoch，并播种空仓账户快照。
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from zinfra.utils.atomic_file_writer import AtomicFileWriter

from .account_snapshot_service import get_account_snapshot_service

RESET_ARCHIVE_ROOT = Path("runtime_data") / "reset_archives"
JsonDict = dict[str, object]

_CORE_RESET_ARCHIVE_TARGETS: tuple[Path, ...] = (
    Path("reports") / "trader_plans",
    Path("runtime_data") / "accounting",
    Path("runtime_data") / "paper_trading_last.json",
    Path("runtime_data") / "paper_trading_history",
    Path("runtime_data") / "trading_plan_offline_eval_last.json",
    Path("runtime_data") / "trading_plan_brief_last.json",
    Path("runtime_data") / "weekly_governance_review_last.json",
)


def _safe_read_json_dict(path: Path) -> JsonDict | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return dict(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    AtomicFileWriter.write_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        backup=False,
    )


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _copy_to_archive(src: Path, archive_root: Path) -> JsonDict | None:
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


def _restore_targets(*, archive_root: Path, targets: tuple[Path, ...]) -> list[str]:
    restored: list[str] = []
    for target in reversed(list(dict.fromkeys(targets))):
        archived_path = archive_root / target.as_posix()
        _remove_path(target)
        if not archived_path.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if archived_path.is_dir():
            shutil.copytree(archived_path, target)
        else:
            shutil.copy2(archived_path, target)
        restored.append(target.as_posix())
    return restored


def _build_seed_paper_trading_payload(
    *,
    epoch_id: str,
    reset_at: str,
    initial_capital: float,
    timezone: str,
) -> JsonDict:
    return {
        "schema_version": 1,
        "status": "ok",
        "reasons": [],
        "run_id": f"{epoch_id}_initial_account",
        "window_end": str(reset_at),
        "generated_at": datetime.now(tz=ZoneInfo(timezone)).isoformat(timespec="seconds"),
        "purpose": "formal_account_epoch_initial_state",
        "result": {
            "replay_available": False,
            "account_source": "account_epoch_initial_state",
            "metrics": {
                "reason": "new_formal_epoch_initial_state",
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
) -> tuple[list[JsonDict], list[str]]:
    archived: list[JsonDict] = []
    removed: list[str] = []
    processed: list[Path] = []
    try:
        for target in list(dict.fromkeys(targets)):
            item = _copy_to_archive(target, archive_root)
            processed.append(target)
            if item is None:
                continue
            archived.append(item)
            _remove_path(target)
            removed.append(target.as_posix())
    except Exception:
        _restore_targets(archive_root=archive_root, targets=tuple(processed))
        raise
    return archived, removed


def execute_trading_account_reset(
    *,
    reset_at: str,
    initial_capital: float,
    reason: str,
    request_id: str | None = None,
    timezone: str = "Asia/Shanghai",
) -> JsonDict:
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

    # current readout 与旧账户/旧正式计划绑定，随 reset 一并下线；
    # history、review、replay、训练与模型资产保持独立，不纳入账户重置。
    archived, removed = _archive_targets(
        archive_root=archive_root,
        targets=_CORE_RESET_ARCHIVE_TARGETS,
    )

    accounting_dir = Path("runtime_data") / "accounting"
    try:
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

        account_config = get_account_snapshot_service().try_build_account_config(as_of_date=reset_day)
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
                "positions_count": len(_dict_or_empty(snapshot.get("positions"))),
                "seat_summary": _dict_or_empty(seat_ledger.get("summary")),
            },
        }
        _write_json(archive_root / "reset_archive_manifest.json", manifest)
        return {
            **manifest,
            "account_config": account_config,
        }
    except Exception as exc:
        try:
            restored = _restore_targets(
                archive_root=archive_root,
                targets=_CORE_RESET_ARCHIVE_TARGETS,
            )
            rollback_status = "ok"
            rollback_error = ""
        except Exception as rollback_exc:
            restored = []
            rollback_status = "error"
            rollback_error = str(rollback_exc)
        failure_manifest = {
            "schema_version": 1,
            "status": "error",
            "epoch_id": epoch_id,
            "reset_at": reset_day,
            "initial_capital": capital,
            "reason": str(reason or "").strip(),
            "request_id": str(request_id or "").strip(),
            "created_at": now.isoformat(timespec="seconds"),
            "archive_root": archive_root.as_posix(),
            "error": str(exc),
            "rollback": {
                "status": rollback_status,
                "restored_paths": restored,
                "error": rollback_error,
            },
        }
        _write_json(archive_root / "reset_archive_manifest.json", failure_manifest)
        if rollback_status != "ok":
            raise RuntimeError(
                f"trading_account_reset_failed_and_rollback_failed:{exc};{rollback_error}"
            ) from exc
        raise


__all__ = ["execute_trading_account_reset"]
