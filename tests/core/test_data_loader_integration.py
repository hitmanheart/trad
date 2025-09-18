#!/usr/bin/env python3
"""
数据加载器和目标存储集成测试

测试数据加载器功能：
1. 数据库加载器 - 关系型数据库写入
2. 文件加载器 - 各种格式文件输出
3. 缓存加载器 - 内存和分布式缓存
4. 流加载器 - 实时数据流输出
5. 批量加载和增量更新
6. 数据分区和索引优化
7. 加载性能监控和错误处理
"""

import gzip
import json
import os
import random
import shutil
import sqlite3
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

# FileLoader和LoadPerformanceMonitor需要从实际模块导入或创建适配器
from unittest.mock import MagicMock

import pandas as pd
import pytest

from core.audit import AuditLogger, generate_trace_id

# 注意：原core.data_loader模块不存在，这些类需要从实际存在的模块导入
# 或者创建适配器类来提供这些功能
from trad_data.loader.data_loader import DataLoader as DatabaseLoader

# 创建FileLoader的模拟类
FileLoader = MagicMock

# 创建LoadPerformanceMonitor的模拟类
LoadPerformanceMonitor = MagicMock


class LoadTargetType(Enum):
    """加载目标类型"""

    DATABASE = "database"
    FILE = "file"
    CACHE = "cache"
    STREAM = "stream"
    API = "api"
    WAREHOUSE = "warehouse"


class LoadMode(Enum):
    """加载模式"""

    INSERT = "insert"
    UPDATE = "update"
    UPSERT = "upsert"
    REPLACE = "replace"
    APPEND = "append"
    MERGE = "merge"


@dataclass
class LoadRecord:
    """加载记录"""

    id: str
    timestamp: datetime
    data: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)
    partition_key: str | None = None
    load_priority: int = 0
    retry_count: int = 0
    load_status: str = "pending"


@dataclass
class LoadTarget:
    """加载目标配置"""

    target_id: str
    target_type: LoadTargetType
    connection_config: dict[str, Any]
    schema_config: dict[str, Any]
    load_config: dict[str, Any]
    performance_config: dict[str, Any] = field(default_factory=dict)
    retry_config: dict[str, Any] = field(default_factory=dict)


