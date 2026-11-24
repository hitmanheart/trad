#!/usr/bin/env python3
"""
文件路径：tools/checks/run_mutation_profile.py
文件名：run_mutation_profile.py
文件职责：安全运行已声明的 mutation profile，确保 mutmut 失败、超时或中断后不会留下源码变异。
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from tools.checks.quality_governance_gate import MUTATION_PROFILES, MutationProfile


@dataclass(frozen=True)
class SnapshotFile:
    path: Path
    content: bytes


@dataclass(frozen=True)
class CommandResult:
    return_code: int
    stdout: str
    stderr: str
    timed_out: bool


@dataclass(frozen=True)
class PatchFile:
    path: Path
    created: bool


def _write_stdout_line(text: str) -> None:
    sys.stdout.write(str(text) + "\n")


def _find_profile(name: str) -> MutationProfile:
    for profile in MUTATION_PROFILES:
        if profile.name == name:
            return profile
    known = ", ".join(profile.name for profile in MUTATION_PROFILES)
    raise ValueError(f"Unknown mutation profile: {name}; known={known}")


def _iter_snapshot_paths(repo_root: Path, profile_paths: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for rel in profile_paths:
        path = repo_root / rel
        if path.is_file() and path.suffix == ".py":
            out.append(path)
            continue
        if path.is_dir():
            out.extend(sorted(item for item in path.rglob("*.py") if item.is_file()))
            continue
        raise FileNotFoundError(f"Mutation profile path not found or not Python: {rel}")
    return sorted(set(out))


def _snapshot(paths: list[Path]) -> list[SnapshotFile]:
    return [SnapshotFile(path=path, content=path.read_bytes()) for path in paths]


def _clear_mutmut_cache(repo_root: Path) -> bool:
    cache = repo_root / ".mutmut-cache"
    if not cache.exists():
        return False
    if cache.is_file():
        cache.unlink()
        return True
    raise IsADirectoryError(f"Refuse to remove directory cache: {cache}")


def _read_mutation_status_counts(repo_root: Path) -> dict[str, int]:
    cache = repo_root / ".mutmut-cache"
    if not cache.is_file():
        return {}
    conn = sqlite3.connect(str(cache))
    try:
        rows = conn.execute("select status, count(*) from Mutant group by status order by status").fetchall()
    finally:
        conn.close()
    return {str(status): int(count) for status, count in rows}


def _restore_changed(snapshot: list[SnapshotFile]) -> list[str]:
    restored: list[str] = []
    for item in snapshot:
        if item.path.read_bytes() != item.content:
            item.path.write_bytes(item.content)
            restored.append(str(item.path))
    return restored


def _build_patch_file(profile: MutationProfile) -> PatchFile:
    if not profile.patch_lines:
        return PatchFile(path=Path(), created=False)
    if len(profile.paths_to_mutate) != 1:
        raise ValueError("patch_lines profiles must target exactly one path")
    rel_path = profile.paths_to_mutate[0]
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".patch", delete=False) as fh:
        fh.write(f"diff --git {rel_path} {rel_path}\n")
        fh.write(f"--- {rel_path}\n")
        fh.write(f"+++ {rel_path}\n")
        for line_no in profile.patch_lines:
            fh.write(f"@@ -{line_no - 1},0 +{line_no},1 @@\n")
            fh.write("+mutation-profile-line\n")
        return PatchFile(path=Path(fh.name), created=True)


def _remove_patch_file(patch_file: PatchFile) -> None:
    if patch_file.created and patch_file.path.exists():
        patch_file.path.unlink()


def _build_command(profile_name: str, patch_file: Path | None = None) -> tuple[list[str], tuple[str, ...]]:
    profile = _find_profile(profile_name)
    command_text = profile.command(str(patch_file) if patch_file else "")
    return [*shlex.split(command_text), "--CI", "--simple-output", "--no-progress"], profile.paths_to_mutate


def _build_coverage_command(profile: MutationProfile) -> list[str]:
    if profile.coverage_command:
        return ["sh", "-lc", profile.coverage_command]
    return ["coverage", "run", "-m", *shlex.split(profile.runner)]


def _kill_mutation_process_group(proc: subprocess.Popen[str]) -> None:
    try:
        if os.name == "posix":
            # A worker can ignore SIGTERM and keep the output pipes open.
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass


def _run_mutmut_command(*, command: list[str], repo_root: Path, timeout_seconds: int) -> CommandResult:
    proc = subprocess.Popen(
        command,
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=(os.name == "posix"),
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout_seconds)
        return CommandResult(
            return_code=int(proc.returncode or 0),
            stdout=stdout,
            stderr=stderr,
            timed_out=False,
        )
    except subprocess.TimeoutExpired:
        _kill_mutation_process_group(proc)
        stdout, stderr = proc.communicate()
        return CommandResult(
            return_code=124,
            stdout=stdout,
            stderr=stderr,
            timed_out=True,
        )
    except KeyboardInterrupt:
        _kill_mutation_process_group(proc)
        proc.communicate()
        raise


def run_profile(*, repo_root: Path, profile_name: str, timeout_seconds: int) -> dict[str, object]:
    profile = _find_profile(profile_name)
    patch_file = _build_patch_file(profile)
    command, profile_paths = _build_command(profile_name, patch_file.path if patch_file.created else None)
    snapshot_paths = _iter_snapshot_paths(repo_root, profile_paths)
    before = _snapshot(snapshot_paths)
    coverage_result: CommandResult | None = None
    cleared_cache = _clear_mutmut_cache(repo_root)

    try:
        if profile.use_coverage:
            coverage_result = _run_mutmut_command(
                command=_build_coverage_command(profile),
                repo_root=repo_root,
                timeout_seconds=min(timeout_seconds, 60),
            )
            if coverage_result.return_code != 0:
                result = coverage_result
                return {
                    "profile": profile_name,
                    "command": command,
                    "coverage_command": _build_coverage_command(profile),
                    "return_code": result.return_code,
                    "raw_return_code": result.return_code,
                    "timed_out": result.timed_out,
                    "cleared_cache": cleared_cache,
                    "snapshot_files": len(before),
                    "restored_files": [],
                    "stdout_tail": result.stdout[-4000:],
                    "stderr_tail": result.stderr[-4000:],
                }
        result = _run_mutmut_command(
            command=command,
            repo_root=repo_root,
            timeout_seconds=timeout_seconds,
        )
    finally:
        restored = _restore_changed(before)
        _remove_patch_file(patch_file)

    safe_return_code = result.return_code
    if restored and safe_return_code == 0:
        safe_return_code = 2
    mutation_status_counts = _read_mutation_status_counts(repo_root)
    mutation_total = sum(mutation_status_counts.values())
    killed = mutation_status_counts.get("ok_killed", 0)
    kill_rate = killed / mutation_total if mutation_total > 0 else 0.0
    if safe_return_code == 0 and mutation_total == 0:
        safe_return_code = 3

    return {
        "profile": profile_name,
        "command": command,
        "coverage_command": _build_coverage_command(profile) if profile.use_coverage else [],
        "coverage_return_code": coverage_result.return_code if coverage_result is not None else None,
        "patch_lines": list(profile.patch_lines),
        "mutation_status_counts": mutation_status_counts,
        "mutation_total": mutation_total,
        "kill_rate": kill_rate,
        "return_code": safe_return_code,
        "raw_return_code": result.return_code,
        "timed_out": result.timed_out,
        "cleared_cache": cleared_cache,
        "snapshot_files": len(before),
        "restored_files": [str(Path(path).relative_to(repo_root)) for path in restored],
        "stdout_tail": result.stdout[-4000:],
        "stderr_tail": result.stderr[-4000:],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a declared mutmut profile without leaving mutated source files behind.")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--profile", required=True, choices=[profile.name for profile in MUTATION_PROFILES])
    parser.add_argument("--timeout-seconds", type=int, default=120)
    args = parser.parse_args(argv)

    report = run_profile(
        repo_root=Path(str(args.repo_root)).resolve(),
        profile_name=str(args.profile),
        timeout_seconds=int(args.timeout_seconds),
    )
    _write_stdout_line(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return_code = report.get("return_code")
    return return_code if isinstance(return_code, int) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
