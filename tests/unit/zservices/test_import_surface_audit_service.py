"""
文件路径：tests/unit/zservices/test_import_surface_audit_service.py
文件名：test_import_surface_audit_service.py
主要功能/职责：回归保护：import_surface_audit_service 应能在给定 repo_root 下发现 scripts/shim 依赖，并以 facts-only 方式输出可读摘要。
"""

from __future__ import annotations

from pathlib import Path
from typing import get_type_hints

from zservices.preflight import import_surface_audit_service


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace("\r\n", "\n").replace("\r", "\n"), encoding="utf-8", newline="\n")


def test_import_surface_audit_report_uses_typed_payload_boundary() -> None:
    hints = get_type_hints(import_surface_audit_service.generate_import_surface_audit_report)
    assert hints["return"] is import_surface_audit_service.ImportSurfaceAuditPayload


def test_audit_detects_scripts_imports_and_shims(tmp_path: Path) -> None:
    from zservices.preflight.import_surface_audit_service import (
        generate_import_surface_audit_report,
    )

    # Minimal repo layout (only what the audit includes by default).
    _write(tmp_path / "zservices" / "__init__.py", "")
    _write(
        tmp_path / "zservices" / "trading" / "foo.py",
        "from __future__ import annotations\n\nimport scripts.ai.some_tool\n",
    )
    _write(tmp_path / "scripts" / "__init__.py", "")
    _write(tmp_path / "scripts" / "ai" / "some_tool.py", "x = 1\n")

    out = generate_import_surface_audit_report(repo_root=tmp_path, write=False)
    assert out["facts_only"] is True
    assert out["status"] == "suspicious"
    summ = out["summary"]
    assert int(summ["scripts_import_findings"]) >= 1
    assert int(summ["shim_import_findings"]) == 0


def test_audit_ok_when_no_suspicious_imports(tmp_path: Path) -> None:
    from zservices.preflight.import_surface_audit_service import (
        generate_import_surface_audit_report,
    )

    _write(tmp_path / "zservices" / "__init__.py", "")
    _write(tmp_path / "zservices" / "trading" / "foo.py", "from __future__ import annotations\n\nx = 1\n")

    out = generate_import_surface_audit_report(repo_root=tmp_path, write=False)
    assert out["facts_only"] is True
    assert out["status"] == "ok"
