"""
文件路径：tests/tools/test_render_quantstats_report.py
文件名：test_render_quantstats_report.py
文件职责：
- 验证 QuantStats 只读 renderer 优先消费 daily_returns，并把研究产物写到隔离目录；
- 验证缺少 daily_returns 时会回退到 portfolio_history 推导收益序列；
- 验证 main() 支持 JSON 输出，不改正式 offline_eval latest/history。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.fixtures.common import JsonFileWriter
from tools import render_quantstats_report as m


class _FakeReports:
    @staticmethod
    def html(returns, *, output: str, title: str | None = None) -> None:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(
            f"<html><body><h1>{title or ''}</h1><p>rows={len(returns)}</p></body></html>\n",
            encoding="utf-8",
        )


class _FakeQuantStatsModule:
    reports = _FakeReports()


def test_render_quantstats_readonly_report_prefers_daily_returns(
    tmp_path: Path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    report_path = runtime_root / "trading_plan_offline_eval_last.json"
    json_file_writer(
        report_path,
        {
            "window_end": "2026-01-10",
            "results": {
                "stable__60": {
                    "candidate": {
                        "raw": {
                            "start_date": "2026-01-06",
                            "end_date": "2026-01-10",
                            "daily_returns": [0.01, -0.02, 0.03],
                        },
                        "portfolio_history": [
                            {"date": "2026-01-06", "portfolio_value": 100000.0},
                            {"date": "2026-01-07", "portfolio_value": 101000.0},
                            {"date": "2026-01-08", "portfolio_value": 98980.0},
                            {"date": "2026-01-09", "portfolio_value": 101949.4},
                        ],
                    }
                }
            },
        },
    )
    monkeypatch.setattr(m, "_load_quantstats_module", lambda: _FakeQuantStatsModule())

    summary = m.render_quantstats_readonly_report(
        report_path=report_path,
        repo_root=repo_root,
        runtime_root=runtime_root,
        result_key="stable__60",
        section="candidate",
        title_prefix="QuantStats Readonly",
    )

    assert summary["status"] == "completed"
    assert summary["result_key"] == "stable__60"
    assert summary["returns_source"] == "raw.daily_returns"
    artifacts = dict(summary["artifacts"] or {})
    html_path = Path(str(artifacts["html_path"]))
    summary_path = Path(str(artifacts["summary_path"]))
    manifest_path = Path(str(artifacts["manifest_path"]))
    history_path = Path(str(artifacts["history_path"]))
    last_path = Path(str(artifacts["last_path"]))
    report_summary_path = Path(str(artifacts["report_summary_path"]))
    returns_snapshot_path = Path(str(artifacts["returns_snapshot_path"]))
    assert html_path.exists() is True
    assert summary_path.exists() is True
    assert manifest_path.exists() is True
    assert history_path.exists() is True
    assert last_path.exists() is True
    assert report_summary_path.exists() is True
    assert returns_snapshot_path.exists() is True
    assert "rows=3" in html_path.read_text(encoding="utf-8")


def test_render_quantstats_readonly_report_falls_back_to_portfolio_history(
    tmp_path: Path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    report_path = runtime_root / "paper_trading_last.json"
    json_file_writer(
        report_path,
        {
            "result": {
                "portfolio_history": [
                    {"date": "2026-01-06", "portfolio_value": 100000.0},
                    {"date": "2026-01-07", "portfolio_value": 101000.0},
                    {"date": "2026-01-08", "portfolio_value": 99000.0},
                ]
            }
        },
    )
    monkeypatch.setattr(m, "_load_quantstats_module", lambda: _FakeQuantStatsModule())

    summary = m.render_quantstats_readonly_report(
        report_path=report_path,
        repo_root=repo_root,
        runtime_root=runtime_root,
        result_key="",
        section="result",
        title_prefix="QuantStats Readonly",
    )

    assert summary["returns_source"] == "portfolio_history_derived"
    assert summary["returns_count"] == 2


def test_main_supports_json_output(
    tmp_path: Path,
    monkeypatch,
    capsys,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    report_path = runtime_root / "trading_plan_offline_eval_last.json"
    json_file_writer(
        report_path,
        {
            "results": {
                "default__60": {
                    "candidate": {
                        "raw": {
                            "start_date": "2026-01-06",
                            "end_date": "2026-01-10",
                            "daily_returns": [0.01, 0.02],
                        }
                    }
                }
            }
        },
    )
    monkeypatch.setattr(m, "_load_quantstats_module", lambda: _FakeQuantStatsModule())
    monkeypatch.setattr(
        "sys.argv",
        [
            "render_quantstats_report.py",
            "--json",
            "--report-path",
            str(report_path),
            "--repo-root",
            str(repo_root),
            "--runtime-root",
            str(runtime_root),
            "--result-key",
            "default__60",
            "--section",
            "candidate",
        ],
    )

    rc = m.main()
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["status"] == "completed"
    assert payload["result_key"] == "default__60"
