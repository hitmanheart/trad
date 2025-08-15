import io
import os
import sys
import traceback
import unittest

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.append(project_root)

LOG_DIR = os.path.join(project_root, "logs")
LOG_FILE = os.path.join(LOG_DIR, "test_output.txt")


def _ensure_log_dir():
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
    except Exception:
        pass


def discover_all_tests():
    """发现 tests 与 strategies 下的所有测试用例"""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # 1) 项目 tests 目录
    tests_dir = os.path.join(project_root, "tests")
    if os.path.isdir(tests_dir):
        try:
            suite.addTests(loader.discover(tests_dir, pattern="test_*.py"))
        except Exception as e:
            print(f"在tests目录中发现测试时出错: {e}")

    # 2) strategies 目录中的嵌入式测试（如 strategies/risk/test_manager.py）
    strategies_dir = os.path.join(project_root, "strategies")
    if os.path.isdir(strategies_dir):
        try:
            # 递归查找所有test_*.py文件
            import glob

            test_files = glob.glob(os.path.join(strategies_dir, "**/test_*.py"), recursive=True)
            for test_file in test_files:
                # 将文件路径转换为模块名
                rel_path = os.path.relpath(test_file, project_root)
                module_name = rel_path.replace(os.sep, ".").replace(".py", "")
                try:
                    # 动态导入模块并加载测试
                    module = __import__(module_name, fromlist=[""])
                    suite.addTests(loader.loadTestsFromModule(module))
                except Exception as e:
                    print(f"加载测试模块 {module_name} 时出错: {e}")
        except Exception as e:
            print(f"在strategies目录中发现测试时出错: {e}")

    return suite


def run_all_tests():
    """运行所有测试并将输出写入日志文件"""
    _ensure_log_dir()

    # 准备日志输出流
    log_buffer = io.StringIO()
    runner = unittest.TextTestRunner(stream=log_buffer, verbosity=2)

    try:
        suite = discover_all_tests()
        preface = [
            "========== TEST RUN START ==========",
            f"Project root: {project_root}",
            f"Test cases count: {suite.countTestCases()}",
            "====================================",
        ]
        # 先写入前言
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(preface) + "\n")

        # 执行测试
        result = runner.run(suite)

        # 将测试输出写入文件
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(log_buffer.getvalue())
            f.write("\n========== TEST RUN END ==========" + "\n")
            f.write(f"Success: {result.wasSuccessful()}\n")
            f.write(f"Failures: {len(result.failures)}\n")
            f.write(f"Errors: {len(result.errors)}\n")

        return result.wasSuccessful()

    except Exception as e:
        # 捕获任何异常并写入日志
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("\n[UNCAUGHT_EXCEPTION] " + str(e) + "\n")
            f.write(traceback.format_exc() + "\n")
        return False


if __name__ == "__main__":
    print("开始运行所有测试（详见 logs/test_output.txt）...")
    success = run_all_tests()
    print("测试完成！")
    sys.exit(0 if success else 1)
