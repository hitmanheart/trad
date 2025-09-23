"""测试容器管理器

提供独立的测试容器管理，确保测试间的完全隔离。
在Docker容器内运行时，使用现有的测试容器而非创建新容器。
"""

import logging
import os
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

logger = logging.getLogger(__name__)


@dataclass
class ContainerContext:
    """容器上下文"""

    test_id: str
    container_prefix: str
    mongo_port: int
    redis_port: int
    network_name: str
    volumes: dict[str, str]
    created_at: float
    cleanup_required: bool = True

    @property
    def mongodb_port(self) -> int:
        """MongoDB端口的兼容性别名"""
        return self.mongo_port

    def get_mongo_client(self):
        """获取MongoDB客户端"""
        try:
            from pymongo import MongoClient

            if hasattr(self, "_in_docker") and self._in_docker:
                # 在Docker容器内，连接到测试数据库服务
                return MongoClient("mongodb://mongo:27017")
            else:
                # 独立容器，使用映射端口
                return MongoClient(f"mongodb://localhost:{self.mongo_port}")
        except ImportError:
            return None

    def get_redis_client(self):
        """获取Redis客户端"""
        try:
            import redis

            if hasattr(self, "_in_docker") and self._in_docker:
                # 在Docker容器内，连接到测试Redis服务
                return redis.Redis(host="redis", port=6379, db=0)
            else:
                # 独立容器，使用映射端口
                return redis.Redis(host="localhost", port=self.redis_port, db=0)
        except ImportError:
            return None


class DatabaseResetter(Protocol):
    """数据库重置器协议"""

    def reset_database(self, connection_string: str) -> None: ...


