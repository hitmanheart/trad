#!/usr/bin/env python3
"""
专门测试模式B的4种数据类型

诊断为什么这4种数据类型下载失败
"""

import sys
from pathlib import Path

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

import tushare as ts

from zinfra.config.secret_provider import get_secret_provider

# 初始化
token = get_secret_provider().get_optional("TUSHARE_TOKEN", default="")
if not token:
    raise ValueError("Tushare token未配置（请设置环境变量 TUSHARE_TOKEN）")
ts.set_token(token)
pro = ts.pro_api()

print("=" * 80)
print("模式B数据类型API接口诊断")
print("=" * 80)

# 测试日期
trade_date = "20251015"

print(f"\n测试日期: {trade_date}")

# 1. 测试资金流接口
print("\n1. 资金流向数据 (moneyflow)")
print("-" * 80)
try:
    df = pro.moneyflow(trade_date=trade_date)
    if df is not None and not df.empty:
        print(f"✅ 成功: {len(df)}行数据")
        print(f"   列: {list(df.columns)[:5]}...")
        print(f"   股票数: {df['ts_code'].nunique() if 'ts_code' in df.columns else 'N/A'}")
    else:
        print("⚠️  返回空数据")
        print("   可能原因: 1) 非交易日 2) 数据未更新 3) API权限不足")
except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
    print(f"❌ 错误: {e}")
    print(f"   错误类型: {type(e).__name__}")

# 2. 测试龙虎榜接口
print("\n2. 龙虎榜数据 (top_list)")
print("-" * 80)
try:
    df = pro.top_list(trade_date=trade_date)
    if df is not None and not df.empty:
        print(f"✅ 成功: {len(df)}行数据")
        print(f"   列: {list(df.columns)[:5]}...")
    else:
        print("⚠️  返回空数据")
        print("   可能原因: 当日无龙虎榜数据（正常现象）")
except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
    print(f"❌ 错误: {e}")
    print(f"   错误类型: {type(e).__name__}")

# 3. 增强资金流（项目口径：ENHANCED_MONEY_FLOW；来源为 tushare.moneyflow 归一化）
print("\n3. 增强资金流数据 (enhanced_money_flow)")
print("-" * 80)
try:
    df = pro.moneyflow(trade_date=trade_date)
    if df is not None and not df.empty:
        print(f"✅ 成功: {len(df)}行数据")
        print(f"   列: {list(df.columns)[:5]}...")
    else:
        print("⚠️  返回空数据")
        print("   可能原因: 1) 非交易日 2) 数据未更新")
except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
    print(f"❌ 错误: {e}")
    print(f"   错误类型: {type(e).__name__}")

# 4. 测试大宗交易
print("\n4. 机构资金流数据 (block_trade)")
print("-" * 80)
try:
    df = pro.block_trade(trade_date=trade_date)
    if df is not None and not df.empty:
        print(f"✅ 成功: {len(df)}行数据")
        print(f"   列: {list(df.columns)[:5]}...")
    else:
        print("⚠️  返回空数据")
        print("   可能原因: 当日无大宗交易（正常现象）")
except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
    print(f"❌ 错误: {e}")
    print(f"   错误类型: {type(e).__name__}")

# 5. 检查交易日历
print("\n5. 交易日历验证")
print("-" * 80)
try:
    cal = pro.trade_cal(exchange="SSE", start_date=trade_date, end_date=trade_date)
    if not cal.empty:
        is_open = cal.iloc[0]["is_open"]
        print(f"日期: {trade_date}")
        print(f"是否交易日: {'✅ 是' if is_open == 1 else '❌ 否'}")
    else:
        print("⚠️  无法获取交易日历")
except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
    print(f"❌ 错误: {e}")

# 6. 尝试使用历史交易日
print("\n6. 使用最近的历史交易日测试")
print("-" * 80)
try:
    cal = pro.trade_cal(exchange="SSE", start_date="20251001", end_date="20251015")
    trade_dates = cal[cal["is_open"] == 1]["cal_date"].tolist()

    if trade_dates:
        recent_date = trade_dates[-1]  # 最近的交易日
        print(f"最近的交易日: {recent_date}")

        # 用历史交易日测试资金流
        df = pro.moneyflow(trade_date=recent_date)
        if df is not None and not df.empty:
            print(f"✅ 资金流数据: {len(df)}行")
        else:
            print("⚠️  资金流数据: 无数据")
    else:
        print("⚠️  无法获取交易日")

except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
    print(f"❌ 错误: {e}")

print("\n" + "=" * 80)
print("诊断完成")
print("=" * 80)
