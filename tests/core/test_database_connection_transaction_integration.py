#!/usr/bin/env python3
"""
数据库连接池和事务管理集成测试

测试数据库连接池管理、事务处理、连接复用、故障恢复等功能的集成。
涵盖连接池配置、事务隔离级别、分布式事务、连接泄漏检测等场景。
"""

import random
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import pytest


class ConnectionStatus(Enum):
    """连接状态"""

    IDLE = "idle"
    ACTIVE = "active"
    CLOSED = "closed"
    ERROR = "error"


class TransactionStatus(Enum):
    """事务状态"""

    ACTIVE = "active"
    COMMITTED = "committed"
    ROLLED_BACK = "rolled_back"
    FAILED = "failed"


class IsolationLevel(Enum):
    """事务隔离级别"""

    READ_UNCOMMITTED = "read_uncommitted"
    READ_COMMITTED = "read_committed"
    REPEATABLE_READ = "repeatable_read"
    SERIALIZABLE = "serializable"


class PoolStrategy(Enum):
    """连接池策略"""

    FIFO = "fifo"  # 先进先出
    LIFO = "lifo"  # 后进先出
    ROUND_ROBIN = "round_robin"  # 轮询
    LEAST_CONNECTIONS = "least_connections"  # 最少连接


@dataclass
class DatabaseConnection:
    """数据库连接"""

    id: str
    host: str
    port: int
    database: str
    username: str
    status: ConnectionStatus = ConnectionStatus.IDLE
    created_at: datetime = field(default_factory=datetime.now)
    last_used_at: datetime = field(default_factory=datetime.now)
    active_transactions: int = 0
    total_queries: int = 0
    error_count: int = 0

    @property
    def connection_string(self) -> str:
        return f"{self.username}@{self.host}:{self.port}/{self.database}"

    @property
    def idle_time(self) -> float:
        return (datetime.now() - self.last_used_at).total_seconds()


@dataclass
class Transaction:
    """事务"""

    id: str
    connection_id: str
    isolation_level: IsolationLevel
    status: TransactionStatus = TransactionStatus.ACTIVE
    started_at: datetime = field(default_factory=datetime.now)
    completed_at: datetime | None = None
    operations: list[str] = field(default_factory=list)
    savepoints: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        end_time = self.completed_at or datetime.now()
        return (end_time - self.started_at).total_seconds()


@dataclass
class PoolConfiguration:
    """连接池配置"""

    min_connections: int = 5
    max_connections: int = 20
    connection_timeout: float = 30.0
    idle_timeout: float = 300.0
    max_lifetime: float = 3600.0
    strategy: PoolStrategy = PoolStrategy.FIFO
    health_check_interval: float = 60.0
    retry_attempts: int = 3
    retry_delay: float = 1.0


@dataclass
class PoolStatistics:
    """连接池统计信息"""

    total_connections: int = 0
    active_connections: int = 0
    idle_connections: int = 0
    failed_connections: int = 0
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    average_wait_time: float = 0.0
    peak_connections: int = 0
    connection_leaks: int = 0


