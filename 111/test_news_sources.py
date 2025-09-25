#!/usr/bin/env python3
"""
测试新闻数据源的历史数据获取能力
"""

import sys

sys.path.insert(0, '/app')

import traceback

from news.loaders import *


def test_news_sources():
    print('=== 测试新闻数据源历史数据获取能力 ===')
    
    sources = [
        ('ReliableNewsLoader', ReliableNewsLoader),
        ('EastMoneyNewsLoader', EastMoneyNewsLoader),
        ('BaiduEconomicLoader', BaiduEconomicLoader),
        ('NBSNewsLoader', NBSNewsLoader),
        ('CLSXinhuaNewsLoader', CLSXinhuaNewsLoader),
        ('AkShareNewsLoader', AkShareNewsLoader)
    ]
    
    results = {}
    
    for name, loader_class in sources:
        print(f'\n--- 测试 {name} ---')
        try:
            loader = loader_class()
            
            # 测试历史数据获取能力
            if hasattr(loader, 'fetch_news_data'):
                try:
                    # 根据不同加载器使用不同的参数
                    if name == 'ReliableNewsLoader':
                        result = loader.fetch_news_data(symbol='all', days_back=30, limit=5)
                    elif name == 'EastMoneyNewsLoader':
                        result = loader.fetch_news_data(symbol='all', limit=5)
                    elif name == 'BaiduEconomicLoader':
                        result = loader.fetch_news_data(limit=5)
                    else:
                        result = loader.fetch_news_data(limit=5)
                        
                    if result and len(result) > 0:
                        print(f'✅ {name}: 支持历史数据，获取到 {len(result)} 条新闻')
                        # 尝试获取时间字段
                        time_field = None
                        for field in ['publish_time', 'date', 'time', 'created_at']:
                            if field in result[0]:
                                time_field = field
                                break
                        if time_field:
                            print(f'   最新新闻时间: {result[0][time_field]}')
                        results[name] = {'type': 'historical', 'count': len(result), 'status': 'success'}
                    else:
                        print(f'⚠️ {name}: 历史数据接口存在但无数据返回')
                        results[name] = {'type': 'historical', 'count': 0, 'status': 'no_data'}
                except Exception as e:
                    print(f'❌ {name}: 历史数据获取失败 - {str(e)[:100]}')
                    results[name] = {'type': 'historical', 'count': 0, 'status': 'error', 'error': str(e)[:100]}
                    
            elif hasattr(loader, 'fetch_news'):
                try:
                    result = loader.fetch_news(limit=5)
                    if result and len(result) > 0:
                        print(f'⚠️ {name}: 仅支持实时数据，获取到 {len(result)} 条新闻')
                        results[name] = {'type': 'realtime', 'count': len(result), 'status': 'success'}
                    else:
                        print(f'❌ {name}: 实时数据接口无数据返回')
                        results[name] = {'type': 'realtime', 'count': 0, 'status': 'no_data'}
                except Exception as e:
                    print(f'❌ {name}: 实时数据获取失败 - {str(e)[:100]}')
                    results[name] = {'type': 'realtime', 'count': 0, 'status': 'error', 'error': str(e)[:100]}
                    
            elif hasattr(loader, 'fetch_latest_news'):
                try:
                    result = loader.fetch_latest_news(limit=5)
                    if result and len(result) > 0:
                        print(f'⚠️ {name}: 仅支持实时数据，获取到 {len(result)} 条新闻')
                        results[name] = {'type': 'realtime', 'count': len(result), 'status': 'success'}
                    else:
                        print(f'❌ {name}: 实时数据接口无数据返回')
                        results[name] = {'type': 'realtime', 'count': 0, 'status': 'no_data'}
                except Exception as e:
                    print(f'❌ {name}: 实时数据获取失败 - {str(e)[:100]}')
                    results[name] = {'type': 'realtime', 'count': 0, 'status': 'error', 'error': str(e)[:100]}
                    
            else:
                print(f'❌ {name}: 接口不兼容，无fetch_news_data、fetch_news或fetch_latest_news方法')
                results[name] = {'type': 'unknown', 'count': 0, 'status': 'incompatible'}
                
        except Exception as e:
            print(f'❌ {name}: 初始化失败 - {str(e)[:100]}')
            results[name] = {'type': 'unknown', 'count': 0, 'status': 'init_error', 'error': str(e)[:100]}
            traceback.print_exc()
    
    # 汇总结果
    print('\n=== 测试结果汇总 ===')
    historical_sources = []
    realtime_sources = []
    failed_sources = []
    
    for name, result in results.items():
        if result['status'] == 'success':
            if result['type'] == 'historical':
                historical_sources.append(name)
            elif result['type'] == 'realtime':
                realtime_sources.append(name)
        else:
            failed_sources.append(name)
    
    print(f'✅ 支持历史数据的数据源 ({len(historical_sources)}个): {", ".join(historical_sources)}')
    print(f'⚠️ 仅支持实时数据的数据源 ({len(realtime_sources)}个): {", ".join(realtime_sources)}')
    print(f'❌ 测试失败的数据源 ({len(failed_sources)}个): {", ".join(failed_sources)}')
    
    return results

if __name__ == '__main__':
    test_news_sources()
