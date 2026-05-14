"""
文件路径：zui/pages/trade_switches_page.py
文件名：trade_switches_page.py
文件职责：交易“固定策略状态/关键阈值”面板（只读）。

设计约束：
- 只展示真实 SSOT 配置与落盘事实（facts-only）；缺失就空态，不做模拟。
- 不在 UI 中提供“写配置/改开关”的入口（避免误操作与脑裂）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage

logger = get_logger(__name__)


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _get_raw_config() -> dict[str, Any]:
    """SSOT: config/config.json via unified_config manager (deepcopy)."""
    try:
        from config.unified_config_v2 import get_raw_config_data

        raw = get_raw_config_data()
        return raw if isinstance(raw, dict) else {}
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"读取 raw config 失败: {exc}")
        return {}


def _get_config_value(key_path: str, default: Any = None) -> Any:
    try:
        from config.unified_config_v2 import get_config_value

        return get_config_value(key_path, default)
    except Exception:
        return default


def _has_key(raw: dict[str, Any], key_path: str) -> bool:
    cur: Any = raw
    for part in str(key_path).split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur.get(part)
    return True


@dataclass(frozen=True)
class SwitchRow:
    switch_id: str
    current_value: str
    configured: bool
    effect: str
    notes: str


def _build_switch_rows(raw_cfg: dict[str, Any]) -> list[SwitchRow]:
    def _v(key: str, default: Any) -> Any:
        return _get_config_value(key, default)

    rows: list[SwitchRow] = []

    # 交易融合/Team Gate（影响 default/team 的信号融合口径；不等于最终仓位/最终预算）
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_mode",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_mode", "shadow")),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_mode"),
            effect="是否将“市场环境→trader权重策略”应用到 default/team 的信号融合：off=不用；shadow=只记录诊断不改行为；apply=会影响默认团队计划的融合权重，但不直接等于最终仓位/席位预算",
            notes="当前生产固定路线=apply；off/shadow 仅保留给离线回放/测试对照。已内置门禁：样本不足/过旧会自动 no-op；仍建议周度治理报告关注长期是否变差。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_min_samples",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_min_samples", 5)),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_min_samples"),
            effect="policy 需要至少多少样本才允许 apply（样本不足时 multiplier=1.0）",
            notes="这是固定阈值，不是日常人工开关；数值越大越稳健但更难触发，过小可能受噪声影响。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_clip",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_clip", 0.25)),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_clip"),
            effect="apply 时 multiplier 偏离 1.0 的最大幅度（例如 0.25 => 0.75~1.25）",
            notes="这是固定阈值，不是日常人工开关；用于防极端权重导致过拟合/爆仓式倾斜。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_max_window_end_lag_days",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_max_window_end_lag_days", 21)),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_max_window_end_lag_days"),
            effect="policy 最新 window_end 距离今天太久则不允许 apply（只做 no-op）",
            notes="这是固定阈值，不是日常人工开关；用于避免“旧环境-权重关系”被误用于新行情。",
        )
    )

    # 数据门禁（直接影响 plan 是否 fail-fast / 是否输出误导性计划）
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.enable_local_market_data_preflight",
            current_value=str(_v("trading_plan_generation.enable_local_market_data_preflight", True)),
            configured=_has_key(raw_cfg, "trading_plan_generation.enable_local_market_data_preflight"),
            effect="是否启用本地行情数据门禁：缺数据/短历史过多时 fail-fast，避免输出假计划",
            notes="当前生产固定路线=True；不建议关闭。否则会把“缺数据”问题静默吞掉。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.local_market_data_max_insufficient_history_symbols",
            current_value=str(_v("trading_plan_generation.local_market_data_max_insufficient_history_symbols", 2)),
            configured=_has_key(raw_cfg, "trading_plan_generation.local_market_data_max_insufficient_history_symbols"),
            effect="最多允许剔除多少只“历史不足”的股票；超出则 fail-fast",
            notes="这是固定阈值，不是日常人工开关；值越小越严格，过小可能导致计划生成中断更频繁。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.local_market_data_max_behind_symbols",
            current_value=str(_v("trading_plan_generation.local_market_data_max_behind_symbols", 2)),
            configured=_has_key(raw_cfg, "trading_plan_generation.local_market_data_max_behind_symbols"),
            effect="最多允许剔除多少只“行情落后于 as_of_date”的股票；超出则 fail-fast",
            notes="这是固定阈值，不是日常人工开关；与每日数据补齐/一致性校验联动使用更有效。",
        )
    )

    # 选股层（影响 trader signals 的输入质量；间接影响交易）
    rows.append(
        SwitchRow(
            switch_id="stock_selector.lgbm_ranker_enabled",
            current_value=str(_v("stock_selector.lgbm_ranker_enabled", False)),
            configured=_has_key(raw_cfg, "stock_selector.lgbm_ranker_enabled"),
            effect="选股是否启用 LGBM Ranker（会影响 stock_selection_snapshot 与下游 trader 的候选输入）",
            notes="选股对比/冻结由 fix-xuangu-2/3 管理；不作为交易计划生产运行时开关，此处只展示当前配置。",
        )
    )

    return rows


def _load_latest_default_plan() -> tuple[str | None, dict[str, Any] | None]:
    """Load latest reports/trader_plans/<day>/trading_plan_default.json (facts-only)."""
    root = Path("reports") / "trader_plans"
    if not root.exists():
        return None, None
    days = sorted([p for p in root.iterdir() if p.is_dir() and len(p.name) == 10 and p.name[4] == "-" and p.name[7] == "-"])
    if not days:
        return None, None
    latest = days[-1]
    payload = _try_read_json_dict(latest / "trading_plan_default.json")
    return latest.name, payload


class TradeSwitchesPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="trade_switches", title="🎛️ 交易固定策略状态（只读）")

    def _initialize_impl(self) -> None:  # noqa: D401
        return None

    def _start_impl(self) -> None:
        return None

    def _stop_impl(self) -> None:
        return None

    def render_content(self) -> None:
        st.info("这是只读页面：展示真实 SSOT 配置与运行落盘事实，避免靠人记开关；这里只展示当前固定策略状态，不是人工日常切换入口。")
        st.info(
            "当前固定路线：`market_env_weight_policy_mode=apply`、`enable_local_market_data_preflight=True`；"
            "其余阈值项是固定配置，不是给人每天开/关的操作项。`off/shadow` 仅保留给离线回放/测试对照。"
        )

        raw_cfg = _get_raw_config()
        rows = _build_switch_rows(raw_cfg)
        df = pd.DataFrame(
            [
                {
                    "开关ID": r.switch_id,
                    "当前值": r.current_value,
                    "是否显式配置": "是" if r.configured else "否（使用默认值）",
                    "影响（易懂）": r.effect,
                    "备注/风险": r.notes,
                }
                for r in rows
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        st.markdown("---")
        st.subheader("📌 运行时事实（用来判断开关是否“真在起作用”）")

        c1, c2, c3 = st.columns(3)
        with c1:
            pol = _try_read_json_dict(Path("runtime_data") / "market_env_trader_weight_policy_last.json")
            st.markdown("**MarketEnv 权重策略**")
            st.caption("SSOT: runtime_data/market_env_trader_weight_policy_last.json")
            if pol is None:
                st.warning("未找到 policy_last（可能尚未生成）")
            else:
                st.json({k: pol.get(k) for k in ["generated_at", "window_end_latest", "status", "facts_only"] if k in pol})

        with c2:
            off = _try_read_json_dict(Path("runtime_data") / "trading_plan_offline_eval_last.json")
            st.markdown("**离线评估（offline_eval）**")
            st.caption("SSOT: runtime_data/trading_plan_offline_eval_last.json")
            if off is None:
                st.warning("未找到 offline_eval_last（可能尚未生成）")
            else:
                st.json({k: off.get(k) for k in ["generated_at", "window_end", "status", "facts_only"] if k in off})

        with c3:
            w = _try_read_json_dict(Path("runtime_data") / "trading_plan_arbitration_weights_last.json")
            st.markdown("**当前融合权重（last）**")
            st.caption("SSOT: runtime_data/trading_plan_arbitration_weights_last.json")
            if w is None:
                st.warning("未找到 weights_last（可能尚未生成）")
            else:
                st.json({k: w.get(k) for k in ["generated_at", "window_end", "status", "facts_only"] if k in w})

        st.markdown("---")
        st.subheader("🧾 最近一次 default plan（事实快照）")
        st.write("这里主要用来核对 Team Gate / Trade Gate 是否真的落到默认团队计划；团队席位预算与总账户拥挤度请结合交易计划页或系统概览页的人话读板查看。")
        day, plan = _load_latest_default_plan()
        if day is None or plan is None:
            st.info("未找到 reports/trader_plans/<day>/trading_plan_default.json")
            return

        diag = plan.get("diagnostics") if isinstance(plan.get("diagnostics"), dict) else {}
        team_gate = diag.get("team_gate") if isinstance(diag.get("team_gate"), dict) else {}
        st.write(f"最近计划日期：{day}")
        st.json(
            {
                "plan_status": (plan.get("trading_plan") or {}).get("status") if isinstance(plan.get("trading_plan"), dict) else plan.get("status"),
                "team_gate": {
                    k: team_gate.get(k)
                    for k in [
                        "scope",
                        "weights_source_mode",
                        "weights_by_trader",
                        "market_env_bias",
                    ]
                    if k in team_gate
                },
                "trade_gate": plan.get("trade_gate"),
            }
        )
