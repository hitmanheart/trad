"""
文件路径：tests/unit/zservices/data/test_data_direct_service_consumer_guard.py
文件名：test_data_direct_service_consumer_guard.py
文件职责：防回流护栏；约束 tools/zui 新消费者不得继续扩散 zservices.data 底层 service 直连导入。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path


def test_data_direct_service_consumers_stay_explicitly_allowlisted() -> None:
    root = Path(__file__).resolve().parents[4]
    allowed_direct_imports = {
        (
            "tools/diagnostics/archive_sector_snapshot_once.py",
            "zservices.data.data_download_web_service",
        ),
        (
            "tools/diagnostics/backfill_missing_date_snapshots.py",
            "zservices.data.data_download_web_service",
        ),
        (
            "tools/diagnostics/date_range_smoke.py",
            "zservices.data.gap_analysis_service",
        ),
        (
            "tools/diagnostics/gap_analysis_smoke.py",
            "zservices.data.gap_analysis_service",
        ),
        (
            "zui/components/data_status_display.py",
            "zservices.data.unified_data_status_service",
        ),
        (
            "zui/mixins/download_mixin.py",
            "zservices.data.unified_data_status_service",
        ),
        (
            "zui/pages/data_management_page.py",
            "zservices.data.data_download_web_service",
        ),
        (
            "zui/pages/data_management_page_modules/download_business_logic.py",
            "zservices.data.data_download_web_service",
        ),
        (
            "zui/pages/data_management_page_modules/download_business_logic.py",
            "zservices.data.data_operation_service",
        ),
        (
            "zui/pages/data_management_page_modules/download_business_logic.py",
            "zservices.data.unified_symbol_service",
        ),
        (
            "zui/pages/data_management_page_modules/simplified_download_tab.py",
            "zservices.data.data_download_web_service",
        ),
        (
            "zui/services/shared_resources.py",
            "zservices.data.gap_analysis_service",
        ),
        (
            "zui/services/shared_resources.py",
            "zservices.data.unified_download_service",
        ),
    }
    direct_service_pattern = re.compile(r"^zservices\.data\.[A-Za-z0-9_]+_service$")
    scan_roots = [
        root / "tools",
        root / "zui",
    ]

    found: set[tuple[str, str]] = set()
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            src = path.read_text(encoding="utf-8", errors="ignore")
            if "zservices.data" not in src:
                continue
            tree = ast.parse(src, filename=str(path))
            relative_path = path.relative_to(root).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        module = str(alias.name or "")
                        if direct_service_pattern.match(module):
                            found.add((relative_path, module))
                elif isinstance(node, ast.ImportFrom):
                    module = str(node.module or "")
                    if direct_service_pattern.match(module):
                        found.add((relative_path, module))

    assert found == allowed_direct_imports