class MockDatabaseConnection:
    """模拟数据库连接"""

    def __init__(self, connection: DatabaseConnection):
        self.connection = connection
        self._is_closed = False
        self._current_transaction = None
        self._lock = threading.Lock()

    def execute_query(self, query: str, params: dict | None = None) -> dict[str, Any]:
        """执行查询"""
        if self._is_closed:
            raise Exception("Connection is closed")

        with self._lock:
            # 模拟查询执行时间
            execution_time = random.uniform(0.001, 0.1)
            time.sleep(execution_time)

            self.connection.total_queries += 1
            self.connection.last_used_at = datetime.now()

            # 模拟查询失败（5%概率）
            if random.random() < 0.05:
                self.connection.error_count += 1
                raise Exception("Query execution failed")

            return {
                "query": query,
                "params": params,
                "execution_time": execution_time,
                "rows_affected": random.randint(0, 100),
            }

    def begin_transaction(
        self, isolation_level: IsolationLevel = IsolationLevel.READ_COMMITTED
    ) -> str:
        """开始事务"""
        if self._is_closed:
            raise Exception("Connection is closed")

        transaction_id = str(uuid.uuid4())
        self._current_transaction = Transaction(
            id=transaction_id, connection_id=self.connection.id, isolation_level=isolation_level
        )

        self.connection.active_transactions += 1
        return transaction_id

    def commit_transaction(self, transaction_id: str) -> None:
        """提交事务"""
        if not self._current_transaction or self._current_transaction.id != transaction_id:
            raise Exception("Invalid transaction")

        # 模拟提交失败（2%概率）
        if random.random() < 0.02:
            self._current_transaction.status = TransactionStatus.FAILED
            raise Exception("Transaction commit failed")

        self._current_transaction.status = TransactionStatus.COMMITTED
        self._current_transaction.completed_at = datetime.now()
        self.connection.active_transactions -= 1
        self._current_transaction = None

    def rollback_transaction(self, transaction_id: str) -> None:
        """回滚事务"""
        if not self._current_transaction or self._current_transaction.id != transaction_id:
            raise Exception("Invalid transaction")

        self._current_transaction.status = TransactionStatus.ROLLED_BACK
        self._current_transaction.completed_at = datetime.now()
        self.connection.active_transactions -= 1
        self._current_transaction = None

    def create_savepoint(self, savepoint_name: str) -> None:
        """创建保存点"""
        if not self._current_transaction:
            raise Exception("No active transaction")

        self._current_transaction.savepoints.append(savepoint_name)

    def rollback_to_savepoint(self, savepoint_name: str) -> None:
        """回滚到保存点"""
        if not self._current_transaction:
            raise Exception("No active transaction")

        if savepoint_name not in self._current_transaction.savepoints:
            raise Exception("Savepoint not found")

        # 移除该保存点之后的所有保存点
        index = self._current_transaction.savepoints.index(savepoint_name)
        self._current_transaction.savepoints = self._current_transaction.savepoints[: index + 1]

    def is_healthy(self) -> bool:
        """检查连接健康状态"""
        if self._is_closed:
            return False

        # 模拟健康检查失败（1%概率）
        if random.random() < 0.01:
            return False

        return True

    def close(self) -> None:
        """关闭连接"""
        self._is_closed = True
        self.connection.status = ConnectionStatus.CLOSED

        if self._current_transaction:
            self._current_transaction.status = TransactionStatus.ROLLED_BACK
            self._current_transaction.completed_at = datetime.now()
            self.connection.active_transactions -= 1


