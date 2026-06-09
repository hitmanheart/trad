"""
文件路径：tests/tools/test_analyze_continuation_shadow_held_windows.py
文件名：test_analyze_continuation_shadow_held_windows.py
文件职责：保护 continuation held-window 研究脚本优先读取新 `continuation_policy_v1`，仅在缺失时回退旧 `continuation_shadow_v1`。
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.diagnostics.analyze_continuation_shadow_held_windows import _load_market_ctx


def test_load_market_ctx_prefers_continuation_policy_v1(tmp_path: Path) -> None:
    plan_path = tmp_path / "plan.json"
    payload = {
        "diagnostics": {
            "trading_policy": {
                "continuation_policy_v1": {
                    "market_regime_4state_context": {
                        "bucket_4_state": "strong",
                    }
                },
                "continuation_shadow_v1": {
                    "market_regime_4state_context": {
                        "bucket_4_state": "short_risk",
                    }
                },
            }
        }
    }
    plan_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    assert _load_market_ctx(plan_path) == "strong"


def test_load_market_ctx_falls_back_to_legacy_continuation_shadow_v1(tmp_path: Path) -> None:
    plan_path = tmp_path / "plan.json"
    payload = {
        "diagnostics": {
            "trading_policy": {
                "continuation_shadow_v1": {
                    "market_regime_4state_context": {
                        "bucket_4_state": "normal",
                    }
                }
            }
        }
    }
    plan_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    assert _load_market_ctx(plan_path) == "normal"
