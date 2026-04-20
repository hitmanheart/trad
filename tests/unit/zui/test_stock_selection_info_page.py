"""
文件路径：tests/unit/zui/test_stock_selection_info_page.py
文件名：test_stock_selection_info_page.py
文件职责：
- 验证 `选股信息` 页面读取正式选股主链事实时的最小展示契约；
- 防止页面入口存在但渲染期字段名漂移，导致人看不到当前正式选股版本。
"""

from __future__ import annotations

from contextlib import nullcontext

import zui.pages.stock_selection_info_page as page


class _FakeStreamlit:
    def __init__(self) -> None:
        self.metric_calls: list[tuple[str, str]] = []
        self.dataframes: list[object] = []
        self.json_payloads: list[dict] = []
        self.info_messages: list[str] = []
        self.captions: list[str] = []

    def caption(self, message, *_args, **_kwargs) -> None:  # noqa: ANN001
        self.captions.append(str(message))

    def subheader(self, *_args, **_kwargs) -> None:
        return None

    def metric(self, label, value, *_args, **_kwargs) -> None:  # noqa: ANN001
        self.metric_calls.append((str(label), str(value)))

    def columns(self, count: int):  # noqa: ANN001
        return [nullcontext() for _ in range(count)]

    def dataframe(self, data, **_kwargs) -> None:  # noqa: ANN001
        self.dataframes.append(data)

    def info(self, message: str) -> None:
        self.info_messages.append(message)

    def expander(self, *_args, **_kwargs):
        return nullcontext()

    def json(self, payload, **_kwargs) -> None:  # noqa: ANN001
        self.json_payloads.append(payload)


def test_stock_selection_info_page_renders_formal_selector_facts(monkeypatch) -> None:
    fake_st = _FakeStreamlit()
    monkeypatch.setattr(page, "st", fake_st, raising=True)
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
            "moe_selection_score_strategy": "weighted_average",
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
        "get_stock_selection_feature_set_lifecycle",
        lambda _version: {"lifecycle": "formal", "history_only": False},
        raising=True,
    )

    view = page.StockSelectionInfoPage.__new__(page.StockSelectionInfoPage)
    view.render_content()

    metric_map = dict(fake_st.metric_calls)
    assert metric_map["Universe 最近规模"] == "321"
    assert metric_map["正式选股版本"] == "lgbm_ranker_formal_v6"
    assert metric_map["最近选股快照(trader数)"] == "2"
    assert metric_map["正式选股引擎"] == "lgbm_ranker"
    assert metric_map["特征集版本"] == "stock_selection_features_v6_sector_top3"
    assert metric_map["标签族版本"] == "label_v7"
    assert metric_map["风格影子来源"] == "supervised"
    assert metric_map["风格影子状态"] == "supervised_shadow_trained"
    assert metric_map["风格影子版本"] == "supervised_shadow::lgbm_ranker_formal_v6"
    assert metric_map["风格影子标签版"] == "style_fit_shadow_label_trader_aligned_v1"
    assert metric_map["env_tag"] == "global"
    assert metric_map["选股排序策略"] == "weighted_average"
    assert fake_st.dataframes
    assert fake_st.json_payloads[0]["moe_selection_score_strategy"] == "weighted_average"
    assert any("refreshed_at" in item for item in fake_st.captions)
    assert any("style_fit_shadow_report" in item for item in fake_st.captions)
    assert any("监督学习影子证据" in item for item in fake_st.captions)
    assert any("监督式影子模型已训练完成" in item for item in fake_st.captions)
    assert any("已绑定 `4/4` 个 trader 模型" in item for item in fake_st.captions)
    assert any("explorer=explorer_repair_focus_v1" in item for item in fake_st.captions)
