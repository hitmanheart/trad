#!/usr/bin/env python3
"""Catalog构建刷新动态系统测试套件

运行所有相关的测试:
- 单元测试:核心组件功能测试
- 集成测试:组件间协作测试
- E2E测试:完整用户流程测试

使用方法:
    python run_catalog_tests.py [--type unit|integration|e2e|all] [--verbose] [--coverage]
"""

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import TypedDict

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))


class TestGroupResult(TypedDict):
    passed: int
    failed: int
    errors: list[str]


class CatalogTestRunner:
    """Catalog测试运行器"""

    def __init__(self) -> None:
        self.project_root = Path(__file__).parent
        self.test_results: dict[str, TestGroupResult] = {
            "unit": {"passed": 0, "failed": 0, "errors": []},
            "integration": {"passed": 0, "failed": 0, "errors": []},
            "e2e": {"passed": 0, "failed": 0, "errors": []},
        }

    def run_unit_tests(self, verbose: bool = False, coverage: bool = False) -> bool:
        """运行单元测试"""
        print("\n" + "=" * 60)
        print("[test] 运行单元测试")
        print("=" * 60)

        unit_tests = [
            "tests/test_catalog_service.py",
            "tests/config/test_path_manager_unified.py",
            "tests/services/test_gap_analysis_service.py",
            "tests/core/data/test_catalog_refresh_service.py",
            "tests/core/services/test_background_service_manager.py",
        ]

        return self._run_test_group("unit", unit_tests, verbose, coverage)

    def run_integration_tests(self, verbose: bool = False, coverage: bool = False) -> bool:
        """运行集成测试"""
        print("\n" + "=" * 60)
        print("[link] 运行集成测试")
        print("=" * 60)

        integration_tests = [
            "tests/integration/test_catalog_refresh_service_integration.py",
            "tests/integration/test_catalog_ui_integration.py",
        ]

        return self._run_test_group("integration", integration_tests, verbose, coverage)

    def run_e2e_tests(self, verbose: bool = False, coverage: bool = False) -> bool:
        """运行E2E测试"""
        print("\n" + "=" * 60)
        print("[target] 运行端到端测试")
        print("=" * 60)

        e2e_tests = [
            "tests/e2e/test_catalog_refresh_e2e.py",
            "tests/e2e/test_ui_catalog_integration_e2e.py",
            "tests/e2e/test_stock_pool_e2e.py",
        ]

        return self._run_test_group("e2e", e2e_tests, verbose, coverage)

    def _run_test_group(
        self,
        group_name: str,
        test_files: list[str],
        verbose: bool = False,
        coverage: bool = False,
    ) -> bool:
        """运行测试组"""
        success = True

        for test_file in test_files:
            test_path = self.project_root / test_file

            if not test_path.exists():
                print(f"[warn]️ 测试文件不存在: {test_file}")
                self.test_results[group_name]["failed"] += 1
                self.test_results[group_name]["errors"].append(f"文件不存在: {test_file}")
                continue

            print(f"\n[inspect] 运行测试: {test_file}")

            # 构建pytest命令
            cmd = ["python", "-m", "pytest"]

            if verbose:
                cmd.append("-v")

            if coverage:
                cmd.extend(["--cov=core", "--cov=services", "--cov=ui"])

            cmd.append(str(test_path))

            try:
                # 运行测试
                result = subprocess.run(
                    cmd,
                    check=False,
                    cwd=self.project_root,
                    capture_output=True,
                    text=True,
                    timeout=300,  # 5分钟超时
                )

                if result.returncode == 0:
                    print(f"[ok] {test_file} - 通过")
                    self.test_results[group_name]["passed"] += 1
                else:
                    print(f"[fail] {test_file} - 失败")
                    print(f"错误输出: {result.stderr}")
                    self.test_results[group_name]["failed"] += 1
                    self.test_results[group_name]["errors"].append(f"{test_file}: {result.stderr}")
                    success = False

                if verbose and result.stdout:
                    print(f"详细输出: {result.stdout}")

            except subprocess.TimeoutExpired:
                print(f"⏰ {test_file} - 超时")
                self.test_results[group_name]["failed"] += 1
                self.test_results[group_name]["errors"].append(f"{test_file}: 测试超时")
                success = False

            except (OSError, ValueError, subprocess.SubprocessError) as e:
                print(f"[crash] {test_file} - 异常: {e}")
                self.test_results[group_name]["failed"] += 1
                self.test_results[group_name]["errors"].append(f"{test_file}: {e!s}")
                success = False

        return success

    def run_docker_tests(
        self,
        test_type: str = "all",
        verbose: bool = False,
        coverage: bool = False,
    ) -> bool:
        """在Docker容器中运行测试"""
        print("\n" + "=" * 60)
        print("[docker] 在Docker容器中运行测试")
        print("=" * 60)

        # 构建Docker命令
        docker_cmd = [
            "docker",
            "compose",
            "exec",
            "app",
            "python",
            "/app/run_catalog_tests.py",
            "--type",
            test_type,
        ]

        if verbose:
            docker_cmd.append("--verbose")

        if coverage:
            docker_cmd.append("--coverage")

        try:
            result = subprocess.run(
                docker_cmd,
                check=False,
                cwd=self.project_root,
                timeout=600,  # 10分钟超时
            )

            return result.returncode == 0

        except subprocess.TimeoutExpired:
            print("⏰ Docker测试超时")
            return False

        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print(f"[crash] Docker测试异常: {e}")
            return False

    def generate_test_report(self) -> bool:
        """生成测试报告"""
        print("\n" + "=" * 60)
        print("[stats] 测试报告")
        print("=" * 60)

        total_passed = sum(result["passed"] for result in self.test_results.values())
        total_failed = sum(result["failed"] for result in self.test_results.values())
        total_tests = total_passed + total_failed

        print("\n[trend] 总体统计:")
        print(f"  总测试数: {total_tests}")
        print(f"  通过: {total_passed}")
        print(f"  失败: {total_failed}")
        print(
            f"  成功率: {(total_passed / total_tests * 100):.1f}%"
            if total_tests > 0
            else "  成功率: N/A",
        )

        for test_type, results in self.test_results.items():
            if results["passed"] + results["failed"] > 0:
                print(f"\n[summary] {test_type.upper()}测试:")
                print(f"  通过: {results['passed']}")
                print(f"  失败: {results['failed']}")

                if results["errors"]:
                    print("  错误详情:")
                    for error in results["errors"]:
                        print(f"    - {error}")

        # 生成测试报告文件
        report_file = self.project_root / "test_report.md"
        self._write_test_report_file(report_file, total_passed, total_failed, total_tests)

        return total_failed == 0

    def _write_test_report_file(
        self,
        report_file: Path,
        total_passed: int,
        total_failed: int,
        total_tests: int,
    ) -> None:
        """写入测试报告文件"""
        with open(report_file, "w", encoding="utf-8") as f:
            f.write("# Catalog构建刷新动态系统测试报告\n\n")
            f.write(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")

            f.write("## 总体统计\n\n")
            f.write(f"- 总测试数: {total_tests}\n")
            f.write(f"- 通过: {total_passed}\n")
            f.write(f"- 失败: {total_failed}\n")
            f.write(
                f"- 成功率: {(total_passed / total_tests * 100):.1f}%\n\n"
                if total_tests > 0
                else "- 成功率: N/A\n\n",
            )

            for test_type, results in self.test_results.items():
                if results["passed"] + results["failed"] > 0:
                    f.write(f"## {test_type.upper()}测试\n\n")
                    f.write(f"- 通过: {results['passed']}\n")
                    f.write(f"- 失败: {results['failed']}\n")

                    if results["errors"]:
                        f.write("\n### 错误详情\n\n")
                        f.writelines(f"- {error}\n" for error in results["errors"])

                    f.write("\n")

        print(f"\n[file] 测试报告已保存到: {report_file}")


def main() -> None:
    """主函数"""
    parser = argparse.ArgumentParser(description="Catalog构建刷新动态系统测试套件")
    parser.add_argument(
        "--type",
        choices=["unit", "integration", "e2e", "all"],
        default="all",
        help="测试类型 (默认: all)",
    )
    parser.add_argument("--verbose", action="store_true", help="详细输出")
    parser.add_argument("--coverage", action="store_true", help="生成覆盖率报告")
    parser.add_argument("--docker", action="store_true", help="在Docker容器中运行")

    args = parser.parse_args()

    runner = CatalogTestRunner()

    print("[launch] Catalog构建刷新动态系统测试套件")
    print(f"测试类型: {args.type}")
    print(f"详细输出: {args.verbose}")
    print(f"覆盖率报告: {args.coverage}")
    print(f"Docker模式: {args.docker}")

    if args.docker:
        # Docker模式
        success = runner.run_docker_tests(args.type, args.verbose, args.coverage)
    else:
        # 本地模式
        success = True

        if args.type in ["unit", "all"]:
            success &= runner.run_unit_tests(args.verbose, args.coverage)

        if args.type in ["integration", "all"]:
            success &= runner.run_integration_tests(args.verbose, args.coverage)

        if args.type in ["e2e", "all"]:
            success &= runner.run_e2e_tests(args.verbose, args.coverage)

        # 生成测试报告
        report_success = runner.generate_test_report()
        success &= report_success

    if success:
        print("\n[done] 所有测试通过!")
        sys.exit(0)
    else:
        print("\n[crash] 部分测试失败,请检查错误信息")
        sys.exit(1)


if __name__ == "__main__":
    main()
