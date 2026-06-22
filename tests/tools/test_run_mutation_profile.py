"""
文件路径：tests/tools/test_run_mutation_profile.py
文件名：test_run_mutation_profile.py
文件职责：验证 mutation profile 安全 runner 在 mutmut 改写源码后会自动恢复目标文件。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.checks import run_mutation_profile


@pytest.fixture
def mutation_profile_target(tmp_path: Path) -> tuple[Path, str]:
    target = tmp_path / "tools" / "checks" / "quality_governance_gate.py"
    target.parent.mkdir(parents=True)
    original = "VALUE = True\n"
    target.write_text(original, encoding="utf-8")
    return target, original


def test_run_mutation_profile_restores_mutated_target_file(
    monkeypatch,
    tmp_path: Path,
    mutation_profile_target: tuple[Path, str],
) -> None:
    target, original = mutation_profile_target

    def fake_run(*, command: list[str], repo_root: Path, timeout_seconds: int) -> run_mutation_profile.CommandResult:
        target.write_text("VALUE = False\n", encoding="utf-8")
        return run_mutation_profile.CommandResult(
            return_code=0,
            stdout="survived",
            stderr="",
            timed_out=False,
        )

    monkeypatch.setattr(run_mutation_profile, "_run_mutmut_command", fake_run)

    report = run_mutation_profile.run_profile(
        repo_root=tmp_path,
        profile_name="tools",
        timeout_seconds=10,
    )

    assert target.read_text(encoding="utf-8") == original
    assert report["raw_return_code"] == 0
    assert report["return_code"] == 2
    assert report["restored_files"] == ["tools/checks/quality_governance_gate.py"]


def test_run_mutation_profile_restores_target_file_after_timeout(
    monkeypatch,
    tmp_path: Path,
    mutation_profile_target: tuple[Path, str],
) -> None:
    target, original = mutation_profile_target

    def fake_run(*, command: list[str], repo_root: Path, timeout_seconds: int) -> run_mutation_profile.CommandResult:
        target.write_text("VALUE = False\n", encoding="utf-8")
        return run_mutation_profile.CommandResult(
            return_code=124,
            stdout="timeout",
            stderr="",
            timed_out=True,
        )

    monkeypatch.setattr(run_mutation_profile, "_run_mutmut_command", fake_run)

    report = run_mutation_profile.run_profile(
        repo_root=tmp_path,
        profile_name="tools",
        timeout_seconds=1,
    )

    assert target.read_text(encoding="utf-8") == original
    assert report["return_code"] == 124
    assert report["timed_out"] is True
    assert report["restored_files"] == ["tools/checks/quality_governance_gate.py"]


def test_run_mutation_profile_clears_generated_mutmut_cache_file(
    monkeypatch,
    tmp_path: Path,
    mutation_profile_target: tuple[Path, str],
) -> None:
    _target, _original = mutation_profile_target
    cache = tmp_path / ".mutmut-cache"
    cache.write_bytes(b"cache")

    def fake_run(*, command: list[str], repo_root: Path, timeout_seconds: int) -> run_mutation_profile.CommandResult:
        return run_mutation_profile.CommandResult(
            return_code=0,
            stdout="ok",
            stderr="",
            timed_out=False,
        )

    monkeypatch.setattr(run_mutation_profile, "_run_mutmut_command", fake_run)

    report = run_mutation_profile.run_profile(
        repo_root=tmp_path,
        profile_name="tools",
        timeout_seconds=10,
    )

    assert cache.exists() is False
    assert report["cleared_cache"] is True
    assert report["mutation_total"] == 0
    assert report["kill_rate"] == 0.0
    assert report["return_code"] == 3
