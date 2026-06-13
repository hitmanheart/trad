# 路径：tests/unit/test_web_performance_metrics_instrumentation.py
# 文件：test_web_performance_metrics_instrumentation.py
# 职责：回归测试：web_performance 的 PerformanceMetrics 不得使用随机/模拟数据"冒充真能力"，
#      缺失指标必须显式记录为 missing（metadata/engine state），而不是伪造数值。

from __future__ import annotations

from typing import Any, cast


def test_unified_optimization_engine_metrics_are_facts_only() -> None:
    from zinfra.web_performance.optimization_engine.unified_optimization_engine import (
        UnifiedOptimizationEngine,
    )

    engine = cast(Any, UnifiedOptimizationEngine)()

    metrics = engine._get_current_performance_metrics()
    assert metrics is not None

    # 当前未接入真实采集的指标必须被显式声明为 missing，避免 UI/诊断被"0.0 的假好看"误导。
    expected_missing = {
        "response_time",
        "throughput",
        "error_rate",
        "cache_hit_rate",
        "network_latency",
        "database_query_time",
        "ui_render_time",
    }
    assert expected_missing.issubset(set(engine._last_metrics_missing))

    # 基线建立也应复用同一套 missing/sources 记录逻辑（不要求 psutil 一定可用）。
    engine._establish_performance_baseline()
    assert "metrics_missing" in engine._performance_baseline_meta
    assert expected_missing.issubset(set(engine._performance_baseline_meta["metrics_missing"]))
