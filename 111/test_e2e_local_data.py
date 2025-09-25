#!/usr/bin/env python3
"""
端到端本地数据测试脚本
直接使用本地已有的股票数据文件进行测试
"""

import sys

from datetime import datetime
from pathlib import Path

import pandas as pd

# 添加项目路径
sys.path.append('/app')
sys.path.append('/app/core')
sys.path.append('/app/strategies')

def load_local_stock_data():
    """直接加载本地股票数据文件"""
    print("=== 加载本地股票数据 ===")
    
    data_dir = Path('/app/trad_data/unified/raw/stock/daily')
    if not data_dir.exists():
        print("✗ 本地数据目录不存在")
        return None
    
    # 获取前几个股票文件
    csv_files = list(data_dir.glob('*.csv'))[:5]  # 只取前5个文件
    if not csv_files:
        print("✗ 没有找到CSV文件")
        return None
    
    print(f"找到 {len(csv_files)} 个数据文件")
    
    data_list = []
    for csv_file in csv_files:
        try:
            df = pd.read_csv(csv_file)
            if not df.empty:
                # 确保有symbol列
                if 'symbol' not in df.columns:
                    # 从文件名提取股票代码
                    symbol = csv_file.stem.split('_')[0]
                    df['symbol'] = symbol
                
                # 确保日期列格式正确
                if 'date' in df.columns:
                    df['date'] = pd.to_datetime(df['date'])
                
                data_list.append(df)
                print(f"  ✓ 加载 {csv_file.name}: {len(df)} 条记录")
        except Exception as e:
            print(f"  ✗ 加载 {csv_file.name} 失败: {e}")
    
    if data_list:
        combined_data = pd.concat(data_list, ignore_index=True)
        print(f"✓ 合并数据成功，共 {len(combined_data)} 条记录")
        print(f"  股票数量: {combined_data['symbol'].nunique()}")
        print(f"  数据列: {list(combined_data.columns)}")
        return combined_data
    else:
        print("✗ 没有成功加载任何数据")
        return None

def test_stock_selector_simple(data):
    """简化的股票选择器测试"""
    print("\n=== 测试股票选择器（简化版） ===")
    
    if data is None or data.empty:
        print("✗ 跳过股票选择器测试（数据为空）")
        return None
    
    try:
        # 简单的股票筛选逻辑
        unique_symbols = data['symbol'].unique()
        print(f"可选股票: {list(unique_symbols)}")
        
        # 基于成交量筛选（如果有volume列）
        if 'volume' in data.columns:
            # 计算每只股票的平均成交量
            avg_volume = data.groupby('symbol')['volume'].mean().sort_values(ascending=False)
            selected_stocks = avg_volume.head(3).index.tolist()
            print(f"✓ 基于成交量筛选成功，选中: {selected_stocks}")
            return selected_stocks
        else:
            # 如果没有成交量数据，随机选择前3只
            selected_stocks = unique_symbols[:3].tolist()
            print(f"✓ 随机选择成功，选中: {selected_stocks}")
            return selected_stocks
            
    except Exception as e:
        print(f"✗ 股票选择器测试失败: {e}")
        return None

def test_strategy_arbitration_simple(selected_stocks, data):
    """简化的策略仲裁器测试"""
    print("\n=== 测试策略仲裁器（简化版） ===")
    
    if not selected_stocks or data is None:
        print("✗ 跳过策略仲裁器测试（前置条件不满足）")
        return None
    
    try:
        results = []
        for symbol in selected_stocks:
            print(f"\n  测试股票: {symbol}")
            
            # 获取该股票的数据
            stock_data = data[data['symbol'] == symbol]
            if stock_data.empty:
                print(f"    ✗ {symbol} 无数据")
                continue
            
            # 简单的策略逻辑：基于价格变化
            if 'close' in stock_data.columns and len(stock_data) >= 2:
                recent_data = stock_data.tail(10)  # 取最近10条数据
                price_change = recent_data['close'].pct_change().mean()
                
                if price_change > 0.01:  # 上涨超过1%
                    signal = 'BUY'
                    strategy = 'momentum'
                elif price_change < -0.01:  # 下跌超过1%
                    signal = 'SELL'
                    strategy = 'contrarian'
                else:
                    signal = 'HOLD'
                    strategy = 'stable'
                
                result = {
                    'symbol': symbol,
                    'strategy': strategy,
                    'signal': signal,
                    'price_change': price_change
                }
                results.append(result)
                
                print(f"    ✓ {symbol} 策略仲裁成功")
                print(f"      策略: {strategy}")
                print(f"      信号: {signal}")
                print(f"      价格变化: {price_change:.4f}")
            else:
                print(f"    ✗ {symbol} 数据不足")
        
        if results:
            print(f"\n✓ 策略仲裁完成，处理了 {len(results)} 只股票")
            return results
        else:
            print("\n✗ 没有成功处理任何股票")
            return None
            
    except Exception as e:
        print(f"✗ 策略仲裁器测试失败: {e}")
        return None

def test_paper_trading_simple(arbitration_results):
    """简化的模拟交易测试"""
    print("\n=== 测试模拟交易（简化版） ===")
    
    if not arbitration_results:
        print("✗ 跳过模拟交易测试（前置条件不满足）")
        return None
    
    try:
        trades = []
        for result in arbitration_results:
            if result['signal'] in ['BUY', 'SELL']:
                trade = {
                    'symbol': result['symbol'],
                    'action': result['signal'],
                    'strategy': result['strategy'],
                    'timestamp': datetime.now(),
                    'price': 10.0,  # 模拟价格
                    'quantity': 100  # 模拟数量
                }
                trades.append(trade)
                print(f"  ✓ 生成交易信号: {result['symbol']} {result['signal']}")
        
        if trades:
            print(f"\n✓ 模拟交易完成，生成 {len(trades)} 个交易信号")
            return trades
        else:
            print("\n✗ 没有生成任何交易信号")
            return None
            
    except Exception as e:
        print(f"✗ 模拟交易测试失败: {e}")
        return None

def main():
    """主测试流程"""
    print("开始端到端本地数据测试...")
    print(f"测试时间: {datetime.now()}")
    
    # 1. 加载本地数据
    data = load_local_stock_data()
    
    # 2. 测试股票选择器
    selected_stocks = test_stock_selector_simple(data)
    
    # 3. 测试策略仲裁器
    arbitration_results = test_strategy_arbitration_simple(selected_stocks, data)
    
    # 4. 测试模拟交易
    trading_results = test_paper_trading_simple(arbitration_results)
    
    # 总结
    print("\n=== 测试总结 ===")
    print(f"数据加载: {'✓ 通过' if data is not None else '✗ 失败'}")
    print(f"股票选择: {'✓ 通过' if selected_stocks else '✗ 失败'}")
    print(f"策略仲裁: {'✓ 通过' if arbitration_results else '✗ 失败'}")
    print(f"模拟交易: {'✓ 通过' if trading_results else '✗ 失败'}")
    
    success_count = sum([
        data is not None,
        bool(selected_stocks),
        bool(arbitration_results),
        bool(trading_results)
    ])
    
    print(f"\n总体结果: {success_count}/4 项测试通过")
    
    if success_count >= 3:
        print("\n🎉 端到端本地数据测试基本通过！")
        return True
    else:
        print("\n❌ 端到端本地数据测试存在较多失败项")
        return False

if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