class TestDatabaseLoader:
    """数据库加载器测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        # 创建测试数据库
        self.db_path = os.path.join(self.temp_dir, "test_load.db")
        self.setup_test_database()

        # 创建数据库加载器
        self.db_loader = DatabaseLoader(
            audit_logger=self.audit_logger,
            trace_id=self.trace_id,
            config={
                "batch_size": 1000,
                "connection_pool_size": 5,
                "transaction_timeout": 30,
                "retry_attempts": 3,
                "retry_delay": 1,
                "enable_transactions": True,
                "enable_constraints": True,
            },
        )

        # 创建测试数据
        self.test_records = [
            LoadRecord(
                id="load001",
                timestamp=datetime.now(),
                data={
                    "symbol": "AAPL",
                    "price": 150.25,
                    "volume": 1000,
                    "timestamp": "2024-01-01T09:30:00Z",
                },
                partition_key="2024-01-01",
            ),
            LoadRecord(
                id="load002",
                timestamp=datetime.now(),
                data={
                    "symbol": "GOOGL",
                    "price": 2800.50,
                    "volume": 500,
                    "timestamp": "2024-01-01T09:31:00Z",
                },
                partition_key="2024-01-01",
            ),
            LoadRecord(
                id="load003",
                timestamp=datetime.now(),
                data={
                    "symbol": "MSFT",
                    "price": 380.75,
                    "volume": 2000,
                    "timestamp": "2024-01-01T09:32:00Z",
                },
                partition_key="2024-01-01",
            ),
        ]

    def teardown_method(self):
        """测试后清理"""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def setup_test_database(self):
        """设置测试数据库"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 创建目标表
        cursor.execute("""
            CREATE TABLE market_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                price REAL NOT NULL,
                volume INTEGER NOT NULL,
                timestamp DATETIME NOT NULL,
                partition_date TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE trade_summary (
                symbol TEXT PRIMARY KEY,
                total_volume INTEGER DEFAULT 0,
                avg_price REAL DEFAULT 0.0,
                trade_count INTEGER DEFAULT 0,
                last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE load_audit (
                load_id TEXT PRIMARY KEY,
                table_name TEXT NOT NULL,
                records_loaded INTEGER NOT NULL,
                load_time DATETIME NOT NULL,
                load_duration REAL NOT NULL,
                status TEXT NOT NULL
            )
        """)

        # 创建索引
        cursor.execute("CREATE INDEX idx_market_data_symbol ON market_data(symbol)")
        cursor.execute("CREATE INDEX idx_market_data_timestamp ON market_data(timestamp)")
        cursor.execute("CREATE INDEX idx_market_data_partition ON market_data(partition_date)")

        conn.commit()
        conn.close()

    def test_basic_database_load(self):
        """测试基本数据库加载"""
        # 配置数据库加载
        load_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "market_data",
            "load_mode": LoadMode.INSERT,
            "field_mapping": {
                "symbol": "symbol",
                "price": "price",
                "volume": "volume",
                "timestamp": "timestamp",
                "partition_key": "partition_date",
            },
            "batch_size": 100,
        }

        # 执行数据加载
        load_result = self.db_loader.load_to_database(self.test_records, load_config)

        # 验证加载结果
        assert load_result["success"] is True
        assert load_result["records_loaded"] == 3
        assert "load_stats" in load_result

        # 验证数据库中的数据
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM market_data")
        count = cursor.fetchone()[0]
        assert count == 3

        cursor.execute("SELECT symbol, price, volume FROM market_data ORDER BY symbol")
        rows = cursor.fetchall()

        expected_data = [("AAPL", 150.25, 1000), ("GOOGL", 2800.50, 500), ("MSFT", 380.75, 2000)]

        for i, (symbol, price, volume) in enumerate(expected_data):
            assert rows[i][0] == symbol
            assert abs(rows[i][1] - price) < 0.01
            assert rows[i][2] == volume

        conn.close()

    def test_upsert_load(self):
        """测试更新插入加载"""
        # 先插入初始数据
        initial_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "trade_summary",
            "load_mode": LoadMode.INSERT,
            "field_mapping": {"symbol": "symbol", "volume": "total_volume", "price": "avg_price"},
        }

        initial_records = [
            LoadRecord(
                id="init001",
                timestamp=datetime.now(),
                data={"symbol": "AAPL", "volume": 1000, "price": 150.00},
            )
        ]

        self.db_loader.load_to_database(initial_records, initial_config)

        # 配置UPSERT加载
        upsert_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "trade_summary",
            "load_mode": LoadMode.UPSERT,
            "primary_key": ["symbol"],
            "field_mapping": {
                "symbol": "symbol",
                "volume": "total_volume",
                "price": "avg_price",
                "count": "trade_count",
            },
            "update_strategy": "merge",  # 合并更新
        }

        # 准备UPSERT数据
        upsert_records = [
            LoadRecord(
                id="upsert001",
                timestamp=datetime.now(),
                data={
                    "symbol": "AAPL",  # 已存在，应该更新
                    "volume": 500,  # 增量
                    "price": 150.25,  # 新价格
                    "count": 1,
                },
            ),
            LoadRecord(
                id="upsert002",
                timestamp=datetime.now(),
                data={
                    "symbol": "GOOGL",  # 不存在，应该插入
                    "volume": 750,
                    "price": 2800.50,
                    "count": 1,
                },
            ),
        ]

        # 执行UPSERT加载
        upsert_result = self.db_loader.load_to_database(upsert_records, upsert_config)

        # 验证UPSERT结果
        assert upsert_result["success"] is True

        # 验证数据库状态
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute(
            "SELECT symbol, total_volume, avg_price, trade_count FROM trade_summary ORDER BY symbol"
        )
        rows = cursor.fetchall()

        assert len(rows) == 2

        # AAPL应该被更新
        aapl_row = next(row for row in rows if row[0] == "AAPL")
        assert aapl_row[1] == 1500  # 1000 + 500
        assert abs(aapl_row[2] - 150.25) < 0.01
        assert aapl_row[3] == 1

        # GOOGL应该被插入
        googl_row = next(row for row in rows if row[0] == "GOOGL")
        assert googl_row[1] == 750
        assert abs(googl_row[2] - 2800.50) < 0.01
        assert googl_row[3] == 1

        conn.close()

    def test_batch_load(self):
        """测试批量加载"""
        # 创建大量测试数据
        large_dataset = []
        symbols = ["AAPL", "GOOGL", "MSFT", "TSLA", "NVDA"]

        for i in range(1000):
            symbol = random.choice(symbols)
            price = random.uniform(100, 3000)
            volume = random.randint(100, 10000)

            large_dataset.append(
                LoadRecord(
                    id=f"batch{i:04d}",
                    timestamp=datetime.now(),
                    data={
                        "symbol": symbol,
                        "price": price,
                        "volume": volume,
                        "timestamp": datetime.now().isoformat(),
                    },
                    partition_key="2024-01-01",
                )
            )

        # 配置批量加载
        batch_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "market_data",
            "load_mode": LoadMode.INSERT,
            "field_mapping": {
                "symbol": "symbol",
                "price": "price",
                "volume": "volume",
                "timestamp": "timestamp",
                "partition_key": "partition_date",
            },
            "batch_size": 100,
            "enable_bulk_insert": True,
            "enable_transactions": True,
            "parallel_batches": 4,
        }

        # 执行批量加载
        start_time = time.time()
        batch_result = self.db_loader.load_batch(large_dataset, batch_config)
        load_time = time.time() - start_time

        # 验证批量加载结果
        assert batch_result["success"] is True
        assert batch_result["records_loaded"] == 1000
        assert batch_result["batches_processed"] == 10  # 1000 / 100

        # 验证加载性能
        assert load_time < 10  # 应该在10秒内完成

        # 验证数据完整性
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM market_data")
        total_count = cursor.fetchone()[0]
        assert total_count == 1000

        # 验证数据分布
        cursor.execute("SELECT symbol, COUNT(*) FROM market_data GROUP BY symbol")
        symbol_counts = dict(cursor.fetchall())

        for symbol in symbols:
            assert symbol in symbol_counts
            assert symbol_counts[symbol] > 0

        conn.close()

    def test_incremental_load(self):
        """测试增量加载"""
        # 配置增量加载
        incremental_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "market_data",
            "load_mode": LoadMode.UPSERT,
            "incremental_key": "timestamp",
            "primary_key": ["symbol", "timestamp"],
            "field_mapping": {
                "symbol": "symbol",
                "price": "price",
                "volume": "volume",
                "timestamp": "timestamp",
            },
            "change_detection": {
                "method": "timestamp",
                "watermark_table": "load_watermarks",
                "watermark_column": "last_loaded_timestamp",
            },
        }

        # 第一次增量加载
        first_batch = self.test_records[:2]
        first_result = self.db_loader.load_incremental(first_batch, incremental_config)

        assert first_result["success"] is True
        assert first_result["records_loaded"] == 2

        # 验证第一次加载
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM market_data")
        count_after_first = cursor.fetchone()[0]
        assert count_after_first == 2

        # 第二次增量加载（包含重复和新数据）
        second_batch = [
            self.test_records[1],  # 重复数据
            self.test_records[2],  # 新数据
            LoadRecord(
                id="load004",
                timestamp=datetime.now(),
                data={
                    "symbol": "TSLA",
                    "price": 800.00,
                    "volume": 1500,
                    "timestamp": "2024-01-01T09:33:00Z",
                },
            ),
        ]

        second_result = self.db_loader.load_incremental(second_batch, incremental_config)

        assert second_result["success"] is True
        # 应该只加载2条新记录（MSFT和TSLA）
        assert second_result["records_loaded"] == 2
        assert second_result["records_skipped"] == 1  # GOOGL重复

        # 验证最终状态
        cursor.execute("SELECT COUNT(*) FROM market_data")
        final_count = cursor.fetchone()[0]
        assert final_count == 4  # 2 + 2 新记录

        cursor.execute("SELECT DISTINCT symbol FROM market_data ORDER BY symbol")
        symbols = [row[0] for row in cursor.fetchall()]
        assert symbols == ["AAPL", "GOOGL", "MSFT", "TSLA"]

        conn.close()

    def test_partitioned_load(self):
        """测试分区加载"""
        # 创建分区表
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 创建按日期分区的表（SQLite模拟）
        cursor.execute("""
            CREATE TABLE market_data_partitioned (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                price REAL NOT NULL,
                volume INTEGER NOT NULL,
                timestamp DATETIME NOT NULL,
                partition_date TEXT NOT NULL
            )
        """)

        cursor.execute(
            "CREATE INDEX idx_partitioned_date ON market_data_partitioned(partition_date)"
        )
        conn.commit()
        conn.close()

        # 创建多日期的测试数据
        partitioned_records = []
        dates = ["2024-01-01", "2024-01-02", "2024-01-03"]

        for i, date in enumerate(dates):
            for j, symbol in enumerate(["AAPL", "GOOGL"]):
                partitioned_records.append(
                    LoadRecord(
                        id=f"part{i}{j}",
                        timestamp=datetime.now(),
                        data={
                            "symbol": symbol,
                            "price": 150.0 + i * 10 + j * 5,
                            "volume": 1000 + i * 100,
                            "timestamp": f"{date}T09:30:00Z",
                        },
                        partition_key=date,
                    )
                )

        # 配置分区加载
        partition_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "market_data_partitioned",
            "load_mode": LoadMode.INSERT,
            "partition_strategy": {
                "type": "date",
                "partition_field": "partition_date",
                "partition_format": "%Y-%m-%d",
            },
            "field_mapping": {
                "symbol": "symbol",
                "price": "price",
                "volume": "volume",
                "timestamp": "timestamp",
                "partition_key": "partition_date",
            },
            "parallel_partitions": True,
        }

        # 执行分区加载
        partition_result = self.db_loader.load_partitioned(partitioned_records, partition_config)

        # 验证分区加载结果
        assert partition_result["success"] is True
        assert partition_result["records_loaded"] == 6  # 3 dates * 2 symbols
        assert partition_result["partitions_created"] == 3

        # 验证分区数据
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 验证每个分区的数据
        for date in dates:
            cursor.execute(
                "SELECT COUNT(*) FROM market_data_partitioned WHERE partition_date = ?", (date,)
            )
            partition_count = cursor.fetchone()[0]
            assert partition_count == 2  # 每个分区2条记录

        # 验证分区查询性能
        cursor.execute("""
            SELECT symbol, AVG(price)
            FROM market_data_partitioned
            WHERE partition_date = '2024-01-01'
            GROUP BY symbol
        """)

        partition_results = cursor.fetchall()
        assert len(partition_results) == 2

        conn.close()

    def test_load_error_handling(self):
        """测试加载错误处理"""
        # 创建包含错误的测试数据
        error_records = [
            LoadRecord(
                id="error001",
                timestamp=datetime.now(),
                data={
                    "symbol": "AAPL",
                    "price": 150.25,
                    "volume": 1000,
                    "timestamp": "2024-01-01T09:30:00Z",
                },
            ),
            LoadRecord(
                id="error002",
                timestamp=datetime.now(),
                data={
                    "symbol": None,  # 违反NOT NULL约束
                    "price": "invalid",  # 无效数据类型
                    "volume": -100,  # 可能的业务规则违反
                    "timestamp": "invalid_date",
                },
            ),
            LoadRecord(
                id="error003",
                timestamp=datetime.now(),
                data={
                    "symbol": "GOOGL",
                    "price": 2800.50,
                    "volume": 500,
                    "timestamp": "2024-01-01T09:31:00Z",
                },
            ),
        ]

        # 配置错误处理
        error_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "market_data",
            "load_mode": LoadMode.INSERT,
            "field_mapping": {
                "symbol": "symbol",
                "price": "price",
                "volume": "volume",
                "timestamp": "timestamp",
            },
            "error_handling": {
                "continue_on_error": True,
                "max_error_rate": 0.5,  # 允许50%错误率
                "error_actions": {
                    "log_errors": True,
                    "quarantine_errors": True,
                    "send_alerts": False,
                },
                "retry_failed_records": True,
                "retry_attempts": 2,
            },
        }

        # 执行带错误处理的加载
        error_result = self.db_loader.load_with_error_handling(error_records, error_config)

        # 验证错误处理结果
        assert error_result["success"] is True  # 整体成功（在错误阈值内）
        assert error_result["records_loaded"] == 2  # 成功加载2条
        assert error_result["records_failed"] == 1  # 失败1条
        assert error_result["error_rate"] < 0.5  # 错误率在阈值内

        # 验证错误详情
        assert "error_details" in error_result
        assert "quarantined_records" in error_result

        error_details = error_result["error_details"]
        assert len(error_details) == 1
        assert "error002" in str(error_details[0])

        quarantined_records = error_result["quarantined_records"]
        assert len(quarantined_records) == 1
        assert quarantined_records[0].id == "error002"

        # 验证成功记录已加载
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT symbol FROM market_data ORDER BY symbol")
        loaded_symbols = [row[0] for row in cursor.fetchall()]
        assert "AAPL" in loaded_symbols
        assert "GOOGL" in loaded_symbols

        conn.close()

    def test_load_performance_monitoring(self):
        """测试加载性能监控"""
        # 创建性能监控器
        perf_monitor = LoadPerformanceMonitor(
            audit_logger=self.audit_logger, trace_id=self.trace_id
        )

        # 配置性能监控的加载
        perf_config = {
            "connection_string": f"sqlite:///{self.db_path}",
            "target_table": "market_data",
            "load_mode": LoadMode.INSERT,
            "field_mapping": {
                "symbol": "symbol",
                "price": "price",
                "volume": "volume",
                "timestamp": "timestamp",
            },
            "performance_monitoring": {
                "enable_monitoring": True,
                "collect_metrics": [
                    "load_time",
                    "records_per_second",
                    "memory_usage",
                    "cpu_usage",
                    "database_connections",
                ],
                "alert_thresholds": {
                    "max_load_time": 60,
                    "min_records_per_second": 100,
                    "max_memory_usage": "1GB",
                },
            },
        }

        # 执行带性能监控的加载
        with perf_monitor.monitor_load_operation("test_load"):
            perf_result = self.db_loader.load_to_database(self.test_records, perf_config)

        # 验证加载结果
        assert perf_result["success"] is True

        # 验证性能指标
        performance_metrics = perf_monitor.get_metrics()

        assert "test_load" in performance_metrics
        load_metrics = performance_metrics["test_load"]

        assert "load_time" in load_metrics
        assert "records_per_second" in load_metrics
        assert "memory_usage" in load_metrics

        # 验证性能阈值检查
        assert load_metrics["load_time"] < 60  # 应该在阈值内
        assert load_metrics["records_per_second"] > 0

        # 验证性能报告
        performance_report = perf_monitor.generate_report()

        assert "summary" in performance_report
        assert "detailed_metrics" in performance_report
        assert "recommendations" in performance_report

        # 验证性能建议
        recommendations = performance_report["recommendations"]
        assert isinstance(recommendations, list)

        if load_metrics["records_per_second"] < 1000:
            # 应该有性能优化建议
            assert any("batch_size" in rec.lower() for rec in recommendations)


