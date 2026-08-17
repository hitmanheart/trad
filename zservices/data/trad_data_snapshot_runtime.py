"""
文件路径：zservices/data/trad_data_snapshot_runtime.py
文件名：trad_data_snapshot_runtime.py
文件职责：
- 统一提供宿主机 unified 数据与快照卷的对账、自动刷新、状态落盘能力；
- 服务数据层，不承载训练业务语义；
- 为长跑任务提供"快照已就绪"的事实服务，避免静默使用旧快照。
"""

from __future__ import annotations

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict

import csv
import hashlib
import json
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date as _date
from datetime import datetime, timezone
from pathlib import Path
from typing import SupportsIndex, SupportsInt

from zinfra.utils.process_lock import try_acquire_process_lock
from zinfra.utils.run_receipts import best_effort_write_run_receipt

HOST_UNIFIED_ROOT = Path("/app/trad_data/unified")
SNAPSHOT_UNIFIED_ROOT = Path("/snapshot_unified")
SNAPSHOT_STATUS_LAST_PATH = Path("runtime_data/tmp/trad_data_snapshot_status_last.json")
SNAPSHOT_REFRESH_LOCK_PATH = "runtime_data/tmp/locks/trad_data_unified_snapshot_refresh.lock"
SNAPSHOT_READER_LOCK_DIR = Path("runtime_data/tmp/locks/trad_data_unified_snapshot_readers")
DEFAULT_WAIT_TIMEOUT_SECONDS = 15 * 60
DEFAULT_WAIT_POLL_SECONDS = 3.0
JsonDict = dict[str, object]


