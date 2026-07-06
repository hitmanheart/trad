"""Tests for SafeCommitExecutor helpers that do not mutate Git state."""

from __future__ import annotations

from aicommit.safe_commit_executor import SafeCommitExecutor


def test_safe_commit_executor_resolves_project_scripts(tmp_path) -> None:
    executor = SafeCommitExecutor(project_root=str(tmp_path))

    assert executor.project_root == tmp_path
    assert executor.safe_commit_script == tmp_path / "safe_commit.ps1"
    assert executor.check_encoding_script == tmp_path / "scripts" / "check_encoding_clean.py"


def test_check_file_encoding_ignores_non_python_files(tmp_path) -> None:
    executor = SafeCommitExecutor(project_root=str(tmp_path))

    assert executor._check_file_encoding(["README.md", "docs/design.txt"]) == []


def test_check_file_encoding_reports_missing_checker_for_python_files(tmp_path) -> None:
    executor = SafeCommitExecutor(project_root=str(tmp_path))

    issues = executor._check_file_encoding(["tests/demo.py"])

    assert issues == ["Encoding check script not found, skipping encoding check"]


def test_utf8_round_trip_for_safe_commit_messages() -> None:
    messages = (
        "Fix encoding issues in test files",
        "Quality Checkpoint",
        "Backup Checkpoint",
    )

    for message in messages:
        assert message.encode("utf-8").decode("utf-8") == message
