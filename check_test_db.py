#!/usr/bin/env python3
import sqlite3
import sys


def check_test_database():
    """检查测试数据库内容"""
    try:
        conn = sqlite3.connect("/tmp/test_gap_analysis.db")
        cursor = conn.cursor()

        # 检查活跃股票
        cursor.execute("SELECT symbol, name FROM stock_basic WHERE is_active = 1")
        active_stocks = cursor.fetchall()
        print(f"Active stocks ({len(active_stocks)}):")
        for symbol, name in active_stocks:
            print(f"  {symbol}: {name}")

        # 检查测试符号的交易数据
        test_symbols = ["000001.SZ", "000002.SZ"]
        for symbol in test_symbols:
            cursor.execute("SELECT COUNT(*) FROM stock_daily WHERE symbol = ?", (symbol,))
            count = cursor.fetchone()[0]
            print(f"\nStock daily records for {symbol}: {count}")

            if count > 0:
                cursor.execute(
                    "SELECT MIN(trade_date), MAX(trade_date) FROM stock_daily WHERE symbol = ?",
                    (symbol,),
                )
                min_date, max_date = cursor.fetchone()
                print(f"  Date range: {min_date} to {max_date}")

        # 检查交易日历
        cursor.execute("SELECT COUNT(*) FROM trading_calendar WHERE is_trading_day = 1")
        trading_days = cursor.fetchone()[0]
        print(f"\nTrading days: {trading_days}")

        conn.close()

    except Exception as e:
        print(f"Error checking database: {e}")
        sys.exit(1)


if __name__ == "__main__":
    check_test_database()
