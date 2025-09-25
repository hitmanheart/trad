#!/usr/bin/env python3
"""
测试股票数量获取
"""

import os

from trad_data.loader.data_loader import DataLoader


def test_stock_count():
    """测试股票数量获取"""
    try:
        # 无需特殊配置初始化

        # 直接从本地CSV文件读取股票基本信息
        data_dir = "/app/trad_data/unified/raw/stock/daily"
        if os.path.exists(data_dir):
            csv_files = [f for f in os.listdir(data_dir) if f.endswith('.csv')]
            print(f"本地CSV文件数量: {len(csv_files)}")
            
            # 从文件名提取股票代码
            stock_codes = []
            for file in csv_files[:10]:  # 只处理前10个文件作为示例
                if '_' in file:
                    code = file.split('_')[0]
                    stock_codes.append(code)
            
            print(f"提取的股票代码示例: {stock_codes}")
            
            # 创建本地数据加载器测试
            try:
                data_loader = DataLoader()
                local_loader = data_loader._get_loader('local')
                print(f"本地数据加载器创建成功: {type(local_loader)}")
                
                # 测试获取股票基本信息
                stock_basic = local_loader.get_stock_basic()
                if stock_basic is not None and not stock_basic.empty:
                    print(f"从本地获取的股票基本信息数量: {len(stock_basic)}")
                    print("前5只股票信息:")
                    print(stock_basic.head())
                else:
                    print("本地数据加载器未能获取股票基本信息")
                    
            except Exception as e:
                print(f"测试本地数据加载器时出错: {e}")
                import traceback
                traceback.print_exc()
        else:
            print(f"本地数据目录不存在: {data_dir}")
            
    except Exception as e:
        print(f"测试失败: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_stock_count()
