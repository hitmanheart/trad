#!/usr/bin/env python3
"""测试执行脚本

提供统一的测试执行入口,支持不同类型的测试运行.
使用方式:
    python scripts/run_tests.py --type unit
    python scripts/run_tests.py --type integration --verbose
    python scripts/run_tests.py --type regression --coverage
    python scripts/run_tests.py --type performance --output reports/
    python scripts/run_tests.py --type all --parallel
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


class TestRunner:
    """测试执行器"""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.test_dir = project_root / "tests"
        self.reports_dir = project_root / "reports"
        self.docker_compose_file = project_root / "docker-compose.yml"
        self.test_compose_file = project_root / "docker-compose.test.yml"

        # 确保目录存在
        self.reports_dir.mkdir(exist_ok=True)

    def check_docker_environment(self) -> bool:
        """检查Docker环境是否可用"""
        try:
            result = subprocess.run(
                ["docker", "--version"], capture_output=True, text=True, check=True,
            )
            print(f"✅ Docker版本: {result.stdout.strip()}")

            result = subprocess.run(
                ["docker-compose", "--version"], capture_output=True, text=True, check=True,
            )
            print(f"✅ Docker Compose版本: {result.stdout.strip()}")
            return True

        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print(f"❌ Docker环境检查失败: {e}")
            return False

    def setup_test_environment(self) -> bool:
        """设置测试环境"""
        print("⚙️ 设置测试环境...")

        try:
            # 停止现有容器
            subprocess.run(
                ["docker-compose", "-f", str(self.test_compose_file), "down"],
                cwd=self.project_root,
                check=False,  # 允许失败,可能容器不存在
            )

            # 构建测试镜像
            print("🏗️ 构建测试镜像...")
            result = subprocess.run(
                ["docker-compose", "-f", str(self.test_compose_file), "build"],
                cwd=self.project_root,
                check=True,
            )

            # 启动测试环境
            print("🚀 启动测试环境...")
            result = subprocess.run(
                ["docker-compose", "-f", str(self.test_compose_file), "up", "-d"],
                cwd=self.project_root,
                check=True,
            )

            # 等待启动
            print("⏳ 等待启动...")
            time.sleep(10)

            # 检查状态
            result = subprocess.run(
                ["docker-compose", "-f", str(self.test_compose_file), "ps"],
                cwd=self.project_root,
                capture_output=True,
                text=True,
                check=True,
            )
            print("✅ 测试环境启动成功")
            print(result.stdout)

            return True

        except subprocess.CalledProcessError as e:
            print(f"❌ 测试环境设置失败: {e}")
            return False

    def cleanup_test_environment(self):
        """清理测试环境"""
        print("🧹 清理测试环境...")
        try:
            subprocess.run(
                ["docker-compose", "-f", str(self.test_compose_file), "down", "-v"],
                cwd=self.project_root,
                check=False,
            )
            print("✅ 测试环境清理完成")
        except Exception as e:
            print(f"⚠️ 清理测试环境出现警告: {e}")

    def run_unit_tests(
        self, coverage: bool = False, verbose: bool = False, parallel: bool = False,
    ) -> dict[str, Any]:
        """执行单元测试"""
        print("🧪 执行单元测试...")

        cmd = ["docker-compose", "-f", str(self.test_compose_file), "exec", "-T", "app-test"]
        pytest_cmd = ["python", "-m", "pytest", "tests/services/", "tests/utils/"]

        if coverage:
            pytest_cmd.extend(["--cov=trad_data", "--cov=services", "--cov=utils"])
            pytest_cmd.extend(["--cov-report=html:reports/coverage-unit"])
            pytest_cmd.extend(["--cov-report=xml:reports/coverage-unit.xml"])

        if verbose:
            pytest_cmd.append("-v")

        if parallel:
            pytest_cmd.extend(["-n", "auto"])

        # 添加JUnit XML报告
        pytest_cmd.extend(["--junit-xml=reports/unit-tests.xml"])

        # 添加HTML报告
        pytest_cmd.extend(["--html=reports/unit-tests.html", "--self-contained-html"])

        cmd.extend(pytest_cmd)

        start_time = time.time()
        try:
            result = subprocess.run(
                cmd,
                cwd=self.project_root,
                capture_output=True,
                text=True,
                check=False,  # 允许测试失败
            )

            end_time = time.time()
            duration = end_time - start_time

            # 解析测试结果
            success = result.returncode == 0

            # 提取测试统计信息
            stats = self._parse_pytest_output(result.stdout)

            test_result = {
                "type": "unit",
                "success": success,
                "duration": duration,
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "stats": stats,
            }

            if success:
                print(f"✅ 单元测试通过 (耗时: {duration:.2f}秒)")
            else:
                print(f"❌ 单元测试失败 (耗时: {duration:.2f}秒)")

            print(f"📊 测试统计: {stats}")

            return test_result

        except Exception as e:
            print(f"❌ 单元测试执行异常: {e}")
            return {"type": "unit", "success": False, "error": str(e)}

    def run_integration_tests(self, verbose: bool = False) -> dict[str, Any]:
        """执行集成测试"""
        print("🔄 执行集成测试...")

        cmd = ["docker-compose", "-f", str(self.test_compose_file), "exec", "-T", "app-test"]
        pytest_cmd = ["python", "-m", "pytest", "tests/integration/"]

        if verbose:
            pytest_cmd.append("-v")

        # 添加标记,只执行集成测试
        pytest_cmd.extend(["-m", "integration"])

        # 添加报告
        pytest_cmd.extend(["--junit-xml=reports/integration-tests.xml"])
        pytest_cmd.extend(["--html=reports/integration-tests.html", "--self-contained-html"])

        cmd.extend(pytest_cmd)

        start_time = time.time()
        try:
            result = subprocess.run(
                cmd, cwd=self.project_root, capture_output=True, text=True, check=False,
            )

            end_time = time.time()
            duration = end_time - start_time

            success = result.returncode == 0
            stats = self._parse_pytest_output(result.stdout)

            test_result = {
                "type": "integration",
                "success": success,
                "duration": duration,
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "stats": stats,
            }

            if success:
                print(f"✅ 集成测试通过 (耗时: {duration:.2f}秒)")
            else:
                print(f"❌ 集成测试失败 (耗时: {duration:.2f}秒)")

            print(f"📊 测试统计: {stats}")

            return test_result

        except Exception as e:
            print(f"❌ 集成测试执行异常: {e}")
            return {"type": "integration", "success": False, "error": str(e)}

    def run_regression_tests(self, verbose: bool = False) -> dict[str, Any]:
        """执行回归测试"""
        print("🔄 执行回归测试...")

        cmd = ["docker-compose", "-f", str(self.test_compose_file), "exec", "-T", "app-test"]
        pytest_cmd = ["python", "-m", "pytest", "tests/regression/"]

        if verbose:
            pytest_cmd.append("-v")

        # 添加标记,只执行回归测试
        pytest_cmd.extend(["-m", "regression"])

        # 添加报告
        pytest_cmd.extend(["--junit-xml=reports/regression-tests.xml"])
        pytest_cmd.extend(["--html=reports/regression-tests.html", "--self-contained-html"])

        cmd.extend(pytest_cmd)

        start_time = time.time()
        try:
            result = subprocess.run(
                cmd, cwd=self.project_root, capture_output=True, text=True, check=False,
            )

            end_time = time.time()
            duration = end_time - start_time

            success = result.returncode == 0
            stats = self._parse_pytest_output(result.stdout)

            test_result = {
                "type": "regression",
                "success": success,
                "duration": duration,
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "stats": stats,
            }

            if success:
                print(f"✅ 回归测试通过 (耗时: {duration:.2f}秒)")
            else:
                print(f"❌ 回归测试失败 (耗时: {duration:.2f}秒)")

            print(f"📊 测试统计: {stats}")

            return test_result

        except Exception as e:
            print(f"❌ 回归测试执行异常: {e}")
            return {"type": "regression", "success": False, "error": str(e)}

    def run_performance_tests(self, verbose: bool = False) -> dict[str, Any]:
        """执行性能测试"""
        print("⚡ 执行性能测试...")

        cmd = ["docker-compose", "-f", str(self.test_compose_file), "exec", "-T", "app-test"]
        pytest_cmd = ["python", "-m", "pytest", "tests/performance/"]

        if verbose:
            pytest_cmd.append("-v")

        # 添加性能测试标记
        pytest_cmd.extend(["-m", "performance"])

        # 添加基准测试选项
        pytest_cmd.extend(["--benchmark-only", "--benchmark-sort=mean"])
        pytest_cmd.extend(["--benchmark-json=reports/benchmark.json"])

        # 添加报告
        pytest_cmd.extend(["--junit-xml=reports/performance-tests.xml"])
        pytest_cmd.extend(["--html=reports/performance-tests.html", "--self-contained-html"])

        cmd.extend(pytest_cmd)

        start_time = time.time()
        try:
            result = subprocess.run(
                cmd, cwd=self.project_root, capture_output=True, text=True, check=False,
            )

            end_time = time.time()
            duration = end_time - start_time

            success = result.returncode == 0
            stats = self._parse_pytest_output(result.stdout)

            test_result = {
                "type": "performance",
                "success": success,
                "duration": duration,
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "stats": stats,
            }

            if success:
                print(f"✅ 性能测试通过 (耗时: {duration:.2f}秒)")
            else:
                print(f"❌ 性能测试失败 (耗时: {duration:.2f}秒)")

            print(f"📊 测试统计: {stats}")

            return test_result

        except Exception as e:
            print(f"❌ 性能测试执行异常: {e}")
            return {"type": "performance", "success": False, "error": str(e)}

    def _parse_pytest_output(self, output: str) -> dict[str, Any]:
        """解析pytest输出,提取测试统计信息"""
        stats = {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "errors": 0, "warnings": 0}

        lines = output.split("\n")
        for line in lines:
            line = line.strip()

            # 匹配测试结果汇总行
            if "passed" in line and ("failed" in line or "error" in line or "skipped" in line):
                # 解析类似 "5 passed, 2 failed, 1 skipped" 的行
                parts = line.split(",")
                for part in parts:
                    part = part.strip()
                    if "passed" in part:
                        stats["passed"] = int(part.split()[0])
                    elif "failed" in part:
                        stats["failed"] = int(part.split()[0])
                    elif "skipped" in part:
                        stats["skipped"] = int(part.split()[0])
                    elif "error" in part:
                        stats["errors"] = int(part.split()[0])
                break
            if line.startswith("=") and "passed" in line:
                # 解析类似 "===== 5 passed in 2.34s =====" 的行
                parts = line.split()
                for i, part in enumerate(parts):
                    if part == "passed" and i > 0:
                        stats["passed"] = int(parts[i - 1])
                        break

        stats["total"] = stats["passed"] + stats["failed"] + stats["skipped"] + stats["errors"]
        return stats

    def generate_summary_report(
        self, test_results: list[dict[str, Any]], output_file: str | None = None,
    ) -> str:
        """生成测试汇总报告"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 计算总体统计
        total_duration = sum(r.get("duration", 0) for r in test_results)
        total_success = all(r.get("success", False) for r in test_results)

        total_stats = {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "errors": 0}

        for result in test_results:
            stats = result.get("stats", {})
            for key in total_stats:
                total_stats[key] += stats.get(key, 0)

        # 生成报告内容
        report_lines = [
            "# 测试执行汇总报告",
            "",
            f"**执行时间**: {timestamp}",
            f"**总体结果**: {'✅ 通过' if total_success else '❌ 失败'}",
            f"**总耗时**: {total_duration:.2f}秒",
            "",
            "## 测试统计",
            "",
            f"- 总测试数: {total_stats['total']}",
            f"- 通过: {total_stats['passed']}",
            f"- 失败: {total_stats['failed']}",
            f"- 跳过: {total_stats['skipped']}",
            f"- 错误: {total_stats['errors']}",
            "",
            "## 各类测试结果",
            "",
        ]

        for result in test_results:
            test_type = result.get("type", "unknown")
            success = result.get("success", False)
            duration = result.get("duration", 0)
            stats = result.get("stats", {})

            status_icon = "✅" if success else "❌"
            report_lines.extend(
                [
                    f"### {test_type.title()}测试 {status_icon}",
                    "",
                    f"- 状态: {'通过' if success else '失败'}",
                    f"- 耗时: {duration:.2f}秒",
                    f"- 测试数量: {stats.get('total', 0)}",
                    f"- 通过: {stats.get('passed', 0)}",
                    f"- 失败: {stats.get('failed', 0)}",
                    "",
                ],
            )

        # 添加失败详情
        failed_results = [r for r in test_results if not r.get("success", True)]
        if failed_results:
            report_lines.extend(["## 失败详情", ""])

            for result in failed_results:
                test_type = result.get("type", "unknown")
                stderr = result.get("stderr", "")

                report_lines.extend(
                    [
                        f"### {test_type.title()}测试失败",
                        "",
                        "```",
                        stderr[:1000] + ("..." if len(stderr) > 1000 else ""),
                        "```",
                        "",
                    ],
                )

        report_content = "\n".join(report_lines)

        # 保存文件
        if output_file:
            report_path = Path(output_file)
        else:
            report_path = (
                self.reports_dir / f"test-summary-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"
            )

        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_content, encoding="utf-8")

        print(f"📄 测试报告已生成: {report_path}")
        return str(report_path)

    def save_test_results(self, test_results: list[dict[str, Any]]):
        """保存测试结果到JSON文件"""
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        results_file = self.reports_dir / f"test-results-{timestamp}.json"

        with open(results_file, "w", encoding="utf-8") as f:
            json.dump(
                {"timestamp": datetime.now().isoformat(), "results": test_results},
                f,
                indent=2,
                ensure_ascii=False,
            )

        print(f"💾 测试结果已保存: {results_file}")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="测试执行脚本")
    parser.add_argument(
        "--type",
        choices=["unit", "integration", "regression", "performance", "all"],
        default="unit",
        help="测试类型",
    )
    parser.add_argument("--coverage", action="store_true", help="生成覆盖率报告")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")
    parser.add_argument("--parallel", "-p", action="store_true", help="并行执行")
    parser.add_argument("--output", "-o", help="输出目录")
    parser.add_argument("--no-cleanup", action="store_true", help="不清理测试环境")
    parser.add_argument("--skip-setup", action="store_true", help="跳过环境设置")

    args = parser.parse_args()

    # 初始化测试执行器
    runner = TestRunner(project_root)

    print("🚀 启动测试执行器")
    print(f"📁 项目根目录: {project_root}")
    print(f"🧪 测试类型: {args.type}")
    print(f"📊 生成覆盖率: {args.coverage}")
    print(f"📖 详细输出: {args.verbose}")
    print(f"⚡ 并行执行: {args.parallel}")
    print()

    # 检查Docker环境
    if not runner.check_docker_environment():
        print("❌ Docker环境不可用,请检查Docker是否正确安装并启动")
        sys.exit(1)

    # 设置测试环境
    if not args.skip_setup:
        if not runner.setup_test_environment():
            print("❌ 测试环境设置失败")
            sys.exit(1)

    test_results = []

    try:
        # 执行测试
        if args.type == "unit" or args.type == "all":
            result = runner.run_unit_tests(
                coverage=args.coverage, verbose=args.verbose, parallel=args.parallel,
            )
            test_results.append(result)

        if args.type == "integration" or args.type == "all":
            result = runner.run_integration_tests(verbose=args.verbose)
            test_results.append(result)

        if args.type == "regression" or args.type == "all":
            result = runner.run_regression_tests(verbose=args.verbose)
            test_results.append(result)

        if args.type == "performance" or args.type == "all":
            result = runner.run_performance_tests(verbose=args.verbose)
            test_results.append(result)

        # 生成报告
        if test_results:
            output_file = None
            if args.output:
                output_file = (
                    Path(args.output)
                    / f"test-summary-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"
                )

            runner.generate_summary_report(test_results, str(output_file) if output_file else None)
            runner.save_test_results(test_results)

        # 检查总体结果
        overall_success = all(r.get("success", False) for r in test_results)

        if overall_success:
            print("\n✅ 所有测试通过.")
            exit_code = 0
        else:
            print("\n❌ 测试失败.")
            exit_code = 1

    except KeyboardInterrupt:
        print("\n⚠️ 测试被用户中断.")
        exit_code = 130

    except Exception as e:
        print(f"\n💥 测试执行异常: {e}")
        exit_code = 1

    finally:
        # 清理测试环境
        if not args.no_cleanup:
            runner.cleanup_test_environment()

    print(f"\n🏁 测试执行完成,退出码: {exit_code}")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
