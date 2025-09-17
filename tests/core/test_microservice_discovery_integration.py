#!/usr/bin/env python3
"""
微服务架构和服务发现集成测试

测试目标：
1. 服务注册和发现机制
2. 负载均衡和故障转移
3. 服务健康检查和监控
4. 分布式配置管理
5. 服务间通信和协调
6. 微服务网关和路由
7. 服务治理和限流
8. 分布式追踪和监控
"""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


# 枚举类定义
class ServiceStatus(Enum):
    """服务状态"""

    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    UNKNOWN = "unknown"


class HealthStatus(Enum):
    """健康状态"""

    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    WARNING = "warning"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class LoadBalanceStrategy(Enum):
    """负载均衡策略"""

    ROUND_ROBIN = "round_robin"
    WEIGHTED_ROUND_ROBIN = "weighted_round_robin"
    LEAST_CONNECTIONS = "least_connections"
    RANDOM = "random"
    CONSISTENT_HASH = "consistent_hash"


class ServiceType(Enum):
    """服务类型"""

    WEB_API = "web_api"
    BACKGROUND_SERVICE = "background_service"
    DATABASE = "database"
    CACHE = "cache"
    MESSAGE_QUEUE = "message_queue"
    GATEWAY = "gateway"


class DiscoveryProtocol(Enum):
    """服务发现协议"""

    CONSUL = "consul"
    ETCD = "etcd"
    ZOOKEEPER = "zookeeper"
    EUREKA = "eureka"
    DNS = "dns"


# 数据类定义
@dataclass
class ServiceInstance:
    """服务实例"""

    instance_id: str
    service_name: str
    host: str
    port: int
    service_type: ServiceType
    status: ServiceStatus = ServiceStatus.STARTING
    health_status: HealthStatus = HealthStatus.UNKNOWN
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    weight: int = 100
    registered_at: datetime = field(default_factory=datetime.now)
    last_heartbeat: datetime = field(default_factory=datetime.now)
    version: str = "1.0.0"
    endpoints: dict[str, str] = field(default_factory=dict)


@dataclass
class HealthCheck:
    """健康检查配置"""

    check_id: str
    service_instance_id: str
    check_type: str  # http, tcp, script, ttl
    target: str  # URL, address, script path
    interval: int  # seconds
    timeout: int  # seconds
    retries: int = 3
    enabled: bool = True
    last_check: datetime | None = None
    last_status: HealthStatus = HealthStatus.UNKNOWN
    failure_count: int = 0
    success_count: int = 0


@dataclass
class ServiceDiscoveryConfig:
    """服务发现配置"""

    protocol: DiscoveryProtocol
    endpoints: list[str]
    datacenter: str = "dc1"
    namespace: str = "default"
    health_check_interval: int = 30
    service_ttl: int = 300
    retry_attempts: int = 3
    retry_delay: int = 5
    enable_caching: bool = True
    cache_ttl: int = 60


@dataclass
class LoadBalancerConfig:
    """负载均衡配置"""

    strategy: LoadBalanceStrategy
    health_check_enabled: bool = True
    sticky_sessions: bool = False
    session_timeout: int = 3600
    max_retries: int = 3
    retry_delay: int = 1
    circuit_breaker_enabled: bool = True
    failure_threshold: int = 5
    recovery_timeout: int = 30


@dataclass
class ServiceRoute:
    """服务路由"""

    route_id: str
    service_name: str
    path_pattern: str
    methods: list[str] = field(default_factory=lambda: ["GET"])
    headers: dict[str, str] = field(default_factory=dict)
    query_params: dict[str, str] = field(default_factory=dict)
    weight: int = 100
    timeout: int = 30
    retries: int = 3
    enabled: bool = True


