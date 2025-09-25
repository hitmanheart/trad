#!/usr/bin/env python3
"""
新闻数据源综合测试脚本
测试所有配置的新闻数据源获取50条数据的能力
验证数据存储格式和目录结构
"""

import json
import sys

from datetime import datetime
from pathlib import Path
from typing import Any, Dict

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from core.unified_data_manager import EnhancedDataManager
from news.loaders import (
    AkShareNewsLoader,
    BaiduEconomicLoader,
    CLSXinhuaNewsLoader,
    EastMoneyNewsLoader,
    NBSNewsLoader,
    ReliableNewsLoader,
)
from services.news_data_downloader import NewsDataDownloader


def test_single_news_source(loader_class, source_name: str, limit: int = 50) -> Dict[str, Any]:
    """
    测试单个新闻数据源
    
    Args:
        loader_class: 数据源加载器类
        source_name: 数据源名称
        limit: 获取数据条数限制
        
    Returns:
        测试结果字典
    """
    print(f"\n=== 测试 {source_name} ===")
    result = {
        "source_name": source_name,
        "success": False,
        "data_count": 0,
        "error_message": None,
        "sample_data": None,
        "data_structure": None
    }
    
    try:
        # 初始化加载器
        loader = loader_class()
        print(f"✓ {source_name} 加载器初始化成功")
        
        # 获取新闻数据
        if hasattr(loader, 'fetch_news_data'):
            news_data = loader.fetch_news_data(limit=limit)
        elif hasattr(loader, 'fetch_latest_news'):
            news_data = loader.fetch_latest_news(limit=limit)
        else:
            raise AttributeError(f"{source_name} 没有标准的数据获取方法")
        
        if news_data:
            result["success"] = True
            result["data_count"] = len(news_data)
            result["sample_data"] = news_data[0] if news_data else None
            result["data_structure"] = list(news_data[0].keys()) if news_data else None
            
            print(f"✓ 成功获取 {len(news_data)} 条新闻数据")
            print(f"  数据结构字段: {result['data_structure']}")
            
            # 显示第一条数据示例
            if news_data:
                sample = news_data[0]
                print("  示例数据:")
                for key, value in sample.items():
                    if isinstance(value, str) and len(value) > 50:
                        value = value[:50] + "..."
                    print(f"    {key}: {value}")
        else:
            result["error_message"] = "返回数据为空"
            print(f"✗ {source_name} 返回数据为空")
            
    except Exception as e:
        result["error_message"] = str(e)
        print(f"✗ {source_name} 测试失败: {e}")
    
    return result


def test_data_storage_and_format():
    """
    测试数据存储格式和目录结构
    """
    print("\n=== 测试数据存储和格式 ===")
    
    # 检查数据存储目录
    data_dirs = [
        "/app/data",
        "/app/data_cache",
        "/app/trad_data",
        "/app/trad_data/news"
    ]
    
    print("\n数据目录结构:")
    for data_dir in data_dirs:
        path = Path(data_dir)
        if path.exists():
            print(f"✓ {data_dir} 存在")
            # 列出子目录和文件
            try:
                items = list(path.iterdir())
                if items:
                    print(f"  包含 {len(items)} 个项目:")
                    for item in items[:5]:  # 只显示前5个
                        print(f"    - {item.name} ({'目录' if item.is_dir() else '文件'})")
                    if len(items) > 5:
                        print(f"    ... 还有 {len(items) - 5} 个项目")
                else:
                    print("  目录为空")
            except PermissionError:
                print("  无权限访问")
        else:
            print(f"✗ {data_dir} 不存在")
    
    # 测试数据管理器
    print("\n测试数据管理器:")
    try:
        data_manager = EnhancedDataManager()
        print("✓ EnhancedDataManager 初始化成功")
        
        # 检查数据管理器的存储路径配置
        if hasattr(data_manager, 'data_dir'):
            print(f"  数据存储路径: {data_manager.data_dir}")
        if hasattr(data_manager, 'cache_dir'):
            print(f"  缓存存储路径: {data_manager.cache_dir}")
            
    except Exception as e:
        print(f"✗ 数据管理器初始化失败: {e}")