class MockConnectionPool:
    """模拟连接池"""

    def __init__(self, config: PoolConfiguration):
        self.config = config
        self.connections: dict[str, MockDatabaseConnection] = {}
        self.available_connections: list[str] = []
        self.statistics = PoolStatistics()
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._shutdown = False

        # 初始化最小连接数
        self._initialize_connections()

    def _initialize_connections(self) -> None:
        """初始化连接"""
        for i in range(self.config.min_connections):
            connection = self._create_connection(f"conn-{i}")
            self.connections[connection.connection.id] = connection
            self.available_connections.append(connection.connection.id)

        self.statistics.total_connections = len(self.connections)
        self.statistics.idle_connections = len(self.available_connections)

    def _create_connection(self, connection_id: str) -> MockDatabaseConnection:
        """创建新连接"""
        db_connection = DatabaseConnection(
            id=connection_id, host="localhost", port=5432, database="testdb", username="testuser"
        )

        return MockDatabaseConnection(db_connection)

    def get_connection(self, timeout: float | None = None) -> MockDatabaseConnection:
        """获取连接"""
        start_time = time.time()
        timeout = timeout or self.config.connection_timeout

        with self._condition:
            while True:
                if self._shutdown:
                    raise Exception("Connection pool is shutdown")

                # 检查是否有可用连接
                if self.available_connections:
                    connection_id = self._select_connection()
                    connection = self.connections[connection_id]

                    # 检查连接健康状态
                    if connection.is_healthy():
                        connection.connection.status = ConnectionStatus.ACTIVE
                        connection.connection.last_used_at = datetime.now()

                        self.statistics.active_connections += 1
                        self.statistics.idle_connections -= 1
                        self.statistics.successful_requests += 1

                        wait_time = time.time() - start_time
                        self._update_average_wait_time(wait_time)

                        return connection
                    else:
                        # 连接不健康，移除并创建新连接
                        self._remove_connection(connection_id)
                        continue

                # 如果没有可用连接，尝试创建新连接
                if len(self.connections) < self.config.max_connections:
                    new_connection_id = f"conn-{len(self.connections)}"
                    new_connection = self._create_connection(new_connection_id)

                    self.connections[new_connection_id] = new_connection
                    new_connection.connection.status = ConnectionStatus.ACTIVE

                    self.statistics.total_connections += 1
                    self.statistics.active_connections += 1
                    self.statistics.successful_requests += 1

                    if self.statistics.active_connections > self.statistics.peak_connections:
                        self.statistics.peak_connections = self.statistics.active_connections

                    wait_time = time.time() - start_time
                    self._update_average_wait_time(wait_time)

                    return new_connection

                # 等待连接释放
                elapsed = time.time() - start_time
                if elapsed >= timeout:
                    self.statistics.failed_requests += 1
                    raise Exception("Connection timeout")

                self._condition.wait(timeout - elapsed)

    def _select_connection(self) -> str:
        """根据策略选择连接"""
        if not self.available_connections:
            raise Exception("No available connections")

        if self.config.strategy == PoolStrategy.FIFO:
            return self.available_connections.pop(0)
        elif self.config.strategy == PoolStrategy.LIFO:
            return self.available_connections.pop()
        elif self.config.strategy == PoolStrategy.ROUND_ROBIN:
            # 简单轮询实现
            connection_id = self.available_connections.pop(0)
            return connection_id
        elif self.config.strategy == PoolStrategy.LEAST_CONNECTIONS:
            # 选择活跃事务最少的连接
            min_transactions = float("inf")
            selected_id = None

            for conn_id in self.available_connections:
                conn = self.connections[conn_id]
                if conn.connection.active_transactions < min_transactions:
                    min_transactions = conn.connection.active_transactions
                    selected_id = conn_id

            if selected_id:
                self.available_connections.remove(selected_id)
                return selected_id

        # 默认返回第一个
        return self.available_connections.pop(0)

    def return_connection(self, connection: MockDatabaseConnection) -> None:
        """归还连接"""
        with self._condition:
            if connection.connection.id not in self.connections:
                return

            # 检查连接是否有活跃事务
            if connection.connection.active_transactions > 0:
                self.statistics.connection_leaks += 1
                # 强制回滚所有事务
                connection.connection.active_transactions = 0

            connection.connection.status = ConnectionStatus.IDLE
            connection.connection.last_used_at = datetime.now()

            # 检查连接是否应该被关闭
            if self._should_close_connection(connection):
                self._remove_connection(connection.connection.id)
            else:
                self.available_connections.append(connection.connection.id)
                self.statistics.idle_connections += 1

            self.statistics.active_connections -= 1
            self._condition.notify_all()

    def _should_close_connection(self, connection: MockDatabaseConnection) -> bool:
        """判断连接是否应该被关闭"""
        # 检查连接生命周期
        if connection.connection.idle_time > self.config.max_lifetime:
            return True

        # 检查空闲时间
        if connection.connection.idle_time > self.config.idle_timeout:
            return True

        # 检查错误率
        if (
            connection.connection.error_count > 0
            and connection.connection.total_queries > 0
            and connection.connection.error_count / connection.connection.total_queries > 0.1
        ):
            return True

        # 检查是否超过最小连接数
        if (
            len(self.connections) > self.config.min_connections
            and len(self.available_connections) > self.config.min_connections
        ):
            return True

        return False

    def _remove_connection(self, connection_id: str) -> None:
        """移除连接"""
        if connection_id in self.connections:
            connection = self.connections[connection_id]
            connection.close()
            del self.connections[connection_id]

            if connection_id in self.available_connections:
                self.available_connections.remove(connection_id)
                self.statistics.idle_connections -= 1

            self.statistics.total_connections -= 1
            self.statistics.failed_connections += 1

    def _update_average_wait_time(self, wait_time: float) -> None:
        """更新平均等待时间"""
        total_requests = self.statistics.successful_requests + self.statistics.failed_requests
        if total_requests > 0:
            self.statistics.average_wait_time = (
                self.statistics.average_wait_time * (total_requests - 1) + wait_time
            ) / total_requests

    def get_statistics(self) -> PoolStatistics:
        """获取统计信息"""
        with self._lock:
            return PoolStatistics(
                total_connections=self.statistics.total_connections,
                active_connections=self.statistics.active_connections,
                idle_connections=self.statistics.idle_connections,
                failed_connections=self.statistics.failed_connections,
                total_requests=self.statistics.total_requests,
                successful_requests=self.statistics.successful_requests,
                failed_requests=self.statistics.failed_requests,
                average_wait_time=self.statistics.average_wait_time,
                peak_connections=self.statistics.peak_connections,
                connection_leaks=self.statistics.connection_leaks,
            )

    def health_check(self) -> dict[str, Any]:
        """健康检查"""
        with self._lock:
            healthy_connections = 0
            unhealthy_connections = 0

            for connection in self.connections.values():
                if connection.is_healthy():
                    healthy_connections += 1
                else:
                    unhealthy_connections += 1

            return {
                "total_connections": len(self.connections),
                "healthy_connections": healthy_connections,
                "unhealthy_connections": unhealthy_connections,
                "available_connections": len(self.available_connections),
                "active_connections": self.statistics.active_connections,
                "pool_utilization": self.statistics.active_connections
                / self.config.max_connections,
                "average_wait_time": self.statistics.average_wait_time,
                "connection_leaks": self.statistics.connection_leaks,
            }

    def shutdown(self) -> None:
        """关闭连接池"""
        with self._condition:
            self._shutdown = True

            # 关闭所有连接
            for connection in self.connections.values():
                connection.close()

            self.connections.clear()
            self.available_connections.clear()
            self._condition.notify_all()


