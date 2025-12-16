
#!/usr/bin/env python3
"""Lightweight project backup helper.

This script generates a trimmed backup archive that keeps source code,
configuration, and sample assets required to rebuild the project while
excluding log files, caches, and other runtime artefacts.
"""

from __future__ import annotations

import datetime
import fnmatch
import os
import zipfile
from pathlib import Path


class ProjectBackup:
    """Create a curated backup archive for the repository."""

    def __init__(self, project_root: str):
        self.project_root = Path(project_root).resolve()
        self.backup_dir = self.project_root / "backups"
        self.backup_dir.mkdir(exist_ok=True)

        # Directory names that are safe to exclude regardless of depth.
        self.excluded_dir_names: set[str] = {
            ".git", ".svn", ".hg",
            ".pytest_cache", ".mypy_cache", ".ruff_cache", "__pycache__", ".benchmarks",
            "venv", "env", "ENV", ".vscode", ".idea",
            "build", "dist", ".eggs",
            "runtime_data", "test_cache", "test_models", "data_cache",
            "_audit_out",
        }

        # Directories that must be excluded when the relative path matches exactly.
        self.excluded_relative_dirs: set[Path] = {
            Path("logs"),
            Path("backups"),
            Path("backup"),
            Path("reports"),
            Path("hpo_results"),
            Path("DOCS"),
            Path("LOGS"),
            Path(".trae"),
            Path("docker_data/data/trad_data/unified/cache"),
            Path("docker_data/data/trad_data/unified/raw"),
            Path("core_backup_20251004_215204"),
            Path("backups/extracted_temp"),
        }

        # Directory prefixes that should be excluded (relative path, POSIX style).
        self.excluded_dir_prefixes: set[str] = {
            "zservices/backtest/results/backtest_",
        }

        # File glob patterns that should be skipped.
        self.excluded_files: set[str] = {
            "*.log", "*.bak", "*.tmp",
            "*.zip", "*.tar.gz", "*.tar.xz", "*.7z", "*.rar",
            "*.pyc", "*.pyo", "*.pyd", "*$py.class",
            "*.test_result.txt", "*.test_output.txt", "*.debug_output.txt",
            "debug_*.py", "temp_*.py", "quick_*.py", "final_*.py",
            "step_*.py", "verify_*.py", "diagnose_*.py",
            "direct_fix.py", "manual_fix.py", "simple_fix.py", "test_debug.py",
            "check_*.txt", "_lint.out",
            "*.csv", "*.parquet", "*.feather", "*.h5", "*.hdf5",
            "*.db", "*.sqlite", "*.sqlite3",
            "大型文件代码分析报告.md", "web_interface_evaluation_report.md",
            "test_plot.png", "get-pip.py",
            "mock_data.csv",
        }

        # Configuration files that should be retained even if they match an excluded pattern.
        self.important_config_files: set[str] = {
            "config/*.json",
            "pyproject.toml", "requirements.txt", "setup.cfg",
            ".env.example", ".editorconfig", ".coveragerc",
            "mypy.ini", "pytest.ini",
            "Dockerfile", "docker-compose.yml",
        }

        # Sample data files required by default configurations.
        self.important_data_files: set[Path] = {
            Path("trad_data/mock_data.csv"),
        }

    def is_excluded_dir(self, dir_path: Path) -> bool:
        """Return True if the directory should not be traversed."""
        if dir_path == self.project_root:
            return False

        try:
            relative_path = dir_path.relative_to(self.project_root)
        except ValueError:
            return True

        if relative_path in self.excluded_relative_dirs:
            return True

        relative_posix = relative_path.as_posix()
        if any(relative_posix.startswith(prefix) for prefix in self.excluded_dir_prefixes):
            return True

        if any(part in self.excluded_dir_names for part in relative_path.parts):
            return True

        return False

    def is_excluded_file(self, file_path: Path) -> bool:
        """Return True if the file should be skipped from the archive."""
        relative_path = file_path.relative_to(self.project_root)

        for pattern in self.important_config_files:
            if fnmatch.fnmatch(str(relative_path), pattern):
                return False

        if relative_path in self.important_data_files:
            return False

        filename = file_path.name
        for pattern in self.excluded_files:
            if fnmatch.fnmatch(filename, pattern) or fnmatch.fnmatch(str(relative_path), pattern):
                return True

        return False

    def should_include_file(self, file_path: Path) -> bool:
        """Determine whether a file belongs to the backup."""
        if self.is_excluded_file(file_path):
            return False

        parent = file_path.parent
        while parent != self.project_root and parent != parent.parent:
            if self.is_excluded_dir(parent):
                return False
            parent = parent.parent

        return True

    def should_include_directory(self, dir_path: Path) -> bool:
        """Determine whether a directory should be traversed."""
        return not self.is_excluded_dir(dir_path)

    def get_files_to_backup(self) -> list[Path]:
        """Collect all files that should be written to the archive."""
        files_to_backup: list[Path] = []

        for root, dirs, files in os.walk(self.project_root):
            root_path = Path(root)

            if self.is_excluded_dir(root_path):
                dirs[:] = []
                continue

            dirs[:] = [d for d in dirs if self.should_include_directory(root_path / d)]

            for filename in files:
                file_path = root_path / filename
                if self.should_include_file(file_path):
                    files_to_backup.append(file_path)

        return files_to_backup

    def create_backup(self) -> str:
        """Create a zip archive with all curated project files."""
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"trad_{timestamp}.zip"
        backup_path = self.backup_dir / backup_filename

        files_to_backup = self.get_files_to_backup()
        if not files_to_backup:
            print("No files were selected for backup.")
            return ""

        print(f"Creating backup archive {backup_filename} ...")
        print(f"Including {len(files_to_backup)} files.")

        try:
            with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for file_path in files_to_backup:
                    archive.write(file_path, file_path.relative_to(self.project_root))

            size_mb = backup_path.stat().st_size / 1024 / 1024
            print(f"Backup written to {backup_path} ({size_mb:.2f} MB).")
            return str(backup_path)
        except Exception as exc:  # pragma: no cover - best effort logging
            print(f"Failed to create backup: {exc}")
            return ""

    def show_backup_summary(self) -> None:
        """Print a short summary of the curated content."""
        files_to_backup = self.get_files_to_backup()
        if not files_to_backup:
            print("No files were selected for backup.")
            return

        total_size = 0
        by_extension: dict[str, dict[str, float]] = {}

        for file_path in files_to_backup:
            ext = file_path.suffix.lower() or "<no-ext>"
            try:
                size = file_path.stat().st_size
            except OSError:
                size = 0

            bucket = by_extension.setdefault(ext, {"count": 0, "size": 0.0})
            bucket["count"] += 1
            bucket["size"] += size
            total_size += size

        print("Backup summary")
        print("=" * 40)
        print(f"Files: {len(files_to_backup)}")
        print(f"Total size: {total_size / 1024 / 1024:.2f} MB")
        print()
        print("By extension:")
        for ext, stats in sorted(by_extension.items(),
                                key=lambda item: item[1]["size"], reverse=True):
            size_kb = stats["size"] / 1024
            print(f"  {ext:12} {stats['count']:6} files {size_kb:10.2f} KB")

        try:
            all_files = [
                Path(root) / name
                for root, _dirs, files in os.walk(self.project_root)
                for name in files
            ]
            excluded_count = len(all_files) - len(files_to_backup)
            if excluded_count > 0:
                print()
                print(f"Excluded files: {excluded_count}")
        except Exception:
            pass


def main() -> None:
        """Entry point for CLI usage."""
        import sys

        project_root = Path(__file__).resolve().parent.parent
        print("Project backup utility")
        print("=" * 40)
        print(f"Project root: {project_root}")
        print(f"Backup location: {project_root / 'backups'}")

        backup_tool = ProjectBackup(str(project_root))
        backup_tool.show_backup_summary()

        auto_mode = len(sys.argv) > 1 and sys.argv[1] == "--auto"
        if auto_mode:
            backup_tool.create_backup()
            return

        answer = input("Create backup now? [y/N]: ").strip().lower()
        if answer == "y":
            backup_tool.create_backup()
        else:
            print("Backup skipped.")


if __name__ == "__main__":
    main()
