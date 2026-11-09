"""
文件路径：tests/unit/zui/test_stock_selection_info_page.py
文件名：test_stock_selection_info_page.py
文件职责：
- 验证 `选股信息` 页面读取正式选股主链事实时的最小展示契约；
- 防止页面入口存在但渲染期字段名漂移，导致人看不到当前正式选股版本。
"""

from __future__ import annotations

import ast
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path
from typing import Literal, Protocol

from pytest import MonkeyPatch

import zui.pages.stock_selection_info_page as page
import zui.pages.structure_intent_display as structure_display
from share.utils.structure_intent_runtime_resolver import FULLSCOPE_RELATIVE_PATH


class _RecordsTableLike(Protocol):
    def to_dict(self, orient: Literal["records"]) -> list[dict[str, object]]: ...


def test_stock_selection_info_page_does_not_import_system_overview_private_loaders() -> None:
    tree = ast.parse(Path("zui/pages/stock_selection_info_page.py").read_text(encoding="utf-8"))
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert "zui.pages.system_overview_page" not in imported_modules


def test_promoted_traders_from_partial_receipt_only_marks_target_seats() -> None:
    promoted = page._promoted_traders_from_receipt(
        auto_promotion={
            "decision": {
                "auto_adopted": True,
                "version_id_after": "selector-new",
                "target_trader_types": ["stable", "explorer"],
            },
            "current_after": {"version_id": "selector-new"},
        },
        current_version_id="selector-new",
        available_traders={"stable", "trend", "opportunistic", "explorer"},
    )

    assert promoted == {"stable", "explorer"}


def test_promoted_traders_from_legacy_whole_manifest_receipt_marks_all_available() -> None:
    promoted = page._promoted_traders_from_receipt(
        auto_promotion={
            "decision": {
                "auto_adopted": True,
                "version_id_after": "selector-new",
            },
            "current_after": {"version_id": "selector-new"},
        },
        current_version_id="selector-new",
        available_traders={"stable", "trend"},
    )

    assert promoted == {"stable", "trend"}


class _FakeStreamlit:
    def __init__(self) -> None:
        self.metric_calls: list[tuple[str, str]] = []
        self.dataframes: list[_RecordsTableLike] = []
        self.json_payloads: list[dict[str, object]] = []
        self.info_messages: list[str] = []
        self.warning_messages: list[str] = []
        self.captions: list[str] = []
        self.write_messages: list[str] = []

    def caption(self, message: object, *_args: object, **_kwargs: object) -> None:
        self.captions.append(str(message))

    def subheader(self, *_args: object, **_kwargs: object) -> None:
        return None

    def metric(self, label: object, value: object, *_args: object, **_kwargs: object) -> None:
        self.metric_calls.append((str(label), str(value)))

    def columns(self, count: int) -> list[AbstractContextManager[None]]:
        return [nullcontext() for _ in range(count)]

    def dataframe(self, data: _RecordsTableLike, **_kwargs: object) -> None:
        self.dataframes.append(data)

    def info(self, message: str) -> None:
        self.info_messages.append(message)

    def warning(self, message: str) -> None:
        self.warning_messages.append(message)

    def write(self, message: object, *_args: object, **_kwargs: object) -> None:
        self.write_messages.append(str(message))

    def expander(self, *_args: object, **_kwargs: object) -> AbstractContextManager[None]:
        return nullcontext()

    def divider(self) -> None:
        return None

    def json(self, payload: dict[str, object], **_kwargs: object) -> None:
        self.json_payloads.append(payload)


