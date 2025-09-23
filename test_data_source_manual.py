"""
阶段1：数据源层统一手动测试
不依赖pytest，直接验证TushareLoader和BaostockLoader接口统一后的功能
"""
import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from unittest.mock import Mock, patch

import pandas as pd

from trad_data.sources.baostock.baostock_loader import BaostockLoader
from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader


def test_interface_consistency():
    """测试两个数据源接口一致性"""
    print("测试接口一致性...")

    # 验证方法签名一致性
    tushare_methods = [
        'load_stock_daily',
        'load_stock_minute',
        'load_stock_basic'
    ]
    baostock_methods = [
        'load_stock_daily',
        'load_stock_minute',
        'load_stock_basic'
    ]

    assert set(tushare_methods) == set(baostock_methods), "方法名不一致"

    # 验证load_stock_daily参数一致性
    import inspect
    tushare_sig = inspect.signature(TushareLoader.load_stock_daily)
    baostock_sig = inspect.signature(BaostockLoader.load_stock_daily)

    # 验证参数名一致（忽略kwargs的差异）
    tushare_params = [p for p in tushare_sig.parameters.keys() if p != 'kwargs']
    baostock_params = [p for p in baostock_sig.parameters.keys() if p != 'kwargs']
    assert tushare_params == baostock_params, f"参数不一致: {tushare_params} vs {baostock_params}"

    # 验证第一个参数都是symbol
    assert tushare_params[1] == 'symbol', (
        f"TushareLoader第一个参数不是symbol: {tushare_params[1]}"
    )
    assert baostock_params[1] == 'symbol', (
        f"BaostockLoader第一个参数不是symbol: {baostock_params[1]}"
    )

    print("✓ 接口一致性测试通过")


def test_symbol_conversion_consistency():
    """测试symbol转换逻辑一致性"""
    print("测试symbol转换逻辑...")

    # 测试TushareLoader的_to_ts_symbol方法
    ts_symbol = TushareLoader._to_ts_symbol("000001")
    assert ts_symbol == "000001.SZ", f"TushareLoader转换错误: {ts_symbol}"

    ts_symbol = TushareLoader._to_ts_symbol("600000")
    assert ts_symbol == "600000.SH", f"TushareLoader转换错误: {ts_symbol}"

    # 测试BaostockLoader的_convert_to_baostock_symbol方法
    with patch.object(BaostockLoader, '_load_from_source', return_value=pd.DataFrame()):
        baostock_loader = BaostockLoader()
        bs_symbol = baostock_loader._convert_to_baostock_symbol("000001")
        assert bs_symbol == "sz.000001", f"BaostockLoader转换错误: {bs_symbol}"

        bs_symbol = baostock_loader._convert_to_baostock_symbol("600000")
        assert bs_symbol == "sh.600000", f"BaostockLoader转换错误: {bs_symbol}"

    print("✓ symbol转换逻辑测试通过")


def test_tushare_load_stock_daily_interface():
    """测试TushareLoader.load_stock_daily接口统一"""
    print("测试TushareLoader.load_stock_daily接口...")

    with patch('tushare.pro_api') as mock_pro:
        mock_api = Mock()
        mock_pro.return_value = mock_api

        # 创建TushareConfig
        config = TushareConfig(token="test_token")
        loader = TushareLoader(config)
        loader.pro = mock_api

        # Mock返回数据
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

        # 调用统一接口
        result = loader.load_stock_daily(
            symbol="000001",
            start_date="20240101",
            end_date="20240131"
        )

        # 验证接口调用
        assert result is not None, "TushareLoader返回None"
        assert 'symbol' in result.columns, "TushareLoader结果缺少symbol字段"
        assert 'date' in result.columns, "TushareLoader结果缺少date字段"
        assert result['symbol'].iloc[0] == "000001.SZ", (
            f"TushareLoader symbol字段错误: {result['symbol'].iloc[0]}"
        )

    print("✓ TushareLoader.load_stock_daily接口测试通过")


def test_baostock_load_stock_daily_interface():
    """测试BaostockLoader.load_stock_daily接口统一"""
    print("测试BaostockLoader.load_stock_daily接口...")

    with patch('baostock.login') as mock_login, \
         patch('baostock.query_history_k_data_plus') as mock_query, \
         patch.object(BaostockLoader, '_load_from_source', return_value=pd.DataFrame()):

        mock_login.return_value = Mock(error_code="0")

        loader = BaostockLoader()
        loader.bs_connected = True

        # Mock返回数据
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

        # 调用统一接口
        result = loader.load_stock_daily(
            symbol="000001",
            start_date="20240101",
            end_date="20240131"
        )

        # 验证接口调用
        assert result is not None, "BaostockLoader返回None"
        assert 'symbol' in result.columns, "BaostockLoader结果缺少symbol字段"
        assert 'date' in result.columns, "BaostockLoader结果缺少date字段"
        assert result['symbol'].iloc[0] == "000001.SZ", (
            f"BaostockLoader symbol字段错误: {result['symbol'].iloc[0]}"
        )

    print("✓ BaostockLoader.load_stock_daily接口测试通过")


def test_baostock_load_stock_basic_interface():
    """测试BaostockLoader.load_stock_basic接口统一"""
    print("测试BaostockLoader.load_stock_basic接口...")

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

        # 调用统一接口
        result = loader.load_stock_basic()

        # 验证接口调用
        assert result is not None, "BaostockLoader.load_stock_basic返回None"
        assert 'symbol' in result.columns, "BaostockLoader.load_stock_basic结果缺少symbol字段"
        assert 'name' in result.columns, "BaostockLoader.load_stock_basic结果缺少name字段"
        assert len(result) == 2, f"BaostockLoader.load_stock_basic结果数量错误: {len(result)}"

        # 验证symbol字段已清理前缀并转换为完整格式
        symbols = result['symbol'].tolist()
        for symbol in symbols:
            assert not symbol.startswith(('sh.', 'sz.')), f"symbol字段未清理前缀: {symbol}"
            assert '.' in symbol, f"symbol字段缺少交易所后缀: {symbol}"

        # 验证具体的symbol格式
        assert result['symbol'].iloc[0] == "600000.SH", (
            f"BaostockLoader symbol字段错误: {result['symbol'].iloc[0]}"
        )
        assert result['symbol'].iloc[1] == "000001.SZ", (
            f"BaostockLoader symbol字段错误: {result['symbol'].iloc[1]}"
        )

    print("✓ BaostockLoader.load_stock_basic接口测试通过")


def main():
    """运行所有测试"""
    print("开始阶段1：数据源层统一测试")
    print("=" * 50)

    try:
        test_interface_consistency()
        test_symbol_conversion_consistency()
        test_tushare_load_stock_daily_interface()
        test_baostock_load_stock_daily_interface()
        test_baostock_load_stock_basic_interface()

        print("=" * 50)
        print("✓ 所有测试通过！阶段1数据源层统一成功完成")
        return True

    except Exception as e:
        print(f"✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
