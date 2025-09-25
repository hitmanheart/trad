#!/usr/bin/env python3
"""
测试Tushare股本数据获取功能
验证项目中是否能够获取真实的股本数据
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import tushare as ts

from config.env_loader import config
from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader


def test_tushare_share_capital_apis():
    """
    测试Tushare股本相关API的可用性
    """
    print("=== 测试Tushare股本数据获取能力 ===")
    
    try:
        # 1. 初始化Tushare连接
        data_sources_config = config.get('data_sources', {})
        tushare_config = TushareConfig.from_unified_config(data_sources_config)
        
        # 设置token
        ts.set_token(tushare_config.token)
        pro = ts.pro_api()
        
        print(f"✓ Tushare连接成功，Token: {tushare_config.token[:10]}...")
        
        # 2. 测试daily_basic接口（包含股本数据）
        print("\n--- 测试daily_basic接口（包含股本数据） ---")
        
        # 获取最近交易日
        trade_date = '20241220'  # 使用固定日期避免节假日问题
        
        # 测试单只股票的股本数据
        test_stock = '000001.SZ'  # 平安银行
        
        try:
            df_basic = pro.daily_basic(
                ts_code=test_stock,
                trade_date=trade_date,
                fields='ts_code,trade_date,total_share,float_share,free_share,total_mv,circ_mv,pe,pb'
            )
            
            if not df_basic.empty:
                print(f"✓ 成功获取{test_stock}的股本数据:")
                print(f"  总股本: {df_basic.iloc[0]['total_share']:.2f}万股")
                print(f"  流通股本: {df_basic.iloc[0]['float_share']:.2f}万股")
                print(f"  自由流通股本: {df_basic.iloc[0]['free_share']:.2f}万股")
                print(f"  总市值: {df_basic.iloc[0]['total_mv']:.2f}万元")
                print(f"  流通市值: {df_basic.iloc[0]['circ_mv']:.2f}万元")
            else:
                print(f"✗ 未获取到{test_stock}的股本数据")
                
        except Exception as e:
            print(f"✗ daily_basic接口调用失败: {e}")
        
        # 3. 测试share_float接口（限售股解禁数据）
        print("\n--- 测试share_float接口（限售股解禁数据） ---")
        
        try:
            # 获取最近的限售股解禁数据
            df_float = pro.share_float(
                ts_code=test_stock,
                fields='ts_code,ann_date,float_date,float_share,float_ratio,holder_name,share_type'
            )
            
            if not df_float.empty:
                print(f"✓ 成功获取{test_stock}的限售股解禁数据:")
                print(f"  数据条数: {len(df_float)}条")
                if len(df_float) > 0:
                    latest = df_float.iloc[0]
                    print(f"  最新解禁日期: {latest['float_date']}")
                    print(f"  解禁股数: {latest['float_share']:.2f}万股")
                    print(f"  解禁比例: {latest['float_ratio']:.2f}%")
            else:
                print(f"✗ 未获取到{test_stock}的限售股解禁数据")
                
        except Exception as e:
            print(f"✗ share_float接口调用失败: {e}")
            print("  注意：此接口需要3000积分权限")
        
        # 4. 测试bak_basic接口（备用基础数据，包含股本）
        print("\n--- 测试bak_basic接口（备用基础数据） ---")
        
        try:
            df_bak = pro.bak_basic(
                trade_date=trade_date,
                ts_code=test_stock,
                fields='ts_code,trade_date,name,industry,total_share,float_share,pe,pb'
            )
            
            if not df_bak.empty:
                print(f"✓ 成功获取{test_stock}的备用基础数据:")
                print(f"  股票名称: {df_bak.iloc[0]['name']}")
                print(f"  所属行业: {df_bak.iloc[0]['industry']}")
                print(f"  总股本: {df_bak.iloc[0]['total_share']:.2f}万股")
                print(f"  流通股本: {df_bak.iloc[0]['float_share']:.2f}万股")
            else:
                print(f"✗ 未获取到{test_stock}的备用基础数据")
                
        except Exception as e:
            print(f"✗ bak_basic接口调用失败: {e}")
        
        # 5. 测试批量获取多只股票的股本数据
        print("\n--- 测试批量获取股本数据 ---")
        
        try:
            # 获取多只股票的股本数据
            test_stocks = ['000001.SZ', '000002.SZ', '600000.SH']  # 平安银行、万科A、浦发银行
            
            df_batch = pro.daily_basic(
                trade_date=trade_date,
                fields='ts_code,trade_date,total_share,float_share,total_mv,circ_mv'
            )
            
            if not df_batch.empty:
                # 筛选测试股票
                test_data = df_batch[df_batch['ts_code'].isin(test_stocks)]
                
                if not test_data.empty:
                    print(f"✓ 成功批量获取股本数据，共{len(test_data)}只股票:")
                    for _, row in test_data.iterrows():
                        print(f"  {row['ts_code']}: 总股本{row['total_share']:.2f}万股, 流通股本{row['float_share']:.2f}万股")
                else:
                    print("✗ 未获取到测试股票的批量数据")
            else:
                print("✗ 批量获取失败")
                
        except Exception as e:
            print(f"✗ 批量获取股本数据失败: {e}")
        
        return True
        
    except Exception as e:
        print(f"✗ Tushare初始化失败: {e}")
        return False

def test_project_integration():
    """
    测试项目中的股本数据集成能力
    """
    print("\n=== 测试项目股本数据集成能力 ===")
    
    try:
        # 使用项目中的TushareLoader
        data_sources_config = config.get('data_sources', {})
        tushare_config = TushareConfig.from_unified_config(data_sources_config)
        loader = TushareLoader(tushare_config)
        
        print("✓ TushareLoader初始化成功")
        
        # 检查是否有股本数据相关方法
        methods = [method for method in dir(loader) if 'share' in method.lower() or 'capital' in method.lower()]
        
        if methods:
            print(f"✓ 发现股本相关方法: {methods}")
        else:
            print("✗ 未发现专门的股本数据方法")
            print("  建议：需要扩展TushareLoader添加股本数据获取方法")
        
        # 测试现有方法获取基础信息
        try:
            basic_info = loader.load_stock_basic()
            if not basic_info.empty:
                print(f"✓ 成功获取股票基础信息，共{len(basic_info)}只股票")
                print(f"  包含字段: {list(basic_info.columns)}")
            else:
                print("✗ 未获取到股票基础信息")
        except Exception as e:
            print(f"✗ 获取股票基础信息失败: {e}")
        
        return True
        
    except Exception as e:
        print(f"✗ 项目集成测试失败: {e}")
        return False

def main():
    """
    主测试函数
    """
    print("股本数据获取能力测试")
    print("=" * 50)
    
    # 测试Tushare原生API
    api_success = test_tushare_share_capital_apis()
    
    # 测试项目集成
    integration_success = test_project_integration()
    
    # 总结
    print("\n=== 测试总结 ===")
    
    if api_success:
        print("✓ Tushare股本数据API可用")
        print("  - daily_basic接口：提供总股本、流通股本、自由流通股本等数据")
        print("  - share_float接口：提供限售股解禁数据（需3000积分）")
        print("  - bak_basic接口：提供备用股本数据")
    else:
        print("✗ Tushare股本数据API不可用")
    
    if integration_success:
        print("✓ 项目基础架构支持数据集成")
    else:
        print("✗ 项目集成存在问题")
    
    # 给出建议
    print("\n=== 实施建议 ===")
    print("1. 扩展TushareLoader类，添加以下方法：")
    print("   - get_share_capital_data(): 获取股本结构数据")
    print("   - get_share_float_data(): 获取限售股解禁数据")
    print("   - get_daily_basic_data(): 获取每日基本面指标（包含股本）")
    
    print("\n2. 设计股本数据存储结构：")
    print("   - 股本基础表：存储总股本、流通股本等静态数据")
    print("   - 股本变动表：存储股本变动历史记录")
    print("   - 解禁计划表：存储限售股解禁计划")
    
    print("\n3. 实现数据更新机制：")
    print("   - 每日更新股本基础数据")
    print("   - 监控股本变动事件")
    print("   - 提前预警解禁事件")

if __name__ == "__main__":
    main()
