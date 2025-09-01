import os
import sys

# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 导入需要测试的模块
from config.config_validator import ConfigValidator


def test_validate_config_no_log_level():
    """测试validate_config方法在没有log_level时的行为"""
    print("测试: validate_config - 缺少log_level键")

    # 创建ConfigValidator实例
    validator = ConfigValidator()

    # 创建一个没有log_level的配置
    config_without_log_level = {
        "version": "1.0.0",
        "redis": {"host": "localhost", "port": 6379},
        "mongodb": {"host": "localhost", "port": 27017, "database": "trad"},
        "tushare_token": "test_token",
    }

    # 调用validate_config方法
    result, errors = validator.validate_config(config_without_log_level)

    # 打印结果
    print(f"验证结果: {result}")
    print(f"错误列表: {errors}")

    # 验证错误列表是否包含"log_level missing"错误
    assert result is False, "预期验证失败但返回了成功"
    assert any("log_level missing" in error for error in errors), "预期错误列表包含'log_level missing'但未找到"

    print("✅ 测试通过: 成功检测到缺少log_level键并添加了适当的错误消息\n")


def test_validate_config_with_invalid_log_level():
    """测试validate_config方法在log_level无效时的行为"""
    print("测试: validate_config - 无效的log_level值")

    # 创建ConfigValidator实例
    validator = ConfigValidator()

    # 创建一个有无效log_level的配置
    config_with_invalid_log_level = {
        "version": "1.0.0",
        "log_level": "INVALID_LEVEL",
        "redis": {"host": "localhost", "port": 6379},
        "mongodb": {"host": "localhost", "port": 27017, "database": "trad"},
        "tushare_token": "test_token",
    }

    # 调用validate_config方法
    result, errors = validator.validate_config(config_with_invalid_log_level)

    # 打印结果
    print(f"验证结果: {result}")
    print(f"错误列表: {errors}")

    # 验证错误列表是否包含日志级别相关错误
    assert result is False, "预期验证失败但返回了成功"
    assert any("日志级别" in error for error in errors), "预期错误列表包含日志级别相关错误但未找到"

    print("✅ 测试通过: 成功检测到无效的log_level值\n")


def test_validate_config_with_valid_log_level():
    """测试validate_config方法在log_level有效时的行为"""
    print("测试: validate_config - 有效的log_level值")

    # 创建ConfigValidator实例
    validator = ConfigValidator()

    # 创建一个有有效log_level的配置
    config_with_valid_log_level = {
        "version": "1.0.0",
        "log_level": "INFO",
        "redis": {"host": "localhost", "port": 6379},
        "mongodb": {"host": "localhost", "port": 27017, "database": "trad"},
        "tushare_token": "test_token",
    }

    # 调用validate_config方法
    result, errors = validator.validate_config(config_with_valid_log_level)

    # 打印结果
    print(f"验证结果: {result}")
    print(f"错误列表: {errors}")

    # 验证没有log_level相关错误
    assert result, "预期验证成功但返回了失败"
    assert not any("log_level" in error.lower() for error in errors), "预期没有log_level相关错误但找到了"

    print("✅ 测试通过: 成功验证了有效的log_level值\n")


def run_all_tests():
    """运行所有测试"""
    print("开始测试 config_validator.py 中的 log_level 验证逻辑\n")

    try:
        test_validate_config_no_log_level()
        test_validate_config_with_invalid_log_level()
        test_validate_config_with_valid_log_level()

        print("🎉 所有测试通过!")
        return 0
    except AssertionError as e:
        print(f"❌ 测试失败: {e}")
        return 1
    except Exception as e:
        print(f"❌ 测试发生错误: {e}")
        import traceback

        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(run_all_tests())
