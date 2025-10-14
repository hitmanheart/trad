#!/usr/bin/env python3
"""
Test UniverseResolver module
Verify stock data retrieval and asset statistics functionality
"""

import sys
import traceback
from pathlib import Path

from zservices.services.asset_universe_service import UniverseResolver

from zinfra.logging.log_config import get_logger

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

logger = get_logger(__name__)


def test_universe_resolver():
    """Test UniverseResolver stock data retrieval"""

    try:
        print("=== Testing UniverseResolver ===\n")

        # Create UniverseResolver instance
        resolver = UniverseResolver()

        # Get all stock data
        print("1. Getting all stock data...")
        stocks = resolver.get_all_stocks()

        print(f"   Stock count: {len(stocks)}")

        if stocks:
            print("   First few stocks:")
            for i, stock in enumerate(stocks[:5]):
                print(f"   {i + 1}. {stock.symbol} - {stock.name} ({stock.exchange})")

        # Get asset statistics summary
        print("\n2. Getting asset statistics summary...")
        summary = resolver.get_asset_count_summary()

        for key, value in summary.items():
            print(f"   {key}: {value}")

        # Test specific stock lookup
        print("\n3. Testing specific stock lookup...")
        if stocks:
            test_symbol = stocks[0].symbol
            stock_info = resolver.get_stock_by_symbol(test_symbol)
            if stock_info:
                print(f"   Found stock: {stock_info.symbol} - {stock_info.name}")
            else:
                print(f"   Stock not found: {test_symbol}")

        # Test filtering functionality
        print("\n4. Testing filtering functionality...")
        filtered_stocks = resolver.get_stocks_by_exchange("SZ")
        print(f"   SZ exchange stocks: {len(filtered_stocks)}")

        filtered_stocks = resolver.get_stocks_by_exchange("SH")
        print(f"   SH exchange stocks: {len(filtered_stocks)}")

        print("\n=== Test completed successfully ===")
        return True

    except Exception as e:
        print(f"\nError during testing: {str(e)}")
        print("Traceback:")
        traceback.print_exc()
        return False


def test_universe_resolver_edge_cases():
    """Test UniverseResolver edge cases and error handling"""

    try:
        print("=== Testing UniverseResolver Edge Cases ===\n")

        resolver = UniverseResolver()

        # Test with invalid symbol
        print("1. Testing invalid symbol lookup...")
        invalid_stock = resolver.get_stock_by_symbol("INVALID_SYMBOL")
        assert invalid_stock is None, "Invalid symbol should return None"
        print("   Invalid symbol test passed")

        # Test with empty exchange filter
        print("2. Testing empty exchange filter...")
        empty_exchange_stocks = resolver.get_stocks_by_exchange("")
        print(f"   Empty exchange filter returned: {len(empty_exchange_stocks)} stocks")

        # Test with non-existent exchange
        print("3. Testing non-existent exchange...")
        nonexistent_stocks = resolver.get_stocks_by_exchange("NONEXISTENT")
        assert len(nonexistent_stocks) == 0, "Non-existent exchange should return empty list"
        print("   Non-existent exchange test passed")

        print("\n=== Edge case tests completed ===")
        return True

    except Exception as e:
        print(f"\nError during edge case testing: {str(e)}")
        traceback.print_exc()
        return False


if __name__ == "__main__":
    print("Starting UniverseResolver tests...\n")

    # Run main functionality tests
    main_test_result = test_universe_resolver()

    # Run edge case tests
    edge_case_result = test_universe_resolver_edge_cases()

    # Summary
    print(f"\n{'='*50}")
    print("Test Results Summary:")
    print(f"Main functionality tests: {'PASSED' if main_test_result else 'FAILED'}")
    print(f"Edge case tests: {'PASSED' if edge_case_result else 'FAILED'}")

    if main_test_result and edge_case_result:
        print("All tests PASSED!")
        sys.exit(0)
    else:
        print("Some tests FAILED!")
        sys.exit(1)
