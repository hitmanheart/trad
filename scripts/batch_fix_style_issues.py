import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

# 说明：
# 本脚本用于批量修复常见样式问题
# 1) 语法错误：编译文件时遇到的语法解析错误，py_compile会报错，应该修复源文件
# 2) 缩进错误：针对"Expected an indented block"类错误
#    如果if/for/while/try/with等缺少缩进块，应该添加pass
#    备份文件会自动在 backups/auto/<timestamp>/ 中创建备份文件
# 3) Ruff 自动修复：针对可以被 Ruff 规则替代的代码，如 E701，某些 --fix 无法修复
# 注：
# - 使用第一种修复方式：
# - 如果在容器中请使用完整路径，docker compose exec app python scripts/batch_fix_style_issues.py ...
# - 文件举例循环设置 exclude 并尽量使用 pyproject.toml 中的 Ruff exclude 对象

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXCLUDES = [
    "**/*.bak",
    "**/*_bak",
    "**/*.unexpected_indent_bak",
    "**/*.bracket_bak",
    "backups/**",
    "**/__pycache__/**",
    ".venv/**",
    ".ruff_cache/**",
    # "tests/**",  # 临时注释，tests 目录已添加
]
PYTHON_SUFFIXES = (".py",)


def normalize_path(p: Path) -> str:
    # 将路径规范化为统一格式，便于统一符号比较
    return str(p.as_posix())


def should_exclude(path: Path, excludes: list[str]) -> bool:
    try:
        # 使用相对于项目根目录的路径进行匹配
        relative_path = path.relative_to(PROJECT_ROOT)
        norm = normalize_path(relative_path)
    except ValueError:
        # 如果路径不在项目根目录下，使用原始路径
        norm = normalize_path(path)

    for pattern in excludes:
        if fnmatch(norm, pattern):
            return True
    return False


def iter_python_files(base: Path, excludes: list[str]) -> Iterable[Path]:
    for p in base.rglob("*.py"):
        if should_exclude(p, excludes):
            continue
        yield p


def run_ruff_json(path: Path) -> list[dict]:
    """
    调用 ruff 的 JSON 输出。
    返回：list[dict]，每个 dict 为一条错误记录。
    """
    try:
        from subprocess import run

        # --force-exclude 确保循环使用 pyproject.toml 中的 exclude
        cmd_candidates = [
            [
                "ruff",
                "check",
                str(path),
                "--output-format",
                "json",
                "--force-exclude",
            ],
            [
                sys.executable,
                "-m",
                "ruff",
                "check",
                str(path),
                "--output-format",
                "json",
                "--force-exclude",
            ],
        ]
        last_err = ""
        for cmd in cmd_candidates:
            try:
                proc = run(cmd, capture_output=True, check=False, text=True)
            except FileNotFoundError:
                # 如果找不到命令，继续尝试下一个
                last_err = f"command not found: {' '.join(cmd[:2])}"
                continue
            if proc.returncode in (0, 1):
                try:
                    return json.loads(proc.stdout or "[]")
                except json.JSONDecodeError:
                    # 继续尝试下一个方案
                    last_err = f"JSONDecodeError: {proc.stderr.strip()}"
                    continue
            else:
                last_err = proc.stderr.strip() or f"returncode={proc.returncode}"
                # 继续尝试下一个方案
                continue
        print(f"[Ruff] 检测失败，已尝试 CLI 和 python -m，{last_err}")
        return []
    except FileNotFoundError:
        print("[Ruff] 未找到 ruff，请确保已安装并已正确配置")
        return []


def run_ruff_fix(path: Path, rules: list[str], write_changes: bool = False) -> tuple[bool, str]:
    """
    对指定路径文件进行 Ruff 自动修复。
    参数：
        path: 要修复的文件绝对路径
        rules: 要修复的规则代码列表，如 ["E701"]
        write_changes: 是否真正写入修改，如果为假则仅预览
    返回：
        (是否成功, 错误消息)
    """
    try:
        from subprocess import run

        cmd = [
            sys.executable,
            "-m",
            "ruff",
            "check",
            str(path),
            "--select",
            ",".join(rules),
            "--force-exclude",
        ]
        if write_changes:
            cmd.append("--fix")

        proc = run(cmd, capture_output=True, check=False, text=True)
        if proc.returncode not in (0, 1):
            return False, proc.stderr.strip() or f"returncode={proc.returncode}"
        return True, ""
    except Exception as e:
        return False, str(e)


