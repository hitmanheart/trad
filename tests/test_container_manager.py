"""Test container manager

Provides isolated test container management, ensuring complete isolation between tests.
When running within Docker containers, uses existing test containers instead of creating new ones.
"""

import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import docker
import pymongo
import redis
from docker.client import DockerClient
from docker.errors import DockerException
from docker.models.containers import Container
from pymongo import MongoClient
from redis import Redis

from zinfra.config.mongo_settings import mongo_uri_from_env
from zinfra.config.redis_settings import resolve_redis_db, resolve_redis_host, resolve_redis_port

TEST_CONTAINER_MANAGER_RUNTIME_EXCEPTIONS = (
    AttributeError,
    ConnectionError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


class IContainerManager(Protocol):
    """Container manager interface"""

    def get_mongo_client(self) -> Any:
        """Get MongoDB client"""
        ...

    def get_redis_client(self) -> Any:
        """Get Redis client"""
        ...

    def setup_test_environment(self) -> None:
        """Setup test environment"""
        ...

    def cleanup_test_environment(self) -> None:
        """Cleanup test environment"""
        ...

    def reset_database(self, connection_string: str) -> None:
        """Reset database"""
        ...


class BaseTestContainerManager:
    """Test container manager

    Responsible for managing the lifecycle of test containers, including:
    - Creating isolated test containers (only in non-container environments)
    - Managing container network isolation
    - Resetting database state
    - Cleaning up container resources

    When running within Docker containers, uses existing test containers.
    """

    def __init__(self, project_root: Path | None = None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.project_root = project_root or Path.cwd()
        self._docker_client: DockerClient | None = None
        self._mongo_client: MongoClient[Any] | None = None
        self._redis_client: Redis | None = None
        self._containers: dict[str, Container] = {}
        self._is_in_container = self._detect_container_environment()

    def _detect_container_environment(self) -> bool:
        """Detect if running in container environment"""
        return os.path.exists("/.dockerenv") or os.environ.get("DOCKER_CONTAINER") == "true"

    def get_mongo_client(self) -> Any:
        """Get MongoDB client"""
        if self._mongo_client is None:
            mongo_uri = mongo_uri_from_env()
            if mongo_uri:
                self._mongo_client = pymongo.MongoClient(mongo_uri)
            elif self._is_in_container:
                # Use service name to connect when in container
                self._mongo_client = pymongo.MongoClient("mongodb://mongo:27017/")
            else:
                # Use localhost to connect when outside container
                self._mongo_client = pymongo.MongoClient("mongodb://localhost:27017/")
        return self._mongo_client

    def get_redis_client(self) -> Any:
        """Get Redis client"""
        if self._redis_client is None:
            default_host = "redis" if self._is_in_container else "localhost"
            host = resolve_redis_host(default=default_host)
            port = resolve_redis_port(default=6379)
            db = resolve_redis_db(default=0)
            self._redis_client = redis.Redis(host=host, port=port, db=db)
        return self._redis_client

    def setup_test_environment(self) -> None:
        """Setup test environment"""
        if self._is_in_container:
            self.logger.info("Running in container environment, using existing services")
            self._wait_for_services()
        else:
            self.logger.info("Running in local environment, starting test containers")
            self._start_test_containers()

    def _wait_for_services(self) -> None:
        """Wait for services to be ready"""
        max_retries = 30
        for service in ("mongo", "redis"):
            for i in range(max_retries):
                try:
                    if service == "mongo":
                        client = self.get_mongo_client()
                        client.admin.command("ping")
                    elif service == "redis":
                        client = self.get_redis_client()
                        client.ping()
                    self.logger.info("%s service ready", service)
                    break
                except TEST_CONTAINER_MANAGER_RUNTIME_EXCEPTIONS as e:
                    if i == max_retries - 1:
                        raise RuntimeError(
                            f"Timeout waiting for {service} service: {e}"
                        ) from e
                    time.sleep(1)

    def _start_test_containers(self) -> None:
        """Start test containers"""
        try:
            self._docker_client = docker.from_env()

            assert self._docker_client is not None
            mongo_container = self._docker_client.containers.run(
                "mongo:latest",
                detach=True,
                ports={"27017/tcp": 27017},
                name="test_mongo",
                remove=True,
            )
            self._containers["mongo"] = mongo_container

            redis_container = self._docker_client.containers.run(
                "redis:latest",
                detach=True,
                ports={"6379/tcp": 6379},
                name="test_redis",
                remove=True,
            )
            self._containers["redis"] = redis_container

            # Wait for containers to start
            time.sleep(5)
            self._wait_for_services()

        except DockerException as e:
            self.logger.error("Failed to start test containers: %s", e)
            raise

    def cleanup_test_environment(self) -> None:
        """Cleanup test environment"""
        if not self._is_in_container:
            self._stop_test_containers()

        # Close client connections
        if self._mongo_client:
            self._mongo_client.close()
            self._mongo_client = None

        if self._redis_client:
            self._redis_client.close()
            self._redis_client = None

    def _stop_test_containers(self) -> None:
        """Stop test containers"""
        for name, container in self._containers.items():
            try:
                container.stop()
                self.logger.info("Stopped %s container", name)
            except TEST_CONTAINER_MANAGER_RUNTIME_EXCEPTIONS as e:
                self.logger.warning("Failed to stop %s container: %s", name, e)

        self._containers.clear()

    def reset_database(self, connection_string: str) -> None:
        """Reset database"""
        client = self.get_mongo_client()
        # Drop all test databases
        for db_name in client.list_database_names():
            if db_name.startswith("test_"):
                client.drop_database(db_name)

        # Clear Redis
        redis_client = self.get_redis_client()
        redis_client.flushall()

        self.logger.info("Database reset completed")


@dataclass
class ContainerContext:
    """Container context

    Provides isolated database/cache context for individual tests.

    Attributes:
        test_name: Current test name
        mongo_client: MongoDB client
        redis_client: Redis client
        database_name: Suggested database name for this test (starts with test_)
    """

    test_name: str
    mongo_client: Any
    redis_client: Any
    database_name: str


def _make_test_db_name(test_name: str) -> str:
    safe = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in test_name)
    return f"test_{safe}"


@contextmanager
def create_isolated_container(test_name: str) -> Iterator[ContainerContext]:
    """Create isolated test container context

    Reuses existing services in container environments; starts temporary containers in local environments.
    Each test provides an independent suggested database name, and cleans up test_ prefix databases and caches after test ends.
    """
    # Create container manager instance
    manager = BaseTestContainerManager()

    # Start or wait for services
    manager.setup_test_environment()

    # Generate suggested test database name
    db_name = _make_test_db_name(test_name)

    ctx = ContainerContext(
        test_name=test_name,
        mongo_client=manager.get_mongo_client(),
        redis_client=manager.get_redis_client(),
        database_name=db_name,
    )
    try:
        # Optional: Ensure database creation (Mongo needs to create on write, not forced here)
        yield ctx
    finally:
        # Clean up database and cache
        try:
            manager.reset_database(connection_string="")
        finally:
            # Close/stop resources
            manager.cleanup_test_environment()


# Global instance
_container_manager_instance: BaseTestContainerManager | None = None


def get_test_container_manager() -> BaseTestContainerManager:
    """Get test container manager instance"""
    global _container_manager_instance
    if _container_manager_instance is None:
        _container_manager_instance = BaseTestContainerManager()
    return _container_manager_instance
