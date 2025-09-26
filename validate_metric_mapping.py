#!/usr/bin/env python3
"""
验证MetricType映射表与PerformanceMetrics字段定义的一致性

检查项目：
1. METRIC_TYPE_FIELD_MAP中的所有字段是否在PerformanceMetrics中存在
2. PerformanceMetrics中的所有字段是否在METRIC_TYPE_FIELD_MAP中被映射
3. 字段类型是否匹配
4. 映射表的完整性和唯一性
"""

from dataclasses import fields
from typing import get_type_hints

from contracts.unified_evaluator_schema import METRIC_TYPE_FIELD_MAP, PerformanceMetrics


def validate_metric_mapping() -> dict[str, list[str]]:
    """验证MetricType映射表与PerformanceMetrics字段定义的一致性
    
    Returns:
        包含验证结果的字典，键为问题类型，值为问题列表
    """
    issues = {
        "missing_in_dataclass": [],
        "missing_in_mapping": [],
        "type_mismatches": [],
        "duplicate_fields": [],
        "mapping_completeness": []
    }
    
    # 获取PerformanceMetrics的所有字段
    dataclass_fields = {field.name: field.type for field in fields(PerformanceMetrics)}
    
    # 获取映射表中的所有字段
    mapped_fields = set()
    field_to_metric_type = {}
    
    for metric_type, field_names in METRIC_TYPE_FIELD_MAP.items():
        for field_name in field_names:
            if field_name in mapped_fields:
                issues["duplicate_fields"].append(
                    f"字段 '{field_name}' 在多个MetricType中重复映射"
                )
            mapped_fields.add(field_name)
            field_to_metric_type[field_name] = metric_type
    
    # 检查映射表中的字段是否在数据类中存在
    for field_name in mapped_fields:
        if field_name not in dataclass_fields:
            issues["missing_in_dataclass"].append(
                f"映射表中的字段 '{field_name}' 在PerformanceMetrics中不存在"
            )
    
    # 检查数据类中的字段是否在映射表中被映射
    for field_name in dataclass_fields:
        if field_name not in mapped_fields:
            issues["missing_in_mapping"].append(
                f"PerformanceMetrics中的字段 '{field_name}' 未在METRIC_TYPE_FIELD_MAP中映射"
            )
    
    # 检查字段类型一致性（基本检查）
    type_hints = get_type_hints(PerformanceMetrics)
    for field_name in mapped_fields:
        if field_name in dataclass_fields and field_name in type_hints:
            expected_type = type_hints[field_name]
            # 简单的类型检查：确保是数值类型
            if expected_type not in (int, float):
                issues["type_mismatches"].append(
                    f"字段 '{field_name}' 的类型 {expected_type} 不是预期的数值类型"
                )
    
    # 检查映射完整性统计
    total_dataclass_fields = len(dataclass_fields)
    total_mapped_fields = len(mapped_fields)
    coverage_percentage = (total_mapped_fields / total_dataclass_fields * 100) if total_dataclass_fields > 0 else 0
    
    issues["mapping_completeness"].append(
        f"映射覆盖率: {coverage_percentage:.1f}% ({total_mapped_fields}/{total_dataclass_fields})"
    )
    
    return issues


def print_validation_results(issues: dict[str, list[str]]) -> bool:
    """打印验证结果
    
    Returns:
        True if no issues found, False otherwise
    """
    has_issues = False
    
    print("=== MetricType映射表一致性验证结果 ===\n")
    
    for issue_type, issue_list in issues.items():
        if issue_type == "mapping_completeness":
            print("📊 映射完整性:")
            for issue in issue_list:
                print(f"   {issue}")
            print()
            continue
            
        if issue_list:
            has_issues = True
            type_names = {
                "missing_in_dataclass": "❌ 映射表中存在但数据类中缺失的字段",
                "missing_in_mapping": "❌ 数据类中存在但映射表中缺失的字段", 
                "type_mismatches": "⚠️  类型不匹配的字段",
                "duplicate_fields": "❌ 重复映射的字段"
            }
            
            print(f"{type_names.get(issue_type, issue_type)}:")
            for issue in issue_list:
                print(f"   {issue}")
            print()
    
    if not has_issues:
        print("✅ 所有检查通过！MetricType映射表与PerformanceMetrics字段定义完全一致。")
    else:
        print("❌ 发现一致性问题，需要修复后才能确保MetricType分类功能正常工作。")
    
    return not has_issues


if __name__ == "__main__":
    issues = validate_metric_mapping()
    is_valid = print_validation_results(issues)
    
    if not is_valid:
        exit(1)
    else:
        print("\n🎉 验证完成：MetricType集成状态良好！")