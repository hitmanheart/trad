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
        print(f"Cleared {result.deleted_count} documents from collection '{collection_name}'")
    except pymongo.errors.ConnectionFailure as e:
        print(f"Failed to connect to MongoDB: {e}")
    except Exception as e:
        print(f"Error occurred while clearing collection: {e}")
    finally:
        if "client" in locals() and client:
            client.close()


def analyze_latest_generation(db_name="autogen_results", collection_name="generations"):
    """
    Connect to MongoDB, retrieve the latest generation data, and perform analysis.
    """
    try:
        client = pymongo.MongoClient("mongodb://mongo:27017/")
        db = client[db_name]
        collection = db[collection_name]

        # Find the latest generation
        latest_generation_doc = collection.find_one(sort=[("generation", pymongo.DESCENDING)])

        if not latest_generation_doc:
            print("No evolution results found in the database.")
            return

        generation = latest_generation_doc["generation"]
        print(f"--- Analyzing Generation {generation} ---")

        # Analyze best strategies and species for each trader type
        for trader_type, data in latest_generation_doc["best_strategies_by_trader"].items():
            print(f"\n=== Trader Type: {trader_type} ===")

            if not data or not isinstance(data, list):
                print(
                    "  No best strategies found for this trader type or data format is incorrect."
                )
                continue

            # data is a list, each element is a tuple [strategy_dict, eval_results]
            # We analyze the first (best) strategy
            best_strategy_pair = data[0]

            # Directly unpack through indexing
            strategy_dict, eval_results = best_strategy_pair

            if not strategy_dict or not eval_results:
                print("  Data structure incomplete, missing 'strategy' or 'evaluation'.")
                continue

            print("\n  [Best Strategy]")
            print(f"    ID: {strategy_dict.get('id')}")
            print(f"    Trader Type: {strategy_dict.get('trader_type')}")

            print("\n    [Indicator Configuration]")
            for indicator in strategy_dict.get("indicators", []):
                print(f"      - {indicator.get('name')} (ID: {indicator.get('id')})")
                print(f"        Parameters: {indicator.get('params')}")

            print("\n    [Evaluation Results]")
            performance = eval_results.get("performance", {})
            if performance:
                df = pd.DataFrame.from_dict(performance, orient="index", columns=["Value"])
                print(df)

                if performance.get("total_trades", 0) == 0:
                    print("\n  [Diagnosis]: Strategy did not produce any trades.")
                else:
                    print("\n  [Diagnosis]: Strategy produced trades.")
            else:
                print("    No valid evaluation results found.")

    except pymongo.errors.ConnectionFailure as e:
        print(f"Failed to connect to MongoDB: {e}")
    except Exception as e:
        print(f"Error occurred during analysis: {e}")
    finally:
        if "client" in locals() and client:
            client.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--clear":
        clear_collection()
    else:
        analyze_latest_generation()
