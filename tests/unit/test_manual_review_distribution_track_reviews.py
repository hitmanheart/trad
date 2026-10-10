"""
文件路径：tests/unit/test_manual_review_distribution_track_reviews.py
文件名：test_manual_review_distribution_track_reviews.py
文件职责：验证人工审核中心只列出当前活跃 T轨复核提醒，D/R 退役历史证据不再生成待办。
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

    def container(self, **kwargs: object) -> _NoopColumn:
        return _NoopColumn()

    def expander(self, label: str, **kwargs: object) -> _NoopColumn:
        self.messages.append(("expander", label))
        return _NoopColumn()

    def json(self, value: object) -> None:
        self.messages.append(("json", json.dumps(value)))

    def rerun(self) -> None:
        self.messages.append(("rerun", ""))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_distribution_track_review_snapshots(runtime_dir: Path) -> None:
    _write_json(
        runtime_dir / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "generated_at": "2026-05-31T00:55:00Z",
            "summary": {
                "summary_line": "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。",
                "ready_for_manual_review_tracks": ["t_track"],
            },
            "track_reviews": {
                "t_track": {
                    "promotion_view": "long_window_positive_but_still_research_only",
                    "summary_line": "T轨已具备进入 formal_candidate 前的人工研究复核条件。",
                },
            },
        },
    )
    _write_json(
        runtime_dir / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        {
            "generated_at": "2026-05-31T01:00:00Z",
            "review_summary": {
                "review_status": "ready_for_manual_formal_candidate_review",
                "formal_candidate_ready": True,
                "formal_active_ready": False,
                "manual_signoff_required": True,
                "summary_line": "T轨已具备进入 formal_candidate 的人工复核条件；当前 09:00 scheduler-only formal_active 自动入口已固定接线，人工签出提示只服务手动受控入口。",
            },
        },
    )
    _write_json(
        runtime_dir / "research" / "distribution_d_track" / "distribution_d_track_formal_pre_review_last.json",
        {
            "generated_at": "2026-05-31T01:10:00Z",
            "review_summary": {
                "review_status": "ready_for_manual_formal_explanation_review",
                "ready_for_manual_formal_review": True,
                "manual_signoff_required": True,
                "summary_line": "D轨已具备进入人工正式复核的只读条件。",
            },
        },
    )
    _write_json(
        runtime_dir
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json",
        {
            "generated_at": "2026-05-31T01:20:00Z",
            "review_summary": {
                "review_status": "ready_for_manual_expansion_discussion",
                "ready_for_manual_result_review": True,
                "ready_for_expansion_discussion": True,
                "summary_line": "R轨首轮 stable+trend 隔离训练已完成且保持隔离边界；当前可进入人工结果复核与扩圈讨论。",
            },
        },
    )


def test_manual_review_pending_items_include_distribution_track_review_prompts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    _write_distribution_track_review_snapshots(runtime_dir)

    items = list_pending_manual_reviews()
    by_title = {item.title: item for item in items}

    phase5_t_item = by_title["Phase 5：T轨 待人工研究复核"]
    assert phase5_t_item.item_id == "distribution_phase5_track_manual_review:t_track:2026-05-31T00:55:00Z"
    assert phase5_t_item.page_key == "promotion_review"
    assert "promotion_view=long_window_positive_but_still_research_only" in phase5_t_item.summary
    assert "不允许把本提醒读成正式晋级" in str(phase5_t_item.action_hint)

    t_item = by_title["T轨手动入口预检提示"]
    assert t_item.item_id == "distribution_t_track_formal_pre_review:2026-05-31T01:00:00Z"
    assert t_item.page_key == "trading_plan"
    assert "formal_candidate" in t_item.summary
    assert "09:00 自动正式修订已经在生产链固定运行" in str(t_item.action_hint)
    assert "不允许手工绕过护栏直切 formal_active" in str(t_item.action_hint)

    assert "D轨 formal pre-review 待人工解释复核" not in by_title
    assert "R轨 isolated training result 待人工复核" not in by_title
    assert "Phase 5：R轨 待人工研究复核" not in by_title


def test_manual_review_page_renders_distribution_track_review_prompts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zui.pages.manual_review_page as page_mod

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    _write_distribution_track_review_snapshots(runtime_dir)

    streamlit_stub = _ManualReviewStreamlitStub()
    monkeypatch.setattr(page_mod, "st", streamlit_stub)
    monkeypatch.setattr(page_mod, "list_optional_review_snapshots", lambda: [])

    page: Any = SimpleNamespace()
    page_mod.ManualReviewPage.render_content(page)

    rendered_text = "\n".join(text for _, text in streamlit_stub.messages)
    assert "Phase 5：T轨 待人工研究复核" in rendered_text
    assert "不允许把本提醒读成正式晋级、正式放行或自动接线" in rendered_text
    assert "Phase 5：R轨 待人工研究复核" not in rendered_text
    assert "T轨手动入口预检提示" in rendered_text
    assert "09:00 自动正式修订已经在生产链固定运行" in rendered_text
    assert "D轨 formal pre-review 待人工解释复核" not in rendered_text
    assert "R轨 isolated training result 待人工复核" not in rendered_text


def test_selected_ai_retro_renders_proposal_reason_and_frozen_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zui.pages.manual_review_page as page_mod
    from zui.services.manual_review_data_service import ManualReviewItem

    item = ManualReviewItem("ai_trading_retro:2026-W40", "AI candidate", "pending", "warning", None, "manual_review", "summary")
    review = {"summary": "review summary", "findings": [], "proposals": [{
        "proposal_id": "candidate-test", "proposal_status": "trial", "observed_trigger": "trigger fact",
        "counterexamples": ["contrary case"], "rollback": "previous method", "acceptance_test": "forward test",
        "evidence_refs": ["/forward_evaluation/outcomes/0"],
    }]}
    streamlit_stub = _ManualReviewStreamlitStub()
    streamlit_stub.session_state["manual_review_selected_item_id"] = item.item_id
    monkeypatch.setattr(page_mod, "st", streamlit_stub)
    monkeypatch.setattr(page_mod, "list_pending_manual_reviews", lambda: [item])
    monkeypatch.setattr(page_mod, "list_optional_review_snapshots", lambda: [])
    monkeypatch.setattr(page_mod, "is_acknowledged", lambda **kwargs: False)
    monkeypatch.setattr(page_mod, "load_ai_trading_retro_review", lambda _: (review, {"forward_evaluation": {"outcomes": ["frozen date"]}}))
    page: Any = SimpleNamespace()
    page._render_ai_trading_retro_detail = lambda selected: page_mod.ManualReviewPage._render_ai_trading_retro_detail(page, selected)
    page_mod.ManualReviewPage.render_content(page)
    rendered = "\n".join(text for _, text in streamlit_stub.messages)
    for required in ("trigger fact", "contrary case", "previous method", "forward test", "frozen date", "不代表规则已生效"):
        assert required in rendered
    assert ("json", '"frozen date"') in streamlit_stub.messages
