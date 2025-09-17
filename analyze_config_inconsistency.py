#!/usr/bin/env python3
"""
配置不一致性分析脚本

分析DataTypeConfigManager和MetadataConfig之间的不一致问题，
并生成统一配置方案。
"""

import logging

from core.config.data_type_config_manager import data_type_config_manager
from trad_data.data_type_definitions import DataType
from trad_data.metadata.metadata_config import DATA_TYPE_CONFIGS

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def analyze_config_inconsistency():
    """分析配置不一致性"""
    print("=== 配置不一致性分析 ===")

    # 1. 获取DataTypeConfigManager的配置
    dtcm_mappings = data_type_config_manager.get_all_mappings()
    dtcm_catalog_strings = set()
    dtcm_data_types = set()

    print("\n1. DataTypeConfigManager配置:")
    for data_type, mapping in dtcm_mappings.items():
        print(f"  {data_type.name} -> {mapping.catalog_string} ({mapping.display_name})")
        dtcm_catalog_strings.add(mapping.catalog_string)
        dtcm_data_types.add(data_type.name)

    # 2. 获取MetadataConfig的配置
    metadata_types = set(DATA_TYPE_CONFIGS.keys())

    print("\n2. MetadataConfig配置:")
    for data_type in sorted(metadata_types):
        config = DATA_TYPE_CONFIGS[data_type]
        print(f"  {data_type} -> {config['display_name']}")

    # 3. 分析差异
    print("\n3. 配置差异分析:")

    # 3.1 catalog_string在MetadataConfig中存在但在DataTypeConfigManager中不存在
    missing_in_dtcm = metadata_types - dtcm_catalog_strings
    if missing_in_dtcm:
        print(f"  ❌ MetadataConfig中存在但DataTypeConfigManager中缺失的类型: {missing_in_dtcm}")

    # 3.2 catalog_string在DataTypeConfigManager中存在但在MetadataConfig中不存在
    missing_in_metadata = dtcm_catalog_strings - metadata_types
    if missing_in_metadata:
        print(
            f"  ❌ DataTypeConfigManager中存在但MetadataConfig中缺失的类型: {missing_in_metadata}"
        )

    # 3.3 共同存在的类型
    common_types = dtcm_catalog_strings & metadata_types
    if common_types:
        print(f"  ✅ 两个配置中都存在的类型: {common_types}")

    # 4. 详细分析每个不一致的类型
    print("\n4. 详细不一致分析:")

    # 4.1 分析DataTypeConfigManager中的映射
    print("\n  4.1 DataTypeConfigManager映射分析:")
    catalog_to_enums = {}
    for data_type, mapping in dtcm_mappings.items():
        catalog_string = mapping.catalog_string
        if catalog_string not in catalog_to_enums:
            catalog_to_enums[catalog_string] = []
        catalog_to_enums[catalog_string].append(data_type.name)

    for catalog_string, enum_names in catalog_to_enums.items():
        metadata_exists = catalog_string in metadata_types
        status = "✅" if metadata_exists else "❌"
        print(f"    {status} {catalog_string}: {enum_names} (MetadataConfig: {metadata_exists})")

    # 4.2 分析MetadataConfig中独有的类型
    print("\n  4.2 MetadataConfig独有类型分析:")
    for metadata_type in sorted(missing_in_dtcm):
        config = DATA_TYPE_CONFIGS[metadata_type]
        print(
            f"    ❌ {metadata_type}: {config['display_name']} - 需要在DataTypeConfigManager中添加"
        )

    return {
        "dtcm_catalog_strings": dtcm_catalog_strings,
        "metadata_types": metadata_types,
        "missing_in_dtcm": missing_in_dtcm,
        "missing_in_metadata": missing_in_metadata,
        "common_types": common_types,
        "catalog_to_enums": catalog_to_enums,
    }


