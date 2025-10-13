#!/usr/bin/env python3
"""
分析结果处理模块
用于处理和分析各种结果数�?"""

import sys

import pandas as pd
import pymongo


def clear_collection(db_name="autogen_results", collection_name="generations"):
    """Clears the specified collection in MongoDB."""
    try:
        client = pymongo.MongoClient("mongodb://mongo:27017/")
        db = client[db_name]
        collection = db[collection_name]
        result = collection.delete_many({})
        print(f"清除 {result.deleted_count} 个文�?从集�?{collection_name}'")
    except pymongo.errors.ConnectionFailure as e:
        print(f"无法连接 MongoDB: {e}")
    except Exception as e:
        print(f"清除集合时发生错�? {e}")
    finally:
        if "client" in locals() and client:
            client.close()


def analyze_latest_generation(db_name="autogen_results", collection_name="generations"):
    """
    连接 MongoDB,获取最新一代的数据并进行统计分�?    """
    try:
        client = pymongo.MongoClient("mongodb://mongo:27017/")
        db = client[db_name]
        collection = db[collection_name]
        
        # 找到最新的一�?        latest_generation_doc = collection.find_one(sort=[("generation", pymongo.DESCENDING)])
        
        if not latest_generation_doc:
            print("数据库中没找到任何进化结�?)
            return
        
        generation = latest_generation_doc["generation"]
        print(f"--- 分析�?{generation} �?---")
        
        # 分析每个交易员类型的决策和种�?        for trader_type, data in latest_generation_doc["best_strategies_by_trader"].items():
            print(f"\n=== 交易员类�? {trader_type} ===")
            
            if not data or not isinstance(data, list):
                print("  没有找到该交易员类型的最佳决策或数据格式不正�?)
                continue
            
            # data 是一个列�?每个元素是一个包含[strategy_dict, eval_results] 的列�?            # 我们分析第一�?最�?策略
            best_strategy_pair = data[0]
            
            # 直接通过索引解包
            strategy_dict, eval_results = best_strategy_pair
            
            if not strategy_dict or not eval_results:
                print("  数据结构不完�?缺少 'strategy' �?'evaluation'")
                continue
            
            print("\n  [最佳决策]")
            print(f"    ID: {strategy_dict.get('id')}")
            print(f"    交易员类�? {strategy_dict.get('trader_type')}")
            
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
                    print("\n  [判断]: 策略没有产生任何交易")
                else:
                    print("\n  [判断]: 策略产生了交�?)
            else:
                print("    没有找到有效的评估结�?)
                
    except pymongo.errors.ConnectionFailure as e:
        print(f"无法连接 MongoDB: {e}")
    except Exception as e:
        print(f"分析过程中发生错�? {e}")
    finally:
        if "client" in locals() and client:
            client.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--clear":
        clear_collection()
    else:
        analyze_latest_generation()
