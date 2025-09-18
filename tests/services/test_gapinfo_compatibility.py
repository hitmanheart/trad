#!/usr/bin/env python3
"""
GapInfo/dict兼容性测试

测试目标：
1. 验证状态服务的convert_gaps_to_ui_format方法能正确处理GapInfo对象
2. 验证UI层能正确处理对象和字典两种格式
3. 验证数据转换的完整性和一致性
"""

import pytest

from services.gap_analysis_service import GapInfo
from services.unified_data_status_service import DataGapInfo, UnifiedDataStatusService


class TestGapInfoCompatibility:
    """GapInfo兼容性测试类"""

    def test_convert_gaps_to_ui_format_with_gapinfo_objects(self):
        """测试convert_gaps_to_ui_format方法处理GapInfo对象"""
        # 创建状态服务实例
        status_service = UnifiedDataStatusService()

        # 创建GapInfo对象列表
        gap_objects = [
            GapInfo(
                symbol="000001",
                data_type="stock",
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                priority="high",
            ),
            GapInfo(
                symbol="000002",
                data_type="fund",
                start_date="2024-02-01",
                end_date="2024-02-05",
                gap_days=5,
                priority="medium",
            ),
        ]

        # 调用转换方法
        ui_format_gaps = status_service.convert_gaps_to_ui_format(gap_objects)

        # 验证转换结果
        assert isinstance(ui_format_gaps, list), "转换结果应该是列表"
        assert len(ui_format_gaps) == 2, "转换结果数量应该正确"

        # 验证第一个缺口信息
        gap1 = ui_format_gaps[0]
        assert isinstance(gap1, dict), "转换后应该是字典格式"
        assert gap1["symbol"] == "000001"
        assert gap1["data_type"] == "stock"
        assert gap1["start_date"] == "2024-01-01"
        assert gap1["end_date"] == "2024-01-10"
        assert gap1["missing_days"] == 10  # convert_gaps_to_ui_format将gap_days转换为missing_days
        assert gap1["priority"] == "high"

        # 验证第二个缺口信息
        gap2 = ui_format_gaps[1]
        assert isinstance(gap2, dict), "转换后应该是字典格式"
        assert gap2["symbol"] == "000002"
        assert gap2["data_type"] == "fund"
        assert gap2["start_date"] == "2024-02-01"
        assert gap2["end_date"] == "2024-02-05"
        assert gap2["missing_days"] == 5  # convert_gaps_to_ui_format将gap_days转换为missing_days
        assert gap2["priority"] == "medium"

    def test_convert_gaps_to_ui_format_with_dict_objects(self):
        """测试convert_gaps_to_ui_format方法处理字典对象"""
        # 创建状态服务实例
        status_service = UnifiedDataStatusService()

        # 创建字典格式的缺口信息
        gap_dicts = [
            {
                "symbol": "000003",
                "data_type": "stock",
                "start_date": "2024-03-01",
                "end_date": "2024-03-15",
                "gap_days": 15,
                "priority": "high",
            },
            {
                "symbol": "000004",
                "data_type": "fund",
                "start_date": "2024-04-01",
                "end_date": "2024-04-10",
                "gap_days": 10,
                "priority": "low",
            },
        ]

        # 调用转换方法
        ui_format_gaps = status_service.convert_gaps_to_ui_format(gap_dicts)

        # 验证转换结果
        assert isinstance(ui_format_gaps, list), "转换结果应该是列表"
        assert len(ui_format_gaps) == 2, "转换结果数量应该正确"

        # 验证转换后的数据与原始数据一致
        for i, gap in enumerate(ui_format_gaps):
            assert isinstance(gap, dict), "转换后应该是字典格式"
            # 注意：字典格式中的gap_days会被转换为missing_days
            expected_gap = gap_dicts[i].copy()
            if "gap_days" in expected_gap:
                expected_gap["missing_days"] = expected_gap.pop("gap_days")
            assert (
                gap == expected_gap
            ), "字典格式数据转换后应该保持不变（gap_days转换为missing_days）"

    def test_convert_gaps_to_ui_format_mixed_formats(self):
        """测试convert_gaps_to_ui_format方法处理混合格式"""
        # 创建状态服务实例
        status_service = UnifiedDataStatusService()

        # 创建混合格式的缺口信息（对象+字典）
        mixed_gaps = [
            GapInfo(
                symbol="000005",
                data_type="stock",
                start_date="2024-05-01",
                end_date="2024-05-10",
                gap_days=10,
                priority="high",
            ),
            {
                "symbol": "000006",
                "data_type": "fund",
                "start_date": "2024-06-01",
                "end_date": "2024-06-05",
                "gap_days": 5,
                "priority": "medium",
            },
        ]

        # 调用转换方法
        ui_format_gaps = status_service.convert_gaps_to_ui_format(mixed_gaps)

        # 验证转换结果
        assert isinstance(ui_format_gaps, list), "转换结果应该是列表"
        assert len(ui_format_gaps) == 2, "转换结果数量应该正确"

        # 验证所有结果都是字典格式
        for gap in ui_format_gaps:
            assert isinstance(gap, dict), "转换后应该都是字典格式"
            assert "symbol" in gap
            assert "data_type" in gap
            assert "start_date" in gap
            assert "end_date" in gap
            assert "missing_days" in gap  # convert_gaps_to_ui_format将gap_days转换为missing_days
            assert "priority" in gap

    def test_convert_gaps_to_ui_format_empty_list(self):
        """测试convert_gaps_to_ui_format方法处理空列表"""
        # 创建状态服务实例
        status_service = UnifiedDataStatusService()

        # 调用转换方法处理空列表
        ui_format_gaps = status_service.convert_gaps_to_ui_format([])

        # 验证转换结果
        assert isinstance(ui_format_gaps, list), "转换结果应该是列表"
        assert len(ui_format_gaps) == 0, "空列表转换后应该仍为空列表"

    def test_data_gap_info_to_dict_conversion(self):
        """测试DataGapInfo对象的to_dict方法"""
        # 创建DataGapInfo对象
        gap_info = DataGapInfo(
            symbol="000007",
            start_date="2024-07-01",
            end_date="2024-07-15",
            missing_days=15,
            priority="error",
        )

        # 调用to_dict方法
        gap_dict = gap_info.to_dict()

        # 验证转换结果
        assert isinstance(gap_dict, dict), "to_dict结果应该是字典"
        assert gap_dict["symbol"] == "000007"
        assert gap_dict["start_date"] == "2024-07-01"
        assert gap_dict["end_date"] == "2024-07-15"
        assert gap_dict["missing_days"] == 15
        assert gap_dict["priority"] == "error"

    def test_gapinfo_object_to_dict_conversion(self):
        """测试GapInfo对象的属性访问"""
        # 创建GapInfo对象
        gap_info = GapInfo(
            symbol="000008",
            data_type="stock",
            start_date="2024-08-01",
            end_date="2024-08-20",
            gap_days=20,
            priority="high",
        )

        # 手动创建字典（模拟转换过程）
        gap_dict = {
            "symbol": gap_info.symbol,
            "data_type": gap_info.data_type,
            "start_date": gap_info.start_date,
            "end_date": gap_info.end_date,
            "missing_days": gap_info.gap_days,  # 模拟convert_gaps_to_ui_format的转换
            "priority": gap_info.priority,
        }

        # 验证转换结果
        assert isinstance(gap_dict, dict), "转换结果应该是字典"
        assert gap_dict["symbol"] == "000008"
        assert gap_dict["data_type"] == "stock"
        assert gap_dict["start_date"] == "2024-08-01"
        assert gap_dict["end_date"] == "2024-08-20"
        assert gap_dict["missing_days"] == 20  # 转换后使用missing_days
        assert gap_dict["priority"] == "high"

    def test_ui_compatibility_with_both_formats(self):
        """测试UI兼容性：模拟UI层处理两种格式的场景"""

        # 模拟UI层处理函数
        def process_gap_info(gap_info):
            """模拟UI层处理缺口信息的函数"""
            # 兼容性处理：如果是对象，转换为字典
            if hasattr(gap_info, "symbol") and hasattr(gap_info, "data_type"):
                # 这是GapInfo对象，手动转换为字典
                gap_dict = {
                    "symbol": gap_info.symbol,
                    "data_type": gap_info.data_type,
                    "start_date": gap_info.start_date,
                    "end_date": gap_info.end_date,
                    "missing_days": getattr(gap_info, "gap_days", 0),  # 转换为missing_days
                    "priority": gap_info.priority,
                }
            else:
                gap_dict = gap_info

            # 提取关键信息
            return {
                "display_name": f"{gap_dict['symbol']} ({gap_dict['data_type']})",
                "date_range": f"{gap_dict['start_date']} ~ {gap_dict['end_date']}",
                "missing_count": gap_dict.get(
                    "missing_days", gap_dict.get("gap_days", 0)
                ),  # 优先使用missing_days
                "priority_level": gap_dict["priority"],
            }

        # 测试GapInfo对象
        gap_object = GapInfo(
            symbol="000009",
            data_type="fund",
            start_date="2024-09-01",
            end_date="2024-09-10",
            gap_days=10,
            priority="medium",
        )

        # 测试字典格式
        gap_dict = {
            "symbol": "000010",
            "data_type": "stock",
            "start_date": "2024-10-01",
            "end_date": "2024-10-15",
            "missing_days": 15,  # 使用missing_days字段
            "priority": "high",
        }

        # 处理两种格式
        result_from_object = process_gap_info(gap_object)
        result_from_dict = process_gap_info(gap_dict)

        # 验证处理结果
        assert result_from_object["display_name"] == "000009 (fund)"
        assert result_from_object["date_range"] == "2024-09-01 ~ 2024-09-10"
        assert result_from_object["missing_count"] == 10
        assert result_from_object["priority_level"] == "medium"

        assert result_from_dict["display_name"] == "000010 (stock)"
        assert result_from_dict["date_range"] == "2024-10-01 ~ 2024-10-15"
        assert result_from_dict["missing_count"] == 15
        assert result_from_dict["priority_level"] == "high"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
