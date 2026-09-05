"""
文件路径：tests/tools/test_scan_broken_init_imports.py
文件名：test_scan_broken_init_imports.py
文件职责：验证 broken __init__ 静态扫描只覆盖源码树并忽略生成目录。
"""

from __future__ import annotations

from pathlib import Path


def test_build_report_prunes_generated_directories(tmp_path: Path) -> None:
    from tools.checks.scan_broken_init_imports import build_report

    source_pkg = tmp_path / "source_pkg"
    source_pkg.mkdir()
    (source_pkg / "__init__.py").write_text("from .missing import value\n", encoding="utf-8")

    generated_pkg = tmp_path / "runtime_data" / "generated_pkg"
    generated_pkg.mkdir(parents=True)
    (generated_pkg / "__init__.py").write_text("from .also_missing import value\n", encoding="utf-8")

    report = build_report(tmp_path)

    assert report["summary"]["init_files_scanned"] == 1
    assert report["summary"]["findings"] == 1
    assert report["findings"][0]["init_path"] == "source_pkg/__init__.py"


def test_iter_init_files_keeps_tests_and_source_packages(tmp_path: Path) -> None:
    from tools.checks.scan_broken_init_imports import _iter_init_files

    for relative in ("src_pkg", "tests/test_pkg", "zservices/data", "trad_data"):
        package = tmp_path / relative
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")

    generated = tmp_path / "temp" / "test_pkg"
    generated.mkdir(parents=True)
    (generated / "__init__.py").write_text("", encoding="utf-8")

    assert [path.relative_to(tmp_path).as_posix() for path in _iter_init_files(tmp_path)] == [
        "src_pkg/__init__.py",
        "tests/test_pkg/__init__.py",
        "trad_data/__init__.py",
        "zservices/data/__init__.py",
    ]
