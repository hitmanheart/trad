#!/usr/bin/env python3
"""
检查测试环境并运行简单测试
"""

import subprocess


def check_pytest_in_docker():
    """
    检查Docker容器中的pytest
    """
    try:
        # 检查pytest版本
        cmd = ["docker", "compose", "exec", "app", "pytest", "--version"]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        print("Pytest版本信息:")
        print(result.stdout)
        return result.returncode == 0
    except Exception as e:
        print(f"检查pytest时发生错误: {e}")
        return False


def run_simple_test():
    """
    运行简单测试
    """
    try:
        # 运行简单测试
        cmd = ["docker", "compose", "exec", "app", "python", "-m", "pytest", "tests/test_simple.py", "-v"]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        print("测试运行结果:")
        print("STDOUT:")
        print(result.stdout)
        if result.stderr:
            print("STDERR:")
            print(result.stderr)
        print(f"返回码: {result.returncode}")
        return result.returncode == 0
    except Exception as e:
        print(f"运行测试时发生错误: {e}")
        return False


if __name__ == "__main__":
    print("检查Docker容器中的测试环境...")

    if check_pytest_in_docker():
        print("Pytest可用，运行简单测试...")
        if run_simple_test():
            print("测试运行成功!")
        else:
            print("测试运行失败!")
    else:
        print("Pytest不可用!")