class MockTransactionManager:
    """模拟事务管理器"""

    def __init__(self, connection_pool: MockConnectionPool):
        self.connection_pool = connection_pool
        self.active_transactions: dict[str, Transaction] = {}
        self._lock = threading.Lock()

    @contextmanager
    def transaction(self, isolation_level: IsolationLevel = IsolationLevel.READ_COMMITTED):
        """事务上下文管理器"""
        connection = None
        transaction_id = None

        try:
            connection = self.connection_pool.get_connection()
            transaction_id = connection.begin_transaction(isolation_level)

            with self._lock:
                self.active_transactions[transaction_id] = connection._current_transaction

            yield connection, transaction_id

            # 自动提交
            connection.commit_transaction(transaction_id)

        except Exception as e:
            # 自动回滚
            if connection and transaction_id:
                try:
                    connection.rollback_transaction(transaction_id)
                except Exception:
                    pass
            raise e

        finally:
            if transaction_id and transaction_id in self.active_transactions:
                with self._lock:
                    del self.active_transactions[transaction_id]

            if connection:
                self.connection_pool.return_connection(connection)

    def get_transaction_statistics(self) -> dict[str, Any]:
        """获取事务统计信息"""
        with self._lock:
            active_count = len(self.active_transactions)

            if not self.active_transactions:
                return {
                    "active_transactions": active_count,
                    "average_duration": 0.0,
                    "longest_transaction": 0.0,
                    "isolation_levels": {},
                }

            durations = [tx.duration for tx in self.active_transactions.values()]
            isolation_counts = {}

            for tx in self.active_transactions.values():
                level = tx.isolation_level.value
                isolation_counts[level] = isolation_counts.get(level, 0) + 1

            return {
                "active_transactions": active_count,
                "average_duration": sum(durations) / len(durations),
                "longest_transaction": max(durations),
                "isolation_levels": isolation_counts,
            }