class TestContainerManager:
    """测试容器管理器

    负责管理测试容器的生命周期，包括：
    - 创建独立的测试容器（仅在非容器环境）
    - 管理容器网络隔离
    - 重置数据库状态
    - 清理容器资源

    在Docker容器内运行时，使用现有的测试容器。
    """

    def __init__(self, project_root: Path | None = None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.project_root = project_root or Path.cwd()
        self.test_compose_file = self.project_root / "docker-compose.test.yml"
        self._active_containers: dict[str, ContainerContext] = {}
        self._port_pool = list(range(27018, 27100))  # MongoDB端口池
        self._redis_port_pool = list(range(6380, 6450))  # Redis端口池
        self._in_docker = self._detect_docker_environment()

    def _detect_docker_environment(self) -> bool:
        """检测是否在Docker容器内运行"""
        return os.path.exists("/.dockerenv") or os.getenv("IN_DOCKER") == "1"

    def _is_docker_available(self) -> bool:
        """检查Docker是否可用"""
        if self._in_docker:
            return False  # 容器内不使用Docker

        try:
            subprocess.run(["docker", "--version"], check=True, capture_output=True, text=True)
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            return False

    def _get_available_ports(self) -> tuple[int, int]:
        """获取可用端口"""
        # 简化实现：使用时间戳确保端口唯一性
        timestamp = int(time.time() * 1000) % 1000
        mongo_port = 27018 + (timestamp % 50)
        redis_port = 6380 + (timestamp % 50)
        return mongo_port, redis_port

    @contextmanager
    def create_isolated_container(self, test_name: str):
        """创建隔离的测试容器上下文"""
        if self._in_docker:
            # 在Docker容器内，使用现有的测试容器
            context = self._create_docker_context(test_name)
        else:
            # 在宿主机上，创建独立的测试容器
            context = self._create_standalone_context(test_name)

        self._active_containers[context.test_id] = context

        try:
            if not self._in_docker and self._is_docker_available():
                self._start_isolated_containers(context)

            # 重置数据库状态
            self._reset_database_state(context)

            yield context

        finally:
            if context.cleanup_required and not self._in_docker:
                self.cleanup_container(context)

            self._active_containers.pop(context.test_id, None)

    def _create_docker_context(self, test_name: str) -> ContainerContext:
        """创建Docker容器内的测试上下文"""
        test_id = f"{test_name}_{int(time.time() * 1000)}"

        context = ContainerContext(
            test_id=test_id,
            container_prefix=f"test_{test_id}",
            network_name="test-network",  # 使用现有网络
            mongo_port=27017,  # 使用测试容器端口
            redis_port=6379,  # 使用测试容器端口
            volumes={},
            created_at=time.time(),
            cleanup_required=False,  # 不清理现有容器
        )
        # 标记为Docker环境
        context._in_docker = True
        return context

    def _create_standalone_context(self, test_name: str) -> ContainerContext:
        """创建独立测试容器的上下文"""
        test_id = f"{test_name}_{int(time.time() * 1000)}"
        mongo_port, redis_port = self._get_available_ports()

        return ContainerContext(
            test_id=test_id,
            container_prefix=f"test_{test_id}",
            network_name=f"test_network_{test_id}",
            mongo_port=mongo_port,
            redis_port=redis_port,
            volumes={
                f"test_{test_id}_mongo_data": "/data/db",
                f"test_{test_id}_redis_data": "/data",
            },
            created_at=time.time(),
            cleanup_required=True,
        )

    def _start_isolated_containers(self, context: ContainerContext) -> None:
        """启动隔离的测试容器"""
        try:
            # 创建独立网络
            self._create_test_network(context.network_name)

            # 启动MongoDB测试容器
            self._start_mongo_container(context)

            # 启动Redis测试容器
            self._start_redis_container(context)

            self.logger.info(f"隔离容器启动成功: {context.test_id}")

        except Exception as e:
            self.logger.error(f"启动隔离容器失败: {e}")
            # 清理已创建的资源
            self._cleanup_failed_containers(context)
            raise

    def _create_test_network(self, network_name: str) -> None:
        """创建测试网络"""
        try:
            subprocess.run(
                ["docker", "network", "create", "--driver", "bridge", network_name],
                check=True,
                capture_output=True,
                text=True,
            )

            self.logger.debug(f"创建测试网络: {network_name}")

        except subprocess.CalledProcessError as e:
            if "already exists" not in e.stderr:
                raise

    def _start_mongo_container(self, context: ContainerContext) -> None:
        """启动MongoDB测试容器"""
        container_name = f"{context.container_prefix}_mongo"
        volume_name = f"{context.container_prefix}_mongo_data"

        # 创建数据卷
        subprocess.run(
            ["docker", "volume", "create", volume_name], check=False, capture_output=True
        )

        # 启动容器
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                container_name,
                "--network",
                context.network_name,
                "-p",
                f"{context.mongo_port}:27017",
                "-v",
                f"{volume_name}:/data/db",
                "-e",
                "MONGO_INITDB_DATABASE=test_db",
                "mongo:7.0",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        self.logger.debug(f"启动MongoDB容器: {container_name}")

    def _start_redis_container(self, context: ContainerContext) -> None:
        """启动Redis测试容器"""
        container_name = f"{context.container_prefix}_redis"
        volume_name = f"{context.container_prefix}_redis_data"

        # 创建数据卷
        subprocess.run(
            ["docker", "volume", "create", volume_name], check=False, capture_output=True
        )

        # 启动容器
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                container_name,
                "--network",
                context.network_name,
                "-p",
                f"{context.redis_port}:6379",
                "-v",
                f"{volume_name}:/data",
                "redis:7.2-alpine",
                "redis-server",
                "--appendonly",
                "yes",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        self.logger.debug(f"启动Redis容器: {container_name}")

    def _wait_for_containers_ready(self, context: ContainerContext, timeout: int = 30) -> None:
        """等待容器就绪"""
        from core.kernel.performance_config import get_performance_config, get_performance_monitor

        config = get_performance_config()
        monitor = get_performance_monitor()

        # 使用配置的超时和检查间隔
        actual_timeout = config.container_config.startup_timeout_seconds
        check_interval = config.container_config.health_check_interval_seconds
        max_retries = config.container_config.max_health_check_retries

        start_time = time.time()
        retry_count = 0

        while time.time() - start_time < actual_timeout and retry_count < max_retries:
            try:
                # 检查MongoDB
                mongo_start = time.time()
                mongo_result = subprocess.run(
                    [
                        "docker",
                        "exec",
                        f"{context.container_prefix}_mongo",
                        "mongosh",
                        "--eval",
                        "db.runCommand('ping')",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                mongo_duration = time.time() - mongo_start
                monitor.record_database_operation("mongo_health_check", mongo_duration)

                # 检查Redis
                redis_start = time.time()
                redis_result = subprocess.run(
                    ["docker", "exec", f"{context.container_prefix}_redis", "redis-cli", "ping"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                redis_duration = time.time() - redis_start
                monitor.record_database_operation("redis_health_check", redis_duration)

                mongo_ready = mongo_result.returncode == 0
                redis_ready = "PONG" in redis_result.stdout

                if mongo_ready and redis_ready:
                    total_startup_time = time.time() - start_time
                    monitor.record_container_startup("all_containers", total_startup_time)
                    self.logger.info(f"容器就绪: {context.test_id}，耗时 {total_startup_time:.2f}s")
                    return

                self.logger.info(
                    f"等待容器就绪... MongoDB: {mongo_ready}, Redis: {redis_ready} "
                    f"(重试 {retry_count + 1}/{max_retries})"
                )

            except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
                self.logger.warning(f"检查容器状态时出错: {e}")

            time.sleep(check_interval)
            retry_count += 1

        total_time = time.time() - start_time
        raise TimeoutError(
            f"等待容器就绪超时: {context.test_id} "
            f"(实际耗时: {total_time:.2f}s, 重试次数: {retry_count})"
        )

    def _reset_database_state(self, context: ContainerContext) -> None:
        """重置数据库状态"""
        from core.kernel.performance_config import get_performance_config, get_performance_monitor

        config = get_performance_config()
        monitor = get_performance_monitor()
        reset_strategy = config.database_config.reset_strategy

        start_time = time.time()

        try:
            if self._in_docker:
                # 在Docker容器内，连接到测试数据库并清理
                self._reset_docker_databases()
            else:
                # 独立容器，等待就绪后重置
                self._wait_for_containers_ready(context)
                if reset_strategy == "truncate":
                    # 快速截断表（推荐）
                    self._truncate_collections(context)
                elif reset_strategy == "drop_recreate":
                    # 删除并重建数据库
                    self._drop_and_recreate_databases(context)
                elif reset_strategy == "selective":
                    # 选择性清理
                    self._selective_cleanup(context)
                else:
                    # 默认使用原有方法
                    self._reset_standalone_databases(context)

            reset_duration = time.time() - start_time
            monitor.record_database_operation("database_reset", reset_duration)
            self.logger.info(
                f"数据库重置完成: {context.test_id}，策略: "
                f"{reset_strategy if not self._in_docker else 'docker'}，"
                f"耗时 {reset_duration:.2f}s"
            )

        except Exception as e:
            reset_duration = time.time() - start_time
            monitor.record_database_operation("database_reset_failed", reset_duration)
            self.logger.error(f"数据库重置失败: {context.test_id}，错误: {e}")
            raise

    def _truncate_collections(self, context: ContainerContext) -> None:
        """截断MongoDB集合（快速）"""
        try:
            # 获取所有集合并清空
            collections_cmd = [
                "docker",
                "exec",
                f"{context.container_prefix}_mongo",
                "mongosh",
                "--eval",
                "db.adminCommand('listCollections').cursor."
                "firstBatch.forEach(function(collection) { "
                "db[collection.name].deleteMany({}); })",
            ]
            subprocess.run(collections_cmd, check=True, capture_output=True, timeout=10)

            # 清空Redis
            redis_cmd = [
                "docker",
                "exec",
                f"{context.container_prefix}_redis",
                "redis-cli",
                "FLUSHALL",
            ]
            subprocess.run(redis_cmd, check=True, capture_output=True, timeout=5)

        except subprocess.CalledProcessError as e:
            self.logger.warning(f"截断操作部分失败: {e}")

    def _drop_and_recreate_databases(self, context: ContainerContext) -> None:
        """删除并重建数据库（较慢但彻底）"""
        try:
            # 删除MongoDB数据库
            drop_cmd = [
                "docker",
                "exec",
                f"{context.container_prefix}_mongo",
                "mongosh",
                "--eval",
                "db.dropDatabase()",
            ]
            subprocess.run(drop_cmd, check=True, capture_output=True, timeout=15)

            # 清空Redis
            redis_cmd = [
                "docker",
                "exec",
                f"{context.container_prefix}_redis",
                "redis-cli",
                "FLUSHALL",
            ]
            subprocess.run(redis_cmd, check=True, capture_output=True, timeout=5)

        except subprocess.CalledProcessError as e:
            self.logger.warning(f"删除重建操作失败: {e}")

    def _selective_cleanup(self, context: ContainerContext) -> None:
        """选择性清理（仅清理测试相关数据）"""
        try:
            # 清理特定的测试集合
            test_collections = ["test_data", "temp_data", "cache_data"]
            for collection in test_collections:
                cleanup_cmd = [
                    "docker",
                    "exec",
                    f"{context.container_prefix}_mongo",
                    "mongosh",
                    "--eval",
                    f"db.{collection}.deleteMany({{}})",
                ]
                subprocess.run(cleanup_cmd, capture_output=True, timeout=5)

            # 清理Redis中的测试键
            redis_cmd = [
                "docker",
                "exec",
                f"{context.container_prefix}_redis",
                "redis-cli",
                "EVAL",
                "for i, name in ipairs(redis.call('KEYS', 'test:*')) "
                "do redis.call('DEL', name); end",
                "0",
            ]
            subprocess.run(redis_cmd, capture_output=True, timeout=5)

        except subprocess.CalledProcessError as e:
            self.logger.warning(f"选择性清理操作失败: {e}")

    def _reset_docker_databases(self) -> None:
        """重置Docker容器内的测试数据库"""
        try:
            # 重置MongoDB测试数据库
            from pymongo import MongoClient

            mongo_client = MongoClient("mongodb://mongo:27017")

            # 清理所有数据库
            for db_name in mongo_client.list_database_names():
                if db_name not in ["admin", "local", "config"]:
                    mongo_client.drop_database(db_name)

            mongo_client.close()

        except Exception as e:
            self.logger.warning(f"MongoDB重置失败: {e}")

        try:
            # 重置Redis测试数据库
            import redis

            redis_client = redis.Redis(host="redis", port=6379, db=0)
            redis_client.flushall()  # 清理所有数据库
            redis_client.close()

        except Exception as e:
            self.logger.warning(f"Redis重置失败: {e}")

    def _reset_standalone_databases(self, context: ContainerContext) -> None:
        """重置独立容器的数据库"""
        try:
            # 重置MongoDB
            from pymongo import MongoClient

            mongo_client = MongoClient(f"mongodb://localhost:{context.mongo_port}")
            test_db = mongo_client.get_database("test_db")

            for collection_name in test_db.list_collection_names():
                test_db.drop_collection(collection_name)

            mongo_client.close()

        except Exception as e:
            self.logger.warning(f"MongoDB重置失败: {e}")

        try:
            # 重置Redis
            import redis

            redis_client = redis.Redis(host="localhost", port=context.redis_port, db=0)
            redis_client.flushdb()
            redis_client.close()

        except Exception as e:
            self.logger.warning(f"Redis重置失败: {e}")

    def cleanup_container(self, context: ContainerContext) -> None:
        """清理容器资源"""
        if not context.cleanup_required or self._in_docker:
            return

        if not self._is_docker_available():
            self.logger.warning("Docker不可用，跳过容器清理")
            return

        duration = time.time() - context.created_at

        try:
            # 停止并删除容器
            containers = [f"{context.container_prefix}_mongo", f"{context.container_prefix}_redis"]

            for container in containers:
                subprocess.run(["docker", "rm", "-f", container], check=False, capture_output=True)

            # 删除数据卷
            for volume in context.volumes.keys():
                subprocess.run(["docker", "volume", "rm", volume], check=False, capture_output=True)

            # 删除网络
            subprocess.run(
                ["docker", "network", "rm", context.network_name], check=False, capture_output=True
            )

            self.logger.info(f"容器清理完成: {context.test_id}, 耗时: {duration:.2f}s")

        except Exception as e:
            self.logger.warning(f"清理容器失败: {e}")

    def _cleanup_failed_containers(self, context: ContainerContext) -> None:
        """清理失败的容器创建"""
        self.cleanup_container(context)

    def get_connection_config(self, context: ContainerContext) -> dict[str, Any]:
        """获取连接配置"""
        return {
            "mongodb": {"host": "localhost", "port": context.mongo_port, "database": "test_db"},
            "redis": {"host": "localhost", "port": context.redis_port, "db": 0},
        }

    def get_active_containers(self) -> dict[str, ContainerContext]:
        """获取活跃的容器上下文"""
        return self._active_containers.copy()

    def cleanup_all_containers(self) -> None:
        """清理所有活跃容器"""
        for context in list(self._active_containers.values()):
            self.cleanup_container(context)
        self._active_containers.clear()


# 全局实例
_container_manager_instance: TestContainerManager | None = None


def get_test_container_manager() -> TestContainerManager:
    """获取测试容器管理器实例"""
    global _container_manager_instance
    if _container_manager_instance is None:
        _container_manager_instance = TestContainerManager()
    return _container_manager_instance
