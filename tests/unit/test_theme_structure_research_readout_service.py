"""
文件路径：tests/unit/test_theme_structure_research_readout_service.py
文件名：test_theme_structure_research_readout_service.py
文件职责：验证主线结构 research-only 读板只做只读摘要，不误接正式交易或 RL 主链。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_type_hints

import pandas as pd

from zservices.preflight.theme_structure_research_readout_service import (
    OUT_LAST_RELATIVE_PATH,
    _build_theme_structure_status,
    _prepare_theme_rows,
    generate_theme_structure_research_readout,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(row) for row in value]


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_theme_structure_research_readout_helpers_are_typed() -> None:
    prepare_hints = get_type_hints(_prepare_theme_rows)
    status_hints = get_type_hints(_build_theme_structure_status)
    moneyflow = pd.DataFrame(
        [
            {
                "ts_code": "885530.TI",
                "name": "黄金概念",
                "pct_change": 1.56,
                "net_amount": 64.0,
                "lead_stock": "招金黄金",
                "company_num": 81,
                "net_buy_amount": 327.0,
                "net_sell_amount": 263.0,
            }
        ]
    )
    daily = pd.DataFrame([{"ts_code": "885530.TI", "pct_change": 1.56}])

    rows = _prepare_theme_rows(moneyflow_df=moneyflow, daily_df=daily, theme_type="concept")
    status, risk_flags = _build_theme_structure_status(
        market_breadth={"breadth": 0.24, "breadth_3d_trend": -0.2},
        sector_resonance={
            "latest": {
                "sector_heat_resonance_score": -0.3,
                "sector_breadth_ratio": 0.18,
            }
        },
        selected_themes=rows,
    )

    assert prepare_hints["return"].__args__[0].__name__ == "ThemeStructureThemeRow"
    assert status_hints["selected_themes"].__args__[0].__name__ == "ThemeStructureThemeRow"
    assert rows[0]["theme_name"] == "黄金概念"
    assert rows[0]["theme_read"] == "flow_supported_rebound"
    assert status == "risk_off_broad_decline"
    assert "market_breadth_weak" in risk_flags


def test_generate_theme_structure_research_readout_builds_localized_resilience_preview(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    raw_root = tmp_path / "trad_data" / "unified" / "raw" / "sector"
    _write_json(
        runtime_root / "market_breadth_daily_last.json",
        {
            "as_of_date": "2026-05-26",
            "breadth": 0.24,
            "breadth_3d_trend": -0.20,
            "health_state": "deteriorating",
            "market_state_crosscheck": {"signal": "RED"},
        },
    )
    _write_json(
        runtime_root / "sector_resonance_daily_last.json",
        {
            "as_of_date": "2026-05-26",
            "latest": {
                "sector_heat_resonance_score": -0.30,
                "sector_breadth_ratio": 0.18,
                "sector_concentration_hhi": 0.01,
            },
        },
    )
    _write_text(
        raw_root / "ths_daily" / "daily" / "20260526_ths_daily.csv",
        "\n".join(
            [
                "ts_code,trade_date,name,pct_change",
                "881169.TI,20260526,贵金属,4.11",
                "885530.TI,20260526,黄金概念,1.56",
                "881168.TI,20260526,工业金属,1.88",
            ]
        )
        + "\n",
    )
    _write_text(
        raw_root / "moneyflow_ind_ths" / "daily" / "20260526_moneyflow_ind_ths.csv",
        "\n".join(
            [
                "trade_date,ts_code,pct_change,net_amount,industry,lead_stock,company_num,net_buy_amount,net_sell_amount",
                "2026-05-26,881169.TI,4.11,36.0,贵金属,招金黄金,13,144.0,107.0",
                "2026-05-26,881168.TI,1.88,52.0,工业金属,中国铝业,56,253.0,200.0",
            ]
        )
        + "\n",
    )
    _write_text(
        raw_root / "moneyflow_cnt_ths" / "daily" / "20260526_moneyflow_cnt_ths.csv",
        "\n".join(
            [
                "trade_date,ts_code,name,pct_change,net_amount,lead_stock,company_num,net_buy_amount,net_sell_amount",
                "2026-05-26,885530.TI,黄金概念,1.56,64.0,招金黄金,81,327.0,263.0",
            ]
        )
        + "\n",
    )
    _write_text(
        raw_root / "ths_member" / "ths_member_20260524.csv",
        "\n".join(
            [
                "ts_code,con_code,con_name",
                "882001.TI,000153.SZ,丰原药业",
            ]
        )
        + "\n",
    )

    out = generate_theme_structure_research_readout(
        as_of_date="2026-05-26",
        input_root=runtime_root,
        raw_root=raw_root,
        output_root=runtime_root,
        write=True,
    )

    assert out["status"] == "ready"
    assert out["research_only"] is True
    assert out["formal_use_allowed"] is False
    assert out["member_window_segment"] == "safe"
    assert out["theme_structure_status"] == "localized_resilience"
    preview = _require_object(out["theme_structure_brief_preview"])
    selected_themes = _require_object_rows(out["selected_themes"])
    assert preview["theme_structure_status"] == "localized_resilience"
    assert len(selected_themes) == 3
    assert selected_themes[0]["theme_name"] == "黄金概念"
    assert "orders" in _require_texts(out["must_not_read_as"])
    assert (runtime_root / OUT_LAST_RELATIVE_PATH).exists()


def test_generate_theme_structure_research_readout_returns_missing_when_required_facts_absent(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    raw_root = tmp_path / "trad_data" / "unified" / "raw" / "sector"

    out = generate_theme_structure_research_readout(
        as_of_date="2026-05-26",
        input_root=runtime_root,
        raw_root=raw_root,
        output_root=runtime_root,
        write=False,
    )

    assert out["status"] == "missing_inputs"
    assert out["research_only"] is True
    assert out["formal_use_allowed"] is False
    assert _require_object(out["theme_structure_brief_preview"])["status"] == "missing"
    assert "formal_trading_signal" in _require_texts(out["must_not_read_as"])
