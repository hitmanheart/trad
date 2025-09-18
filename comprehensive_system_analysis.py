#!/usr/bin/env python3
"""
系统综合分析脚本

深入分析两个核心问题：
1. 基准计算失败的根本原因（"str object has no attribute 'value'"错误）
2. 元数据系统的当前状态和有效性

分析维度：
- 数据类型转换错误诊断
- 元数据管理器状态检查
- CatalogService与元数据系统集成状态
- 数据同步机制有效性验证
"""

import sys
import traceback
from datetime import datetime, timedelta
from typing import Any

# 添加项目根目录到路径
sys.path.append("/app")

from config.path_manager import get_path_manager
from core.logging.log_config import get_logger
from services.data_baseline_service import get_data_baseline_service
from services.gap_analysis_service import GapAnalysisService
from trad_data.data_type_definitions import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory


class SystemAnalyzer:
    """系统综合分析器"""

    def _get_catalog_service_with_di(self):
        """通过DI获取CatalogService实例，回退到直接实例化"""
        try:
            from core.app_config import get_service

            app_config = get_service()
            if app_config and app_config.is_catalog_di_enabled():
                return app_config.get_catalog_service()
        except Exception:
            pass
        from core.di.bootstrap import get_initialized_container
        from core.interfaces.data_catalog_service import IDataCatalogService

        di_container = get_initialized_container()
        return di_container.get(IDataCatalogService)

    def __init__(self):
        self.logger = get_logger(__name__)
        self.analysis_results = {
            "baseline_calculation_analysis": {},
            "metadata_system_analysis": {},
            "catalog_integration_analysis": {},
            "data_sync_analysis": {},
            "recommendations": [],
        }

        # 初始化服务
        try:
            self.gap_service = GapAnalysisService()
            self.baseline_service = get_data_baseline_service()
            self.catalog_service = self._get_catalog_service_with_di()
            self.meta_factory = MetaManagerFactory()
            self.path_manager = get_path_manager()
        except Exception as e:
            self.logger.error(f"服务初始化失败: {e}")
            raise

    def analyze_baseline_calculation_failure(self) -> dict[str, Any]:
        """分析基准计算失败的根本原因"""
        print("\n=== 1. 基准计算失败分析 ===")

        analysis = {
            "error_reproduction": {},
            "data_type_conversion_issues": {},
            "baseline_service_status": {},
            "root_cause_analysis": {},
        }

        try:
            # 1.1 尝试重现错误
            print("\n1.1 尝试重现基准计算错误...")
            try:
                # 测试不同数据类型的基准计算
                test_data_types = [DataType.STOCK, DataType.FUND_DATA]

                for data_type in test_data_types:
                    try:
                        print(f"  测试数据类型: {data_type}")

                        # 检查数据类型转换
                        if hasattr(data_type, "value"):
                            print(f"    数据类型值: {data_type.value}")
                        else:
                            print(f"    警告: 数据类型 {data_type} 没有 'value' 属性")
                            analysis["data_type_conversion_issues"][str(data_type)] = (
                                "缺少value属性"
                            )

                        # 尝试基准计算
                        baseline_result = self.baseline_service.calculate_baseline(
                            data_type=data_type,
                            start_date=datetime.now() - timedelta(days=30),
                            end_date=datetime.now(),
                        )

                        analysis["error_reproduction"][str(data_type)] = {
                            "status": "success",
                            "baseline_count": len(baseline_result.stock_details)
                            if baseline_result
                            else 0,
                        }

                    except Exception as e:
                        error_msg = str(e)
                        print(f"    错误: {error_msg}")
                        analysis["error_reproduction"][str(data_type)] = {
                            "status": "failed",
                            "error": error_msg,
                            "traceback": traceback.format_exc(),
                        }

                        # 特别检查 "str object has no attribute 'value'" 错误
                        if "has no attribute 'value'" in error_msg:
                            analysis["root_cause_analysis"]["value_attribute_error"] = {
                                "data_type": str(data_type),
                                "data_type_type": type(data_type).__name__,
                                "error_location": "baseline_calculation",
                            }

            except Exception as e:
                analysis["error_reproduction"]["general_error"] = str(e)

            # 1.2 检查数据类型定义和转换逻辑
            print("\n1.2 检查数据类型定义...")
            try:
                # 检查DataType枚举
                for dt in DataType:
                    analysis["data_type_conversion_issues"][dt.name] = {
                        "value": dt.value,
                        "type": type(dt).__name__,
                        "has_value_attr": hasattr(dt, "value"),
                    }
                    print(f"  {dt.name}: value={dt.value}, type={type(dt).__name__}")

            except Exception as e:
                analysis["data_type_conversion_issues"]["enum_check_error"] = str(e)

            # 1.3 检查GapAnalysisService中的转换逻辑
            print("\n1.3 检查GapAnalysisService中的数据类型转换...")
            try:
                # 检查_convert_to_baseline_data_type方法
                if hasattr(self.gap_service, "_convert_to_baseline_data_type"):
                    for data_type in [DataType.STOCK, DataType.FUND_DATA]:
                        try:
                            converted = self.gap_service._convert_to_baseline_data_type(data_type)
                            print(f"  {data_type} -> {converted}")
                            analysis["data_type_conversion_issues"][f"{data_type}_conversion"] = {
                                "original": str(data_type),
                                "converted": str(converted),
                                "success": True,
                            }
                        except Exception as e:
                            print(f"  {data_type} 转换失败: {e}")
                            analysis["data_type_conversion_issues"][f"{data_type}_conversion"] = {
                                "original": str(data_type),
                                "error": str(e),
                                "success": False,
                            }
                else:
                    analysis["data_type_conversion_issues"]["method_missing"] = (
                        "_convert_to_baseline_data_type方法不存在"
                    )

            except Exception as e:
                analysis["data_type_conversion_issues"]["conversion_check_error"] = str(e)

        except Exception as e:
            analysis["general_error"] = str(e)

        self.analysis_results["baseline_calculation_analysis"] = analysis
        return analysis

    def analyze_metadata_system_status(self) -> dict[str, Any]:
        """分析元数据系统的当前状态和有效性"""
        print("\n=== 2. 元数据系统状态分析 ===")

        analysis = {
            "meta_managers_status": {},
            "metadata_files_status": {},
            "factory_status": {},
            "data_coverage_analysis": {},
        }

        try:
            # 2.1 检查元数据管理器工厂状态
            print("\n2.1 检查元数据管理器工厂...")
            try:
                registered_types = self.meta_factory.get_supported_data_types()
                analysis["factory_status"] = {
                    "supported_types": registered_types,
                    "factory_initialized": True,
                }
                print(f"  支持的数据类型: {registered_types}")

                # 测试每种数据类型的管理器创建
                for data_type in registered_types:
                    try:
                        manager = self.meta_factory.get_manager(data_type)
                        analysis["meta_managers_status"][data_type] = {
                            "creation_success": True,
                            "manager_type": type(manager).__name__,
                            "initialized": hasattr(manager, "data_type"),
                        }
                        print(f"  {data_type}: 创建成功 ({type(manager).__name__})")
                    except Exception as e:
                        analysis["meta_managers_status"][data_type] = {
                            "creation_success": False,
                            "error": str(e),
                        }
                        print(f"  {data_type}: 创建失败 - {e}")

            except Exception as e:
                analysis["factory_status"]["error"] = str(e)

            # 2.2 检查元数据文件存在性和有效性
            print("\n2.2 检查元数据文件状态...")
            try:
                # 通过 PathManager 统一解析元数据根路径，避免硬编码
                pm = get_path_manager()
                metadata_base_dir = pm.get_metadata_dir()
                if metadata_base_dir.exists():
                    analysis["metadata_files_status"]["base_dir_exists"] = True

                    # 检查各数据类型的元数据目录
                    for data_type in ["stock", "fund", "news", "policy"]:
                        type_dir = metadata_base_dir / "storage" / data_type
                        if type_dir.exists():
                            files = list(type_dir.glob("*.json"))
                            analysis["metadata_files_status"][data_type] = {
                                "dir_exists": True,
                                "file_count": len(files),
                                "files": [f.name for f in files[:5]],  # 只显示前5个文件
                            }
                            print(f"  {data_type}: {len(files)} 个元数据文件")
                        else:
                            analysis["metadata_files_status"][data_type] = {"dir_exists": False}
                            print(f"  {data_type}: 目录不存在")
                else:
                    analysis["metadata_files_status"]["base_dir_exists"] = False
                    print("  元数据基础目录不存在")

            except Exception as e:
                analysis["metadata_files_status"]["error"] = str(e)

            # 2.3 测试元数据管理器的数据获取功能
            print("\n2.3 测试元数据管理器数据获取...")
            try:
                for data_type in ["stock", "fund"]:
                    try:
                        manager = self.meta_factory.get_manager(data_type)

                        # 测试获取统计信息
                        if hasattr(manager, "get_summary_statistics"):
                            stats = manager.get_summary_statistics()
                            analysis["data_coverage_analysis"][data_type] = {
                                "stats_available": True,
                                "file_count": stats.get("file_count", 0),
                                "date_range": {
                                    "start": stats.get("date_range_start"),
                                    "end": stats.get("date_range_end"),
                                },
                                "quality_score": stats.get("quality_score", 0),
                            }
                            print(f"  {data_type}: 统计信息获取成功")
                        else:
                            analysis["data_coverage_analysis"][data_type] = {
                                "stats_available": False,
                                "reason": "get_summary_statistics方法不存在",
                            }

                    except Exception as e:
                        analysis["data_coverage_analysis"][data_type] = {
                            "stats_available": False,
                            "error": str(e),
                        }
                        print(f"  {data_type}: 数据获取失败 - {e}")

            except Exception as e:
                analysis["data_coverage_analysis"]["general_error"] = str(e)

        except Exception as e:
            analysis["general_error"] = str(e)

        self.analysis_results["metadata_system_analysis"] = analysis
        return analysis

    def analyze_catalog_integration(self) -> dict[str, Any]:
        """分析CatalogService与元数据系统的集成状态"""
        print("\n=== 3. Catalog集成状态分析 ===")

        analysis = {"catalog_service_status": {}, "integration_points": {}, "data_consistency": {}}

        try:
            # 3.1 检查CatalogService状态
            print("\n3.1 检查CatalogService状态...")
            try:
                # 测试快照构建
                snapshot = self.catalog_service.build_snapshot()
                if snapshot:
                    analysis["catalog_service_status"] = {
                        "snapshot_build_success": True,
                        "total_entries": len(snapshot.entries),
                        "data_types_found": list(
                            set(entry.data_type for entry in snapshot.entries.values())
                        ),
                    }
                    print(f"  快照构建成功: {len(snapshot.entries)} 个条目")
                else:
                    analysis["catalog_service_status"] = {
                        "snapshot_build_success": False,
                        "reason": "快照为空",
                    }

            except Exception as e:
                analysis["catalog_service_status"] = {
                    "snapshot_build_success": False,
                    "error": str(e),
                }
                print(f"  CatalogService测试失败: {e}")

            # 3.2 检查集成点
            print("\n3.2 检查集成点...")
            try:
                # 检查GapAnalysisService是否使用CatalogService
                if hasattr(self.gap_service, "catalog_service"):
                    analysis["integration_points"]["gap_service_uses_catalog"] = True
                    print("  GapAnalysisService已集成CatalogService")
                else:
                    analysis["integration_points"]["gap_service_uses_catalog"] = False
                    print("  GapAnalysisService未集成CatalogService")

                # 检查UI服务是否使用Catalog架构
                analysis["integration_points"]["ui_catalog_integration"] = "需要在UI层面检查"

            except Exception as e:
                analysis["integration_points"]["error"] = str(e)

            # 3.3 数据一致性检查
            print("\n3.3 数据一致性检查...")
            try:
                # 比较Catalog和元数据管理器的数据
                for data_type in ["stock", "fund"]:
                    try:
                        # 从Catalog获取覆盖信息
                        catalog_coverage = self.catalog_service.get_data_type_coverage(data_type)

                        # 从元数据管理器获取信息
                        manager = self.meta_factory.get_manager(data_type)
                        meta_stats = (
                            manager.get_summary_statistics()
                            if hasattr(manager, "get_summary_statistics")
                            else {}
                        )

                        # 统计 Catalog 和 Meta 文件数量，避免行过长
                        catalog_files = (
                            len(catalog_coverage.get("files", [])) if catalog_coverage else 0
                        )
                        meta_files = meta_stats.get("file_count", 0)

                        analysis["data_consistency"][data_type] = {
                            "catalog_coverage": {
                                "available": catalog_coverage is not None,
                                "file_count": catalog_files,
                            },
                            "metadata_stats": {
                                "available": bool(meta_files or meta_stats),
                                "file_count": meta_files,
                            },
                        }

                        print(f"  {data_type}: Catalog={catalog_files}文件, Meta={meta_files}文件")

                    except Exception as e:
                        analysis["data_consistency"][data_type] = {"error": str(e)}

            except Exception as e:
                analysis["data_consistency"]["general_error"] = str(e)

        except Exception as e:
            analysis["general_error"] = str(e)

        self.analysis_results["catalog_integration_analysis"] = analysis
        return analysis

    def analyze_data_sync_effectiveness(self) -> dict[str, Any]:
        """分析数据同步机制的有效性"""
        print("\n=== 4. 数据同步机制分析 ===")

        analysis = {"sync_mechanisms": {}, "effectiveness_assessment": {}, "performance_impact": {}}

        try:
            # 4.1 检查同步机制
            print("\n4.1 检查数据同步机制...")

            # 检查是否存在自动同步功能
            sync_mechanisms = []

            # 检查CatalogRefreshService
            try:
                import importlib.util

                # 检查模块是否存在，但不实际导入
                spec = importlib.util.find_spec("core.data.catalog_refresh_service")
                if spec is not None:
                    from core.data.catalog_refresh_service import (
                        CatalogRefreshService,  # noqa: F401
                    )

                    sync_mechanisms.append("CatalogRefreshService")
                    analysis["sync_mechanisms"]["catalog_refresh"] = {"available": True}
                    print("  CatalogRefreshService: 可用")
                else:
                    analysis["sync_mechanisms"]["catalog_refresh"] = {
                        "available": False,
                        "reason": "ModuleNotFound",
                    }
                    print("  CatalogRefreshService: 不可用")
            except ImportError:
                analysis["sync_mechanisms"]["catalog_refresh"] = {
                    "available": False,
                    "reason": "ImportError",
                }
                print("  CatalogRefreshService: 不可用")

            # 检查元数据管理器的自动更新功能
            try:
                manager = self.meta_factory.get_manager("stock")
                if hasattr(manager, "auto_update") and manager.get_config_value(
                    "auto_update", False
                ):
                    sync_mechanisms.append("MetaManager AutoUpdate")
                    analysis["sync_mechanisms"]["meta_auto_update"] = {"available": True}
                    print("  元数据管理器自动更新: 启用")
                else:
                    analysis["sync_mechanisms"]["meta_auto_update"] = {"available": False}
                    print("  元数据管理器自动更新: 未启用")
            except Exception as e:
                analysis["sync_mechanisms"]["meta_auto_update"] = {
                    "available": False,
                    "error": str(e),
                }

            analysis["sync_mechanisms"]["available_mechanisms"] = sync_mechanisms

            # 4.2 评估有效性
            print("\n4.2 评估同步有效性...")

            if len(sync_mechanisms) > 0:
                analysis["effectiveness_assessment"]["overall"] = "partial"
                analysis["effectiveness_assessment"]["mechanisms_count"] = len(sync_mechanisms)
                print(f"  发现 {len(sync_mechanisms)} 个同步机制")
            else:
                analysis["effectiveness_assessment"]["overall"] = "poor"
                analysis["effectiveness_assessment"]["mechanisms_count"] = 0
                print("  未发现有效的同步机制")

            # 4.3 性能影响评估
            print("\n4.3 性能影响评估...")

            # 检查缓存配置
            cache_configs = {}
            try:
                manager = self.meta_factory.get_manager("stock")
                cache_configs["meta_manager"] = {
                    "cache_enabled": manager.get_config_value("enable_cache", True),
                    "cache_ttl": manager.get_config_value("cache_ttl_hours", 24),
                }
            except Exception as e:
                cache_configs["meta_manager"] = {"error": str(e)}

            try:
                # 检查GapAnalysisService缓存
                cache_configs["gap_service"] = {
                    "cache_ttl_minutes": self.gap_service.get_config_value(
                        "gap_analysis.cache_ttl_minutes", 30
                    )
                }
            except Exception as e:
                cache_configs["gap_service"] = {"error": str(e)}

            analysis["performance_impact"]["cache_configurations"] = cache_configs
            print(f"  缓存配置: {len(cache_configs)} 个服务")

        except Exception as e:
            analysis["general_error"] = str(e)

        self.analysis_results["data_sync_analysis"] = analysis
        return analysis

    def generate_recommendations(self) -> list[str]:
        """基于分析结果生成建议"""
        print("\n=== 5. 生成建议 ===")

        recommendations = []

        # 基于基准计算分析的建议
        baseline_analysis = self.analysis_results.get("baseline_calculation_analysis", {})
        if "value_attribute_error" in baseline_analysis.get("root_cause_analysis", {}):
            recommendations.append(
                "🔧 修复数据类型转换错误：在gap_analysis_service.py中，"
                "BaselineDataType应该直接使用DataType，而不是重命名导入"
            )

        # 基于元数据系统分析的建议
        meta_analysis = self.analysis_results.get("metadata_system_analysis", {})
        meta_managers = meta_analysis.get("meta_managers_status", {})
        failed_managers = [
            dt for dt, status in meta_managers.items() if not status.get("creation_success", False)
        ]
        if failed_managers:
            recommendations.append(
                f"🔧 修复元数据管理器：以下数据类型的管理器创建失败: {', '.join(failed_managers)}"
            )

        # 基于集成分析的建议
        integration_analysis = self.analysis_results.get("catalog_integration_analysis", {})
        if not integration_analysis.get("integration_points", {}).get(
            "gap_service_uses_catalog", False
        ):
            recommendations.append(
                "🔄 完善Catalog集成：GapAnalysisService应该完全使用CatalogService，"
                "而不是降级到文件系统扫描"
            )

        # 基于同步分析的建议
        sync_analysis = self.analysis_results.get("data_sync_analysis", {})
        if sync_analysis.get("effectiveness_assessment", {}).get("overall") == "poor":
            recommendations.append(
                "⚡ 改进同步机制：当前缺乏有效的数据同步机制，建议启用CatalogRefreshService"
                "和元数据自动更新"
            )

        # 通用建议
        recommendations.extend(
            [
                "📊 统一数据源：建议完全迁移到Catalog架构，废弃传统的文件系统扫描方式",
                "🎯 简化架构：元数据系统与Catalog系统存在功能重叠，建议整合或明确分工",
                "🔍 加强监控：增加数据一致性检查和自动修复机制",
            ]
        )

        self.analysis_results["recommendations"] = recommendations

        for i, rec in enumerate(recommendations, 1):
            print(f"  {i}. {rec}")

        return recommendations

    def run_comprehensive_analysis(self) -> dict[str, Any]:
        """运行综合分析"""
        print("开始系统综合分析...")
        print(f"分析时间: {datetime.now()}")

        try:
            # 执行各项分析
            self.analyze_baseline_calculation_failure()
            self.analyze_metadata_system_status()
            self.analyze_catalog_integration()
            self.analyze_data_sync_effectiveness()
            self.generate_recommendations()

            # 生成总结
            print("\n=== 分析总结 ===")

            # 基准计算问题总结
            baseline_issues = len(
                self.analysis_results["baseline_calculation_analysis"].get("error_reproduction", {})
            )
            print(f"基准计算问题: {baseline_issues} 个数据类型存在错误")

            # 元数据系统状态总结
            meta_managers = self.analysis_results["metadata_system_analysis"].get(
                "meta_managers_status", {}
            )
            working_managers = sum(
                1 for status in meta_managers.values() if status.get("creation_success", False)
            )
            total_managers = len(meta_managers)
            print(f"元数据管理器状态: {working_managers}/{total_managers} 个管理器正常工作")

            # Catalog集成状态总结
            catalog_status = self.analysis_results["catalog_integration_analysis"].get(
                "catalog_service_status", {}
            )
            catalog_working = catalog_status.get("snapshot_build_success", False)
            print(f"Catalog服务状态: {'正常' if catalog_working else '异常'}")

            # 同步机制总结
            sync_mechanisms = len(
                self.analysis_results["data_sync_analysis"]
                .get("sync_mechanisms", {})
                .get("available_mechanisms", [])
            )
            print(f"数据同步机制: {sync_mechanisms} 个可用机制")

            print(f"\n生成建议数量: {len(self.analysis_results['recommendations'])}")

        except Exception as e:
            print(f"分析过程中发生错误: {e}")
            self.analysis_results["analysis_error"] = str(e)

        return self.analysis_results


def main():
    """主函数"""
    try:
        analyzer = SystemAnalyzer()
        results = analyzer.run_comprehensive_analysis()

        # 保存分析结果
        import json

        output_file = "/app/system_analysis_results.json"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2, default=str)

        print(f"\n分析结果已保存到: {output_file}")

    except Exception as e:
        print(f"分析失败: {e}")
        traceback.print_exc()
        return 1

    return 0


if __name__ == "__main__":
    exit(main())
