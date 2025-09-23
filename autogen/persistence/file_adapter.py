"""
文件系统持久化适配器

提供基于文件系统的数据持久化功能，支持JSON格式存储
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from .base_adapter import BaseAdapter

logger = logging.getLogger(__name__)


class FileSystemAdapter(BaseAdapter):
    """
    文件系统持久化适配器

    将监控数据和进化结果保存到本地文件系统
    支持JSON格式，按日期和类型组织目录结构
    """

    def __init__(
        self,
        base_path: str = "./data",
        monitoring_subdir: str = "monitoring",
        results_subdir: str = "results",
    ):
        """
        初始化文件系统适配器

        Args:
            base_path: 数据存储根目录
            monitoring_subdir: 监控数据子目录名
            results_subdir: 进化结果子目录名
        """
        self.base_path = Path(base_path)
        self.monitoring_path = self.base_path / monitoring_subdir
        self.results_path = self.base_path / results_subdir

        # 创建必要的目录
        self.monitoring_path.mkdir(parents=True, exist_ok=True)
        self.results_path.mkdir(parents=True, exist_ok=True)

        logger.info(f"FileSystemAdapter initialized with base path: {self.base_path}")

    def save_monitoring_data(self, generation: int, metrics: dict[str, dict[str, Any]]) -> None:
        """
        保存监控数据到文件系统

        Args:
            generation: 代数
            metrics: 监控指标数据
        """
        try:
            timestamp = datetime.utcnow()
            date_str = timestamp.strftime("%Y%m%d")

            # 按日期组织目录
            daily_path = self.monitoring_path / date_str
            daily_path.mkdir(exist_ok=True)

            # 文件名包含代数和时间戳
            filename = f"generation_{generation:06d}_{timestamp.strftime('%H%M%S')}.json"
            file_path = daily_path / filename

            document = {
                "generation": generation,
                "timestamp": timestamp.isoformat(),
                "metrics": metrics,
            }

            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(document, f, indent=2, ensure_ascii=False)

            logger.info(
                f"FileSystemAdapter saved monitoring data for generation {generation} "
                f"to {file_path}"
            )

        except Exception as e:
            logger.error(
                f"FileSystemAdapter failed to save monitoring data for generation {generation}: {e}"
            )
            raise

    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """
        保存单代进化结果到文件系统

        Args:
            generation_data: 包含代数、最佳策略和种群数据的字典

        Returns:
            str: 保存文件的路径
        """
        try:
            timestamp = datetime.utcnow()
            date_str = timestamp.strftime("%Y%m%d")
            generation = generation_data.get("generation", 0)

            # 按日期组织目录
            daily_path = self.results_path / date_str
            daily_path.mkdir(exist_ok=True)

            # 文件名包含代数和时间戳
            filename = f"results_gen_{generation:06d}_{timestamp.strftime('%H%M%S')}.json"
            file_path = daily_path / filename

            document = {**generation_data, "timestamp": timestamp.isoformat()}

            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(document, f, indent=2, ensure_ascii=False)

            logger.info(f"FileSystemAdapter saved generation results to {file_path}")
            return str(file_path)

        except Exception as e:
            logger.error(f"FileSystemAdapter failed to save generation results: {e}")
            raise

    def get_monitoring_history(
        self,
        trader_type: str | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        获取监控历史数据

        Args:
            trader_type: 交易者类型过滤
            start_generation: 起始代数
            end_generation: 结束代数

        Returns:
            List[Dict[str, Any]]: 监控历史数据列表
        """
        try:
            results = []

            # 遍历所有日期目录
            for date_dir in sorted(self.monitoring_path.iterdir()):
                if not date_dir.is_dir():
                    continue

                # 遍历该日期下的所有监控文件
                for file_path in sorted(date_dir.glob("generation_*.json")):
                    try:
                        with open(file_path, encoding="utf-8") as f:
                            data = json.load(f)

                        generation = data.get("generation", 0)

                        # 代数过滤
                        if start_generation is not None and generation < start_generation:
                            continue
                        if end_generation is not None and generation > end_generation:
                            continue

                        # 交易者类型过滤
                        if trader_type:
                            metrics = data.get("metrics", {})
                            if trader_type not in metrics:
                                continue

                        results.append(data)

                    except Exception as e:
                        logger.warning(f"Failed to read monitoring file {file_path}: {e}")
                        continue

            # 按代数排序
            results.sort(key=lambda x: x.get("generation", 0))

            logger.info(f"FileSystemAdapter retrieved {len(results)} monitoring records")
            return results

        except Exception as e:
            logger.error(f"FileSystemAdapter failed to retrieve monitoring history: {e}")
            raise

    def get_generation_results(
        self, generation: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """
        获取进化结果数据

        Args:
            generation: 指定代数，None表示获取所有
            limit: 限制返回数量

        Returns:
            List[Dict[str, Any]]: 进化结果数据列表
        """
        try:
            results = []

            # 遍历所有日期目录
            for date_dir in sorted(self.results_path.iterdir(), reverse=True):
                if not date_dir.is_dir():
                    continue

                # 遍历该日期下的所有结果文件
                for file_path in sorted(date_dir.glob("results_gen_*.json"), reverse=True):
                    try:
                        with open(file_path, encoding="utf-8") as f:
                            data = json.load(f)

                        # 代数过滤
                        if generation is not None:
                            if data.get("generation", 0) != generation:
                                continue

                        results.append(data)

                        # 限制数量
                        if limit and len(results) >= limit:
                            break

                    except Exception as e:
                        logger.warning(f"Failed to read results file {file_path}: {e}")
                        continue

                # 如果已达到限制，跳出外层循环
                if limit and len(results) >= limit:
                    break

            logger.info(f"FileSystemAdapter retrieved {len(results)} generation results")
            return results

        except Exception as e:
            logger.error(f"FileSystemAdapter failed to retrieve generation results: {e}")
            raise

    def close(self) -> None:
        """
        关闭适配器（文件系统无需特殊关闭操作）
        """
        logger.info("FileSystemAdapter closed")

    def __enter__(self):
        """上下文管理器入口"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()
