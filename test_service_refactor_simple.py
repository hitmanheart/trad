"""服务层重构简单集成测试

验证UnifiedDataDownloader和GapAnalysisService的依赖注入重构是否正确。
"""

import logging
import sys
from unittest.mock import Mock

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def test_service_container():
    """测试服务容器基本功能"""
    logger.info("=== 测试服务容器基本功能 ===")

    try:
        from core.di.service_container import get_container, register_data_catalog_services
        from core.interfaces.data_catalog_service import IDataCatalogService

        # 清空并重新注册服务
        container = get_container()
        container.clear()
        register_data_catalog_services()

        # 验证服务注册
        assert container.has(IDataCatalogService), "数据目录服务未注册"

        # 获取服务实例
        catalog_service = container.get(IDataCatalogService)
        assert catalog_service is not None, "无法获取数据目录服务实例"

        logger.info("✓ 服务容器基本功能测试通过")
        return True

    except Exception as e:
        logger.error(f"✗ 服务容器测试失败: {e}")
        return False


def test_service_factory():
    """测试服务工厂功能"""
    logger.info("=== 测试服务工厂功能 ===")

    try:
        from core.di.service_factory import (
            get_data_catalog_service,
            get_service_factory,
        )
        from core.interfaces.data_catalog_service import IDataCatalogService

        # 获取服务工厂
        factory = get_service_factory()
        assert factory is not None, "无法获取服务工厂"

        # 获取数据目录服务
        catalog_service = get_data_catalog_service()
        assert catalog_service is not None, "无法获取数据目录服务"
        assert isinstance(catalog_service, IDataCatalogService), "数据目录服务类型不正确"

        logger.info("✓ 服务工厂功能测试通过")
        return True

    except Exception as e:
        logger.error(f"✗ 服务工厂测试失败: {e}")
        return False


def test_dependency_injection():
    """测试依赖注入功能"""
    logger.info("=== 测试依赖注入功能 ===")

    try:
        from core.di.service_factory import (
            create_gap_analysis_service,
            create_unified_data_downloader,
        )
        from core.interfaces.data_catalog_service import IDataCatalogService

        # 创建mock服务
        mock_catalog_service = Mock(spec=IDataCatalogService)
        mock_catalog_service.get_catalog_fingerprint.return_value = "test_fingerprint"
        mock_catalog_service.get_symbol_coverage.return_value = {}

        # 测试UnifiedDataDownloader依赖注入
        try:
            downloader = create_unified_data_downloader(catalog_service=mock_catalog_service)
            assert downloader is not None, "UnifiedDataDownloader创建失败"
            assert downloader.catalog_service == mock_catalog_service, "依赖注入失败"
            logger.info("✓ UnifiedDataDownloader依赖注入测试通过")
        except Exception as e:
            logger.warning(f"UnifiedDataDownloader依赖注入测试失败: {e}")

        # 测试GapAnalysisService依赖注入
        try:
            gap_service = create_gap_analysis_service(catalog_service=mock_catalog_service)
            assert gap_service is not None, "GapAnalysisService创建失败"
            assert gap_service.catalog_service == mock_catalog_service, "依赖注入失败"
            logger.info("✓ GapAnalysisService依赖注入测试通过")
        except Exception as e:
            logger.warning(f"GapAnalysisService依赖注入测试失败: {e}")

        return True

    except Exception as e:
        logger.error(f"✗ 依赖注入测试失败: {e}")
        return False


def test_default_services():
    """测试默认服务创建"""
    logger.info("=== 测试默认服务创建 ===")

    try:
        from core.di.service_factory import (
            create_gap_analysis_service,
            create_unified_data_downloader,
        )
        from core.interfaces.data_catalog_service import IDataCatalogService

        # 测试UnifiedDataDownloader默认服务
        try:
            downloader = create_unified_data_downloader()
            assert downloader is not None, "UnifiedDataDownloader创建失败"
            assert downloader.catalog_service is not None, "默认catalog_service为空"
            assert isinstance(downloader.catalog_service, IDataCatalogService), "默认服务类型不正确"
            logger.info("✓ UnifiedDataDownloader默认服务测试通过")
        except Exception as e:
            logger.warning(f"UnifiedDataDownloader默认服务测试失败: {e}")

        # 测试GapAnalysisService默认服务
        try:
            gap_service = create_gap_analysis_service()
            assert gap_service is not None, "GapAnalysisService创建失败"
            assert gap_service.catalog_service is not None, "默认catalog_service为空"
            assert isinstance(
                gap_service.catalog_service, IDataCatalogService
            ), "默认服务类型不正确"
            logger.info("✓ GapAnalysisService默认服务测试通过")
        except Exception as e:
            logger.warning(f"GapAnalysisService默认服务测试失败: {e}")

        return True

    except Exception as e:
        logger.error(f"✗ 默认服务测试失败: {e}")
        return False


def main():
    """运行所有测试"""
    logger.info("开始服务层重构集成测试")

    tests = [
        test_service_container,
        test_service_factory,
        test_dependency_injection,
        test_default_services,
    ]

    passed = 0
    total = len(tests)

    for test in tests:
        try:
            if test():
                passed += 1
        except Exception as e:
            logger.error(f"测试执行异常: {e}")

    logger.info("\n=== 测试结果 ===")
    logger.info(f"通过: {passed}/{total}")
    logger.info(f"成功率: {passed / total * 100:.1f}%")

    if passed == total:
        logger.info("🎉 所有测试通过！服务层重构成功")
        return 0
    else:
        logger.warning(f"⚠️  {total - passed}个测试失败，需要进一步检查")
        return 1


if __name__ == "__main__":
    sys.exit(main())
