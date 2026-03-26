from tools.rl_formal_batch_runner import (
    _ensure_allow_diagnostic_schedule_flag,
    _normalize_max_parallel_traders,
    _replace_trader_types_arg,
    list_residual_training_processes,
)


def test_normalize_max_parallel_traders_falls_back_for_single_trader() -> None:
    assert _normalize_max_parallel_traders(requested=2, trader_count=1) == 1
    assert _normalize_max_parallel_traders(requested=1, trader_count=4) == 1
    assert _normalize_max_parallel_traders(requested=3, trader_count=2) == 2


def test_replace_trader_types_arg_rewrites_single_target() -> None:
    base = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--trader-types",
        "stable,trend",
    ]

    out = _replace_trader_types_arg(base_command=base, trader="stable")

    assert out[-1] == "stable"
    assert out[:-1] == base[:-1]


def test_ensure_allow_diagnostic_schedule_flag_appends_once() -> None:
    base = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
    ]

    out = _ensure_allow_diagnostic_schedule_flag(base_command=base)
    out2 = _ensure_allow_diagnostic_schedule_flag(base_command=out)

    assert out[-1] == "--allow-diagnostic-schedule"
    assert out2.count("--allow-diagnostic-schedule") == 1


def test_list_residual_training_processes_reads_proc_cmdline(tmp_path) -> None:
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / "1234"
    pid_dir.mkdir(parents=True)
    (pid_dir / "cmdline").write_bytes(
        b"python\x00tools/run_rl_training_from_schedule.py\x00--trader-types\x00stable\x00"
    )
    other_dir = proc_root / "9"
    other_dir.mkdir(parents=True)
    (other_dir / "cmdline").write_bytes(b"python\x00other.py\x00")

    out = list_residual_training_processes(proc_root=proc_root)

    assert out == [
        {
            "pid": 1234,
            "cmdline": "python tools/run_rl_training_from_schedule.py --trader-types stable",
        }
    ]


def test_list_residual_training_processes_can_ignore_current_pid(tmp_path) -> None:
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / "1234"
    pid_dir.mkdir(parents=True)
    (pid_dir / "cmdline").write_bytes(
        b"python\x00tools/run_rl_training_from_schedule.py\x00--trader-types\x00stable\x00"
    )

    out = list_residual_training_processes(proc_root=proc_root, ignore_pids={1234})

    assert out == []
