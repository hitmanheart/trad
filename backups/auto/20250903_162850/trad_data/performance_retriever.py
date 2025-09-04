import pandas as pd

from pymongo import MongoClient

from core.logging.log_config import get_logger



class PerformanceRetriever:
"""
负责从性能数据库（如MongoDB）中检索策略的历史表现数据。
"""

    def __init__(self, db_config: dict):
"""
初始化数据库连接。

Args:
db_config (dict): 包含数据库连接信息的字典，例如 host, port, database, collection。
如果为 None，则该检索器将处于禁用状态。
"""
            self.db_config = db_config
            self.client = None
            self.db = None
            self.collection = None
            if self.db_config:
self._connect()
            else:

                def _connect(self):
"""建立到MongoDB的连接。"""
                    if not self.db_config:
logger.error("无法连接，因为数据库配置缺失。")
return
                        try:
                            self.client = MongoClient(self.db_config["host"], self.db_config["port"])
                            self.db = self.client[self.db_config["database"]]
                            self.collection = self.db[self.db_config["collection"]]
logger.info(f"成功连接到性能数据库: {self.db_config['host']}:{self.db_config['port']}")
                            except Exception as e:
                                logger.error(f"连接性能数据库失败: {e}", exc_info=True)
                                self.client = None

                                def get_performance(self, strategy_id: str, start_date=None, end_date=None) -> pd.DataFrame:
"""
获取指定策略在特定时间范围内的每日表现数据。

Args:
strategy_id (str): 策略的唯一标识符。
start_date: 开始日期 (可选)。
end_date: 结束日期 (可选)。

Returns:
pd.DataFrame: 包含每日收益率、波动率等指标的DataFrame，如果找不到数据则返回空的DataFrame。
"""
                                            if not self.client:
logger.error("数据库未连接，无法获取性能数据。")
return pd.DataFrame()

                                                if start_date and end_date:
                                                elif start_date:
                                                    query["date"] = {"$gte": start_date}
                                                elif end_date:
                                                    query["date"] = {"$lte": end_date}

                                                    try:
logger.warning(f"在数据库中未找到策略ID为 '{strategy_id}' 的性能数据。")
return pd.DataFrame()

                                                            # 假设数据中包含 'daily_return' 字段
                                                            if "daily_return" not in df.columns:
logger.warning(f"策略 '{strategy_id}' 的性能数据中缺少 'daily_return' 字段。")

                                                                return df.drop(columns=["_id", "strategy_id"])
                                                                except Exception as e:
                                                                    logger.error(f"从数据库检索策略 '{strategy_id}' 的性能数据时出错: {e}", exc_info=True)
return pd.DataFrame()

                                                                    def close(self):
"""关闭数据库连接。"""
                                                                        if self.client:
self.client.close()
logger.info("性能数据库连接已关闭。")


                                                                            if __name__ == "__main__":
                                                                                # 示例用法
                                                                                # 假设有一个本地运行的MongoDB实例，并且配置在 config.json 中
import json


                                                                                    # 假设这是你的性能数据库配置
"host": "localhost",
"port": 27017,
"database": "performance_db",
"collection": "daily_metrics",



                                                                                    # 示例：获取一个策略的表现数据
                                                                                    # 在实际使用前，需要确保数据库中有数据
                                                                                    # retriever.collection.insert_many([
                                                                                        #     {'date': '2023-01-01', 'strategy_id': 'champion_v1', 'daily_return': 0.01, 'sharpe': 1.5},
                                                                                        #     {'date': '2023-01-02', 'strategy_id': 'champion_v1', 'daily_return': -0.005, 'sharpe': 1.4},
                                                                                        #     {'date': '2023-01-01', 'strategy_id': 'challenger_x', 'daily_return': 0.015, 'sharpe': 1.8},
                                                                                        #     {'date': '2023-01-02', 'strategy_id': 'challenger_x', 'daily_return': -0.002, 'sharpe': 1.7},
                                                                                        # ])

print("冠军策略表现:")

print("\n挑战者策略表现:")