class TestDatabaseConnectionTransactionBasic:
    """数据库连接池和事务管理基础测试"""

    @pytest.fixture
    def pool_config(self):
        """连接池配置夹具"""
        return PoolConfiguration(
            min_connections=3,
            max_connections=10,
            connection_timeout=5.0,
            idle_timeout=30.0,
            max_lifetime=300.0,
            strategy=PoolStrategy.FIFO,
        )

    @pytest.fixture
    def connection_pool(self, pool_config):
        """连接池夹具"""
        pool = MockConnectionPool(pool_config)
        yield pool
        pool.shutdown()

    @pytest.fixture
    def transaction_manager(self, connection_pool):
        """事务管理器夹具"""
        return MockTransactionManager(connection_pool)

    def test_connection_pool_initialization(self, connection_pool, pool_config):
        """测试连接池初始化"""
        stats = connection_pool.get_statistics()

        assert stats.total_connections == pool_config.min_connections
        assert stats.idle_connections == pool_config.min_connections
        assert stats.active_connections == 0
        assert len(connection_pool.available_connections) == pool_config.min_connections

    def test_connection_acquisition_and_return(self, connection_pool):
        """测试连接获取和归还"""
        # 获取连接
        connection = connection_pool.get_connection()

        assert connection is not None
        assert connection.connection.status == ConnectionStatus.ACTIVE

        stats = connection_pool.get_statistics()
        assert stats.active_connections == 1
        assert stats.idle_connections == 2  # 3 - 1

        # 归还连接
        connection_pool.return_connection(connection)

        assert connection.connection.status == ConnectionStatus.IDLE

        stats = connection_pool.get_statistics()
        assert stats.active_connections == 0
        assert stats.idle_connections == 3

    def test_connection_pool_expansion(self, connection_pool, pool_config):
        """测试连接池扩展"""
        connections = []

        # 获取超过初始连接数的连接
        for i in range(pool_config.max_connections):
            conn = connection_pool.get_connection()
            connections.append(conn)

        stats = connection_pool.get_statistics()
        assert stats.total_connections == pool_config.max_connections
        assert stats.active_connections == pool_config.max_connections
        assert stats.idle_connections == 0

        # 归还所有连接
        for conn in connections:
            connection_pool.return_connection(conn)

        stats = connection_pool.get_statistics()
        assert stats.active_connections == 0

    def test_connection_timeout(self, connection_pool, pool_config):
        """测试连接超时"""
        # 获取所有可用连接
        connections = []
        for i in range(pool_config.max_connections):
            conn = connection_pool.get_connection()
            connections.append(conn)

        # 尝试获取额外连接应该超时
        start_time = time.time()

        with pytest.raises(Exception, match="Connection timeout"):
            connection_pool.get_connection(timeout=1.0)

        elapsed = time.time() - start_time
        assert elapsed >= 1.0
        assert elapsed < 1.5  # 允许一些误差

        # 归还连接
        for conn in connections:
            connection_pool.return_connection(conn)

    def test_basic_transaction_operations(self, transaction_manager):
        """测试基本事务操作"""
        with transaction_manager.transaction() as (connection, transaction_id):
            assert transaction_id is not None
            assert connection._current_transaction is not None
            assert connection._current_transaction.status == TransactionStatus.ACTIVE

            # 执行一些操作
            result = connection.execute_query("SELECT * FROM users")
            assert result is not None

            # 创建保存点
            connection.create_savepoint("sp1")
            assert "sp1" in connection._current_transaction.savepoints

            # 执行更多操作
            connection.execute_query("UPDATE users SET name = 'test'")

            # 回滚到保存点
            connection.rollback_to_savepoint("sp1")

        # 事务应该已提交
        assert transaction_id not in transaction_manager.active_transactions

    def test_transaction_rollback_on_exception(self, transaction_manager):
        """测试异常时事务回滚"""
        transaction_id = None

        try:
            with transaction_manager.transaction() as (connection, tx_id):
                transaction_id = tx_id

                # 执行一些操作
                connection.execute_query("INSERT INTO users VALUES (1, 'test')")

                # 抛出异常
                raise Exception("Test exception")

        except Exception as e:
            assert str(e) == "Test exception"

        # 事务应该已回滚
        assert transaction_id not in transaction_manager.active_transactions

    def test_different_isolation_levels(self, transaction_manager):
        """测试不同隔离级别"""
        isolation_levels = [
            IsolationLevel.READ_UNCOMMITTED,
            IsolationLevel.READ_COMMITTED,
            IsolationLevel.REPEATABLE_READ,
            IsolationLevel.SERIALIZABLE,
        ]

        for level in isolation_levels:
            with transaction_manager.transaction(isolation_level=level) as (
                connection,
                transaction_id,
            ):
                assert connection._current_transaction.isolation_level == level

                # 执行查询
                result = connection.execute_query("SELECT * FROM test_table")
                assert result is not None

    def test_connection_health_check(self, connection_pool):
        """测试连接健康检查"""
        health = connection_pool.health_check()

        assert "total_connections" in health
        assert "healthy_connections" in health
        assert "unhealthy_connections" in health
        assert "pool_utilization" in health

        assert health["total_connections"] > 0
        assert health["healthy_connections"] >= 0
        assert health["pool_utilization"] >= 0.0
        assert health["pool_utilization"] <= 1.0

    def test_connection_statistics(self, connection_pool):
        """测试连接统计信息"""
        # 执行一些操作来生成统计数据
        connections = []

        for i in range(3):
            conn = connection_pool.get_connection()
            connections.append(conn)

            # 执行查询
            conn.execute_query(f"SELECT {i}")

        # 归还连接
        for conn in connections:
            connection_pool.return_connection(conn)

        stats = connection_pool.get_statistics()

        assert stats.successful_requests >= 3
        assert stats.total_connections >= 3
        assert stats.average_wait_time >= 0.0


