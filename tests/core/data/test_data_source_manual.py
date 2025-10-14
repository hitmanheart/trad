#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Manual data source tests for unified data source layer."""

import sys
from unittest.mock import Mock, patch

import pandas as pd

from zcore.domain.data_source import TushareLoader, BaostockLoader
from zcore.domain.data_source.config import TushareConfig


def test_interface_consistency():
    """Test interface consistency between different data loaders."""
    print("Testing interface consistency...")

    # Test TushareLoader interface
    tushare_params = TushareLoader.load_stock_daily.__code__.co_varnames
    baostock_params = BaostockLoader.load_stock_daily.__code__.co_varnames

    # Verify parameter consistency
    assert 'symbol' in tushare_params, "TushareLoader missing symbol parameter"
    assert 'symbol' in baostock_params, "BaostockLoader missing symbol parameter"
    assert 'start_date' in tushare_params, "TushareLoader missing start_date parameter"
    assert 'start_date' in baostock_params, "BaostockLoader missing start_date parameter"
    assert 'end_date' in tushare_params, "TushareLoader missing end_date parameter"
    assert 'end_date' in baostock_params, "BaostockLoader missing end_date parameter"

    # Verify parameter order consistency
    tushare_params = TushareLoader.load_stock_daily.__code__.co_varnames
    baostock_params = BaostockLoader.load_stock_daily.__code__.co_varnames

    assert tushare_params[1] == 'symbol', (
        f"TushareLoader first parameter is not symbol: {tushare_params[1]}"
    )
    assert baostock_params[1] == 'symbol', (
        f"BaostockLoader first parameter is not symbol: {baostock_params[1]}"
    )

    print("Interface consistency test passed")


def test_symbol_conversion_consistency():
    """Test symbol conversion logic consistency."""
    print("Testing symbol conversion logic...")

    # Test TushareLoader._to_ts_symbol method
    ts_symbol = TushareLoader._to_ts_symbol("000001")
    assert ts_symbol == "000001.SZ", f"TushareLoader conversion error: {ts_symbol}"

    ts_symbol = TushareLoader._to_ts_symbol("600000")
    assert ts_symbol == "600000.SH", f"TushareLoader conversion error: {ts_symbol}"

    # Test BaostockLoader._convert_to_baostock_symbol method
    with patch.object(BaostockLoader, '_load_from_source', return_value=pd.DataFrame()):
        baostock_loader = BaostockLoader()
        bs_symbol = baostock_loader._convert_to_baostock_symbol("000001")
        assert bs_symbol == "sz.000001", f"BaostockLoader conversion error: {bs_symbol}"

        bs_symbol = baostock_loader._convert_to_baostock_symbol("600000")
        assert bs_symbol == "sh.600000", f"BaostockLoader conversion error: {bs_symbol}"

    print("Symbol conversion logic test passed")


def test_tushare_load_stock_daily_interface():
    """Test TushareLoader.load_stock_daily unified interface."""
    print("Testing TushareLoader.load_stock_daily interface...")

    with patch('tushare.pro_api') as mock_pro:
        mock_api = Mock()
        mock_pro.return_value = mock_api

        # Create TushareConfig
        config = TushareConfig(token="test_token")
        loader = TushareLoader(config)
        loader.pro = mock_api

        # Mock return data
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ'],
            'trade_date': ['20240101'],
            'open': [10.0],
            'high': [11.0],
            'low': [9.0],
            'close': [10.5],
            'vol': [1000],
            'amount': [10500]
        })
        mock_api.daily.return_value = mock_df

        # Call unified interface
        result = loader.load_stock_daily(
            symbol="000001",
            start_date="20240101",
            end_date="20240131"
        )

        # Verify interface call
        assert result is not None, "TushareLoader returned None"
        assert 'symbol' in result.columns, "TushareLoader result missing symbol field"
        assert 'date' in result.columns, "TushareLoader result missing date field"
        assert result['symbol'].iloc[0] == "000001.SZ", (
            f"TushareLoader symbol field error: {result['symbol'].iloc[0]}"
        )

    print("TushareLoader.load_stock_daily interface test passed")


