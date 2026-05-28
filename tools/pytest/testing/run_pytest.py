#!/usr/bin/env python3
"""运行pytest测试并捕获输出"""

import os
import subprocess
import sys


def _resolve_subprocess_timeout() -> int:
    try:
        return max(60, int(os.environ.get("PYTEST_RUN_TIMEOUT_SECONDS", "300")))
    except (TypeError, ValueError, OverflowError):
        return 300


def run_pytest_with_output_capture() -> bool:
    """运行pytest测试并捕获输出"""
    try:
        # 构建命令
        cmd = ["pytest", "tests/test_simple.py", "-v", "--tb=short"]

        print(f"运行命令: {' '.join(cmd)}")

        # 执行命令并捕获输出
        result = subprocess.run(
            cmd, check=False, cwd=os.getcwd(), capture_output=True, text=True, timeout=_resolve_subprocess_timeout()
        )

        # 打印输出
        print("STDOUT:")
        print(result.stdout)

        if result.stderr:
            print("STDERR:")
            print(result.stderr)

        print(f"返回码: {result.returncode}")

        return result.returncode == 0

    except subprocess.TimeoutExpired:
        print("测试运行超时")
        return False
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"运行测试时发生错误: {e}")
        return False


def run_pytest_on_docker() -> bool:
    """在Docker容器中运行pytest"""
    try:
        # 构建命令
        cmd = [
            "docker",
            "compose",
            "exec",
            "-T",
            "app",
            "sh",
            "-lc",
            "cd /app && python -m pytest tests/test_simple.py -v --tb=short",
        ]

        print(f"运行命令: {' '.join(cmd)}")

        # 执行命令并捕获输出
        result = subprocess.run(
            cmd, check=False, cwd=os.getcwd(), capture_output=True, text=True, timeout=_resolve_subprocess_timeout()
        )

        # 打印输出
        print("STDOUT:")
        print(result.stdout)

        if result.stderr:
            print("STDERR:")
            print(result.stderr)

        print(f"返回码: {result.returncode}")

        return result.returncode == 0

    except subprocess.TimeoutExpired:
        print("测试运行超时")
        return False
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"运行测试时发生错误: {e}")
        return False


if __name__ == "__main__":
    print("选择测试运行方式:")
    print("1. 本地运行pytest")
    print("2. Docker容器中运行pytest")

    choice = input("请输入选择 (1 或 2): ").strip()

    if choice == "1":
        success = run_pytest_with_output_capture()
    elif choice == "2":
        success = run_pytest_on_docker()
    else:
        print("无效选择")
        sys.exit(1)

    if success:
        print("测试运行成功!")
        sys.exit(0)
    else:
        print("测试运行失败!")
        sys.exit(1)
