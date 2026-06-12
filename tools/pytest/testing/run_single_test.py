#!/usr/bin/env python3
"""运行单个测试文件并显示结果"""

import os
import subprocess
import sys


def _resolve_subprocess_timeout() -> int:
    try:
        return max(60, int(os.environ.get("PYTEST_RUN_TIMEOUT_SECONDS", "300")))
    except (TypeError, ValueError, OverflowError):
        return 300


def run_test_in_docker(test_file: str) -> bool:
    """在Docker容器中运行测试"""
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
            f"cd /app && python -m pytest {test_file} -v --tb=short",
        ]

        print(f"运行命令: {' '.join(cmd)}")

        # 执行命令
        result = subprocess.run(
            cmd, check=False, cwd=os.getcwd(), capture_output=True, text=True, timeout=_resolve_subprocess_timeout()
        )

        # 打印输出
        print("=" * 50)
        print("测试运行结果:")
        print("=" * 50)
        print("STDOUT:")
        print(result.stdout)

        if result.stderr:
            print("\nSTDERR:")
            print(result.stderr)

        print(f"\n返回码: {result.returncode}")

        if result.returncode == 0:
            print("\n[ok] 测试通过!")
        else:
            print("\n[fail] 测试失败!")

        return result.returncode == 0

    except subprocess.TimeoutExpired:
        print("测试运行超时")
        return False
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"运行测试时发生错误: {e}")
        return False


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python run_single_test.py <测试文件路径>")
        sys.exit(1)

    test_file = sys.argv[1]
    success = run_test_in_docker(test_file)

    if success:
        sys.exit(0)
    else:
        sys.exit(1)
