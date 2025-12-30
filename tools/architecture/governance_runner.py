"""
文件路径：tools/architecture/governance_runner.py
文件名：governance_runner.py
功能：生成“单文件”的架构治理报告（架构报告 + 复杂度报告 + 改进建议），统一落盘到一个目录。

输出约束：
- 单次运行只落盘 1 个 JSON 文件。
- 文件名时间戳精确到“分钟”：YYYYMMDD_HHMM（同分钟重复执行自动追加 _01/_02...）。
- 门禁权威：lint-imports --config pyproject.toml 的 exit code（SSOT）。

说明：
- architecture_report / complexity_analyzer 通过 `--no-write` 仅输出 JSON，供本运行器汇总。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_DEFAULT_SCAN_EXCLUDE_DIRS = {
    ".git",
    ".pytest_cache",
    ".import_linter_cache",
    "__pycache__",
    "data",
    "docker_data",
    "runtime_data",
    "logs",
    "cache",
    "data_cache",
    "results",
    "reports",
    "evaluation_results",
    "hpo_results",
    "test_models",
    "tests",
    "tools",
    "scripts",
    "docs",
    "backups",
    "autogen",
    "news",
    ".benchmarks",
    ".claude",
    ".cursor",
    ".qoder",
    ".trae",
    ".vscode",
    ".stash_patches",
    ".stash_restore_backup",
    "talib",
    "temp",
    "trad_data",
}


def _strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text or "")


def _run_cmd(cmd: list[str], *, cwd: Path, timeout_s: float | None = None) -> dict[str, Any]:
    started = time.time()
    try:
        result = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout_s,
        )
        ended = time.time()
        return {
            "cmd": cmd,
            "exit_code": result.returncode,
            "stdout": result.stdout or "",
            "stderr": result.stderr or "",
            "duration_s": round(ended - started, 3),
        }
    except subprocess.TimeoutExpired as e:
        ended = time.time()
        stderr = str(e.stderr or "")
        if stderr:
            stderr = f"{stderr}\n[timeout] exceeded {timeout_s}s"
        else:
            stderr = f"[timeout] exceeded {timeout_s}s"
        return {
            "cmd": cmd,
            "exit_code": 124,
            "stdout": e.stdout or "",
            "stderr": stderr,
            "duration_s": round(ended - started, 3),
        }


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )


def _allocate_minute_filename(directory: Path, *, prefix: str, minute_stamp: str) -> Path:
    base = directory / f"{prefix}_{minute_stamp}.json"
    if not base.exists():
        return base
    for i in range(1, 100):
        candidate = directory / f"{prefix}_{minute_stamp}_{i:02d}.json"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Too many reports in the same minute: {minute_stamp}")


def _parse_json_payload(step: dict[str, Any]) -> dict[str, Any] | None:
    if step.get("exit_code") not in (0, None):
        return None
    raw = (step.get("stdout") or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _iter_python_files(project_root: Path) -> list[Path]:
    """Iterate python files efficiently while pruning excluded directories.

    NOTE:
    - This is intentionally implemented via `os.walk` rather than `Path.rglob`.
      In large repos, `rglob` can be significantly slower and harder to interrupt safely.
    - Excludes are applied by directory-name match on any path segment.
    """

    python_files: list[Path] = []
    root = project_root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        # Prune excluded directories in-place to prevent descending.
        dirnames[:] = [d for d in dirnames if d not in _DEFAULT_SCAN_EXCLUDE_DIRS]
        for name in filenames:
            if not name.endswith(".py"):
                continue
            python_files.append(Path(dirpath) / name)
    return python_files


def _scan_ssot_env_drift(project_root: Path) -> dict[str, Any]:
    """
    目标：检测“关键运行时配置 env”读取是否发生漂移（口径分叉）。

    规则（与 DESIGN.md 13 配置治理对齐）：
    - Mongo/Redis/路径相关 env，只允许在 SSOT 模块中读取：
      - zinfra.config.mongo_settings
      - zinfra.config.redis_settings
      - zinfra.config.path_settings
    - 其他模块若直接读取这些 env（os.getenv / os.environ.get），视为漂移风险。
    """
    started = time.time()

    allowed_files = {
        (project_root / "zinfra" / "config" / "mongo_settings.py").resolve(),
        (project_root / "zinfra" / "config" / "redis_settings.py").resolve(),
        (project_root / "zinfra" / "config" / "path_settings.py").resolve(),
    }

    env_names: set[str] = set()
    try:
        from zinfra.config.mongo_settings import ENV_MONGO_DB_NAME_NAMES, ENV_MONGO_URI_NAMES
        from zinfra.config.path_settings import ENV_DATA_DIR_NAMES
        from zinfra.config.redis_settings import (
            ENV_REDIS_DB_NAMES,
            ENV_REDIS_HOST_NAMES,
            ENV_REDIS_PORT_NAMES,
        )

        env_names.update(ENV_MONGO_URI_NAMES)
        env_names.update(ENV_MONGO_DB_NAME_NAMES)
        env_names.update(ENV_REDIS_HOST_NAMES)
        env_names.update(ENV_REDIS_PORT_NAMES)
        env_names.update(ENV_REDIS_DB_NAMES)
        env_names.update(ENV_DATA_DIR_NAMES)
    except Exception as e:
        ended = time.time()
        return {
            "ok": False,
            "error": f"failed_to_import_ssot_modules: {e}",
            "violations": [],
            "duration_s": round(ended - started, 3),
        }

    if not env_names:
        ended = time.time()
        return {"ok": True, "violations": [], "duration_s": round(ended - started, 3)}

    getenv_re = re.compile(r"os\.getenv\(\s*['\"](?P<name>[^'\"]+)['\"]")
    environ_get_re = re.compile(r"os\.environ\.get\(\s*['\"](?P<name>[^'\"]+)['\"]")

    violations: list[dict[str, Any]] = []
    for file_path in _iter_python_files(project_root):
        resolved = file_path.resolve()
        if resolved in allowed_files:
            continue

        try:
            text = file_path.read_text(encoding="utf-8")
        except Exception:
            continue

        # Fast path: skip files that clearly cannot contain relevant checks.
        if "os.getenv(" not in text and "os.environ.get(" not in text:
            continue

        for lineno, line in enumerate(text.splitlines(), start=1):
            for rx in (getenv_re, environ_get_re):
                m = rx.search(line)
                if not m:
                    continue
                env_name = m.group("name")
                if env_name not in env_names:
                    continue
                violations.append(
                    {
                        "env_name": env_name,
                        "file": str(file_path.relative_to(project_root)),
                        "line": lineno,
                        "snippet": line.strip(),
                    },
                )

    ended = time.time()
    return {
        "ok": len(violations) == 0,
        "violations": violations[:200],
        "violation_count": len(violations),
        "duration_s": round(ended - started, 3),
        "rule": "no_direct_env_reads_for_ssot_keys_outside_ssot_modules",
        "allowed_files": [
            str(p.relative_to(project_root)) for p in sorted(allowed_files) if p.exists()
        ],
    }


class _TempEnv:
    def __init__(self, name: str, value: str | None):
        self._name = name
        self._value = value
        self._had = False
        self._prev: str | None = None

    def __enter__(self) -> None:
        import os

        self._had = self._name in os.environ
        self._prev = os.environ.get(self._name)
        if self._value is None:
            os.environ.pop(self._name, None)
        else:
            os.environ[self._name] = self._value

    def __exit__(self, exc_type, exc, tb) -> None:
        import os

        if not self._had:
            os.environ.pop(self._name, None)
            return
        if self._prev is None:
            os.environ.pop(self._name, None)
            return
        os.environ[self._name] = self._prev


def _ssot_fail_fast_canary() -> dict[str, Any]:
    """
    目标：验证 DESIGN.md 13 的“env 显式为空串时 fail-fast”没有被回归破坏。

    最小覆盖：每个 SSOT 模块挑 1 个 env 名称，设置为空串，期望抛 ValueError。
    """
    started = time.time()
    ok = True
    checks: list[dict[str, Any]] = []

    try:
        from zinfra.config.mongo_settings import ENV_MONGO_URI_NAMES, mongo_uri_from_env
        from zinfra.config.path_settings import ENV_DATA_DIR_NAMES, data_dir_from_env
        from zinfra.config.redis_settings import ENV_REDIS_HOST_NAMES, redis_host_from_env

        samples = [
            ("mongo_settings", ENV_MONGO_URI_NAMES[0], mongo_uri_from_env),
            ("redis_settings", ENV_REDIS_HOST_NAMES[0], redis_host_from_env),
            ("path_settings", ENV_DATA_DIR_NAMES[0], data_dir_from_env),
        ]
    except Exception as e:
        ended = time.time()
        return {
            "ok": False,
            "error": f"failed_to_import_ssot_modules: {e}",
            "checks": [],
            "duration_s": round(ended - started, 3),
        }

    for module_name, env_name, func in samples:
        with _TempEnv(env_name, "   "):
            try:
                func()
                ok = False
                checks.append(
                    {
                        "module": module_name,
                        "env": env_name,
                        "ok": False,
                        "error": "expected ValueError but got no exception",
                    },
                )
            except ValueError:
                checks.append({"module": module_name, "env": env_name, "ok": True})
            except Exception as e:
                ok = False
                checks.append(
                    {
                        "module": module_name,
                        "env": env_name,
                        "ok": False,
                        "error": f"unexpected_exception: {e}",
                    },
                )

    ended = time.time()
    return {
        "ok": ok,
        "checks": checks,
        "duration_s": round(ended - started, 3),
        "rule": "env_empty_string_must_fail_fast",
    }


def _indicator_canary_checks() -> dict[str, Any]:
    """
    目标：捕获“算错但不崩”的典型回归。

    约束：简单、无外部依赖（不依赖 DB/网络），使用纯 pandas 计算的指标。
    """
    started = time.time()
    ok = True
    checks: list[dict[str, Any]] = []

    try:
        import pandas as pd

        from indicators.momentum import Momentum
        from indicators.roc import ROC
        from indicators.rsi import RSI
        from indicators.wr import WilliamsR
    except Exception as e:
        ended = time.time()
        return {
            "ok": False,
            "error": f"failed_to_import_indicators: {e}",
            "checks": [],
            "duration_s": round(ended - started, 3),
        }

    df_inc = pd.DataFrame({"close": list(range(1, 31))})

    try:
        out = RSI(period=14).calculate(df_inc.copy())
        last = float(out["rsi_14"].iloc[-1])
        passed = 90.0 <= last <= 100.0
        ok = ok and passed
        checks.append({"name": "RSI_14_monotonic_increase", "ok": passed, "last": last})
    except Exception as e:
        ok = False
        checks.append({"name": "RSI_14_monotonic_increase", "ok": False, "error": str(e)})

    try:
        out = Momentum(period=10).calculate(df_inc.copy())
        last = float(out["momentum_10"].iloc[-1])
        passed = abs(last - 10.0) < 1e-9
        ok = ok and passed
        checks.append({"name": "Momentum_10_linear_increase", "ok": passed, "last": last})
    except Exception as e:
        ok = False
        checks.append({"name": "Momentum_10_linear_increase", "ok": False, "error": str(e)})

    try:
        out = ROC(period=12).calculate(df_inc.copy())
        last = float(out["roc"].iloc[-1])
        expected = (30.0 - 18.0) / 18.0 * 100.0
        passed = abs(last - expected) < 1e-6
        ok = ok and passed
        checks.append(
            {"name": "ROC_12_linear_increase", "ok": passed, "last": last, "expected": expected}
        )
    except Exception as e:
        ok = False
        checks.append({"name": "ROC_12_linear_increase", "ok": False, "error": str(e)})

    try:
        df_const = pd.DataFrame({"high": [10.0] * 20, "low": [0.0] * 20, "close": [5.0] * 20})
        out = WilliamsR(period=14).calculate(df_const.copy())
        sample = float(out["wr_14"].iloc[13])
        passed = abs(sample - (-50.0)) < 1e-9
        ok = ok and passed
        checks.append({"name": "WR_14_constant_range", "ok": passed, "sample_index_13": sample})
    except Exception as e:
        ok = False
        checks.append({"name": "WR_14_constant_range", "ok": False, "error": str(e)})

    ended = time.time()
    return {"ok": ok, "checks": checks, "duration_s": round(ended - started, 3)}


def _build_improvement(
    arch_report: dict[str, Any] | None, complexity_report: dict[str, Any] | None
) -> dict[str, Any]:
    improvement: dict[str, Any] = {
        "timestamp": datetime.now().isoformat(),
        "violation_fixes": [],
        "complexity_hotspots": [],
        "action_items": [],
    }

    violations: list[dict[str, Any]] = []
    if arch_report:
        violations = (arch_report.get("import_linter", {}) or {}).get("violations", []) or []

    # 1) 违规修复建议：按 contract 分组
    groups: dict[str, list[dict[str, Any]]] = {}
    for v in violations:
        key = v.get("contract") or "Unknown"
        groups.setdefault(key, []).append(v)

    for contract, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        count = len(items)
        priority = "high" if count >= 10 else "medium" if count >= 3 else "low"
        improvement["violation_fixes"].append(
            {
                "contract": contract,
                "violation_count": count,
                "priority": priority,
                "examples": items[:5],
            },
        )

    # 2) 复杂度热点：优先取 high_complexity 列表
    if complexity_report:
        cc = complexity_report.get("cyclomatic_complexity") or {}
        high_cc = cc.get("high_complexity") or []
        if isinstance(high_cc, list) and high_cc:
            improvement["complexity_hotspots"].append(
                {
                    "type": "cyclomatic_complexity",
                    "count": len(high_cc),
                    "examples": high_cc[:10],
                },
            )

        cog = complexity_report.get("cognitive_complexity") or {}
        high_cog = cog.get("high_cognitive") or []
        if isinstance(high_cog, list) and high_cog:
            improvement["complexity_hotspots"].append(
                {
                    "type": "cognitive_complexity",
                    "count": len(high_cog),
                    "examples": high_cog[:10],
                },
            )

        dup = complexity_report.get("duplicate_code") or {}
        total_dup = dup.get("total_duplicates")
        if isinstance(total_dup, int) and total_dup > 0:
            improvement["complexity_hotspots"].append(
                {
                    "type": "duplicate_code",
                    "count": total_dup,
                    "ratio": dup.get("duplicate_ratio"),
                },
            )

    # 3) 行动项：把 Top 风险变成可验收条目
    if improvement["violation_fixes"]:
        top = improvement["violation_fixes"][0]
        improvement["action_items"].append(
            {
                "id": "fix_top_contract",
                "priority": top.get("priority"),
                "goal": f"修复最主要违规：{top.get('contract')}",
                "acceptance": "lint-imports exit_code == 0",
            },
        )

    if improvement["complexity_hotspots"]:
        improvement["action_items"].append(
            {
                "id": "reduce_complexity_hotspots",
                "priority": "medium",
                "goal": "降低高复杂度热点（优先 Top10）",
                "acceptance": "complexity_report.high_* 数量下降（对照报告）",
            },
        )

    return improvement


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="架构治理单文件报告生成器（SSOT: lint-imports）")
    parser.add_argument("--project-root", default=".", help="项目根目录（默认：.）")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="快速模式：跳过复杂度分析（仍生成改进建议，但复杂度部分为空）",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="输出目录（默认：<project_root>/reports/governance）",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = _parse_args(sys.argv[1:])
    project_root = Path(args.project_root).resolve()

    output_dir = (
        Path(args.output_dir)
        if args.output_dir is not None
        else (project_root / "reports" / "governance")
    )

    minute_stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_file = _allocate_minute_filename(
        output_dir, prefix="governance_report", minute_stamp=minute_stamp
    )

    # 1) SSOT：import-linter
    lint = _run_cmd(["lint-imports", "--config", "pyproject.toml"], cwd=project_root)
    lint_clean = _strip_ansi(lint["stdout"])

    # 2) architecture_report（JSON-only）
    arch_cmd = [
        sys.executable,
        "tools/architecture/architecture_report.py",
        "--no-write",
    ]
    if args.quick:
        arch_cmd.append("--quick")
    arch_step = _run_cmd(arch_cmd, cwd=project_root)
    arch_report = _parse_json_payload(arch_step)

    # 3) complexity_report（JSON-only，可选）
    complexity_step: dict[str, Any] | None = None
    complexity_report: dict[str, Any] | None = None
    if not args.quick:
        complexity_step = _run_cmd(
            [sys.executable, "tools/checks/complexity_analyzer.py", ".", "--no-write"],
            cwd=project_root,
            timeout_s=240,
        )
        complexity_report = _parse_json_payload(complexity_step)

    # 4) SSOT 漂移扫描（静态） + fail-fast canary（运行时）
    ssot_drift = _scan_ssot_env_drift(project_root)
    ssot_fail_fast = _ssot_fail_fast_canary()

    # 5) “算错但不崩”金丝雀（运行时）
    indicator_canary = _indicator_canary_checks()

    lint_exit = int(lint.get("exit_code", 0) or 0)

    report: dict[str, Any] = {
        "timestamp": datetime.now().isoformat(),
        "timestamp_minute": minute_stamp,
        "gate": "KEPT" if lint_exit == 0 else "BROKEN",
        "ssot": {
            "name": "lint-imports",
            "exit_code": lint_exit,
            "stdout_stripped_ansi": lint_clean,
            "stderr": lint.get("stderr", ""),
            "duration_s": lint.get("duration_s"),
        },
        "components": {
            "architecture_report": arch_report,
            "complexity_report": complexity_report,
            "ssot_drift": ssot_drift,
            "ssot_fail_fast_canary": ssot_fail_fast,
            "indicator_canary": indicator_canary,
        },
        "improvement": _build_improvement(arch_report, complexity_report),
        "steps": {
            "lint_imports": {
                "cmd": lint["cmd"],
                "exit_code": lint["exit_code"],
                "duration_s": lint["duration_s"],
            },
            "architecture_report": {
                "cmd": arch_step["cmd"],
                "exit_code": arch_step["exit_code"],
                "duration_s": arch_step["duration_s"],
            },
            "complexity_report": None
            if complexity_step is None
            else {
                "cmd": complexity_step["cmd"],
                "exit_code": complexity_step["exit_code"],
                "duration_s": complexity_step["duration_s"],
            },
            "ssot_drift": {
                "exit_code": 0 if ssot_drift.get("ok") else 1,
                "duration_s": ssot_drift.get("duration_s"),
            },
            "ssot_fail_fast_canary": {
                "exit_code": 0 if ssot_fail_fast.get("ok") else 1,
                "duration_s": ssot_fail_fast.get("duration_s"),
            },
            "indicator_canary": {
                "exit_code": 0 if indicator_canary.get("ok") else 1,
                "duration_s": indicator_canary.get("duration_s"),
            },
        },
        "output": {"dir": str(output_dir), "file": str(out_file)},
    }

    # 额外治理门禁（不改变 exit code；lint-imports 仍是门禁权威）
    improvement_actions = report.get("improvement", {}).get("action_items", [])
    if isinstance(improvement_actions, list):
        if not bool(ssot_drift.get("ok", True)):
            improvement_actions.insert(
                0,
                {
                    "id": "fix_ssot_env_drift",
                    "priority": "high",
                    "goal": "修复运行时配置 SSOT 漂移：禁止在非 SSOT 模块直接读取关键 env",
                    "acceptance": "governance_report.components.ssot_drift.ok == true",
                },
            )
        if not bool(ssot_fail_fast.get("ok", True)):
            improvement_actions.insert(
                0,
                {
                    "id": "restore_ssot_fail_fast",
                    "priority": "high",
                    "goal": "恢复 SSOT fail-fast：env 显式为空串必须抛 ValueError",
                    "acceptance": "governance_report.components.ssot_fail_fast_canary.ok == true",
                },
            )
        if not bool(indicator_canary.get("ok", True)):
            improvement_actions.insert(
                0,
                {
                    "id": "fix_indicator_canary_regression",
                    "priority": "high",
                    "goal": "修复指标计算金丝雀回归（算错但不崩）",
                    "acceptance": "governance_report.components.indicator_canary.ok == true",
                },
            )

    _safe_write_json(out_file, report)

    print(f"[governance] gate={report['gate']} lint_exit={lint_exit}")
    print(f"[governance] report={out_file}")

    sys.exit(lint_exit)


if __name__ == "__main__":
    main()
