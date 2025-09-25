#!/usr/bin/env python3

import json

import requests

from news.loaders.cls_xinhua_loader import CLS_API_CONFIG, CLSXinhuaNewsLoader


def test_cls_api_detailed():
    print("=== 详细测试财联社API ===")
    
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/91.0.4472.124 Safari/537.36"
        ),
        "Referer": "https://www.cls.cn/",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"
    })
    
    for category, config in CLS_API_CONFIG.items():
        print(f"\n=== 测试 {category} API ===")
        print(f"URL: {config['url']}")
        print(f"参数: {config.get('params', {})}")
        
        try:
            response = session.post(config["url"], json=config.get("params", {}), timeout=10)
            print(f"响应状态码: {response.status_code}")
            print(f"响应头: {dict(response.headers)}")
            
            if response.status_code == 200:
                try:
                    response_json = response.json()
                    print(f"响应JSON结构: {list(response_json.keys())}")
                    
                    # 打印完整响应以分析结构
                    print(f"完整响应内容: {json.dumps(response_json, ensure_ascii=False, indent=2)[:1000]}...")
                    
                    data = response_json.get("data", {})
                    if data:
                        print(f"data字段类型: {type(data)}")
                        if isinstance(data, dict):
                            print(
                                f"data字段键: "
                                f"{list(data.keys())}"
                            )
                        elif isinstance(data, list):
                            print(f"data列表长度: {len(data)}")
                            if data:
                                print(f"第一个元素结构: "
                                      f"{list(data[0].keys()) if isinstance(data[0], dict) else type(data[0])}")
                    else:
                        print("data字段为空或不存在")
                        
                except json.JSONDecodeError as e:
                    print(f"JSON解析失败: {e}")
                    print(f"响应文本: {response.text[:500]}")
            else:
                print(f"请求失败，响应文本: {response.text[:500]}")
                
        except Exception as e:
            print(f"请求异常: {e}")
            import traceback
            traceback.print_exc()

def test_cls_xinhua_loader():
    print("\n\n=== 测试财联社新华社加载器 ===")
    
    loader = CLSXinhuaNewsLoader()
    
    # 测试连通性
    print("\n1. 测试连通性:")
    connectivity = loader.test_connectivity()
    print(f"连通性结果: {connectivity}")
    
    # 获取新闻数据
    print("\n2. 获取新闻数据:")
    try:
        news = loader.fetch_news_data(limit=5)
        print(f"获取到 {len(news) if news else 0} 条新闻")
        
        if news:
            print("\n第一条新闻示例:")
            first_news = news[0]
            for key, value in first_news.items():
                print(f"  {key}: {value}")
    except Exception as e:
        print(f"获取新闻数据时出错: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_cls_api_detailed()
    test_cls_xinhua_loader()
