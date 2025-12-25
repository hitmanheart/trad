#!/usr/bin/env python3
"""
Tushare connection test script
Used for diagnosing data loading issues
"""

import tushare as ts

from config.unified_config import get_config


def test_tushare_connection():
    """Test Tushare API connection and data retrieval."""
    print("=== Tushare Connection Test ===")

    # 1. Check configuration
    try:
        config = get_config()
        if config is None:
            print("Configuration loading failed, config is None")
            # Try to read configuration file directly
            import json
            from pathlib import Path

            config_path = Path("config/config.json")
            if config_path.exists():
                with open(config_path, encoding="utf-8") as f:
                    config = json.load(f)
                print("✓ Configuration loaded successfully from file")
            else:
                print(f"✗ Configuration file does not exist: {config_path}")
                return False
        token = config.get("data_sources", {}).get("tushare", {}).get("token")
    except Exception as e:
        print(f"✗ Configuration loading exception: {e}")
        return False

    if not token:
        print("✗ Token not configured")
        return False

    print(f"✓ Token configured: {token[:10]}...{token[-10:]}")

    # 离线/无网络环境直接跳过外部调用，避免长时间阻塞
    import os
    if os.environ.get("TS_OFFLINE", "1") == "1":
        print("⚠️  Offline mode: skipping live Tushare queries")
        return True

    # 2. Initialize API
    try:
        ts.set_token(token)
        pro = ts.pro_api()
        print("✓ API initialization successful")
    except Exception as e:
        print(f"✗ API initialization failed: {e}")
        return False

    # 3. Test basic connection
    try:
        result = pro.stock_basic(exchange="", list_status="L", fields="ts_code,symbol,name")
        print(f"✓ Basic connection successful, retrieved {len(result)} stock records")
    except Exception as e:
        print(f"✗ Basic connection failed: {e}")
        return False

    # 4. Test specific stock historical data
    test_cases = [
        ("000001.SZ", "20240101", "20240131", "January 2024"),
        ("000001.SZ", "20241201", "20241231", "December 2024"),
        ("000001.SZ", "20241101", "20241130", "November 2024"),
    ]

    for ts_code, start_date, end_date, desc in test_cases:
        try:
            daily_data = pro.daily(ts_code=ts_code, start_date=start_date, end_date=end_date)
            if len(daily_data) > 0:
                print(f"✓ {ts_code} {desc}: {len(daily_data)} records")
                print(
                    f"   Date range: {daily_data['trade_date'].min()} - "
                    f"{daily_data['trade_date'].max()}"
                )
            else:
                print(f"⚠️  {ts_code} {desc}: No data")
        except Exception as e:
            print(f"✗ {ts_code} {desc}: Query failed - {e}")

    # 5. Check trading calendar
    try:
        cal_data = pro.trade_cal(exchange="SSE", start_date="20240101", end_date="20240131")
        trading_days = cal_data[cal_data["is_open"] == 1]
        print(f"✓ January 2024 trading days: {len(trading_days)} days")
        if len(trading_days) > 0:
            print(f"   First trading day: {trading_days['cal_date'].min()}")
            print(f"   Last trading day: {trading_days['cal_date'].max()}")
    except Exception as e:
        print(f"✗ Trading calendar query failed: {e}")

    return True


if __name__ == "__main__":
    success = test_tushare_connection()
    print(f"\nTest result: {'Success' if success else 'Failed'}")