def _utc_now_iso_z() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _int_or_zero(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0




def _write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _iso_to_ymd(iso_date: str) -> str:
    return _date.fromisoformat(str(iso_date)).isoformat().replace("-", "")


def _find_latest_dated_snapshot_ymd(*, daily_dir: Path, suffix: str) -> str:
    if not daily_dir.exists():
        return ""
    best = ""
    for item in daily_dir.glob(f"*{suffix}"):
        prefix = item.name.split("_", 1)[0]
        if len(prefix) == 8 and prefix.isdigit() and prefix > best:
            best = prefix
    return best


def _collect_trading_calendar_diag(*, unified_root: Path) -> JsonDict:
    calendar_path = unified_root / "trading_calendar.csv"
    out: JsonDict = {
        "path": str(calendar_path.as_posix()),
        "exists": bool(calendar_path.exists()),
        "row_count": 0,
        "min_trade_date": "",
        "max_trade_date": "",
        "signature": "",
    }
    if not calendar_path.exists():
        return out
    try:
        with calendar_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        if not rows:
            return out
        col = ""
        for candidate in ("trade_date", "date", "cal_date"):
            if candidate in (reader.fieldnames or []):
                col = candidate
                break
        if not col:
            out["error"] = "missing_trade_date_column"
            return out
        normalized = sorted(
            {
                str((row.get(col) or "")).replace("-", "").strip()
                for row in rows
                if str((row.get(col) or "")).replace("-", "").strip()
            }
        )
        if not normalized:
            return out
        payload = "\n".join(normalized).encode("utf-8")
        out.update(
            {
                "row_count": int(len(normalized)),
                "min_trade_date": str(normalized[0]),
                "max_trade_date": str(normalized[-1]),
                "signature": hashlib.sha1(payload).hexdigest(),
            }
        )
        return out
    except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as exc:
        out["error"] = str(exc)
        return out


def _collect_global_versioned_snapshot_diag(
    *,
    unified_root: Path,
    directory: tuple[str, ...],
    prefix: str,
) -> JsonDict:
    dir_path = unified_root.joinpath(*directory)
    out: JsonDict = {
        "path": str(dir_path.as_posix()),
        "exists": bool(dir_path.exists()),
        "filename": "",
        "size_bytes": 0,
    }
    if not dir_path.exists():
        return out
    candidates = sorted(dir_path.glob(f"{prefix}_*.csv"))
    if not candidates:
        return out
    latest = candidates[-1]
    try:
        out["filename"] = str(latest.name)
        out["size_bytes"] = int(latest.stat().st_size)
    except OSError as exc:
        out["error"] = str(exc)
    return out


def collect_unified_data_latest_dates(*, unified_root: Path) -> JsonDict:
    stock_daily_dir = unified_root / "raw" / "stock" / "stock_daily" / "daily"
    index_daily_dir = unified_root / "raw" / "index" / "daily"
    stock_latest = _find_latest_dated_snapshot_ymd(daily_dir=stock_daily_dir, suffix="_stock_daily.csv")
    index_latest = _find_latest_dated_snapshot_ymd(daily_dir=index_daily_dir, suffix="_index_daily.csv")
    common_latest = min([x for x in [stock_latest, index_latest] if x], default="")
    return {
        "unified_root": str(unified_root.as_posix()),
        "exists": bool(unified_root.exists()),
        "stock_daily": {
            "path": str(stock_daily_dir.as_posix()),
            "exists": bool(stock_daily_dir.exists()),
            "latest_trade_date": stock_latest,
        },
        "index_daily": {
            "path": str(index_daily_dir.as_posix()),
            "exists": bool(index_daily_dir.exists()),
            "latest_trade_date": index_latest,
        },
        "sector_global_snapshots": {
            "ths_index": _collect_global_versioned_snapshot_diag(
                unified_root=unified_root,
                directory=("raw", "sector", "ths_index"),
                prefix="ths_index",
            ),
            "ths_member": _collect_global_versioned_snapshot_diag(
                unified_root=unified_root,
                directory=("raw", "sector", "ths_member"),
                prefix="ths_member",
            ),
        },
        "trading_calendar": _collect_trading_calendar_diag(unified_root=unified_root),
        "latest_common_trade_date": common_latest,
    }


def _resolve_required_end_ymd(*, required_end_date: str | None, host_diag: JsonDict) -> str:
    raw = str(required_end_date or "").strip()
    if raw:
        return _iso_to_ymd(raw)
    common_latest = str(host_diag.get("latest_common_trade_date") or "").strip()
    return common_latest


def _is_ready_for_end_ymd(*, diag: JsonDict, required_end_ymd: str) -> bool:
    if not required_end_ymd:
        return False
    stock_latest = str(_json_dict(diag.get("stock_daily")).get("latest_trade_date") or "").strip()
    index_latest = str(_json_dict(diag.get("index_daily")).get("latest_trade_date") or "").strip()
    return bool(stock_latest) and bool(index_latest) and stock_latest >= required_end_ymd and index_latest >= required_end_ymd


def _is_trading_calendar_ready(*, diag: JsonDict, required_end_ymd: str) -> bool:
    calendar_diag = _json_dict(diag.get("trading_calendar"))
    max_trade_date = str(calendar_diag.get("max_trade_date") or "").strip()
    if not max_trade_date:
        return False
    if not required_end_ymd:
        return True
    return max_trade_date >= required_end_ymd


def _is_trading_calendar_in_sync(*, host_diag: JsonDict, snapshot_diag: JsonDict) -> bool:
    host_calendar = _json_dict(host_diag.get("trading_calendar"))
    snapshot_calendar = _json_dict(snapshot_diag.get("trading_calendar"))
    host_sig = str(host_calendar.get("signature") or "").strip()
    snapshot_sig = str(snapshot_calendar.get("signature") or "").strip()
    if host_sig and snapshot_sig:
        return host_sig == snapshot_sig
    return (
        str(host_calendar.get("row_count") or "") == str(snapshot_calendar.get("row_count") or "")
        and str(host_calendar.get("max_trade_date") or "") == str(snapshot_calendar.get("max_trade_date") or "")
        and str(host_calendar.get("min_trade_date") or "") == str(snapshot_calendar.get("min_trade_date") or "")
    )


def _are_sector_global_snapshots_in_sync(*, host_diag: JsonDict, snapshot_diag: JsonDict) -> bool:
    host_sector = _json_dict(host_diag.get("sector_global_snapshots"))
    snapshot_sector = _json_dict(snapshot_diag.get("sector_global_snapshots"))
    for source_name in ("ths_index", "ths_member"):
        host_item = _json_dict(host_sector.get(source_name))
        snapshot_item = _json_dict(snapshot_sector.get(source_name))
        host_filename = str(host_item.get("filename") or "").strip()
        snapshot_filename = str(snapshot_item.get("filename") or "").strip()
        if not host_filename and not snapshot_filename:
            continue
        if not host_filename or not snapshot_filename:
            return False
        if host_filename != snapshot_filename:
            return False
        if _int_or_zero(host_item.get("size_bytes")) != _int_or_zero(snapshot_item.get("size_bytes")):
            return False
    return True


def build_snapshot_status(
    *,
    host_root: Path = HOST_UNIFIED_ROOT,
    snapshot_root: Path = SNAPSHOT_UNIFIED_ROOT,
    required_end_date: str | None = None,
    refresh_reason: str = "",
) -> JsonDict:
    host_diag = collect_unified_data_latest_dates(unified_root=host_root)
    snapshot_diag = collect_unified_data_latest_dates(unified_root=snapshot_root)
    required_end_ymd = _resolve_required_end_ymd(required_end_date=required_end_date, host_diag=host_diag)
    host_market_ready = _is_ready_for_end_ymd(diag=host_diag, required_end_ymd=required_end_ymd) if required_end_ymd else False
    snapshot_market_ready = _is_ready_for_end_ymd(diag=snapshot_diag, required_end_ymd=required_end_ymd) if required_end_ymd else False
    host_calendar_ready = _is_trading_calendar_ready(diag=host_diag, required_end_ymd=required_end_ymd)
    snapshot_calendar_ready = _is_trading_calendar_ready(diag=snapshot_diag, required_end_ymd=required_end_ymd)
    calendar_in_sync = _is_trading_calendar_in_sync(host_diag=host_diag, snapshot_diag=snapshot_diag)
    sector_global_snapshots_in_sync = _are_sector_global_snapshots_in_sync(
        host_diag=host_diag,
        snapshot_diag=snapshot_diag,
    )
    host_ready = bool(host_market_ready) and bool(host_calendar_ready)
    snapshot_ready = (
        bool(snapshot_market_ready)
        and bool(snapshot_calendar_ready)
        and bool(calendar_in_sync)
        and bool(sector_global_snapshots_in_sync)
    )
    return {
        "generated_at_utc": _utc_now_iso_z(),
        "required_end_date": str(required_end_date or ""),
        "required_end_ymd": str(required_end_ymd or ""),
        "refresh_reason": str(refresh_reason or ""),
        "host": dict(host_diag),
        "snapshot": dict(snapshot_diag),
        "host_market_ready": bool(host_market_ready),
        "snapshot_market_ready": bool(snapshot_market_ready),
        "host_calendar_ready": bool(host_calendar_ready),
        "snapshot_calendar_ready": bool(snapshot_calendar_ready),
        "calendar_in_sync": bool(calendar_in_sync),
        "sector_global_snapshots_in_sync": bool(sector_global_snapshots_in_sync),
        "host_ready": bool(host_ready),
        "snapshot_ready": bool(snapshot_ready),
        "status": "ready" if snapshot_ready else "host_not_ready" if required_end_ymd and not host_ready else "stale",
        "note": "数据层快照状态：host 指宿主机 SSOT，snapshot 指 Docker 快照卷；ready 同时要求行情、交易日历及 ths_index/ths_member 全量维表与 host 同步。",
    }


def _wipe_dir_contents(dst: Path) -> JsonDict:
    removed_entries = 0
    for child in dst.iterdir():
        if child.is_symlink() or child.is_file():
            child.unlink()
        else:
            shutil.rmtree(child)
        removed_entries += 1
    return {"removed_entries": int(removed_entries)}


def _active_snapshot_reader_locks() -> list[str]:
    if not SNAPSHOT_READER_LOCK_DIR.exists():
        return []
    active: list[str] = []
    for path in sorted(SNAPSHOT_READER_LOCK_DIR.glob("*.lock")):
        probe = try_acquire_process_lock(path=str(path.as_posix()))
        if probe is None:
            active.append(str(path.as_posix()))
            continue
        try:
            probe.release()
        finally:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
    return active


@contextmanager
def hold_unified_snapshot_read_lease(
    *,
    purpose: str,
    wait_timeout_seconds: int = DEFAULT_WAIT_TIMEOUT_SECONDS,
    wait_poll_seconds: float = DEFAULT_WAIT_POLL_SECONDS,
) -> Iterator[JsonDict]:
    """Prevent an in-place snapshot refresh while a long reader is active."""
    deadline = time.time() + max(int(wait_timeout_seconds), 1)
    refresh_barrier = None
    while time.time() < deadline:
        refresh_barrier = try_acquire_process_lock(path=SNAPSHOT_REFRESH_LOCK_PATH)
        if refresh_barrier is not None:
            break
        time.sleep(max(float(wait_poll_seconds), 0.2))
    if refresh_barrier is None:
        raise RuntimeError("snapshot_refresh_busy_before_reader_start")

    safe_purpose = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(purpose))[:80]
    lease_path = SNAPSHOT_READER_LOCK_DIR / f"{safe_purpose or 'reader'}__{uuid.uuid4().hex}.lock"
    reader_lock = None
    try:
        reader_lock = try_acquire_process_lock(path=str(lease_path.as_posix()))
        if reader_lock is None:
            raise RuntimeError("snapshot_reader_lease_unavailable")
    finally:
        refresh_barrier.release()

    try:
        yield {
            "status": "active",
            "purpose": str(purpose),
            "lease_path": str(lease_path.as_posix()),
        }
    finally:
        if reader_lock is not None:
            reader_lock.release()
        try:
            lease_path.unlink(missing_ok=True)
        except OSError:
            pass


