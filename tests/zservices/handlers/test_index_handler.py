#!/usr/bin/env python3
"""
Test script for IndexDataHandler"""

import sys

# Add project root directory to Python path
sys.path.insert(0, "/app")

try:
    from zservices.handlers.index_data_handler import IndexDataHandler

    def test_get_coverage_status():
        """Test get_coverage_status method"""
        handler = IndexDataHandler()
        result = handler.get_coverage_status(["000001.SH"], "2024-01-01", "2024-01-10")
        print("Coverage status result:")
        print(result)
        # Fix: test function should not return value
        assert result is not None

    if __name__ == "__main__":
        print("Testing IndexDataHandler.get_coverage_status...")
        test_get_coverage_status()

except Exception as e:
    print(f"Error: {e}")
    import traceback

    traceback.print_exc()
