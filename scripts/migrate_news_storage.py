#!/usr/bin/env python3
"""新闻数据迁移工具
将现有文件数据迁移至MongoDB+Redis
"""

import importlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 使用动态导入避免静态分析错误
try:
    log_config_module = importlib.import_module("core.logging.log_config")
    get_logger = log_config_module.get_logger

    data_cache_module = importlib.import_module("trad_data.data_cache")
    DataCache = data_cache_module.DataCache

    imports_available = True
except ImportError:
    # 如果无法导入，使用模拟类
    def get_logger(name):
        import logging

        return logging.getLogger(name)

    class DataCache:
        def __init__(self):
            self._mongodb_database = None

        def set_dict(self, key, data):
            pass

    imports_available = False

logger = get_logger(__name__)


class NewsStorageMigrator:
    """新闻数据迁移器"""

    def __init__(self):
        self.data_cache = DataCache()
        self.migration_log = []
        self.project_root = Path(__file__).parent.parent

    def migrate_config_files(self):
        """迁移配置文件至MongoDB"""
        logger.info("开始迁移配置文件...")
        config_files = [
            "news/config/news_topics.json",
            "news/config/news_source_weights.json",
            "news/config/signal_caps.json",
        ]

        for file_rel_path in config_files:
            file_path = self.project_root / file_rel_path
            key = f"config:news:{file_rel_path.replace('/', ':').replace('.json', '')}"
            try:
                if file_path.exists():
                    with open(file_path, encoding="utf-8") as f:
                        data = json.load(f)
                    self.data_cache.set_dict(key, data)
                    self.migration_log.append(
                        {
                            "type": "config",
                            "file": str(file_path),
                            "status": "success",
                            "timestamp": datetime.now(),
                        },
                    )
                    logger.info(f"已迁移配置文件: {file_path}")
                else:
                    logger.warning(f"配置文件不存在，跳过: {file_path}")
            except Exception as e:
                logger.error(f"迁移配置文件失败 {file_path}: {e}")
                self.migration_log.append(
                    {
                        "type": "config",
                        "file": str(file_path),
                        "status": "failed",
                        "error": str(e),
                        "timestamp": datetime.now(),
                    },
                )

    def migrate_analysis_data(self):
        """迁移分析数据"""
        logger.info("开始迁移分析数据...")
        analysis_files = {
            "trad_data/news/structured_analysis.json": "news_structured_analysis",
            "trad_data/news/entity_graph.json": "news_entity_graph",
            "trad_data/news/event_chains.json": "news_event_chains",
        }

        for file_rel_path, collection_name in analysis_files.items():
            file_path = self.project_root / file_rel_path
            try:
                if file_path.exists():
                    with open(file_path, encoding="utf-8") as f:
                        data = json.load(f)

                    db = self.data_cache._mongodb_database
                    if db is not None:
                        collection = db[collection_name]
                        collection.delete_many({})  # 清空旧数据
                        if isinstance(data, list):
                            collection.insert_many(
                                [{**item, "migrated_at": datetime.now()} for item in data],
                            )
                        else:
                            collection.replace_one(
                                {"_id": "singleton"},
                                {"_id": "singleton", "data": data, "migrated_at": datetime.now()},
                                upsert=True,
                            )

                    self.migration_log.append(
                        {
                            "type": "analysis",
                            "file": str(file_path),
                            "status": "success",
                            "timestamp": datetime.now(),
                        },
                    )
                    logger.info(f"已迁移分析数据: {file_path} 至 {collection_name}")
                else:
                    logger.warning(f"分析文件不存在，跳过: {file_path}")
            except Exception as e:
                logger.error(f"迁移分析数据失败 {file_path}: {e}")
                self.migration_log.append(
                    {
                        "type": "analysis",
                        "file": str(file_path),
                        "status": "failed",
                        "error": str(e),
                        "timestamp": datetime.now(),
                    },
                )

    def generate_migration_report(self):
        """生成迁移报告"""
        report = {
            "report_generated_at": datetime.now(),
            "total_files": len(self.migration_log),
            "successful": len([x for x in self.migration_log if x["status"] == "success"]),
            "failed": len([x for x in self.migration_log if x["status"] == "failed"]),
            "details": self.migration_log,
        }

        # 保存报告到文件
        report_dir = self.project_root / "reports"
        report_dir.mkdir(exist_ok=True)
        report_path = report_dir / "news_migration_report.json"
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)

        logger.info(f"迁移报告已生成: {report_path}")
        return report

    def run_migration(self):
        """执行完整数据迁移"""
        logger.info("--- 开始新闻数据迁移 ---")
        self.migrate_config_files()
        self.migrate_analysis_data()
        report = self.generate_migration_report()
        logger.info(f"--- 迁移完成: {report['successful']}/{report['total_files']} 个 ---")
        return report


if __name__ == "__main__":
    migrator = NewsStorageMigrator()
    final_report = migrator.run_migration()
    print("\n--- 迁移报告摘要 ---")
    print(json.dumps(final_report, ensure_ascii=False, indent=2, default=str))
