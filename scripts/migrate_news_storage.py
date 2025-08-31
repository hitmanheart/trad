#!/usr/bin/env python3
"""
新闻政策分析官数据迁移脚本
将现有的文件存储数据迁移到MongoDB+Redis
"""

import json
import os
import sys

from datetime import datetime
from pathlib import Path

# 添加项目根目录到路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.logging.log_config import get_logger
from trad_data.data_cache import DataCache

logger = get_logger(__name__)


class NewsStorageMigrator:
    """新闻存储迁移器"""

    def __init__(self):
        self.data_cache = DataCache()
        self.migration_log = []

    def migrate_config_files(self):
        """迁移配置文件到MongoDB"""
        logger.info("开始迁移配置文件...")

        config_files = [
            "news/config/news_topics.json",
            "news/config/news_source_weights.json",
            "news/config/signal_caps.json",
        ]

        for file_path in config_files:
            try:
                if os.path.exists(file_path):
                    with open(file_path, encoding="utf-8") as f:
                        data = json.load(f)

                    # 保存到MongoDB
                    collection_name = f"config_{Path(file_path).stem}"
                    self.data_cache._mongodb_database[collection_name].replace_one(
                        {"_id": "current"}, {"_id": "current", "data": data, "updated_at": datetime.now()}, upsert=True
                    )

                    self.migration_log.append(
                        {"type": "config", "file": file_path, "status": "success", "timestamp": datetime.now()}
                    )
                    logger.info(f"已迁移配置文件: {file_path}")

            except Exception as e:
                logger.error(f"迁移配置文件失败 {file_path}: {e}")
                self.migration_log.append(
                    {
                        "type": "config",
                        "file": file_path,
                        "status": "failed",
                        "error": str(e),
                        "timestamp": datetime.now(),
                    }
                )

    def migrate_analysis_data(self):
        """迁移分析数据"""
        logger.info("开始迁移分析数据...")

        data_files = [
            "trad_data/news/structured_analysis.json",
            "trad_data/news/entity_graph.json",
            "trad_data/news/event_chains.json",
        ]

        for file_path in data_files:
            try:
                if os.path.exists(file_path):
                    with open(file_path, encoding="utf-8") as f:
                        data = json.load(f)

                    # 保存到MongoDB
                    collection_name = f"analysis_{Path(file_path).stem}"
                    if isinstance(data, list):
                        # 批量插入
                        self.data_cache._mongodb_database[collection_name].delete_many({})
                        self.data_cache._mongodb_database[collection_name].insert_many(
                            [{"_id": i, **item, "migrated_at": datetime.now()} for i, item in enumerate(data)]
                        )
                    else:
                        # 单文档保存
                        self.data_cache._mongodb_database[collection_name].replace_one(
                            {"_id": "current"},
                            {"_id": "current", "data": data, "migrated_at": datetime.now()},
                            upsert=True,
                        )

                    self.migration_log.append(
                        {"type": "analysis", "file": file_path, "status": "success", "timestamp": datetime.now()}
                    )
                    logger.info(f"已迁移分析数据: {file_path}")

            except Exception as e:
                logger.error(f"迁移分析数据失败 {file_path}: {e}")
                self.migration_log.append(
                    {
                        "type": "analysis",
                        "file": file_path,
                        "status": "failed",
                        "error": str(e),
                        "timestamp": datetime.now(),
                    }
                )

    def generate_migration_report(self):
        """生成迁移报告"""
        report = {
            "migration_timestamp": datetime.now(),
            "total_files": len(self.migration_log),
            "successful": len([x for x in self.migration_log if x["status"] == "success"]),
            "failed": len([x for x in self.migration_log if x["status"] == "failed"]),
            "details": self.migration_log,
        }

        # 保存报告到MongoDB
        self.data_cache._mongodb_database["migration_reports"].insert_one(report)

        # 保存到文件
        with open("reports/news_migration_report.json", "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)

        logger.info("迁移报告已生成")
        return report

    def run_migration(self):
        """执行完整迁移"""
        logger.info("开始新闻存储迁移...")

        # 创建报告目录
        os.makedirs("reports", exist_ok=True)

        # 执行迁移
        self.migrate_config_files()
        self.migrate_analysis_data()

        # 生成报告
        report = self.generate_migration_report()

        logger.info(f"迁移完成: {report['successful']}/{report['total_files']} 成功")
        return report


if __name__ == "__main__":
    migrator = NewsStorageMigrator()
    report = migrator.run_migration()
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
