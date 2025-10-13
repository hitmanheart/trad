"""测试容器管理器

提供独立的测试容器管理,确保测试间的完全隔离.在Docker容器内运行时,使用现有的测试容器而非创建新容器.
"""

import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import docker
import pymongo
import redis
from docker.errors import DockerException


class IContainerManager(Protocol):
    """容器管理器接口"""

    def get_mongo_client(self) -> pymongo.MongoClient:
        """获取MongoDB客户端"""
        ...

    def get_redis_client(self) -> redis.Redis:
        """获取Redis客户端"""
        ...

    def setup_test_environment(self) -> None:
        """设置测试环境"""
        ...

    def cleanup_test_environment(self) -> None:
        """清理测试环境"""
        ...

    def reset_database(self, connection_string: str) -> None:
        """重置数据库"""
        ...


class TestContainerManager:
    """测试容器管理器

    负责管理测试容器的生命周期,包括:
    - 创建独立的测试容器(仅在非容器环境)
    - 管理容器网络隔离
    - 重置数据库状态
    - 清理容器资源

    在Docker容器内运行时,使用现有的测试容器.
    """

    def __init__(self, project_root: Path | None = None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.project_root = project_root or Path.cwd()
        self._docker_client = None
        self._mongo_client = None
        self._redis_client = None
        self._containers = {}
        self._is_in_container = self._detect_container_environment()

    def _detect_container_environment(self) -> bool:
        """检测是否在容器环境中运行"""
        return os.path.exists("/.dockerenv") or os.environ.get("DOCKER_CONTAINER") == "true"

    def get_mongo_client(self) -> pymongo.MongoClient:
        """获取MongoDB客户端"""
        if self._mongo_client is None:
            if self._is_in_container:
                # 在容器内使用服务名连接
                self._mongo_client = pymongo.MongoClient("mongodb://mongo:27017/")
            else:
                # 在容器外使用localhost连接
                self._mongo_client = pymongo.MongoClient("mongodb://localhost:27017/")
        return self._mongo_client

    def get_redis_client(self) -> redis.Redis:
        """获取Redis客户端"""
        if self._redis_client is None:
            if self._is_in_container:
                # 在容器内使用服务名连接
                self._redis_client = redis.Redis(host="redis", port=6379, db=0)
            else:
                # 在容器外使用localhost连接
                self._redis_client = redis.Redis(host="localhost", port=6379, db=0)
        return self._redis_client

    def setup_test_environment(self) -> None:
        """设置测试环境"""
        if self._is_in_container:
            self.logger.info("在容器环境中运行,使用现有服务")
            self._wait_for_services()
        else:
            self.logger.info("在本地环境中运行,启动测试容器")
            self._start_test_containers()

    def _wait_for_services(self) -> None:
        """等待服务就绪"""
        max_retries = 30
        for service in ["mongo", "redis"]:
            for i in range(max_retries):
                try:
                    if service == "mongo":
                        client = self.get_mongo_client()
                        client.admin.command("ping")
                    elif service == "redis":
                        client = self.get_redis_client()
                        client.ping()
                    self.logger.info(f"{service} 服务就绪")
                    break
                except Exception as e:
                    if i == max_retries - 1:
                        raise RuntimeError(f"等待 {service} 服务超时: {e}")
                    time.sleep(1)

    def _start_test_containers(self) -> None:
        """启动测试容器"""
        try:
            self._docker_client = docker.from_env()

            # 启动MongoDB容器
            mongo_container = self._docker_client.containers.run(
                "mongo:latest",
                detach=True,
                ports={"27017/tcp": 27017},
                name="test_mongo",
                remove=True,
            )
            self._containers["mongo"] = mongo_container

            # 启动Redis容器
            redis_container = self._docker_client.containers.run(
                "redis:latest",
                detach=True,
                ports={"6379/tcp": 6379},
                name="test_redis",
                remove=True,
            )
            self._containers["redis"] = redis_container

            # 等待容器启动
            time.sleep(5)
            self._wait_for_services()

        except DockerException as e:
            self.logger.error(f"启动测试容器失败: {e}")
            raise

    def cleanup_test_environment(self) -> None:
        """清理测试环境"""
        if not self._is_in_container:
            self._stop_test_containers()

        # 关闭客户端连接
        if self._mongo_client:
            self._mongo_client.close()
            self._mongo_client = None

        if self._redis_client:
            self._redis_client.close()
            self._redis_client = None

    def _stop_test_containers(self) -> None:
        """停止测试容器"""
        for name, container in self._containers.items():
            try:
                container.stop()
                self.logger.info(f"已停止 {name} 容器")
            except Exception as e:
                self.logger.warning(f"停止 {name} 容器失败: {e}")

        self._containers.clear()

    def reset_database(self, connection_string: str) -> None:
        """重置数据库"""
        try:
            client = self.get_mongo_client()
            # 删除所有测试数据库
            for db_name in client.list_database_names():
                if db_name.startswith("test_"):
                    client.drop_database(db_name)

            # 清理Redis
            redis_client = self.get_redis_client()
            redis_client.flushall()

            self.logger.info("数据库重置完成")
        except Exception as e:
            self.logger.error(f"数据库重置失败: {e}")
            raise


@dataclass
class ContainerContext:
    """容器上下文

    为单个测试提供隔离的数据库/缓存上下文。

    属性:
        test_name: 当前测试名称
        mongo_client: MongoDB 客户端
        redis_client: Redis 客户端
        database_name: 为该测试建议使用的数据库名（以 test_ 开头）
    """

    test_name: str
    mongo_client: pymongo.MongoClient
    redis_client: redis.Redis
    database_name: str


def _make_test_db_name(test_name: str) -> str:
    safe = ''.join(c if c.isalnum() or c in ('_', '-') else '_' for c in test_name)
    return f"test_{safe}"


class TestContainerManager(TestContainerManager):
    @contextmanager
    def create_isolated_container(self, test_name: str) -> Iterator[ContainerContext]:
        """创建隔离的测试容器上下文

        在容器环境中复用现有服务；在本地环境中启动临时容器。
        每个测试提供独立的建议数据库名，并在测试结束后清理 test_ 前缀数据库与缓存。
        """
        # 启动或等待服务
        self.setup_test_environment()

        # 生成建议的测试数据库名
        db_name = _make_test_db_name(test_name)

        ctx = ContainerContext(
            test_name=test_name,
            mongo_client=self.get_mongo_client(),
            redis_client=self.get_redis_client(),
            database_name=db_name,
        )
        try:
            # 可选：确保创建数据库（Mongo 需在写入时创建，此处不强制）
            yield ctx
        finally:
            # 清理数据库与缓存
            try:
                self.reset_database(connection_string="")
            finally:
                # 关闭/停止资源
                self.cleanup_test_environment()


# 全局实例
_container_manager_instance = None


def get_test_container_manager() -> TestContainerManager:
    """获取测试容器管理器实例"""
    global _container_manager_instance
    if _container_manager_instance is None:
        _container_manager_instance = TestContainerManager()
    return _container_manager_instance



