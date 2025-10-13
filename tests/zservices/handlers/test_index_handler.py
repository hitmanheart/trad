#!/usr/bin/env python3
"""
测试IndexDataHandler的脚�?"""

import sys

# 添加项目根目录到Python路径
sys.path.insert(0, "/app")

try:
    from zservices.handlers.index_data_handler import IndexDataHandler

    def test_get_coverage_status():
        """测试get_coverage_status方法"""
        handler = IndexDataHandler()
        result = handler.get_coverage_status(["000001.SH"], "2024-01-01", "2024-01-10")
        print("Coverage status result:")
        print(result)
        # 修复：测试函数不应该返回�?        assert result is not None

    if __name__ == "__main__":
        print("Testing IndexDataHandler.get_coverage_status...")
        test_get_coverage_status()

except Exception as e:
    print(f"Error: {e}")
    import traceback

    traceback.print_exc()
