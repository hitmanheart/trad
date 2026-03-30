"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_view_models.py
文件名：trading_plan_page_view_models.py
文件职责：
- TradingPlanPage 的 UI 展示模型构造（把 raw SSOT plan 包装成 view dict）；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


def _build_view_plan_from_raw_plan(
    *,
    as_of_date: str,
    raw_plan: dict[str, Any],
    plan_path: str | None,
) -> dict[str, Any]:
    """将 production 落盘计划(trading_plan_default.json)包装成 UI 展示模型。"""
    # runtime-bind：避免子模块之间互相依赖（internal-only 边界），并保持入口在 trading_plan_page.py
    import zui.pages.trading_plan_page as svc

    _market_env_display_from_diagnostics = svc._market_env_display_from_diagnostics
    _trading_policy_display_from_diagnostics = svc._trading_policy_display_from_diagnostics
    _local_market_data_preflight_display_from_diagnostics = (
        svc._local_market_data_preflight_display_from_diagnostics
    )
    _load_review_memory_snapshot = svc._load_review_memory_snapshot
    _load_strategy_quality_snapshot = svc._load_strategy_quality_snapshot

    diagnostics = raw_plan.get("diagnostics") if isinstance(raw_plan.get("diagnostics"), dict) else {}
    review_memory = _load_review_memory_snapshot(as_of_date=str(as_of_date))
    strategy_quality = _load_strategy_quality_snapshot(as_of_date=str(as_of_date))
    return {
        "date": str(as_of_date),
        # UI 展示用时间戳（不代表 SSOT 字段）；真实生成元信息在 _source.plan_metadata。
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "market_env": _market_env_display_from_diagnostics(diagnostics),
        "trading_policy": _trading_policy_display_from_diagnostics(diagnostics),
        "local_market_data_preflight": _local_market_data_preflight_display_from_diagnostics(diagnostics),
        "portfolio": {},
        "trading_plan": raw_plan.get("trading_plan") or {},
        "signals": raw_plan.get("signals") or [],
        "diagnostics": diagnostics,
        "active_experience_warnings": (
            list(review_memory.get("active_experience_warnings") or [])[:3]
            if isinstance(review_memory, dict)
            else []
        ),
        "review_memory_summary": (
            review_memory.get("summary")
            if isinstance(review_memory, dict) and isinstance(review_memory.get("summary"), dict)
            else {}
        ),
        "strategy_quality": strategy_quality if isinstance(strategy_quality, dict) else {},
        "_source": {
            "plan_path": str(plan_path or ""),
            "plan_metadata": raw_plan.get("plan_metadata") or {},
            "review_memory_path": str(review_memory.get("_snapshot_path") or "") if isinstance(review_memory, dict) else "",
            "strategy_quality_path": str(strategy_quality.get("_snapshot_path") or "") if isinstance(strategy_quality, dict) else "",
        },
    }