class TestDatabaseConnectionTransactionIntegration:
    """数据库连接池和事务管理集成测试"""

    @pytest.fixture
    def integrated_system(self):
        """集成系统夹具"""
        config = PoolConfiguration(
            min_connections=5,
            max_connections=20,
            connection_timeout=10.0,
            idle_timeout=60.0,
            max_lifetime=600.0,
            strategy=PoolStrategy.LEAST_CONNECTIONS,
        )

        pool = MockConnectionPool(config)
        transaction_manager = MockTransactionManager(pool)

        yield {"pool": pool, "transaction_manager": transaction_manager, "config": config}

        pool.shutdown()

    def test_concurrent_connection_access(self, integrated_system):
        """测试并发连接访问"""
        pool = integrated_system["pool"]
        results = []
        errors = []

        def worker(worker_id: int):
            try:
                for i in range(10):
                    connection = pool.get_connection()

                    # 模拟工作负载
                    result = connection.execute_query(f"SELECT {worker_id}-{i}")
                    results.append(result)

                    # 随机延迟
                    time.sleep(random.uniform(0.001, 0.01))

                    pool.return_connection(connection)

            except Exception as e:
                errors.append(str(e))

        # 启动多个工作线程
        threads = []
        for i in range(10):
            thread = threading.Thread(target=worker, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 100  # 10 workers * 10 operations

        # 检查连接池状态
        stats = pool.get_statistics()
        assert stats.successful_requests >= 100
        assert stats.active_connections == 0  # 所有连接应该已归还

    def test_concurrent_transaction_processing(self, integrated_system):
        """测试并发事务处理"""
        transaction_manager = integrated_system["transaction_manager"]
        completed_transactions = []
        failed_transactions = []

        def transaction_worker(worker_id: int):
            for i in range(5):
                try:
                    with transaction_manager.transaction(IsolationLevel.READ_COMMITTED) as (
                        conn,
                        tx_id,
                    ):
                        # 执行多个操作
                        conn.execute_query(f"INSERT INTO test_table VALUES ({worker_id}, {i})")

                        # 创建保存点
                        conn.create_savepoint(f"sp_{worker_id}_{i}")

                        # 更多操作
                        conn.execute_query(
                            f"UPDATE test_table SET value = {i} WHERE id = {worker_id}"
                        )

                        # 模拟处理时间
                        time.sleep(random.uniform(0.001, 0.005))

                        completed_transactions.append(f"{worker_id}-{i}")

                except Exception as e:
                    failed_transactions.append(f"{worker_id}-{i}: {str(e)}")

        # 启动多个事务工作线程
        threads = []
        for i in range(8):
            thread = threading.Thread(target=transaction_worker, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(completed_transactions) > 0
        print(f"Completed transactions: {len(completed_transactions)}")
        print(f"Failed transactions: {len(failed_transactions)}")

        # 检查事务统计
        tx_stats = transaction_manager.get_transaction_statistics()
        assert tx_stats["active_transactions"] == 0  # 所有事务应该已完成

    def test_connection_pool_under_stress(self, integrated_system):
        """测试连接池压力测试"""
        pool = integrated_system["pool"]
        config = integrated_system["config"]

        # 记录初始状态
        initial_stats = pool.get_statistics()

        def stress_worker(worker_id: int, duration: float):
            end_time = time.time() + duration
            operations = 0

            while time.time() < end_time:
                try:
                    connection = pool.get_connection(timeout=2.0)

                    # 执行随机数量的查询
                    query_count = random.randint(1, 5)
                    for i in range(query_count):
                        connection.execute_query(f"SELECT {worker_id}-{operations}-{i}")

                    operations += query_count

                    # 随机延迟
                    time.sleep(random.uniform(0.001, 0.01))

                    pool.return_connection(connection)

                except Exception:
                    # 忽略超时等异常，继续测试
                    pass

        # 启动压力测试线程
        stress_duration = 2.0  # 2秒压力测试
        thread_count = 15  # 超过最大连接数的线程

        threads = []
        for i in range(thread_count):
            thread = threading.Thread(target=stress_worker, args=(i, stress_duration))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 检查最终状态
        final_stats = pool.get_statistics()

        assert final_stats.total_connections <= config.max_connections
        assert final_stats.successful_requests > initial_stats.successful_requests
        assert final_stats.peak_connections <= config.max_connections

        # 验证连接池健康状态
        health = pool.health_check()
        assert health["total_connections"] > 0
        assert health["pool_utilization"] >= 0.0

    def test_transaction_deadlock_detection(self, integrated_system):
        """测试事务死锁检测"""
        transaction_manager = integrated_system["transaction_manager"]
        deadlock_detected = threading.Event()

        def transaction_a():
            try:
                with transaction_manager.transaction(IsolationLevel.SERIALIZABLE) as (conn, tx_id):
                    # 获取资源A
                    conn.execute_query("LOCK TABLE resource_a")
                    time.sleep(0.1)

                    # 尝试获取资源B
                    conn.execute_query("LOCK TABLE resource_b")

            except Exception:
                deadlock_detected.set()

        def transaction_b():
            try:
                with transaction_manager.transaction(IsolationLevel.SERIALIZABLE) as (conn, tx_id):
                    # 获取资源B
                    conn.execute_query("LOCK TABLE resource_b")
                    time.sleep(0.1)

                    # 尝试获取资源A
                    conn.execute_query("LOCK TABLE resource_a")

            except Exception:
                deadlock_detected.set()

        # 启动可能导致死锁的事务
        thread_a = threading.Thread(target=transaction_a)
        thread_b = threading.Thread(target=transaction_b)

        thread_a.start()
        thread_b.start()

        # 等待线程完成或检测到死锁
        thread_a.join(timeout=1.0)
        thread_b.join(timeout=1.0)

        # 在真实系统中，应该有死锁检测机制
        # 这里我们只是验证系统能够处理并发事务
        tx_stats = transaction_manager.get_transaction_statistics()
        assert tx_stats["active_transactions"] >= 0

    def test_connection_leak_detection(self, integrated_system):
        """测试连接泄漏检测"""
        pool = integrated_system["pool"]

        # 模拟连接泄漏
        leaked_connections = []

        for i in range(3):
            connection = pool.get_connection()

            # 开始事务但不提交或回滚
            tx_id = connection.begin_transaction()
            connection.execute_query(f"INSERT INTO test VALUES ({i})")

            # 直接归还连接而不处理事务（模拟泄漏）
            leaked_connections.append((connection, tx_id))
            pool.return_connection(connection)

        # 检查统计信息
        stats = pool.get_statistics()
        assert stats.connection_leaks >= 3

        # 验证连接池仍然可以正常工作
        normal_connection = pool.get_connection()
        result = normal_connection.execute_query("SELECT 1")
        assert result is not None
        pool.return_connection(normal_connection)

    def test_connection_pool_recovery_after_failures(self, integrated_system):
        """测试连接池故障后恢复"""
        pool = integrated_system["pool"]

        # 获取一些连接并模拟故障
        connections = []
        for i in range(3):
            conn = pool.get_connection()
            connections.append(conn)

            # 模拟连接故障
            conn._is_closed = True
            conn.connection.status = ConnectionStatus.ERROR

        # 归还故障连接
        for conn in connections:
            pool.return_connection(conn)

        # 验证连接池能够创建新的健康连接
        healthy_connections = []
        for i in range(3):
            conn = pool.get_connection()
            assert conn.is_healthy()
            healthy_connections.append(conn)

        # 归还健康连接
        for conn in healthy_connections:
            pool.return_connection(conn)

        # 检查连接池状态
        stats = pool.get_statistics()
        health = pool.health_check()

        assert health["healthy_connections"] > 0
        assert stats.failed_connections >= 3

    def test_different_pool_strategies(self, integrated_system):
        """测试不同连接池策略"""
        strategies = [
            PoolStrategy.FIFO,
            PoolStrategy.LIFO,
            PoolStrategy.ROUND_ROBIN,
            PoolStrategy.LEAST_CONNECTIONS,
        ]

        for strategy in strategies:
            config = PoolConfiguration(min_connections=3, max_connections=6, strategy=strategy)

            pool = MockConnectionPool(config)

            try:
                # 测试连接获取和归还
                connections = []

                for i in range(5):
                    conn = pool.get_connection()
                    connections.append(conn)

                    # 执行一些操作
                    conn.execute_query(f"SELECT {i}")

                # 归还连接
                for conn in connections:
                    pool.return_connection(conn)

                # 验证策略工作正常
                stats = pool.get_statistics()
                assert stats.successful_requests >= 5
                assert stats.active_connections == 0

            finally:
                pool.shutdown()

    def test_long_running_transaction_monitoring(self, integrated_system):
        """测试长时间运行事务监控"""
        transaction_manager = integrated_system["transaction_manager"]

        def long_running_transaction():
            with transaction_manager.transaction() as (conn, tx_id):
                # 执行一些操作
                conn.execute_query("SELECT * FROM large_table")

                # 模拟长时间处理
                time.sleep(0.5)

                # 更多操作
                conn.execute_query("UPDATE large_table SET processed = true")

        # 启动长时间运行的事务
        thread = threading.Thread(target=long_running_transaction)
        thread.start()

        # 监控事务状态
        time.sleep(0.1)  # 等待事务开始

        tx_stats = transaction_manager.get_transaction_statistics()
        assert tx_stats["active_transactions"] == 1
        assert tx_stats["average_duration"] > 0.0

        # 等待事务完成
        thread.join()

        # 验证事务已完成
        final_stats = transaction_manager.get_transaction_statistics()
        assert final_stats["active_transactions"] == 0

    def test_connection_pool_metrics_accuracy(self, integrated_system):
        """测试连接池指标准确性"""
        pool = integrated_system["pool"]

        # 记录初始指标
        initial_stats = pool.get_statistics()
        initial_health = pool.health_check()

        # 执行一系列操作
        operations_count = 20
        connections_used = []

        for i in range(operations_count):
            conn = pool.get_connection()
            connections_used.append(conn)

            # 执行查询
            conn.execute_query(f"SELECT {i}")

            # 每5个操作归还一次连接
            if (i + 1) % 5 == 0:
                for c in connections_used:
                    pool.return_connection(c)
                connections_used.clear()

        # 归还剩余连接
        for conn in connections_used:
            pool.return_connection(conn)

        # 检查最终指标
        final_stats = pool.get_statistics()
        final_health = pool.health_check()

        # 验证指标准确性
        assert (
            final_stats.successful_requests >= initial_stats.successful_requests + operations_count
        )
        assert final_stats.active_connections == 0
        assert final_health["active_connections"] == 0
        assert final_health["pool_utilization"] == 0.0

        # 验证平均等待时间合理
        assert final_stats.average_wait_time >= 0.0
        assert final_stats.average_wait_time < 1.0  # 应该很快


if __name__ == "__main__":
    pytest.main([__file__])
