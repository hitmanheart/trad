"""
文件路径：tests/unit/tools/test_show_score_return_calibration.py
文件名：test_show_score_return_calibration.py
文件职责：锁定 score-return 校准只读 CLI 的缺失、非法和正常摘要行为。
"""

import json
from pathlib import Path

from tools import show_score_return_calibration as module


def test_main_requires_explicit_isolated_report_path(monkeypatch, capsys) -> None:
    monkeypatch.setattr(module, "_parse_args", lambda: type("Args", (), {"path": "", "max_buckets": 6})())

    assert module.main() == 2
    assert "全局 score_return_calibration latest 已退役" in capsys.readouterr().out


def test_main_returns_two_for_missing_report(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(module, "_parse_args", lambda: type("Args", (), {"path": str(tmp_path / "missing.json"), "max_buckets": 6})())

    assert module.main() == 2


def test_main_returns_two_for_non_object_json(tmp_path: Path, monkeypatch) -> None:
    report_path = tmp_path / "report.json"
    report_path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(module, "_parse_args", lambda: type("Args", (), {"path": str(report_path), "max_buckets": 6})())

    assert module.main() == 2


def test_main_prints_compact_horizon_and_bucket_summary(tmp_path: Path, monkeypatch, capsys) -> None:
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(
            {
                "inputs": {"window_start": "2026-01-01", "window_end_latest": "2026-06-30"},
                "diagnostics": {
                    "status": "ok",
                    "ready_for_governed_enforce": True,
                    "samples_by_horizon": {"5": 12},
                },
                "results": {
                    "default": {
                        "5": {
                            "overall": {"n_samples": 12, "expected_net_return_mean": 0.01},
                            "buckets": [{"bucket_id": "q10", "n_samples": 4, "expected_net_return_mean": 0.02}],
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "_parse_args", lambda: type("Args", (), {"path": str(report_path), "max_buckets": 6})())

    assert module.main() == 0
    output = capsys.readouterr().out
    assert "window(governed)=2026-01-01->2026-06-30" in output
    assert "samples_by_horizon(governed)=5:12" in output
    assert "h=5d | n=12 | mean=1.00%" in output
    assert "bucket q10 | n=4 | mean=2.00%" in output
