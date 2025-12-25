#!/usr/bin/env python3
"""AI智能提交工具
集成AI生成提交信息和安全提交功能的主入口
"""

import argparse
import logging
import sys
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from aicommit.ai_commit_generator import AICommitGenerator  # noqa: E402
from aicommit.commit_analyzer import CommitAnalyzer  # noqa: E402
from aicommit.safe_commit_executor import SafeCommitExecutor  # noqa: E402


class AICommitTool:
    """AI智能提交工具主类"""

    def __init__(self, project_root: str | None = None):
        """初始化工具"""
        self.project_root = Path(project_root) if project_root else Path.cwd()
        self.logger = self._setup_logging()

        # 初始化组件
        self.generator: AICommitGenerator = AICommitGenerator()
        self.executor: SafeCommitExecutor = SafeCommitExecutor(str(self.project_root))
        self.analyzer: CommitAnalyzer = CommitAnalyzer()  # type: ignore

    def _setup_logging(self) -> logging.Logger:
        """设置日志"""
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        )
        return logging.getLogger(__name__)

    def analyze_changes(self, verbose: bool = False) -> bool:
        """分析变更"""
        try:
            print("🔍 分析暂存区变更...")

            analysis = self.analyzer.analyze_staged_changes()

            if analysis.total_files == 0:
                print("❌ 暂存区没有变更")
                return False

            # 生成报告
            report = self.analyzer.generate_summary_report(analysis)
            print(report)

            if verbose:
                print("\n详细信息:")
                print(f"复杂度影响: {analysis.complexity_impact}")
                print(f"风险等级: {analysis.risk_level}")
                if analysis.breaking_changes:
                    print("破坏性变更:")
                    for change in analysis.breaking_changes:
                        print(f"  - {change}")

            return True

        except Exception as e:
            print(f"❌ 分析变更失败: {e}")
            return False

    def generate_message(self) -> str | None:
        """生成提交信息"""
        try:
            print("🤖 AI生成提交信息...")

            message = self.generator.generate_commit_message()

            if message:
                print("✅ 生成的提交信息:")
                print(f"   {message}")
                return message
            print("❌ 未能生成提交信息")
            return None

        except Exception as e:
            print(f"❌ 生成提交信息失败: {e}")
            return None

    def check_safety(self) -> bool:
        """检查安全性"""
        try:
            print("🛡️ 执行安全检查...")

            # 检查前提条件
            prereq = self.executor.check_prerequisites()

            if not prereq["success"]:
                print("❌ 安全检查失败:")
                for error in prereq["errors"]:
                    print(f"   - {error}")
                return False

            if prereq["warnings"]:
                print("⚠️ 安全检查警告:")
                for warning in prereq["warnings"]:
                    print(f"   - {warning}")

            # 验证暂存区内容
            validation = self.executor.validate_staged_content()

            if not validation["success"]:
                print("❌ 暂存区内容验证失败:")
                for issue in validation["encoding_issues"] + validation["content_issues"]:
                    print(f"   - {issue}")
                return False

            print(f"✅ 安全检查通过 (检查了 {validation['files_checked']} 个文件)")
            return True

        except Exception as e:
            print(f"❌ 安全检查失败: {e}")
            return False

    def execute_commit(
        self,
        message: str,
        force: bool = False,
        use_powershell: bool = False,
        use_python_native: bool = True,
    ) -> bool:
        """执行提交"""
        try:
            print("🚀 执行安全提交...")

            if use_powershell:
                # 使用PowerShell脚本
                print("   使用PowerShell脚本模式")
                result = self.executor.execute_with_powershell(message)
            elif use_python_native:
                # 使用Python原生方法（推荐）
                print("   使用Python原生安全模式")
                result = self.executor.execute_with_python_native(message)
            else:
                # 使用传统Python实现
                print("   使用传统Python模式")
                result = self.executor.execute_commit(message, force)

            if result["success"]:
                print("✅ 提交成功!")
                if result.get("commit_hash"):
                    print(f"   提交哈希: {result['commit_hash']}")
                if result.get("steps_completed"):
                    print(f"   完成步骤: {', '.join(result['steps_completed'])}")
                return True
            print("❌ 提交失败:")
            for error in result["errors"]:
                print(f"   - {error}")

            if result["warnings"]:
                print("⚠️ 警告:")
                for warning in result["warnings"]:
                    print(f"   - {warning}")

            return False

        except Exception as e:
            print(f"❌ 执行提交失败: {e}")
            return False

    def auto_commit(
        self,
        force: bool = False,
        use_powershell: bool = False,
        use_python_native: bool = True,
        skip_analysis: bool = False,
        skip_safety: bool = False,
    ) -> bool:
        """自动提交流程"""
        try:
            print("🎯 开始AI智能提交流程...")
            print("=" * 50)

            # 1. 分析变更（可选）
            if not skip_analysis:
                if not self.analyze_changes():
                    return False
                print()

            # 2. 安全检查（可选）
            if not skip_safety:
                if not self.check_safety():
                    if not force:
                        print("💡 提示: 使用 --force 参数可以跳过安全检查")
                        return False
                print()

            # 3. 生成提交信息
            message = self.generate_message()
            if not message:
                return False
            print()

            # 4. 执行提交
            success = self.execute_commit(message, force, use_powershell)

            if success:
                print("\n🎉 AI智能提交完成!")

            return success

        except Exception as e:
            print(f"❌ 自动提交流程失败: {e}")
            return False