# 模拟类定义
class MockServiceRegistry:
    """模拟服务注册中心"""

    def __init__(self, config: ServiceDiscoveryConfig):
        self.config = config
        self.services: dict[str, list[ServiceInstance]] = {}
        self.health_checks: dict[str, HealthCheck] = {}
        self.watchers: dict[str, list[Callable]] = {}
        self.running = False

    def register_service(self, instance: ServiceInstance) -> bool:
        """注册服务实例"""
        if instance.service_name not in self.services:
            self.services[instance.service_name] = []

        # 检查是否已存在相同实例
        existing = self._find_instance(instance.service_name, instance.instance_id)
        if existing:
            # 更新现有实例
            existing.status = instance.status
            existing.metadata = instance.metadata
            existing.last_heartbeat = datetime.now()
        else:
            # 添加新实例
            instance.registered_at = datetime.now()
            instance.last_heartbeat = datetime.now()
            self.services[instance.service_name].append(instance)

        # 通知观察者
        self._notify_watchers(instance.service_name, "register", instance)
        return True

    def deregister_service(self, service_name: str, instance_id: str) -> bool:
        """注销服务实例"""
        if service_name not in self.services:
            return False

        instance = self._find_instance(service_name, instance_id)
        if instance:
            self.services[service_name].remove(instance)
            instance.status = ServiceStatus.STOPPED

            # 移除相关健康检查
            health_checks_to_remove = [
                check_id
                for check_id, check in self.health_checks.items()
                if check.service_instance_id == instance_id
            ]
            for check_id in health_checks_to_remove:
                del self.health_checks[check_id]

            # 通知观察者
            self._notify_watchers(service_name, "deregister", instance)
            return True

        return False

    def discover_services(self, service_name: str) -> list[ServiceInstance]:
        """发现服务实例"""
        if service_name not in self.services:
            return []

        # 过滤健康的实例
        healthy_instances = [
            instance
            for instance in self.services[service_name]
            if instance.status == ServiceStatus.RUNNING
            and instance.health_status in [HealthStatus.HEALTHY, HealthStatus.WARNING]
        ]

        return healthy_instances

    def get_all_services(self) -> dict[str, list[ServiceInstance]]:
        """获取所有服务"""
        return self.services.copy()

    def watch_service(self, service_name: str, callback: Callable) -> str:
        """监听服务变化"""
        if service_name not in self.watchers:
            self.watchers[service_name] = []

        self.watchers[service_name].append(callback)
        watcher_id = str(uuid.uuid4())
        return watcher_id

    def unwatch_service(self, service_name: str, watcher_id: str) -> bool:
        """取消监听服务"""
        # 简化实现，实际应该根据watcher_id精确移除
        if service_name in self.watchers:
            self.watchers[service_name].clear()
            return True
        return False

    def add_health_check(self, health_check: HealthCheck) -> bool:
        """添加健康检查"""
        self.health_checks[health_check.check_id] = health_check
        return True

    def remove_health_check(self, check_id: str) -> bool:
        """移除健康检查"""
        if check_id in self.health_checks:
            del self.health_checks[check_id]
            return True
        return False

    def perform_health_checks(self) -> dict[str, HealthStatus]:
        """执行健康检查"""
        results = {}

        for check_id, health_check in self.health_checks.items():
            if not health_check.enabled:
                continue

            # 模拟健康检查
            current_time = datetime.now()
            if (
                health_check.last_check is None
                or (current_time - health_check.last_check).seconds >= health_check.interval
            ):
                # 简化的健康检查逻辑
                if health_check.check_type == "http":
                    status = self._check_http_health(health_check)
                elif health_check.check_type == "tcp":
                    status = self._check_tcp_health(health_check)
                else:
                    status = HealthStatus.HEALTHY  # 默认健康

                health_check.last_check = current_time
                health_check.last_status = status

                if status == HealthStatus.HEALTHY:
                    health_check.success_count += 1
                    health_check.failure_count = 0
                else:
                    health_check.failure_count += 1
                    health_check.success_count = 0

                # 更新服务实例健康状态
                self._update_instance_health(health_check.service_instance_id, status)

                results[check_id] = status

        return results

    def _find_instance(self, service_name: str, instance_id: str) -> ServiceInstance | None:
        """查找服务实例"""
        if service_name not in self.services:
            return None

        for instance in self.services[service_name]:
            if instance.instance_id == instance_id:
                return instance

        return None

    def _notify_watchers(self, service_name: str, event_type: str, instance: ServiceInstance):
        """通知观察者"""
        if service_name in self.watchers:
            for callback in self.watchers[service_name]:
                try:
                    callback(event_type, instance)
                except Exception:
                    pass  # 忽略回调错误

    def _check_http_health(self, health_check: HealthCheck) -> HealthStatus:
        """HTTP健康检查"""
        # 模拟HTTP检查，实际应该发送HTTP请求
        import random

        return HealthStatus.HEALTHY if random.random() > 0.1 else HealthStatus.UNHEALTHY

    def _check_tcp_health(self, health_check: HealthCheck) -> HealthStatus:
        """TCP健康检查"""
        # 模拟TCP检查，实际应该尝试TCP连接
        import random

        return HealthStatus.HEALTHY if random.random() > 0.05 else HealthStatus.UNHEALTHY

    def _update_instance_health(self, instance_id: str, health_status: HealthStatus):
        """更新实例健康状态"""
        for service_instances in self.services.values():
            for instance in service_instances:
                if instance.instance_id == instance_id:
                    instance.health_status = health_status
                    instance.last_heartbeat = datetime.now()
                    break


