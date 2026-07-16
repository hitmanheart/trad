"""
文件路径：tools/checks/run_test_profile.py
文件名：run_test_profile.py
文件职责：提供分层 pytest 入口，区分快速反馈、服务重测和全量收集验证。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TestProfile:
    name: str
    description: str
    paths: tuple[str, ...]
    extra_args: tuple[str, ...] = ()


PROFILES: dict[str, TestProfile] = {
    "smoke": TestProfile(
        name="smoke",
        description="快速冒烟：覆盖主链边界、调度和近期训练拆分保护。",
        paths=(
            "tests/test_rl_mainline_boundary_guard.py",
            "tests/unit/test_scheduler_lgbm_weekly_training.py",
            "tests/unit/zservices/jobs/test_scheduler_execution_lane_guard.py",
        ),
    ),
    "next-day-plan": TestProfile(
        name="next-day-plan",
        description="核心次日计划链：数据就绪、计划契约、T+1 开盘回测、费用/滑点执行诊断。",
        paths=(
            "tests/unit/zservices/jobs/test_scheduler_startup_plan_gap_reconcile.py",
            "tests/unit/zservices/trading/test_trading_plan_artifact_contracts.py",
            "tests/zservices/trading/test_trading_plan_offline_evaluation_service.py",
            "tests/backtest/test_real_daily_backtest_engine.py",
            "tests/unit/zcore/execution/test_paper_trading_venue_rules.py",
            "tests/unit/zservices/test_offline_eval_execution_diagnostics_orders.py",
        ),
    ),
    "unit-fast": TestProfile(
        name="unit-fast",
        description="中等单测：跳过当前收集最重的 unit 子树，覆盖面大于 unit-core。",
        paths=("tests/unit",),
        extra_args=(
            "--ignore=tests/unit/zservices",
            "--ignore=tests/unit/zui",
            "--ignore=tests/unit/strategies",
            "--ignore=tests/unit/share",
        ),
    ),
    "unit-core": TestProfile(
        name="unit-core",
        description="核心中小单测：覆盖 backtest/trad_data/zinfra/zcore/tools/zapi，适合日常前置反馈。",
        paths=(
            "tests/unit/backtest",
            "tests/unit/trad_data",
            "tests/unit/zinfra",
            "tests/unit/zcore",
            "tests/unit/tools",
            "tests/unit/zapi",
        ),
    ),
    "service-heavy": TestProfile(
        name="service-heavy",
        description="服务重测：覆盖 zservices 相关重测试集合。",
        paths=("tests/unit/zservices", "tests/zservices"),
    ),
    "full-collect": TestProfile(
        name="full-collect",
        description="全量收集验证：只验证 pytest 能完整收集，不执行测试。",
        paths=("tests",),
        extra_args=("--collect-only",),
    ),
    "all-no-cov": TestProfile(
        name="all-no-cov",
        description="全量无 coverage 执行：比正式 pytest -q 更快，但不能冒充正式质量门禁。",
        paths=("tests",),
    ),
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _build_pytest_command(
    profile: TestProfile,
    *,
    with_coverage: bool,
    passthrough_args: list[str],
) -> list[str]:
    cmd = [sys.executable, "-m", "pytest"]
    if not with_coverage:
        cmd.extend(
            [
                "-o",
                "addopts=",
                "-q",
                "-ra",
                "--import-mode=importlib",
                "--disable-warnings",
                "--no-cov",
            ]
        )
    cmd.extend(profile.extra_args)
    cmd.extend(profile.paths)
    cmd.extend(passthrough_args)
    return cmd


def _print_profiles() -> None:
    for name in sorted(PROFILES):
        profile = PROFILES[name]
        paths = " ".join(profile.paths)
        extra = " ".join(profile.extra_args)
        suffix = f" [{extra}]" if extra else ""
        print(f"{name}: {profile.description} -> {paths}{suffix}")


def _run_command(cmd: list[str], *, cwd: Path, summarize_output: bool) -> int:
    if not summarize_output:
        return int(subprocess.run(cmd, cwd=cwd, check=False).returncode)

    result = subprocess.run(
        cmd,
        cwd=cwd,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    output = result.stdout or ""
    lines = [line for line in output.splitlines() if line.strip()]
    for line in lines[-25:]:
        print(line)
    return int(result.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run layered pytest profiles.")
    parser.add_argument(
        "profile",
        nargs="?",
        choices=sorted(PROFILES),
        help="Test profile to run.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available profiles and exit.",
    )
    parser.add_argument(
        "--with-coverage",
        action="store_true",
        help="Keep pytest.ini addopts, including coverage. Default disables coverage for speed.",
    )
    parser.add_argument(
        "--print-only",
        action="store_true",
        help="Print the resolved pytest command without running it.",
    )
    args, passthrough_args = parser.parse_known_args()

    if args.list:
        _print_profiles()
        return 0

    if not args.profile:
        parser.error("profile is required unless --list is used")

    if passthrough_args and passthrough_args[0] == "--":
        passthrough_args = passthrough_args[1:]

    profile = PROFILES[args.profile]
    cmd = _build_pytest_command(
        profile,
        with_coverage=bool(args.with_coverage),
        passthrough_args=passthrough_args,
    )
    print("profile:", profile.name)
    print("description:", profile.description)
    print("command:", " ".join(cmd))

    if args.print_only:
        return 0

    started = time.perf_counter()
    returncode = _run_command(
        cmd,
        cwd=_repo_root(),
        summarize_output=profile.name == "full-collect",
    )
    elapsed = time.perf_counter() - started
    print(f"elapsed_seconds: {elapsed:.2f}")
    return returncode


if __name__ == "__main__":
    raise SystemExit(main())
