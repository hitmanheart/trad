"""
文件路径：tests/unit/zservices/test_legacy_shim_audit_service.py
文件名：test_legacy_shim_audit_service.py
主要功能/职责：回归保护：legacy_shim_audit_service 应能在给定 repo_root 下发现 scripts/shim 依赖，并以 facts-only 方式输出可读摘要。
"""

from __future__ import annotations

from pathlib import Path


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace("\r\n", "\n").replace("\r", "\n"), encoding="utf-8", newline="\n")


def test_audit_detects_scripts_imports_and_shims(tmp_path: Path) -> None:
    from zservices.preflight.legacy_shim_audit_service import generate_legacy_shim_audit_report

    # Minimal repo layout (only what the audit includes by default).
    _write(tmp_path / "zservices" / "__init__.py", "")
    _write(
        tmp_path / "zservices" / "trading" / "foo.py",
        "from __future__ import annotations\n\nimport scripts.ai.some_tool\n",
    )
    _write(
        tmp_path / "zservices" / "jobs" / "bar.py",
        "from zservices.ai.rl_training_scheduler import run_scheduled_training_task\n",
    )
    _write(tmp_path / "scripts" / "__init__.py", "")
    _write(tmp_path / "scripts" / "ai" / "some_tool.py", "x = 1\n")

    out = generate_legacy_shim_audit_report(repo_root=tmp_path, write=False)
    assert out["facts_only"] is True
    assert out["status"] == "suspicious"
    summ = out["summary"]
    assert int(summ["scripts_import_findings"]) >= 1
    assert int(summ["shim_import_findings"]) >= 1


def test_audit_ok_when_no_suspicious_imports(tmp_path: Path) -> None:
    from zservices.preflight.legacy_shim_audit_service import generate_legacy_shim_audit_report

    _write(tmp_path / "zservices" / "__init__.py", "")
    _write(tmp_path / "zservices" / "trading" / "foo.py", "from __future__ import annotations\n\nx = 1\n")

    out = generate_legacy_shim_audit_report(repo_root=tmp_path, write=False)
    assert out["facts_only"] is True
    assert out["status"] == "ok"
