"""
文件路径：zinfra/utils/process_lock.py
文件名：process_lock.py
文件职责：提供"跨进程互斥锁"(best-effort)，用于避免重任务重复并发导致结果覆盖/I/O 争抢。

设计约束：
- 不引入新的 SSOT；锁文件仅用于运行期互斥，不代表业务事实。
- 非阻塞获取：拿不到锁就显式返回"busy"，由调用方决定 skip/fail（禁止静默降级）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


class ProcessLockBusy(RuntimeError):
    pass


@dataclass
class ProcessLock:
    path: str
    fd: int

    def release(self) -> None:
        # Best-effort unlock+close
        try:
            try:
                import fcntl  # type: ignore

                fcntl.flock(self.fd, fcntl.LOCK_UN)
            except (ImportError, OSError):
                # On non-POSIX, just close FD.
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
    try:
        import fcntl  # type: ignore

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return ProcessLock(path=str(p), fd=int(fd))
        except BlockingIOError:
            os.close(fd)
            return None
    except (ImportError, OSError):
        # Non-POSIX fallback: best-effort (no real lock)
        # We prefer explicit busy detection only when supported; otherwise allow execution.
        return ProcessLock(path=str(p), fd=int(fd))
