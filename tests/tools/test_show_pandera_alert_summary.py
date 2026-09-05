"""
文件路径：tests/tools/test_show_pandera_alert_summary.py
文件名：test_show_pandera_alert_summary.py
文件职责：
- 验证 Pandera 只读告警汇总工具能聚合最近告警；
- 验证工具缺少 jsonl 时给出固定提示，便于新人或新 AI 窗口发现入口。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.fixtures.common import JsonLinesFileWriter
from tools.diagnostics import show_pandera_alert_summary as m


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _as_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def test_summarize_pandera_alerts_aggregates_recent_entries(
    tmp_path: Path,
    jsonl_file_writer: JsonLinesFileWriter,
) -> None:
    alerts_path = tmp_path / "runtime_data" / "tmp" / "pandera_readonly_alerts.jsonl"
    jsonl_file_writer(
        alerts_path,
        [
            {
                "created_at_utc": "2026-06-02T09:00:00+00:00",
                "source": "zservices.market_env.daily_facts_runtime",
                "data_type": "market_env_daily_facts",
                "contract_name": "market_env_daily_facts",
                "issue_count": 2,
                "issues": [{"message": "trade_date duplicated"}],
            },
            "not-json",
            {
                "created_at_utc": "2026-06-02T09:05:00+00:00",
                "source": "zservices.training.stock_selection_quality_weekly_rollup_service",
                "data_type": "stock_selection_quality_weekly_rollup_rows",
                "contract_name": "stock_selection_quality_weekly_rollup_rows",
                "issue_count": 1,
                "issues": [{"message": "coverage out of range"}],
            },
        ],
    )

    out = m.summarize_pandera_alerts(path=alerts_path, limit=10, recent_limit=2)

    assert out["status"] == "ok"
    assert out["entry_count"] == 2
    assert out["invalid_json_lines"] == 1
    assert out["latest_created_at_utc"] == "2026-06-02T09:05:00+00:00"
    counts = _as_dict(out["counts"])
    by_source = _as_dict(counts["by_source"])
    by_contract_name = _as_dict(counts["by_contract_name"])
    top_issue_messages = _as_rows(counts["top_issue_messages"])
    assert by_source["zservices.market_env.daily_facts_runtime"] == 1
    assert by_contract_name["market_env_daily_facts"] == 1
    assert top_issue_messages[0]["message"] in {
        "trade_date duplicated",
        "coverage out of range",
    }
    recent_entries = _as_rows(out["recent_entries"])
    assert len(recent_entries) == 2
    assert recent_entries[-1]["contract_name"] == "stock_selection_quality_weekly_rollup_rows"


def test_summarize_pandera_alerts_returns_missing_guidance(tmp_path: Path) -> None:
    out = m.summarize_pandera_alerts(path=tmp_path / "runtime_data" / "tmp" / "pandera_readonly_alerts.jsonl")

    assert out["status"] == "missing"
    assert "先跑带 Pandera readonly 校验的入口" in str(out.get("guidance") or "")


def test_summarize_pandera_alerts_defaults_non_numeric_counts(tmp_path: Path) -> None:
    alerts_path = tmp_path / "alerts.jsonl"
    alerts_path.write_text(
        json.dumps(
            {
                "created_at_utc": "2026-06-02T09:00:00+00:00",
                "issues": [{"message": "bad count"}],
                "issue_count": "not-a-number",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    out = m.summarize_pandera_alerts(path=alerts_path)

    recent_entries = _as_rows(out["recent_entries"])
    assert recent_entries[0]["issue_count"] == 0


def test_main_json_output_uses_runtime_default(
    tmp_path: Path,
    monkeypatch,
    capsys,
    jsonl_file_writer: JsonLinesFileWriter,
) -> None:
    alerts_path = tmp_path / "runtime_data" / "tmp" / "pandera_readonly_alerts.jsonl"
    jsonl_file_writer(
        alerts_path,
        [
            {
                "created_at_utc": "2026-06-02T09:00:00+00:00",
                "source": "share.utils.fina_indicator_pit",
                "data_type": "fina_indicator_pit",
                "contract_name": "fina_indicator_pit",
                "issue_count": 1,
                "issues": [{"message": "ann_date > pit_date"}],
            }
        ],
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(m, "get_pandera_readonly_alerts_path", lambda: alerts_path)
    monkeypatch.setattr("sys.argv", ["show_pandera_alert_summary.py", "--json"])

    rc = m.main()
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert rc == 0
    assert payload["status"] == "ok"
    assert payload["counts"]["by_data_type"]["fina_indicator_pit"] == 1
