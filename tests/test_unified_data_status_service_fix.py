"""测试UnifiedDataStatusService修复后的逻辑"""

from datetime import date, datetime, timedelta
from unittest.mock import Mock, patch

from services.unified_data_status_service import (
    DataStatusLevel,
    UnifiedDataStatusService,
)


class TestUnifiedDataStatusServiceFix:
    """测试数据状态服务修复后的逻辑"""

    def setup_method(self):
        """测试前置设置"""
        self.service = UnifiedDataStatusService()
        self.test_symbols = ["000001", "000002", "000858"]
        self.test_data_type = "stock"

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_generate_status_from_gaps_no_gaps_strict_validation_pass(self, mock_get_manager):
        """测试无缺口且严格验证通过的情况"""
        # Mock manager
        mock_manager = Mock()
        mock_manager.get_file_count.return_value = 3  # 100%覆盖率
        mock_manager.get_latest_data_date.return_value = date.today()  # 最新数据
        mock_get_manager.return_value = mock_manager

        # 测试无缺口情况
        gaps = []
        result = self.service._generate_status_from_gaps(
            gaps=gaps,
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            analysis_time=datetime.now(),
            enable_strict_validation=True,
        )

        assert result.status_level == DataStatusLevel.GOOD
        assert "数据完整且最新" in result.message

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_generate_status_from_gaps_no_gaps_strict_validation_fail_coverage(
        self, mock_get_manager
    ):
        """测试无缺口但覆盖率不足的情况"""
        # Mock manager - 覆盖率不足
        mock_manager = Mock()
        mock_manager.get_file_count.return_value = 2  # 67%覆盖率，低于80%
        mock_manager.get_latest_data_date.return_value = date.today()
        mock_get_manager.return_value = mock_manager

        gaps = []
        result = self.service._generate_status_from_gaps(
            gaps=gaps,
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            analysis_time=datetime.now(),
            enable_strict_validation=True,
        )

        assert result.status_level == DataStatusLevel.WARNING
        assert "数据覆盖率不足" in result.message
        assert "66.7%" in result.message
        assert "建议执行数据完整性检查" in result.recommended_action

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_generate_status_from_gaps_no_gaps_strict_validation_fail_outdated(
        self, mock_get_manager
    ):
        """测试无缺口但数据过期的情况"""
        # Mock manager - 数据过期
        mock_manager = Mock()
        mock_manager.get_file_count.return_value = 3  # 100%覆盖率
        mock_manager.get_latest_data_date.return_value = date.today() - timedelta(days=5)  # 5天前
        mock_get_manager.return_value = mock_manager

        gaps = []
        result = self.service._generate_status_from_gaps(
            gaps=gaps,
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            analysis_time=datetime.now(),
            enable_strict_validation=True,
        )

        assert result.status_level == DataStatusLevel.WARNING
        assert "数据过期5天" in result.message
        assert "建议执行数据完整性检查" in result.recommended_action

    def test_generate_status_from_gaps_no_gaps_compatibility_mode(self):
        """测试兼容模式（关闭严格验证）"""
        gaps = []
        result = self.service._generate_status_from_gaps(
            gaps=gaps,
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            analysis_time=datetime.now(),
            enable_strict_validation=False,
        )

        # 兼容模式应该保持原有逻辑
        assert result.status_level == DataStatusLevel.GOOD
        assert result.message == "数据完整且最新"
        assert result.recommended_action is None

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_validate_data_coverage_success(self, mock_get_manager):
        """测试数据覆盖率验证成功"""
        mock_manager = Mock()
        mock_manager.get_file_count.return_value = 3
        mock_manager.get_latest_data_date.return_value = date.today()
        mock_get_manager.return_value = mock_manager

        result = self.service._validate_data_coverage(self.test_symbols, self.test_data_type)

        assert result["is_valid"] is True
        assert "100.0%" in result["message"]
        assert "数据时效性良好" in result["message"]

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_validate_data_coverage_low_coverage(self, mock_get_manager):
        """测试覆盖率不足"""
        mock_manager = Mock()
        mock_manager.get_file_count.return_value = 1  # 33%覆盖率
        mock_manager.get_latest_data_date.return_value = date.today()
        mock_get_manager.return_value = mock_manager

        result = self.service._validate_data_coverage(self.test_symbols, self.test_data_type)

        assert result["is_valid"] is False
        assert "文件覆盖率33.3%" in result["message"]
        assert "低于" in result["message"]
        assert "阈值" in result["message"]
        assert "(1/3)" in result["message"]

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_validate_data_coverage_outdated_data(self, mock_get_manager):
        """测试数据过期"""
        mock_manager = Mock()
        mock_manager.get_file_count.return_value = 3
        mock_manager.get_latest_data_date.return_value = date.today() - timedelta(days=7)
        mock_get_manager.return_value = mock_manager

        result = self.service._validate_data_coverage(self.test_symbols, self.test_data_type)

        assert result["is_valid"] is False
        assert "数据过期7天" in result["message"]

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_validate_data_coverage_manager_not_found(self, mock_get_manager):
        """测试管理器获取失败"""
        mock_get_manager.return_value = None

        result = self.service._validate_data_coverage(self.test_symbols, self.test_data_type)

        assert result["is_valid"] is False
        assert "无法获取stock数据管理器" in result["message"]

    @patch("services.unified_data_status_service.MetaManagerFactory.get_manager")
    def test_validate_data_coverage_exception_handling(self, mock_get_manager):
        """测试异常处理"""
        mock_manager = Mock()
        mock_manager.get_file_count.side_effect = Exception("测试异常")
        mock_get_manager.return_value = mock_manager

        result = self.service._validate_data_coverage(self.test_symbols, self.test_data_type)

        assert result["is_valid"] is False
        assert "验证过程出错: 测试异常" in result["message"]

    def test_generate_status_from_gaps_with_gaps(self):
        """测试有缺口的情况（确保原有逻辑不受影响）"""
        # 创建测试缺口
        gaps = [Mock(symbol="000001", gap_days=1), Mock(symbol="000002", gap_days=5)]

        result = self.service._generate_status_from_gaps(
            gaps=gaps,
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            analysis_time=datetime.now(),
            enable_strict_validation=True,
        )

        # 有缺口时应该按原逻辑处理，不受严格验证影响
        assert result.status_level in [DataStatusLevel.WARNING, DataStatusLevel.ERROR]
        assert len(gaps) == 2
