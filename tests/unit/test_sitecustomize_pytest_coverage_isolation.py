"""
文件路径：tests/unit/test_sitecustomize_pytest_coverage_isolation.py
文件名：test_sitecustomize_pytest_coverage_isolation.py
文件职责：验证 pytest 启动层会为本地并发测试分配独立 coverage 文件，避免覆盖率 SQLite 总账互抢。
"""

from __future__ import annotations

from pathlib import Path


def test_sitecustomize_detects_pytest_invocation() -> None:
    import sitecustomize

    assert sitecustomize._looks_like_pytest_invocation(["/usr/local/bin/pytest", "-q"])
    assert sitecustomize._looks_like_pytest_invocation(["python", "-m", "pytest", "-q"])
    assert not sitecustomize._looks_like_pytest_invocation(["python", "app.py"])


def test_sitecustomize_builds_unique_pytest_coverage_file(tmp_path: Path) -> None:
    import sitecustomize

    path1 = sitecustomize._build_pytest_coverage_file(tmp_path, pid=123, host="host-1")
    path2 = sitecustomize._build_pytest_coverage_file(tmp_path, pid=123, host="host-1")

    assert path1.parent == sitecustomize._default_pytest_coverage_dir(tmp_path)
    assert path1.name.startswith(".coverage.pytest.host-1.pid123.")
    assert path2.name.startswith(".coverage.pytest.host-1.pid123.")
    assert path1 != path2


def test_sitecustomize_default_pytest_coverage_dir_uses_tmp_inside_docker(tmp_path: Path) -> None:
    import sitecustomize

    assert sitecustomize._default_pytest_coverage_dir(tmp_path, in_docker=True) == Path("/tmp/trad_coverage")
    assert sitecustomize._default_pytest_coverage_dir(tmp_path, in_docker=False) == (
        tmp_path / "reports" / "coverage"
    )
