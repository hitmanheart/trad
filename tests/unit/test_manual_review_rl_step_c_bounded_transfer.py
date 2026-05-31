"""
文件路径：tests/unit/test_manual_review_rl_step_c_bounded_transfer.py
文件名：test_manual_review_rl_step_c_bounded_transfer.py
文件职责：验证人工审核中心能列出 RL Step C effective_scores 有界职责迁移评审项。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace, TracebackType
from typing import Any, Literal

import pytest


class _NoopColumn:
    def __enter__(self) -> _NoopColumn:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> Literal[False]:
        return False


class _ManualReviewStreamlitStub:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []
        self.session_state: dict[str, Any] = {}

    def caption(self, text: str) -> None:
        self.messages.append(("caption", str(text)))

    def checkbox(self, label: str, value: bool = False) -> bool:
        self.messages.append(("checkbox", str(label)))
        return bool(value)

    def subheader(self, text: str) -> None:
        self.messages.append(("subheader", str(text)))

    def success(self, text: str) -> None:
        self.messages.append(("success", str(text)))

    def info(self, text: str) -> None:
        self.messages.append(("info", str(text)))

    def warning(self, text: str) -> None:
        self.messages.append(("warning", str(text)))

    def error(self, text: str) -> None:
        self.messages.append(("error", str(text)))

    def write(self, text: object) -> None:
        self.messages.append(("write", str(text)))

    def columns(self, spec: list[int]) -> list[_NoopColumn]:
        self.messages.append(("columns", str(spec)))
        return [_NoopColumn() for _ in spec]

    def button(self, label: str, **kwargs: object) -> bool:
        self.messages.append(("button", str(label)))
        return False

    def divider(self) -> None:
        self.messages.append(("divider", ""))

    def rerun(self) -> None:
        self.messages.append(("rerun", ""))


def _write_effective_scores_bounded_transfer_review(runtime_dir: Path) -> Path:
    target = runtime_dir / "tmp" / "rl_step_c_effective_scores_system_review_last.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "field": "effective_scores",
                "generated_at": "2026-04-26T09:00:00+00:00",
                "apply_path": "bounded_responsibility_transfer",
                "apply_path_status": "ready_for_bounded_transfer_review",
                "path_read": "bounded_transfer_manual_review_not_deletion",
                "path_human_read": (
                    "effective_scores 只允许人工评审强弱解释供货方，不允许删除正式 RL serving 输入"
                ),
                "must_not_read_as": [
                    "formal_deletion_allowed",
                    "orders_or_positions_change_allowed",
                    "rl_mainline_released",
                ],
                "system_review_status": "blocked",
                "ready_for_formal_deletion": False,
                "formal_behavior_apply_allowed": False,
                "blocking_reason": "formal_behavior_blocked_but_bounded_transfer_review_allowed",
                "bounded_transfer_review": {
                    "replacement_source": "effective_scores_rank_based",
                    "replacement_policy": "rank_based_effective_score_v1",
                    "behavior_delta_scope": {
                        "allowed_changes": [
                            "confidence",
                            "raw_strength",
                            "effective_selection_score",
                        ],
                        "forbidden_changes": [
                            "orders",
                            "positions",
                            "reward",
                            "observation",
                            "action_space",
                            "rl_training_label",
                        ],
                    },
                    "manual_review_required": True,
                    "manual_review_closure_contract": {
                        "ack_meaning": "effective_scores_bounded_transfer_review_closed_not_deletion",
                        "ack_scope": "human_reviewed_strength_explanation_supplier_only",
                        "ack_closes_pending_item_only": True,
                        "ack_does_not_allow": [
                            "delete_effective_scores_runtime_input",
                            "change_orders_or_positions",
                            "change_reward",
                            "change_observation",
                            "change_action_space",
                            "change_rl_training_label",
                            "enable_formal_rl_mainline_change",
                        ],
                        "next_allowed_work_after_ack": "ranked_symbols_readonly_precondition_recheck_only",
                    },
                    "formal_deletion_allowed": False,
                    "formal_behavior_apply_allowed": False,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return target


def test_manual_review_pending_items_include_rl_step_c_effective_scores_bounded_transfer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    _write_effective_scores_bounded_transfer_review(runtime_dir)

    items = list_pending_manual_reviews()
    matched = [it for it in items if getattr(it, "title", "") == "RL Step C：effective_scores 有界职责迁移评审"]
    assert matched
    item = matched[0]
    assert item.item_id == "rl_step_c_bounded_transfer:effective_scores:2026-04-26T09:00:00+00:00"
    assert item.page_key == "trading_plan"
    assert item.severity == "warning"
    assert "只允许人工评审强弱解释供货方" in item.summary
    assert "不允许删除正式 RL serving 输入" in item.summary
    assert "rank_based_effective_score_v1" in item.summary
    assert "confidence / raw_strength / effective_selection_score" in item.summary
    assert "effective_scores_bounded_transfer_review_closed_not_deletion" in str(item.action_hint)
    assert "formal_deletion_allowed" in str(item.action_hint)
    assert "rl_mainline_released" in str(item.action_hint)
    assert "不得把本项 ack 解读成删除 effective_scores" in str(item.action_hint)


def test_manual_review_page_renders_rl_step_c_bounded_transfer_safety_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zui.pages.manual_review_page as page_mod

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    _write_effective_scores_bounded_transfer_review(runtime_dir)

    streamlit_stub = _ManualReviewStreamlitStub()
    monkeypatch.setattr(page_mod, "st", streamlit_stub)
    monkeypatch.setattr(page_mod, "list_optional_review_snapshots", lambda: [])

    page = SimpleNamespace()
    page_mod.ManualReviewPage.render_content(page)  # type: ignore[arg-type]

    rendered_text = "\n".join(text for _, text in streamlit_stub.messages)
    assert "RL Step C：effective_scores 有界职责迁移评审" in rendered_text
    assert "只允许人工评审强弱解释供货方" in rendered_text
    assert "不允许删除正式 RL serving 输入" in rendered_text
    assert "允许变化仅限 confidence / raw_strength / effective_selection_score" in rendered_text
    assert "effective_scores_bounded_transfer_review_closed_not_deletion" in rendered_text
    assert "formal_deletion_allowed" in rendered_text
    assert "不得把本项 ack 解读成删除 effective_scores" in rendered_text
    assert "改订单/仓位或放权 RL 主线" in rendered_text


def test_ack_effective_scores_bounded_transfer_does_not_release_deletion_or_behavior(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zui.services.manual_review_data_service import acknowledge, is_acknowledged, list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    review_path = _write_effective_scores_bounded_transfer_review(runtime_dir)

    items = list_pending_manual_reviews()
    item = next(it for it in items if it.title == "RL Step C：effective_scores 有界职责迁移评审")
    assert is_acknowledged(item_id=item.item_id) is False

    assert acknowledge(item_id=item.item_id, note="reviewed strength supplier only") is True
    assert is_acknowledged(item_id=item.item_id) is True

    review_after_ack = json.loads(review_path.read_text(encoding="utf-8"))
    assert review_after_ack["ready_for_formal_deletion"] is False
    assert review_after_ack["formal_behavior_apply_allowed"] is False
    assert review_after_ack["path_read"] == "bounded_transfer_manual_review_not_deletion"
    assert "formal_deletion_allowed" in review_after_ack["must_not_read_as"]

    bounded_review = review_after_ack["bounded_transfer_review"]
    assert bounded_review["formal_deletion_allowed"] is False
    assert bounded_review["formal_behavior_apply_allowed"] is False
    closure = bounded_review["manual_review_closure_contract"]
    assert closure["ack_meaning"] == "effective_scores_bounded_transfer_review_closed_not_deletion"
    assert "delete_effective_scores_runtime_input" in closure["ack_does_not_allow"]
    assert "enable_formal_rl_mainline_change" in closure["ack_does_not_allow"]

    ack_path = runtime_dir / "manual_review_ack.json"
    ack_payload = json.loads(ack_path.read_text(encoding="utf-8"))
    assert item.item_id in ack_payload["ack"]
