import logging
from datetime import datetime
from typing import Any

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from .base_adapter import BaseAdapter

logger = logging.getLogger(__name__)


class ResultPersistence(BaseAdapter):
    """
    结果持久化类，负责将策略评估结果保存到数据库
    实现BaseAdapter接口，提供MongoDB持久化功能
    """

    def __init__(
        self,
        connection_string: str = "mongodb://mongo:27017/",
        database_name: str = "trading_evolution",
        monitoring_collection: str = "monitoring_data",
        results_collection: str = "generation_results",
    ):
        """
        初始化结果持久化实例

        Args:
            connection_string: MongoDB连接字符串
            database_name: 数据库名称
            monitoring_collection: 监控数据集合名
            results_collection: 结果数据集合名
        """
        try:
            self.client = MongoClient(connection_string)
            self.db: Database = self.client[database_name]
            self.monitoring_collection: Collection = self.db[monitoring_collection]
            self.results_collection: Collection = self.db[results_collection]
            logger.info(f"Connected to MongoDB: {database_name}")
        except Exception as e:
            logger.error(f"Failed to connect to MongoDB: {e}")
            raise

    def save_monitoring_data(self, generation: int, metrics: dict[str, dict[str, Any]]) -> None:
        """
        保存监控数据（实现BaseAdapter接口）

        Args:
            generation: 代数
            metrics: 监控指标数据
        """
        try:
            document = {
                "generation": generation,
                "timestamp": datetime.utcnow(),
                "metrics": metrics,
            }
            result = self.monitoring_collection.insert_one(document)
            logger.info(
                f"Saved monitoring data for generation {generation}, ID: {result.inserted_id}"
            )
        except Exception as e:
            logger.error(f"Error saving monitoring data for generation {generation}: {e}")
            raise

    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """
        保存单代进化结果（实现BaseAdapter接口）

        Args:
            generation_data: 包含代数、最佳策略和种群数据的字典

        Returns:
            str: 保存记录的唯一标识符
        """
        try:
            document = {**generation_data, "timestamp": datetime.utcnow()}
            result = self.results_collection.insert_one(document)
            logger.info(f"Saved generation results, ID: {result.inserted_id}")
            return str(result.inserted_id)
        except Exception as e:
            logger.error(f"Error saving generation results: {e}")
            raise

    def get_monitoring_history(
        self,
        trader_type: str | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        获取监控历史数据（实现BaseAdapter接口）

        Args:
            trader_type: 交易者类型过滤
            start_generation: 起始代数
            end_generation: 结束代数

        Returns:
            List[Dict[str, Any]]: 监控历史数据列表
        """
        try:
            query = {}
            if start_generation is not None:
                query["generation"] = {"$gte": start_generation}
            if end_generation is not None:
                if "generation" in query:
                    query["generation"]["$lte"] = end_generation
                else:
                    query["generation"] = {"$lte": end_generation}

            cursor = self.monitoring_collection.find(query).sort("generation", 1)
            results = list(cursor)

            # 如果指定了trader_type，过滤结果
            if trader_type:
                filtered_results = []
                for result in results:
                    if trader_type in result.get("metrics", {}):
                        filtered_results.append(result)
                results = filtered_results

            logger.info(f"Retrieved {len(results)} monitoring records")
            return results
        except Exception as e:
            logger.error(f"Error retrieving monitoring history: {e}")
            raise

    def get_generation_results(
        self, generation: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """
        获取进化结果数据（实现BaseAdapter接口）

        Args:
            generation: 指定代数，None表示获取所有
            limit: 限制返回数量

        Returns:
            List[Dict[str, Any]]: 进化结果数据列表
        """
        try:
            query = {}
            if generation is not None:
                query["generation"] = generation

            cursor = self.results_collection.find(query).sort("generation", -1)
            if limit:
                cursor = cursor.limit(limit)

            results = list(cursor)
            logger.info(f"Retrieved {len(results)} generation results")
            return results
        except Exception as e:
            logger.error(f"Error retrieving generation results: {e}")
            raise

    def close(self) -> None:
        """
        关闭数据库连接（实现BaseAdapter接口）
        """
        if hasattr(self, "client"):
            self.client.close()
            logger.info("MongoDB connection closed")

    def save_generation_result(self, strategy_id: str, generation_data: dict[str, Any]) -> None:
        """
        保存策略生成结果（兼容性方法）

        Args:
            strategy_id: 策略ID
            generation_data: 生成的数据
        """
        try:
            # 兼容旧接口，调用新的实现
            enhanced_data = {"strategy_id": strategy_id, **generation_data}
            self.save_generation_results(enhanced_data)
            logger.info(f"Saved generation result for strategy {strategy_id}")
        except Exception as e:
            logger.error(f"Error saving generation result for strategy {strategy_id}: {e}")
            raise

    def save_evaluation_result(self, strategy_id: str, evaluation_data: dict[str, Any]) -> None:
        """
        保存策略评估结果

        Args:
            strategy_id: 策略ID
            evaluation_data: 评估数据
        """
        try:
            document = {
                "strategy_id": strategy_id,
                "evaluation_data": evaluation_data,
                "timestamp": datetime.utcnow(),
                "type": "evaluation",
            }
            result = self.results_collection.insert_one(document)
            logger.info(
                f"Saved evaluation result for strategy {strategy_id}, ID: {result.inserted_id}"
            )
        except Exception as e:
            logger.error(f"Error saving evaluation result for strategy {strategy_id}: {e}")
            raise

    def get_strategy_results(self, strategy_id: str) -> dict[str, Any]:
        """
        获取策略结果

        Args:
            strategy_id: 策略ID

        Returns:
            策略结果数据
        """
        try:
            query = {"strategy_id": strategy_id}
            results = list(self.results_collection.find(query).sort("timestamp", -1))
            logger.info(f"Retrieved {len(results)} results for strategy {strategy_id}")

            if results:
                # 返回最新的结果，但包含历史记录
                latest_result = results[0]
                latest_result["history"] = results[1:] if len(results) > 1 else []
                return latest_result
            else:
                return {}
        except Exception as e:
            logger.error(f"Error retrieving results for strategy {strategy_id}: {e}")
            raise

    def save_population_results(self, population: list[dict[str, Any]]) -> None:
        """
        保存种群结果

        Args:
            population: 种群数据列表
        """
        try:
            documents = []
            timestamp = datetime.utcnow()

            for i, individual in enumerate(population):
                document = {
                    "individual_id": i,
                    "individual_data": individual,
                    "timestamp": timestamp,
                    "type": "population",
                }
                documents.append(document)

            if documents:
                result = self.results_collection.insert_many(documents)
                logger.info(
                    f"Saved population results for {len(population)} individuals, "
                    f"IDs: {result.inserted_ids}"
                )
        except Exception as e:
            logger.error(f"Error saving population results: {e}")
            raise
