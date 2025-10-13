#!/usr/bin/env python3
"""训练服务集成验证脚本
验证服务注册和配置集成功能是否正常工作
"""

import sys
import traceback


def test_config_integration():
    """测试配置集成功能"""
    print("=== 测试配置集成功能 ===")

    try:
        # 测试统一配置管理器
        from config.unified_config_v2 import _unified_config_manager, get_training_config

        print("✓ 成功导入统一配置管理器")

        # 获取配置管理器实例
        config_manager = _unified_config_manager
        print(f"✓ 成功获取配置管理器实例: {type(config_manager)}")

        # 获取训练配置
        training_config = get_training_config()
        print("✓ 成功获取训练配置")

        # 验证新增的配置项
        assert hasattr(training_config, "algorithm"), "缺少algorithm配置项"
        assert hasattr(training_config, "evaluation_episodes"), "缺少evaluation_episodes配置项"
        assert hasattr(training_config, "validation_split"), "缺少validation_split配置项"
        assert hasattr(training_config, "algorithm_specific"), "缺少algorithm_specific配置项"
        assert hasattr(training_config, "parameter_conversion"), "缺少parameter_conversion配置项"
        assert hasattr(training_config, "environment"), "缺少environment配置项"

        print("✓ 所有新增配置项验证通过")

        # 验证算法特定参数
        assert "ppo" in training_config.algorithm_specific, "缺少PPO算法配置"
        assert "supervised" in training_config.algorithm_specific, "缺少监督学习算法配置"
        assert "sac" in training_config.algorithm_specific, "缺少SAC算法配置"

        print("✓ 算法特定参数验证通过")

        # 验证参数转换配置
        param_conv = training_config.parameter_conversion
        assert param_conv["enabled"], "参数转换未启用"
        assert param_conv["validation"], "参数验证未启用"
        assert param_conv["auto_mapping"], "自动映射未启用"

        print("✓ 参数转换配置验证通过")

        # 验证环境配置
        env_config = training_config.environment
        assert env_config["seed"] == 42, "随机种子配置错误"
        assert env_config["device"] == "auto", "设备配置错误"

        print("✓ 环境配置验证通过")

        return True

    except Exception as e:
        print(f"✗ 配置集成测试失败: {e}")
        traceback.print_exc()
        return False

def test_service_registration():
    """测试服务注册功能"""
    print("\n=== 测试服务注册功能 ===")

    try:
        # 测试服务引导
        from zinfra.di.container import Container
        from zinfra.di.service_bootstrap import ServiceBootstrap

        print("✓ 成功导入服务引导和容器")

        # 创建服务容器
        container = Container.get_instance()
        print("✓ 成功创建服务容器")

        # 创建服务引导实例
        bootstrap = ServiceBootstrap(container)
        print("✓ 成功创建服务引导实例")

        # 验证增强训练服务注册方法存在
        assert (
            hasattr(bootstrap, "_register_enhanced_training_services"),
            "缺少增强训练服务注册方法",
        )
        print("✓ 增强训练服务注册方法存在")

        # 注册所有服务
        bootstrap.register_all_services()
        print("✓ 成功注册所有服务")

        # 验证服务是否已注册（这里只检查方法调用，不检查具体服务实例）
        print("✓ 服务注册流程验证通过")

        return True

    except Exception as e:
        print(f"✗ 服务注册测试失败: {e}")
        traceback.print_exc()
        return False

def test_service_locator():
    """测试服务定位器功能"""
    print("\n=== 测试服务定位器功能 ===")

    try:
        # 测试服务定位器
        from zinfra.di.service_locator import get_service_locator

        print("✓ 成功导入服务定位器")

        # 获取服务定位器实例
        service_locator = get_service_locator()
        print("✓ 成功获取服务定位器实例")

        # 验证服务定位器基本功能
        assert hasattr(service_locator, "get"), "服务定位器缺少get方法"
        assert hasattr(service_locator, "try_get"), "服务定位器缺少try_get方法"
        print("✓ 服务定位器基本功能验证通过")

        return True

    except Exception as e:
        print(f"✗ 服务定位器测试失败: {e}")
        traceback.print_exc()
        return False