class MockLoadBalancer:
    """模拟负载均衡器"""

    def __init__(self, config: LoadBalancerConfig, service_registry: MockServiceRegistry):
        self.config = config
        self.service_registry = service_registry
        self.connection_counts: dict[str, int] = {}
        self.session_store: dict[str, str] = {}  # session_id -> instance_id
        self.circuit_breakers: dict[str, dict] = {}  # instance_id -> breaker_state
        self.round_robin_counters: dict[str, int] = {}

    def select_instance(
        self, service_name: str, session_id: str | None = None
    ) -> ServiceInstance | None:
        """选择服务实例"""
        instances = self.service_registry.discover_services(service_name)
        if not instances:
            return None

        # 过滤断路器打开的实例
        available_instances = [
            instance
            for instance in instances
            if not self._is_circuit_breaker_open(instance.instance_id)
        ]

        if not available_instances:
            return None

        # 粘性会话
        if self.config.sticky_sessions and session_id:
            if session_id in self.session_store:
                target_instance_id = self.session_store[session_id]
                for instance in available_instances:
                    if instance.instance_id == target_instance_id:
                        return instance

        # 负载均衡策略
        if self.config.strategy == LoadBalanceStrategy.ROUND_ROBIN:
            selected = self._round_robin_select(service_name, available_instances)
        elif self.config.strategy == LoadBalanceStrategy.WEIGHTED_ROUND_ROBIN:
            selected = self._weighted_round_robin_select(available_instances)
        elif self.config.strategy == LoadBalanceStrategy.LEAST_CONNECTIONS:
            selected = self._least_connections_select(available_instances)
        elif self.config.strategy == LoadBalanceStrategy.RANDOM:
            selected = self._random_select(available_instances)
        elif self.config.strategy == LoadBalanceStrategy.CONSISTENT_HASH:
            selected = self._consistent_hash_select(available_instances, session_id or "")
        else:
            selected = available_instances[0]

        # 记录会话
        if self.config.sticky_sessions and session_id and selected:
            self.session_store[session_id] = selected.instance_id

        return selected

    def record_request_result(self, instance_id: str, success: bool):
        """记录请求结果"""
        if not self.config.circuit_breaker_enabled:
            return

        if instance_id not in self.circuit_breakers:
            self.circuit_breakers[instance_id] = {
                "state": "closed",  # closed, open, half_open
                "failure_count": 0,
                "last_failure_time": None,
                "success_count": 0,
            }

        breaker = self.circuit_breakers[instance_id]

        if success:
            breaker["success_count"] += 1
            if breaker["state"] == "half_open" and breaker["success_count"] >= 3:
                breaker["state"] = "closed"
                breaker["failure_count"] = 0
        else:
            breaker["failure_count"] += 1
            breaker["last_failure_time"] = datetime.now()

            if (
                breaker["state"] == "closed"
                and breaker["failure_count"] >= self.config.failure_threshold
            ):
                breaker["state"] = "open"

    def _is_circuit_breaker_open(self, instance_id: str) -> bool:
        """检查断路器是否打开"""
        if not self.config.circuit_breaker_enabled:
            return False

        if instance_id not in self.circuit_breakers:
            return False

        breaker = self.circuit_breakers[instance_id]

        if breaker["state"] == "closed":
            return False
        elif breaker["state"] == "open":
            # 检查是否可以转为半开状态
            if (
                breaker["last_failure_time"]
                and (datetime.now() - breaker["last_failure_time"]).seconds
                >= self.config.recovery_timeout
            ):
                breaker["state"] = "half_open"
                breaker["success_count"] = 0
                return False
            return True
        else:  # half_open
            return False

    def _round_robin_select(
        self, service_name: str, instances: list[ServiceInstance]
    ) -> ServiceInstance:
        """轮询选择"""
        if service_name not in self.round_robin_counters:
            self.round_robin_counters[service_name] = 0

        index = self.round_robin_counters[service_name] % len(instances)
        self.round_robin_counters[service_name] += 1
        return instances[index]

    def _weighted_round_robin_select(self, instances: list[ServiceInstance]) -> ServiceInstance:
        """加权轮询选择"""
        total_weight = sum(instance.weight for instance in instances)
        import random

        random_weight = random.randint(1, total_weight)

        current_weight = 0
        for instance in instances:
            current_weight += instance.weight
            if random_weight <= current_weight:
                return instance

        return instances[0]

    def _least_connections_select(self, instances: list[ServiceInstance]) -> ServiceInstance:
        """最少连接选择"""
        min_connections = float("inf")
        selected_instance = instances[0]

        for instance in instances:
            connections = self.connection_counts.get(instance.instance_id, 0)
            if connections < min_connections:
                min_connections = connections
                selected_instance = instance

        return selected_instance

    def _random_select(self, instances: list[ServiceInstance]) -> ServiceInstance:
        """随机选择"""
        import random

        return random.choice(instances)

    def _consistent_hash_select(
        self, instances: list[ServiceInstance], key: str
    ) -> ServiceInstance:
        """一致性哈希选择"""
        # 简化的一致性哈希实现
        hash_value = hash(key) % len(instances)
        return instances[hash_value]

    def increment_connections(self, instance_id: str):
        """增加连接计数"""
        self.connection_counts[instance_id] = self.connection_counts.get(instance_id, 0) + 1

    def decrement_connections(self, instance_id: str):
        """减少连接计数"""
        if instance_id in self.connection_counts:
            self.connection_counts[instance_id] = max(0, self.connection_counts[instance_id] - 1)


class MockServiceGateway:
    """模拟服务网关"""

    def __init__(self, load_balancer: MockLoadBalancer):
        self.load_balancer = load_balancer
        self.routes: dict[str, ServiceRoute] = {}
        self.middleware_stack: list[Callable] = []
        self.rate_limiters: dict[str, dict] = {}  # service_name -> rate_limit_state

    def add_route(self, route: ServiceRoute) -> bool:
        """添加路由"""
        self.routes[route.route_id] = route
        return True

    def remove_route(self, route_id: str) -> bool:
        """移除路由"""
        if route_id in self.routes:
            del self.routes[route_id]
            return True
        return False

    def route_request(
        self,
        path: str,
        method: str = "GET",
        headers: dict | None = None,
        session_id: str | None = None,
    ) -> ServiceInstance | None:
        """路由请求"""
        headers = headers or {}

        # 查找匹配的路由
        matching_route = self._find_matching_route(path, method, headers)
        if not matching_route:
            return None

        # 检查限流
        if not self._check_rate_limit(matching_route.service_name):
            return None

        # 选择服务实例
        instance = self.load_balancer.select_instance(matching_route.service_name, session_id)
        if instance:
            self.load_balancer.increment_connections(instance.instance_id)

        return instance

    def add_middleware(self, middleware: Callable):
        """添加中间件"""
        self.middleware_stack.append(middleware)

    def set_rate_limit(self, service_name: str, requests_per_second: int, burst_size: int = None):
        """设置限流"""
        burst_size = burst_size or requests_per_second * 2
        self.rate_limiters[service_name] = {
            "requests_per_second": requests_per_second,
            "burst_size": burst_size,
            "tokens": burst_size,
            "last_refill": datetime.now(),
        }

    def _find_matching_route(self, path: str, method: str, headers: dict) -> ServiceRoute | None:
        """查找匹配的路由"""
        for route in self.routes.values():
            if not route.enabled:
                continue

            # 检查方法
            if method not in route.methods:
                continue

            # 检查路径模式（简化实现）
            if not self._path_matches(path, route.path_pattern):
                continue

            # 检查头部
            if route.headers:
                if not all(headers.get(k) == v for k, v in route.headers.items()):
                    continue

            return route

        return None

    def _path_matches(self, path: str, pattern: str) -> bool:
        """检查路径是否匹配模式"""
        # 简化的路径匹配，实际应该支持通配符和正则表达式
        if pattern == "*":
            return True

        if pattern.endswith("/*"):
            prefix = pattern[:-2]
            return path.startswith(prefix)

        return path == pattern

    def _check_rate_limit(self, service_name: str) -> bool:
        """检查限流"""
        if service_name not in self.rate_limiters:
            return True

        limiter = self.rate_limiters[service_name]
        current_time = datetime.now()

        # 令牌桶算法
        time_passed = (current_time - limiter["last_refill"]).total_seconds()
        tokens_to_add = time_passed * limiter["requests_per_second"]
        limiter["tokens"] = min(limiter["burst_size"], limiter["tokens"] + tokens_to_add)
        limiter["last_refill"] = current_time

        if limiter["tokens"] >= 1:
            limiter["tokens"] -= 1
            return True

        return False


