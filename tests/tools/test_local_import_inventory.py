"""
文件路径：tests/tools/test_local_import_inventory.py
文件名：test_local_import_inventory.py
文件职责：验证 local import 只读 inventory 的分类口径，避免延迟导入治理变成不可复现的人工统计。
"""

from __future__ import annotations

import textwrap
from pathlib import Path

from tools.checks.local_import_inventory import scan_local_imports


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).strip() + "\n", encoding="utf-8")


def test_local_import_inventory_classifies_bootstrap_optional_and_business_imports(tmp_path: Path) -> None:
    _write(
        tmp_path / "bootstrap_app_services.py",
        """
        def register():
            from zservices.bootstrap.service_registration import create_catalog_service
            return create_catalog_service
        """,
    )
    _write(
        tmp_path / "zservices" / "data" / "sample_service.py",
        """
        def load_frame():
            import pandas as pd
            return pd.DataFrame()

        def call_service():
            from zservices.data.other_service import run
            return run
        """,
    )

    report = scan_local_imports(tmp_path, ["bootstrap_app_services.py", "zservices"])

    assert report["findings_total"] == 3
    summary = report["summary"]
    assert summary["composition_or_di_bootstrap"] == 1
    assert summary["optional_or_heavy_dependency"] == 1
    assert summary["zservices_business_or_scheduler_local_import"] == 1
