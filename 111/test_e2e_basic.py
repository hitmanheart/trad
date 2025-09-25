#!/usr/bin/env python3
"""
端到端基础测试脚本
测试数据加载 -> 策略生成的基本流程
"""

import sys

from datetime import datetime, timedelta

import pandas as pd

# 添加项目路径
sys.path.append('/app')
sys.path.append('/app/core')
sys.path.append('/app/strategies')

def test_data_loading():
    """测试数据加载功能"""
    print("=== 测试数据加载 ===")
    
    try:
        from trad_data.loader.data_loader import DataLoader
        
        # 初始化数据加载器
        loader = DataLoader.get_instance()
        print("✓ 数据加载器初始化成功")
        
        # 测试加载少量股票数据
        test_symbols = ['000001.SZ', '000002.SZ', '600000.SH']
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
        
        print(f"测试加载股票: {test_symbols}")
        print(f"时间范围: {start_date} 到 {end_date}")
        
        # 尝试加载数据（逐个加载股票）
        data_list = []
        for symbol in test_symbols:
            stock_data = loader.load_stock_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date
            )
            if stock_data is not None and not stock_data.empty:
                data_list.append(stock_data)
        
        # 合并所有数据
        data = pd.concat(data_list, ignore_index=True) if data_list else None
        
        if data is not None and not data.empty:
            print(f"✓ 数据加载成功，共 {len(data)} 条记录")
            print(f"  数据列: {list(data.columns)}")
            print(f"  股票数量: {data['symbol'].nunique()}")
            return data
        else:
            print("✗ 数据加载失败或为空")
            return None
            
    except Exception as e:
        print(f"✗ 数据加载测试失败: {e}")
        return None

def test_stock_selector(data):
    """测试股票选择器"""
    print("\n=== 测试股票选择器 ===")
    
    if data is None:
        print("✗ 跳过股票选择器测试（数据为空）")
        return None
        
    try:
        from strategies.stock_selector import StockSelector
        
        # 初始化股票选择器
        selector = StockSelector()
        print("✓ 股票选择器初始化成功")
        
        # 测试股票筛选
        selected_stocks = selector.select_stocks(
            data=data,
            trader_type='stable',  # 使用稳健型交易员
            max_stocks=5
        )
        
        if selected_stocks:
            print(f"✓ 股票筛选成功，选中 {len(selected_stocks)} 只股票")
            print(f"  选中股票: {selected_stocks}")
            return selected_stocks
        else:
            print("✗ 股票筛选失败或无结果")
            return None
            
    except Exception as e:
        print(f"✗ 股票选择器测试失败: {e}")
        return None

def test_strategy_arbitration(selected_stocks, data):
    """测试策略仲裁器"""
    print("\n=== 测试策略仲裁器 ===")
    
    if not selected_stocks or data is None:
        print("✗ 跳过策略仲裁器测试（前置条件不满足）")
        return None
        
    try:
        from strategies.double_layer_arbitration import DoubleLayerArbitrator
        
        # 初始化策略仲裁器
        arbitrator = DoubleLayerArbitrator()
        print("✓ 策略仲裁器初始化成功")
        
        # 测试策略选择和验证
        for symbol in selected_stocks[:2]:  # 只测试前2只股票
            print(f"\n  测试股票: {symbol}")
            
            # 获取该股票的数据
            stock_data = data[data['symbol'] == symbol]
            if stock_data.empty:
                print(f"    ✗ {symbol} 无数据")
                continue
                
            # 策略选择和验证
            result = arbitrator.select_and_validate_strategy(
                symbol=symbol,
                market_data=stock_data,
                trader_type='stable'
            )
            
            if result:
                print(f"    ✓ {symbol} 策略仲裁成功")
                print(f"      策略: {result.get('strategy', 'N/A')}")
                print(f"      信号: {result.get('signal', 'N/A')}")
            else:
                print(f"    ✗ {symbol} 策略仲裁失败")
                
        return True
        
    except Exception as e:
        print(f"✗ 策略仲裁器测试失败: {e}")
        return None

def main():
    """主测试流程"""
    print("开始端到端基础测试...")
    print(f"测试时间: {datetime.now()}")
    
    # 1. 测试数据加载
    data = test_data_loading()
    
    # 2. 测试股票选择器
    selected_stocks = test_stock_selector(data)
    
    # 3. 测试策略仲裁器
    arbitration_result = test_strategy_arbitration(selected_stocks, data)
    
    # 总结
    print("\n=== 测试总结 ===")
    print(f"数据加载: {'✓ 通过' if data is not None else '✗ 失败'}")
    print(f"股票选择: {'✓ 通过' if selected_stocks else '✗ 失败'}")
    print(f"策略仲裁: {'✓ 通过' if arbitration_result else '✗ 失败'}")
    
    if data is not None and selected_stocks and arbitration_result:
        print("\n🎉 端到端基础测试全部通过！")
        return True
    else:
        print("\n❌ 端到端基础测试存在失败项")
        return False

if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
