"""
文件路径：tests/tools/test_changed_files_hygiene_gate.py
文件名：test_changed_files_hygiene_gate.py
文件职责：验证 changed_files_hygiene_gate 只阻断已修改生产文件中的高噪音问题，测试中的 assert 仅提醒不阻断。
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


def test_changed_files_hygiene_gate_allows_assert_in_changed_test_file(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: ["tests/unit/test_foo.py"])
    monkeypatch.setattr(
        gate,
        "_run_ruff_for_files",
        lambda **_: ["tests/unit/test_foo.py:8:5: S101 Use of `assert` detected"],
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


def test_changed_files_hygiene_gate_ok_when_no_changed_python_files(monkeypatch) -> None:
    monkeypatch.setattr(gate, "_resolve_changed_python_files", lambda **_: [])
    assert gate.main([]) == 0
