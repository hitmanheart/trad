"""
文件路径：zui/pages/stock_selection_info_page.py
文件名：stock_selection_info_page.py
文件职责：
- 在 Web UI 中独立展示正式选股主链的当前事实；
- 把原来堆在系统概览里的“选股链路摘要 + StockSelector 配置”收口到单独页面；
- 只读展示，不触发任何写盘或训练。
"""

from __future__ import annotations

from pathlib import Path
from typing import SupportsFloat

import pandas as pd
import streamlit as st

from share.contracts.model_version_contracts import get_stock_selection_feature_set_lifecycle
from share.utils.structure_intent_runtime_resolver import load_structure_intent_live_latest
from zui.base import ZBasePage
from zui.pages.stock_selection_info_loaders import (
    load_latest_stock_selection_snapshot as _load_latest_stock_selection_snapshot,
    load_stock_selector_registry as _load_stock_selector_registry,
    resolve_effective_stock_selector_config as _resolve_effective_stock_selector_config,
    try_read_json_dict as _try_read_json_dict,
)
from zui.pages.structure_intent_display import render_structure_intent_summary
from zui.services.manual_review_data_service import (
    acknowledge,
    format_ack_status_caption,
    get_ack_info,
    is_acknowledged,
    stock_selector_auto_promotion_item_id,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

STOCK_SELECTOR_AUTO_PROMOTION_LAST = Path("runtime_data/stock_selector_auto_promotion_last.json")


def _safe_metric_text(value: object, *, default: str = "N/A") -> str:
    text = str(value or "").strip()
    return text or default


def _as_json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return [item for item in value]


def _resolve_project_path(raw_path: object) -> Path:
    value = str(raw_path or "").strip().replace("\\", "/")
    if value.startswith("/app/"):
        value = value[len("/app/") :]
    return Path(value)


def _pct_text(value: object) -> str:
    try:
        if not isinstance(value, (int, float)):
            return "未产出"
        return f"{float(value):.2%}"
    except (TypeError, ValueError, OverflowError):
        return "未产出"


def _optional_pct_text(payload: JsonDict, key: str) -> str:
    return _pct_text(payload.get(key)) if key in payload else "未产出"


def _selection_quality_text(
    *,
    avg_return: str,
    positive_rate: str,
    avg_drawdown: str,
    turnover: str,
    excess: str,
) -> str:
    if all(value == "未产出" for value in (avg_return, positive_rate, avg_drawdown, turnover, excess)):
        return "未产出"
    return f"收益 {avg_return}；胜率 {positive_rate}；回撤 {avg_drawdown}；换手 {turnover}；超额 {excess}"


def _select_quality_horizon_key(
    *,
    topk_by_horizon: JsonDict,
    rank_ic_by_horizon: JsonDict,
    target_horizon: object,
) -> str:
    """优先目标持有期；未落盘时选最接近且两类指标完整的标准评估窗。"""
    target_days = _safe_int(target_horizon, default=0)
    candidates: list[tuple[int, str]] = []
    for raw_key in set(topk_by_horizon).intersection(rank_ic_by_horizon):
        key = str(raw_key)
        normalized = key.lower().removesuffix("d")
        days = _safe_int(normalized, default=0)
        if days > 0:
            candidates.append((days, key))
    if not candidates:
        return ""
    exact = next((key for days, key in candidates if days == target_days), "")
    if exact:
        return exact
    return min(candidates, key=lambda item: (abs(item[0] - target_days), item[0]))[1]


def _load_current_selector_training_readout(registry: JsonDict | None = None) -> JsonDict:
    """只读聚合 current registry 对应 manifest 的固定验证集指标。"""
    registry_payload = registry or _as_json_dict(_load_stock_selector_registry(env_tag="global"))
    current = _as_json_dict(registry_payload.get("current"))
    history = _as_list(registry_payload.get("history"))
    metadata = _as_json_dict(current.get("metadata"))
    manifest_path = _resolve_project_path(metadata.get("manifest_path"))
    manifest = _as_json_dict(_try_read_json_dict(manifest_path)) if manifest_path.exists() else {}
    if not current or not manifest:
        return {
            "status": "missing",
            "current_version_id": str(current.get("version_id") or ""),
            "manifest_path": manifest_path.as_posix(),
            "rows": [],
        }

    previous = _as_json_dict(history[-1]) if history else {}
    rows: JsonRows = []
    for raw_model in _as_list(manifest.get("models")):
        model = _as_json_dict(raw_model)
        if not model:
            continue
        horizon = model.get("horizon_days")
        horizon_key = str(int(horizon)) if isinstance(horizon, (int, float)) else str(horizon or "")
        quality = _as_json_dict(model.get("stock_selection_quality_summary"))
        topk_by_horizon = _as_json_dict(quality.get("topk_quality_by_horizon"))
        rank_ic_by_horizon = _as_json_dict(quality.get("rank_ic_by_horizon"))
        decile_by_horizon = _as_json_dict(quality.get("decile_spread_by_horizon"))
        candidate_pool = _as_json_dict(quality.get("candidate_pool_stats"))
        quality_horizon_key = _select_quality_horizon_key(
            topk_by_horizon=topk_by_horizon,
            rank_ic_by_horizon=rank_ic_by_horizon,
            target_horizon=horizon,
        )
        topk = _as_json_dict(topk_by_horizon.get(quality_horizon_key))
        rank_ic = _as_json_dict(rank_ic_by_horizon.get(quality_horizon_key))
        decile = _as_json_dict(decile_by_horizon.get(quality_horizon_key))
        rank_ic_text = (
            f"{_safe_float_text(rank_ic.get('rank_ic_mean'), digits=4)} / "
            f"{_safe_float_text(rank_ic.get('ic_ir'), digits=4)}"
            if rank_ic
            else "未产出"
        )
        rows.append(
            {
                "Trader": str(model.get("trader_type") or "-"),
                "模型产物": "成功" if bool(model.get("success")) else "失败",
                "模型目标持有期（未来）": f"{horizon_key}d" if horizon_key else "未记录",
                "实际评估窗口": quality_horizon_key or "未产出",
                "可交易候选池（模型评估）": (
                    f"{_safe_float_text(candidate_pool.get('avg_candidate_count'), digits=0)} 只/日"
                    if candidate_pool
                    else "未产出"
                ),
                "Top10% 业务表现": _selection_quality_text(
                    avg_return=_optional_pct_text(decile, "top_decile_avg_return"),
                    positive_rate=_optional_pct_text(decile, "top_decile_positive_rate"),
                    avg_drawdown=_optional_pct_text(decile, "top_decile_avg_max_drawdown"),
                    turnover=_optional_pct_text(decile, "top_decile_turnover_rate"),
                    excess=_optional_pct_text(decile, "top_decile_excess_vs_candidate_pool"),
                ),
                "Top10 平均收益": _pct_text(topk.get("avg_return")),
                "正收益率": _pct_text(topk.get("positive_rate")),
                "平均最大回撤幅度": _pct_text(topk.get("avg_max_drawdown")),
                "TopK 换手率": _optional_pct_text(topk, "turnover_rate"),
                "TopK 相对候选池超额": _optional_pct_text(topk, "excess_vs_candidate_pool"),
                "Rank IC / IR": rank_ic_text,
                "验证样本日": str(rank_ic.get("sample_days") or "未产出"),
            }
        )
    return {
        "status": "ready" if rows else "missing_metrics",
        "current_version_id": str(current.get("version_id") or ""),
        "previous_version_id": str(previous.get("version_id") or ""),
        "registry_updated_at": str(current.get("updated_at") or ""),
        "manifest_path": manifest_path.as_posix(),
        "training_timestamp": str(manifest.get("timestamp") or manifest.get("generated_at") or ""),
        "training_as_of_date": str(manifest.get("as_of_date") or ""),
        "training_job_id": str(manifest.get("job_id") or ""),
        "training_profile_id": str(manifest.get("training_profile_id") or ""),
        "success_trader_count": sum(1 for row in rows if row.get("模型产物") == "成功"),
        "trader_count": len(rows),
        "rows": rows,
    }


def _render_current_selector_training_readout(*, registry: JsonDict, auto_promotion: JsonDict) -> None:
    """渲染可导航的正式 selector 当前事实，不混入 TradingPlan/Paper 证据。"""
    readout = _load_current_selector_training_readout(registry)
    st.subheader("当前 LGBM 选股模型（正式 current）")
    if str(readout.get("status") or "") != "ready":
        st.warning("当前 selector manifest 或同版本训练验证指标暂缺，不能展示收益/回撤结论。")
        st.caption(f"期望来源：`{str(readout.get('manifest_path') or '-')}`")
        return

    current_version = str(readout.get("current_version_id") or "")
    available_traders = {
        str(_as_json_dict(raw_row).get("Trader") or "").strip().lower()
        for raw_row in _as_list(readout.get("rows"))
        if str(_as_json_dict(raw_row).get("Trader") or "").strip()
    }
    promoted_traders = _promoted_traders_from_receipt(
        auto_promotion=auto_promotion,
        current_version_id=current_version,
        available_traders=available_traders,
    )
    cols = st.columns(3)
    cols[0].metric("最后训练时间", _safe_metric_text(readout.get("training_timestamp")))
    cols[1].metric(
        "训练结果",
        f"{readout.get('success_trader_count', 0)}/{readout.get('trader_count', 0)} 成功",
    )
    cols[2].metric("训练数据截止", _safe_metric_text(readout.get("training_as_of_date")))
    st.caption(
        "下表是 current registry 精确指向 manifest 的固定验证集 raw selector 指标。"
        "实际评估窗口优先使用模型目标持有期；未落盘时使用最接近的标准评估窗。"
        "候选池、Top10% 与 TopK 均不含 RL、风控、席位或订单，不等同于替换后的独立市场收益。"
    )
    rows: JsonRows = []
    for raw_row in _as_list(readout.get("rows")):
        row = _as_json_dict(raw_row)
        rows.append(
            {
                "Trader": row.get("Trader"),
                "模型产物": row.get("模型产物"),
                "最后训练后晋级新模型": (
                    "是"
                    if str(row.get("Trader") or "").strip().lower() in promoted_traders
                    else "否（保留现任）"
                ),
                "模型目标持有期（未来）": row.get("模型目标持有期（未来）"),
                "实际评估窗口": row.get("实际评估窗口"),
                "可交易候选池（模型评估）": row.get("可交易候选池（模型评估）"),
                "Top10% 业务表现": row.get("Top10% 业务表现"),
                "Top10 平均收益": row.get("Top10 平均收益"),
                "正收益率": row.get("正收益率"),
                "平均最大回撤幅度": row.get("平均最大回撤幅度"),
                "TopK 换手率": row.get("TopK 换手率"),
                "TopK 相对候选池超额": row.get("TopK 相对候选池超额"),
                "Rank IC / IR": row.get("Rank IC / IR"),
                "验证样本日": row.get("验证样本日"),
            }
        )
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    if not auto_promotion:
        return
    notice = _as_json_dict(auto_promotion.get("notice"))
    item_id = stock_selector_auto_promotion_item_id(auto_promotion)
    acked = bool(is_acknowledged(item_id=item_id))
    ack_info = get_ack_info(item_id=item_id) or {}
    with st.expander("LGBM 自动更新回执（已生效）", expanded=False):
        st.write(str(notice.get("summary") or "当前回执未提供摘要。"))
        st.caption(f"记录ID：`{item_id}`；{format_ack_status_caption(acked=acked, ack_at=str(ack_info.get('ack_at') or ''))}")
        note = st.text_input("备注(可选)-LGBM 自动更新", value="", key="ack_note_stock_selector_auto_promotion")
        if st.button("记录为已知悉", type="primary", width="stretch", key="ack_btn_stock_selector_auto_promotion"):
            if acknowledge(item_id=item_id, note=note):
                st.success("已记录 LGBM 自动更新通知为已知悉。")
            else:
                st.error("写入知悉记录失败（请检查 runtime_data 是否可写）。")
        st.json(auto_promotion)


def _style_fit_source_human(value: object) -> str:
    source = str(value or "").strip().lower()
    if source == "supervised":
        return "监督学习影子证据"
    if not source:
        return "来源缺失"
    return f"非正式来源：{source}"


def _style_fit_status_human(value: object) -> str:
    status = str(value or "").strip()
    mapping = {
        "supervised_shadow_trained": "监督式影子模型已训练完成",
        "supervised_shadow_pending_refresh": "监督式影子已绑定，等待正式选股刷新读板",
        "stale_previous_version_kept": "本次重训失败，继续沿用上一版成功影子",
        "missing_supervised_shadow_model": "当前缺少监督式影子模型",
        "missing_supervised_calibration": "当前缺少监督式分数标定",
    }
    return mapping.get(status, status or "状态缺失")


def _load_style_fit_artifact_summary(current_meta: JsonDict) -> JsonDict:
    raw = str(current_meta.get("style_fit_shadow_artifact_path") or "").strip()
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists():
        return {}
    payload = _as_json_dict(_try_read_json_dict(path))
    if not payload:
        return {}
    sample_weight_policy_by_trader = _as_json_dict(payload.get("sample_weight_policy_by_trader"))
    return {
        "artifact_path": raw,
        "successful_traders": _as_list(payload.get("successful_traders")),
        "sample_weight_policy_by_trader": sample_weight_policy_by_trader,
    }


def _load_structure_intent_summary() -> JsonDict:
    live_latest = _as_json_dict(load_structure_intent_live_latest())
    payload = _as_json_dict(live_latest.get("payload"))
    if not payload:
        return {"path": str(live_latest.get("source_path") or "")}
    results = _as_json_dict(payload.get("results"))
    score_acceptance = _as_json_dict(results.get("score_acceptance_read"))
    score_rows = _as_json_dict(live_latest.get("score_rows"))
    return {
        "path": str(live_latest.get("source_path") or ""),
        "status": str(live_latest.get("status") or payload.get("status") or ""),
        "mode": str(payload.get("mode") or ""),
        "generated_at": str(payload.get("generated_at") or ""),
        "research_only": bool(payload.get("research_only", True)),
        "phase1c_allowed": bool(score_acceptance.get("phase1c_allowed", False)),
        "score_acceptance_status": str(score_acceptance.get("status") or ""),
        "window_count_ready": _safe_int(results.get("window_count_ready")),
        "window_count_requested": _safe_int(results.get("window_count_requested")),
        "coverage_ratio": payload.get("coverage_ratio"),
        "missing_required_features": _as_list(payload.get("missing_required_features")),
        "quality_status": str(payload.get("quality_status") or ("ready" if bool(score_acceptance.get("phase1c_allowed", False)) else "degraded")),
        "score_rows": score_rows,
    }


def _load_style_fit_shadow_candidates() -> dict[str, JsonRows]:
    path = Path("runtime_data") / "tmp" / "style_fit_shadow_report_last.json"
    payload = _as_json_dict(_try_read_json_dict(path))
    if not payload:
        return {}
    per_trader = _as_json_dict(payload.get("per_trader"))
    out: dict[str, JsonRows] = {}
    for trader_type, row in per_trader.items():
        if not isinstance(row, dict):
            continue
        candidates = _as_list(row.get("top_candidates"))
        clean_rows: JsonRows = []
        for item in candidates:
            if not isinstance(item, dict):
                continue
            clean_rows.append(_as_json_dict(item))
        if clean_rows:
            out[str(trader_type)] = clean_rows
    return out


def _safe_float_text(value: object, *, digits: int = 2) -> str:
    try:
        if not isinstance(value, (str, SupportsFloat)):
            return "N/A"
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError, OverflowError):
        return "N/A"