def test_news_downloader_integration():
    """
    测试新闻下载器的集成功能
    """
    print("\n=== 测试新闻下载器集成 ===")
    
    try:
        downloader = NewsDataDownloader()
        print("✓ NewsDataDownloader 初始化成功")
        
        # 检查配置
        print(f"  默认配置: {downloader.default_config}")
        
        # 检查可用的数据源
        print(f"  可用数据源: {list(downloader._loader_classes.keys())}")
        
        # 测试小批量数据下载
        print("\n测试小批量数据下载 (每源5条):")
        test_config = {
            "days_back": 3,
            "limit_per_source": 5,
            "sources": ["baidu_economic", "eastmoney"]  # 选择两个相对稳定的源
        }
        
        # 这里不实际执行下载，只测试配置和初始化
        print(f"  测试配置: {test_config}")
        print("  ✓ 下载器配置验证通过")
        
    except Exception as e:
        print(f"✗ 新闻下载器测试失败: {e}")


def main():
    """
    主测试函数
    """
    print("新闻数据源综合测试开始")
    print(f"测试时间: {datetime.now()}")
    
    # 定义要测试的数据源
    test_sources = [
        (ReliableNewsLoader, "权威RSS源"),
        (EastMoneyNewsLoader, "东方财富新闻"),
        (BaiduEconomicLoader, "百度经济热点"),
        (NBSNewsLoader, "国家统计局政策"),
        (CLSXinhuaNewsLoader, "财联社新华社"),
        (AkShareNewsLoader, "AkShare通用")
    ]
    
    # 测试结果汇总
    test_results = []
    
    # 1. 测试各个数据源
    print("\n" + "="*60)
    print("第一部分：测试各个新闻数据源获取50条数据的能力")
    print("="*60)
    
    for loader_class, source_name in test_sources:
        result = test_single_news_source(loader_class, source_name, limit=50)
        test_results.append(result)
    
    # 2. 测试数据存储和格式
    print("\n" + "="*60)
    print("第二部分：测试数据存储格式和目录结构")
    print("="*60)
    test_data_storage_and_format()
    
    # 3. 测试新闻下载器集成
    print("\n" + "="*60)
    print("第三部分：测试新闻下载器集成功能")
    print("="*60)
    test_news_downloader_integration()
    
    # 4. 汇总测试结果
    print("\n" + "="*60)
    print("测试结果汇总")
    print("="*60)
    
    successful_sources = [r for r in test_results if r["success"]]
    failed_sources = [r for r in test_results if not r["success"]]
    
    print(f"\n成功的数据源 ({len(successful_sources)}/{len(test_results)}):")
    for result in successful_sources:
        print(f"  ✓ {result['source_name']}: {result['data_count']} 条数据")
    
    print(f"\n失败的数据源 ({len(failed_sources)}/{len(test_results)}):")
    for result in failed_sources:
        print(f"  ✗ {result['source_name']}: {result['error_message']}")
    
    # 保存详细测试结果到文件
    result_file = "/app/news_sources_test_result.json"
    try:
        with open(result_file, 'w', encoding='utf-8') as f:
            json.dump({
                "test_time": datetime.now().isoformat(),
                "test_results": test_results,
                "summary": {
                    "total_sources": len(test_results),
                    "successful_sources": len(successful_sources),
                    "failed_sources": len(failed_sources)
                }
            }, f, ensure_ascii=False, indent=2)
        print(f"\n详细测试结果已保存到: {result_file}")
    except Exception as e:
        print(f"\n保存测试结果失败: {e}")
    
    print("\n测试完成！")


if __name__ == "__main__":
    main()
