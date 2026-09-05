"""
文件路径：zinfra/utils/process_lock.py
文件名：process_lock.py
文件职责：提供跨进程互斥锁，用于避免重任务重复并发导致结果覆盖/I/O 争抢。

设计约束：
- 不引入新的 SSOT；锁文件仅用于运行期互斥，不代表业务事实。
- 非阻塞获取：拿不到锁就显式返回 None，由调用方决定 skip/fail（禁止静默降级）。
- Linux 使用 `fcntl.flock`，Windows 使用 `msvcrt.locking`；未知平台才保留 best-effort 兼容。
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast


class ProcessLockBusy(RuntimeError):
    pass


_MSVCRT_LOCKING_NAME = "locking"


def _msvcrt_lock(*, fd: int, mode_name: str) -> None:
    """Apply the small Windows locking API surface absent from mypy stubs."""
    import msvcrt

    locking = cast(Callable[[int, int, int], None], getattr(msvcrt, _MSVCRT_LOCKING_NAME))
    mode = int(getattr(msvcrt, mode_name))
    locking(fd, mode, 1)


@dataclass
class ProcessLock:
    path: str
    fd: int

    def release(self) -> None:
        # Best-effort unlock+close
        try:
            if os.name == "nt":
                os.lseek(self.fd, 0, os.SEEK_SET)
                _msvcrt_lock(fd=self.fd, mode_name="LK_UNLCK")
            else:
                import fcntl

                fcntl.flock(self.fd, fcntl.LOCK_UN)
        except (AttributeError, ImportError, OSError):
            # Unlock is best-effort; closing the descriptor still releases the OS lock.
            pass
        finally:
            try:
                os.close(self.fd)
            except OSError:
                pass


def try_acquire_process_lock(*, path: str) -> ProcessLock | None:
    """Try acquire a cross-process lock (non-blocking).

    Returns:
      - ProcessLock if acquired
      - None if already locked by another process
    """
    p = Path(str(path))
    p.parent.mkdir(parents=True, exist_ok=True)

    # Keep file open as long as the lock is held.
    fd = os.open(str(p), os.O_CREAT | os.O_RDWR, 0o644)

    # POSIX (container) path: fcntl.flock
    if os.name == "nt":
        # msvcrt.locking locks the byte range beginning at the current offset.
        # Lock the same one-byte range for every caller.  The first holder
        # materializes the byte after acquiring the lock; writing before the
        # lock would itself race with a holder on Windows.
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            _msvcrt_lock(fd=fd, mode_name="LK_NBLCK")
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, b"\x00")
            os.lseek(fd, 0, os.SEEK_SET)
            return ProcessLock(path=str(p), fd=int(fd))
        except (AttributeError, ImportError, OSError):
            os.close(fd)
            return None

    try:
        import fcntl

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return ProcessLock(path=str(p), fd=int(fd))
        except BlockingIOError:
            os.close(fd)
            return None
    except (ImportError, OSError):
        # Unknown platforms retain the historical best-effort behavior.
        return ProcessLock(path=str(p), fd=int(fd))


def acquire_process_lock(
    *, path: str, timeout_seconds: float = 5.0, poll_interval_seconds: float = 0.1
) -> ProcessLock:
    """Acquire a process lock with a bounded wait, failing explicitly on timeout."""
    timeout = max(0.0, float(timeout_seconds))
    interval = max(0.01, float(poll_interval_seconds))
    deadline = time.monotonic() + timeout
    while True:
        lock = try_acquire_process_lock(path=path)
        if lock is not None:
            return lock
        if time.monotonic() >= deadline:
            raise ProcessLockBusy(f"process_lock_busy:{path}")
        time.sleep(min(interval, max(0.0, deadline - time.monotonic())))
