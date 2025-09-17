#!/usr/bin/env python3
"""
编排层功能测试脚本

测试新的编排层架构是否正常工作，包括服务注册、发现和编排功能。
"""

import logging
import sys

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def test_service_registry():
    """测试服务注册表功能"""
    logger.info("=== 测试服务注册表功能 ===")

    try:
        from core.data import data_service_registry, get_orchestration_status
        from core.interfaces import IDataDownloadService

        # 检查初始化状态
        status = get_orchestration_status()
        logger.info(f"编排层状态: {status}")

        # 检查注册的服务
        services = data_service_registry.list_services()
        logger.info(f"已注册服务数量: {len(services)}")

        for service_info in services:
            logger.info(f"服务: {service_info.service_id}")
            logger.info(f"  - 类型: {service_info.service_type}")
            logger.info(f"  - 状态: {service_info.state.value}")
            logger.info(f"  - 数据类型: {[dt.value for dt in service_info.data_types]}")
            logger.info(f"  - 优先级: {service_info.priority}")

        # 测试服务发现
        download_services = data_service_registry.get_services_by_interface(IDataDownloadService)
        logger.info(f"数据下载服务数量: {len(download_services)}")

        return True

    except Exception as e:
        logger.error(f"服务注册表测试失败: {e}")
        return False


def test_data_orchestrator():
    """测试数据编排器功能"""
    logger.info("=== 测试数据编排器功能 ===")

    try:
        from core.data.orchestration_globals import data_orchestrator

        # 测试获取支持的数据类型
        supported_types = data_orchestrator.get_supported_data_types()
        logger.info(f"支持的数据类型数量: {len(supported_types)}")
        logger.info(f"前5个数据类型: {[dt.value for dt in supported_types[:5]]}")

        # 测试编排器状态
        orchestrator_status = data_orchestrator.get_orchestrator_status()
        logger.info(f"编排器状态: {orchestrator_status}")

        return True

    except Exception as e:
        logger.error(f"数据编排器测试失败: {e}")
        return False


def test_backward_compatibility():
    """测试向后兼容性"""
    logger.info("=== 测试向后兼容性 ===")

    try:
        from core.data import data_service_coordinator_adapter

        # 测试获取支持的数据类型（向后兼容接口）
        supported_types = data_service_coordinator_adapter.get_supported_data_types()
        logger.info(f"向后兼容接口支持的数据类型数量: {len(supported_types)}")

        # 测试编排器状态（向后兼容接口）
        orchestrator_status = data_service_coordinator_adapter.get_orchestrator_status()
        logger.info(f"向后兼容接口编排器状态: {orchestrator_status}")

        return True

    except Exception as e:
        logger.error(f"向后兼容性测试失败: {e}")
        return False


def test_dependency_injection():
    """测试依赖注入配置"""
    logger.info("=== 测试依赖注入配置 ===")

    try:
        from core.app_config import get_app_config
        from core.interfaces import IDataOrchestrator, IDataServiceCoordinator, IDataServiceRegistry

        # 获取应用配置并初始化
        app_config = get_app_config()
        app_config.initialize()  # 确保配置已初始化
        container = app_config.get_container()

        # 测试服务解析
        coordinator = container.resolve(IDataServiceCoordinator)
        logger.info(f"数据服务协调器类型: {type(coordinator).__name__}")

        orchestrator = container.resolve(IDataOrchestrator)
        logger.info(f"数据编排器类型: {type(orchestrator).__name__}")

        registry = container.resolve(IDataServiceRegistry)
        logger.info(f"服务注册表类型: {type(registry).__name__}")

        return True

    except Exception as e:
        logger.error(f"依赖注入测试失败: {e}")
        return False


def run_all_tests() -> dict[str, bool]:
    """运行所有测试"""
    logger.info("开始编排层功能测试...")

    test_results = {
        "service_registry": test_service_registry(),
        "data_orchestrator": test_data_orchestrator(),
        "backward_compatibility": test_backward_compatibility(),
        "dependency_injection": test_dependency_injection(),
    }

    # 汇总结果
    passed_tests = sum(test_results.values())
    total_tests = len(test_results)

    logger.info("\n=== 测试结果汇总 ===")
    logger.info(f"通过测试: {passed_tests}/{total_tests}")

    for test_name, result in test_results.items():
        status = "✓ 通过" if result else "✗ 失败"
        logger.info(f"  {test_name}: {status}")

    if passed_tests == total_tests:
        logger.info("\n🎉 所有测试通过！编排层功能正常。")
    else:
        logger.warning(f"\n⚠️  有 {total_tests - passed_tests} 个测试失败，请检查相关功能。")

    return test_results


if __name__ == "__main__":
    try:
        results = run_all_tests()

        # 根据测试结果设置退出码
        if all(results.values()):
            sys.exit(0)  # 所有测试通过
        else:
            sys.exit(1)  # 有测试失败

    except Exception as e:
        logger.error(f"测试执行过程中出现异常: {e}")
        sys.exit(2)  # 测试执行异常