def stats_syntax(files: Iterable[Path]) -> dict[str, list[dict[str, object]] | list[str]]:
    """
    对文件进行语法检查统计。
    返回：{"errors": [ {file, line, type, raw} ... ], "ok": [file, ...]}
    """
    errors: list[dict[str, object]] = []
    oks: list[str] = []

    import py_compile

    for p in files:
        try:
            py_compile.compile(str(p), doraise=True)
            oks.append(str(p))
        except py_compile.PyCompileError as e:
            # e.msg 包含人类可读的错误描述，如：
            # "Sorry: IndentationError: expected an indented block "
            # "after function definition on line 9 "
            # "(main.py, line 10)"
            msg = getattr(e, "msg", "") or ""
            msg_lower = msg.lower()
            # 提取行号，先找"on line N"格式
            line_no = None
            m1 = re.search(r"on line (\d+)", msg_lower)
            if m1:
                line_no = int(m1.group(1))
            else:
                # 再找结尾中的"line N"
                m2 = re.search(r"line (\d+)\)?$", msg_lower)
                if m2:
                    line_no = int(m2.group(1))
            # 类型
            exc_name = getattr(e, "exc_type_name", "") or ""
            if "indentationerror" in exc_name.lower() and "expected an indented block" in msg_lower:
                err_type = "missing_indented_block"
            else:
                err_type = "syntax"
            errors.append(
                {
                    "file": str(p),
                    "line": line_no,
                    "type": err_type,
                    "raw": f"PyCompileError({exc_name}): {msg}",
                }
            )
        except SyntaxError as e:
            msg_lower = (e.msg or "").lower()
            err_type = (
                "missing_indented_block" if "expected an indented block" in msg_lower else "syntax"
            )
            line_no = 0
            if e.lineno is not None:
                line_no = int(e.lineno)
            raw = f"SyntaxError: {e.msg} at {p}:{line_no if line_no != 0 else '?'}"
            errors.append(
                {
                    "file": str(p),
                    "line": line_no if line_no != 0 else None,
                    "type": err_type,
                    "raw": raw,
                }
            )
        except Exception as e:  # 其他类型异常错误
            errors.append(
                {
                    "file": str(p),
                    "line": None,
                    "type": "compile_error",
                    "raw": f"CompileError: {type(e).__name__}: {e} at {p}",
                }
            )
    return {"errors": errors, "ok": oks}  # type: ignore


def stats_ruff(path: Path) -> dict[str, int]:
    """
    统计 Ruff 规则代码计数，如 F821、E999 等。
    返回：{rule_code: count}
    """
    records = run_ruff_json(path)
    counter: Counter[str] = Counter()
    for r in records:
        code = r.get("code")
        if code:
            counter[code] += 1
    return dict(counter)