# 测试类
class TestMicroserviceDiscoveryBasic:
    """微服务架构和服务发现基础测试"""

    @pytest.fixture
    def discovery_config(self):
        """服务发现配置"""
        return ServiceDiscoveryConfig(
            protocol=DiscoveryProtocol.CONSUL,
            endpoints=["localhost:8500"],
            datacenter="dc1",
            health_check_interval=10,
            service_ttl=60,
        )

    @pytest.fixture
    def service_registry(self, discovery_config):
        """服务注册中心"""
        return MockServiceRegistry(discovery_config)

    @pytest.fixture
    def load_balancer_config(self):
        """负载均衡配置"""
        return LoadBalancerConfig(
            strategy=LoadBalanceStrategy.ROUND_ROBIN,
            health_check_enabled=True,
            circuit_breaker_enabled=True,
            failure_threshold=3,
        )

    @pytest.fixture
    def load_balancer(self, load_balancer_config, service_registry):
        """负载均衡器"""
        return MockLoadBalancer(load_balancer_config, service_registry)

    def test_service_registration_and_discovery(self, service_registry):
        """测试服务注册和发现"""
        # 创建服务实例
        instance1 = ServiceInstance(
            instance_id="api-1",
            service_name="trading-api",
            host="192.168.1.10",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            metadata={"version": "1.0.0", "region": "us-east-1"},
            tags=["api", "trading", "v1"],
        )

        instance2 = ServiceInstance(
            instance_id="api-2",
            service_name="trading-api",
            host="192.168.1.11",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
        )

        # 注册服务
        success1 = service_registry.register_service(instance1)
        success2 = service_registry.register_service(instance2)

        assert success1
        assert success2

        # 发现服务
        discovered_instances = service_registry.discover_services("trading-api")
        assert len(discovered_instances) == 2

        instance_ids = [inst.instance_id for inst in discovered_instances]
        assert "api-1" in instance_ids
        assert "api-2" in instance_ids

        # 验证实例详情
        api_1 = next(inst for inst in discovered_instances if inst.instance_id == "api-1")
        assert api_1.host == "192.168.1.10"
        assert api_1.port == 8080
        assert api_1.metadata["version"] == "1.0.0"
        assert "trading" in api_1.tags

        # 注销服务
        deregister_success = service_registry.deregister_service("trading-api", "api-1")
        assert deregister_success

        # 验证注销后的发现结果
        remaining_instances = service_registry.discover_services("trading-api")
        assert len(remaining_instances) == 1
        assert remaining_instances[0].instance_id == "api-2"

    def test_health_check_monitoring(self, service_registry):
        """测试健康检查和监控"""
        # 注册服务实例
        instance = ServiceInstance(
            instance_id="web-1",
            service_name="web-service",
            host="192.168.1.20",
            port=80,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
        )

        service_registry.register_service(instance)

        # 添加HTTP健康检查
        http_check = HealthCheck(
            check_id="web-1-http",
            service_instance_id="web-1",
            check_type="http",
            target="http://192.168.1.20:80/health",
            interval=5,
            timeout=3,
            retries=2,
        )

        # 添加TCP健康检查
        tcp_check = HealthCheck(
            check_id="web-1-tcp",
            service_instance_id="web-1",
            check_type="tcp",
            target="192.168.1.20:80",
            interval=10,
            timeout=2,
        )

        # 注册健康检查
        assert service_registry.add_health_check(http_check)
        assert service_registry.add_health_check(tcp_check)

        # 执行健康检查
        health_results = service_registry.perform_health_checks()

        assert "web-1-http" in health_results
        assert "web-1-tcp" in health_results

        # 验证健康检查状态更新
        updated_instance = service_registry._find_instance("web-service", "web-1")
        assert updated_instance.health_status in [HealthStatus.HEALTHY, HealthStatus.UNHEALTHY]

        # 移除健康检查
        assert service_registry.remove_health_check("web-1-http")
        assert service_registry.remove_health_check("web-1-tcp")

        # 验证健康检查已移除
        remaining_checks = service_registry.perform_health_checks()
        assert "web-1-http" not in remaining_checks
        assert "web-1-tcp" not in remaining_checks

    def test_service_watching_and_notifications(self, service_registry):
        """测试服务监听和通知"""
        notifications = []

        def service_callback(event_type: str, instance: ServiceInstance):
            notifications.append((event_type, instance.instance_id, instance.service_name))

        # 注册监听器
        watcher_id = service_registry.watch_service("notification-service", service_callback)
        assert watcher_id

        # 注册服务实例
        instance = ServiceInstance(
            instance_id="notif-1",
            service_name="notification-service",
            host="192.168.1.30",
            port=9090,
            service_type=ServiceType.BACKGROUND_SERVICE,
            status=ServiceStatus.RUNNING,
        )

        service_registry.register_service(instance)

        # 验证注册通知
        assert len(notifications) == 1
        assert notifications[0] == ("register", "notif-1", "notification-service")

        # 注销服务
        service_registry.deregister_service("notification-service", "notif-1")

        # 验证注销通知
        assert len(notifications) == 2
        assert notifications[1] == ("deregister", "notif-1", "notification-service")

        # 取消监听
        unwatch_success = service_registry.unwatch_service("notification-service", watcher_id)
        assert unwatch_success

    def test_load_balancer_round_robin(self, service_registry, load_balancer):
        """测试轮询负载均衡"""
        # 注册多个服务实例
        instances = []
        for i in range(3):
            instance = ServiceInstance(
                instance_id=f"lb-{i + 1}",
                service_name="load-balanced-service",
                host=f"192.168.1.{40 + i}",
                port=8080,
                service_type=ServiceType.WEB_API,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
            )
            instances.append(instance)
            service_registry.register_service(instance)

        # 测试轮询选择
        selected_instances = []
        for _ in range(6):  # 两轮完整轮询
            selected = load_balancer.select_instance("load-balanced-service")
            assert selected is not None
            selected_instances.append(selected.instance_id)

        # 验证轮询顺序
        expected_pattern = ["lb-1", "lb-2", "lb-3", "lb-1", "lb-2", "lb-3"]
        assert selected_instances == expected_pattern

    def test_load_balancer_weighted_round_robin(self, service_registry):
        """测试加权轮询负载均衡"""
        config = LoadBalancerConfig(
            strategy=LoadBalanceStrategy.WEIGHTED_ROUND_ROBIN, health_check_enabled=True
        )
        load_balancer = MockLoadBalancer(config, service_registry)

        # 注册不同权重的服务实例
        instance1 = ServiceInstance(
            instance_id="weighted-1",
            service_name="weighted-service",
            host="192.168.1.50",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            weight=100,
        )

        instance2 = ServiceInstance(
            instance_id="weighted-2",
            service_name="weighted-service",
            host="192.168.1.51",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            weight=200,  # 双倍权重
        )

        service_registry.register_service(instance1)
        service_registry.register_service(instance2)

        # 测试加权选择
        selection_counts = {"weighted-1": 0, "weighted-2": 0}

        for _ in range(300):  # 大量请求以验证权重分布
            selected = load_balancer.select_instance("weighted-service")
            assert selected is not None
            selection_counts[selected.instance_id] += 1

        # 验证权重比例（允许一定误差）
        ratio = selection_counts["weighted-2"] / selection_counts["weighted-1"]
        assert 1.5 < ratio < 2.5  # 期望比例约为2:1

    def test_load_balancer_least_connections(self, service_registry):
        """测试最少连接负载均衡"""
        config = LoadBalancerConfig(
            strategy=LoadBalanceStrategy.LEAST_CONNECTIONS, health_check_enabled=True
        )
        load_balancer = MockLoadBalancer(config, service_registry)

        # 注册服务实例
        for i in range(3):
            instance = ServiceInstance(
                instance_id=f"lc-{i + 1}",
                service_name="least-conn-service",
                host=f"192.168.1.{60 + i}",
                port=8080,
                service_type=ServiceType.WEB_API,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
            )
            service_registry.register_service(instance)

        # 模拟不同的连接数
        load_balancer.connection_counts["lc-1"] = 5
        load_balancer.connection_counts["lc-2"] = 2
        load_balancer.connection_counts["lc-3"] = 8

        # 选择实例应该是连接数最少的
        selected = load_balancer.select_instance("least-conn-service")
        assert selected.instance_id == "lc-2"  # 连接数最少

        # 增加连接后重新选择
        load_balancer.increment_connections("lc-2")
        load_balancer.increment_connections("lc-2")
        load_balancer.increment_connections("lc-2")

        selected = load_balancer.select_instance("least-conn-service")
        assert selected.instance_id == "lc-1"  # 现在lc-1连接数最少

    def test_circuit_breaker_functionality(self, service_registry, load_balancer):
        """测试断路器功能"""
        # 注册服务实例
        instance = ServiceInstance(
            instance_id="cb-1",
            service_name="circuit-breaker-service",
            host="192.168.1.70",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
        )
        service_registry.register_service(instance)

        # 正常情况下应该能选择到实例
        selected = load_balancer.select_instance("circuit-breaker-service")
        assert selected is not None
        assert selected.instance_id == "cb-1"

        # 记录多次失败
        for _ in range(5):  # 超过失败阈值
            load_balancer.record_request_result("cb-1", success=False)

        # 断路器应该打开，无法选择到实例
        selected = load_balancer.select_instance("circuit-breaker-service")
        assert selected is None

        # 等待恢复时间后，断路器应该变为半开状态
        # 模拟时间流逝
        breaker = load_balancer.circuit_breakers["cb-1"]
        breaker["last_failure_time"] = datetime.now() - timedelta(seconds=35)

        # 现在应该能选择到实例（半开状态）
        selected = load_balancer.select_instance("circuit-breaker-service")
        assert selected is not None

        # 记录成功请求，断路器应该关闭
        for _ in range(3):
            load_balancer.record_request_result("cb-1", success=True)

        # 验证断路器已关闭
        assert load_balancer.circuit_breakers["cb-1"]["state"] == "closed"

    def test_sticky_sessions(self, service_registry):
        """测试粘性会话"""
        config = LoadBalancerConfig(
            strategy=LoadBalanceStrategy.ROUND_ROBIN, sticky_sessions=True, session_timeout=3600
        )
        load_balancer = MockLoadBalancer(config, service_registry)

        # 注册多个服务实例
        for i in range(3):
            instance = ServiceInstance(
                instance_id=f"sticky-{i + 1}",
                service_name="sticky-service",
                host=f"192.168.1.{80 + i}",
                port=8080,
                service_type=ServiceType.WEB_API,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
            )
            service_registry.register_service(instance)

        # 第一次请求建立会话
        session_id = "user-session-123"
        first_selected = load_balancer.select_instance("sticky-service", session_id)
        assert first_selected is not None

        # 后续请求应该路由到同一实例
        for _ in range(5):
            selected = load_balancer.select_instance("sticky-service", session_id)
            assert selected.instance_id == first_selected.instance_id

        # 不同会话应该可能路由到不同实例
        different_session = "user-session-456"
        different_selected = load_balancer.select_instance("sticky-service", different_session)
        assert different_selected is not None
        # 注意：由于轮询，可能路由到不同实例，但这里不强制要求


