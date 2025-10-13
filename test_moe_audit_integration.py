#!/usr/bin/env python3
"""MoE审计机制优化集成测试脚本"""

import sys
import traceback
from datetime import datetime, timedelta


def test_moe_coordinator_enhanced_logging():
    """测试MoE协调器增强日志功能"""
    print("测试MoE协调器增强日志功能...")
    try:
        from strategies.moe.moe_coordinator import MoECoordinator

        # 创建MoE协调器实例
        coordinator = MoECoordinator(enable_audit=True)

        # 检查是否有增强的日志方法
        assert hasattr(coordinator, "_log_decision_enhanced"), "缺少_log_decision_enhanced方法"
        assert hasattr(coordinator, "_get_aggregated_feature_importance"), \
            "缺少_get_aggregated_feature_importance方法"

        print("✓ MoE协调器增强日志功能测试通过")
        return True
    except Exception as e:
        print(f"✗ MoE协调器增强日志功能测试失败: {e}")
        traceback.print_exc()
        return False

def test_audit_logger_query_functionality():
    """测试审计日志查询功能"""
    print("测试审计日志查询功能...")
    try:
        from zservices.monitoring.logging.audit_logger import AuditLogger

        # 创建审计日志器实例
        audit_logger = AuditLogger()

        # 检查是否有查询方法
        assert hasattr(audit_logger, "query_moe_decisions"), "缺少query_moe_decisions方法"
        assert hasattr(audit_logger, "_get_log_files"), "缺少_get_log_files辅助方法"
        assert hasattr(audit_logger, "_matches_filters"), "缺少_matches_filters辅助方法"

        # 测试查询方法调用
        result = audit_logger.query_moe_decisions(
            trace_id="test_trace",
            start_time=datetime.now() - timedelta(days=1),
            end_time=datetime.now(),
            decision_type="moe_decision",
        )

        assert isinstance(result, list), "查询结果应该是列表类型"

        print("✓ 审计日志查询功能测试通过")
        return True
    except Exception as e:
        print(f"✗ 审计日志查询功能测试失败: {e}")
        traceback.print_exc()
        return False

def test_feedback_analyzer_moe_trends():
    """测试反馈分析器MoE趋势分析功能"""
    print("测试反馈分析器MoE趋势分析功能...")
    try:
        from zcore.algorithms.evaluation.feedback_analyzer import FeedbackAnalyzer

        # 创建反馈分析器实例
        analyzer = FeedbackAnalyzer()

        # 检查是否有MoE专用分析方法
        assert hasattr(analyzer, "analyze_moe_performance_trends"), \
            "缺少analyze_moe_performance_trends方法"
        assert hasattr(analyzer, "extract_gating_decisions"), \
            "缺少extract_gating_decisions方法"
        assert hasattr(analyzer, "_calculate_expert_usage"), \
            "缺少_calculate_expert_usage辅助方法"
        assert hasattr(analyzer, "_calculate_accuracy_trend"), \
            "缺少_calculate_accuracy_trend辅助方法"
        assert hasattr(analyzer, "_track_feature_importance_changes"), \
            "缺少_track_feature_importance_changes辅助方法"

        # 测试MoE性能趋势分析
        result = analyzer.analyze_moe_performance_trends(time_window=timedelta(days=7))

        assert isinstance(result, dict), "分析结果应该是字典类型"
        assert "expert_usage_frequency" in result, "结果应包含专家使用频率"
        assert "decision_accuracy_trend" in result, "结果应包含决策准确性趋势"
        assert "feature_importance_evolution" in result, "结果应包含特征重要性变化"
        assert "summary" in result, "结果应包含摘要信息"

        print("✓ 反馈分析器MoE趋势分析功能测试通过")
        return True
    except Exception as e:
        print(f"✗ 反馈分析器MoE趋势分析功能测试失败: {e}")
        traceback.print_exc()
        return False

def test_integration_workflow():
    """测试完整的集成工作流"""
    print("测试完整的集成工作流...")
    try:
        from datetime import datetime, timedelta

        from zcore.algorithms.evaluation.feedback_analyzer import FeedbackAnalyzer
        from zservices.monitoring.logging.audit_logger import AuditLogger

        # 创建各组件实例
        # coordinator = MoECoordinator(enable_audit=True)  # 未使用变量，已注释
        audit_logger = AuditLogger()
        analyzer = FeedbackAnalyzer()

        # 模拟工作流：决策 -> 审计 -> 分析
        print("  - 模拟MoE决策审计流程...")

        # 测试审计日志查询
        _decisions = audit_logger.query_moe_decisions(
            start_time=datetime.now() - timedelta(hours=1),
            end_time=datetime.now(),
        )

        # 测试性能趋势分析
        _trends = analyzer.analyze_moe_performance_trends(time_window=timedelta(days=1))

        print("✓ 完整集成工作流测试通过")
        return True
    except Exception as e:
        print(f"✗ 完整集成工作流测试失败: {e}")
        traceback.print_exc()
        return False

def main():
    """主测试函数"""
    print("开始MoE审计机制优化集成测试...")
    print("=" * 60)

    tests = [
        test_moe_coordinator_enhanced_logging,
        test_audit_logger_query_functionality,
        test_feedback_analyzer_moe_trends,
        test_integration_workflow,
    ]

    passed = 0
    total = len(tests)

    for test in tests:
        if test():
            passed += 1
        print()

    print("=" * 60)
    print(f"测试结果: {passed}/{total} 通过")

    if passed == total:
        print("🎉 所有MoE审计机制优化功能测试通过！")
        return 0
    print("❌ 部分测试失败，请检查实现")
    return 1

if __name__ == "__main__":
    sys.exit(main())
