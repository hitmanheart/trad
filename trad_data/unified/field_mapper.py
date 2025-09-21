#!/usr/bin/env python3
"""
字段映射器模块

用于将不同数据源的字段映射到统一的标准字段格式
"""

from typing import Any


class FieldMapper:
    """字段映射器类"""

    def __init__(self, config: dict[str, Any]):
        """
        初始化字段映射器

        Args:
            config: 配置字典，包含字段映射规则
        """
        self.config = config

    def map_fields(self, data: dict[str, Any], source: str) -> dict[str, Any]:
        """
        将源数据字段映射到标准字段

        Args:
            data: 源数据字典
            source: 数据源名称

        Returns:
            标准化后的数据字典
        """
        if source not in self.config["source_mappings"]:
            raise ValueError(f"不支持的数据源: {source}")

        mapping = self.config["source_mappings"][source]
        standard_data = {}

        for standard_field, source_field in mapping.items():
            if source_field in data:
                standard_data[standard_field] = data[source_field]
            elif standard_field in self.config["fallback_values"]:
                standard_data[standard_field] = self.config["fallback_values"][standard_field]

        return standard_data

    def validate_data(self, data: dict[str, Any]) -> dict[str, Any]:
        """
        验证数据完整性

        Args:
            data: 需要验证的数据字典

        Returns:
            验证结果字典
        """
        errors = []

        # 检查必需字段
        for field in self.config["required_fields"]:
            if field not in data or data[field] is None:
                errors.append(f"缺少必需字段: {field}")

        # 检查价格字段范围
        price_fields = ["open", "high", "low", "close"]
        for price_field in price_fields:
            if price_field in data and data[price_field] is not None:
                price = data[price_field]
                if not (0 < price < 1000000):  # 假设价格在合理范围内
                    errors.append(f"价格字段 {price_field} 超出范围: {price}")

        # 检查成交量字段
        if "volume" in data and data["volume"] is not None:
            if data["volume"] < 0:
                errors.append(f"成交量字段不能为负数: {data['volume']}")

        return {"valid": len(errors) == 0, "errors": errors}

    def get_all_standard_fields(self) -> list[str]:
        """获取所有标准字段名"""
        fields = []
        for category in self.config["standard_fields"].values():
            fields.extend(category)
        return list(set(fields))


# 快速测试
if __name__ == "__main__":
    # 测试tushare数据映射
    test_data = {
        "ts_code": "000001.SZ",
        "trade_date": "2024-01-01",
        "open": 10.5,
        "high": 11.2,
        "low": 10.3,
        "close": 10.8,
        "vol": 1000000,
        "amount": 10800000,
    }

    # 创建默认配置进行测试
    default_config = {
        "source_mappings": {
            "tushare": {
                "symbol": "ts_code",
                "date": "trade_date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "vol",
                "amount": "amount",
            }
        },
        "fallback_values": {},
        "required_fields": ["symbol", "date", "close"],
        "standard_fields": {
            "basic": ["symbol", "date", "open", "high", "low", "close"],
            "volume": ["volume", "amount"],
        },
    }

    mapper = FieldMapper(default_config)
    mapped_data = mapper.map_fields(test_data, "tushare")
    validation_result = mapper.validate_data(mapped_data)

    print("字段映射器测试完成")
    print(f"映射结果: {mapped_data}")
    print(f"验证结果: {validation_result}")
