import os
import sys

# 将项目根目录添加到Python路径
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import json

from datetime import datetime, timedelta

from data.data_loader import DataLoader


def load_config(config_path):
    """
    加载配置文件
    :param config_path: 配置文件路径
    :return: 配置字典
    """
    try:
        with open(config_path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"加载配置文件失败: {e}")
        return {}


if __name__ == "__main__":
    # 加载配置
    config = load_config("../config/stock_pool_config.json")

    # 初始化数据加载器
    loader = DataLoader(config)

    print("===== 股票池示例 =====")

    # 获取股票池
    print("1. 获取股票池...")
    stock_pool = loader.get_stock_pool()
    print(f"股票池大小: {len(stock_pool)}")

    if not stock_pool.empty:
        print("股票池前5只股票:")
        print(stock_pool.head())

    # 更新股票池
    print("\n2. 更新股票池...")
    updated_pool = loader.update_stock_pool()
    print(f"更新后股票池大小: {len(updated_pool)}")

    # 加载股票池数据（最近30天）
    print("\n3. 加载股票池数据（最近30天）...")
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

    # 注意：这将加载股票池中的所有股票数据，可能需要较长时间
    # 为了演示，我们可以选择只加载前5只股票
    if not stock_pool.empty:
        # 只选择前5只股票
        sample_stocks = stock_pool.head(5)["ts_code"].tolist()
        print(f"加载样本股票数据: {sample_stocks}")

        stock_data = {}
        for ts_code in sample_stocks:
            try:
                print(f"加载股票 {ts_code} 数据...")
                df = loader.load_stock_data(ts_code, start_date, end_date)
                if not df.empty:
                    stock_data[ts_code] = df
                    print(f"成功加载 {ts_code} 数据，形状: {df.shape}")
                else:
                    print(f"未找到 {ts_code} 数据")
            except Exception as e:
                print(f"加载 {ts_code} 数据失败: {e}")

    print("\n===== 示例结束 =====")