def refresh_unified_snapshot(
    *,
    source_root: Path = HOST_UNIFIED_ROOT,
    snapshot_root: Path = SNAPSHOT_UNIFIED_ROOT,
    required_end_date: str | None = None,
    refresh_reason: str,
) -> JsonDict:
    receipt_id = f"{int(time.time())}_{int(time.time_ns() % 1000000):06d}"
    pre_status = build_snapshot_status(
        host_root=source_root,
        snapshot_root=snapshot_root,
        required_end_date=required_end_date,
        refresh_reason=refresh_reason,
    )
    required_end_ymd = str(pre_status.get("required_end_ymd") or "")
    if not source_root.exists():
        out = {
            **dict(pre_status),
            "status": "source_not_found",
            "receipt_id": receipt_id,
        }
        _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
        best_effort_write_run_receipt(
            tool="trad_data_unified_snapshot_refresh",
            kind="trad_data_unified_snapshot",
            stage="exception",
            receipt_id=receipt_id,
            payload={"status": "source_not_found", "source": str(source_root.as_posix()), "required_end_ymd": required_end_ymd},
        )
        return out
    if not snapshot_root.exists():
        out = {
            **dict(pre_status),
            "status": "snapshot_root_not_found",
            "receipt_id": receipt_id,
        }
        _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
        best_effort_write_run_receipt(
            tool="trad_data_unified_snapshot_refresh",
            kind="trad_data_unified_snapshot",
            stage="exception",
            receipt_id=receipt_id,
            payload={"status": "snapshot_root_not_found", "snapshot_root": str(snapshot_root.as_posix()), "required_end_ymd": required_end_ymd},
        )
        return out

    best_effort_write_run_receipt(
        tool="trad_data_unified_snapshot_refresh",
        kind="trad_data_unified_snapshot",
        stage="start",
        receipt_id=receipt_id,
        payload={
            "status": "running",
            "source": str(source_root.as_posix()),
            "snapshot_root": str(snapshot_root.as_posix()),
            "required_end_date": str(required_end_date or ""),
            "required_end_ymd": required_end_ymd,
            "refresh_reason": str(refresh_reason or ""),
            "host_latest_stock_daily_ymd": str(
                _json_dict(_json_dict(pre_status.get("host")).get("stock_daily")).get("latest_trade_date") or ""
            ),
            "host_latest_index_daily_ymd": str(
                _json_dict(_json_dict(pre_status.get("host")).get("index_daily")).get("latest_trade_date") or ""
            ),
        },
    )

    started = time.time()
    wipe_diag = _wipe_dir_contents(snapshot_root)
    subprocess.run(["sh", "-lc", f"cp -a {source_root.as_posix()}/. {snapshot_root.as_posix()}/"], check=True)
    elapsed = float(time.time() - started)
    post_status = build_snapshot_status(
        host_root=source_root,
        snapshot_root=snapshot_root,
        required_end_date=required_end_date,
        refresh_reason=refresh_reason,
    )
    out = {
        **dict(post_status),
        "status": "ready_after_refresh" if bool(post_status.get("snapshot_ready")) else "stale_after_refresh",
        "receipt_id": receipt_id,
        "elapsed_sec": round(elapsed, 3),
        "wipe": dict(wipe_diag),
    }
    _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
    best_effort_write_run_receipt(
        tool="trad_data_unified_snapshot_refresh",
        kind="trad_data_unified_snapshot",
        stage="finish",
        receipt_id=receipt_id,
        payload={
            "status": str(out.get("status") or ""),
            "source": str(source_root.as_posix()),
            "dest": str(snapshot_root.as_posix()),
            "required_end_date": str(required_end_date or ""),
            "required_end_ymd": required_end_ymd,
            "refresh_reason": str(refresh_reason or ""),
            "host_latest_stock_daily_ymd": str(
                _json_dict(_json_dict(out.get("host")).get("stock_daily")).get("latest_trade_date") or ""
            ),
            "host_latest_index_daily_ymd": str(
                _json_dict(_json_dict(out.get("host")).get("index_daily")).get("latest_trade_date") or ""
            ),
            "snapshot_latest_stock_daily_ymd": str(
                _json_dict(_json_dict(out.get("snapshot")).get("stock_daily")).get("latest_trade_date") or ""
            ),
            "snapshot_latest_index_daily_ymd": str(
                _json_dict(_json_dict(out.get("snapshot")).get("index_daily")).get("latest_trade_date") or ""
            ),
            "latest_stock_daily_ymd": str(
                _json_dict(_json_dict(out.get("snapshot")).get("stock_daily")).get("latest_trade_date") or ""
            ),
            "elapsed_sec": round(elapsed, 3),
            "wipe": dict(wipe_diag),
            "finished_at_utc": _utc_now_iso_z(),
        },
    )
    return out


