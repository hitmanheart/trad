"""
文件路径：tests/unit/test_theme_structure_forward_validation_service.py
文件名：test_theme_structure_forward_validation_service.py
文件职责：验证主线结构批次4 forward 验证服务只做 research-only 统计，不接正式交易行为。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.theme_structure_forward_validation_service import (
    generate_theme_structure_forward_validation,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_index_csv(dates: list[str]) -> str:
    lines = ["date,close,low"]
    close = 100.0
    for date in dates:
        lines.append(f"{date},{close:.2f},{close - 0.5:.2f}")
        close += 1.0
    return "\n".join(lines) + "\n"


def test_generate_theme_structure_forward_validation_builds_safe_segment_summary(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    raw_root = tmp_path / "trad_data" / "unified" / "raw" / "sector"
    index_path = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    dates = [
        "20260302",
        "20260303",
        "20260304",
        "20260305",
        "20260306",
        "20260309",
        "20260310",
        "20260311",
        "20260312",
        "20260313",
        "20260316",
        "20260317",
    ]
    _write_text(index_path, _build_index_csv(dates))

    _write_text(
        raw_root / "ths_daily" / "daily" / "20260302_ths_daily.csv",
        "\n".join(
            [
                "ts_code,trade_date,name,pct_change",
                "881169.TI,20260302,贵金属,2.10",
                "885530.TI,20260302,黄金概念,1.20",
            ]
        )
        + "\n",
    )
    _write_text(
        raw_root / "moneyflow_ind_ths" / "daily" / "20260302_moneyflow_ind_ths.csv",
        "\n".join(
            [
                "trade_date,ts_code,pct_change,net_amount,industry,lead_stock,company_num,net_buy_amount,net_sell_amount",
                "2026-03-02,881169.TI,2.1,36.0,贵金属,招金黄金,13,144.0,107.0",
            ]
        )
        + "\n",
    )
    _write_text(
        raw_root / "moneyflow_cnt_ths" / "daily" / "20260302_moneyflow_cnt_ths.csv",
        "\n".join(
            [
                "trade_date,ts_code,name,pct_change,net_amount,lead_stock,company_num,net_buy_amount,net_sell_amount",
                "2026-03-02,885530.TI,黄金概念,1.2,64.0,招金黄金,81,327.0,263.0",
            ]
        )
        + "\n",
    )
    _write_text(
        raw_root / "ths_member" / "ths_member_20260301.csv",
        "ts_code,con_code,con_name\n882001.TI,000153.SZ,丰原药业\n",
    )

    diffusion_days = {"2026-03-02", "2026-03-04", "2026-03-06", "2026-03-10", "2026-03-12", "2026-03-16"}
    for raw_date in dates:
        iso = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
        if iso in diffusion_days:
            breadth_payload = {
                "as_of_date": iso,
                "breadth": 0.62,
                "breadth_3d_trend": 0.02,
                "health_state": "improving",
                "market_state_crosscheck": {"signal": "GREEN"},
            }
            resonance_payload = {
                "as_of_date": iso,
                "latest": {
                    "sector_heat_resonance_score": 0.30,
                    "sector_breadth_ratio": 0.60,
                    "sector_concentration_hhi": 0.01,
                },
            }
        else:
            breadth_payload = {
                "as_of_date": iso,
                "breadth": 0.25,
                "breadth_3d_trend": -0.10,
                "health_state": "deteriorating",
                "market_state_crosscheck": {"signal": "RED"},
            }
            resonance_payload = {
                "as_of_date": iso,
                "latest": {
                    "sector_heat_resonance_score": -0.30,
                    "sector_breadth_ratio": 0.20,
                    "sector_concentration_hhi": 0.01,
                },
            }
        _write_json(runtime_root / "market_breadth_daily_history" / f"{iso}_market_breadth_daily.json", breadth_payload)
        _write_json(runtime_root / "sector_resonance_daily_history" / f"{iso}_sector_resonance_daily.json", resonance_payload)

    out = generate_theme_structure_forward_validation(
        as_of_start="2026-03-02",
        as_of_end="2026-03-17",
        input_root=runtime_root,
        raw_root=raw_root,
        output_root=runtime_root,
        index_daily_path=index_path,
        member_window_segment="safe",
        horizons=[5],
        status_pairs=[("diffusion_attempt", "localized_resilience")],
        min_samples_5d=2,
        min_samples_10d=2,
        min_samples_20d=2,
        required_5d_pair_passes=1,
        write=True,
    )

    assert out["status"] == "ready"
    assert out["research_only"] is True
    assert out["formal_use_allowed"] is False
    assert out["member_window_segment"] == "safe"
    assert out["status_counts"]["diffusion_attempt"] > 0
    assert out["status_counts"]["localized_resilience"] > 0
    assert out["acceptance_5d"]["passed"] is True
    assert out["acceptance_5d"]["next_action"] == "can_expand_to_10d_20d"
    assert out["degradation_summary"]["status"] == "ready"
    assert isinstance(out["acceptance_5d"]["blocking_pair_samples_preview"], dict)
    assert "orders" in out["must_not_read_as"]
    assert (runtime_root / "tmp" / "theme_structure_forward_validation_last.json").exists()


def test_generate_theme_structure_forward_validation_returns_missing_when_index_absent(
    tmp_path: Path,
) -> None:
    out = generate_theme_structure_forward_validation(
        as_of_start="2026-03-02",
        as_of_end="2026-03-17",
        input_root=tmp_path / "runtime_data",
        raw_root=tmp_path / "trad_data" / "unified" / "raw" / "sector",
        output_root=tmp_path / "runtime_data",
        index_daily_path=tmp_path / "missing.csv",
        write=False,
    )

    assert out["status"] == "missing_inputs"
    assert out["research_only"] is True
    assert out["formal_use_allowed"] is False


def test_generate_theme_structure_forward_validation_marks_insufficient_sample_degradation(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    raw_root = tmp_path / "trad_data" / "unified" / "raw" / "sector"
    index_path = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    dates = [
        "20260302",
        "20260303",
        "20260304",
        "20260305",
        "20260306",
        "20260309",
        "20260310",
    ]
    _write_text(index_path, _build_index_csv(dates))
    _write_text(
        raw_root / "ths_daily" / "daily" / "20260302_ths_daily.csv",
        "ts_code,trade_date,name,pct_change\n881169.TI,20260302,贵金属,2.10\n",
    )
    _write_text(
        raw_root / "moneyflow_ind_ths" / "daily" / "20260302_moneyflow_ind_ths.csv",
        "trade_date,ts_code,pct_change,net_amount,industry,lead_stock,company_num,net_buy_amount,net_sell_amount\n"
        "2026-03-02,881169.TI,2.1,36.0,贵金属,招金黄金,13,144.0,107.0\n",
    )
    _write_text(
        raw_root / "moneyflow_cnt_ths" / "daily" / "20260302_moneyflow_cnt_ths.csv",
        "trade_date,ts_code,name,pct_change,net_amount,lead_stock,company_num,net_buy_amount,net_sell_amount\n"
        "2026-03-02,885530.TI,黄金概念,1.2,64.0,招金黄金,81,327.0,263.0\n",
    )
    _write_text(
        raw_root / "ths_member" / "ths_member_20260301.csv",
        "ts_code,con_code,con_name\n882001.TI,000153.SZ,丰原药业\n",
    )
    for raw_date in dates:
        iso = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
        _write_json(
            runtime_root / "market_breadth_daily_history" / f"{iso}_market_breadth_daily.json",
            {
                "as_of_date": iso,
                "breadth": 0.62,
                "breadth_3d_trend": 0.02,
                "health_state": "improving",
                "market_state_crosscheck": {"signal": "GREEN"},
            },
        )
        _write_json(
            runtime_root / "sector_resonance_daily_history" / f"{iso}_sector_resonance_daily.json",
            {
                "as_of_date": iso,
                "latest": {
                    "sector_heat_resonance_score": 0.30,
                    "sector_breadth_ratio": 0.60,
                    "sector_concentration_hhi": 0.01,
                },
            },
        )

    out = generate_theme_structure_forward_validation(
        as_of_start="2026-03-02",
        as_of_end="2026-03-10",
        input_root=runtime_root,
        raw_root=raw_root,
        output_root=runtime_root,
        index_daily_path=index_path,
        member_window_segment="safe",
        horizons=[5],
        status_pairs=[("diffusion_attempt", "risk_off_broad_decline")],
        min_samples_5d=10,
        required_5d_pair_passes=1,
        write=False,
    )

    assert out["status"] == "ready"
    assert out["acceptance_5d"]["passed"] is False
    assert out["acceptance_5d"]["insufficient_sample_pairs"] >= 1
    assert out["acceptance_5d"]["next_action"] == "collect_more_safe_samples_then_rerun"
    assert out["degradation_summary"]["status"] == "degraded"
    preview = out["acceptance_5d"]["blocking_pair_samples_preview"]
    assert isinstance(preview, dict)
    assert "diffusion_attempt_vs_risk_off_broad_decline" in preview
