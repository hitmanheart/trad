#!/usr/bin/env python3
"""拒绝条件（其一满足即过，否则拒绝提交）：
A) 本次提交涉及源码目录的 *.py 变更时，同时包含 tests/ 下的 *.py 变更；
B) 或者提交信息包含 [no-test]（临时豁免，只适用于紧急提交；CI 仍会对覆盖率/E2E 卡住）。

脚本输出：
- 清晰列出“哪些源码文件变了、哪些测试没变”
- 给出建议：对应应创建/修改的测试路径
- 告诉你如何本地跑检查命令、如何用豁免标签（不建议）

你可以按需调整 SRC_DIRS / TEST_DIR / IGNORE_PATTERNS。
"""

import pathlib
import re
import subprocess
import sys
from collections.abc import Sequence

# 需要跟踪的源码目录（与你项目结构一致即可）
SRC_DIRS = ("core", "services", "app", "quant")
TEST_DIR = "tests"
IGNORE_PATTERNS = (
    r"\.md$",
    r"\.toml$",
    r"\.yml$",
    r"\.yaml$",
    r"\.json$",
    r"\.lock$",
    r"^docs/",
    r"^data/",
    r"^datasets/",
    r"^migrations/",
    r"^node_modules/",
    r"^\.github/",
    r"^\.venv/",
    r"^venv/",
    r"^ui/",
)


def _run(cmd: Sequence[str]) -> str:
    return subprocess.check_output(cmd, text=True).strip()


def changed_files_cached() -> list[str]:
    out = _run(["git", "diff", "--cached", "--name-only"])
    return [f for f in out.splitlines() if f.strip()]


def last_commit_message() -> str:
    # staged commit message (not yet committed); fallback to last commit
    try:
        _run(["git", "var", "GIT_INDEX_FILE"])  # probe stage; not portable in all cases
    except (subprocess.SubprocessError, OSError):
        pass
    # use prepared message if exists
    path = pathlib.Path(".git/COMMIT_EDITMSG")
    if path.exists():
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError as e:
            print(f"编码错误在文件 {path}: {e}")
            return ""
    return _run(["git", "log", "-1", "--pretty=%B"])


def is_ignored(path: str) -> bool:
    for pat in IGNORE_PATTERNS:
        if re.search(pat, path):
            return True
    return False


def is_src_py(path: str) -> bool:
    if not path.endswith(".py"):
        return False
    if is_ignored(path):
        return False
    return any(path.startswith(d + "/") for d in SRC_DIRS)


def is_test_py(path: str) -> bool:
    return path.startswith(TEST_DIR + "/") and path.endswith(".py")


def suggest_test_path(src_path: str) -> str:
    # core/foo/bar.py -> tests/unit/core/test_bar.py（可按需改造）
    p = pathlib.Path(src_path)
    target = pathlib.Path(TEST_DIR) / "unit" / p.parts[0] / f"test_{p.stem}.py"
    return str(target)


def main() -> None:
    files = changed_files_cached()
    if not files:
        sys.exit(0)

    msg = (last_commit_message() or "").lower()
    allow = "[no-test]" in msg

    changed_src = [f for f in files if is_src_py(f)]
    changed_tests = [f for f in files if is_test_py(f)]

    if not changed_src:
        # 没有源码变化，不强制要求测试（比如只改 CI/文档/配置）
        sys.exit(0)

    if changed_tests or allow:
        # 正常：带了测试，或临时豁免（CI 仍会管）
        sys.exit(0)

    # —— 到这里说明：有源码变更，但没有测试变更，也没有豁免标签 —— #
    print("\n❌ 提交被拒：检测到源码变更，但本次提交未包含任何测试修改。\n")
    print("【本次变更的源码文件】")
    for f in changed_src:
        print(f"  - {f}")

    print("\n【建议新增/修改的测试文件（示例路径，可自定义规则）】")
    for f in changed_src:
        print(f"  - {suggest_test_path(f)}")

    print("\n【如何修复】")
    print(f"  1) 为上述源码文件补充/修改对应测试，并将 {TEST_DIR}/ 下的变更加入本次 commit；")
    print("  2) 本地快速自检：")
    print('     - 语法/风格：docker compose exec app sh -lc "ruff check --select E,F,B,I,UP ."')
    print('     - 类型检查：docker compose exec app sh -lc "mypy --strict ."')
    print("     - 快速单测：docker compose exec app sh -lc \"pytest -q -k 'not e2e' -x\"")
    print("\n【如确为小改动/紧急修复，可临时豁免（不推荐）】")
    print("  - 在 commit message 中加入 [no-test]，本地可绕过该检查；")
    print("  - 但 CI 仍会对覆盖率/分支覆盖/E2E 进行严格校验，PR 可能被阻断。\n")
    sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        # git 命令异常时，给出可读提示，避免“莫名其妙”
        print("pre-commit 脚本内部错误：", e)
        sys.exit(1)