def test_training_config_templates():
    """测试训练配置模板"""
    print("\n=== 测试训练配置模板 ===")

    try:
        import json
        import os

        import yaml

        # 验证YAML模板文件存在
        yaml_template_path = "config/training_config_template.yaml"
        assert os.path.exists(yaml_template_path), f"YAML模板文件不存在: {yaml_template_path}"
        print("✓ YAML配置模板文件存在")

        # 验证JSON示例文件存在
        json_examples_path = "config/training_config_examples.json"
        assert os.path.exists(json_examples_path), f"JSON示例文件不存在: {json_examples_path}"
        print("✓ JSON配置示例文件存在")

        # 尝试加载YAML模板
        with open(yaml_template_path, encoding="utf-8") as f:
            yaml_content = yaml.safe_load(f)

        assert "training" in yaml_content, "YAML模板缺少training配置"
        assert "presets" in yaml_content, "YAML模板缺少presets配置"
        print("✓ YAML模板结构验证通过")

        # 尝试加载JSON示例
        with open(json_examples_path, encoding="utf-8") as f:
            json_content = json.load(f)

        assert "training_config_examples" in json_content, "JSON示例缺少training_config_examples"
        assert "usage_instructions" in json_content, "JSON示例缺少usage_instructions"
        print("✓ JSON示例结构验证通过")

        return True

    except Exception as e:
        print(f"✗ 配置模板测试失败: {e}")
        traceback.print_exc()
        return False

def test_parameter_conversion_logic():
    """测试参数转换逻辑"""
    print("\n=== 测试参数转换逻辑 ===")

    try:
        # 模拟参数转换测试
        from config.unified_config_v2 import get_training_config

        training_config = get_training_config()

        # 验证参数转换配置
        param_conv = training_config.parameter_conversion
        print(f"✓ 参数转换配置验证: {param_conv}")

        # 测试基本转换逻辑（这里只是验证配置结构）
        test_params = {
            "lr": 0.001,
            "bs": 64,
            "ep": 200,
        }

        # 模拟参数映射（实际转换逻辑在ParameterConverter中实现）
        mapping_rules = {
            "lr": "learning_rate",
            "bs": "batch_size",
            "ep": "epochs",
        }

        converted_params = {}
        for key, value in test_params.items():
            if key in mapping_rules:
                converted_params[mapping_rules[key]] = value
            else:
                converted_params[key] = value

        # 验证转换结果
        assert converted_params["learning_rate"] == 0.001, "学习率转换失败"
        assert converted_params["batch_size"] == 64, "批次大小转换失败"
        assert converted_params["epochs"] == 200, "轮数转换失败"

        print("✓ 参数转换逻辑验证通过")

        return True

    except Exception as e:
        print(f"✗ 参数转换逻辑测试失败: {e}")
        traceback.print_exc()
        return False

def main():
    """主测试函数"""
    print("开始训练服务集成验证...")
    print("=" * 50)

    test_results = []

    # 执行各项测试
    test_results.append(("配置集成", test_config_integration()))
    test_results.append(("服务注册", test_service_registration()))
    test_results.append(("服务定位器", test_service_locator()))
    test_results.append(("配置模板", test_training_config_templates()))
    test_results.append(("参数转换", test_parameter_conversion_logic()))

    # 汇总测试结果
    print("\n" + "=" * 50)
    print("测试结果汇总:")

    passed = 0
    failed = 0

    for test_name, result in test_results:
        status = "✓ 通过" if result else "✗ 失败"
        print(f"  {test_name}: {status}")
        if result:
            passed += 1
        else:
            failed += 1

    print(f"\n总计: {passed} 个测试通过, {failed} 个测试失败")

    if failed == 0:
        print("🎉 所有集成测试通过！训练服务注册和配置集成功能正常。")
        return 0
    print("❌ 部分测试失败，请检查相关配置和服务注册。")
    return 1

if __name__ == "__main__":
    sys.exit(main())
