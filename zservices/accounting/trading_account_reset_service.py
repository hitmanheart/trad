"""
文件路径：zservices/accounting/trading_account_reset_service.py
文件名：trading_account_reset_service.py
文件职责：提供纸面账户完整重置的最小正式执行服务；负责归档正式账户、正式计划与账户相关 current readout，写入新 epoch，并由统一账户 reducer 生成空仓快照。
"""

from __future__ import annotations

import hashlib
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


def _float_or_zero(value: object) -> float:
    if isinstance(value, (str, int, float)):
        return float(value)
    return 0.0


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


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_core_archive_copy(*, source: Path, archive_path: Path) -> list[JsonDict]:
    """在删除正式账本前校验核心文件的字节大小和 SHA256；目录不做全量哈希。"""
    if source != Path("runtime_data/accounting"):
        return []
    verified: list[JsonDict] = []
    for name in ("account_epoch.json", "account_events.jsonl", "account_snapshot_last.json"):
        source_file = source / name
        if not source_file.exists():
            continue
        archive_file = archive_path / name
        if not archive_file.is_file():
            raise RuntimeError(f"reset_archive_core_copy_missing:{source_file.as_posix()}")
        source_size = source_file.stat().st_size
        archive_size = archive_file.stat().st_size
        source_sha = _sha256_file(source_file)
        archive_sha = _sha256_file(archive_file)
        if source_size != archive_size or source_sha != archive_sha:
            raise RuntimeError(f"reset_archive_core_copy_mismatch:{source_file.as_posix()}")
        verified.append(
            {"source": source_file.as_posix(), "size": source_size, "sha256": source_sha, "verified": True}
        )
    return verified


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
            verifications = _verify_core_archive_copy(
                source=target,
                archive_path=archive_root / target.as_posix(),
            )
            if verifications:
                item["core_verifications"] = verifications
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

        account_config = get_account_snapshot_service().try_build_account_config(as_of_date=reset_day)
        if not isinstance(account_config, dict):
            raise RuntimeError("account_snapshot_build_failed")

        snapshot = _safe_read_json_dict(accounting_dir / "account_snapshot_last.json") or {}
        seats = _dict_or_empty(snapshot.get("seats"))
        expected_seat_ids = {"stable", "trend", "opportunistic", "explorer"}
        seat_cash_total = sum(
            (_float_or_zero(_dict_or_empty(raw_seat).get("cash")) for raw_seat in seats.values()),
            0.0,
        )
        snapshot_valid = (
            str(snapshot.get("status") or "") == "ok"
            and str(snapshot.get("as_of_date") or "") == reset_day
            and not _dict_or_empty(snapshot.get("positions"))
            and abs(_float_or_zero(snapshot.get("cash")) - capital) <= 1e-6
            and set(seats) == expected_seat_ids
            and abs(seat_cash_total - capital) <= 1e-6
        )
        if not snapshot_valid:
            raise RuntimeError("account_snapshot_reset_invariant_failed")
        seat_summary = {
            "seat_count": len(seats),
            "cash_by_id": {
                str(seat_id): _float_or_zero(_dict_or_empty(raw_seat).get("cash"))
                for seat_id, raw_seat in seats.items()
            },
            "position_count_by_id": {
                str(seat_id): len(_dict_or_empty(_dict_or_empty(raw_seat).get("positions")))
                for seat_id, raw_seat in seats.items()
            },
        }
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
                "seat_summary": seat_summary,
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
