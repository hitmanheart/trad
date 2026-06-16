"""
文件路径：tests/unit/test_cognitive_review_smoke_cli.py
文件名：test_cognitive_review_smoke_cli.py
文件职责：保护认知层安全 smoke 外壳的默认隔离与调用顺序，避免后续临时脚本回写正式 latest。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/cognitive_review_smoke.py")
    spec = importlib.util.spec_from_file_location("cognitive_review_smoke", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _path_text(value: str | Path | None) -> str:
    assert value is not None
    return Path(value).as_posix()


def test_cognitive_review_smoke_defaults_to_runtime_data_test_and_calls_chain(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: list[tuple[str, str | None, str]] = []

    def _fake_regime(
        *,
        as_of_date: str | None = None,
        write: bool = False,
        output_root: str | Path | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        assert write is True
        calls.append(("regime", as_of_date, _path_text(output_root)))
        return {"status": "ok", "as_of_date": as_of_date or "2026-03-03"}

    def _fake_case_pack(
        *,
        as_of_date: str | None = None,
        write: bool = False,
        plan_root: str | Path | None = None,
        output_root: str | Path | None = None,
        source_lane: str | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        _ = plan_root
        assert write is True
        assert source_lane == "real"
        calls.append(("case_pack", as_of_date, _path_text(output_root)))
        return {"status": "ok", "case_meta": {"as_of_date": as_of_date or "2026-03-03"}}

    def _fake_review_memory(
        *,
        as_of_date: str | None = None,
        write: bool = False,
        output_root: str | Path | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        assert write is True
        calls.append(("review_memory", as_of_date, _path_text(output_root)))
        return {"status": "ok", "as_of_date": as_of_date or "2026-03-03"}

    def _fake_strategy_quality(
        *,
        as_of_date: str | None = None,
        write: bool = False,
        output_root: str | Path | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        assert write is True
        calls.append(("strategy_quality", as_of_date, _path_text(output_root)))
        return {"status": "ok", "as_of_date": as_of_date or "2026-03-03"}

    def _fake_brief(
        *,
        as_of_date: str | None = None,
        write: bool = False,
        plan_root: str | Path | None = None,
        output_root: str | Path | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        _ = plan_root
        assert write is True
        calls.append(("brief", as_of_date, _path_text(output_root)))
        return {"status": "ok", "as_of_date": as_of_date or "2026-03-03"}

    monkeypatch.setattr(module, "generate_market_env_regime_similarity_report", _fake_regime)
    monkeypatch.setattr(module, "generate_review_case_pack_report", _fake_case_pack)
    monkeypatch.setattr(module, "generate_review_memory_report", _fake_review_memory)
    monkeypatch.setattr(module, "generate_strategy_quality_report", _fake_strategy_quality)
    monkeypatch.setattr(module, "generate_trading_plan_briefing_report", _fake_brief)

    code = module.main(["--as-of-date", "2026-03-03"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "cognitive_review_smoke ok" in captured
    assert "output_root runtime_data/test" in captured
    assert "reads=formal_ssot writes=runtime_data/test" in captured
    assert "不得冒充正式财富" in captured
    assert calls == [
        ("regime", "2026-03-03", "runtime_data/test"),
        ("case_pack", "2026-03-03", "runtime_data/test"),
        ("review_memory", "2026-03-03", "runtime_data/test"),
        ("strategy_quality", "2026-03-03", "runtime_data/test"),
        ("brief", "2026-03-03", "runtime_data/test"),
    ]


def test_cognitive_review_smoke_supports_replay_lane_for_research_candidate(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    received: dict[str, str] = {}

    def _fake_regime(**_kwargs: object) -> dict[str, object]:
        return {"status": "ok", "as_of_date": "2026-03-03"}

    def _fake_case_pack(*, source_lane: str | None = None, **_kwargs: object) -> dict[str, object]:
        received["source_lane"] = str(source_lane)
        return {
            "status": "ok",
            "case_meta": {"as_of_date": "2026-03-03", "source_lane": str(source_lane)},
        }

    def _fake_review_memory(**_kwargs: object) -> dict[str, object]:
        return {"status": "ok", "as_of_date": "2026-03-03"}

    def _fake_strategy_quality(**_kwargs: object) -> dict[str, object]:
        return {"status": "ok", "as_of_date": "2026-03-03"}

    def _fake_brief(**_kwargs: object) -> dict[str, object]:
        return {"status": "ok", "as_of_date": "2026-03-03"}

    monkeypatch.setattr(module, "generate_market_env_regime_similarity_report", _fake_regime)
    monkeypatch.setattr(module, "generate_review_case_pack_report", _fake_case_pack)
    monkeypatch.setattr(module, "generate_review_memory_report", _fake_review_memory)
    monkeypatch.setattr(module, "generate_strategy_quality_report", _fake_strategy_quality)
    monkeypatch.setattr(module, "generate_trading_plan_briefing_report", _fake_brief)

    code = module.main(["--as-of-date", "2026-03-03", "--source-lane", "replay"])
    captured = capsys.readouterr().out

    assert code == 0
    assert received["source_lane"] == "replay"
    assert "source_lane replay" in captured
    assert "研究候选" in captured
