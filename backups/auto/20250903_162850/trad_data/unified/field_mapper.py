"""
统一字段映射器 - 实现标准字段与实际字段的转换
"""

import json

from pathlib import Path
from typing import Any, Dict, Optional


class FieldMapper:
"""字段映射器 - 处理不同数据源到标准字段的转换"""

        if config_path is None:

            with open(config_path, encoding="utf-8") as f:
                self.config = json.load(f)

                def map_fields(self, data: Dict[str, Any], source: str) -> Dict[str, Any]:
"""
将源数据字段映射到标准字段

Args:
data: 原始数据字典
source: 数据源名称 (tushare/akshare/baostock)

Returns:
标准化后的数据字典
"""
                            if source not in self.config["source_mappings"]:
raise ValueError(f"不支持的数据源: {source}")

                                    if source_field in data:
                                        standard_data[standard_field] = data[source_field]
                                    elif standard_field in self.config["fallback_values"]:
                                        standard_data[standard_field] = self.config["fallback_values"][standard_field]

return standard_data

                                        def validate_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
"""
验证数据完整性

Returns:
"""

                                                    if field not in data or data[field] is None:
errors.append(f"缺失必需字段: {field}")

                                                        # 价格范围验证
                                                        for price_field in ["open", "high", "low", "close"]:
                                                            if price_field in data and data[price_field] is not None:
errors.append(f"价格字段 {price_field} 超出范围: {price}")

                                                                    return {"valid": len(errors) == 0, "errors": errors}

                                                                    def get_all_standard_fields(self) -> list:
"""获取所有标准字段名"""
                                                                        for category in self.config["standard_fields"].values():
return list(set(fields))


                                                                            # 快速测试
                                                                            if __name__ == "__main__":

                                                                                # 测试tushare数据映射
"ts_code": "000001.SZ",
"trade_date": "2024-01-01",
"open": 10.5,
"high": 11.2,
"low": 10.3,
"close": 10.8,
"vol": 1000000,
"amount": 10800000,
