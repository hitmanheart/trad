#!/usr/bin/env python3
"""
Test script to verify if Tushare 5000 credits can access minute-level data.
测试脚本：验证 Tushare 5000积分是否能访问分钟级数据

This script will test multiple endpoints for minute-level data to confirm the limitations.
"""

import json
import os
import time
import traceback

import tushare as ts


def load_config():
    """Load configuration from config.json and .env files"""
    config = {}

    # Try to load from config.json
    config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
    if os.path.exists(config_path):
        try:
            with open(config_path, encoding='utf-8') as f:
                config_data = json.load(f)
                # Extract tushare token from config
                tushare_config = config_data.get('data_sources', {}).get('tushare', {})
                if tushare_config.get('api_key'):
                    config['tushare_token'] = tushare_config['api_key']
        except Exception as e:
            print(f"Failed to read config.json: {e}")

    # Try to load from .env file
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        try:
            with open(env_path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('TUSHARE_TOKEN=') and not line.endswith('your_tushare_token_here'):
                        token = line.split('=', 1)[1].strip()
                        if token:
                            config['tushare_token'] = token
                            break
        except Exception as e:
            print(f"Failed to read .env file: {e}")

    # Check environment variable
    env_token = os.environ.get('TUSHARE_TOKEN')
    if env_token and env_token != 'your_tushare_token_here':
        config['tushare_token'] = env_token

    return config

def test_tushare_minute_data():
    """Test various Tushare minute-level data endpoints"""
    print("=" * 80)
    print("Tushare 分钟级数据权限测试")
    print("=" * 80)

    # Load configuration
    config = load_config()
    token = config.get('tushare_token')

    if not token:
        print("❌ 错误：未找到 Tushare Token")
        print("请在以下位置之一设置 Token：")
        print("1. .env 文件中的 TUSHARE_TOKEN")
        print("2. config/config.json 中的 data_sources.tushare.api_key")
        print("3. 环境变量 TUSHARE_TOKEN")
        return False

    print(f"✅ Tushare Token 已加载 (长度: {len(token)} 字符)")

    # Initialize Tushare Pro API
    try:
        pro = ts.pro_api(token)
        print("✅ Tushare Pro API 初始化成功")
    except Exception as e:
        print(f"❌ Tushare Pro API 初始化失败: {e}")
        return False

    # Test basic API connectivity with a simple call
    try:
        print("\n🔍 测试基础 API 连接...")
        test_basic = pro.stock_basic(ts_code='000001.SZ', fields='ts_code,symbol,name')
        if not test_basic.empty:
            print(f"✅ 基础 API 测试成功，返回 {len(test_basic)} 条记录")
        else:
            print("⚠️ 基础 API 返回空数据")
    except Exception as e:
        print(f"❌ 基础 API 测试失败: {e}")
        return False

    # Define test parameters
    stock_codes = ['000001.SZ', '600000.SH', '000002.SZ']  # 平安银行、浦发银行、万科A
    start_date = '20231201'  # Recent date for better chance of data
    end_date = '20231201'    # Single day to minimize data volume

    # Test scenarios
    test_scenarios = [
        {
            'name': '分钟级K线数据 (minute_bar)',
            'func': lambda ts_code: pro.minute_bar(ts_code=ts_code, freq='1min', start_date=start_date, end_date=end_date),
            'description': '最基础的分钟级K线接口'
        },
        {
            'name': '5分钟K线数据 (minute_bar)',
            'func': lambda ts_code: pro.minute_bar(ts_code=ts_code, freq='5min', start_date=start_date, end_date=end_date),
            'description': '5分钟周期K线数据'
        },
        {
            'name': '15分钟K线数据 (minute_bar)',
            'func': lambda ts_code: pro.minute_bar(ts_code=ts_code, freq='15min', start_date=start_date, end_date=end_date),
            'description': '15分钟周期K线数据'
        },
        {
            'name': '30分钟K线数据 (minute_bar)',
            'func': lambda ts_code: pro.minute_bar(ts_code=ts_code, freq='30min', start_date=start_date, end_date=end_date),
            'description': '30分钟周期K线数据'
        },
        {
            'name': '60分钟K线数据 (minute_bar)',
            'func': lambda ts_code: pro.minute_bar(ts_code=ts_code, freq='60min', start_date=start_date, end_date=end_date),
            'description': '60分钟周期K线数据'
        }
    ]

    # Test alternative API if minute_bar fails
    alternative_scenarios = [
        {
            'name': 'pro_bar 分钟级数据',
            'func': lambda ts_code: ts.pro_bar(ts_code=ts_code, freq='1min', start_date=start_date, end_date=end_date),
            'description': 'pro_bar 接口获取分钟数据'
        }
    ]

    results = {}

    print(f"\n🎯 测试日期范围: {start_date} 到 {end_date}")
    print(f"🎯 测试股票代码: {', '.join(stock_codes)}")
    print("\n" + "=" * 80)

    for scenario in test_scenarios:
        print(f"\n📊 测试场景: {scenario['name']}")
        print(f"📝 描述: {scenario['description']}")
        print("-" * 60)

        scenario_results = {}

        for stock_code in stock_codes:
            print(f"🔍 测试股票: {stock_code}")

            try:
                # Add delay to respect rate limits
                time.sleep(1)

                # Call the API
                df = scenario['func'](stock_code)

                if df is not None and not df.empty:
                    print(f"✅ 成功获取数据: {len(df)} 条记录")
                    print(f"   数据列: {list(df.columns)}")
                    if len(df) > 0:
                        print(f"   时间范围: {df.iloc[0].get('trade_time', 'N/A')} 到 {df.iloc[-1].get('trade_time', 'N/A')}")
                    scenario_results[stock_code] = {
                        'success': True,
                        'records': len(df),
                        'columns': list(df.columns),
                        'sample_data': df.head(2).to_dict('records') if len(df) > 0 else []
                    }
                else:
                    print("⚠️ 返回空数据")
                    scenario_results[stock_code] = {
                        'success': False,
                        'error': 'Empty data returned'
                    }

            except Exception as e:
                error_msg = str(e)
                print(f"❌ 失败: {error_msg}")
                scenario_results[stock_code] = {
                    'success': False,
                    'error': error_msg
                }

                # Check for specific permission errors
                if any(keyword in error_msg.lower() for keyword in ['权限', 'permission', '积分', 'credit', '不足', 'insufficient']):
                    print(f"🚨 权限相关错误: {error_msg}")
                elif any(keyword in error_msg.lower() for keyword in ['频率', 'rate', 'limit', '限制']):
                    print(f"⏱️ 频率限制错误: {error_msg}")

        results[scenario['name']] = scenario_results

    # If minute_bar failed, try alternative APIs
    if all(not any(result.get('success', False) for result in scenario_results.values())
           for scenario_results in results.values()):
        print("\n⚠️ 所有 minute_bar 测试失败，尝试替代方案...")

        for scenario in alternative_scenarios:
            print(f"\n📊 测试替代方案: {scenario['name']}")
            print(f"📝 描述: {scenario['description']}")
            print("-" * 60)

            scenario_results = {}

            for stock_code in stock_codes:
                print(f"🔍 测试股票: {stock_code}")

                try:
                    time.sleep(1)
                    df = scenario['func'](stock_code)

                    if df is not None and not df.empty:
                        print(f"✅ 成功获取数据: {len(df)} 条记录")
                        scenario_results[stock_code] = {
                            'success': True,
                            'records': len(df),
                            'columns': list(df.columns)
                        }
                    else:
                        print("⚠️ 返回空数据")
                        scenario_results[stock_code] = {
                            'success': False,
                            'error': 'Empty data returned'
                        }

                except Exception as e:
                    error_msg = str(e)
                    print(f"❌ 失败: {error_msg}")
                    scenario_results[stock_code] = {
                        'success': False,
                        'error': error_msg
                    }

            results[scenario['name']] = scenario_results

    # Generate summary report
    print("\n" + "=" * 80)
    print("📋 测试结果总结")
    print("=" * 80)

    total_tests = 0
    successful_tests = 0
    permission_errors = 0

    for scenario_name, scenario_results in results.items():
        print(f"\n📊 {scenario_name}:")
        for stock_code, result in scenario_results.items():
            total_tests += 1
            if result.get('success', False):
                successful_tests += 1
                print(f"  ✅ {stock_code}: 成功 ({result.get('records', 0)} 条记录)")
            else:
                error = result.get('error', 'Unknown error')
                print(f"  ❌ {stock_code}: {error}")
                if any(keyword in error.lower() for keyword in ['权限', 'permission', '积分', 'credit']):
                    permission_errors += 1

    print(f"\n🎯 总测试数: {total_tests}")
    print(f"✅ 成功: {successful_tests}")
    print(f"❌ 失败: {total_tests - successful_tests}")
    print(f"🚨 权限相关错误: {permission_errors}")

    # Conclusion
    print("\n" + "=" * 80)
    print("🏁 结论")
    print("=" * 80)

    if successful_tests == 0:
        if permission_errors > 0:
            print("❌ Tushare 5000积分账户确实无法访问分钟级数据")
            print("💡 建议：")
            print("   1. 升级到更高级的积分套餐")
            print("   2. 使用其他数据源（如 AKShare）获取分钟级数据")
            print("   3. 继续使用日线数据进行策略开发")
        else:
            print("⚠️ 可能是网络或其他技术问题，建议稍后重试")
    elif successful_tests == total_tests:
        print("✅ 所有分钟级数据接口均可正常访问")
        print("🎉 您的 Tushare 账户具有分钟级数据权限")
    else:
        print("⚠️ 部分分钟级数据接口可以访问")
        print("💡 某些频率的数据可能需要更高权限")

    return successful_tests > 0

if __name__ == '__main__':
    try:
        success = test_tushare_minute_data()
        exit_code = 0 if success else 1
        print(f"\n🔚 测试完成，退出码: {exit_code}")
        exit(exit_code)
    except KeyboardInterrupt:
        print("\n🛑 用户中断测试")
        exit(130)
    except Exception as e:
        print(f"\n💥 未预期的错误: {e}")
        traceback.print_exc()
        exit(1)