def _fake_candidate_rows() -> dict[str, list[dict[str, object]]]:
    return {
        "stable": [
            {
                "symbol": "000001.SZ",
                "style_fit_bucket": "fit",
                "style_fit_score_0_1": 0.82,
                "structure_intent_label": "pullback_continuation",
                "structure_intent_pullback_quality": 0.74,
                "structure_intent_startup_strength": 0.41,
                "structure_intent_distribution_risk_score": 0.18,
                "structure_intent_breakdown_risk_score": 0.09,
                "structure_intent_candidate_readout": "pullback_confirmed",
                "structure_intent_label_confidence": 0.81,
                "structure_intent_score_confidence": 0.77,
                "structure_intent_risk_flags": [],
                "structure_intent_source_trade_date": "2026-05-12",
                "structure_intent_research_only": True,
                "structure_intent_formal_use_allowed": False,
            }
        ],
        "trend": [
            {
                "symbol": "000333.SZ",
                "style_fit_bucket": "neutral",
                "style_fit_score_0_1": 0.58,
                "structure_intent_label": "distribution_risk",
                "structure_intent_pullback_quality": 0.20,
                "structure_intent_startup_strength": 0.18,
                "structure_intent_distribution_risk_score": 0.68,
                "structure_intent_breakdown_risk_score": 0.35,
                "structure_intent_candidate_readout": "mixed_structure",
                "structure_intent_label_confidence": 0.72,
                "structure_intent_score_confidence": 0.69,
                "structure_intent_risk_flags": ["distribution_risk"],
                "structure_intent_source_trade_date": "2026-05-12",
                "structure_intent_research_only": True,
                "structure_intent_formal_use_allowed": False,
            }
        ],
    }


