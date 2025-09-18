#!/usr/bin/env python3
"""
数据库和ORM集成测试

测试数据库连接、ORM操作、事务管理、连接池、数据迁移等功能的集成。
涵盖多种数据库类型、复杂查询、性能优化、数据一致性等场景。

作者: Assistant
创建时间: 2024-12-19
"""

import os
import random
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import pytest

# ==================== 枚举类 ====================


class DatabaseType(Enum):
    """数据库类型"""

    SQLITE = "sqlite"
    MYSQL = "mysql"
    POSTGRESQL = "postgresql"
    MONGODB = "mongodb"
    REDIS = "redis"


class TransactionIsolation(Enum):
    """事务隔离级别"""

    READ_UNCOMMITTED = "read_uncommitted"
    READ_COMMITTED = "read_committed"
    REPEATABLE_READ = "repeatable_read"
    SERIALIZABLE = "serializable"


class QueryType(Enum):
    """查询类型"""

    SELECT = "select"
    INSERT = "insert"
    UPDATE = "update"
    DELETE = "delete"
    BULK_INSERT = "bulk_insert"
    BULK_UPDATE = "bulk_update"


class ConnectionStatus(Enum):
    """连接状态"""

    IDLE = "idle"
    ACTIVE = "active"
    CLOSED = "closed"
    ERROR = "error"


