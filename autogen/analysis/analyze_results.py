import sys

import pandas as pd
import pymongo

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI_SLASH, resolve_mongo_uri


def clear_collection(db_name="autogen_results", collection_name="generations"):
    """Clears the specified collection in MongoDB."""
    try:
        client = pymongo.MongoClient(resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH))
        db = client[db_name]
        collection = db[collection_name]
        result = collection.delete_many({})
        print(f"清除了 {result.deleted_count} 条文档，从集合 '{collection_name}'。")
    except pymongo.errors.ConnectionFailure as e:
        print(f"无法连接到MongoDB: {e}")
    except Exception as e:
        print(f"清除集合时发生错误: {e}")
    finally:
        if "client" in locals() and client:
            client.close()


def analyze_latest_generation(db_name="autogen_results", collection_name="generations"):
    """连接到MongoDB，获取最新一代的数据，并进行分析。
    """
    try:
        client = pymongo.MongoClient(resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH))
        db = client[db_name]
        collection = db[collection_name]

        # 找到最新的一代
        latest_generation_doc = collection.find_one(sort=[("generation", pymongo.DESCENDING)])

        if not latest_generation_doc:
            print("在数据库中没有找到任何进化结果。")
            return

        generation = latest_generation_doc["generation"]
        print(f"--- 分析第 {generation} 代 ---")

        # 分析每个交易员类型的最佳策略和种群
        for trader_type, data in latest_generation_doc["best_strategies_by_trader"].items():
            print(f"\n=== 交易员类型: {trader_type} ===")

            if not data or not isinstance(data, list):
                print("  没有找到该交易员类型的最佳策略或数据格式不正确。")
                continue

            # data 是一个列表，每个元素是一个包含 [strategy_dict, eval_results] 的列表
            # 我们分析第一个（最佳）策略
            best_strategy_pair = data[0]

            # 直接通过索引解包
            strategy_dict, eval_results = best_strategy_pair

            if not strategy_dict or not eval_results:
                print("  数据结构不完整，缺少 'strategy' 或 'evaluation'。")
                continue

            print("\n  [最佳策略]")
            print(f"    ID: {strategy_dict.get('id')}")
            print(f"    交易员类型: {strategy_dict.get('trader_type')}")

            print("\n    [指标配置]")
            for indicator in strategy_dict.get("indicators", []):
                print(f"      - {indicator.get('name')} (ID: {indicator.get('id')})")
                print(f"        参数: {indicator.get('params')}")

            print("\n    [评估结果]")
            performance = eval_results.get("performance", {})
            if performance:
                df = pd.DataFrame.from_dict(performance, orient="index", columns=["Value"])
                print(df)

                if performance.get("total_trades", 0) == 0:
                    print("\n  [诊断]: 策略没有产生任何交易。")
                else:
                    print("\n  [诊断]: 策略产生了交易。")
            else:
                print("    没有找到有效的评估结果。")

    except pymongo.errors.ConnectionFailure as e:
        print(f"无法连接到MongoDB: {e}")
    except Exception as e:
        print(f"分析过程中发生错误: {e}")
    finally:
        if "client" in locals() and client:
            client.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--clear":
        clear_collection()
    else:
        analyze_latest_generation()
