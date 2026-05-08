"""
文件路径：tests/unit/share/utils/test_stock_selection_feature_import_guard.py
文件名：test_stock_selection_feature_import_guard.py
文件职责：
- 防止后续新代码继续恢复已退役的 `stock_selection_features_v2` 导入；
- 当前代码应统一走中性入口 `stock_selection_feature_builders`。
"""

from __future__ import annotations

from pathlib import Path


def test_only_compatibility_files_import_legacy_stock_selection_feature_module() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    allowed_relpaths = {
        "tests/unit/share/utils/test_stock_selection_feature_import_guard.py",
        "share/utils/stock_selection_feature_builders_archive.py",
        "tests/unit/share/utils/test_stock_selection_feature_builders_archive.py",
    }
    scan_roots = (
        "share",
        "strategies",
        "zservices",
        "tools",
        "tests",
    )
    offenders: list[str] = []
    for scan_root in scan_roots:
        for path in (repo_root / scan_root).rglob("*.py"):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed_relpaths:
                continue
            text = path.read_text(encoding="utf-8")
            if "from share.utils.stock_selection_features_v2 import" in text:
                offenders.append(relpath)
    assert offenders == []
