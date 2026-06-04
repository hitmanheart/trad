"""
File: sitecustomize.py
Purpose: Stabilize in-repo imports early at Python startup.

Why this exists:
- Some third-party packages (notably OpenCV / cv2) may mutate sys.path at import-time
  and insert a directory that contains a top-level `config.py`.
- Our repo also has a top-level `config/` package (SSOT). If `config` resolves to a
  third-party module, imports like `from config.unified_config_v2 import ...` can break.

Policy:
- Keep this minimal and facts-only: import stability only, no business rules.
"""

from __future__ import annotations

import importlib
import os
import socket
import sys
import uuid
from pathlib import Path


def _is_running_in_docker() -> bool:
    return Path("/.dockerenv").exists() or os.environ.get("IN_DOCKER") == "1"


def _ensure_repo_root_on_syspath(repo_root: Path) -> None:
    repo_str = str(repo_root)
    if repo_str in sys.path:
        sys.path.remove(repo_str)
    # Keep script directory at sys.path[0] for minimal behavior change.
    insert_at = 1 if sys.path else 0
    sys.path.insert(insert_at, repo_str)

    # Guard against "double import" of in-repo modules under two different roots.
    # Example (Docker):
    # - repo_root: /app
    # - parent (/): if inserted before /app, Python may resolve `import app` as the
    #   package "/app" (because /app/__init__.py exists) instead of "/app/app.py".
    # That can lead to importing the same codebase as both `config.*` and `app.config.*`,
    # breaking `isinstance(...)` checks on dataclasses.
    parent_str = str(repo_root.parent)
    try:
        repo_idx = sys.path.index(repo_str)
    except ValueError:
        return
    # Move the parent path behind repo_root if it appears earlier.
    while parent_str in sys.path:
        parent_idx = sys.path.index(parent_str)
        if parent_idx >= repo_idx:
            break
        sys.path.pop(parent_idx)
        repo_idx = sys.path.index(repo_str)
        sys.path.insert(repo_idx + 1, parent_str)


def _stabilize_config_import(repo_root: Path) -> None:
    expected_cfg = str((repo_root / "config" / "__init__.py").resolve())
    cfg_mod = sys.modules.get("config")
    cfg_file = str(getattr(cfg_mod, "__file__", "") or "")

    # If something already injected a wrong "config" module, evict it.
    if cfg_mod is not None and cfg_file and cfg_file != expected_cfg:
        sys.modules.pop("config", None)

    # Pre-import the in-repo config package so later imports use sys.modules
    # (even if sys.path gets mutated by third-party packages).
    cfg = importlib.import_module("config")
    cfg_file2 = str(getattr(cfg, "__file__", "") or "")
    if cfg_file2 and cfg_file2 != expected_cfg:
        raise ImportError(
            f"Unexpected config module origin: {cfg_file2} (expected {expected_cfg})"
        )


def _looks_like_pytest_invocation(argv: list[str]) -> bool:
    if not argv:
        return False
    argv0 = Path(str(argv[0])).name.lower()
    if argv0.startswith("pytest"):
        return True
    return "-m" in argv and any(str(arg) == "pytest" for arg in argv)


def _default_pytest_coverage_dir(repo_root: Path, *, in_docker: bool | None = None) -> Path:
    if in_docker is None:
        in_docker = _is_running_in_docker()
    if in_docker:
        return Path("/tmp/trad_coverage")
    return repo_root / "reports" / "coverage"


def _build_pytest_coverage_file(repo_root: Path, *, pid: int | None = None, host: str | None = None) -> Path:
    safe_host = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (host or socket.gethostname()))
    process_id = int(pid if pid is not None else os.getpid())
    unique = uuid.uuid4().hex[:8]
    return _default_pytest_coverage_dir(repo_root) / f".coverage.pytest.{safe_host}.pid{process_id}.{unique}"


def _configure_pytest_coverage_file(repo_root: Path) -> None:
    """Give ad-hoc pytest runs an isolated coverage base file.

    This keeps concurrent Docker pytest invocations from racing on the same
    sqlite coverage database. Explicit COVERAGE_FILE values (for CI or a manual
    full coverage combine flow) always win.
    """
    if os.environ.get("COVERAGE_FILE"):
        return
    if not _looks_like_pytest_invocation(sys.argv):
        return
    try:
        coverage_file = _build_pytest_coverage_file(repo_root)
        coverage_file.parent.mkdir(parents=True, exist_ok=True)
        os.environ["COVERAGE_FILE"] = str(coverage_file)
    except (OSError, RuntimeError, ValueError):
        return


_REPO_ROOT = Path(__file__).resolve().parent
_ensure_repo_root_on_syspath(_REPO_ROOT)
_configure_pytest_coverage_file(_REPO_ROOT)
_stabilize_config_import(_REPO_ROOT)
