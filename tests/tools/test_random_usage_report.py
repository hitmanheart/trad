"""
文件路径：tests/tools/test_random_usage_report.py
文件名：test_random_usage_report.py
主要功能/职责：验证 random_usage_report 工具可运行且产出 JSON。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_random_usage_report_generates_json(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    sample = repo / "zservices" / "trading" / "sample_random_usage.py"
    sample.parent.mkdir(parents=True)
    sample.write_text("import random\nvalue = random.random()\n", encoding="utf-8")

    out = tmp_path / "report.json"
    proc = subprocess.run(
        [
            sys.executable,
            "tools/checks/random_usage_report.py",
            "--repo-root",
            str(repo),
            "--out",
            str(out),
            "--max-total-hits",
            "20",
            "--max-hits-per-file",
            "10",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["summary"]["total_hits"] >= 1
    assert payload["hits"]
    assert set(payload["summary"]["by_kind"])
