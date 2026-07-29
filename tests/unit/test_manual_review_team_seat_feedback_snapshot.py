"""
文件路径：tests/unit/test_manual_review_team_seat_feedback_snapshot.py
文件名：test_manual_review_team_seat_feedback_snapshot.py
文件职责：验证人工审核中心能列出"团队席位反馈（建议复核）"条目，避免审核入口漏掉 trader 席位受限事实。
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest

from zui.services.manual_review_data_service import list_optional_review_snapshots


def test_manual_review_d1d2_summarizer_uses_canonical_readout_entry() -> None:
    path = Path("zui/services/manual_review_data_service.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    imports: set[str] = set()
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        module = node.module or ""
        imports.add(module)
        if module == "zservices.preflight.d1d2_evidence_chain_service":
            violations.append(str(node.lineno))

    assert "zservices.preflight.readout.index_service" in imports
    assert violations == []


def test_manual_review_optional_snapshots_include_team_seat_feedback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "generated_at": "2026-03-08T15:00:00Z",
        "window_end": "2026-03-07",
        "inputs": {
            "trader_evidence_window_end": {
                "default": {
                    "seat_state_snapshot_summary_by_trader": {
                        "trend": {"status": "limited"},
                        "explorer": {"status": "frozen"},
                    }
                }
            },
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "default": {
                        "diagnostics": {
                            "team_seat_budget_summary": {
                                "limited_seat_count": 1,
                                "frozen_seat_count": 1,
                            },
                            "phase25_verify_summary": {
                                "business_readout": {
                                    "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退"
                                },
                                "offline_eval_verify_summary": {
                                    "traders_total": 4,
                                    "traders_beating_equal_weight": 1,
                                    "by_trader": {
                                        "explorer": {
                                            "decision": "pass",
                                            "business_readout": {
                                                "headline": "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight"
                                            }
                                        }
                                    }
                                }
                            },
                        }
                    }
                }
            }
        },
    }
    (runtime_dir / "trading_plan_offline_eval_last.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    items = list_optional_review_snapshots(
        fair25d_report_path=runtime_dir / "trading_plan_offline_eval_last.json"
    )
    matched = [it for it in items if "团队席位反馈" in getattr(it, "title", "")]
    assert matched
    item = matched[0]
    assert item.page_key == "promotion_review"
    assert "受限=1，冻结=1" in item.summary
    assert "受影响席位=趋势席位、探索席位" in item.summary
    assert "P2.5=P2.5 当前已有学习证据，但赚钱性仍未证明不回退" in item.summary
    assert "跑赢基准=1/4" in item.summary
    assert "当前跑赢席位=探索席位" in item.summary
    assert "C2对照=" not in item.summary
    assert "held_add" not in item.summary

def test_manual_review_optional_snapshots_prefers_phase25_decision_over_headline_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "generated_at": "2026-03-08T15:00:00Z",
        "window_end": "2026-03-07",
        "inputs": {
            "trader_evidence_window_end": {
                "default": {
                    "seat_state_snapshot_summary_by_trader": {}
                }
            },
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "default": {
                        "diagnostics": {
                            "team_seat_budget_summary": {
                                "limited_seat_count": 0,
                                "frozen_seat_count": 0,
                            },
                            "phase25_verify_summary": {
                                "business_readout": {
                                    "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退"
                                },
                                "offline_eval_verify_summary": {
                                    "traders_total": 4,
                                    "traders_beating_equal_weight": 1,
                                    "by_trader": {
                                        "explorer": {
                                            "decision": "pass",
                                            "business_readout": {
                                                "headline": "探索席位 当前证据可继续观察，不建议只靠文案做机器判断",
                                                "note": "窗口=60TD；C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%；C2结论=可进入最小 held_add 实验"
                                            }
                                        }
                                    }
                                }
                            },
                        }
                    }
                }
            }
        },
    }
    (runtime_dir / "trading_plan_offline_eval_last.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    items = list_optional_review_snapshots(
        fair25d_report_path=runtime_dir / "trading_plan_offline_eval_last.json"
    )
    matched = [it for it in items if "团队席位反馈" in getattr(it, "title", "")]
    assert matched
    item = matched[0]
    assert "跑赢基准=1/4" in item.summary
    assert "当前跑赢席位=探索席位" in item.summary

def test_manual_review_pending_items_use_short_reason_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    (runtime_dir / "market_env_auto_rollback_last.json").write_text(
        json.dumps(
            {
                "approval_status": "pending",
                "event_id": "evt-1",
                "requested_at": "2026-03-08T15:00:00Z",
                "reason": "risk_gate_failed",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    items = list_pending_manual_reviews()
    market_env = next(it for it in items if getattr(it, "title", "") == "MarketEnv 回滚人工审批")
    assert market_env.summary == "原因=risk_gate_failed"


def test_manual_review_optional_snapshots_use_short_summary_for_governance_and_receipts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    (runtime_dir / "paper_active").mkdir(parents=True, exist_ok=True)

    (runtime_dir / "candidate_generation_governance_last.json").write_text(
        json.dumps({"generated_at": "2026-03-08T15:00:00Z", "decision": {"reason": "sample_not_ready"}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (runtime_dir / "paper_active" / "paper_auto_evolution_last.json").write_text(
        json.dumps({"generated_at": "2026-03-08T15:00:00Z", "status": "applied", "decision": "apply", "reason": "paper_ready"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    items = list_optional_review_snapshots()
    cg = next(it for it in items if getattr(it, "title", "") == "CandidateGeneration 治理（建议复核）")
    pae = next(it for it in items if getattr(it, "title", "") == "Paper 自动进化（TradingPolicy）回执（建议复核）")
    assert cg.summary == "原因=sample_not_ready"
    assert all(getattr(it, "title", "") != "MoE Canary 治理（建议复核）" for it in items)
    assert pae.summary == "原因=paper_ready"
