#!/usr/bin/env python3
"""
结构化新闻分析示例演示

这个脚本展示了如何使用结构化新闻分析功能，包括：
1. 实体关系抽取
2. 事件链追踪
3. 市场反应验证
4. 实时洞察生成
"""

import json
import os
import sys

from datetime import datetime, timedelta

# 添加路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from structured_news_analyzer import StructuredNewsAnalyzer


def demo_basic_analysis():
    """基础结构化分析演示"""
    print("=== 基础结构化新闻分析演示 ===")

    analyzer = StructuredNewsAnalyzer()

    # 示例新闻数据
    sample_news = [
        {
            "title": "央行宣布降准0.5个百分点",
            "content": """中国人民银行决定下调金融机构存款准备金率0.5个百分点，释放长期资金约1万亿元。
            此次降准旨在支持实体经济发展，降低社会融资成本。预计将对银行、地产等行业产生积极影响。""",
            "publish_time": (datetime.now() - timedelta(hours=2)).isoformat(),
            "source": "央行官网",
            "url": "https://www.pbc.gov.cn",
        },
        {
            "title": "银行板块集体大涨，工商银行领涨",
            "content": """受央行降准消息刺激，银行板块今日集体大涨。工商银行涨幅超过5%，建设银行、农业银行等
            银行股涨幅居前。分析师认为降准将直接利好银行业绩。""",
            "publish_time": (datetime.now() - timedelta(hours=1)).isoformat(),
            "source": "新浪财经",
            "url": "https://finance.sina.com.cn",
        },
        {
            "title": "地产板块跟随上涨，万科A表现活跃",
            "content": """降准消息同样刺激地产板块走强，万科A、保利地产等龙头房企股价上涨。市场分析认为
            降准将改善地产行业融资环境，有利于销售回暖。""",
            "publish_time": datetime.now().isoformat(),
            "source": "东方财富",
            "url": "https://finance.eastmoney.com",
        },
    ]

    # 执行分析
    results = analyzer.analyze_structured_news(sample_news)

    print(f"处理新闻数量: {results['total_news']}")
    print(f"识别实体数量: {len(results['entities'])}")
    print(f"识别关系数量: {len(results['relations'])}")
    print(f"事件链数量: {len(results['event_chains'])}")

    # 显示识别的实体
    print("\n=== 识别的实体 ===")
    for entity_name, entity_info in results["entities"].items():
        print(f"- {entity_name} ({entity_info['type']})")

    # 显示识别的关系
    print("\n=== 识别的关系 ===")
    for relation in results["relations"][:5]:  # 只显示前5个
        print(f"- {relation['from']} --{relation['type']}-> {relation['to']}")

    # 显示事件链
    print("\n=== 事件链 ===")
    for chain in results["event_chains"]:
        print(f"链ID: {chain['chain_id']}")
        print(f"事件数量: {len(chain['events'])}")
        print(f"影响范围: {chain['affected_entities']}")
        print()


def demo_market_validation():
    """市场验证演示"""
    print("=== 市场反应验证演示 ===")

    analyzer = StructuredNewsAnalyzer()

    # 模拟带有市场数据的新闻
    news_with_market = [
        {
            "title": "贵州茅台发布超预期财报",
            "content": """贵州茅台发布2024年一季报，营收同比增长18%，净利润增长22%，
            超出市场预期。公司表示将继续扩大产能，提升品牌价值。""",
            "publish_time": (datetime.now() - timedelta(hours=1)).isoformat(),
            "source": "公司公告",
            "related_stocks": ["600519.SH"],  # 贵州茅台
            "market_data": {
                "600519.SH": {
                    "price_change": 0.05,  # 5%涨幅
                    "volume": 1000000,
                    "time": datetime.now().isoformat(),
                }
            },
        }
    ]

    results = analyzer.analyze_structured_news(news_with_market)

    # 显示验证结果
    validation = results.get("validation_metrics", {})
    print(f"实体识别准确率: {validation.get('entity_accuracy', 0):.2%}")
    print(f"事件链覆盖率: {validation.get('chain_coverage', 0):.2%}")
    print(f"市场反应一致性: {validation.get('market_consistency', 0):.2%}")


def demo_real_time_insights():
    """实时洞察演示"""
    print("=== 实时洞察演示 ===")

    analyzer = StructuredNewsAnalyzer()

    # 获取特定实体的洞察
    entity = "工商银行"
    insights = analyzer.get_real_time_insights(entity)

    print(f"实体: {insights['entity']}")
    print(f"风险等级: {insights['risk_level']}")
    print(f"相关实体: {insights['related_entities']}")
    print(f"活跃事件链: {len(insights['active_chains'])}")

    # 显示活跃事件链
    for chain in insights["active_chains"]:
        print(f"  - 事件链: {chain['description']}")
        print(f"    最新事件: {chain['latest_event']}")


def demo_export_import():
    """导出导入演示"""
    print("=== 导出导入演示 ===")

    analyzer = StructuredNewsAnalyzer()

    # 创建一些测试数据
    test_news = [
        {
            "title": "测试新闻",
            "content": "这是一个测试新闻内容",
            "publish_time": datetime.now().isoformat(),
            "source": "测试",
        }
    ]

    # 分析并导出
    results = analyzer.analyze_structured_news(test_news)

    # 导出到文件
    output_file = "structured_news_demo_output.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"结果已导出到: {output_file}")

    # 重新导入并验证
    with open(output_file, encoding="utf-8") as f:
        loaded_results = json.load(f)

    print(f"导入验证成功，包含 {len(loaded_results.get('entities', {}))} 个实体")


def demo_continuous_monitoring():
    """持续监控演示"""
    print("=== 持续监控演示 ===")

    analyzer = StructuredNewsAnalyzer()

    # 模拟持续监控场景
    print("模拟监控工商银行相关新闻...")

    # 获取实时洞察
    insights = analyzer.get_real_time_insights("工商银行")

    # 生成监控报告
    report = {
        "timestamp": datetime.now().isoformat(),
        "entity": "工商银行",
        "summary": {
            "total_news": insights.get("total_news", 0),
            "risk_level": insights.get("risk_level", "unknown"),
            "related_entities": list(insights.get("related_entities", [])),
            "key_events": [],
        },
        "recommendations": [],
    }

    # 基于风险等级给出建议
    if insights["risk_level"] == "high":
        report["recommendations"].append("建议减少相关仓位")
    elif insights["risk_level"] == "medium":
        report["recommendations"].append("建议密切关注")
    else:
        report["recommendations"].append("当前风险较低")

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    print("结构化新闻分析演示程序")
    print("=" * 50)

    try:
        # 运行各个演示
        demo_basic_analysis()
        print("\n")

        demo_market_validation()
        print("\n")

        demo_real_time_insights()
        print("\n")

        demo_export_import()
        print("\n")

        demo_continuous_monitoring()

    except Exception as e:
        print(f"演示过程中出现错误: {e}")
        import traceback

        traceback.print_exc()

    print("\n演示完成！")
