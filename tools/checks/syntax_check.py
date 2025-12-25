#!/usr/bin/env python3
"""Smart syntax check driver backed by .smart_syntax_check.toml."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import toml  # type: ignore[import-untyped]


class SmartSyntaxChecker:
    """Coordinates incremental and fallback syntax checks."""

    def __init__(self, config_path: str = ".smart_syntax_check.toml") -> None:
        self.project_root = Path.cwd()
        self.config_path = self.project_root / config_path
        self.config = self._load_config()
        reporting = self.config.get("reporting", {})
        self.cache_file = Path("logs/syntax_check_cache.json")
        self.performance_log = Path(
            reporting.get("performance_log", "logs/syntax_check_performance.log"),
        )

        self.cache_file.parent.mkdir(exist_ok=True)
        self.performance_log.parent.mkdir(exist_ok=True)

    # --------------------------------------------------------------------- #
    # Configuration helpers
    # --------------------------------------------------------------------- #
    def _load_config(self) -> dict[str, Any]:
        if not self.config_path.exists():
            return self._default_config()

        try:
            return toml.load(self.config_path)
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[warn]  Failed to load {self.config_path}, using defaults: {exc}")
            return self._default_config()

    @staticmethod
    def _default_config() -> dict[str, Any]:
        return {
            "triggers": {
                "min_modified_files": 8,
                "core_directories": ["zinfra/", "config/", "services/"],
                "core_directory_full_threshold": 1,
                "critical_files": ["requirements.txt", "pyproject.toml", "app.py"],
            },
            "alternatives": {
                "use_quick_syntax": True,
                "quick_check_hours": 24,
                "use_ruff_syntax": True,
                "incremental_check": True,
                "max_files_for_incremental": 10,
            },
            "skip_conditions": {
                "skip_directories": ["docs/", "tests/fixtures/", "data/", "logs/", "backups/"],
                "skip_file_types": ["*.md", "*.json"],
            },
            "performance": {
                "enable_cache": True,
                "cache_duration_hours": 24,
                "timeout_seconds": 300,
            },
            "reporting": {
                "track_performance": True,
                "log_skipped_checks": True,
            },
            "integration": {
                "force_full_check_in_ci": True,
            },
        }

    # --------------------------------------------------------------------- #
    # Git helpers
    # --------------------------------------------------------------------- #
    def _get_modified_files(self) -> list[Path]:
        try:
            result = subprocess.run(
                ["git", "status", "--porcelain"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
                cwd=self.project_root,
            )
        except Exception:  # pragma: no cover - defensive
            return []

        if result.returncode != 0:
            return []

        modified: list[Path] = []
        for line in result.stdout.splitlines():
            if not line or len(line) < 4:
                continue
            candidate = Path(line[3:].strip())
            if candidate.suffix == ".py" and candidate.exists():
                modified.append(candidate)
        return modified

    # --------------------------------------------------------------------- #
    # Decision helpers
    # --------------------------------------------------------------------- #
    def _should_skip_check(self, modified_files: list[Path]) -> bool:
        if not modified_files:
            return False

        skip_dirs = [
            d.replace("\\", "/")
            for d in self.config.get("skip_conditions", {}).get("skip_directories", [])
        ]
        normalized = [str(path).replace("\\", "/") for path in modified_files]

        return all(any(path.startswith(skip_dir) for skip_dir in skip_dirs) for path in normalized)

    def _should_trigger_full_check(self, modified_files: list[Path]) -> bool:
        triggers = self.config.get("triggers", {})
        normalized = [str(path).replace("\\", "/") for path in modified_files]

        min_files = triggers.get("min_modified_files", 8)
        if len(modified_files) >= min_files:
            return True

        critical = {item.replace("\\", "/") for item in triggers.get("critical_files", [])}
        if critical and any(path in critical for path in normalized):
            return True

        force_full_ci = self.config.get("integration", {}).get("force_full_check_in_ci", True)
        allow_ci_incremental = os.getenv("SMART_SYNTAX_ALLOW_INCREMENTAL_IN_CI")
        if os.getenv("CI") and force_full_ci and not allow_ci_incremental:
            return True

        core_dirs = [d.replace("\\", "/") for d in triggers.get("core_directories", [])]
        if core_dirs:
            threshold = triggers.get("core_directory_full_threshold", 1)
            if threshold <= 0:
                threshold = 1
            touches = sum(
                1
                for path in normalized
                if any(path.startswith(directory) for directory in core_dirs)
            )
            if touches >= threshold:
                return True

        return False

    # --------------------------------------------------------------------- #
    # Cache helpers
    # --------------------------------------------------------------------- #
    def _load_cache(self) -> dict[str, Any]:
        if not self.cache_file.exists():
            return {}
        try:
            with open(self.cache_file, encoding="utf-8") as handle:
                return json.load(handle)
        except Exception:  # pragma: no cover - defensive
            return {}

    def _save_cache(self, cache_data: dict[str, Any]) -> None:
        try:
            with open(self.cache_file, "w", encoding="utf-8") as handle:
                json.dump(cache_data, handle, indent=2)
        except Exception:  # pragma: no cover - defensive
            pass

    @staticmethod
    def _file_hash(path: Path) -> str:
        try:
            with open(path, "rb") as handle:
                return hashlib.md5(handle.read()).hexdigest()
        except Exception:  # pragma: no cover - defensive
            return ""

    def _is_cache_valid(self, path: Path, cache_data: dict[str, Any]) -> bool:
        if not self.config.get("performance", {}).get("enable_cache", True):
            return False

        key = str(path)
        cached = cache_data.get(key)
        if not cached:
            return False

        duration_hours = self.config.get("performance", {}).get("cache_duration_hours", 24)
        if time.time() - cached.get("timestamp", 0) > duration_hours * 3600:
            return False

        return cached.get("hash") == self._file_hash(path)

    def _update_cache(self, files: list[Path]) -> None:
        cache_data = self._load_cache()
        for file_path in files:
            cache_data[str(file_path)] = {
                "timestamp": time.time(),
                "hash": self._file_hash(file_path),
                "status": "passed",
            }
        self._save_cache(cache_data)

    # --------------------------------------------------------------------- #
    # Checker implementations
    # --------------------------------------------------------------------- #
    def _run_quick_syntax_check(self, files: list[Path]) -> bool:
        alternatives = self.config.get("alternatives", {})
        if not alternatives.get("use_quick_syntax", False):
            return False

        # Build a minimal directory list to keep the run fast.
        unique_dirs = sorted({str(path.parent).replace("\\", "/") for path in files})
        if not unique_dirs:
            return True

        cmd = [sys.executable, "tools/checks/quick_syntax_check.py", "--dirs", *unique_dirs]
        if alternatives.get("quick_check_hours"):
            cmd.extend(["--incremental", "--hours", str(alternatives["quick_check_hours"])])

        result = subprocess.run(
            cmd, check=False, capture_output=True, text=True, cwd=self.project_root
        )
        if result.returncode == 0:
            return True

        print("[warn]  quick_syntax_check.py reported issues; falling back to deeper checks.")
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr)
        return False

    def _run_ruff_syntax_check(self, files: list[Path]) -> bool:
        if not files:
            return True
        alternatives = self.config.get("alternatives", {})
        if not alternatives.get("use_ruff_syntax", True):
            return False

        file_paths = [str(file) for file in files]
        rules = alternatives.get("ruff_syntax_rules", ["E", "F"])
        cmd = ["ruff", "check", "--select", ",".join(rules), *file_paths]

        try:
            result = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
                timeout=60,
            )
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[warn]  Ruff syntax check failed: {exc}")
            return False

        if result.returncode == 0:
            return True

        print("[warn]  Ruff reported issues:")
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr)
        return False

    def _run_incremental_check(self, modified_files: list[Path]) -> bool:
        alternatives = self.config.get("alternatives", {})
        if not alternatives.get("incremental_check", True):
            return self._run_compileall_check(modified_files)

        cache_data = self._load_cache()
        files_to_check = [
            path for path in modified_files if not self._is_cache_valid(path, cache_data)
        ]

        if not files_to_check:
            print("[ok] All modified files passed cached syntax checks; skipping re-run.")
            return True

        print(f"[incremental] Incremental syntax check for {len(files_to_check)} file(s).")

        # First attempt: quick syntax check script.
        if self._run_quick_syntax_check(files_to_check):
            self._update_cache(files_to_check)
            return True

        # Second attempt: ruff syntax validation.
        if self._run_ruff_syntax_check(files_to_check):
            self._update_cache(files_to_check)
            return True

        print("[fallback] Falling back to smart syntax check for the affected files.")
        if self._run_compileall_check(files_to_check):
            self._update_cache(files_to_check)
            return True

        return False

    def _run_compileall_check(self, files: list[Path] | None = None) -> bool:
        try:
            if files:
                cmd = [
                    sys.executable,
                    "-c",
                    "import py_compile, sys; "
                    "[py_compile.compile(p, doraise=True) for p in sys.argv[1:]]",
                    *[str(path) for path in files],
                ]
            else:
                cmd = [sys.executable, "tools/checks/smart_syntax_check.py"]

            result = subprocess.run(
                cmd, check=False, capture_output=True, text=True, cwd=self.project_root
            )
            if result.returncode == 0:
                return True

            if files:
                print("[warn]  py_compile reported errors:")
            else:
                print("[warn]  smart_syntax_check.py reported errors:")
            if result.stdout:
                print(result.stdout)
            if result.stderr:
                print(result.stderr)

        except Exception as exc:  # pragma: no cover - defensive
            if files:
                print(f"[warn]  py_compile execution failed: {exc}")
            else:
                print(f"[warn]  smart_syntax_check.py execution failed: {exc}")

        print("[full-check] Falling back to python -m compileall for reliability...")
        return self._run_compileall_fallback(files)

    def _run_compileall_fallback(self, files: list[Path] | None = None) -> bool:
        try:
            timeout = self.config.get("performance", {}).get("timeout_seconds", 300)
            if files:
                cmd = [sys.executable, "-m", "compileall", "-q", *[str(path) for path in files]]
            else:
                cmd = [sys.executable, "-m", "compileall", "-q", "."]

            result = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            print("[timeout]  compileall timed out.")
            return False
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[warn]  compileall execution failed: {exc}")
            return False

        if result.returncode != 0:
            print("[warn]  compileall reported syntax errors:")
            if result.stdout:
                print(result.stdout)
            if result.stderr:
                print(result.stderr)
            return False

        return True

    # --------------------------------------------------------------------- #
    # Logging
    # --------------------------------------------------------------------- #
    def _log_performance(self, check_type: str, duration: float, file_count: int) -> None:
        reporting = self.config.get("reporting", {})
        if not reporting.get("track_performance", True):
            return

        entry = {
            "timestamp": time.time(),
            "check_type": check_type,
            "duration": duration,
            "file_count": file_count,
        }
        try:
            with open(self.performance_log, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry) + "\n")
        except Exception:  # pragma: no cover - defensive
            pass

    # --------------------------------------------------------------------- #
    # Public entrypoint
    # --------------------------------------------------------------------- #
    def run_check(self) -> bool:
        start = time.time()
        print("[smart-check] Smart syntax check starting...")

        modified_files = self._get_modified_files()
        if self._should_skip_check(modified_files):
            print("[skip]  Only skip-listed paths changed; skipping syntax check.")
            return True

        if self._should_trigger_full_check(modified_files):
            print("[full-check] Full syntax check required.")
            success = self._run_compileall_check()
            check_type = "full"
            file_count = -1
        else:
            max_incremental = self.config.get("alternatives", {}).get(
                "max_files_for_incremental",
                10,
            )
            if len(modified_files) <= max_incremental:
                success = self._run_incremental_check(modified_files)
                check_type = "incremental"
                file_count = len(modified_files)
            else:
                print("[full-check] Too many files for incremental run; using smart full check.")
                success = self._run_compileall_check()
                check_type = "full"
                file_count = len(modified_files)

        duration = time.time() - start
        self._log_performance(check_type, duration, file_count)

        if success:
            print(f"[ok] Syntax check passed ({check_type}, {duration:.2f}s)")
        else:
            print(f"[fail] Syntax check failed ({check_type}, {duration:.2f}s)")
        return success


def main() -> None:
    checker = SmartSyntaxChecker()
    success = checker.run_check()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
