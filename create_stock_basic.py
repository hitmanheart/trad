#!/usr/bin/env python3
"""
创建股票基础信息文件
从daily目录的CSV文件中提取股票代码，生成基础信息文件
"""

from pathlib import Path

import pandas as pd


def create_stock_basic_file():
    """创建股票基础信息文件"""

    # 定义路径
    daily_dir = Path("/app/trad_data/unified/raw/stock/daily")
    basic_dir = Path("/app/trad_data/unified/raw/stock/basic")
    basic_file = basic_dir / "stock_basic.csv"

    print(f"扫描目录: {daily_dir}")
    print(f"输出文件: {basic_file}")

    # 确保basic目录存在
    basic_dir.mkdir(parents=True, exist_ok=True)

    # 收集股票基础信息
    stock_info = []

    # 扫描daily目录及其子目录中的CSV文件
    for csv_file in daily_dir.rglob("*.csv"):
        print(f"处理文件: {csv_file}")

        # 从文件名提取股票代码
        stock_code = csv_file.stem.split("_")[0]

        # 尝试读取文件获取更多信息
        try:
            df = pd.read_csv(csv_file, nrows=1)
            if not df.empty:
                # 构建基础信息记录
                stock_info.append(
                    {
                        "ts_code": stock_code,
                        "symbol": stock_code,
                        "name": f"股票{stock_code}",
                        "area": "CN",
                        "industry": "股票",
                        "market": "main",
                        "list_status": "L",
                        "list_date": "20200101",
                    }
                )
                print(f"  -> 提取股票代码: {stock_code}")
        except Exception as e:
            print(f"  -> 读取文件失败: {e}")
            continue

    if stock_info:
        # 创建DataFrame并保存
        df_basic = pd.DataFrame(stock_info)
        df_basic.to_csv(basic_file, index=False, encoding="utf-8")
        print(f"\n成功创建股票基础信息文件: {basic_file}")
        print(f"包含 {len(stock_info)} 只股票的基础信息")

        # 显示前几行
        print("\n文件内容预览:")
        print(df_basic.head())

        return True
    else:
        print("未找到有效的股票数据文件")
        return False


if __name__ == "__main__":
    success = create_stock_basic_file()
    if success:
        print("\n股票基础信息文件创建完成!")
    else:
        print("\n股票基础信息文件创建失败!")