def test_baostock_load_stock_daily_interface():
    """Test BaostockLoader.load_stock_daily unified interface."""
    print("Testing BaostockLoader.load_stock_daily interface...")

    with patch('baostock.login') as mock_login, \
         patch('baostock.query_history_k_data_plus') as mock_query, \
         patch.object(BaostockLoader, '_load_from_source', return_value=pd.DataFrame()):

        mock_login.return_value = Mock(error_code="0")

        loader = BaostockLoader()
        loader.bs_connected = True

        # Mock return data
        mock_result = Mock()
        mock_result.error_code = "0"
        mock_result.get_data.return_value = pd.DataFrame({
            'date': ['2024-01-01'],
            'open': ['10.0'],
            'high': ['11.0'],
            'low': ['9.0'],
            'close': ['10.5'],
            'volume': ['1000'],
            'amount': ['10500']
        })
        mock_query.return_value = mock_result

        # Call unified interface
        result = loader.load_stock_daily(
            symbol="000001",
            start_date="20240101",
            end_date="20240131"
        )

        # Verify interface call
        assert result is not None, "BaostockLoader returned None"
        assert 'symbol' in result.columns, "BaostockLoader result missing symbol field"
        assert 'date' in result.columns, "BaostockLoader result missing date field"
        assert result['symbol'].iloc[0] == "000001.SZ", (
            f"BaostockLoader symbol field error: {result['symbol'].iloc[0]}"
        )

    print("BaostockLoader.load_stock_daily interface test passed")


def test_baostock_load_stock_basic_interface():
    """Test BaostockLoader.load_stock_basic unified interface."""
    print("Testing BaostockLoader.load_stock_basic interface...")

    with patch('baostock.login') as mock_login, \
         patch('baostock.query_stock_basic') as mock_basic, \
         patch.object(BaostockLoader, '_load_from_source', return_value=pd.DataFrame()):

        mock_login.return_value = Mock(error_code="0")

        loader = BaostockLoader()
        loader.bs_connected = True

        # Mock query_stock_basic
        mock_result = Mock()
        mock_result.error_code = "0"
        mock_result.get_data.return_value = pd.DataFrame({
            'code': ['sh.600000', 'sz.000001'],
            'code_name': ['浦发银行', '平安银行'],
            'ipoDate': ['1999-11-10', '1991-04-03'],
            'outDate': ['', ''],
            'type': ['1', '1'],
            'status': ['1', '1']
        })
        mock_basic.return_value = mock_result

        # Call unified interface
        result = loader.load_stock_basic()

        # Verify interface call
        assert result is not None, "BaostockLoader.load_stock_basic returned None"
        assert 'symbol' in result.columns, "BaostockLoader.load_stock_basic result missing symbol field"
        assert 'name' in result.columns, "BaostockLoader.load_stock_basic result missing name field"
        assert len(result) == 2, f"BaostockLoader.load_stock_basic result count error: {len(result)}"

        # Verify symbol field has prefix cleaned and converted to full format
        symbols = result['symbol'].tolist()
        for symbol in symbols:
            assert not symbol.startswith(('sh.', 'sz.')), f"symbol field prefix not cleaned: {symbol}"
            assert '.' in symbol, f"symbol field missing exchange suffix: {symbol}"

        # Verify specific symbol format
        assert result['symbol'].iloc[0] == "600000.SH", (
            f"BaostockLoader symbol field error: {result['symbol'].iloc[0]}"
        )
        assert result['symbol'].iloc[1] == "000001.SZ", (
            f"BaostockLoader symbol field error: {result['symbol'].iloc[1]}"
        )

    print("BaostockLoader.load_stock_basic interface test passed")


def main():
    """Run all tests."""
    print("Starting phase: Data source layer unified testing")
    print("=" * 50)

    try:
        test_interface_consistency()
        test_symbol_conversion_consistency()
        test_tushare_load_stock_daily_interface()
        test_baostock_load_stock_daily_interface()
        test_baostock_load_stock_basic_interface()

        print("=" * 50)
        print("All tests passed! Phase data source layer unification completed successfully")
        return True

    except Exception as e:
        print(f"Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
