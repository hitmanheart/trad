#!/usr/bin/env python3
"""测试StockBasicInfoService导入和初始化"""

try:
    from core.services.stock_basic_info_service import StockBasicInfoService

    print("✅ 导入成功")

    service = StockBasicInfoService()
    print("✅ 初始化成功")

    # 测试获取股票数据
    stocks_df = service.get_all_stocks(
        exchange="", list_status="L", use_cache=True, force_refresh=False
    )

    if stocks_df is not None and not stocks_df.empty:
        print(f"✅ 获取股票数据成功: {len(stocks_df)} 只股票")
        print(f"列名: {list(stocks_df.columns)}")
        print(f"前3行数据:\n{stocks_df.head(3)}")
    else:
        print("❌ 未获取到股票数据")

except Exception as e:
    print(f"❌ 错误: {str(e)}")
    import traceback

    traceback.print_exc()