def test_stock_selection_info_page_renders_formal_selector_facts(monkeypatch: MonkeyPatch) -> None:
    fake_st = _FakeStreamlit()
    monkeypatch.setattr(page, "st", fake_st, raising=True)
    monkeypatch.setattr(structure_display, "st", fake_st, raising=True)
    monkeypatch.setattr(
        page,
        "_try_read_json_dict",
        lambda _path: {
            "stock_count": 321,
            "generated_at": "2026-04-09T09:30:00+08:00",
            "local_stock_daily_snapshot_yyyymmdd": "20260409",
        },
        raising=True,
    )
    monkeypatch.setattr(
        page,
        "_load_latest_stock_selection_snapshot",
        lambda: {
            "_snapshot_path": "runtime_data/stock_selection_history/2026-04-09_stock_selection_by_trader.json",
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["000001.SZ", "000002.SZ"]},
                "trend": {"selected_symbols": ["000333.SZ"]},
            },
        },
        raising=True,
    )
    monkeypatch.setattr(
        page,
        "_resolve_effective_stock_selector_config",
        lambda **_kwargs: {
            "_env_tag": "global",
            "_version_id": "lgbm_ranker_formal_v6",
            "lgbm_ranker_enabled": True,
        },
        raising=True,
    )
    monkeypatch.setattr(
        page,
        "_load_stock_selector_registry",
        lambda **_kwargs: {
            "current": {
                "updated_at": "2026-04-09T10:00:00+08:00",
                "metadata": {
                    "selector_engine": "lgbm_ranker",
                    "training_profile_id": "profile_v6",
                    "feature_set_version": "stock_selection_features_v6_sector_top3",
                    "label_family_version": "label_v7",
                    "style_fit_source_mode": "supervised",
                    "style_fit_shadow_status": "supervised_shadow_trained",
                    "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker_formal_v6",
                    "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                    "style_fit_shadow_refreshed_at": "2026-04-09T10:05:00+08:00",
                    "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/formal_style_fit.json",
                },
            }
        },
        raising=True,
    )
    monkeypatch.setattr(
        page,
        "_load_style_fit_artifact_summary",
        lambda _meta: {
            "artifact_path": "runtime_data/style_fit_shadow_supervised/formal_style_fit.json",
            "successful_traders": ["stable", "trend", "opportunistic", "explorer"],
            "sample_weight_policy_by_trader": {
                "stable": "uniform_v1",
                "trend": "uniform_v1",
                "opportunistic": "uniform_v1",
                "explorer": "explorer_repair_focus_v1",
            },
        },
        raising=True,
    )
    monkeypatch.setattr(
        page,
        "_load_structure_intent_summary",
        lambda: {
            "path": (Path("runtime_data") / FULLSCOPE_RELATIVE_PATH).as_posix(),
            "status": "ready",
            "mode": "phase1b_scores",
            "generated_at": "2026-05-13T10:00:00+08:00",
            "research_only": True,
            "phase1c_allowed": True,
            "score_acceptance_status": "passed",
            "window_count_requested": 16,
            "coverage_ratio": 0.75,
            "quality_status": "ready",
            "missing_required_features": [],
            "window_count_ready": 12,
            "score_rows": {
                "pullback_quality": {"high_bucket_sample_count": 22, "very_low_bucket_sample_count": 18, "mean_return_spread_5d_pct": 3.2, "path_stat_confidence": 0.88, "path_stat_confidence_bucket": "high"},
                "startup_strength": {"high_bucket_sample_count": 20, "very_low_bucket_sample_count": 17, "mean_return_spread_5d_pct": 1.1, "path_stat_confidence": 0.62, "path_stat_confidence_bucket": "medium"},
                "distribution_risk_score": {"high_bucket_sample_count": 19, "very_low_bucket_sample_count": 21, "mean_return_spread_5d_pct": -2.4, "path_stat_confidence": 0.73, "path_stat_confidence_bucket": "medium"},
                "breakdown_risk_score": {"high_bucket_sample_count": 16, "very_low_bucket_sample_count": 19, "mean_return_spread_5d_pct": -1.7, "path_stat_confidence": 0.31, "path_stat_confidence_bucket": "low"},
            },
        },
        raising=True,
    )
    monkeypatch.setattr(
        page,
        "_load_style_fit_shadow_candidates",
        _fake_candidate_rows,
        raising=True,
    )
    monkeypatch.setattr(
        page,
        "get_stock_selection_feature_set_lifecycle",
        lambda _version: {"lifecycle": "formal", "history_only": False},
        raising=True,
    )

    view = page.StockSelectionInfoPage.__new__(page.StockSelectionInfoPage)
    view.render_content()

    metric_map = dict(fake_st.metric_calls)
    assert metric_map["Universe 最近规模"] == "321"
    assert metric_map["正式选股版本"] == "lgbm_ranker_formal_v6"
    assert metric_map["最近选股快照(Trader数)"] == "2"
    assert metric_map["正式选股引擎"] == "lgbm_ranker"
    assert metric_map["特征集版本"] == "stock_selection_features_v6_sector_top3"
    assert metric_map["标签族版本"] == "label_v7"
    assert metric_map["风格影子来源"] == "supervised"
    assert metric_map["风格影子状态"] == "supervised_shadow_trained"
    assert metric_map["风格影子版本"] == "supervised_shadow::lgbm_ranker_formal_v6"
    assert metric_map["风格影子标签版"] == "style_fit_shadow_label_trader_aligned_v1"
    assert metric_map["环境标签（env_tag）"] == "global"
    assert fake_st.dataframes
    assert fake_st.json_payloads[0]["lgbm_ranker_enabled"] is True
    rendered_text = fake_st.captions + fake_st.write_messages
    assert any("刷新时间" in item for item in rendered_text)
    assert any("style_fit_shadow_report" in item for item in rendered_text)
    assert any("监督学习影子证据" in item for item in rendered_text)
    assert any("监督式影子模型已训练完成" in item for item in rendered_text)
    assert any("已绑定 `4/4` 个 Trader 模型" in item for item in rendered_text)
    assert any("explorer=explorer_repair_focus_v1" in item for item in rendered_text)
    assert any("结构意图（Structure Intent）" in item and "状态 `ready`" in item for item in rendered_text)
    assert any("窗口 `12/16`" in item for item in rendered_text)
    assert any("高质量回踩（pullback_quality）" in item for item in rendered_text)
    assert any("路径可信度（path_stat_confidence）" in item for item in rendered_text)
    assert any("派发风险（distribution_risk_score）" in item for item in rendered_text)
    assert any("structure_intent_report" in item for item in rendered_text)
    assert any("style_fit" in item and "structure_intent" in item for item in rendered_text)
    score_df = next(df for df in fake_st.dataframes if "中文名" in df.to_dict(orient="records")[0])
    score_records = score_df.to_dict(orient="records")
    assert score_records[0]["中文名"] == "高质量回踩"
    assert score_records[0]["英文键名"] == "pullback_quality"
    candidate_df = next(df for df in fake_st.dataframes if "股票代码（symbol）" in df.to_dict(orient="records")[0])
    records = candidate_df.to_dict(orient="records")
    assert records[0]["股票代码（symbol）"] == "000001.SZ"
    assert records[0]["结构标签（structure_label）"] == "pullback_continuation"
    assert records[1]["风险标记（risk_flags）"] == "distribution_risk"