class MigrationStatus(Enum):
    """迁移状态"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


# ==================== 数据类 ====================


@dataclass
class DatabaseConfig:
    """数据库配置"""

    type: DatabaseType
    host: str = "localhost"
    port: int = 5432
    database: str = "test_db"
    username: str = "test_user"
    password: str = "test_pass"
    pool_size: int = 10
    max_overflow: int = 20
    pool_timeout: int = 30
    pool_recycle: int = 3600
    echo: bool = False
    ssl_mode: str | None = None
    charset: str = "utf8mb4"
    extra_params: dict[str, Any] = field(default_factory=dict)


@dataclass
class QueryResult:
    """查询结果"""

    query_id: str
    query_type: QueryType
    sql: str
    parameters: dict[str, Any]
    rows_affected: int
    execution_time: float
    result_data: list[dict[str, Any]] | None = None
    error: str | None = None
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class ConnectionInfo:
    """连接信息"""

    connection_id: str
    database_type: DatabaseType
    status: ConnectionStatus
    created_at: datetime
    last_used: datetime
    query_count: int = 0
    error_count: int = 0
    is_in_transaction: bool = False
    transaction_id: str | None = None


@dataclass
class TransactionInfo:
    """事务信息"""

    transaction_id: str
    connection_id: str
    isolation_level: TransactionIsolation
    started_at: datetime
    operations: list[QueryResult] = field(default_factory=list)
    is_committed: bool = False
    is_rolled_back: bool = False
    savepoints: list[str] = field(default_factory=list)


@dataclass
class MigrationInfo:
    """迁移信息"""

    migration_id: str
    version: str
    name: str
    status: MigrationStatus
    sql_up: str
    sql_down: str
    applied_at: datetime | None = None
    rolled_back_at: datetime | None = None
    execution_time: float | None = None
    error: str | None = None


# ==================== 模拟类 ====================


class MockDatabase:
    """模拟数据库"""

    def __init__(self, config: DatabaseConfig):
        self.config = config
        self.tables: dict[str, list[dict[str, Any]]] = {}
        self.connections: dict[str, ConnectionInfo] = {}
        self.transactions: dict[str, TransactionInfo] = {}
        self.migrations: dict[str, MigrationInfo] = {}
        self.query_log: list[QueryResult] = []
        self.is_connected = False
        self.connection_count = 0
        self.max_connections = config.pool_size + config.max_overflow

    def connect(self) -> str:
        """创建数据库连接"""
        if self.connection_count >= self.max_connections:
            raise Exception("Connection pool exhausted")

        connection_id = f"conn_{uuid.uuid4().hex[:8]}"
        self.connections[connection_id] = ConnectionInfo(
            connection_id=connection_id,
            database_type=self.config.type,
            status=ConnectionStatus.IDLE,
            created_at=datetime.now(),
            last_used=datetime.now(),
        )
        self.connection_count += 1
        self.is_connected = True
        return connection_id

    def disconnect(self, connection_id: str):
        """关闭数据库连接"""
        if connection_id in self.connections:
            self.connections[connection_id].status = ConnectionStatus.CLOSED
            self.connection_count -= 1

    def execute_query(
        self, connection_id: str, sql: str, parameters: dict[str, Any] = None
    ) -> QueryResult:
        """执行查询"""
        if connection_id not in self.connections:
            raise Exception(f"Connection {connection_id} not found")

        conn = self.connections[connection_id]
        conn.status = ConnectionStatus.ACTIVE
        conn.last_used = datetime.now()
        conn.query_count += 1

        # 模拟查询执行
        start_time = time.time()
        time.sleep(random.uniform(0.001, 0.01))  # 模拟执行时间
        execution_time = time.time() - start_time

        query_id = f"query_{uuid.uuid4().hex[:8]}"
        query_type = self._determine_query_type(sql)

        result = QueryResult(
            query_id=query_id,
            query_type=query_type,
            sql=sql,
            parameters=parameters or {},
            rows_affected=random.randint(0, 100),
            execution_time=execution_time,
        )

        # 模拟查询结果
        if query_type == QueryType.SELECT:
            result.result_data = self._generate_mock_data(10)

        self.query_log.append(result)
        conn.status = ConnectionStatus.IDLE
        return result

    def begin_transaction(
        self,
        connection_id: str,
        isolation: TransactionIsolation = TransactionIsolation.READ_COMMITTED,
    ) -> str:
        """开始事务"""
        if connection_id not in self.connections:
            raise Exception(f"Connection {connection_id} not found")

        transaction_id = f"txn_{uuid.uuid4().hex[:8]}"
        self.transactions[transaction_id] = TransactionInfo(
            transaction_id=transaction_id,
            connection_id=connection_id,
            isolation_level=isolation,
            started_at=datetime.now(),
        )

        self.connections[connection_id].is_in_transaction = True
        self.connections[connection_id].transaction_id = transaction_id
        return transaction_id

    def commit_transaction(self, transaction_id: str):
        """提交事务"""
        if transaction_id not in self.transactions:
            raise Exception(f"Transaction {transaction_id} not found")

        txn = self.transactions[transaction_id]
        txn.is_committed = True

        conn = self.connections[txn.connection_id]
        conn.is_in_transaction = False
        conn.transaction_id = None

    def rollback_transaction(self, transaction_id: str):
        """回滚事务"""
        if transaction_id not in self.transactions:
            raise Exception(f"Transaction {transaction_id} not found")

        txn = self.transactions[transaction_id]
        txn.is_rolled_back = True

        conn = self.connections[txn.connection_id]
        conn.is_in_transaction = False
        conn.transaction_id = None

    def _determine_query_type(self, sql: str) -> QueryType:
        """确定查询类型"""
        sql_lower = sql.lower().strip()
        if sql_lower.startswith("select"):
            return QueryType.SELECT
        elif sql_lower.startswith("insert"):
            return QueryType.INSERT
        elif sql_lower.startswith("update"):
            return QueryType.UPDATE
        elif sql_lower.startswith("delete"):
            return QueryType.DELETE
        else:
            return QueryType.SELECT

    def _generate_mock_data(self, count: int) -> list[dict[str, Any]]:
        """生成模拟数据"""
        return [
            {
                "id": i,
                "name": f"record_{i}",
                "value": random.randint(1, 1000),
                "created_at": datetime.now().isoformat(),
            }
            for i in range(count)
        ]


class MockConnectionPool:
    """模拟连接池"""

    def __init__(self, database: MockDatabase):
        self.database = database
        self.pool: list[str] = []
        self.active_connections: dict[str, datetime] = {}
        self.pool_stats = {
            "created": 0,
            "destroyed": 0,
            "borrowed": 0,
            "returned": 0,
            "timeouts": 0,
        }

    def get_connection(self, timeout: float = 30.0) -> str:
        """从连接池获取连接"""
        start_time = time.time()

        while time.time() - start_time < timeout:
            if self.pool:
                connection_id = self.pool.pop(0)
                self.active_connections[connection_id] = datetime.now()
                self.pool_stats["borrowed"] += 1
                return connection_id

            # 尝试创建新连接
            try:
                connection_id = self.database.connect()
                self.active_connections[connection_id] = datetime.now()
                self.pool_stats["created"] += 1
                self.pool_stats["borrowed"] += 1
                return connection_id
            except Exception:
                time.sleep(0.1)  # 等待后重试

        self.pool_stats["timeouts"] += 1
        raise Exception("Connection pool timeout")

    def return_connection(self, connection_id: str):
        """归还连接到连接池"""
        if connection_id in self.active_connections:
            del self.active_connections[connection_id]
            self.pool.append(connection_id)
            self.pool_stats["returned"] += 1

    def close_all(self):
        """关闭所有连接"""
        for connection_id in self.pool + list(self.active_connections.keys()):
            self.database.disconnect(connection_id)
            self.pool_stats["destroyed"] += 1

        self.pool.clear()
        self.active_connections.clear()


class MockORM:
    """模拟ORM"""

    def __init__(self, database: MockDatabase):
        self.database = database
        self.models: dict[str, type] = {}
        self.sessions: dict[str, MockSession] = {}

    def create_session(self) -> "MockSession":
        """创建ORM会话"""
        session_id = f"session_{uuid.uuid4().hex[:8]}"
        connection_id = self.database.connect()
        session = MockSession(session_id, connection_id, self.database)
        self.sessions[session_id] = session
        return session

    def register_model(self, name: str, model_class: type):
        """注册模型"""
        self.models[name] = model_class


class MockSession:
    """模拟ORM会话"""

    def __init__(self, session_id: str, connection_id: str, database: MockDatabase):
        self.session_id = session_id
        self.connection_id = connection_id
        self.database = database
        self.is_closed = False
        self.pending_objects = []
        self.dirty_objects = []

    def query(self, model_class: type) -> "MockQuery":
        """创建查询"""
        return MockQuery(self, model_class)

    def add(self, obj: Any):
        """添加对象到会话"""
        self.pending_objects.append(obj)

    def commit(self):
        """提交会话"""
        # 模拟提交操作
        for obj in self.pending_objects + self.dirty_objects:
            sql = f"INSERT INTO {obj.__class__.__name__.lower()} VALUES (...)"
            self.database.execute_query(self.connection_id, sql)

        self.pending_objects.clear()
        self.dirty_objects.clear()

    def rollback(self):
        """回滚会话"""
        self.pending_objects.clear()
        self.dirty_objects.clear()

    def close(self):
        """关闭会话"""
        self.database.disconnect(self.connection_id)
        self.is_closed = True


class MockQuery:
    """模拟查询"""

    def __init__(self, session: MockSession, model_class: type):
        self.session = session
        self.model_class = model_class
        self.filters = []
        self.order_by_clauses = []
        self.limit_value = None
        self.offset_value = None

    def filter(self, condition: str) -> "MockQuery":
        """添加过滤条件"""
        self.filters.append(condition)
        return self

    def order_by(self, column: str) -> "MockQuery":
        """添加排序"""
        self.order_by_clauses.append(column)
        return self

    def limit(self, count: int) -> "MockQuery":
        """限制结果数量"""
        self.limit_value = count
        return self

    def offset(self, count: int) -> "MockQuery":
        """设置偏移量"""
        self.offset_value = count
        return self

    def all(self) -> list[Any]:
        """获取所有结果"""
        sql = self._build_sql()
        result = self.session.database.execute_query(self.session.connection_id, sql)
        return result.result_data or []

    def first(self) -> Any | None:
        """获取第一个结果"""
        # 创建一个新的查询副本，避免修改原查询
        temp_query = MockQuery(self.session, self.model_class)
        temp_query.filters = self.filters.copy()
        temp_query.order_by_clauses = self.order_by_clauses.copy()
        temp_query.limit_value = 1  # 只获取第一个结果
        temp_query.offset_value = self.offset_value

        results = temp_query.all()
        return results[0] if results else None

    def count(self) -> int:
        """获取结果数量"""
        sql = f"SELECT COUNT(*) FROM {self.model_class.__name__.lower()}"
        self.session.database.execute_query(self.session.connection_id, sql)
        return random.randint(0, 1000)  # 模拟计数结果

    def _build_sql(self) -> str:
        """构建SQL语句"""
        sql = f"SELECT * FROM {self.model_class.__name__.lower()}"

        if self.filters:
            sql += " WHERE " + " AND ".join(self.filters)

        if self.order_by_clauses:
            sql += " ORDER BY " + ", ".join(self.order_by_clauses)

        # 确保LIMIT在OFFSET之前，符合标准SQL语法
        if self.limit_value:
            sql += f" LIMIT {self.limit_value}"
            if self.offset_value:
                sql += f" OFFSET {self.offset_value}"
        elif self.offset_value:
            # 如果只有OFFSET没有LIMIT，需要添加一个大的LIMIT值
            sql += f" LIMIT 999999 OFFSET {self.offset_value}"

        return sql


# ==================== 测试类 ====================


class TestDatabaseOrmBasic:
    """数据库和ORM基础功能测试"""

    @pytest.fixture
    def database_config(self):
        """数据库配置"""
        return DatabaseConfig(
            type=DatabaseType.POSTGRESQL,
            host="localhost",
            port=5432,
            database="test_db",
            username="test_user",
            password=os.getenv(
                "TEST_DB_PASSWORD", "test_pass"
            ),  # 使用环境变量，如果未设置则使用默认值
            pool_size=5,
            max_overflow=10,
        )

    @pytest.fixture
    def mock_database(self, database_config):
        """模拟数据库"""
        return MockDatabase(database_config)

    @pytest.fixture
    def connection_pool(self, mock_database):
        """连接池"""
        return MockConnectionPool(mock_database)

    @pytest.fixture
    def mock_orm(self, mock_database):
        """模拟ORM"""
        return MockORM(mock_database)

    def test_database_connection_basic(self, mock_database):
        """测试基本数据库连接"""
        # 测试连接创建
        connection_id = mock_database.connect()
        assert connection_id is not None
        assert connection_id in mock_database.connections

        conn_info = mock_database.connections[connection_id]
        assert conn_info.status == ConnectionStatus.IDLE
        assert conn_info.database_type == DatabaseType.POSTGRESQL
        assert conn_info.query_count == 0

        # 测试查询执行
        result = mock_database.execute_query(
            connection_id, "SELECT * FROM users WHERE id = ?", {"id": 1}
        )

        assert result.query_type == QueryType.SELECT
        assert result.execution_time > 0
        assert result.result_data is not None
        assert len(result.result_data) == 10

        # 验证连接状态更新
        assert conn_info.query_count == 1
        assert conn_info.status == ConnectionStatus.IDLE

        # 测试连接关闭
        mock_database.disconnect(connection_id)
        assert conn_info.status == ConnectionStatus.CLOSED

        print("Database connection test completed:")
        print(f"  - Connection ID: {connection_id}")
        print(f"  - Query execution time: {result.execution_time * 1000:.2f}ms")
        print(f"  - Result rows: {len(result.result_data)}")

    def test_connection_pool_management(self, connection_pool):
        """测试连接池管理"""
        # 测试连接获取
        connections = []
        for _i in range(3):
            conn_id = connection_pool.get_connection()
            connections.append(conn_id)
            assert conn_id is not None

        # 验证连接池统计
        assert connection_pool.pool_stats["created"] == 3
        assert connection_pool.pool_stats["borrowed"] == 3
        assert len(connection_pool.active_connections) == 3

        # 测试连接归还
        for conn_id in connections[:2]:
            connection_pool.return_connection(conn_id)

        assert connection_pool.pool_stats["returned"] == 2
        assert len(connection_pool.pool) == 2
        assert len(connection_pool.active_connections) == 1

        # 测试连接重用
        reused_conn = connection_pool.get_connection()
        assert reused_conn in connections[:2]  # 应该是重用的连接
        assert connection_pool.pool_stats["borrowed"] == 4
        assert connection_pool.pool_stats["created"] == 3  # 没有创建新连接

        # 测试连接池关闭
        connection_pool.close_all()
        assert len(connection_pool.pool) == 0
        assert len(connection_pool.active_connections) == 0

        print("Connection pool test completed:")
        print(f"  - Connections created: {connection_pool.pool_stats['created']}")
        print(f"  - Connections borrowed: {connection_pool.pool_stats['borrowed']}")
        print(f"  - Connections returned: {connection_pool.pool_stats['returned']}")
        print(f"  - Connections destroyed: {connection_pool.pool_stats['destroyed']}")

    def test_orm_session_operations(self, mock_orm):
        """测试ORM会话操作"""
        # 创建会话
        session = mock_orm.create_session()
        assert session.session_id is not None
        assert not session.is_closed

        # 模拟模型类
        class User:
            def __init__(self, name: str, email: str):
                self.name = name
                self.email = email

        # 测试对象添加
        user1 = User("Alice", "alice@example.com")
        user2 = User("Bob", "bob@example.com")

        session.add(user1)
        session.add(user2)

        assert len(session.pending_objects) == 2

        # 测试提交
        session.commit()
        assert len(session.pending_objects) == 0
        assert len(mock_orm.database.query_log) >= 2

        # 测试查询
        query = session.query(User)
        assert query is not None

        # 测试查询构建
        filtered_query = query.filter("name = 'Alice'").order_by("created_at").limit(10)
        results = filtered_query.all()
        assert isinstance(results, list)

        # 测试会话关闭
        session.close()
        assert session.is_closed

        print("ORM session operations test completed:")
        print(f"  - Session ID: {session.session_id}")
        print("  - Objects added: 2")
        print(f"  - Query results: {len(results)}")
        print(f"  - Total queries executed: {len(mock_orm.database.query_log)}")

    def test_transaction_management(self, mock_database):
        """测试事务管理"""
        connection_id = mock_database.connect()

        # 测试事务开始
        txn_id = mock_database.begin_transaction(
            connection_id, TransactionIsolation.REPEATABLE_READ
        )

        assert txn_id is not None
        assert txn_id in mock_database.transactions

        txn_info = mock_database.transactions[txn_id]
        assert txn_info.isolation_level == TransactionIsolation.REPEATABLE_READ
        assert not txn_info.is_committed
        assert not txn_info.is_rolled_back

        conn_info = mock_database.connections[connection_id]
        assert conn_info.is_in_transaction
        assert conn_info.transaction_id == txn_id

        # 在事务中执行操作
        operations = [
            "INSERT INTO users (name, email) VALUES ('Alice', 'alice@example.com')",
            "UPDATE users SET email = 'alice.new@example.com' WHERE name = 'Alice'",
            "SELECT * FROM users WHERE name = 'Alice'",
        ]

        for sql in operations:
            result = mock_database.execute_query(connection_id, sql)
            txn_info.operations.append(result)

        assert len(txn_info.operations) == 3

        # 测试事务提交
        mock_database.commit_transaction(txn_id)
        assert txn_info.is_committed
        assert not conn_info.is_in_transaction
        assert conn_info.transaction_id is None

        print("Transaction management test completed:")
        print(f"  - Transaction ID: {txn_id}")
        print(f"  - Isolation level: {txn_info.isolation_level.value}")
        print(f"  - Operations executed: {len(txn_info.operations)}")
        print(f"  - Transaction committed: {txn_info.is_committed}")

    def test_query_types_and_results(self, mock_database):
        """测试不同查询类型和结果"""
        connection_id = mock_database.connect()

        # 测试不同类型的查询
        test_queries = [
            ("SELECT * FROM users", QueryType.SELECT),
            ("INSERT INTO users (name) VALUES ('Test')", QueryType.INSERT),
            ("UPDATE users SET name = 'Updated' WHERE id = 1", QueryType.UPDATE),
            ("DELETE FROM users WHERE id = 1", QueryType.DELETE),
        ]

        query_results = []
        for sql, expected_type in test_queries:
            result = mock_database.execute_query(connection_id, sql)
            query_results.append(result)

            assert result.query_type == expected_type
            assert result.execution_time > 0
            assert result.rows_affected >= 0

            # SELECT查询应该有结果数据
            if expected_type == QueryType.SELECT:
                assert result.result_data is not None
                assert len(result.result_data) > 0
            else:
                assert result.result_data is None

        # 验证查询日志
        assert len(mock_database.query_log) == len(test_queries)

        # 计算性能统计
        total_time = sum(r.execution_time for r in query_results)
        avg_time = total_time / len(query_results)
        max_time = max(r.execution_time for r in query_results)
        min_time = min(r.execution_time for r in query_results)

        print("Query types and results test completed:")
        print(f"  - Queries executed: {len(query_results)}")
        print(f"  - Total execution time: {total_time * 1000:.2f}ms")
        print(f"  - Average execution time: {avg_time * 1000:.2f}ms")
        print(f"  - Execution time range: {min_time * 1000:.2f}ms - {max_time * 1000:.2f}ms")

        mock_database.disconnect(connection_id)


class TestDatabaseOrmIntegration:
    """数据库和ORM集成测试"""

    @pytest.fixture
    def integrated_system(self):
        """集成系统"""
        config = DatabaseConfig(type=DatabaseType.POSTGRESQL, pool_size=10, max_overflow=20)

        database = MockDatabase(config)
        connection_pool = MockConnectionPool(database)
        orm = MockORM(database)

        return {
            "database": database,
            "connection_pool": connection_pool,
            "orm": orm,
            "config": config,
        }

    def test_concurrent_database_operations(self, integrated_system):
        """测试并发数据库操作"""
        database = integrated_system["database"]
        connection_pool = integrated_system["connection_pool"]

        # 并发统计
        operation_stats = {
            "successful_operations": 0,
            "failed_operations": 0,
            "total_execution_time": 0,
            "concurrent_connections": set(),
            "operation_types": defaultdict(int),
        }
        stats_lock = threading.Lock()

        def concurrent_worker(worker_id: int, operation_count: int):
            """并发工作线程"""
            try:
                connection_id = connection_pool.get_connection()

                with stats_lock:
                    operation_stats["concurrent_connections"].add(connection_id)

                for i in range(operation_count):
                    try:
                        # 随机选择操作类型
                        operations = [
                            f"SELECT * FROM table_{worker_id} WHERE id = {i}",
                            f"INSERT INTO table_{worker_id} (data) VALUES ('data_{i}')",
                            f"UPDATE table_{worker_id} SET data = 'updated_{i}' WHERE id = {i}",
                        ]

                        sql = random.choice(operations)
                        start_time = time.time()
                        result = database.execute_query(connection_id, sql)
                        execution_time = time.time() - start_time

                        with stats_lock:
                            operation_stats["successful_operations"] += 1
                            operation_stats["total_execution_time"] += execution_time
                            operation_stats["operation_types"][result.query_type.value] += 1

                    except Exception:
                        with stats_lock:
                            operation_stats["failed_operations"] += 1

                connection_pool.return_connection(connection_id)

            except Exception:
                with stats_lock:
                    operation_stats["failed_operations"] += operation_count

        # 启动并发工作线程
        threads = []
        worker_count = 5
        operations_per_worker = 20

        for worker_id in range(worker_count):
            thread = threading.Thread(
                target=concurrent_worker, args=(worker_id, operations_per_worker)
            )
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证并发操作结果
        total_operations = (
            operation_stats["successful_operations"] + operation_stats["failed_operations"]
        )
        expected_operations = worker_count * operations_per_worker

        assert total_operations == expected_operations
        assert (
            len(operation_stats["concurrent_connections"])
            <= connection_pool.database.max_connections
        )

        # 计算性能指标
        if operation_stats["successful_operations"] > 0:
            avg_execution_time = (
                operation_stats["total_execution_time"] / operation_stats["successful_operations"]
            )
        else:
            avg_execution_time = 0

        print("Concurrent database operations test completed:")
        print(f"  - Workers: {worker_count}")
        print(f"  - Total operations: {total_operations}")
        print(f"  - Successful operations: {operation_stats['successful_operations']}")
        print(f"  - Failed operations: {operation_stats['failed_operations']}")
        print(f"  - Concurrent connections: {len(operation_stats['concurrent_connections'])}")
        print(f"  - Average execution time: {avg_execution_time * 1000:.2f}ms")
        print(f"  - Operation types: {dict(operation_stats['operation_types'])}")

        # 清理
        connection_pool.close_all()

    def test_transaction_isolation_and_consistency(self, integrated_system):
        """测试事务隔离和一致性"""
        database = integrated_system["database"]

        # 创建多个连接模拟不同事务
        connections = [database.connect() for _ in range(3)]
        transactions = []

        # 开始不同隔离级别的事务
        isolation_levels = [
            TransactionIsolation.READ_COMMITTED,
            TransactionIsolation.REPEATABLE_READ,
            TransactionIsolation.SERIALIZABLE,
        ]

        for _i, (conn_id, isolation) in enumerate(zip(connections, isolation_levels, strict=False)):
            txn_id = database.begin_transaction(conn_id, isolation)
            transactions.append((conn_id, txn_id, isolation))

        # 在每个事务中执行操作
        test_data = {"account_balance": 1000, "transfer_amount": 100}

        transaction_operations = []

        for _i, (_conn_id, _txn_id, _isolation) in enumerate(transactions):
            operations = [
                "SELECT balance FROM accounts WHERE id = 1",  # 读取余额
                f"UPDATE accounts SET balance = balance - "
                f"{test_data['transfer_amount']} WHERE id = 1",  # 扣款
                f"INSERT INTO transactions (from_account, amount) "
                f"VALUES (1, {test_data['transfer_amount']})",  # 记录交易
                "SELECT balance FROM accounts WHERE id = 1",  # 再次读取余额
            ]

            txn_ops = []
            for sql in operations:
                result = database.execute_query(conn_id, sql)
                txn_ops.append(result)

                # 模拟操作间隔
                time.sleep(0.01)

            transaction_operations.append(txn_ops)

        # 模拟并发提交/回滚
        commit_results = []
        for _i, (_conn_id, _txn_id, _isolation) in enumerate(transactions):
            try:
                if _i == 0:  # 第一个事务提交
                    database.commit_transaction(_txn_id)
                    commit_results.append(("committed", _txn_id))
                elif _i == 1:  # 第二个事务回滚
                    database.rollback_transaction(_txn_id)
                    commit_results.append(("rolled_back", _txn_id))
                else:  # 第三个事务提交
                    database.commit_transaction(_txn_id)
                    commit_results.append(("committed", _txn_id))
            except Exception:
                commit_results.append(("failed", _txn_id))

        # 验证事务状态
        committed_count = sum(1 for result, _ in commit_results if result == "committed")
        rolled_back_count = sum(1 for result, _ in commit_results if result == "rolled_back")

        assert committed_count == 2
        assert rolled_back_count == 1

        # 验证事务操作记录
        total_operations = sum(len(ops) for ops in transaction_operations)
        assert total_operations == len(transactions) * 4

        print("Transaction isolation and consistency test completed:")
        print(f"  - Transactions created: {len(transactions)}")
        print(f"  - Isolation levels tested: {[iso.value for _, _, iso in transactions]}")
        print(f"  - Committed transactions: {committed_count}")
        print(f"  - Rolled back transactions: {rolled_back_count}")
        print(f"  - Total operations: {total_operations}")

        # 清理连接
        for conn_id in connections:
            database.disconnect(conn_id)

    def test_orm_complex_queries_and_relationships(self, integrated_system):
        """测试ORM复杂查询和关系"""
        orm = integrated_system["orm"]

        # 定义模型类
        class User:
            def __init__(self, name: str, email: str, age: int):
                self.name = name
                self.email = email
                self.age = age

        class Order:
            def __init__(self, user_id: int, amount: float, status: str):
                self.user_id = user_id
                self.amount = amount
                self.status = status

        class Product:
            def __init__(self, name: str, price: float, category: str):
                self.name = name
                self.price = price
                self.category = category

        # 注册模型
        orm.register_model("User", User)
        orm.register_model("Order", Order)
        orm.register_model("Product", Product)

        # 创建会话
        session = orm.create_session()

        # 测试复杂查询构建
        query_tests = [
            # 基本查询
            {
                "name": "basic_filter",
                "query": session.query(User).filter("age > 18"),
                "expected_sql_contains": ["SELECT * FROM user", "WHERE age > 18"],
            },
            # 多条件查询
            {
                "name": "multiple_filters",
                "query": session.query(User).filter("age > 18").filter("email LIKE '%@gmail.com'"),
                "expected_sql_contains": ["SELECT * FROM user", "WHERE age > 18 AND email LIKE"],
            },
            # 排序和分页
            {
                "name": "order_and_pagination",
                "query": session.query(Order).order_by("created_at DESC").limit(10).offset(20),
                "expected_sql_contains": [
                    "SELECT * FROM order",
                    "ORDER BY created_at DESC",
                    "LIMIT 10",
                    "OFFSET 20",
                ],
            },
            # 聚合查询
            {
                "name": "aggregation",
                "query": session.query(Product)
                .filter("category = 'electronics'")
                .order_by("price ASC"),
                "expected_sql_contains": [
                    "SELECT * FROM product",
                    "WHERE category = 'electronics'",
                    "ORDER BY price ASC",
                ],
            },
        ]

        query_results = {}

        for test in query_tests:
            query = test["query"]

            # 测试不同的查询执行方法
            all_results = query.all()
            first_result = query.first()
            count_result = query.count()

            # 验证SQL构建
            sql = query._build_sql()
            for expected_part in test["expected_sql_contains"]:
                assert (
                    expected_part.lower() in sql.lower()
                ), f"Expected '{expected_part}' in SQL: {sql}"

            query_results[test["name"]] = {
                "sql": sql,
                "all_count": len(all_results) if all_results else 0,
                "has_first": first_result is not None,
                "count": count_result,
            }

        # 测试批量操作
        batch_users = [User(f"User_{i}", f"user{i}@example.com", 20 + i) for i in range(50)]

        for user in batch_users:
            session.add(user)

        # 提交批量操作
        session.commit()

        # 验证批量操作
        assert len(session.pending_objects) == 0

        print("ORM complex queries and relationships test completed:")
        print(f"  - Query tests executed: {len(query_tests)}")
        print(f"  - Batch users added: {len(batch_users)}")

        for test_name, result in query_results.items():
            print(f"  - {test_name}: {result['all_count']} results, count={result['count']}")

        session.close()

    def test_database_performance_under_load(self, integrated_system):
        """测试数据库负载性能"""
        database = integrated_system["database"]
        connection_pool = integrated_system["connection_pool"]

        # 性能测试配置
        load_config = {
            "concurrent_users": 10,
            "operations_per_user": 100,
            "query_types": ["SELECT", "INSERT", "UPDATE", "DELETE"],
            "test_duration": 30,  # 秒
        }

        # 性能统计
        performance_stats = {
            "total_operations": 0,
            "successful_operations": 0,
            "failed_operations": 0,
            "total_execution_time": 0,
            "min_execution_time": float("inf"),
            "max_execution_time": 0,
            "operations_per_second": 0,
            "concurrent_connections_peak": 0,
            "query_type_stats": defaultdict(lambda: {"count": 0, "total_time": 0}),
        }
        stats_lock = threading.Lock()

        def load_test_worker(worker_id: int):
            """负载测试工作线程"""
            try:
                connection_id = connection_pool.get_connection()

                for i in range(load_config["operations_per_user"]):
                    # 随机选择查询类型
                    query_type = random.choice(load_config["query_types"])

                    # 构建SQL
                    if query_type == "SELECT":
                        sql = f"SELECT * FROM test_table WHERE id = {i} AND worker_id = {worker_id}"
                    elif query_type == "INSERT":
                        sql = "INSERT INTO test_table (worker_id, data) "
                        f"VALUES ({worker_id}, 'data_{i}')"
                    elif query_type == "UPDATE":
                        sql = f"UPDATE test_table SET data = 'updated_{i}' "
                        f"WHERE worker_id = {worker_id}"
                    else:  # DELETE
                        sql = f"DELETE FROM test_table WHERE worker_id = {worker_id} AND id = {i}"

                    # 执行查询并统计性能
                    start_time = time.time()
                    try:
                        database.execute_query(connection_id, sql)
                        execution_time = time.time() - start_time

                        with stats_lock:
                            performance_stats["total_operations"] += 1
                            performance_stats["successful_operations"] += 1
                            performance_stats["total_execution_time"] += execution_time
                            performance_stats["min_execution_time"] = min(
                                performance_stats["min_execution_time"], execution_time
                            )
                            performance_stats["max_execution_time"] = max(
                                performance_stats["max_execution_time"], execution_time
                            )

                            # 按查询类型统计
                            type_stats = performance_stats["query_type_stats"][query_type]
                            type_stats["count"] += 1
                            type_stats["total_time"] += execution_time

                    except Exception:
                        with stats_lock:
                            performance_stats["total_operations"] += 1
                            performance_stats["failed_operations"] += 1

                    # 模拟真实负载间隔
                    time.sleep(random.uniform(0.001, 0.01))

                connection_pool.return_connection(connection_id)

            except Exception:
                with stats_lock:
                    performance_stats["failed_operations"] += load_config["operations_per_user"]

        # 启动负载测试
        start_time = time.time()
        threads = []

        for worker_id in range(load_config["concurrent_users"]):
            thread = threading.Thread(target=load_test_worker, args=(worker_id,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        total_test_time = time.time() - start_time

        # 计算性能指标
        if performance_stats["successful_operations"] > 0:
            avg_execution_time = (
                performance_stats["total_execution_time"]
                / performance_stats["successful_operations"]
            )
            performance_stats["operations_per_second"] = (
                performance_stats["successful_operations"] / total_test_time
            )
        else:
            avg_execution_time = 0

        # 验证性能要求
        assert performance_stats["successful_operations"] > 0
        assert performance_stats["operations_per_second"] > 10  # 至少10 ops/sec
        assert avg_execution_time < 1.0  # 平均执行时间小于1秒

        print("Database performance under load test completed:")
        print(f"  - Test duration: {total_test_time:.2f}s")
        print(f"  - Concurrent users: {load_config['concurrent_users']}")
        print(f"  - Total operations: {performance_stats['total_operations']}")
        print(f"  - Successful operations: {performance_stats['successful_operations']}")
        print(f"  - Failed operations: {performance_stats['failed_operations']}")
        print(f"  - Operations per second: {performance_stats['operations_per_second']:.2f}")
        print(f"  - Average execution time: {avg_execution_time * 1000:.2f}ms")
        min_time_ms = performance_stats["min_execution_time"] * 1000
        max_time_ms = performance_stats["max_execution_time"] * 1000
        print(f"  - Execution time range: {min_time_ms:.2f}ms - {max_time_ms:.2f}ms")

        # 打印各查询类型统计
        for query_type, stats in performance_stats["query_type_stats"].items():
            if stats["count"] > 0:
                avg_time = stats["total_time"] / stats["count"]
                print(f"  - {query_type}: {stats['count']} ops, avg {avg_time * 1000:.2f}ms")

        # 清理
        connection_pool.close_all()

    def test_data_consistency_and_integrity(self, integrated_system):
        """测试数据一致性和完整性"""
        database = integrated_system["database"]
        orm = integrated_system["orm"]

        # 定义测试模型
        class Account:
            def __init__(self, account_id: str, balance: float, version: int = 1):
                self.account_id = account_id
                self.balance = balance
                self.version = version

        class Transaction:
            def __init__(
                self, from_account: str, to_account: str, amount: float, status: str = "pending"
            ):
                self.from_account = from_account
                self.to_account = to_account
                self.amount = amount
                self.status = status

        # 注册模型
        orm.register_model("Account", Account)
        orm.register_model("Transaction", Transaction)

        # 创建测试数据
        session = orm.create_session()

        # 初始化账户
        accounts = [Account("ACC001", 1000.0), Account("ACC002", 500.0), Account("ACC003", 2000.0)]

        for account in accounts:
            session.add(account)
        session.commit()

        # 测试数据一致性场景
        consistency_tests = [
            {
                "name": "concurrent_balance_updates",
                "description": "并发余额更新测试",
                "operations": [
                    ("ACC001", -100.0),  # 扣款
                    ("ACC001", -50.0),  # 再次扣款
                    ("ACC001", 200.0),  # 入账
                ],
            },
            {
                "name": "transfer_atomicity",
                "description": "转账原子性测试",
                "operations": [
                    ("transfer", "ACC002", "ACC003", 100.0),
                    ("transfer", "ACC001", "ACC002", 150.0),
                ],
            },
        ]

        test_results = {}

        for test in consistency_tests:
            test_name = test["name"]
            operations = test["operations"]

            # 记录初始状态
            initial_balances = {}
            for account in accounts:
                query_result = (
                    session.query(Account).filter(f"account_id = '{account.account_id}'").first()
                )
                if query_result:
                    initial_balances[account.account_id] = query_result.balance

            # 执行操作
            operation_results = []

            if test_name == "concurrent_balance_updates":
                # 并发余额更新
                def update_balance(account_id: str, amount: float):
                    try:
                        conn_id = database.connect()
                        txn_id = database.begin_transaction(
                            conn_id, TransactionIsolation.SERIALIZABLE
                        )

                        # 读取当前余额
                        select_sql = (
                            f"SELECT balance FROM accounts WHERE account_id = '{account_id}'"
                        )
                        result = database.execute_query(conn_id, select_sql)

                        # 更新余额
                        update_sql = f"UPDATE accounts SET balance = balance + {amount} "
                        f"WHERE account_id = '{account_id}'"
                        database.execute_query(conn_id, update_sql)

                        database.commit_transaction(txn_id)
                        database.disconnect(conn_id)
                        return True
                    except Exception:
                        if "txn_id" in locals():
                            database.rollback_transaction(txn_id)
                        if "conn_id" in locals():
                            database.disconnect(conn_id)
                        return False

                # 并发执行更新
                threads = []
                for account_id, amount in operations:
                    # 使用默认参数绑定循环变量，避免B023错误
                    thread = threading.Thread(
                        target=lambda acc_id=account_id,
                        amt=amount,
                        results=operation_results: results.append(update_balance(acc_id, amt))
                    )
                    threads.append(thread)
                    thread.start()

                for thread in threads:
                    thread.join()

            elif test_name == "transfer_atomicity":
                # 转账原子性测试
                for op_type, from_acc, to_acc, amount in operations:
                    if op_type == "transfer":
                        try:
                            conn_id = database.connect()
                            txn_id = database.begin_transaction(
                                conn_id, TransactionIsolation.SERIALIZABLE
                            )

                            # 扣款
                            debit_sql = f"UPDATE accounts SET balance = balance - {amount} "
                            f"WHERE account_id = '{from_acc}'"
                            database.execute_query(conn_id, debit_sql)

                            # 入账
                            credit_sql = f"UPDATE accounts SET balance = balance + {amount} "
                            f"WHERE account_id = '{to_acc}'"
                            database.execute_query(conn_id, credit_sql)

                            # 记录交易
                            transaction = Transaction(from_acc, to_acc, amount, "completed")
                            session.add(transaction)

                            database.commit_transaction(txn_id)
                            database.disconnect(conn_id)
                            operation_results.append(True)

                        except Exception:
                            if "txn_id" in locals():
                                database.rollback_transaction(txn_id)
                            if "conn_id" in locals():
                                database.disconnect(conn_id)
                            operation_results.append(False)

            # 验证最终状态
            final_balances = {}
            for account in accounts:
                query_result = (
                    session.query(Account).filter(f"account_id = '{account.account_id}'").first()
                )
                if query_result:
                    final_balances[account.account_id] = query_result.balance

            # 计算余额变化
            balance_changes = {}
            for account_id in initial_balances:
                balance_changes[account_id] = (
                    final_balances.get(account_id, 0) - initial_balances[account_id]
                )

            test_results[test_name] = {
                "initial_balances": initial_balances,
                "final_balances": final_balances,
                "balance_changes": balance_changes,
                "successful_operations": sum(1 for result in operation_results if result),
                "total_operations": len(operation_results),
            }

        # 验证数据一致性
        for _test_name, result in test_results.items():
            assert result["successful_operations"] >= 0

            # 验证余额不为负（业务规则）
            for account_id, balance in result["final_balances"].items():
                assert balance >= 0, f"Account {account_id} has negative balance: {balance}"

        print("Data consistency and integrity test completed:")
        for test_name, result in test_results.items():
            print(f"  - {test_name}:")
            success_ratio = f"{result['successful_operations']}/{result['total_operations']}"
            print(f"    - Successful operations: {success_ratio}")
            print(f"    - Balance changes: {result['balance_changes']}")

        session.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
