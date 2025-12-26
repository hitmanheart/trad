"""检查OpponentAnalyzer的MongoDB数据"""

from pymongo import MongoClient

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI_SLASH, resolve_mongo_uri

print("=" * 80)
print("检查OpponentAnalyzer历史分析数据")
print("=" * 80)

try:
    # 连接MongoDB
    client = MongoClient(resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH))
    db = client["trad_db"]
    collection = db["opponent_analysis"]

    # 查询所有成功的分析数据
    query = {"analysis_status": "success"}

    total_count = collection.count_documents(query)
    print(f"\n✅ 找到 {total_count} 条成功的分析记录")

    if total_count > 0:
        # 查看最新5条
        recent = list(collection.find(query).sort("analysis_date", -1).limit(5))

        print("\n最近5条分析记录：")
        for i, record in enumerate(recent, 1):
            symbol = record.get("symbol", "N/A")
            date = record.get("analysis_date", "N/A")
            intent = record.get("opponent_intent", {})
            pattern = intent.get("pattern", "N/A")
            confidence = intent.get("confidence", 0.0)

            print(f"  {i}. {symbol} | {date} | {pattern} | 置信度{confidence:.1%}")

        # 统计分模式数据
        patterns: dict[str, int] = {}
        for record in collection.find(query):
            intent = record.get("opponent_intent", {})
            pattern = intent.get("pattern", "unknown")
            patterns[pattern] = patterns.get(pattern, 0) + 1

        print("\n分模式统计：")
        for pattern, count in sorted(patterns.items(), key=lambda x: x[1], reverse=True):
            print(f"  {pattern:20s}: {count}条")

        print("\n💡 可以使用这些数据进行回测验证")

    else:
        print("\n⚠️ 暂无历史分析数据")
        print("💡 提示：需要先运行OpponentAnalyzer.analyze()生成历史数据")
        print("   可以使用 test_opponent_analyzer_quick.py 生成测试数据")

    print("\n" + "=" * 80)

except Exception as e:
    print(f"\n❌ 检查失败: {e}")
    import traceback

    traceback.print_exc()
