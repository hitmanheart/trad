"""
文件路径: tests/unit/test_no_new_direct_backtest_entrypoints.py
文件名: test_no_new_direct_backtest_entrypoints.py
文件职责:
- 防脑裂门禁：禁止在非白名单模块中新增 direct backtest 入口（RealDailyBacktestEngine/BacktestEngine）。

设计说明（与 docs/howto/evaluation_entrypoints.md 对齐）：
- backtest 引擎是“执行事实实现”；对外评估入口应收敛到 UnifiedTrainingEvaluator.evaluate(EvaluationRequest)。
- 迁移期允许少量 direct backtest（证据产物/进化评估/诊断），但必须显式登记在白名单中。
"""

from __future__ import annotations

import re
from pathlib import Path


def test_no_new_direct_backtest_entrypoints_outside_allowlist() -> None:
    root = Path(__file__).resolve().parents[2]

    # Only enforce runtime code surfaces (tests are excluded by design).
    scan_roots = [
        root / "zservices",
        root / "strategies",
        root / "tools",
    ]

    # Allowlisted files (current code facts). Any new direct engine entrypoint must be added here
    # *and* documented in docs/howto/evaluation_entrypoints.md section 0.5.
    allowlisted = {
        # Infrastructure / routers
        "strategies/ai_traders/unified_training_evaluator.py",
    }

    # We only gate on *import surface* to avoid false positives from docstrings or comments.
    direct_import_patterns = [
        re.compile(r"^\\s*from\\s+backtest\\.engine\\.real_daily_backtest\\s+import\\s+RealDailyBacktestEngine\\b", re.M),
        re.compile(r"^\\s*from\\s+backtest\\.engine\\.backtest_engine\\s+import\\s+BacktestEngine\\b", re.M),
        re.compile(r"^\\s*import\\s+backtest\\.engine\\.real_daily_backtest\\b", re.M),
        re.compile(r"^\\s*import\\s+backtest\\.engine\\.backtest_engine\\b", re.M),
    ]

    offenders: list[str] = []
    for base in scan_roots:
        if not base.exists():
            continue
        for p in base.rglob("*.py"):
            rel = p.relative_to(root).as_posix()
            if rel.startswith("tests/"):
                continue
            # Skip allowlisted files early.
            if rel in allowlisted:
                continue

            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except (OSError, UnicodeDecodeError):
                continue

            if any(pat.search(txt) for pat in direct_import_patterns):
                offenders.append(rel)
                continue

    assert not offenders, (
        "发现新增/未登记的 direct backtest 入口（脑裂风险）。\n"
        "请优先改为通过 UnifiedTrainingEvaluator.evaluate(EvaluationRequest) 路由；\n"
        "若确有必要 direct backtest：\n"
        "1) 将文件加入本测试 allowlist；\n"
        "2) 同步更新 docs/howto/evaluation_entrypoints.md 的 0.5 白名单并写明原因；\n"
        f"offenders={offenders}"
    )
