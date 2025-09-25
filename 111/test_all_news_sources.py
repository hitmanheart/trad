#!/usr/bin/env python3
"""
测试所有新闻数据源的状态
"""

from services.news_data_downloader import NewsDataDownloader


def test_all_news_sources():
    """测试所有新闻数据源"""
    downloader = NewsDataDownloader()
    
    print("=== 测试所有新闻数据源 ===")
    
    sources = ['reliable_news', 'cls_xinhua', 'eastmoney']
    
    for source in sources:
        print(f"\n测试 {source}:")
        try:
            # 构造gap参数
            gap = {
                "source": source,
                "date_range": {"start": "2025-01-01", "end": "2025-01-08"},
                "days_back": 7,
                "limit": 3
            }
            data = downloader._download_from_source(source, gap)
            
            if data is None:
                print("获取到 None (失败)")
            elif isinstance(data, list):
                print(f"获取到 {len(data)} 条新闻")
                if data:
                    print(f"第一条: {data[0]['title']}")
                    print(f"来源: {data[0].get('source', 'Unknown')}")
            else:
                print(f"获取到未知类型数据: {type(data)}")
        except Exception as e:
            print(f"错误: {e}")
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    test_all_news_sources()
