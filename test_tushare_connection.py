#!/usr/bin/env python3
"""
Tushare连接测试脚本
用于诊断数据加载问题
"""

import tushare as ts

from config.unified_config import get_config


def test_tushare_connection():
    """测试Tushare API连接和数据获取"""
    print("=== Tushare连接测试 ===")

    # 1. 检查配置
    try:
        config = get_config()
        if config is None:
            print("❌ 配置加载失败，config为None")
            # 尝试直接读取配置文件
            import json
            from pathlib import Path

            config_path = Path("config/config.json")
            if config_path.exists():
                with open(config_path, encoding="utf-8") as f:
                    config = json.load(f)
                print("✅ 直接从文件加载配置成功")
            else:
                print(f"❌ 配置文件不存在: {config_path}")
                return False
        token = config.get("data_sources", {}).get("tushare", {}).get("token")
    except Exception as e:
        print(f"❌ 配置加载异常: {e}")
        return False

    if not token:
        print("❌ Token未配置")
        return False

    print(f"✅ Token配置: {token[:10]}...{token[-10:]}")

    # 2. 初始化API
    try:
        ts.set_token(token)
        pro = ts.pro_api()
        print("✅ API初始化成功")
    except Exception as e:
        print(f"❌ API初始化失败: {e}")
        return False

    # 3. 测试基础连接
    try:
        result = pro.stock_basic(exchange="", list_status="L", fields="ts_code,symbol,name")
        print(f"✅ 基础连接成功，获取到 {len(result)} 条股票信息")
    except Exception as e:
        print(f"❌ 基础连接失败: {e}")
        return False

    # 4. 测试具体股票的历史数据
    test_cases = [
        ("000001.SZ", "20240101", "20240131", "2024年1月"),
        ("000001.SZ", "20241201", "20241231", "2024年12月"),
        ("000001.SZ", "20241101", "20241130", "2024年11月"),
    ]

    for ts_code, start_date, end_date, desc in test_cases:
        try:
            daily_data = pro.daily(ts_code=ts_code, start_date=start_date, end_date=end_date)
            if len(daily_data) > 0:
                print(f"✅ {ts_code} {desc}: {len(daily_data)} 条记录")
                print(
                    f"   日期范围: {daily_data['trade_date'].min()} - "
                    f"{daily_data['trade_date'].max()}"
                )
            else:
                print(f"⚠️  {ts_code} {desc}: 无数据")
        except Exception as e:
            print(f"❌ {ts_code} {desc}: 查询失败 - {e}")

    # 5. 检查交易日历
    try:
        cal_data = pro.trade_cal(exchange="SSE", start_date="20240101", end_date="20240131")
        trading_days = cal_data[cal_data["is_open"] == 1]
        print(f"✅ 2024年1月交易日: {len(trading_days)} 天")
        if len(trading_days) > 0:
            print(f"   首个交易日: {trading_days['cal_date'].min()}")
            print(f"   最后交易日: {trading_days['cal_date'].max()}")
    except Exception as e:
        print(f"❌ 交易日历查询失败: {e}")

    return True


if __name__ == "__main__":
    success = test_tushare_connection()
    print(f"\n测试结果: {'成功' if success else '失败'}")
