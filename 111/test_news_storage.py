#!/usr/bin/env python3
"""
新闻数据存储功能测试脚本

测试save_news_data方法的完整功能：
- 数据清洗和标准化
- 智能分类推断
- 内容去重
- 按分类存储
- 置信度评分
"""

import os
import sys

import pandas as pd

# 添加项目路径
sys.path.append('/app')

from core.unified_data_manager import EnhancedDataManager


def create_test_news_data():
    """
    创建测试用的新闻数据
    """
    test_data = [
        {
            'title': '央行降准释放流动性 股市迎来利好',
            'content': (
                '中国人民银行宣布下调存款准备金率0.5个百分点，'
                '向市场释放长期流动性约1万亿元。'
                '此举旨在支持实体经济发展，降低融资成本。'
            ),
            'source': '新华社',
            'date': '2024-01-15',
            'url': 'http://example.com/news1'
        },
        {
            'title': '新能源汽车产业链迎来政策支持',
            'content': (
                '工信部发布新能源汽车产业发展规划，'
                '提出到2025年新能源汽车销量占比达到25%的目标。'
                '相关产业链公司有望受益。'
            ),
            'source': '证券时报',
            'date': '2024-01-15',
            'url': 'http://example.com/news2'
        },
        {
            'title': '腾讯控股发布Q4财报 营收超预期',
            'content': (
                '腾讯控股发布2023年第四季度财报，'
                '营收1547亿元，同比增长7%，超出市场预期。'
                '游戏业务和云服务表现强劲。'
            ),
            'source': '东方财富',
            'date': '2024-01-16',
            'url': 'http://example.com/news3'
        },
        {
            'title': '12月CPI同比下降0.3% 通胀压力缓解',
            'content': (
                '国家统计局发布数据显示，12月份CPI同比下降0.3%，环比持平。'
                '食品价格下降是主要因素，通胀压力进一步缓解。'
            ),
            'source': '国家统计局',
            'date': '2024-01-16',
            'url': 'http://example.com/news4'
        },
        {
            'title': '央行降准释放流动性 股市迎来利好',  # 重复内容测试去重
            'content': (
                '中国人民银行宣布下调存款准备金率0.5个百分点，'
                '向市场释放长期流动性约1万亿元。'
                '此举旨在支持实体经济发展，降低融资成本。'
            ),
            'source': '人民日报',
            'date': '2024-01-15',
            'url': 'http://example.com/news5'
        },
        {
            'title': '',  # 空标题测试数据清洗
            'content': '这是一条空标题的新闻',
            'source': '测试源',
            'date': '2024-01-16',
            'url': 'http://example.com/news6'
        }
    ]
    
    return pd.DataFrame(test_data)

def test_news_storage():
    """
    测试新闻数据存储功能
    """
    print("🧪 开始测试新闻数据存储功能...")
    
    try:
        # 初始化数据管理器
        data_manager = EnhancedDataManager()
        
        # 创建测试数据
        test_data = create_test_news_data()
        print(f"📊 创建测试数据: {len(test_data)} 条记录")
        
        # 显示原始数据
        print("\n📋 原始测试数据:")
        for idx, row in test_data.iterrows():
            print(f"  {idx+1}. [{row['source']}] {row['title'][:30]}...")
        
        # 测试保存功能
        print("\n💾 开始保存新闻数据...")
        result = data_manager.save_news_data(test_data)
        
        if result:
            print("✅ 新闻数据保存成功!")
            
            # 检查保存结果
            print("\n📁 检查保存结果:")
            base_dir = "/app/trad_data/unified/raw/news"
            
            if os.path.exists(base_dir):
                for category in os.listdir(base_dir):
                    category_path = os.path.join(base_dir, category)
                    if os.path.isdir(category_path):
                        files = os.listdir(category_path)
                        print(f"  📂 {category}: {len(files)} 个文件")
                        for file in files[:3]:  # 只显示前3个文件
                            print(f"    📄 {file}")
            else:
                print("  ❌ 保存目录不存在")
                
        else:
            print("❌ 新闻数据保存失败!")
            
    except Exception as e:
        print(f"❌ 测试过程中发生错误: {e}")
        import traceback
        traceback.print_exc()

def test_data_cleaning():
    """
    测试数据清洗功能
    """
    print("\n🧹 测试数据清洗功能...")
    
    try:
        data_manager = EnhancedDataManager()
        
        # 创建包含脏数据的测试集
        dirty_data = pd.DataFrame([
            {
                'title': '  正常标题  ',  # 包含空格
                'content': '  正常内容  ',
                'source': '  正常来源  ',
                'date': '2024-01-15'
            },
            {
                'title': '',  # 空标题
                'content': '有内容但标题为空',
                'source': '测试源',
                'date': '2024-01-15'
            },
            {
                'title': '有标题但内容为空',
                'content': '',  # 空内容
                'source': '测试源',
                'date': '2024-01-15'
            },
            {
                'title': '日期格式错误',
                'content': '测试内容',
                'source': '测试源',
                'date': 'invalid-date'  # 无效日期
            }
        ])
        
        print(f"📊 脏数据记录数: {len(dirty_data)}")
        
        # 执行清洗
        cleaned_data = data_manager._clean_news_data(dirty_data)
        
        print(f"🧽 清洗后记录数: {len(cleaned_data)}")
        
        if len(cleaned_data) > 0:
            print("✅ 数据清洗功能正常")
            print("📋 清洗后的数据:")
            for idx, row in cleaned_data.iterrows():
                print(f"  {idx+1}. [{row['source']}] {row['title']} "
                      f"(分类: {row['category']}, 置信度: {row['confidence_score']:.2f})")
        else:
            print("⚠️  所有数据都被清洗掉了")
            
    except Exception as e:
        print(f"❌ 数据清洗测试失败: {e}")
        import traceback
        traceback.print_exc()

def test_category_inference():
    """
    测试分类推断功能
    """
    print("\n🏷️  测试分类推断功能...")
    
    try:
        data_manager = EnhancedDataManager()
        
        test_cases = [
            {'title': '央行降准政策出台', 'content': '央行宣布降准政策', 'expected': 'policy'},
            {'title': 'GDP增长超预期', 'content': '经济数据显示GDP增长', 'expected': 'macro'},
            {'title': '腾讯发布财报', 'content': '腾讯公司发布季度财报', 'expected': 'company'},
            {'title': '新能源行业发展', 'content': '新能源汽车行业迎来发展', 'expected': 'industry'},
            {'title': '普通新闻', 'content': '这是一条普通新闻', 'expected': 'general'}
        ]
        
        correct_count = 0
        for case in test_cases:
            row = pd.Series({
                'title': case['title'],
                'content': case['content'],
                'source': '测试源'
            })
            
            predicted = data_manager._infer_news_category(row)
            is_correct = predicted == case['expected']
            
            print(f"  📝 '{case['title']}' -> {predicted} {'✅' if is_correct else '❌'}")
            
            if is_correct:
                correct_count += 1
                
        accuracy = correct_count / len(test_cases)
        print(f"\n🎯 分类准确率: {accuracy:.1%} ({correct_count}/{len(test_cases)})")
        
    except Exception as e:
        print(f"❌ 分类推断测试失败: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    print("🚀 新闻数据存储功能测试")
    print("=" * 50)
    
    # 运行所有测试
    test_data_cleaning()
    test_category_inference()
    test_news_storage()
    
    print("\n" + "=" * 50)
    print("🏁 测试完成")
