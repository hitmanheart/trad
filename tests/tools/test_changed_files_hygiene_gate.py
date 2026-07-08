"""
文件路径：tests/tools/test_changed_files_hygiene_gate.py
文件名：test_changed_files_hygiene_gate.py
文件职责：验证 changed_files_hygiene_gate 只阻断已修改生产文件中的高噪音问题，非生产文件仅提醒不阻断。
"""

from __future__ import annotations

from tools.checks import changed_files_hygiene_gate as gate


def test_changed_files_hygiene_gate_blocks_print_in_changed_production_file(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["zservices/foo.py"])
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["zservices/foo.py:10:5: T201 `print` found"],
    )
    assert gate.main([]) == 1


def test_changed_files_hygiene_gate_blocks_assert_in_changed_production_file(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["zservices/foo.py"])
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["zservices/foo.py:10:5: S101 Use of `assert` detected"],
    )
    assert gate.main([]) == 1


def test_changed_files_hygiene_gate_blocks_logging_fstring_in_changed_production_file(
    monkeypatch,
) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["zservices/foo.py"])
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["zservices/foo.py:10:5: G004 Logging statement uses f-string"],
    )
    assert gate.main([]) == 1


def test_changed_files_hygiene_gate_allows_assert_in_changed_test_file(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["tests/unit/test_foo.py"])
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tests/unit/test_foo.py:8:5: S101 Use of `assert` detected"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_test_file(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["tests/unit/test_foo.py"])
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tests/unit/test_foo.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_check_tool(monkeypatch) -> None:
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["tools/checks/example_check.py"],
    )
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tools/checks/example_check.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_dev_tool(monkeypatch) -> None:
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["tools/dev/rebuild_metadata.py"],
    )
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tools/dev/rebuild_metadata.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_pytest_helper(monkeypatch) -> None:
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["tools/pytest/testing/run_pytest.py"],
    )
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tools/pytest/testing/run_pytest.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_root_show_tool(monkeypatch) -> None:
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["tools/show_rl_training_progress.py"],
    )
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tools/show_rl_training_progress.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_root_submit_tool(monkeypatch) -> None:
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["tools/submit_phase0_offline_compare_request.py"],
    )
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tools/submit_phase0_offline_compare_request.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_root_compare_tool(monkeypatch) -> None:
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["tools/run_light_formal_vs_raw_compare_standard.py"],
    )
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tools/run_light_formal_vs_raw_compare_standard.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_allows_print_in_changed_research_tool(monkeypatch) -> None:
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["tools/run_optuna_research_once.py"],
    )
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tools/run_optuna_research_once.py:8:5: T201 `print` found"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_reports_ann_as_reminder_only(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["zservices/foo.py"])
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["zservices/foo.py:4:1: ANN001 Missing type annotation for function argument `x`"],
    )
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_reports_long_function_as_reminder_only(
    monkeypatch,
    tmp_path,
    capsys,
) -> None:
    source_path = tmp_path / "zservices" / "foo.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join("    x = 1" for _ in range(gate.LONG_FUNCTION_LINE_LIMIT + 1))
    source_path.write_text(f"def oversized_entrypoint():\n{body}\n", encoding="utf-8")
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["zservices/foo.py"])
    monkeypatch.setattr(gate, "_run_ruff_for_files", lambda **_: [])

    assert gate.main(["--repo-root", str(tmp_path)]) == 0

    out = capsys.readouterr().out
    assert "LONG_FUNCTION_REMINDER" in out
    assert "oversized_entrypoint" in out
    assert "policy=extract-pure-helper-on-touch" in out
    assert "OK: no blocking hygiene findings" in out


def test_changed_files_hygiene_gate_marks_sensitive_long_function_for_single_assessment(
    monkeypatch,
    tmp_path,
    capsys,
) -> None:
    source_path = tmp_path / "zservices" / "trading" / "foo.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join("    x = 1" for _ in range(gate.LONG_FUNCTION_LINE_LIMIT + 1))
    source_path.write_text(f"def generate_plan():\n{body}\n", encoding="utf-8")
    monkeypatch.setattr(
        gate,
        "_resolve_changed_python_files",
        lambda **_: ["zservices/trading/foo.py"],
    )
    monkeypatch.setattr(gate, "_run_ruff_for_files", lambda **_: [])

    assert gate.main(["--repo-root", str(tmp_path)]) == 0

    out = capsys.readouterr().out
    assert "LONG_FUNCTION_REMINDER" in out
    assert "policy=single-assess-first" in out
    assert "OK: no blocking hygiene findings" in out


def test_changed_files_hygiene_gate_does_not_report_short_functions(
    monkeypatch,
    tmp_path,
    capsys,
) -> None:
    source_path = tmp_path / "zservices" / "foo.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_text("def small_entrypoint():\n    return 1\n", encoding="utf-8")
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["zservices/foo.py"])
    monkeypatch.setattr(gate, "_run_ruff_for_files", lambda **_: [])

    assert gate.main(["--repo-root", str(tmp_path)]) == 0

    out = capsys.readouterr().out
    assert "LONG_FUNCTION_REMINDER" not in out
    assert "OK: no hygiene findings" in out


def test_changed_files_hygiene_gate_ok_when_no_changed_python_files(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: [])
    assert gate.main([]) == 0


def test_changed_files_hygiene_gate_ok_when_no_changed_python_files_writes_stdout(monkeypatch, capsys) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: [])

    assert gate.main([]) == 0

    out = capsys.readouterr().out
    assert "[changed_files_hygiene_gate] OK: no changed Python files" in out


def test_resolve_changed_python_files_includes_untracked_python_files(
    monkeypatch,
    tmp_path,
) -> None:
    new_file = tmp_path / "tools" / "new_check.py"
    new_file.parent.mkdir(parents=True, exist_ok=True)
    new_file.write_text("print('hi')\n", encoding="utf-8")
    monkeypatch.setattr(gate, "_run_git_diff_name_only", lambda **_: [])
    monkeypatch.setattr(
        gate,
        "_run_git_untracked_name_only",
        lambda **_: ["tools/new_check.py", "notes.txt"],
    )

    out = gate._resolve_changed_python_files(repo_root=tmp_path, staged_only=False)

    assert out == ["tools/new_check.py"]