def generate_unification_plan(analysis_result: dict) -> dict:
    """生成统一配置方案"""
    print("\n=== 统一配置方案 ===")

    missing_in_dtcm = analysis_result["missing_in_dtcm"]
    missing_in_metadata = analysis_result["missing_in_metadata"]

    plan = {
        "add_to_dtcm": [],
        "add_to_metadata": [],
        "enum_additions_needed": [],
        "recommendations": [],
    }

    # 1. 需要添加到DataTypeConfigManager的类型
    print("\n1. 需要添加到DataTypeConfigManager的类型:")
    for metadata_type in sorted(missing_in_dtcm):
        config = DATA_TYPE_CONFIGS[metadata_type]

        # 检查是否需要新增枚举
        enum_name = metadata_type.upper().replace("_", "_")
        try:
            # 尝试获取对应的枚举
            data_type_enum = getattr(DataType, enum_name, None)
            if data_type_enum is None:
                # 尝试其他可能的命名方式
                possible_names = [
                    metadata_type.upper(),
                    metadata_type.replace("_", "").upper(),
                    f"STOCK_{metadata_type.upper()}"
                    if "stock" in metadata_type
                    else metadata_type.upper(),
                ]

                found = False
                for possible_name in possible_names:
                    if hasattr(DataType, possible_name):
                        data_type_enum = getattr(DataType, possible_name)
                        found = True
                        break

                if not found:
                    plan["enum_additions_needed"].append(
                        {
                            "enum_name": enum_name,
                            "metadata_type": metadata_type,
                            "display_name": config["display_name"],
                        }
                    )
                    print(f"    ❌ {metadata_type}: 需要新增枚举 DataType.{enum_name}")
                    continue

            plan["add_to_dtcm"].append(
                {
                    "enum_type": data_type_enum or f"DataType.{enum_name}",
                    "catalog_string": metadata_type,
                    "display_name": config["display_name"],
                    "description": config["description"],
                }
            )
            print(
                f"    ✅ {metadata_type}: 映射到 "
                f"DataType.{enum_name if data_type_enum is None else data_type_enum.name}"
            )

        except Exception as e:
            print(f"    ❌ {metadata_type}: 分析失败 - {e}")

    # 2. 需要添加到MetadataConfig的类型
    print("\n2. 需要添加到MetadataConfig的类型:")
    for catalog_string in sorted(missing_in_metadata):
        plan["add_to_metadata"].append({"catalog_string": catalog_string, "needs_config": True})
        print(f"    ❌ {catalog_string}: 需要在MetadataConfig中添加配置")

    # 3. 推荐方案
    print("\n3. 推荐统一方案:")
    recommendations = [
        "优先保持DataTypeConfigManager作为主配置源，因为它有类型安全的枚举设计",
        "为MetadataConfig中独有的类型在DataType枚举中添加对应项",
        "在DataTypeConfigManager中添加缺失类型的映射配置",
        "建立配置同步验证机制，确保两个配置保持一致",
        "考虑将MetadataConfig重构为基于DataType枚举的配置",
    ]

    for i, rec in enumerate(recommendations, 1):
        print(f"    {i}. {rec}")
        plan["recommendations"].append(rec)

    return plan


def main():
    """主函数"""
    try:
        # 分析配置不一致性
        analysis_result = analyze_config_inconsistency()

        # 生成统一方案
        unification_plan = generate_unification_plan(analysis_result)

        # 输出总结
        print("\n=== 分析总结 ===")
        dtcm_count = len(analysis_result["dtcm_catalog_strings"])
        print(f"DataTypeConfigManager支持的catalog_string数量: {dtcm_count}")
        print(f"MetadataConfig支持的数据类型数量: {len(analysis_result['metadata_types'])}")
        print(f"需要添加到DataTypeConfigManager的类型: {len(unification_plan['add_to_dtcm'])}")
        print(f"需要添加到MetadataConfig的类型: {len(unification_plan['add_to_metadata'])}")
        print(f"需要新增的枚举类型: {len(unification_plan['enum_additions_needed'])}")

        if unification_plan["enum_additions_needed"]:
            print("\n需要新增的枚举类型:")
            for enum_info in unification_plan["enum_additions_needed"]:
                print(f"  - DataType.{enum_info['enum_name']} = '{enum_info['metadata_type']}'")

        return True

    except Exception as e:
        logger.error(f"分析过程中发生错误: {e}")
        return False


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
