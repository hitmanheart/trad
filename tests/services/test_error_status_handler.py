#!/usr/bin/env python3
"""
ERROR状态处理服务测试用例

验证ERROR状态数据的统一处理机制：
1. 错误信息收集和分类
2. 错误统计和分析
3. 修复建议生成
4. 缓存机制
5. 不同数据类型的错误处理
"""

import sys
from datetime import datetime
from unittest.mock import Mock, patch

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from services.error_status_handler import (
    ErrorCategory,
    ErrorInfo,
    ErrorSeverity,
    ErrorStatistics,
    ErrorStatusHandler,
    RepairSuggestion,
    get_error_status_handler,
)
from trad_data.data_type_definitions import DataType
from trad_data.metadata.unified_data_meta_manager import UnifiedDataMetaManager


class TestErrorInfo:
    """测试ErrorInfo数据类"""

    def test_error_info_creation(self):
        """测试ErrorInfo创建"""
        error = ErrorInfo(
            error_id="test_error_001",
            data_type=DataType.STOCK,
            symbol="000001",
            category=ErrorCategory.FILE_CORRUPTION,
            severity=ErrorSeverity.HIGH,
            message="文件损坏",
            auto_fixable=True,
        )

        assert error.error_id == "test_error_001"
        assert error.data_type == DataType.STOCK
        assert error.symbol == "000001"
        assert error.category == ErrorCategory.FILE_CORRUPTION
        assert error.severity == ErrorSeverity.HIGH
        assert error.message == "文件损坏"
        assert error.auto_fixable is True
        assert error.timestamp is not None

    def test_error_info_auto_fields(self):
        """测试ErrorInfo自动字段"""
        error = ErrorInfo(
            error_id=None,  # 应该自动生成
            data_type=DataType.FUND,
            message="测试错误",
        )

        assert error.error_id is not None
        assert error.data_type.value in error.error_id
        assert error.timestamp is not None
        assert isinstance(error.timestamp, datetime)


class TestErrorStatistics:
    """测试ErrorStatistics数据类"""

    def test_statistics_initialization(self):
        """测试统计信息初始化"""
        stats = ErrorStatistics()

        assert stats.total_errors == 0
        assert stats.critical_count == 0
        assert stats.auto_fixable_count == 0
        assert len(stats.by_severity) == len(ErrorSeverity)
        assert len(stats.by_category) == len(ErrorCategory)
        assert isinstance(stats.by_data_type, dict)
        assert isinstance(stats.recent_errors, list)


class TestRepairSuggestion:
    """测试RepairSuggestion数据类"""

    def test_repair_suggestion_creation(self):
        """测试修复建议创建"""
        suggestion = RepairSuggestion(
            suggestion_id="repair_001",
            error_category=ErrorCategory.MISSING_FILES,
            title="补充缺失文件",
            description="下载缺失的数据文件",
            action_steps=["步骤1", "步骤2"],
            priority=ErrorSeverity.HIGH,
            auto_fixable=True,
            estimated_time_minutes=15,
        )

        assert suggestion.suggestion_id == "repair_001"
        assert suggestion.error_category == ErrorCategory.MISSING_FILES
        assert suggestion.title == "补充缺失文件"
        assert suggestion.auto_fixable is True
        assert suggestion.estimated_time_minutes == 15
        assert len(suggestion.action_steps) == 2


