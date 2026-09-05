"""
文件路径：tests/tools/test_complexity_analyzer.py
文件名：test_complexity_analyzer.py
文件职责：验证复杂度只读工具在单次报告内复用 AST，不改变错误跳过语义。
"""

from __future__ import annotations

from pathlib import Path


def test_parse_tree_is_cached_per_analyzer(tmp_path: Path) -> None:
    from tools.checks.complexity_analyzer import ComplexityAnalyzer

    source = tmp_path / "sample.py"
    source.write_text("def sample():\n    return 1\n", encoding="utf-8")
    analyzer = ComplexityAnalyzer(str(tmp_path))

    first = analyzer._parse_tree(source)
    second = analyzer._parse_tree(source)

    assert first is not None
    assert first is second


def test_parse_tree_keeps_invalid_source_as_skipped(tmp_path: Path) -> None:
    from tools.checks.complexity_analyzer import ComplexityAnalyzer

    source = tmp_path / "broken.py"
    source.write_text("def broken(:\n", encoding="utf-8")
    analyzer = ComplexityAnalyzer(str(tmp_path))

    assert analyzer._parse_tree(source) is None
    assert analyzer._parse_tree(source) is None


def test_build_report_clears_ast_cache_between_reports(tmp_path: Path, monkeypatch) -> None:
    from tools.checks.complexity_analyzer import ComplexityAnalyzer

    source = tmp_path / "sample.py"
    source.write_text("def first():\n    return 1\n", encoding="utf-8")
    analyzer = ComplexityAnalyzer(str(tmp_path))
    monkeypatch.setattr(analyzer, "_analyze_cyclomatic_complexity", lambda _files: {"available": False})

    first_report = analyzer.build_report()
    assert "sample.py" in first_report["cognitive_complexity"]["data"]
    assert first_report["cognitive_complexity"]["data"]["sample.py"][0]["name"] == "first"

    source.write_text("def second():\n    return 2\n", encoding="utf-8")
    second_report = analyzer.build_report()
    assert second_report["cognitive_complexity"]["data"]["sample.py"][0]["name"] == "second"