def _safe_int(value: object, *, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            text = value.strip()
            return int(float(text)) if text else default
        if isinstance(value, SupportsFloat):
            return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _yes_no_text(value: object) -> str:
    return "是" if bool(value) else "否"


def _promoted_traders_from_receipt(
    *,
    auto_promotion: JsonDict,
    current_version_id: str,
    available_traders: set[str],
) -> set[str]:
    """Return only the trader seats adopted by the current promotion receipt."""
    decision = _as_json_dict(auto_promotion.get("decision"))
    current_after = _as_json_dict(auto_promotion.get("current_after"))
    receipt_version = str(
        decision.get("version_id_after") or current_after.get("version_id") or ""
    ).strip()
    if not bool(decision.get("auto_adopted")) or receipt_version != str(current_version_id):
        return set()
    raw_targets = decision.get("target_trader_types")
    if isinstance(raw_targets, list):
        return {
            str(item).strip().lower()
            for item in raw_targets
            if str(item).strip().lower() in available_traders
        }
    # Older whole-manifest receipts have no target list; preserve their meaning.
    return set(available_traders)


_SELECTOR_CONFIG_LABELS = {
    "lgbm_ranker_enabled": "启用 LGBM 排序器",
    "max_stocks": "最多输出股票数",
    "min_score": "最低入选分数",
    "score_threshold": "分数门槛",
    "top_k": "Top K 数量",
    "feature_set_version": "特征集版本",
    "training_profile_id": "训练 profile",
    "label_family_version": "标签族版本",
    "style_fit_source_mode": "风格影子来源",
    "style_fit_shadow_status": "风格影子状态",
    "style_fit_shadow_version_id": "风格影子版本",
    "style_fit_shadow_label_version": "风格影子标签版",
    "style_fit_shadow_artifact_path": "风格影子产物路径",
    "style_fit_weight": "风格分混入权重",
    "selector_engine": "选股引擎",
}

_SELECTOR_CONFIG_NOTES = {
    "lgbm_ranker_enabled": "true 表示正式选股使用 LGBM 排序器；false 表示未启用该排序器。",
    "max_stocks": "控制最多给下游输出多少只股票。",
    "min_score": "低于该分数的股票不会进入正式候选。",
    "score_threshold": "低于该门槛的股票不会进入正式候选。",
    "top_k": "只取排序靠前的 K 只。",
    "feature_set_version": "决定模型当前吃哪些特征字段。",
    "training_profile_id": "决定训练时使用的 profile 口径。",
    "label_family_version": "决定训练标签的口径。",
    "style_fit_source_mode": "说明风格贴合证据来自哪里。",
    "style_fit_shadow_status": "说明风格影子证据当前是否可用。",
    "style_fit_weight": "风格贴合分对最终排序的影响权重。",
    "selector_engine": "当前正式选股引擎类型。",
}


def _format_selector_config_value(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if value is None:
        return "未配置"
    if isinstance(value, float):
        return f"{value:.4g}"
    if isinstance(value, (list, tuple, set)):
        items = [str(x) for x in value]
        preview = "、".join(items[:5])
        return f"{preview} 等 {len(items)} 项" if len(items) > 5 else preview
    if isinstance(value, dict):
        return f"{len(value)} 个子项，见原始 JSON"
    return str(value)


def _build_selector_config_rows(config: JsonDict) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for key in sorted(config.keys()):
        if key.startswith("_"):
            continue
        value = config.get(key)
        rows.append(
            {
                "配置项": _SELECTOR_CONFIG_LABELS.get(key, key),
                "当前值": _format_selector_config_value(value),
                "说明": _SELECTOR_CONFIG_NOTES.get(key, "项目配置字段；详细语义见原始 JSON 或配置契约。"),
                "原始字段": key,
            }
        )
    return rows


def _build_structure_candidate_rows(top_candidates_by_trader: dict[str, JsonRows]) -> JsonRows:
    rows: JsonRows = []
    trader_name_map = {
        "stable": "stable",
        "trend": "trend",
        "opportunistic": "opportunistic",
        "explorer": "explorer",
    }
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        for item in top_candidates_by_trader.get(trader_type, []):
            if not any(key.startswith("structure_intent_") for key in item.keys()):
                continue
            rows.append(
                {
                    "trader": trader_name_map.get(trader_type, trader_type),
                    "symbol": str(item.get("symbol") or ""),
                    "style_fit_bucket": str(item.get("style_fit_bucket") or ""),
                    "style_fit_score_0_1": item.get("style_fit_score_0_1"),
                    "structure_label": str(item.get("structure_intent_label") or ""),
                    "pullback_quality": item.get("structure_intent_pullback_quality"),
                    "startup_strength": item.get("structure_intent_startup_strength"),
                    "distribution_risk_score": item.get("structure_intent_distribution_risk_score"),
                    "breakdown_risk_score": item.get("structure_intent_breakdown_risk_score"),
                    "candidate_readout": str(item.get("structure_intent_candidate_readout") or ""),
                    "label_confidence": item.get("structure_intent_label_confidence"),
                    "score_confidence": item.get("structure_intent_score_confidence"),
                    "risk_flags": ",".join(str(x) for x in _as_list(item.get("structure_intent_risk_flags"))),
                    "source_trade_date": str(item.get("structure_intent_source_trade_date") or ""),
                }
            )
    return rows


class StockSelectionInfoPage(ZBasePage):
    """正式选股主链信息页（只读事实）"""

    def __init__(self) -> None:
        super().__init__(page_name="stock_selection_info", title="🧾 选股信息")

    def _initialize_impl(self) -> None:
        return

    def _start_impl(self) -> None:
        return

    def _stop_impl(self) -> None:
        return

    def render_content(self) -> None:
        st.info(
            "这页专门看正式选股主链：先确认今天系统在用哪版选股模型、最近选股快照有没有出来、当前配置口径是什么。"
        )
        st.write("边界：只展示 `runtime_data` / `config` 的真实落盘事实；不触发训练、不触发切换、不猜测缺失数据。")

        meta_universe = _as_json_dict(_try_read_json_dict(Path("runtime_data") / "stock_pool_last.json"))
        selection_last = _as_json_dict(_load_latest_stock_selection_snapshot())
        eff_selector_cfg = _as_json_dict(_resolve_effective_stock_selector_config(env_tag="global"))
        reg = _as_json_dict(_load_stock_selector_registry(env_tag="global"))
        current = _as_json_dict(reg.get("current"))
        current_meta = _as_json_dict(current.get("metadata"))
        auto_promotion = _as_json_dict(_try_read_json_dict(STOCK_SELECTOR_AUTO_PROMOTION_LAST))

        _render_current_selector_training_readout(registry=reg, auto_promotion=auto_promotion)
        st.divider()

        st.subheader("🎯 选股链路摘要（运行态事实）")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric(
                "Universe 最近规模",
                str(_safe_int(meta_universe.get("stock_count"))) if meta_universe else "N/A",
            )
            if meta_universe.get("generated_at"):
                st.caption(f"生成时间：`{meta_universe.get('generated_at')}`")
        with c2:
            snapshot_day = (
                str(meta_universe.get("local_stock_daily_snapshot_yyyymmdd") or "N/A")
                if meta_universe
                else "N/A"
            )
            st.metric("Universe 快照日", snapshot_day)
        with c3:
            st.metric("正式选股版本", str(eff_selector_cfg.get("_version_id") or "N/A"))
            updated_at = str(current.get("updated_at") or "").strip()
            if updated_at:
                st.caption(f"更新时间：`{updated_at}`")
        with c4:
            stock_by_trader = selection_last.get("stock_selection_by_trader")
            trader_count = len(stock_by_trader) if isinstance(stock_by_trader, dict) else 0
            st.metric("最近选股快照(Trader数)", str(trader_count) if trader_count else "N/A")
            if selection_last.get("_snapshot_path"):
                st.caption(f"来源文件：`{selection_last.get('_snapshot_path')}`")

        t1, t2, t3, t4 = st.columns(4)
        with t1:
            st.metric("正式选股引擎", str(current_meta.get("selector_engine") or "N/A"))
        with t2:
            st.metric("训练 profile", str(current_meta.get("training_profile_id") or "N/A"))
        with t3:
            feature_set_version = str(current_meta.get("feature_set_version") or "").strip()
            st.metric("特征集版本", feature_set_version or "N/A")
            lifecycle = get_stock_selection_feature_set_lifecycle(feature_set_version or None)
            st.caption(
                f"生命周期：`{str(lifecycle.get('lifecycle') or 'unknown')}`；"
                f"仅历史回放专用(history_only)={_yes_no_text(lifecycle.get('history_only'))}"
            )
        with t4:
            st.metric("标签族版本", str(current_meta.get("label_family_version") or "N/A"))

        s1, s2, s3, s4 = st.columns(4)
        with s1:
            st.metric("风格影子来源", _safe_metric_text(current_meta.get("style_fit_source_mode")))
        with s2:
            st.metric("风格影子状态", _safe_metric_text(current_meta.get("style_fit_shadow_status")))
        with s3:
            st.metric("风格影子版本", _safe_metric_text(current_meta.get("style_fit_shadow_version_id")))
        with s4:
            st.metric("风格影子标签版", _safe_metric_text(current_meta.get("style_fit_shadow_label_version")))
            refreshed_at = _safe_metric_text(current_meta.get("style_fit_shadow_refreshed_at"), default="")
            if refreshed_at:
                st.caption(f"刷新时间：`{refreshed_at}`")

        st.write(
            "人话：当前正式选股已经把监督式 style_fit 以小权重混入 LGBM 主分；"
            "它不是新的下单主脑，但也不再只是纯解释层。"
        )
        st.write(
            "当前来源说明："
            f"{_style_fit_source_human(current_meta.get('style_fit_source_mode'))}；"
            "当前状态说明："
            f"{_style_fit_status_human(current_meta.get('style_fit_shadow_status'))}。"
        )
        style_fit_artifact_path = _safe_metric_text(current_meta.get("style_fit_shadow_artifact_path"), default="")
        if style_fit_artifact_path:
            st.caption(f"风格影子报告（style_fit_shadow_report）：`{style_fit_artifact_path}`")
        artifact_summary = _load_style_fit_artifact_summary(current_meta)
        if artifact_summary:
            successful_traders = _as_list(artifact_summary.get("successful_traders"))
            sample_weight_policy_by_trader = _as_json_dict(
                artifact_summary.get("sample_weight_policy_by_trader")
            )
            if successful_traders:
                st.caption(
                    "当前正式 artifact 说明："
                    f"已绑定 `{len(successful_traders)}/4` 个 Trader 模型，当前文件为 "
                    f"`{str(artifact_summary.get('artifact_path') or '')}`。"
                )
            explorer_weight_policy = str(sample_weight_policy_by_trader.get("explorer") or "").strip()
            if explorer_weight_policy:
                st.caption(
                    "当前 Trader 训练权重说明："
                    f"`stable/trend/opportunistic=uniform_v1`；"
                    f"`explorer={explorer_weight_policy}`。"
                    "人话：修复探索型现在会更重点学习“错杀后修复”的历史样本。"
                )

        structure_intent = _load_structure_intent_summary()
        st.subheader("🧠 结构意图（Structure Intent，研究态）")
        if structure_intent:
            render_structure_intent_summary(
                structure_intent,
                source_label="structure_intent_report",
                source_path_key="path",
            )
        else:
            st.caption(
                "结构意图（Structure Intent，研究态）：当前还没有最新研究快照。"
                "人话：通常表示今天的正式选股快照还没触发自动刷新，或本地还没手动生成这份研究结果。"
            )

        st.subheader("🔎 候选结构解释（Candidate Structure Readout，研究态）")
        top_candidates_by_trader = _load_style_fit_shadow_candidates()
        candidate_rows = _build_structure_candidate_rows(top_candidates_by_trader)
        if candidate_rows:
            st.write(
                "人话：这里把 `style_fit`（像不像某个 Trader 风格）和 `structure_intent`"
                "（当前结构更像启动、回踩还是派发风险）放在一起看。"
                "它只用于候选解释，不改变正式排序、不改变下单。"
            )
            st.write(
                "读法：`高质量回踩（pullback_quality）` 越高越像强趋势中的健康回踩；"
                "`派发风险（distribution_risk_score）` 越高越像高位资金出货；"
                "`置信度（confidence）` 越高表示这次结构判断更有把握。"
            )
            show_rows: JsonRows = []
            for row in candidate_rows:
                show_rows.append(
                    {
                        "Trader": row["trader"],
                        "股票代码（symbol）": row["symbol"],
                        "风格贴合档位（style_fit_bucket）": row["style_fit_bucket"],
                        "风格贴合分（style_fit_score_0_1）": _safe_float_text(row["style_fit_score_0_1"]),
                        "结构标签（structure_label）": row["structure_label"] or "N/A",
                        "高质量回踩（pullback_quality）": _safe_float_text(row["pullback_quality"]),
                        "启动强度（startup_strength）": _safe_float_text(row["startup_strength"]),
                        "派发风险（distribution_risk_score）": _safe_float_text(row["distribution_risk_score"]),
                        "破位风险（breakdown_risk_score）": _safe_float_text(row["breakdown_risk_score"]),
                        "候选解释（candidate_readout）": row["candidate_readout"] or "N/A",
                        "标签置信度（label_confidence）": _safe_float_text(row["label_confidence"]),
                        "分数置信度（score_confidence）": _safe_float_text(row["score_confidence"]),
                        "风险标记（risk_flags）": row["risk_flags"] or "N/A",
                        "结构样本日期（source_trade_date）": row["source_trade_date"] or "N/A",
                    }
                )
            st.dataframe(pd.DataFrame(show_rows), width="stretch", hide_index=True)
            st.caption(
                "研究边界：`结构研究仅研究态(structure_intent_research_only)=true`、"
                "`允许正式使用(structure_intent_formal_use_allowed)=false`。"
                "人话：这是解释层，不是正式交易裁判。"
            )
        else:
            st.caption(
                "当前 `style_fit shadow` 候选里还没有可展示的结构解释。"
                "人话：可能是最新 `style_fit_shadow_report_last.json` 尚未刷新，或这批候选没有命中最新结构研究样本。"
            )

        stock_by_trader = selection_last.get("stock_selection_by_trader")
        if isinstance(stock_by_trader, dict):
            rows: JsonRows = []
            for trader_type, item in stock_by_trader.items():
                if not isinstance(item, dict):
                    continue
                selected_symbols = item.get("selected_symbols")
                rows.append(
                    {
                        "trader_type": str(trader_type),
                        "selected_count": len(selected_symbols) if isinstance(selected_symbols, list) else 0,
                    }
                )
            if rows:
                st.dataframe(
                    pd.DataFrame(rows).rename(columns={"trader_type": "Trader", "selected_count": "选股数量"}),
                    width="stretch",
                    hide_index=True,
                )
        else:
            st.info("当前还没有最近选股快照。人话：这通常表示今天的选股结果还没生成，或本地还没有对应落盘文件。")

        st.subheader("🧩 StockSelector 配置（只读事实）")
        st.caption(
            "说明：base=`config/config.json`；overlay=`runtime_data/stock_selector_registry__*.json`；本页只读展示，不触发写入。"
        )
        cfg1, cfg2 = st.columns(2)
        with cfg1:
            st.metric("环境标签（env_tag）", str(eff_selector_cfg.get("_env_tag") or "global"))
        with cfg2:
            st.metric(
                "版本标识（version_id）",
                str(eff_selector_cfg.get("_version_id") or "lgbm_ranker_formal_default"),
            )
        show = dict(eff_selector_cfg)
        show.pop("_env_tag", None)
        show.pop("_version_id", None)
        selector_config_rows = _build_selector_config_rows(show)
        if selector_config_rows:
            st.caption("日常读法：先看中文配置表；需要排查字段漂移时再展开原始 JSON。")
            st.dataframe(pd.DataFrame(selector_config_rows), width="stretch", hide_index=True)
        else:
            st.info("当前没有可展示的 StockSelector effective_config 字段。")
        with st.expander("开发字段：effective_config 原始 JSON", expanded=False):
            st.json(show)