class TestErrorStatusHandler:
    """测试ErrorStatusHandler服务"""

    def setup_method(self):
        """测试前置设置"""
        self.handler = ErrorStatusHandler()

        # Mock MetaManagerFactory
        self.mock_meta_factory = Mock()
        self.handler.meta_factory = self.mock_meta_factory

        # Mock UnifiedDataMetaManager
        self.mock_manager = Mock(spec=UnifiedDataMetaManager)
        self.mock_meta_factory.get_manager.return_value = self.mock_manager

    def test_handler_initialization(self):
        """测试处理器初始化"""
        handler = ErrorStatusHandler()

        assert handler.logger is not None
        assert handler.meta_factory is not None
        assert isinstance(handler._error_cache, dict)
        assert isinstance(handler._cache_timestamp, dict)
        assert handler._cache_ttl_minutes > 0
        assert len(handler._error_classification_rules) > 0
        assert len(handler._repair_suggestion_templates) > 0

    def test_error_classification_rules(self):
        """测试错误分类规则"""
        rules = self.handler._error_classification_rules

        # 验证关键分类规则存在
        assert "corruption" in rules
        assert "missing" in rules
        assert "format" in rules
        assert "encoding" in rules
        assert "permission" in rules

        # 验证分类结果
        assert rules["corruption"] == ErrorCategory.FILE_CORRUPTION
        assert rules["missing"] == ErrorCategory.MISSING_FILES
        assert rules["format"] == ErrorCategory.DATA_FORMAT_ERROR

    def test_repair_suggestion_templates(self):
        """测试修复建议模板"""
        templates = self.handler._repair_suggestion_templates

        # 验证关键模板存在
        assert ErrorCategory.FILE_CORRUPTION in templates
        assert ErrorCategory.MISSING_FILES in templates
        assert ErrorCategory.DATA_FORMAT_ERROR in templates

        # 验证模板内容
        corruption_template = templates[ErrorCategory.FILE_CORRUPTION]
        assert corruption_template.auto_fixable is True
        assert corruption_template.priority == ErrorSeverity.HIGH
        assert len(corruption_template.action_steps) > 0

    def test_classify_error(self):
        """测试错误分类"""
        # 测试文件损坏分类
        category = self.handler._classify_error("File corruption detected", "corruption")
        assert category == ErrorCategory.FILE_CORRUPTION

        # 测试文件缺失分类
        category = self.handler._classify_error("File not found", "missing")
        assert category == ErrorCategory.MISSING_FILES

        # 测试格式错误分类
        category = self.handler._classify_error("Invalid data format", "format")
        assert category == ErrorCategory.DATA_FORMAT_ERROR

        # 测试未知错误分类
        category = self.handler._classify_error("Unknown error", "unknown")
        assert category == ErrorCategory.OTHER

    def test_determine_severity(self):
        """测试严重程度判断"""
        # 测试显式严重程度
        issue = {"severity": "critical"}
        severity = self.handler._determine_severity(issue, ErrorCategory.OTHER)
        assert severity == ErrorSeverity.CRITICAL

        # 测试基于类别的严重程度
        issue = {}
        severity = self.handler._determine_severity(issue, ErrorCategory.FILE_CORRUPTION)
        assert severity == ErrorSeverity.HIGH

        severity = self.handler._determine_severity(issue, ErrorCategory.SYSTEM_ERROR)
        assert severity == ErrorSeverity.CRITICAL

        severity = self.handler._determine_severity(issue, ErrorCategory.VALIDATION_ERROR)
        assert severity == ErrorSeverity.LOW

    def test_convert_to_error_info(self):
        """测试转换为ErrorInfo对象"""
        issue = {
            "id": "test_error_001",
            "symbol": "000001",
            "message": "File corruption detected",
            "type": "corruption",
            "details": {"file_path": "/path/to/file"},
            "file_path": "/path/to/file",
            "timestamp": datetime.now().isoformat(),
        }

        error_info = self.handler._convert_to_error_info(issue, DataType.STOCK, "trace_001")

        assert error_info is not None
        assert error_info.error_id == "test_error_001"
        assert error_info.data_type == DataType.STOCK
        assert error_info.symbol == "000001"
        assert error_info.category == ErrorCategory.FILE_CORRUPTION
        assert error_info.severity == ErrorSeverity.HIGH
        assert error_info.auto_fixable is True
        assert error_info.trace_id == "trace_001"

    def test_generate_error_statistics(self):
        """测试生成错误统计"""
        errors = [
            ErrorInfo(
                error_id="error_001",
                data_type=DataType.STOCK,
                category=ErrorCategory.FILE_CORRUPTION,
                severity=ErrorSeverity.CRITICAL,
                message="Critical error",
                auto_fixable=True,
            ),
            ErrorInfo(
                error_id="error_002",
                data_type=DataType.FUND,
                category=ErrorCategory.MISSING_FILES,
                severity=ErrorSeverity.HIGH,
                message="High error",
                auto_fixable=True,
            ),
            ErrorInfo(
                error_id="error_003",
                data_type=DataType.STOCK,
                category=ErrorCategory.DATA_FORMAT_ERROR,
                severity=ErrorSeverity.MEDIUM,
                message="Medium error",
                auto_fixable=False,
            ),
        ]

        stats = self.handler._generate_error_statistics(errors)

        assert stats.total_errors == 3
        assert stats.critical_count == 1
        assert stats.auto_fixable_count == 2
        assert stats.by_severity[ErrorSeverity.CRITICAL] == 1
        assert stats.by_severity[ErrorSeverity.HIGH] == 1
        assert stats.by_severity[ErrorSeverity.MEDIUM] == 1
        assert stats.by_category[ErrorCategory.FILE_CORRUPTION] == 1
        assert stats.by_category[ErrorCategory.MISSING_FILES] == 1
        assert stats.by_data_type[DataType.STOCK] == 2
        assert stats.by_data_type[DataType.FUND] == 1
        assert len(stats.recent_errors) == 3

    def test_generate_repair_suggestions(self):
        """测试生成修复建议"""
        errors = [
            ErrorInfo(
                error_id="error_001",
                data_type=DataType.STOCK,
                category=ErrorCategory.FILE_CORRUPTION,
                severity=ErrorSeverity.HIGH,
                message="File corrupted",
            ),
            ErrorInfo(
                error_id="error_002",
                data_type=DataType.STOCK,
                category=ErrorCategory.FILE_CORRUPTION,
                severity=ErrorSeverity.HIGH,
                message="Another file corrupted",
            ),
            ErrorInfo(
                error_id="error_003",
                data_type=DataType.FUND,
                category=ErrorCategory.MISSING_FILES,
                severity=ErrorSeverity.HIGH,
                message="File missing",
            ),
        ]

        suggestions = self.handler._generate_repair_suggestions(errors)

        assert len(suggestions) == 2  # 两种错误类别

        # 验证建议按优先级排序
        assert all(
            suggestions[i].priority.value <= suggestions[i + 1].priority.value
            for i in range(len(suggestions) - 1)
        )

        # 验证建议内容
        corruption_suggestion = next(
            s for s in suggestions if s.error_category == ErrorCategory.FILE_CORRUPTION
        )
        assert "2个错误" in corruption_suggestion.title
        assert DataType.STOCK in corruption_suggestion.affected_data_types

    @patch("services.error_status_handler.generate_trace_id")
    def test_analyze_error_status_success(self, mock_trace_id):
        """测试错误状态分析成功场景"""
        mock_trace_id.return_value = "trace_001"

        # Mock manager返回错误数据
        self.mock_manager.handle_error_status_data.return_value = {
            "error_issues": [
                {
                    "id": "error_001",
                    "message": "File corruption detected",
                    "type": "corruption",
                    "symbol": "000001",
                    "timestamp": datetime.now().isoformat(),
                }
            ]
        }

        result = self.handler.analyze_error_status(data_types=[DataType.STOCK], symbols=["000001"])

        assert result["status"] == "success"
        assert result["total_errors"] == 1
        assert len(result["errors"]) == 1
        assert result["statistics"].total_errors == 1
        assert len(result["repair_suggestions"]) > 0
        assert result["trace_id"] == "trace_001"

    def test_analyze_error_status_no_unified_manager(self):
        """测试非统一管理器场景"""
        # Mock返回非统一管理器
        self.mock_meta_factory.get_manager.return_value = Mock()

        result = self.handler.analyze_error_status(data_types=[DataType.STOCK])

        assert result["status"] == "success"
        assert result["total_errors"] == 0

    def test_analyze_error_status_with_exception(self):
        """测试分析过程中出现异常"""
        # Mock manager抛出异常
        self.mock_manager.handle_error_status_data.side_effect = Exception("测试异常")

        result = self.handler.analyze_error_status(data_types=[DataType.STOCK])

        assert result["status"] == "success"  # 应该继续处理，创建系统错误
        assert result["total_errors"] == 1
        assert result["errors"][0].category == ErrorCategory.SYSTEM_ERROR

    def test_cache_mechanism(self):
        """测试缓存机制"""
        # 第一次调用
        self.mock_manager.handle_error_status_data.return_value = {"error_issues": []}

        errors1 = self.handler._collect_errors_for_data_type(
            DataType.STOCK, ["000001"], False, "trace_001"
        )

        # 第二次调用应该使用缓存
        errors2 = self.handler._collect_errors_for_data_type(
            DataType.STOCK, ["000001"], False, "trace_002"
        )

        # 验证只调用了一次manager
        assert self.mock_manager.handle_error_status_data.call_count == 1
        assert errors1 == errors2

    def test_cache_force_refresh(self):
        """测试强制刷新缓存"""
        self.mock_manager.handle_error_status_data.return_value = {"error_issues": []}

        # 第一次调用
        self.handler._collect_errors_for_data_type(DataType.STOCK, ["000001"], False, "trace_001")

        # 强制刷新
        self.handler._collect_errors_for_data_type(DataType.STOCK, ["000001"], True, "trace_002")

        # 验证调用了两次manager
        assert self.mock_manager.handle_error_status_data.call_count == 2

    def test_get_error_summary(self):
        """测试获取错误摘要"""
        # Mock分析结果
        with patch.object(self.handler, "analyze_error_status") as mock_analyze:
            mock_stats = ErrorStatistics()
            mock_stats.total_errors = 5
            mock_stats.critical_count = 2
            mock_stats.auto_fixable_count = 3
            mock_stats.by_category = {
                ErrorCategory.FILE_CORRUPTION: 3,
                ErrorCategory.MISSING_FILES: 2,
            }
            mock_stats.by_data_type = {DataType.STOCK: 3, DataType.FUND: 2}

            mock_analyze.return_value = {"status": "success", "statistics": mock_stats}

            summary = self.handler.get_error_summary([DataType.STOCK])

            assert summary["status"] == "success"
            assert summary["total_errors"] == 5
            assert summary["critical_errors"] == 2
            assert summary["auto_fixable_errors"] == 3
            assert summary["has_critical_errors"] is True
            assert len(summary["top_categories"]) <= 5
            assert DataType.STOCK in summary["affected_data_types"]

    def test_clear_error_cache(self):
        """测试清空缓存"""
        # 添加一些缓存数据
        self.handler._error_cache["test_key"] = []
        self.handler._cache_timestamp["test_key"] = datetime.now()

        # 清空缓存
        self.handler.clear_error_cache()

        assert len(self.handler._error_cache) == 0
        assert len(self.handler._cache_timestamp) == 0