def ensure_snapshot_ready(
    *,
    required_end_date: str | None,
    refresh_reason: str,
    host_root: Path = HOST_UNIFIED_ROOT,
    snapshot_root: Path = SNAPSHOT_UNIFIED_ROOT,
    wait_timeout_seconds: int = DEFAULT_WAIT_TIMEOUT_SECONDS,
    wait_poll_seconds: float = DEFAULT_WAIT_POLL_SECONDS,
    force_refresh: bool = False,
) -> JsonDict:
    status = build_snapshot_status(
        host_root=host_root,
        snapshot_root=snapshot_root,
        required_end_date=required_end_date,
        refresh_reason=refresh_reason,
    )
    if bool(status.get("snapshot_ready")) and not force_refresh:
        out = {**dict(status), "status": "ready"}
        _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
        return out
    if str(status.get("status") or "") == "host_not_ready":
        out = {**dict(status), "status": "host_not_ready"}
        _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
        return out

    lock = try_acquire_process_lock(path=SNAPSHOT_REFRESH_LOCK_PATH)
    if lock is None:
        deadline = time.time() + max(int(wait_timeout_seconds), 1)
        while time.time() < deadline:
            time.sleep(max(float(wait_poll_seconds), 0.2))
            polled = build_snapshot_status(
                host_root=host_root,
                snapshot_root=snapshot_root,
                required_end_date=required_end_date,
                refresh_reason=refresh_reason,
            )
            if bool(polled.get("snapshot_ready")):
                out = {**dict(polled), "status": "ready_after_wait"}
                _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
                return out
        out = {
            **dict(status),
            "status": "refresh_timeout_waiting_for_lock",
            "wait_timeout_seconds": int(wait_timeout_seconds),
        }
        _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
        return out

    try:
        active_readers = _active_snapshot_reader_locks()
        if active_readers:
            out = {
                **dict(status),
                "status": "snapshot_in_use",
                "active_reader_count": int(len(active_readers)),
                "active_reader_locks": list(active_readers[:10]),
            }
            _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
            return out
        refreshed = refresh_unified_snapshot(
            source_root=host_root,
            snapshot_root=snapshot_root,
            required_end_date=required_end_date,
            refresh_reason=refresh_reason,
        )
        return dict(refreshed)
    except (RuntimeError, OSError, TypeError, ValueError, subprocess.CalledProcessError) as exc:
        out = {
            **dict(status),
            "status": "failed_after_refresh",
            "error": str(exc),
        }
        _write_json(SNAPSHOT_STATUS_LAST_PATH, out)
        best_effort_write_run_receipt(
            tool="trad_data_unified_snapshot_refresh",
            kind="trad_data_unified_snapshot",
            stage="exception",
            receipt_id=f"{int(time.time())}_{int(time.time_ns() % 1000000):06d}",
            payload={
                "status": "failed_after_refresh",
                "error": str(exc),
                "required_end_date": str(required_end_date or ""),
                "refresh_reason": str(refresh_reason or ""),
            },
        )
        return out
    finally:
        try:
            lock.release()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            pass


__all__ = [
    "HOST_UNIFIED_ROOT",
    "SNAPSHOT_UNIFIED_ROOT",
    "SNAPSHOT_STATUS_LAST_PATH",
    "build_snapshot_status",
    "collect_unified_data_latest_dates",
    "ensure_snapshot_ready",
    "hold_unified_snapshot_read_lease",
    "refresh_unified_snapshot",
]