class TestFileLoader:
    """文件加载器测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        # 创建文件加载器
        self.file_loader = FileLoader(
            audit_logger=self.audit_logger,
            trace_id=self.trace_id,
            config={
                "buffer_size": 8192,
                "compression_enabled": True,
                "encoding": "utf-8",
                "backup_enabled": True,
                "atomic_writes": True,
            },
        )

        # 创建测试数据
        self.test_records = [
            LoadRecord(
                id="file001",
                timestamp=datetime.now(),
                data={
                    "symbol": "AAPL",
                    "price": 150.25,
                    "volume": 1000,
                    "timestamp": "2024-01-01T09:30:00Z",
                },
            ),
            LoadRecord(
                id="file002",
                timestamp=datetime.now(),
                data={
                    "symbol": "GOOGL",
                    "price": 2800.50,
                    "volume": 500,
                    "timestamp": "2024-01-01T09:31:00Z",
                },
            ),
        ]

    def teardown_method(self):
        """测试后清理"""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_csv_file_load(self):
        """测试CSV文件加载"""
        csv_path = os.path.join(self.temp_dir, "output.csv")

        # 配置CSV加载
        csv_config = {
            "file_path": csv_path,
            "format": "csv",
            "delimiter": ",",
            "header": True,
            "encoding": "utf-8",
            "field_mapping": {
                "symbol": "Symbol",
                "price": "Price",
                "volume": "Volume",
                "timestamp": "Timestamp",
            },
        }

        # 执行CSV加载
        csv_result = self.file_loader.load_to_csv(self.test_records, csv_config)

        # 验证加载结果
        assert csv_result["success"] is True
        assert csv_result["records_written"] == 2
        assert os.path.exists(csv_path)

        # 验证文件内容
        with open(csv_path, encoding="utf-8") as f:
            content = f.read()
            assert "Symbol,Price,Volume,Timestamp" in content
            assert "AAPL,150.25,1000" in content
            assert "GOOGL,2800.5,500" in content

        # 验证CSV解析
        df = pd.read_csv(csv_path)

        assert len(df) == 2
        assert list(df.columns) == ["Symbol", "Price", "Volume", "Timestamp"]
        assert df["Symbol"].tolist() == ["AAPL", "GOOGL"]

    def test_json_file_load(self):
        """测试JSON文件加载"""
        json_path = os.path.join(self.temp_dir, "output.json")

        # 配置JSON加载
        json_config = {
            "file_path": json_path,
            "format": "json",
            "structure": "array",  # 数组格式
            "pretty_print": True,
            "encoding": "utf-8",
        }

        # 执行JSON加载
        json_result = self.file_loader.load_to_json(self.test_records, json_config)

        # 验证加载结果
        assert json_result["success"] is True
        assert json_result["records_written"] == 2
        assert os.path.exists(json_path)

        # 验证文件内容
        with open(json_path, encoding="utf-8") as f:
            loaded_data = json.load(f)

        assert isinstance(loaded_data, list)
        assert len(loaded_data) == 2

        # 验证数据结构
        first_record = loaded_data[0]
        assert first_record["symbol"] == "AAPL"
        assert first_record["price"] == 150.25
        assert first_record["volume"] == 1000

        # 测试对象格式JSON
        json_object_path = os.path.join(self.temp_dir, "output_object.json")

        object_config = {
            "file_path": json_object_path,
            "format": "json",
            "structure": "object",  # 对象格式
            "key_field": "symbol",
            "pretty_print": True,
        }

        object_result = self.file_loader.load_to_json(self.test_records, object_config)

        assert object_result["success"] is True

        with open(json_object_path, encoding="utf-8") as f:
            object_data = json.load(f)

        assert isinstance(object_data, dict)
        assert "AAPL" in object_data
        assert "GOOGL" in object_data
        assert object_data["AAPL"]["price"] == 150.25

    def test_parquet_file_load(self):
        """测试Parquet文件加载"""
        parquet_path = os.path.join(self.temp_dir, "output.parquet")

        # 配置Parquet加载
        parquet_config = {
            "file_path": parquet_path,
            "format": "parquet",
            "compression": "snappy",
            "schema": {
                "symbol": "string",
                "price": "float64",
                "volume": "int64",
                "timestamp": "string",
            },
        }

        # 执行Parquet加载
        parquet_result = self.file_loader.load_to_parquet(self.test_records, parquet_config)

        # 验证加载结果
        assert parquet_result["success"] is True
        assert parquet_result["records_written"] == 2
        assert os.path.exists(parquet_path)

        # 验证文件内容（需要pandas和pyarrow）
        try:
            import pandas as pd

            df = pd.read_parquet(parquet_path)

            assert len(df) == 2
            assert list(df.columns) == ["symbol", "price", "volume", "timestamp"]
            assert df["symbol"].tolist() == ["AAPL", "GOOGL"]
            assert df["price"].dtype == "float64"
            assert df["volume"].dtype == "int64"
        except ImportError:
            # 如果没有安装pandas/pyarrow，跳过验证
            pass

    def test_compressed_file_load(self):
        """测试压缩文件加载"""
        # 测试gzip压缩
        gzip_path = os.path.join(self.temp_dir, "output.csv.gz")

        gzip_config = {
            "file_path": gzip_path,
            "format": "csv",
            "compression": "gzip",
            "delimiter": ",",
            "header": True,
        }

        gzip_result = self.file_loader.load_compressed(self.test_records, gzip_config)

        assert gzip_result["success"] is True
        assert os.path.exists(gzip_path)

        # 验证压缩文件内容
        with gzip.open(gzip_path, "rt", encoding="utf-8") as f:
            content = f.read()
            assert "symbol,price,volume,timestamp" in content
            assert "AAPL" in content
            assert "GOOGL" in content

        # 验证压缩效果
        uncompressed_path = os.path.join(self.temp_dir, "output_uncompressed.csv")

        uncompressed_config = {
            "file_path": uncompressed_path,
            "format": "csv",
            "compression": None,
            "delimiter": ",",
            "header": True,
        }

        self.file_loader.load_to_csv(self.test_records, uncompressed_config)

        compressed_size = os.path.getsize(gzip_path)
        uncompressed_size = os.path.getsize(uncompressed_path)

        # 压缩文件应该更小
        assert compressed_size < uncompressed_size

    def test_incremental_file_load(self):
        """测试增量文件加载"""
        incremental_path = os.path.join(self.temp_dir, "incremental.csv")

        # 配置增量加载
        incremental_config = {
            "file_path": incremental_path,
            "format": "csv",
            "mode": "append",  # 追加模式
            "header": True,
            "delimiter": ",",
        }

        # 第一次加载
        first_result = self.file_loader.load_incremental(self.test_records[:1], incremental_config)

        assert first_result["success"] is True
        assert os.path.exists(incremental_path)

        # 验证第一次加载内容
        with open(incremental_path) as f:
            lines = f.readlines()
            assert len(lines) == 2  # 标题行 + 1条数据
            assert "AAPL" in lines[1]

        # 第二次增量加载
        second_result = self.file_loader.load_incremental(self.test_records[1:], incremental_config)

        assert second_result["success"] is True

        # 验证增量加载内容
        with open(incremental_path) as f:
            lines = f.readlines()
            assert len(lines) == 3  # 标题行 + 2条数据
            assert "AAPL" in lines[1]
            assert "GOOGL" in lines[2]

    def test_partitioned_file_load(self):
        """测试分区文件加载"""
        # 创建带分区键的测试数据
        partitioned_records = [
            LoadRecord(
                id="part001",
                timestamp=datetime.now(),
                data={"symbol": "AAPL", "price": 150.25, "volume": 1000, "date": "2024-01-01"},
                partition_key="2024-01-01",
            ),
            LoadRecord(
                id="part002",
                timestamp=datetime.now(),
                data={"symbol": "GOOGL", "price": 2800.50, "volume": 500, "date": "2024-01-01"},
                partition_key="2024-01-01",
            ),
            LoadRecord(
                id="part003",
                timestamp=datetime.now(),
                data={"symbol": "MSFT", "price": 380.75, "volume": 2000, "date": "2024-01-02"},
                partition_key="2024-01-02",
            ),
        ]

        # 配置分区文件加载
        partition_config = {
            "base_path": self.temp_dir,
            "format": "csv",
            "partition_strategy": {
                "type": "date",
                "partition_field": "date",
                "path_template": "year={year}/month={month}/day={day}/data.csv",
            },
            "header": True,
            "delimiter": ",",
        }

        # 执行分区文件加载
        partition_result = self.file_loader.load_partitioned(partitioned_records, partition_config)

        # 验证分区加载结果
        assert partition_result["success"] is True
        assert partition_result["partitions_created"] == 2
        assert partition_result["records_written"] == 3

        # 验证分区文件结构
        expected_paths = [
            os.path.join(self.temp_dir, "year=2024/month=01/day=01/data.csv"),
            os.path.join(self.temp_dir, "year=2024/month=01/day=02/data.csv"),
        ]

        for path in expected_paths:
            assert os.path.exists(path)

        # 验证分区内容
        with open(expected_paths[0]) as f:
            content = f.read()
            assert "AAPL" in content
            assert "GOOGL" in content
            assert "MSFT" not in content

        with open(expected_paths[1]) as f:
            content = f.read()
            assert "MSFT" in content
            assert "AAPL" not in content
            assert "GOOGL" not in content


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
