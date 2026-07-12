"""
文件路径：tests/unit/zservices/data/test_no_circular_imports_core_gap_analysis.py
文件名：test_no_circular_imports_core_gap_analysis.py
文件职责：
- 防回归：确保 gap analysis / core 模块导入不会因为 re-export/副作用触发循环导入。
- 只做 import-level 验证，不触发下载/回测语义。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_import_gap_analysis_service_does_not_crash() -> None:
    # Should not raise ImportError due to circular imports.
    import zservices.data.gap_analysis_service as gap_analysis_service

    assert gap_analysis_service.__name__ == "zservices.data.gap_analysis_service"


def test_import_core_and_lazy_unified_download_core_does_not_crash() -> None:
    # zservices.data.core uses lazy import for UnifiedDataDownloadCore.
    from zservices.data import core as core_mod

    unified_download_core = core_mod.UnifiedDataDownloadCore
    assert isinstance(unified_download_core, type)
    assert unified_download_core.__name__ == "UnifiedDataDownloadCore"


def test_gap_analysis_audit_import_surface_stays_internal() -> None:
    root = Path(__file__).resolve().parents[4]
    allowed_paths = {
        Path("zservices/data/gap_analysis_service.py"),
        Path("zservices/data/gap_analysis/mixins/api_mixin.py"),
        Path("zservices/data/gap_analysis/mixins/cache_mixin.py"),
        Path("zservices/data/gap_analysis/mixins/detection_mixin.py"),
        Path("zservices/data/gap_analysis/mixins/gate_mixin.py"),
        Path("zservices/data/gap_analysis/mixins/init_config_mixin.py"),
        Path("zservices/data/gap_analysis/mixins/mapping_mixin.py"),
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            if relative_path in allowed_paths:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if "gap_analysis.audit" not in src:
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "zservices.data.gap_analysis.audit":
                            violations.append(
                                f"{relative_path.as_posix()}: import zservices.data.gap_analysis.audit"
                            )
                elif isinstance(node, ast.ImportFrom) and node.module == "zservices.data.gap_analysis.audit":
                    violations.append(
                        f"{relative_path.as_posix()}: from zservices.data.gap_analysis.audit import ..."
                    )

    assert not violations, (
        "gap_analysis/audit.py 只允许 GapAnalysisService 与其 mixins 内部消费；"
        "外部消费者应通过 GapAnalysisService 或正式 data facade/service 入口接入。\n"
        + "\n".join(violations)
    )
