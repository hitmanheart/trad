"""
文件路径：tests/unit/test_run_light_formal_vs_raw_compare_standard.py
文件名：test_run_light_formal_vs_raw_compare_standard.py
文件职责：保护标准 light formal vs raw compare 包装入口的参数透传、标准目录与归因调用。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from _pytest.capture import CaptureFixture


def _load_module() -> ModuleType:
    path = Path("tools/run_light_formal_vs_raw_compare_standard.py")
    spec = importlib.util.spec_from_file_location("run_light_formal_vs_raw_compare_standard", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _record_compare_call(calls: list[list[str]]):
    def _fake_compare(argv: list[str] | None = None) -> int:
        calls.append(list(argv or []))
        return 0

    return _fake_compare


def test_run_light_formal_vs_raw_compare_standard_builds_standard_sandbox_and_runs_attribution(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    compare_calls: list[list[str]] = []
    attribution_calls: list[tuple[str, str, bool]] = []

    def _fake_compare(argv: list[str] | None = None) -> int:
        compare_calls.append(list(argv or []))
        return 0

    def _fake_attribution(*, compare_last_path: Path, output_path: Path | None = None, write: bool = False):
        attribution_calls.append((compare_last_path.as_posix(), (output_path.as_posix() if output_path else ""), bool(write)))
        return {"status": "ok", "artifact_path": output_path.as_posix() if output_path else ""}

    monkeypatch.setattr(module, "_get_compare_main", lambda: _fake_compare)
    monkeypatch.setattr(module, "_get_attribution_builder", lambda: _fake_attribution)
    monkeypatch.setattr(
        module,
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **kwargs: Path("temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_main/_launcher/current_incumbents_source.json"),
    )
    monkeypatch.setattr(
        module,
        "_scan_local_conflicting_processes",
        lambda proc_root=None: {"status": "ok", "reason": "no_local_conflicting_long_tasks", "conflicting_processes": []},
    )

    code = module.main(
        [
            "--start-date",
            "2024-06-03",
            "--end-date",
            "2026-06-02",
            "--label",
            "two_year_main",
        ]
    )
    captured = capsys.readouterr().out

    assert code == 0
    assert compare_calls
    argv = compare_calls[0]
    assert "--compare-mode" in argv
    assert argv[argv.index("--compare-mode") + 1] == "snapshot_aligned"
    sandbox_root = "temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_two_year_main"
    assert argv[argv.index("--sandbox-root") + 1] == sandbox_root
    assert argv[argv.index("--bootstrap-current-incumbents-source") + 1] == (
        f"{sandbox_root}/_launcher/current_incumbents_source.json"
    )
    assert attribution_calls == [
        (
            f"{sandbox_root}/raw_intent_vs_formal_long_window_compare_last.json",
            f"{sandbox_root}/light_formal_vs_raw_compare_attribution_last.json",
            True,
        )
    ]
    assert "run_light_formal_vs_raw_compare_standard attribution_done" in captured


def test_run_light_formal_vs_raw_compare_standard_can_skip_attribution(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load_module()
    compare_calls: list[list[str]] = []

    monkeypatch.setattr(module, "_get_compare_main", lambda: _record_compare_call(compare_calls))
    monkeypatch.setattr(module, "_get_attribution_builder", lambda: (lambda **_kwargs: pytest.fail("skip-attribution should not call attribution")))
    monkeypatch.setattr(
        module,
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **kwargs: Path("temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_snapshot_aligned_standard/_launcher/current_incumbents_source.json"),
    )
    monkeypatch.setattr(
        module,
        "_scan_local_conflicting_processes",
        lambda proc_root=None: {"status": "ok", "reason": "no_local_conflicting_long_tasks", "conflicting_processes": []},
    )

    code = module.main(
        [
            "--start-date",
            "2024-06-03",
            "--end-date",
            "2026-06-02",
            "--skip-attribution",
        ]
    )

    assert code == 0
    assert compare_calls


def test_run_light_formal_vs_raw_compare_standard_passes_frozen_raw_root(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load_module()
    compare_calls: list[list[str]] = []

    monkeypatch.setattr(module, "_get_compare_main", lambda: _record_compare_call(compare_calls))
    monkeypatch.setattr(module, "_get_attribution_builder", lambda: (lambda **_kwargs: {"status": "ok", "artifact_path": ""}))
    monkeypatch.setattr(
        module,
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **kwargs: Path("temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_snapshot_aligned_standard/_launcher/current_incumbents_source.json"),
    )
    monkeypatch.setattr(
        module,
        "_scan_local_conflicting_processes",
        lambda proc_root=None: {"status": "ok", "reason": "no_local_conflicting_long_tasks", "conflicting_processes": []},
    )

    code = module.main(
        [
            "--start-date",
            "2024-06-03",
            "--end-date",
            "2026-06-02",
            "--frozen-raw-root",
            "temp/frozen_raw/run1",
        ]
    )

    assert code == 0
    assert compare_calls
    argv = compare_calls[0]
    assert argv[argv.index("--frozen-raw-root") + 1] == "temp/frozen_raw/run1"


def test_run_light_formal_vs_raw_compare_standard_passes_explicit_bootstrap_source_without_auto_materialize(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = _load_module()
    compare_calls: list[list[str]] = []
    monkeypatch.chdir(tmp_path)
    explicit_source = tmp_path / "temp" / "manual" / "source.json"
    explicit_source.parent.mkdir(parents=True, exist_ok=True)
    explicit_source.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(module, "_get_compare_main", lambda: _record_compare_call(compare_calls))
    monkeypatch.setattr(module, "_get_attribution_builder", lambda: (lambda **_kwargs: {"status": "ok", "artifact_path": ""}))
    monkeypatch.setattr(
        module,
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **kwargs: pytest.fail("explicit bootstrap source should bypass auto materialize"),
    )
    monkeypatch.setattr(
        module,
        "_scan_local_conflicting_processes",
        lambda proc_root=None: {"status": "ok", "reason": "no_local_conflicting_long_tasks", "conflicting_processes": []},
    )

    code = module.main(
        [
            "--start-date",
            "2024-06-03",
            "--end-date",
            "2026-06-02",
            "--bootstrap-current-incumbents-source",
            explicit_source.as_posix(),
        ]
    )

    assert code == 0
    assert compare_calls
    argv = compare_calls[0]
    assert argv[argv.index("--bootstrap-current-incumbents-source") + 1] == explicit_source.as_posix()


@pytest.mark.parametrize(
    "sandbox_parent",
    [
        "reports/trader_plans",
        "runtime_data/accounting",
        "sandbox/light_formal_vs_raw_compare",
        "temp/../reports/trader_plans",
    ],
)
def test_run_light_formal_vs_raw_compare_standard_rejects_non_temp_sandbox_parent(
    sandbox_parent: str,
    capsys: CaptureFixture[str],
) -> None:
    module = _load_module()

    with pytest.raises(SystemExit) as excinfo:
        module.main(
            [
                "--start-date",
                "2024-06-03",
                "--end-date",
                "2026-06-02",
                "--sandbox-parent",
                sandbox_parent,
            ]
        )

    captured = capsys.readouterr()
    assert excinfo.value.code == 2
    assert "sandbox-parent 只能写到 temp/" in captured.err


def test_scan_local_conflicting_processes_reads_proc_and_ignores_self(tmp_path: Path) -> None:
    module = _load_module()
    proc_root = tmp_path / "proc"
    proc_root.mkdir()
    busy_pid = proc_root / "301"
    busy_pid.mkdir()
    (busy_pid / "cmdline").write_bytes(b"python\x00tools/run_optuna_research_batch.py\x00")
    idle_pid = proc_root / "302"
    idle_pid.mkdir()
    (idle_pid / "cmdline").write_bytes(b"python\x00app.py\x00")

    out = module._scan_local_conflicting_processes(proc_root)

    assert out["status"] == "busy"
    matches = out["conflicting_processes"]
    assert len(matches) == 1
    assert "run_optuna_research_batch.py" in matches[0]


def test_run_light_formal_vs_raw_compare_standard_warns_on_local_conflicts(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    compare_calls: list[list[str]] = []

    monkeypatch.setattr(module, "_get_compare_main", lambda: _record_compare_call(compare_calls))
    monkeypatch.setattr(module, "_get_attribution_builder", lambda: (lambda **_kwargs: {"status": "ok", "artifact_path": ""}))
    monkeypatch.setattr(
        module,
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **kwargs: Path("temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_snapshot_aligned_standard/_launcher/current_incumbents_source.json"),
    )
    monkeypatch.setattr(
        module,
        "_scan_local_conflicting_processes",
        lambda proc_root=None: {
            "status": "busy",
            "reason": "local_conflicting_long_tasks_detected",
            "conflicting_processes": ["python tools/run_optuna_research_batch.py"],
        },
    )

    code = module.main(
        [
            "--start-date",
            "2024-06-03",
            "--end-date",
            "2026-06-02",
        ]
    )
    captured = capsys.readouterr().out

    assert code == 0
    assert compare_calls
    assert "local_conflicts_warning scheduler_iofast_or_local_busy" in captured
    assert "local_conflicts_count 1" in captured


def test_run_light_formal_vs_raw_compare_standard_can_fail_on_local_conflicts(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    compare_calls: list[list[str]] = []

    monkeypatch.setattr(module, "_get_compare_main", lambda: _record_compare_call(compare_calls))
    monkeypatch.setattr(module, "_get_attribution_builder", lambda: (lambda **_kwargs: {"status": "ok", "artifact_path": ""}))
    monkeypatch.setattr(
        module,
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **kwargs: Path("temp/light_formal_vs_raw_compare/2024-06-03_2026-06-02_snapshot_aligned_standard/_launcher/current_incumbents_source.json"),
    )
    monkeypatch.setattr(
        module,
        "_scan_local_conflicting_processes",
        lambda proc_root=None: {
            "status": "busy",
            "reason": "local_conflicting_long_tasks_detected",
            "conflicting_processes": ["python tools/run_optuna_research_batch.py"],
        },
    )

    code = module.main(
        [
            "--start-date",
            "2024-06-03",
            "--end-date",
            "2026-06-02",
            "--fail-on-local-conflicts",
        ]
    )
    captured = capsys.readouterr().out

    assert code == 2
    assert not compare_calls
    assert "local_conflicts_blocked fail_on_local_conflicts" in captured