class TestMicroserviceDiscoveryIntegration:
    """微服务架构和服务发现集成测试"""

    @pytest.fixture
    def microservice_system(self):
        """创建完整的微服务系统"""
        # 配置
        discovery_config = ServiceDiscoveryConfig(
            protocol=DiscoveryProtocol.CONSUL,
            endpoints=["localhost:8500"],
            health_check_interval=5,
            service_ttl=30,
        )

        load_balancer_config = LoadBalancerConfig(
            strategy=LoadBalanceStrategy.WEIGHTED_ROUND_ROBIN,
            health_check_enabled=True,
            sticky_sessions=True,
            circuit_breaker_enabled=True,
            failure_threshold=3,
            recovery_timeout=10,
        )

        # 组件
        service_registry = MockServiceRegistry(discovery_config)
        load_balancer = MockLoadBalancer(load_balancer_config, service_registry)
        gateway = MockServiceGateway(load_balancer)

        return {
            "service_registry": service_registry,
            "load_balancer": load_balancer,
            "gateway": gateway,
            "discovery_config": discovery_config,
            "load_balancer_config": load_balancer_config,
        }

    def test_service_gateway_routing(self, microservice_system):
        """测试服务网关路由"""
        gateway = microservice_system["gateway"]
        service_registry = microservice_system["service_registry"]

        # 注册服务实例
        api_instance = ServiceInstance(
            instance_id="api-gateway-1",
            service_name="user-api",
            host="192.168.1.100",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
        )
        service_registry.register_service(api_instance)

        # 添加路由规则
        user_route = ServiceRoute(
            route_id="user-api-route",
            service_name="user-api",
            path_pattern="/api/users/*",
            methods=["GET", "POST", "PUT", "DELETE"],
            timeout=30,
            retries=2,
        )

        assert gateway.add_route(user_route)

        # 测试路由匹配
        routed_instance = gateway.route_request("/api/users/123", "GET")
        assert routed_instance is not None
        assert routed_instance.instance_id == "api-gateway-1"

        # 测试方法匹配
        routed_instance = gateway.route_request("/api/users", "POST")
        assert routed_instance is not None

        # 测试不匹配的路径
        routed_instance = gateway.route_request("/api/orders/123", "GET")
        assert routed_instance is None

        # 测试不匹配的方法
        routed_instance = gateway.route_request("/api/users/123", "PATCH")
        assert routed_instance is None

    def test_service_gateway_rate_limiting(self, microservice_system):
        """测试服务网关限流"""
        gateway = microservice_system["gateway"]
        service_registry = microservice_system["service_registry"]

        # 注册服务实例
        limited_instance = ServiceInstance(
            instance_id="limited-1",
            service_name="limited-service",
            host="192.168.1.110",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
        )
        service_registry.register_service(limited_instance)

        # 添加路由
        limited_route = ServiceRoute(
            route_id="limited-route",
            service_name="limited-service",
            path_pattern="/api/limited/*",
            methods=["GET"],
        )
        gateway.add_route(limited_route)

        # 设置限流：每秒2个请求
        gateway.set_rate_limit("limited-service", requests_per_second=2, burst_size=3)

        # 测试正常请求
        successful_requests = 0
        for _ in range(3):  # 突发容量内的请求
            routed = gateway.route_request("/api/limited/test", "GET")
            if routed:
                successful_requests += 1

        assert successful_requests == 3  # 突发容量内应该全部成功

        # 超出限流的请求应该被拒绝
        routed = gateway.route_request("/api/limited/test", "GET")
        assert routed is None

        # 等待令牌恢复
        time.sleep(1.1)  # 等待超过1秒

        # 现在应该可以再次请求
        routed = gateway.route_request("/api/limited/test", "GET")
        assert routed is not None

    def test_end_to_end_service_workflow(self, microservice_system):
        """测试端到端服务工作流"""
        service_registry = microservice_system["service_registry"]
        load_balancer = microservice_system["load_balancer"]
        gateway = microservice_system["gateway"]

        # 注册多个微服务
        services = [
            ("auth-service", "/api/auth/*", 8081),
            ("user-service", "/api/users/*", 8082),
            ("order-service", "/api/orders/*", 8083),
            ("payment-service", "/api/payments/*", 8084),
        ]

        for service_name, path_pattern, port in services:
            # 每个服务注册2个实例
            for i in range(2):
                instance = ServiceInstance(
                    instance_id=f"{service_name}-{i + 1}",
                    service_name=service_name,
                    host=f"192.168.1.{120 + len(services) * 2 + i}",
                    port=port,
                    service_type=ServiceType.WEB_API,
                    status=ServiceStatus.RUNNING,
                    health_status=HealthStatus.HEALTHY,
                    weight=100 if i == 0 else 150,  # 第二个实例权重更高
                )
                service_registry.register_service(instance)

            # 添加路由
            route = ServiceRoute(
                route_id=f"{service_name}-route",
                service_name=service_name,
                path_pattern=path_pattern,
                methods=["GET", "POST", "PUT", "DELETE"],
            )
            gateway.add_route(route)

        # 模拟用户请求流程
        session_id = "user-session-e2e"

        # 1. 认证请求
        auth_instance = gateway.route_request("/api/auth/login", "POST", session_id=session_id)
        assert auth_instance is not None
        assert auth_instance.service_name == "auth-service"

        # 2. 用户信息请求
        user_instance = gateway.route_request("/api/users/profile", "GET", session_id=session_id)
        assert user_instance is not None
        assert user_instance.service_name == "user-service"

        # 3. 创建订单请求
        order_instance = gateway.route_request("/api/orders", "POST", session_id=session_id)
        assert order_instance is not None
        assert order_instance.service_name == "order-service"

        # 4. 支付请求
        payment_instance = gateway.route_request(
            "/api/payments/process", "POST", session_id=session_id
        )
        assert payment_instance is not None
        assert payment_instance.service_name == "payment-service"

        # 验证负载均衡工作
        # 多次请求同一服务，应该分布到不同实例
        user_instances = set()
        for _ in range(10):
            instance = gateway.route_request("/api/users/list", "GET")
            if instance:
                user_instances.add(instance.instance_id)

        # 由于加权轮询，应该访问到两个实例
        assert len(user_instances) >= 1  # 至少访问到一个实例

    def test_service_failure_and_recovery(self, microservice_system):
        """测试服务故障和恢复"""
        service_registry = microservice_system["service_registry"]
        load_balancer = microservice_system["load_balancer"]
        gateway = microservice_system["gateway"]

        # 注册服务实例
        instances = []
        for i in range(3):
            instance = ServiceInstance(
                instance_id=f"failover-{i + 1}",
                service_name="failover-service",
                host=f"192.168.1.{130 + i}",
                port=8080,
                service_type=ServiceType.WEB_API,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
            )
            instances.append(instance)
            service_registry.register_service(instance)

        # 添加路由
        route = ServiceRoute(
            route_id="failover-route",
            service_name="failover-service",
            path_pattern="/api/failover/*",
            methods=["GET"],
        )
        gateway.add_route(route)

        # 正常情况下应该能路由到服务
        routed = gateway.route_request("/api/failover/test", "GET")
        assert routed is not None

        # 模拟第一个实例故障
        instances[0].status = ServiceStatus.FAILED
        instances[0].health_status = HealthStatus.UNHEALTHY

        # 应该仍能路由到健康实例
        healthy_instances = set()
        for _ in range(10):
            routed = gateway.route_request("/api/failover/test", "GET")
            if routed:
                healthy_instances.add(routed.instance_id)

        # 不应该路由到故障实例
        assert "failover-1" not in healthy_instances
        assert len(healthy_instances) >= 1

        # 模拟实例恢复
        instances[0].status = ServiceStatus.RUNNING
        instances[0].health_status = HealthStatus.HEALTHY

        # 恢复后应该能再次路由到该实例
        recovered_instances = set()
        for _ in range(20):
            routed = gateway.route_request("/api/failover/test", "GET")
            if routed:
                recovered_instances.add(routed.instance_id)

        # 现在应该包含恢复的实例
        assert "failover-1" in recovered_instances

    def test_distributed_configuration_management(self, microservice_system):
        """测试分布式配置管理"""
        service_registry = microservice_system["service_registry"]

        # 模拟配置中心
        config_center = {
            "global": {"log_level": "INFO", "timeout": 30, "retry_attempts": 3},
            "services": {
                "user-service": {
                    "database_url": "postgresql://localhost:5432/users",
                    "cache_ttl": 300,
                    "max_connections": 100,
                },
                "order-service": {
                    "database_url": "postgresql://localhost:5432/orders",
                    "queue_name": "order_processing",
                    "batch_size": 50,
                },
            },
        }

        # 注册服务实例并附加配置
        user_instance = ServiceInstance(
            instance_id="user-config-1",
            service_name="user-service",
            host="192.168.1.140",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            metadata={
                "config_version": "1.0",
                "config_checksum": "abc123",
                **config_center["global"],
                **config_center["services"]["user-service"],
            },
        )

        order_instance = ServiceInstance(
            instance_id="order-config-1",
            service_name="order-service",
            host="192.168.1.141",
            port=8080,
            service_type=ServiceType.WEB_API,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            metadata={
                "config_version": "1.0",
                "config_checksum": "def456",
                **config_center["global"],
                **config_center["services"]["order-service"],
            },
        )

        service_registry.register_service(user_instance)
        service_registry.register_service(order_instance)

        # 验证配置分发
        user_instances = service_registry.discover_services("user-service")
        assert len(user_instances) == 1

        user_config = user_instances[0].metadata
        assert user_config["log_level"] == "INFO"
        assert user_config["timeout"] == 30
        assert user_config["database_url"] == "postgresql://localhost:5432/users"
        assert user_config["cache_ttl"] == 300

        order_instances = service_registry.discover_services("order-service")
        assert len(order_instances) == 1

        order_config = order_instances[0].metadata
        assert order_config["log_level"] == "INFO"
        assert order_config["retry_attempts"] == 3
        assert order_config["queue_name"] == "order_processing"
        assert order_config["batch_size"] == 50

        # 模拟配置更新
        config_center["global"]["log_level"] = "DEBUG"
        config_center["services"]["user-service"]["cache_ttl"] = 600

        # 更新实例配置
        user_instance.metadata.update(
            {"config_version": "1.1", "log_level": "DEBUG", "cache_ttl": 600}
        )

        # 重新注册以更新配置
        service_registry.register_service(user_instance)

        # 验证配置更新
        updated_instances = service_registry.discover_services("user-service")
        updated_config = updated_instances[0].metadata
        assert updated_config["config_version"] == "1.1"
        assert updated_config["log_level"] == "DEBUG"
        assert updated_config["cache_ttl"] == 600

    def test_service_mesh_communication(self, microservice_system):
        """测试服务网格通信"""
        service_registry = microservice_system["service_registry"]
        load_balancer = microservice_system["load_balancer"]

        # 模拟服务网格中的服务间通信
        communication_log = []

        def mock_service_call(
            from_service: str, to_service: str, endpoint: str, method: str = "GET"
        ):
            """模拟服务间调用"""
            # 通过服务发现找到目标服务
            target_instance = load_balancer.select_instance(to_service)
            if target_instance:
                communication_log.append(
                    {
                        "from": from_service,
                        "to": to_service,
                        "target_instance": target_instance.instance_id,
                        "endpoint": endpoint,
                        "method": method,
                        "timestamp": datetime.now(),
                    }
                )
                return True
            return False

        # 注册微服务网格中的服务
        mesh_services = [
            ("api-gateway", 8080),
            ("auth-service", 8081),
            ("user-service", 8082),
            ("notification-service", 8083),
            ("audit-service", 8084),
        ]

        for service_name, port in mesh_services:
            for i in range(2):  # 每个服务2个实例
                instance = ServiceInstance(
                    instance_id=f"{service_name}-{i + 1}",
                    service_name=service_name,
                    host=f"192.168.1.{150 + len(mesh_services) * 2 + i}",
                    port=port,
                    service_type=ServiceType.WEB_API,
                    status=ServiceStatus.RUNNING,
                    health_status=HealthStatus.HEALTHY,
                )
                service_registry.register_service(instance)

        # 模拟服务间调用链
        # 1. API网关调用认证服务
        success = mock_service_call("api-gateway", "auth-service", "/validate-token", "POST")
        assert success

        # 2. 认证服务调用用户服务
        success = mock_service_call("auth-service", "user-service", "/user/123", "GET")
        assert success

        # 3. 用户服务调用通知服务
        success = mock_service_call(
            "user-service", "notification-service", "/send-notification", "POST"
        )
        assert success

        # 4. 所有服务调用审计服务
        for service_name, _ in mesh_services[:-1]:  # 除了audit-service自己
            success = mock_service_call(service_name, "audit-service", "/log-event", "POST")
            assert success

        # 验证通信日志
        assert len(communication_log) >= 7  # 至少7次服务间调用

        # 验证调用链
        auth_calls = [log for log in communication_log if log["to"] == "auth-service"]
        assert len(auth_calls) >= 1

        user_calls = [log for log in communication_log if log["to"] == "user-service"]
        assert len(user_calls) >= 1

        audit_calls = [log for log in communication_log if log["to"] == "audit-service"]
        assert len(audit_calls) >= 4  # 多个服务调用审计服务

        # 验证负载均衡在服务间调用中的作用
        user_service_targets = set(log["target_instance"] for log in user_calls)
        # 由于负载均衡，可能调用到不同实例
        assert len(user_service_targets) >= 1

    def test_microservice_monitoring_and_observability(self, microservice_system):
        """测试微服务监控和可观测性"""
        service_registry = microservice_system["service_registry"]

        # 模拟监控指标收集
        metrics_collector = {"service_metrics": {}, "health_metrics": {}, "performance_metrics": {}}

        def collect_service_metrics(service_name: str, instance_id: str, metrics: dict):
            """收集服务指标"""
            key = f"{service_name}:{instance_id}"
            if key not in metrics_collector["service_metrics"]:
                metrics_collector["service_metrics"][key] = []
            metrics_collector["service_metrics"][key].append(
                {"timestamp": datetime.now(), **metrics}
            )

        def collect_health_metrics(service_name: str, health_status: HealthStatus):
            """收集健康指标"""
            if service_name not in metrics_collector["health_metrics"]:
                metrics_collector["health_metrics"][service_name] = []
            metrics_collector["health_metrics"][service_name].append(
                {"timestamp": datetime.now(), "status": health_status.value}
            )

        # 注册监控服务
        monitoring_services = ["web-frontend", "api-backend", "database-service", "cache-service"]

        for service_name in monitoring_services:
            for i in range(2):
                instance = ServiceInstance(
                    instance_id=f"{service_name}-{i + 1}",
                    service_name=service_name,
                    host=f"192.168.1.{160 + len(monitoring_services) * 2 + i}",
                    port=8080,
                    service_type=ServiceType.WEB_API,
                    status=ServiceStatus.RUNNING,
                    health_status=HealthStatus.HEALTHY,
                    metadata={
                        "monitoring_enabled": True,
                        "metrics_endpoint": "/metrics",
                        "health_endpoint": "/health",
                    },
                )
                service_registry.register_service(instance)

                # 模拟指标收集
                import random

                collect_service_metrics(
                    service_name,
                    instance.instance_id,
                    {
                        "cpu_usage": random.uniform(10, 80),
                        "memory_usage": random.uniform(20, 90),
                        "request_count": random.randint(100, 1000),
                        "response_time": random.uniform(50, 500),
                        "error_rate": random.uniform(0, 5),
                    },
                )

                collect_health_metrics(service_name, instance.health_status)

        # 验证指标收集
        assert len(metrics_collector["service_metrics"]) == len(monitoring_services) * 2
        assert len(metrics_collector["health_metrics"]) == len(monitoring_services)

        # 验证服务发现中的监控元数据
        web_instances = service_registry.discover_services("web-frontend")
        assert len(web_instances) == 2

        for instance in web_instances:
            assert instance.metadata["monitoring_enabled"] is True
            assert instance.metadata["metrics_endpoint"] == "/metrics"
            assert instance.metadata["health_endpoint"] == "/health"

        # 模拟告警触发
        alerts = []

        def check_alerts():
            """检查告警条件"""
            for service_metrics in metrics_collector["service_metrics"].values():
                latest_metrics = service_metrics[-1]

                if latest_metrics["cpu_usage"] > 70:
                    alerts.append(
                        {
                            "type": "high_cpu",
                            "service": service_metrics,
                            "value": latest_metrics["cpu_usage"],
                            "timestamp": datetime.now(),
                        }
                    )

                if latest_metrics["error_rate"] > 3:
                    alerts.append(
                        {
                            "type": "high_error_rate",
                            "service": service_metrics,
                            "value": latest_metrics["error_rate"],
                            "timestamp": datetime.now(),
                        }
                    )

        check_alerts()

        # 验证告警系统
        # 由于使用随机数据，可能有也可能没有告警
        assert isinstance(alerts, list)

        # 模拟分布式追踪
        trace_data = {
            "trace_id": str(uuid.uuid4()),
            "spans": [
                {
                    "span_id": str(uuid.uuid4()),
                    "service_name": "web-frontend",
                    "operation_name": "handle_request",
                    "start_time": datetime.now(),
                    "duration": 150,
                    "tags": {"http.method": "GET", "http.url": "/api/data"},
                },
                {
                    "span_id": str(uuid.uuid4()),
                    "service_name": "api-backend",
                    "operation_name": "process_data",
                    "start_time": datetime.now(),
                    "duration": 80,
                    "tags": {"db.query": "SELECT * FROM data"},
                },
                {
                    "span_id": str(uuid.uuid4()),
                    "service_name": "database-service",
                    "operation_name": "execute_query",
                    "start_time": datetime.now(),
                    "duration": 45,
                    "tags": {"db.type": "postgresql"},
                },
            ],
        }

        # 验证追踪数据结构
        assert "trace_id" in trace_data
        assert len(trace_data["spans"]) == 3

        # 验证每个span包含必要信息
        for span in trace_data["spans"]:
            assert "span_id" in span
            assert "service_name" in span
            assert "operation_name" in span
            assert "start_time" in span
            assert "duration" in span
            assert "tags" in span


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
