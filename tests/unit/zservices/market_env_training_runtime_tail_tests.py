"""
文件路径：tests/unit/zservices/market_env_training_runtime_tail_tests.py
文件名：market_env_training_runtime_tail_tests.py
文件职责：承接 market_env training runtime 的 daily facts / refresh / pointer / resolve context 尾部场景测试，降低主测试文件长度。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from share.types import ValidationIssue, ValidationReport, ValidationSeverity
from tests.unit.zservices.market_env_training_runtime_test_helpers import (
    install_market_env_test_calendar,
    market_env_probability_json,
    write_market_env_index_daily_sample,
)
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    MARKET_ENV_MODEL_FEATURE_NAMES,
)


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_market_env_trade_date_coverage_rejects_internal_open_day_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts

    install_market_env_test_calendar(tmp_path, monkeypatch, "2026-04-01", "2026-04-03")
    result = facts._validate_market_env_trade_date_coverage(
        ["2026-04-01", "2026-04-03"],
        required_start_date="2026-04-01",
        required_end_date="2026-04-03",
    )

    assert result["status"] == "trade_date_coverage_invalid"
    assert result["missing_days"] == ["2026-04-02"]


@pytest.mark.parametrize("failure", [None, RuntimeError, KeyboardInterrupt])
def test_bound_market_env_frame_scope_preserves_coverage_copies_and_outer_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: type[BaseException] | None,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts

    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)

    def frame(version: str, value: float) -> pd.DataFrame:
        return pd.DataFrame({
            "market_env_model_version_id": [version, version], "probe": [value, value],
        }, index=pd.date_range("2026-01-01", periods=2, name="trade_date"))

    def read(version: str = "v1", **kwargs: str) -> tuple[pd.DataFrame, dict[str, object]]:
        return facts.load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id=version, **kwargs)

    for version in ["v1", "v2"]:
        frame(version, 0.9).reset_index().to_csv(tmp_path / f"market_env_daily_facts__000001.SH__{version}.csv", index=False)
    outer = frame("v1", 0.1)
    inner = frame("v1", 0.2)
    with facts.use_bound_market_env_daily_facts_frames(frames={("000001.SH", " v1 "): outer}):
        outer["probe"] = 99.0
        first, diag = read()
        assert diag["status"] == "ready" and first["probe"].tolist() == [0.1, 0.1]
        first["probe"] = 98.0
        assert read()[0]["probe"].tolist() == [0.1, 0.1]
        for kwargs, status in [({"required_start_date": "2025-12-31"}, "bound_range_not_covered_start"), ({"required_end_date": "2026-01-03"}, "bound_range_not_covered_end")]:
            failed, diag = read(**kwargs)
            assert failed.empty and diag["status"] == status
        assert read()[1]["status"] == "ready"
        # An unregistered binding keeps its original disk read semantics.
        assert read("v2")[0]["probe"].tolist() == [0.9, 0.9]
        frame("v2", 0.8).reset_index().to_csv(tmp_path / "market_env_daily_facts__000001.SH__v2.csv", index=False)
        assert read("v2")[0]["probe"].tolist() == [0.8, 0.8]
        try:
            with facts.use_bound_market_env_daily_facts_frames(frames={("000001.SH", "v1"): inner}):
                assert read()[0]["probe"].tolist() == [0.2, 0.2]
                if failure is not None:
                    raise failure("isolated_scope_exit")
        except (RuntimeError, KeyboardInterrupt) as exc:
            assert failure is type(exc)
        assert read()[0]["probe"].tolist() == [0.1, 0.1]
        with pytest.raises(ValueError, match="trade_date_index_required"), facts.use_bound_market_env_daily_facts_frames(frames={("000001.SH", "v1"): inner.reset_index()}):
            pytest.fail("invalid scope must not enter")
        assert read()[0]["probe"].tolist() == [0.1, 0.1]
    assert facts._BOUND_FACTS_FRAMES.get() is None
    assert read()[0]["probe"].tolist() == [0.9, 0.9]


@pytest.mark.parametrize("update_pointer,failure_stage", [(False, "none"), (True, "none"), (False, "csv"), (True, "csv"), (False, "csv_commit"), (True, "pointer")])
def test_market_env_refresh_publishes_complete_files_and_preserves_failed_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, update_pointer: bool, failure_stage: str,
) -> None:
    from types import SimpleNamespace
    from typing import TextIO, cast

    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.market_env.market_env_judge_service import MarketEnvJudgeFactory

    target = tmp_path / "market_env_daily_facts__000001.SH__fixture_version.csv"
    pointer = tmp_path / "pointer.json"
    old = pd.DataFrame({
        "trade_date": ["2026-01-01", "2026-01-02"],
        "market_env_model_version_id": ["fixture_version"] * 2, "probe_value": [0.1, 0.1],
    })
    new = pd.DataFrame({
        "trade_date": ["2026-01-01", "2026-01-02", "2026-01-03"],
        "market_env_model_version_id": ["fixture_version"] * 3, "probe_value": [0.1, 0.1, 0.9],
    })
    old.to_csv(target, index=False)
    pointer.write_text(json.dumps({"status": "ready", "model_version_id": "previous_version"}), encoding="utf-8")
    old_csv, old_pointer = target.read_bytes(), pointer.read_bytes()
    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)
    monkeypatch.setattr(facts, "_load_index_daily_csv", lambda *a, **kw: pd.DataFrame({"date": pd.to_datetime(["2026-01-03"])}))
    monkeypatch.setattr(facts, "build_market_env_daily_facts_frame", lambda **kw: new)
    monkeypatch.setattr(MarketEnvJudgeFactory, "create_market_env_judge", lambda *a, **kw: SimpleNamespace(load_model=lambda *a, **kw: True))
    original_csv = pd.DataFrame.to_csv
    original_commit = AtomicFileWriter._atomic_commit
    current_failure = failure_stage
    mid_write_reads: list[tuple[object, list[float]]] = []
    pointer_commit_checks: list[bytes] = []

    def write_partial_then_complete(handle: TextIO) -> None:
        handle.write("trade_date,market_env_model_version_id\n")
        handle.flush()
        loaded, diag = facts.load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id="fixture_version")
        values = loaded["probe_value"].tolist() if not loaded.empty else []
        mid_write_reads.append((diag.get("status"), values))
        if current_failure == "csv":
            raise OSError("isolated_csv_serialization_failure")
        handle.seek(0)
        handle.truncate()
        original_csv(new, handle, index=False)

    def staged_csv(frame: pd.DataFrame, path_or_buf: object = None, *args: object, **kwargs: object) -> None:
        if frame is not new:
            original_csv(frame, path_or_buf, *args, **kwargs)
        elif isinstance(path_or_buf, str | Path):
            with Path(path_or_buf).open("w", encoding="utf-8") as handle:
                write_partial_then_complete(handle)
        else:
            write_partial_then_complete(cast(TextIO, path_or_buf))

    def checked_commit(writer: AtomicFileWriter) -> None:
        if writer.target_path == target and current_failure == "csv_commit":
            raise OSError("isolated_csv_commit_failure")
        if writer.target_path == pointer:
            pointer_commit_checks.append(pointer.read_bytes())
            loaded, diag = facts.load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id="fixture_version")
            assert diag["status"] == "ready" and len(loaded) == 3
            if current_failure == "pointer":
                raise OSError("isolated_pointer_commit_failure")
        original_commit(writer)

    monkeypatch.setattr(pd.DataFrame, "to_csv", staged_csv)
    monkeypatch.setattr(AtomicFileWriter, "_atomic_commit", checked_commit)

    def refresh() -> dict[str, object]:
        return facts.refresh_market_env_daily_facts_for_model(
            model_version_id="fixture_version", model_path="unused", index_symbols=["000001.SH"],
            as_of_date="2026-01-03", lookback_days=20, model_feature_profile=MARKET_ENV_ACTIVE_FEATURE_PROFILE,
            model_feature_count=1, pointer_path=pointer, update_pointer=update_pointer, pandera_enabled=False,
        )

    if failure_stage != "none":
        with pytest.raises(OSError, match=f"isolated_{failure_stage}_"):
            refresh()
        assert pointer.read_bytes() == old_pointer
        if failure_stage in {"csv", "csv_commit"}:
            assert target.read_bytes() == old_csv
        assert not list(tmp_path.glob(".*.tmp"))
        current_failure = "none"
    # The consumer always sees the last complete publication during serialization.
    assert all(status == "ready" and values == [0.1, 0.1] for status, values in mid_write_reads)
    mid_write_reads.clear()
    out = refresh()
    assert out["success"] is True
    loaded, diag = facts.load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id="fixture_version")
    assert diag["status"] == "ready" and loaded["probe_value"].tolist() == [0.1, 0.1, 0.9]
    if update_pointer:
        published = _require_json_dict(json.loads(pointer.read_text(encoding="utf-8")))
        assert published["model_version_id"] == "fixture_version"
        assert out["pointer_generated_at"] == published["generated_at_utc"]
        assert pointer_commit_checks and all(value == old_pointer for value in pointer_commit_checks)
    else:
        assert pointer.read_bytes() == old_pointer and not pointer_commit_checks
        assert out["pointer_generated_at"] is None
    complete_csv = target.read_bytes()
    mid_write_reads.clear()
    assert refresh()["success"] is True
    assert target.read_bytes() == complete_csv
    assert all(status == "ready" and values == [0.1, 0.1, 0.9] for status, values in mid_write_reads)
    assert not list(tmp_path.glob(".*.tmp"))


def test_load_market_env_daily_fact_for_model_version_reads_only_bound_file(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    facts_dir = tmp_path / "runtime_data" / "market_env_daily_facts"
    facts_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "trade_date": "2026-07-23",
                "market_env_model_version_id": "market_env_bound_v1",
                "market_env_confidence": 0.61,
            },
            {
                "trade_date": "2026-07-24",
                "market_env_model_version_id": "market_env_bound_v1",
                "market_env_confidence": 0.73,
            },
        ]
    ).to_csv(
        facts_dir / "market_env_daily_facts__000001.SH__market_env_bound_v1.csv",
        index=False,
    )
    pd.DataFrame(
        [
            {
                "trade_date": "2026-07-24",
                "market_env_model_version_id": "market_env_active_v2",
                "market_env_confidence": 0.99,
            }
        ]
    ).to_csv(
        facts_dir / "market_env_daily_facts__000001.SH__market_env_active_v2.csv",
        index=False,
    )

    from zservices.market_env.daily_facts_runtime import (
        load_market_env_daily_fact_for_model_version,
    )

    row, diag = load_market_env_daily_fact_for_model_version(
        as_of_date="2026-07-24",
        index_symbol="000001.SH",
        model_version_id="market_env_bound_v1",
    )

    assert row["market_env_confidence"] == pytest.approx(0.73)
    assert row["trade_date"] == "2026-07-24"
    assert diag["status"] == "ready"
    assert diag["model_version_id"] == "market_env_bound_v1"
    assert diag["binding_semantics"] == "immutable_consumer_model_version"


def test_load_bound_market_env_daily_facts_frame_scopes_explicit_range(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    facts_dir = tmp_path / "runtime_data" / "market_env_daily_facts"
    facts_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {"trade_date": "2026-07-23", "market_env_model_version_id": "bound_v1", "value": 1.0},
            {"trade_date": "2026-07-24", "market_env_model_version_id": "bound_v1", "value": 2.0},
            {"trade_date": "2026-07-25", "market_env_model_version_id": "bound_v1", "value": 3.0},
        ]
    ).to_csv(facts_dir / "market_env_daily_facts__000001.SH__bound_v1.csv", index=False)

    from zservices.market_env.daily_facts_runtime import load_bound_market_env_daily_facts_frame

    loaded, diag = load_bound_market_env_daily_facts_frame(
        index_symbol="000001.SH",
        model_version_id="bound_v1",
        required_start_date="2026-07-24",
        required_end_date="2026-07-24",
    )

    assert diag["status"] == "ready"
    assert diag["trade_date_min"] == "2026-07-24"
    assert diag["trade_date_max"] == "2026-07-24"
    assert loaded.index.tolist() == [pd.Timestamp("2026-07-24")]
    assert loaded["value"].tolist() == [2.0]


def test_strict_bound_market_env_read_validates_duplicate_dates_before_deduplication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts

    install_market_env_test_calendar(tmp_path, monkeypatch, "2026-04-01", "2026-04-03")
    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)
    path = tmp_path / "market_env_daily_facts__000001.SH__bound_v1.csv"
    path.write_text(
        "trade_date,market_env_model_version_id,value\n"
        "2026-04-01,bound_v1,1\n2026-04-02,bound_v1,2\n2026-04-02,bound_v1,3\n",
        encoding="utf-8",
    )

    def read(start: str, end: str) -> tuple[pd.DataFrame, dict[str, object]]:
        return facts.load_bound_market_env_daily_facts_frame(
            index_symbol="000001.SH", model_version_id="bound_v1",
            required_start_date=start, required_end_date=end, validate_trade_date_coverage=True,
        )

    outside_window, outside_diag = read("2026-04-01", "2026-04-01")
    assert outside_diag["status"] == "ready"
    assert outside_window["value"].tolist() == [1]

    result, diag = read("2026-04-01", "2026-04-02")
    assert diag["status"] == "bound_trade_date_coverage_invalid"
    assert diag["duplicate_days"] == 1
    assert diag["missing_days"] == []
    assert result.empty

    _, tail_diag = read("2026-04-01", "2026-04-03")
    assert tail_diag["missing_days"] == ["2026-04-03"]
    assert not facts.is_bound_market_env_coverage_missing_tail(tail_diag)


def test_load_market_env_daily_fact_for_model_version_rejects_stale_bound_file(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    facts_dir = tmp_path / "runtime_data" / "market_env_daily_facts"
    facts_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "trade_date": "2026-07-24",
                "market_env_model_version_id": "market_env_bound_v1",
                "market_env_confidence": 0.73,
            }
        ]
    ).to_csv(
        facts_dir / "market_env_daily_facts__000001.SH__market_env_bound_v1.csv",
        index=False,
    )

    from zservices.market_env.daily_facts_runtime import (
        load_market_env_daily_fact_for_model_version,
    )

    row, diag = load_market_env_daily_fact_for_model_version(
        as_of_date="2026-07-27",
        index_symbol="000001.SH",
        model_version_id="market_env_bound_v1",
    )

    assert row == {}
    assert diag["status"] == "bound_range_not_covered_end"
    assert diag["actual_end_date"] == "2026-07-24"


def test_ensure_active_market_env_daily_facts_ready_rejects_missing_pointer(tmp_path: Path, monkeypatch) -> None:
    write_market_env_index_daily_sample(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )
    assert res["success"] is True
    facts_last = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    facts_last.unlink()

    diag = ensure_active_market_env_daily_facts_ready(
        index_symbols=["000300.SH"],
        as_of_date=None,
        lookback_days=120,
        allow_refresh=True,
    )

    assert diag["success"] is False
    assert diag["status"] == "active_model_pointer_unavailable"
    assert not facts_last.exists()


def test_ensure_active_market_env_daily_facts_ready_keeps_attention_when_refresh_disabled(monkeypatch) -> None:
    from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {
            "status": "ready",
            "model_version_id": "market_env_v_test",
            "model_path": "models/registry/models/market_env_v_test.pkl",
            "model_feature_profile": "index_core_v2",
            "model_feature_count": 12,
        },
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        lambda **kwargs: (
            pd.DataFrame(),
            {"status": "missing_pointer"},
        ),
    )

    diag = ensure_active_market_env_daily_facts_ready(
        index_symbols=["000300.SH"],
        as_of_date="2026-04-03",
        lookback_days=120,
        allow_refresh=False,
    )

    assert diag["status"] == "attention"
    assert diag["success"] is False
    assert diag["source"] == "cache_not_ready_and_refresh_disabled"


def test_refresh_market_env_daily_facts_marks_attention_when_output_lags_target_date(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.daily_facts_runtime as mod

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02", "2026-04-03"],
                "close": [1.0, 1.1, 1.2],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_probability_distribution_json": [market_env_probability_json()] * 2,
            }
        ),
    )

    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-03",
        lookback_days=120,
        model_feature_profile="index_core_v2",
        model_feature_count=12,
    )

    assert out["status"] == "attention"
    assert out["success"] is False
    files_by_index_symbol = _require_json_dict(out.get("files_by_index_symbol"))
    file_node = _require_json_dict(files_by_index_symbol.get("000001.SH"))
    assert file_node["status"] == "attention"
    assert file_node["coverage_ready"] is False
    assert file_node["trade_date_max"] == "2026-04-02"
    assert file_node["target_trade_date_max"] == "2026-04-03"


def test_refresh_market_env_daily_facts_can_write_custom_pointer_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.daily_facts_runtime as mod

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02"],
                "open": [1.0, 1.1],
                "high": [1.1, 1.2],
                "low": [0.9, 1.0],
                "close": [1.0, 1.1],
                "volume": [1000.0, 1100.0],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_probability_distribution_json": [market_env_probability_json()] * 2,
            }
        ),
    )

    custom_pointer = tmp_path / "runtime_data" / "test" / "market_env_daily_facts_last__v5.json"
    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-02",
        lookback_days=120,
        model_feature_profile="index_core_v5",
        model_feature_count=16,
        pointer_path=custom_pointer,
    )

    assert out["success"] is True
    assert Path(str(out["pointer_path"])) == custom_pointer
    assert custom_pointer.exists()
    assert not (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").exists()


def test_refresh_bound_market_env_daily_facts_does_not_update_active_pointer(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.market_env import daily_facts_runtime as mod

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    active_pointer = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    active_pointer.parent.mkdir(parents=True, exist_ok=True)
    active_payload = '{"model_version_id":"active_v2","status":"ready"}\n'
    active_pointer.write_text(active_payload, encoding="utf-8")
    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-07-30", "2026-07-31"],
                "close": [10.0, 10.1],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-07-30", "2026-07-31"],
                "market_env_model_version_id": ["bound_v1", "bound_v1"],
                "market_env_probability_distribution_json": [market_env_probability_json()] * 2,
            }
        ),
    )

    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="bound_v1",
        model_path="models/registry/models/bound_v1.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-07-31",
        lookback_days=120,
        model_feature_profile="index_core_v5",
        model_feature_count=16,
        update_pointer=False,
    )

    assert out["success"] is True
    assert out["pointer_updated"] is False
    assert out["pointer_path"] == ""
    assert active_pointer.read_text(encoding="utf-8") == active_payload
    assert (
        tmp_path
        / "runtime_data"
        / "market_env_daily_facts"
        / "market_env_daily_facts__000001.SH__bound_v1.csv"
    ).exists()


def test_refresh_market_env_daily_facts_preserves_other_indices_for_same_model(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.market_env import daily_facts_runtime as mod

    raw_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    raw_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=25, freq="D"),
            "open": [10.0] * 25,
            "high": [11.0] * 25,
            "low": [9.0] * 25,
            "close": [10.0 + i * 0.1 for i in range(25)],
            "volume": [1000.0] * 25,
        }
    ).to_csv(raw_dir / "000001.SH_daily.csv", index=False)

    existing_dir = tmp_path / "runtime_data" / "market_env_daily_facts"
    existing_dir.mkdir(parents=True, exist_ok=True)
    existing_path = existing_dir / "market_env_daily_facts__000300.SH__demo_model.csv"
    pd.DataFrame(
        {
            "trade_date": ["2026-01-24", "2026-01-25"],
            "market_env_probability_distribution_json": [market_env_probability_json()] * 2,
        }
    ).to_csv(existing_path, index=False)

    pointer_path = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    pointer_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "model_version_id": "demo_model",
                "lookback_days": 120,
                "files_by_index_symbol": {
                    "000300.SH": {
                        "status": "ready",
                        "coverage_ready": True,
                        "path": str(existing_path.relative_to(tmp_path)).replace("\\", "/"),
                        "row_count": 2,
                        "trade_date_min": "2026-01-24",
                        "trade_date_max": "2026-01-25",
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService.load_model",
        lambda self, model_path, version=None: True,
    )

    def _fake_build_frame(**kwargs):  # noqa: ANN003
        del kwargs
        return pd.DataFrame(
            {
                "trade_date": ["2026-01-24", "2026-01-25"],
                "market_env_probability_distribution_json": [market_env_probability_json()] * 2,
                "market_env_confidence": [0.3, 0.3],
            }
        )

    monkeypatch.setattr(mod, "build_market_env_daily_facts_frame", _fake_build_frame)

    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="demo_model",
        model_path="models/registry/models/demo_model.pkl",
        index_symbols=["000001.SH"],
        as_of_date=None,
        lookback_days=120,
        model_feature_profile=str(MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        model_feature_count=int(len(MARKET_ENV_MODEL_FEATURE_NAMES)),
        pointer_path=pointer_path,
    )

    assert out["success"] is True
    assert out["preserved_index_symbols"] == ["000300.SH"]
    refreshed = json.loads(pointer_path.read_text(encoding="utf-8"))
    files_by_symbol = refreshed["files_by_index_symbol"]
    assert sorted(files_by_symbol.keys()) == ["000001.SH", "000300.SH"]
    assert files_by_symbol["000300.SH"]["path"] == str(existing_path.relative_to(tmp_path)).replace("\\", "/")
    assert files_by_symbol["000001.SH"]["status"] == "ready"


def test_market_env_daily_facts_parses_mixed_timestamp_like_index_dates() -> None:
    from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

    frame = pd.DataFrame(
        {
            "date": ["2026-04-17", "2026-04-29 00:00:00", "2026-04-30"],
            "open": [1.0, 2.0, 3.0],
            "high": [1.1, 2.1, 3.1],
            "low": [0.9, 1.9, 2.9],
            "close": [1.0, 2.0, 3.0],
            "volume": [100.0, 200.0, 300.0],
        }
    )

    out = _sanitize_index_daily_ohlcv_frame(frame, date_column="date")

    assert out["date"].dt.strftime("%Y-%m-%d").tolist() == [
        "2026-04-17",
        "2026-04-29",
        "2026-04-30",
    ]


def test_market_env_daily_facts_filters_placeholder_before_same_day_deduplication() -> None:
    from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

    frame = pd.DataFrame(
        [
            {
                "date": "2025-01-02",
                "open": 3931.8155,
                "high": 3934.2034,
                "low": 3796.3389,
                "close": 3820.3952,
                "volume": 217898724.0,
            },
            {
                "date": "2025-01-02",
                "open": None,
                "high": None,
                "low": None,
                "close": 10.5,
                "volume": None,
            },
        ]
    )

    out = _sanitize_index_daily_ohlcv_frame(frame, date_column="date")

    assert out["close"].tolist() == [3820.3952]


def test_market_env_daily_facts_pandera_validation_is_readonly_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

    frame = pd.DataFrame(
        {
            "date": ["2026-04-17", "2026-04-18"],
            "open": [1.0, 2.0],
            "high": [1.1, 2.1],
            "low": [0.9, 1.9],
            "close": [1.0, 2.0],
            "volume": [100.0, 200.0],
        }
    )

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：close",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level("WARNING")
    out = _sanitize_index_daily_ohlcv_frame(frame, date_column="date")

    assert len(out) == 2
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_market_env_daily_facts_can_disable_pandera_validation_per_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

    frame = pd.DataFrame(
        {
            "date": ["2026-04-17", "2026-04-18"],
            "open": [1.0, 2.0],
            "high": [1.1, 2.1],
            "low": [0.9, 1.9],
            "close": [1.0, 2.0],
            "volume": [100.0, 200.0],
        }
    )

    calls: list[bool | None] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        calls.append(enabled)
        return None

    monkeypatch.setattr("zservices.market_env.daily_facts_runtime.validate_dataframe_contract", _fake_validate)

    out = _sanitize_index_daily_ohlcv_frame(
        frame,
        date_column="date",
        pandera_enabled=False,
    )

    assert len(out) == 2
    assert calls == [False]


def test_market_env_daily_facts_output_pandera_validation_is_readonly_warning(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import zservices.market_env.daily_facts_runtime as mod

    monkeypatch.chdir(tmp_path)

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02"],
                "open": [1.0, 1.1],
                "high": [1.1, 1.2],
                "low": [0.9, 1.0],
                "close": [1.0, 1.1],
                "volume": [1000.0, 1100.0],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_model_version_id": ["demo", "demo"],
                "market_env_confidence": [0.6, 0.7],
                "market_env_confidence_semantics": ["direction_volatility_axis_combined"] * 2,
                "market_env_legacy_cross_axis_confidence": [0.6, 0.7],
                "market_env_direction_confidence": [0.5, 0.6],
                "market_env_direction_top2_margin": [0.3, 0.4],
                "market_env_volatility_confidence": [0.5, 0.6],
                "market_env_volatility_top2_margin": [0.2, 0.3],
                "market_env_axis_combined_state": ["trend_up+low_volatility"] * 2,
                "market_env_axis_combined_confidence": [0.6, 0.7],
                "market_env_axis_combined_margin": [0.2, 0.3],
                "market_env_axis_uncertain_flag": [0.0, 0.0],
                "market_env_prediction_source": ["model_predict_proba"] * 2,
                "market_env_probability_distribution_json": [market_env_probability_json()] * 2,
                "market_trend_direction": ["trend_up"] * 2,
                "market_trend_strength": [0.4, 0.5],
                "market_volatility_state": ["low_volatility"] * 2,
            }
        ),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：market_env_probability_distribution_json",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level("WARNING")
    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-02",
        lookback_days=120,
        model_feature_profile="index_core_v5",
        model_feature_count=16,
    )

    assert out["status"] == "ready"
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_market_env_daily_facts_output_can_disable_pandera_validation_per_call(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zservices.market_env.daily_facts_runtime as mod

    monkeypatch.chdir(tmp_path)

    class _FakeService:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def load_model(self, *args, **kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "zservices.market_env.market_env_judge_service.MarketEnvJudgeService",
        _FakeService,
    )
    monkeypatch.setattr(mod, "_load_pointer_payload", lambda pointer_path=None: {})
    monkeypatch.setattr(
        mod,
        "_load_index_daily_csv",
        lambda symbol, as_of_date=None: pd.DataFrame(
            {
                "date": ["2026-04-01", "2026-04-02"],
                "open": [1.0, 1.1],
                "high": [1.1, 1.2],
                "low": [0.9, 1.0],
                "close": [1.0, 1.1],
                "volume": [1000.0, 1100.0],
            }
        ),
    )
    monkeypatch.setattr(
        mod,
        "build_market_env_daily_facts_frame",
        lambda **kwargs: pd.DataFrame(
            {
                "trade_date": ["2026-04-01", "2026-04-02"],
                "market_env_model_version_id": ["demo", "demo"],
                "market_env_confidence": [0.6, 0.7],
                "market_env_confidence_semantics": ["direction_volatility_axis_combined"] * 2,
                "market_env_legacy_cross_axis_confidence": [0.6, 0.7],
                "market_env_direction_confidence": [0.5, 0.6],
                "market_env_direction_top2_margin": [0.3, 0.4],
                "market_env_volatility_confidence": [0.5, 0.6],
                "market_env_volatility_top2_margin": [0.2, 0.3],
                "market_env_axis_combined_state": ["trend_up+low_volatility"] * 2,
                "market_env_axis_combined_confidence": [0.6, 0.7],
                "market_env_axis_combined_margin": [0.2, 0.3],
                "market_env_axis_uncertain_flag": [0.0, 0.0],
                "market_env_prediction_source": ["model_predict_proba"] * 2,
                "market_env_probability_distribution_json": [market_env_probability_json()] * 2,
                "market_trend_direction": ["trend_up"] * 2,
                "market_trend_strength": [0.4, 0.5],
                "market_volatility_state": ["low_volatility"] * 2,
            }
        ),
    )

    calls: list[bool | None] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        calls.append(enabled)
        return None

    monkeypatch.setattr("zservices.market_env.daily_facts_runtime.validate_dataframe_contract", _fake_validate)

    out = mod.refresh_market_env_daily_facts_for_model(
        model_version_id="market_env_v_test",
        model_path="models/registry/models/market_env_v_test.pkl",
        index_symbols=["000001.SH"],
        as_of_date="2026-04-02",
        lookback_days=120,
        model_feature_profile="index_core_v5",
        model_feature_count=16,
        pandera_enabled=False,
    )

    assert out["status"] == "ready"
    assert calls[-1] is False


def test_market_env_training_runtime_forwards_candidate_pointer_path(tmp_path: Path, monkeypatch) -> None:
    write_market_env_index_daily_sample(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.training_runtime as runtime

    captured: dict[str, object] = {}
    original_write = runtime.write_market_env_daily_facts_artifacts

    def _wrapped_write(**kwargs):
        captured["pointer_path"] = kwargs.get("pointer_path")
        captured["validate_trade_date_coverage"] = kwargs.get("validate_trade_date_coverage")
        return original_write(**kwargs)

    monkeypatch.setattr(runtime, "write_market_env_daily_facts_artifacts", _wrapped_write)

    candidate_pointer = "runtime_data/test/market_env_daily_facts_last__v5.json"
    res = runtime.run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={
            "num_epochs": 1,
            "early_stopping_patience": 1,
            "model_feature_profile": "index_core_v5",
            "market_env_daily_facts_pointer_path": candidate_pointer,
        },
    )

    assert res["success"] is True
    assert captured["pointer_path"] == candidate_pointer
    assert captured["validate_trade_date_coverage"] is True
    assert (tmp_path / candidate_pointer).exists()


def test_market_env_training_runtime_marks_formal_pit_backfill_as_historical(
    tmp_path: Path, monkeypatch
) -> None:
    write_market_env_index_daily_sample(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)

    import zservices.market_env.training_runtime as runtime
    from zservices.market_env.daily_facts_runtime import MARKET_ENV_DAILY_FACTS_LAST_PATH

    active_pointer = tmp_path / str(MARKET_ENV_DAILY_FACTS_LAST_PATH)
    active_pointer.parent.mkdir(parents=True, exist_ok=True)
    active_pointer.write_text('{"model_version_id":"existing_active"}\n', encoding="utf-8")
    active_pointer_before = active_pointer.read_bytes()
    captured: dict[str, object] = {}
    original_write = runtime.write_market_env_daily_facts_artifacts

    def _wrapped_write(**kwargs):
        captured.update(kwargs)
        return original_write(**kwargs)

    monkeypatch.setattr(runtime, "write_market_env_daily_facts_artifacts", _wrapped_write)

    res = runtime.run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        as_of_date="2026-04-02",
        trigger_source="fixupdate1_formal_pit_market_env_backfill",
        extra_metadata={
            "num_epochs": 1,
            "early_stopping_patience": 1,
            "formal_pit_backfill": True,
            "market_env_daily_facts_pointer_path": "runtime_data/tmp/pit_pointer.json",
        },
    )

    assert res["success"] is True
    manifest_path = Path(str(res.get("manifest_path") or ""))
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    metadata = manifest.get("metadata") if isinstance(manifest, dict) else {}
    metadata = metadata if isinstance(metadata, dict) else {}
    manifest_registration = metadata.get("model_version_registration")
    manifest_registration = manifest_registration if isinstance(manifest_registration, dict) else {}
    assert manifest_registration.get("mode") == "historical_pit_model"
    assert captured.get("update_pointer") is False
    assert active_pointer.read_bytes() == active_pointer_before
    candidate_pointer = tmp_path / "runtime_data/tmp/pit_pointer.json"
    assert not candidate_pointer.exists()
    facts_path = (
        tmp_path
        / "runtime_data/market_env_daily_facts"
        / f"market_env_daily_facts__000300.SH__{res['version_id']}.csv"
    )
    assert facts_path.is_file()

    versions = json.loads((tmp_path / "models" / "registry" / "versions.json").read_text(encoding="utf-8"))
    version_payload = versions[res["version_id"]]
    version_payload = version_payload if isinstance(version_payload, dict) else {}
    version_meta = version_payload.get("metadata")
    version_meta = version_meta if isinstance(version_meta, dict) else {}
    assert version_meta.get("registration_mode") == "historical_pit_model"


def test_refresh_market_env_daily_facts_rebuilds_when_existing_csv_missing_model_features(tmp_path: Path, monkeypatch) -> None:
    write_market_env_index_daily_sample(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.daily_facts_runtime import refresh_market_env_daily_facts_for_model
    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )
    assert res["success"] is True

    facts_last = json.loads((tmp_path / "runtime_data" / "market_env_daily_facts_last.json").read_text(encoding="utf-8"))
    csv_path = tmp_path / str(facts_last["files_by_index_symbol"]["000300.SH"]["path"])
    old_df = pd.read_csv(csv_path)
    old_columns = [c for c in old_df.columns if c not in set(MARKET_ENV_MODEL_FEATURE_NAMES)]
    pd.DataFrame(old_df[old_columns]).to_csv(csv_path, index=False)

    rebuilt = refresh_market_env_daily_facts_for_model(
        model_version_id=str(res["version_id"]),
        model_path=str(tmp_path / "models" / "registry" / "models" / f"{res['version_id']}.pkl"),
        index_symbols=["000300.SH"],
        as_of_date=None,
        lookback_days=120,
        model_feature_profile=str(MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        model_feature_count=int(len(MARKET_ENV_MODEL_FEATURE_NAMES)),
    )

    assert rebuilt["success"] is True
    rebuilt_files_by_index_symbol = _require_json_dict(rebuilt["files_by_index_symbol"])
    rebuilt_file = _require_json_dict(rebuilt_files_by_index_symbol["000300.SH"])
    assert rebuilt_file["refresh_mode"] == "full_rebuild_missing_feature_columns"
    new_df = pd.read_csv(csv_path)
    for col in MARKET_ENV_MODEL_FEATURE_NAMES:
        assert col in new_df.columns


def test_refresh_market_env_daily_facts_rebuilds_when_existing_csv_missing_provenance_columns(
    tmp_path: Path, monkeypatch
) -> None:
    write_market_env_index_daily_sample(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.daily_facts_runtime import refresh_market_env_daily_facts_for_model
    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )
    assert res["success"] is True

    facts_last = json.loads((tmp_path / "runtime_data" / "market_env_daily_facts_last.json").read_text(encoding="utf-8"))
    csv_path = tmp_path / str(facts_last["files_by_index_symbol"]["000300.SH"]["path"])
    old_df = pd.read_csv(csv_path).drop(
        columns=["market_env_prediction_source", "market_env_probability_distribution_json"]
    )
    old_df.to_csv(csv_path, index=False)

    rebuilt = refresh_market_env_daily_facts_for_model(
        model_version_id=str(res["version_id"]),
        model_path=str(tmp_path / "models" / "registry" / "models" / f"{res['version_id']}.pkl"),
        index_symbols=["000300.SH"],
        as_of_date=None,
        lookback_days=120,
        model_feature_profile=str(MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        model_feature_count=int(len(MARKET_ENV_MODEL_FEATURE_NAMES)),
    )

    assert rebuilt["success"] is True
    rebuilt_files_by_index_symbol = _require_json_dict(rebuilt["files_by_index_symbol"])
    rebuilt_file = _require_json_dict(rebuilt_files_by_index_symbol["000300.SH"])
    assert rebuilt_file["refresh_mode"] == (
        "full_rebuild_missing_provenance_columns"
    )
    new_df = pd.read_csv(csv_path)
    assert "market_env_prediction_source" in new_df.columns
    assert "market_env_probability_distribution_json" in new_df.columns


def test_resolve_active_market_env_model_context_prefers_formal_pointer(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    models_dir = tmp_path / "models" / "registry" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "market_env_active.pkl").write_bytes(b"active")
    (models_dir / "market_env_newer.pkl").write_bytes(b"newer")

    versions = {
        "market_env_active": {
            "version_id": "market_env_active",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg1",
            "created_at": "2026-04-06T10:17:05",
            "training_data_hash": "hash1",
            "performance_metrics": {
                "model_feature_profile": "index_core_v5",
                "feature_names": list(MARKET_ENV_MODEL_FEATURE_NAMES),
                "sample_dates": {"start": "2025-01-01", "end": "2026-04-05"},
            },
            "model_size_mb": 1.0,
            "description": "active",
            "tags": ["market_env", "index_only"],
            "metadata": {},
        },
        "market_env_newer": {
            "version_id": "market_env_newer",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg2",
            "created_at": "2026-04-07T10:17:05",
            "training_data_hash": "hash2",
            "performance_metrics": {
                "model_feature_profile": "index_core_v5",
                "feature_names": list(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            "model_size_mb": 1.0,
            "description": "newer",
            "tags": ["market_env", "index_only"],
            "metadata": {},
        },
    }
    versions_path = tmp_path / "models" / "registry" / "versions.json"
    versions_path.parent.mkdir(parents=True, exist_ok=True)
    versions_path.write_text(json.dumps(versions, ensure_ascii=False, indent=2), encoding="utf-8")

    pointer_path = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    pointer_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "model_version_id": "market_env_active",
                "model_feature_profile": "index_core_v5",
                "model_feature_count": len(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    from zservices.market_env.daily_facts_runtime import resolve_active_market_env_model_context

    ctx = resolve_active_market_env_model_context()

    assert str(ctx.get("model_version_id") or "") == "market_env_active"
    assert str(ctx.get("source") or "") == "formal_pointer"
    assert str(ctx.get("model_training_sample_start_date") or "") == "2025-01-01"
    assert str(ctx.get("model_training_sample_end_date") or "") == "2026-04-05"
    assert str(ctx.get("model_training_sample_dates_source") or "") == (
        "registry.performance_metrics.sample_dates"
    )


def test_resolve_active_market_env_model_context_rejects_registry_latest_when_pointer_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    models_dir = tmp_path / "models" / "registry" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "market_env_latest.pkl").write_bytes(b"latest")

    versions = {
        "market_env_latest": {
            "version_id": "market_env_latest",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg2",
            "created_at": "2026-04-07T10:17:05",
            "training_data_hash": "hash2",
            "performance_metrics": {
                "model_feature_profile": "index_core_v5",
                "feature_names": list(MARKET_ENV_MODEL_FEATURE_NAMES),
            },
            "model_size_mb": 1.0,
            "description": "latest",
            "tags": ["market_env", "index_only"],
            "metadata": {},
        }
    }
    versions_path = tmp_path / "models" / "registry" / "versions.json"
    versions_path.parent.mkdir(parents=True, exist_ok=True)
    versions_path.write_text(json.dumps(versions, ensure_ascii=False, indent=2), encoding="utf-8")

    from zservices.market_env.daily_facts_runtime import resolve_active_market_env_model_context

    ctx = resolve_active_market_env_model_context()

    assert str(ctx.get("status") or "") == "active_model_pointer_unavailable"
    assert str(ctx.get("model_version_id") or "") == ""


def test_resolve_market_env_model_context_for_as_of_selects_latest_pit_fit(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    models_dir = tmp_path / "models" / "registry" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "market_env_old.pkl").write_bytes(b"old")
    (models_dir / "market_env_recent.pkl").write_bytes(b"recent")
    versions = {
        "market_env_old": {
            "version_id": "market_env_old",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg1",
            "created_at": "2026-04-06T10:17:05",
            "training_data_hash": "hash1",
            "performance_metrics": {"sample_dates": {"start": "2025-01-01", "end": "2026-04-05"}},
            "model_size_mb": 1.0,
            "tags": ["market_env"],
            "metadata": {},
        },
        "market_env_recent": {
            "version_id": "market_env_recent",
            "model_type": "KMeansTransformer",
            "config_hash": "cfg2",
            "created_at": "2026-04-07T10:17:05",
            "training_data_hash": "hash2",
            "performance_metrics": {"sample_dates": {"start": "2025-01-01", "end": "2026-04-09"}},
            "model_size_mb": 1.0,
            "tags": ["market_env"],
            "metadata": {},
        },
    }
    registry_dir = tmp_path / "models" / "registry"
    registry_dir.mkdir(parents=True, exist_ok=True)
    (registry_dir / "versions.json").write_text(json.dumps(versions), encoding="utf-8")

    from zservices.market_env.daily_facts_runtime import resolve_market_env_model_context_for_as_of

    ctx = resolve_market_env_model_context_for_as_of("2026-04-09")

    assert str(ctx.get("status") or "") == "ready"
    assert str(ctx.get("model_version_id") or "") == "market_env_recent"
    assert str(ctx.get("source") or "") == "registry_pit_resolver"
    assert str(ctx.get("selection_rule") or "") == "sample_dates.end<=as_of_date"


def test_resolve_market_env_model_context_for_as_of_fails_closed_without_eligible_fit(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    models_dir = tmp_path / "models" / "registry" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "market_env_future.pkl").write_bytes(b"future")
    registry_dir = tmp_path / "models" / "registry"
    (registry_dir / "versions.json").write_text(
        json.dumps(
            {
                "market_env_future": {
                    "version_id": "market_env_future",
                    "model_type": "KMeansTransformer",
                    "config_hash": "cfg",
                    "created_at": "2026-04-07T10:17:05",
                    "training_data_hash": "hash",
                    "performance_metrics": {"sample_dates": {"start": "2025-01-01", "end": "2026-04-10"}},
                    "model_size_mb": 1.0,
                    "tags": ["market_env"],
                    "metadata": {},
                }
            }
        ),
        encoding="utf-8",
    )

    from zservices.market_env.daily_facts_runtime import resolve_market_env_model_context_for_as_of

    ctx = resolve_market_env_model_context_for_as_of("2026-04-09")

    assert str(ctx.get("status") or "") == "market_env_pit_model_unavailable"
    assert str(ctx.get("model_version_id") or "") == ""


def test_ensure_pit_market_env_daily_facts_ready_uses_bound_version_not_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts

    calls: list[dict[str, object]] = []

    def pit_context(as_of_date: str) -> dict[str, object]:
        assert as_of_date == "2026-04-09"
        return {"status": "ready", "model_version_id": "pit-v1", "model_path": "models/pit-v1.pkl"}

    def bound_reader(**kwargs: object) -> tuple[pd.DataFrame, dict[str, object]]:
        calls.append(dict(kwargs))
        return pd.DataFrame({"value": [1.0]}), {"status": "ready", "model_version_id": "pit-v1"}

    monkeypatch.setattr(facts, "resolve_market_env_model_context_for_as_of", pit_context)
    monkeypatch.setattr(facts, "load_bound_market_env_daily_facts_frame", bound_reader)
    monkeypatch.setattr(
        facts,
        "resolve_active_market_env_model_context",
        lambda: (_ for _ in ()).throw(AssertionError("active model must not be read")),
    )

    result = facts.ensure_pit_market_env_daily_facts_ready(
        index_symbols=["000001.SH"], as_of_date="2026-04-09",
    )

    assert result["status"] == "end_covered_start_unchecked"
    assert result["ready"] is False
    assert result["success"] is True
    assert result["source"] == "pit_bound_end_coverage_only"
    assert result["pit_model_version_id"] == "pit-v1"
    assert calls == [{"index_symbol": "000001.SH", "model_version_id": "pit-v1", "required_end_date": "2026-04-09"}]


def test_ensure_pit_market_env_daily_facts_ready_checks_both_bounds_when_start_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts

    trade_dates = install_market_env_test_calendar(tmp_path, monkeypatch, "2026-01-01", "2026-04-09")
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        facts,
        "resolve_market_env_model_context_for_as_of",
        lambda _as_of_date: {"status": "ready", "model_version_id": "pit-v1"},
    )

    def bound_reader(**kwargs: object) -> tuple[pd.DataFrame, dict[str, object]]:
        calls.append(dict(kwargs))
        return pd.DataFrame({"value": 1.0}, index=trade_dates), {"status": "ready", "model_version_id": "pit-v1"}

    monkeypatch.setattr(facts, "load_bound_market_env_daily_facts_frame", bound_reader)

    result = facts.ensure_pit_market_env_daily_facts_ready(
        index_symbols=["000001.SH"],
        as_of_date="2026-04-09",
        required_start_date="2026-01-01",
    )

    assert result["status"] == "ready"
    assert result["ready"] is True
    assert result["source"] == "pit_bound_range"
    assert calls == [
        {
            "index_symbol": "000001.SH",
            "model_version_id": "pit-v1",
            "required_start_date": "2026-01-01",
            "required_end_date": "2026-04-09",
            "validate_trade_date_coverage": False,
        }
    ]


def test_ensure_pit_market_env_daily_facts_is_read_only_when_cache_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts

    monkeypatch.setattr(
        facts, "resolve_market_env_model_context_for_as_of",
        lambda _as_of_date: {"status": "ready", "model_version_id": "pit-v1"},
    )
    monkeypatch.setattr(
        facts, "load_bound_market_env_daily_facts_frame",
        lambda **_kwargs: (pd.DataFrame(), {"status": "bound_data_file_missing"}),
    )
    monkeypatch.setattr(
        facts, "ensure_market_env_daily_facts_ready_for_model_version",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("dry-run must not refresh")),
    )

    result = facts.ensure_pit_market_env_daily_facts_ready(
        index_symbols=["000001.SH"], as_of_date="2026-04-09",
    )

    assert result["status"] == "attention"
    assert result["success"] is False
    assert result["source"] == "pit_bound_cache_not_ready"