def main() -> None:
    """主函数"""
    parser = argparse.ArgumentParser(
        description="AI智能提交工具 - 集成AI生成提交信息和安全提交功能",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  %(prog)s                    # 完整的AI智能提交流程
  %(prog)s --analyze          # 只分析变更
  %(prog)s --generate         # 只生成提交信息
  %(prog)s --check            # 只执行安全检查
  %(prog)s --message "fix: 修复bug"  # 使用指定信息提交
  %(prog)s --force            # 强制提交，跳过安全检查
  %(prog)s --powershell       # 使用PowerShell脚本执行提交
        """,
    )

    # 操作模式
    parser.add_argument("--analyze", action="store_true", help="分析暂存区变更")
    parser.add_argument("--generate", action="store_true", help="生成提交信息")
    parser.add_argument("--check", action="store_true", help="执行安全检查")
    parser.add_argument("--commit", action="store_true", help="执行提交")

    # 提交选项
    parser.add_argument("--message", "-m", help="指定提交信息")
    parser.add_argument("--force", "-f", action="store_true", help="强制提交，跳过安全检查")
    parser.add_argument(
        "--powershell",
        "-ps",
        action="store_true",
        help="使用PowerShell脚本执行提交",
    )

    # 流程控制
    parser.add_argument("--skip-analysis", action="store_true", help="跳过变更分析")
    parser.add_argument("--skip-safety", action="store_true", help="跳过安全检查")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")

    args = parser.parse_args()

    # 初始化工具
    tool = AICommitTool()

    success = True

    try:
        # 根据参数执行相应操作
        if args.analyze:
            success = tool.analyze_changes(args.verbose)

        elif args.generate:
            message = tool.generate_message()
            success = message is not None

        elif args.check:
            success = tool.check_safety()

        elif args.commit:
            if not args.message:
                print("❌ 使用 --commit 时必须指定 --message")
                success = False
            else:
                success = tool.execute_commit(args.message, args.force, args.powershell)

        elif args.message:
            # 使用指定信息提交
            success = tool.execute_commit(args.message, args.force, args.powershell)

        else:
            # 默认执行完整的自动提交流程
            success = tool.auto_commit(
                args.force, args.powershell, args.skip_analysis, args.skip_safety
            )

    except KeyboardInterrupt:
        print("\n⚠️ 用户中断操作")
        success = False

    except Exception as e:
        print(f"❌ 执行失败: {e}")
        success = False

    # 退出
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
