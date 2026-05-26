"""
文件路径：aicommit/cli.py
文件名：cli.py
主要功能/职责：AI 提交工具的命令行入口（分析变更 / 生成提交信息 / 安全提交）。

说明：
- 这是对历史 CLI 入口的 canonical 收敛替代（原 scripts 入口已清零删除）；
- 通过 `python -m aicommit ...` 作为统一入口，避免出现第二入口与脚本漂移。
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from pathlib import Path

from aicommit.ai_commit_generator import AICommitGenerator
from aicommit.commit_analyzer import CommitAnalyzer
from aicommit.safe_commit_executor import SafeCommitExecutor

CLI_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    subprocess.SubprocessError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class AICommitTool:
    """AI 智能提交工具（CLI 逻辑封装）。"""

    def __init__(self, project_root: str | None = None) -> None:
        self.project_root = Path(project_root) if project_root else Path.cwd()
        self.logger = self._setup_logging()

        self.generator = AICommitGenerator()
        self.executor = SafeCommitExecutor(str(self.project_root))
        self.analyzer = CommitAnalyzer()

    def _setup_logging(self) -> logging.Logger:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        )
        return logging.getLogger(__name__)

    def analyze_changes(self, verbose: bool = False) -> bool:
        try:
            print("[aicommit] analyzing staged changes ...")
            analysis = self.analyzer.analyze_staged_changes()

            if analysis.total_files == 0:
                print("[aicommit] no staged changes")
                return False

            report = self.analyzer.generate_summary_report(analysis)
            print(report)

            if verbose:
                print("\n[aicommit] verbose:")
                print(f"- complexity_impact: {analysis.complexity_impact}")
                print(f"- risk_level: {analysis.risk_level}")
                if analysis.breaking_changes:
                    print("- breaking_changes:")
                    for change in analysis.breaking_changes:
                        print(f"  - {change}")

            return True
        except CLI_RECOVERABLE_EXCEPTIONS as e:  # pragma: no cover - CLI 兜底
            print(f"[aicommit] analyze failed: {e}")
            return False

    def generate_message(self) -> str | None:
        try:
            print("[aicommit] generating commit message ...")
            message = self.generator.generate_commit_message()
            if message:
                print("[aicommit] generated:")
                print(f"{message}")
                return message
            print("[aicommit] no message generated")
            return None
        except CLI_RECOVERABLE_EXCEPTIONS as e:  # pragma: no cover - CLI 兜底
            print(f"[aicommit] generate failed: {e}")
            return None

    def check_safety(self) -> bool:
        try:
            print("[aicommit] safety check ...")
            prereq = self.executor.check_prerequisites()
            if not prereq["success"]:
                print("[aicommit] safety check failed:")
                for error in prereq["errors"]:
                    print(f"- {error}")
                return False

            if prereq["warnings"]:
                print("[aicommit] warnings:")
                for warning in prereq["warnings"]:
                    print(f"- {warning}")

            validation = self.executor.validate_staged_content()
            if not validation["success"]:
                print("[aicommit] staged validation failed:")
                for issue in validation["encoding_issues"] + validation["content_issues"]:
                    print(f"- {issue}")
                return False

            print(f"[aicommit] OK (files_checked={validation['files_checked']})")
            return True
        except CLI_RECOVERABLE_EXCEPTIONS as e:  # pragma: no cover - CLI 兜底
            print(f"[aicommit] safety check failed: {e}")
            return False

    def execute_commit(
        self,
        message: str,
        *,
        force: bool = False,
        use_powershell: bool = False,
        use_python_native: bool = True,
    ) -> bool:
        try:
            print("[aicommit] executing safe commit ...")
            if use_powershell:
                result = self.executor.execute_with_powershell(message)
            elif use_python_native:
                result = self.executor.execute_with_python_native(message)
            else:
                result = self.executor.execute_commit(message, force)

            if result["success"]:
                print("[aicommit] commit succeeded")
                if result.get("commit_hash"):
                    print(f"- commit_hash: {result['commit_hash']}")
                if result.get("steps_completed"):
                    print(f"- steps_completed: {', '.join(result['steps_completed'])}")
                return True

            print("[aicommit] commit failed:")
            for error in result["errors"]:
                print(f"- {error}")
            if result["warnings"]:
                print("[aicommit] warnings:")
                for warning in result["warnings"]:
                    print(f"- {warning}")
            return False
        except CLI_RECOVERABLE_EXCEPTIONS as e:  # pragma: no cover - CLI 兜底
            print(f"[aicommit] commit failed: {e}")
            return False

    def auto_commit(
        self,
        *,
        force: bool = False,
        use_powershell: bool = False,
        use_python_native: bool = True,
        skip_analysis: bool = False,
        skip_safety: bool = False,
    ) -> bool:
        try:
            print("[aicommit] auto-commit flow start")

            if not skip_analysis:
                if not self.analyze_changes():
                    return False
                print()

            if not skip_safety:
                if not self.check_safety():
                    if not force:
                        print("[aicommit] tip: use --force to bypass safety check")
                        return False
                print()

            message = self.generate_message()
            if not message:
                return False
            print()

            success = self.execute_commit(
                message,
                force=force,
                use_powershell=use_powershell,
                use_python_native=use_python_native,
            )
            if success:
                print("[aicommit] auto-commit done")
            return success
        except CLI_RECOVERABLE_EXCEPTIONS as e:  # pragma: no cover - CLI 兜底
            print(f"[aicommit] auto-commit failed: {e}")
            return False


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="AI commit tool (generate message + safe commit)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--analyze", action="store_true", help="Analyze staged changes")
    parser.add_argument("--generate", action="store_true", help="Generate commit message")
    parser.add_argument("--check", action="store_true", help="Run safety checks")
    parser.add_argument("--commit", action="store_true", help="Execute commit")

    parser.add_argument("--message", "-m", help="Commit message to use")
    parser.add_argument("--force", "-f", action="store_true", help="Force/bypass safety check")
    parser.add_argument("--powershell", "-ps", action="store_true", help="Use PowerShell commit path")

    parser.add_argument("--skip-analysis", action="store_true", help="Skip analysis in auto flow")
    parser.add_argument("--skip-safety", action="store_true", help="Skip safety check in auto flow")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose analysis output")

    args = parser.parse_args(argv)
    tool = AICommitTool()

    try:
        if args.analyze:
            ok = tool.analyze_changes(args.verbose)
        elif args.generate:
            ok = tool.generate_message() is not None
        elif args.check:
            ok = tool.check_safety()
        elif args.commit:
            if not args.message:
                print("[aicommit] --commit requires --message")
                ok = False
            else:
                ok = tool.execute_commit(args.message, force=args.force, use_powershell=args.powershell)
        elif args.message:
            ok = tool.execute_commit(args.message, force=args.force, use_powershell=args.powershell)
        else:
            ok = tool.auto_commit(
                force=args.force,
                use_powershell=args.powershell,
                skip_analysis=args.skip_analysis,
                skip_safety=args.skip_safety,
            )
    except KeyboardInterrupt:
        print("[aicommit] interrupted")
        ok = False

    sys.exit(0 if ok else 1)


__all__ = ["AICommitTool", "main"]
