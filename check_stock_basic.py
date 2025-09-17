#!/usr/bin/env python3

from config.unified_config import UnifiedConfigManager
from trad_data.stock_pool_manager import StockPoolManager


def main():
    try:
        config_manager = UnifiedConfigManager()
        spm = StockPoolManager(config_manager)

        print("检查股票基本信息...")
        result = spm.get_all_stocks()

        print(f"股票基本信息数量: {len(result)}")
        if not result.empty:
            print("前5行数据:")
            print(result.head())
            print(f"列名: {list(result.columns)}")
        else:
            print("无股票基本信息数据")

    except Exception as e:
        print(f"检查失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