class TestSingletonPattern:
    """测试单例模式"""

    def test_singleton_instance(self):
        """测试单例实例"""
        handler1 = get_error_status_handler()
        handler2 = get_error_status_handler()

        assert handler1 is handler2
        assert isinstance(handler1, ErrorStatusHandler)


class TestIntegrationScenarios:
    """测试集成场景"""

    def setup_method(self):
        """测试前置设置"""
        self.handler = ErrorStatusHandler()

        # 清空单例缓存以避免测试间干扰
        self.handler.clear_error_cache()

    @patch("services.error_status_handler.MetaManagerFactory")
    def test_multiple_data_types_analysis(self, mock_factory_class):
        """测试多数据类型错误分析"""
        # Mock factory和managers
        mock_factory = Mock()
        mock_factory_class.return_value = mock_factory

        mock_stock_manager = Mock(spec=UnifiedDataMetaManager)
        mock_fund_manager = Mock(spec=UnifiedDataMetaManager)

        def get_manager_side_effect(data_type):
            if data_type == DataType.STOCK:
                return mock_stock_manager
            elif data_type == DataType.FUND:
                return mock_fund_manager
            return Mock()

        mock_factory.get_manager.side_effect = get_manager_side_effect

        # Mock返回数据
        mock_stock_manager.handle_error_status_data.return_value = {
            "error_issues": [
                {
                    "id": "stock_error_001",
                    "message": "Stock file corruption",
                    "type": "corruption",
                    "symbol": "000001",
                }
            ]
        }

        mock_fund_manager.handle_error_status_data.return_value = {
            "error_issues": [
                {
                    "id": "fund_error_001",
                    "message": "Fund file missing",
                    "type": "missing",
                    "symbol": "110001",
                }
            ]
        }

        # 重新创建handler以使用mock factory
        handler = ErrorStatusHandler()

        result = handler.analyze_error_status(data_types=[DataType.STOCK, DataType.FUND])

        assert result["status"] == "success"
        assert result["total_errors"] == 2

        # 验证错误来自不同数据类型
        stock_errors = [e for e in result["errors"] if e.data_type == DataType.STOCK]
        fund_errors = [e for e in result["errors"] if e.data_type == DataType.FUND]

        assert len(stock_errors) == 1
        assert len(fund_errors) == 1
        assert stock_errors[0].category == ErrorCategory.FILE_CORRUPTION
        assert fund_errors[0].category == ErrorCategory.MISSING_FILES

    def test_error_priority_handling(self):
        """测试错误优先级处理"""
        errors = [
            ErrorInfo(
                error_id="low_error",
                data_type=DataType.STOCK,
                category=ErrorCategory.VALIDATION_ERROR,
                severity=ErrorSeverity.LOW,
                message="Low priority error",
            ),
            ErrorInfo(
                error_id="critical_error",
                data_type=DataType.STOCK,
                category=ErrorCategory.SYSTEM_ERROR,
                severity=ErrorSeverity.CRITICAL,
                message="Critical error",
            ),
            ErrorInfo(
                error_id="high_error",
                data_type=DataType.STOCK,
                category=ErrorCategory.FILE_CORRUPTION,
                severity=ErrorSeverity.HIGH,
                message="High priority error",
            ),
        ]

        suggestions = self.handler._generate_repair_suggestions(errors)

        # 验证建议按优先级排序（CRITICAL > HIGH > LOW）
        priorities = [s.priority for s in suggestions]
        expected_order = [ErrorSeverity.CRITICAL, ErrorSeverity.HIGH, ErrorSeverity.LOW]

        # 过滤出实际存在的优先级
        actual_priorities = [p for p in expected_order if p in priorities]

        for i in range(len(actual_priorities) - 1):
            current_idx = priorities.index(actual_priorities[i])
            next_idx = priorities.index(actual_priorities[i + 1])
            assert current_idx < next_idx, f"优先级排序错误: {priorities}"