def save_report(data: dict, name: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = PROJECT_ROOT / "_audit_out" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{name}_{ts}.json"
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def ensure_backup(dst_file: Path, backup_root: Path) -> Path:
    """在backup_root中创建文件的备份路径并创建备份。"""
    backup_path = backup_root / dst_file.relative_to(PROJECT_ROOT)
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    # 只在不存在时才创建备份，避免重复覆盖
    if not backup_path.exists():
        try:
            backup_path.write_bytes(dst_file.read_bytes())
        except Exception as e:
            print(f"[备份失败] {dst_file}: {e}")
    return backup_path


HEADER_KEYWORDS = ("def ", "class ", "if ", "for ", "while ", "try:", "with ")


def is_header_line(line: str) -> bool:
    s = line.strip()
    if not s.endswith(":"):
        return False
    # 判断是否为合法的语句头
    return (
        s.startswith("def ")
        or s.startswith("class ")
        or s.startswith("if ")
        or s.startswith("for ")
        or s.startswith("while ")
        or s.startswith("try:")
        or s.startswith("with ")
    )


def insert_pass_for_missing_block(lines: list[str], lineno: int) -> tuple[bool, list[str]]:
    """
    在指定lineno(1-based)语句头后插入缺失的缩进块 pass。
    返回：(是否修改, 新行列表)
    """
    idx = lineno - 1
    if not (0 <= idx < len(lines)):
        return False, lines

    header = lines[idx]
    if not is_header_line(header):
        # 如果对应行不是语句头，应该在前端已经过滤，但保险起见返回False
        return False, lines

    # 计算缩进，在语句头的原始引导空白基础上+4个空格，正确处理tab
    leading_whitespace = header[: len(header) - len(header.lstrip(" \t"))]
    base_indent_width = len(leading_whitespace.expandtabs(4))
    indent = " " * (base_indent_width + 4)

    # 如果下一行已经存在更深缩进，不添加
    next_idx = idx + 1
    if next_idx < len(lines):
        next_line = lines[next_idx]
        next_line_leading_whitespace = next_line[: len(next_line) - len(next_line.lstrip(" \t"))]
        next_line_indent_width = len(next_line_leading_whitespace.expandtabs(4))

        # 如果下一行不是空行且缩进深度大于当前缩进
        if next_line.strip() and next_line_indent_width > base_indent_width:
            return False, lines

    # 添加pass
    new_lines = lines[: idx + 1] + [f"{indent}pass\n"] + lines[idx + 1 :]
    return True, new_lines


def compile_file(path: Path) -> tuple[bool, str]:
    """编译单个文件，返回(是否成功, 错误消息)。"""
    import py_compile

    try:
        py_compile.compile(str(path), doraise=True)
        return True, ""
    except (py_compile.PyCompileError, SyntaxError, Exception) as e:
        return False, f"{path}: {type(e).__name__}: {e}"


def batch_fix_missing_blocks(
    base: Path, excludes: list[str], write_changes: bool
) -> dict[str, list[str]]:
    """
    针对"缺少缩进块"的语法错误进行自动修复。
    策略：收集py_compile 检测到的错误，并对对应文件添加pass，备份并重新编译验证。
    返回：{"fixed": [files], "skipped": [files], "failed": [files]}。
    """
    files = list(iter_python_files(base, excludes))
    syntax = stats_syntax(files)
    # 收集所有"缺少缩进块"的错误并确保有行号
    problems = []
    for e in syntax["errors"]:
        if isinstance(e, dict):
            if e.get("type") == "missing_indented_block" and e.get("line") is not None:
                problems.append(e)

    result = {"fixed": [], "skipped": [], "failed": []}
    if not problems:
        return result

    backup_root = PROJECT_ROOT / "backups" / "auto" / datetime.now().strftime("%Y%m%d_%H%M%S")

    # 将所有文件的各个错误行收集，便于一次性处理
    problems_by_file: dict[str, list[int]] = defaultdict(list)
    for p in problems:
        problems_by_file[p["file"]].append(int(p["line"]))

    for file_str, lines_list in problems_by_file.items():
        fpath = Path(file_str)
        try:
            raw = fpath.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
        except Exception as e:
            print(f"[读取失败] {fpath}: {e}")
            result["failed"].append(file_str)
            continue

        modified = False
        for ln in sorted(lines_list, reverse=True):
            changed, raw = insert_pass_for_missing_block(raw, ln)
            modified = modified or changed

        if not modified:
            result["skipped"].append(file_str)
            continue

        if write_changes:
            ensure_backup(fpath, backup_root)
            try:
                fpath.write_text("".join(raw), encoding="utf-8")
            except Exception as e:
                print(f"[保存失败] {fpath}: {e}")
                result["failed"].append(file_str)
                continue

            # 重新编译验证
            ok, msg = compile_file(fpath)
            if ok:
                result["fixed"].append(file_str)
            else:
                print(f"[修复后失败] {msg}")
                result["failed"].append(file_str)
        else:
            # 预览模式，不修改
            result["skipped"].append(file_str)

    return result


def batch_fix_ruff(
    base: Path, excludes: list[str], rules: list[str], write_changes: bool
) -> dict[str, list[str]]:
    """
    针对指定的 Ruff 规则进行自动修复。
    策略：备份，然后调用 ruff --fix。
    返回：{"fixed": [files], "skipped": [files], "failed": [files]}。
    """
    result = {"fixed": [], "skipped": [], "failed": []}

    # 收集需要修复的文件
    files = list(iter_python_files(base, excludes))
    if not files:
        return result

    # 创建备份目录
    backup_root = PROJECT_ROOT / "backups" / "auto" / datetime.now().strftime("%Y%m%d_%H%M%S")

    # 对每个文件进行 Ruff 检查和修复
    for fpath in files:
        # 检查文件是否有需要修复的规则
        records = run_ruff_json(fpath)
        has_target_rules = any(r.get("code") in rules for r in records)
        if not has_target_rules:
            result["skipped"].append(str(fpath))
            continue

        if write_changes:
            # 备份文件
            ensure_backup(fpath, backup_root)
            # 进行修复
            ok, msg = run_ruff_fix(fpath, rules, write_changes=True)
            if ok:
                result["fixed"].append(str(fpath))
            else:
                print(f"[修复失败] {fpath}: {msg}")
                result["failed"].append(str(fpath))
        else:
            # 预览模式，不修改
            result["skipped"].append(str(fpath))

    return result


def cmd_stats(args: argparse.Namespace) -> int:
    base = Path(args.path).resolve() if args.path else PROJECT_ROOT
    excludes = DEFAULT_EXCLUDES.copy()

    # 语法检查
    files = list(iter_python_files(base, excludes))
    syntax = stats_syntax(files)
    syn_err_counter = Counter()
    if syntax["errors"]:
        for e in syntax["errors"]:
            if isinstance(e, dict) and "type" in e:
                syn_err_counter[e["type"]] += 1

    # Ruff 检查，强制启用所有规则
    ruff_counts = stats_ruff(base)
    top_rules = sorted(ruff_counts.items(), key=lambda x: x[1], reverse=True)[:20]

    report = {
        "base": str(base),
        "syntax_errors": syntax["errors"],
        "syntax_error_summary": dict(syn_err_counter),
        "ruff_top_rules": top_rules,
        "ruff_rule_counts": ruff_counts,
    }
    out = save_report(report, name="style_stats")

    print("检查完成：")
    print(f"- 扫描路径: {base}")
    print(f"- 语法错误数量: {sum(syn_err_counter.values())}，类型分布: {dict(syn_err_counter)}")
    if top_rules:
        print("- Ruff Top 规则：")
        for code, cnt in top_rules:
            print(f"  {code}: {cnt}")
    print(f"- 报告文件: {out}")
    return 0


def cmd_fix_missing_block(args: argparse.Namespace) -> int:
    base = Path(args.path).resolve() if args.path else PROJECT_ROOT
    excludes = DEFAULT_EXCLUDES.copy()

    result = batch_fix_missing_blocks(base, excludes, write_changes=args.write)

    summary = {k: len(v) for k, v in result.items()}
    out = save_report({"base": str(base), **result, "summary": summary}, name="fix_missing_block")

    print("缺少缩进修复：")
    print(f"- 实际修改: {args.write}")
    print(f"- 统计: {summary}")
    print(f"- 报告文件: {out}")
    return 0


def cmd_fix_ruff(args: argparse.Namespace) -> int:
    base = Path(args.path).resolve() if args.path else PROJECT_ROOT
    excludes = DEFAULT_EXCLUDES.copy()

    result = batch_fix_ruff(base, excludes, args.rules, write_changes=args.write)

    summary = {k: len(v) for k, v in result.items()}
    out = save_report(
        {"base": str(base), "rules": args.rules, **result, "summary": summary}, name="fix_ruff"
    )

    print("Ruff 自动修复：")
    print(f"- 规则: {args.rules}")
    print(f"- 实际修改: {args.write}")
    print(f"- 统计: {summary}")
    print(f"- 报告文件: {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ruff/语法 检查和批量修复工具")
    sub = p.add_subparsers(dest="command")

    st = sub.add_parser("stats", help="检查 Ruff 和语法错误统计")
    st.add_argument("path", nargs="?", default=str(PROJECT_ROOT), help="扫描路径，默认项目根目录")
    st.set_defaults(func=cmd_stats)

    fx = sub.add_parser("fix-missing-block", help="为缺少缩进块的语句自动添加pass，进行修复")
    fx.add_argument("path", nargs="?", default=str(PROJECT_ROOT), help="扫描路径，默认项目根目录")
    fx.add_argument("--write", action="store_true", help="实际写入修改，默认仅预览/检查")
    fx.set_defaults(func=cmd_fix_missing_block)

    fr = sub.add_parser("fix-ruff", help="执行 Ruff 自动修复")
    fr.add_argument("path", nargs="?", default=str(PROJECT_ROOT), help="扫描路径，默认项目根目录")
    fr.add_argument("--rules", nargs="+", required=True, help="要修复的规则代码，如 E701")
    fr.add_argument("--write", action="store_true", help="实际写入修改，默认仅预览/检查")
    fr.set_defaults(func=cmd_fix_ruff)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
