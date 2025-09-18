#!/usr/bin/env python3
"""
API网关和路由管理集成测试

测试API网关的路由、负载均衡、限流、认证等功能的集成。
"""

import hashlib
import random
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


# 枚举类定义
class RouteMethod(Enum):
    """HTTP方法枚举"""

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"
    PATCH = "PATCH"
    OPTIONS = "OPTIONS"
    HEAD = "HEAD"


class LoadBalanceStrategy(Enum):
    """负载均衡策略枚举"""

    ROUND_ROBIN = "round_robin"
    WEIGHTED_ROUND_ROBIN = "weighted_round_robin"
    LEAST_CONNECTIONS = "least_connections"
    IP_HASH = "ip_hash"
    RANDOM = "random"


class RateLimitType(Enum):
    """限流类型枚举"""

    PER_IP = "per_ip"
    PER_USER = "per_user"
    PER_API = "per_api"
    GLOBAL = "global"


class AuthenticationType(Enum):
    """认证类型枚举"""

    NONE = "none"
    API_KEY = "api_key"
    JWT = "jwt"
    OAUTH2 = "oauth2"
    BASIC_AUTH = "basic_auth"


class ServiceStatus(Enum):
    """服务状态枚举"""

    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    DEGRADED = "degraded"
    MAINTENANCE = "maintenance"


# 数据类定义
@dataclass
class ServiceEndpoint:
    """服务端点"""

    id: str
    host: str
    port: int
    weight: int = 1
    status: ServiceStatus = ServiceStatus.HEALTHY
    current_connections: int = 0
    response_time_ms: float = 0.0
    last_health_check: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"


@dataclass
class RouteRule:
    """路由规则"""

    id: str
    path_pattern: str
    methods: list[RouteMethod]
    service_name: str
    priority: int = 0
    auth_required: bool = False
    auth_type: AuthenticationType = AuthenticationType.NONE
    rate_limit: dict[str, Any] | None = None
    timeout_ms: int = 30000
    retry_count: int = 3
    circuit_breaker_enabled: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class HttpRequest:
    """HTTP请求"""

    id: str
    method: RouteMethod
    path: str
    headers: dict[str, str] = field(default_factory=dict)
    query_params: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    client_ip: str = "127.0.0.1"
    user_id: str | None = None
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class HttpResponse:
    """HTTP响应"""

    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    processing_time_ms: float = 0.0
    service_endpoint: str | None = None
    error_message: str | None = None


@dataclass
class RateLimitRule:
    """限流规则"""

    id: str
    type: RateLimitType
    requests_per_minute: int
    burst_size: int = 0
    window_size_minutes: int = 1
    enabled: bool = True


@dataclass
class CircuitBreakerState:
    """断路器状态"""

    service_name: str
    is_open: bool = False
    failure_count: int = 0
    success_count: int = 0
    last_failure_time: datetime | None = None
    failure_threshold: int = 5
    recovery_timeout_seconds: int = 60


# 模拟类定义
class MockServiceRegistry:
    """模拟服务注册中心"""

    def __init__(self):
        self.services: dict[str, list[ServiceEndpoint]] = defaultdict(list)
        self.health_check_interval = 30
        self._lock = threading.Lock()

    def register_service(self, service_name: str, endpoint: ServiceEndpoint) -> bool:
        """注册服务"""
        with self._lock:
            self.services[service_name].append(endpoint)
            return True

    def unregister_service(self, service_name: str, endpoint_id: str) -> bool:
        """注销服务"""
        with self._lock:
            endpoints = self.services.get(service_name, [])
            self.services[service_name] = [ep for ep in endpoints if ep.id != endpoint_id]
            return True

    def get_service_endpoints(self, service_name: str) -> list[ServiceEndpoint]:
        """获取服务端点列表"""
        with self._lock:
            return [
                ep
                for ep in self.services.get(service_name, [])
                if ep.status == ServiceStatus.HEALTHY
            ]

    def update_endpoint_status(
        self, service_name: str, endpoint_id: str, status: ServiceStatus
    ) -> bool:
        """更新端点状态"""
        with self._lock:
            endpoints = self.services.get(service_name, [])
            for endpoint in endpoints:
                if endpoint.id == endpoint_id:
                    endpoint.status = status
                    endpoint.last_health_check = datetime.now()
                    return True
            return False

    def health_check(self, service_name: str) -> dict[str, Any]:
        """健康检查"""
        with self._lock:
            endpoints = self.services.get(service_name, [])
            healthy_count = sum(1 for ep in endpoints if ep.status == ServiceStatus.HEALTHY)

            return {
                "service_name": service_name,
                "total_endpoints": len(endpoints),
                "healthy_endpoints": healthy_count,
                "unhealthy_endpoints": len(endpoints) - healthy_count,
                "last_check": datetime.now(),
            }


class MockLoadBalancer:
    """模拟负载均衡器"""

    def __init__(self, strategy: LoadBalanceStrategy = LoadBalanceStrategy.ROUND_ROBIN):
        self.strategy = strategy
        self.round_robin_counters: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def select_endpoint(
        self, service_name: str, endpoints: list[ServiceEndpoint], request: HttpRequest
    ) -> ServiceEndpoint | None:
        """选择服务端点"""
        if not endpoints:
            return None

        healthy_endpoints = [ep for ep in endpoints if ep.status == ServiceStatus.HEALTHY]

        if not healthy_endpoints:
            return None

        with self._lock:
            if self.strategy == LoadBalanceStrategy.ROUND_ROBIN:
                return self._round_robin_select(service_name, healthy_endpoints)
            elif self.strategy == LoadBalanceStrategy.WEIGHTED_ROUND_ROBIN:
                return self._weighted_round_robin_select(service_name, healthy_endpoints)
            elif self.strategy == LoadBalanceStrategy.LEAST_CONNECTIONS:
                return self._least_connections_select(healthy_endpoints)
            elif self.strategy == LoadBalanceStrategy.IP_HASH:
                return self._ip_hash_select(healthy_endpoints, request.client_ip)
            elif self.strategy == LoadBalanceStrategy.RANDOM:
                return random.choice(healthy_endpoints)
            else:
                return healthy_endpoints[0]

    def _round_robin_select(
        self, service_name: str, endpoints: list[ServiceEndpoint]
    ) -> ServiceEndpoint:
        """轮询选择"""
        index = self.round_robin_counters[service_name] % len(endpoints)
        self.round_robin_counters[service_name] += 1
        return endpoints[index]

    def _weighted_round_robin_select(
        self, service_name: str, endpoints: list[ServiceEndpoint]
    ) -> ServiceEndpoint:
        """加权轮询选择"""
        total_weight = sum(ep.weight for ep in endpoints)
        if total_weight == 0:
            return endpoints[0]

        target = self.round_robin_counters[service_name] % total_weight
        self.round_robin_counters[service_name] += 1

        current_weight = 0
        for endpoint in endpoints:
            current_weight += endpoint.weight
            if target < current_weight:
                return endpoint

        return endpoints[-1]

    def _least_connections_select(self, endpoints: list[ServiceEndpoint]) -> ServiceEndpoint:
        """最少连接选择"""
        return min(endpoints, key=lambda ep: ep.current_connections)

    def _ip_hash_select(self, endpoints: list[ServiceEndpoint], client_ip: str) -> ServiceEndpoint:
        """IP哈希选择"""
        hash_value = int(hashlib.sha256(client_ip.encode()).hexdigest(), 16)
        index = hash_value % len(endpoints)
        return endpoints[index]


class MockRateLimiter:
    """模拟限流器"""

    def __init__(self):
        self.rules: dict[str, RateLimitRule] = {}
        self.request_counts: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def add_rule(self, rule: RateLimitRule) -> None:
        """添加限流规则"""
        with self._lock:
            self.rules[rule.id] = rule

    def remove_rule(self, rule_id: str) -> bool:
        """移除限流规则"""
        with self._lock:
            return self.rules.pop(rule_id, None) is not None

    def is_allowed(self, request: HttpRequest, rule_id: str) -> bool:
        """检查请求是否被允许"""
        with self._lock:
            rule = self.rules.get(rule_id)
            if not rule or not rule.enabled:
                return True

            # 构建限流键
            key = self._build_rate_limit_key(request, rule)

            # 清理过期的请求记录
            self._cleanup_expired_requests(key, rule)

            # 检查当前请求数
            current_requests = len(self.request_counts[key])

            if current_requests >= rule.requests_per_minute:
                return False

            # 记录当前请求
            self.request_counts[key].append(datetime.now())
            return True

    def _build_rate_limit_key(self, request: HttpRequest, rule: RateLimitRule) -> str:
        """构建限流键"""
        if rule.type == RateLimitType.PER_IP:
            return f"ip:{request.client_ip}"
        elif rule.type == RateLimitType.PER_USER:
            return f"user:{request.user_id or 'anonymous'}"
        elif rule.type == RateLimitType.PER_API:
            return f"api:{request.path}"
        elif rule.type == RateLimitType.GLOBAL:
            return "global"
        else:
            return "default"

    def _cleanup_expired_requests(self, key: str, rule: RateLimitRule) -> None:
        """清理过期的请求记录"""
        cutoff_time = datetime.now() - timedelta(minutes=rule.window_size_minutes)

        while self.request_counts[key] and self.request_counts[key][0] < cutoff_time:
            self.request_counts[key].popleft()

    def get_rate_limit_status(self, request: HttpRequest, rule_id: str) -> dict[str, Any]:
        """获取限流状态"""
        with self._lock:
            rule = self.rules.get(rule_id)
            if not rule:
                return {"error": "Rule not found"}

            key = self._build_rate_limit_key(request, rule)
            self._cleanup_expired_requests(key, rule)

            current_requests = len(self.request_counts[key])
            remaining_requests = max(0, rule.requests_per_minute - current_requests)

            return {
                "rule_id": rule_id,
                "current_requests": current_requests,
                "limit": rule.requests_per_minute,
                "remaining": remaining_requests,
                "window_size_minutes": rule.window_size_minutes,
                "reset_time": datetime.now() + timedelta(minutes=rule.window_size_minutes),
            }


class MockCircuitBreaker:
    """模拟断路器"""

    def __init__(self):
        self.states: dict[str, CircuitBreakerState] = {}
        self._lock = threading.Lock()

    def get_or_create_state(self, service_name: str) -> CircuitBreakerState:
        """获取或创建断路器状态"""
        with self._lock:
            if service_name not in self.states:
                self.states[service_name] = CircuitBreakerState(service_name=service_name)
            return self.states[service_name]

    def is_request_allowed(self, service_name: str) -> bool:
        """检查请求是否被允许"""
        state = self.get_or_create_state(service_name)

        with self._lock:
            # 如果断路器关闭，允许请求
            if not state.is_open:
                return True

            # 如果断路器打开，检查是否可以尝试恢复
            if state.last_failure_time and datetime.now() - state.last_failure_time > timedelta(
                seconds=state.recovery_timeout_seconds
            ):
                # 半开状态，允许一个请求尝试
                return True

            return False

    def record_success(self, service_name: str) -> None:
        """记录成功请求"""
        state = self.get_or_create_state(service_name)

        with self._lock:
            state.success_count += 1
            state.failure_count = 0  # 重置失败计数

            # 如果断路器是打开的，关闭它
            if state.is_open:
                state.is_open = False

    def record_failure(self, service_name: str) -> None:
        """记录失败请求"""
        state = self.get_or_create_state(service_name)

        with self._lock:
            state.failure_count += 1
            state.last_failure_time = datetime.now()

            # 如果失败次数超过阈值，打开断路器
            if state.failure_count >= state.failure_threshold:
                state.is_open = True

    def get_circuit_state(self, service_name: str) -> dict[str, Any]:
        """获取断路器状态"""
        state = self.get_or_create_state(service_name)

        with self._lock:
            return {
                "service_name": service_name,
                "is_open": state.is_open,
                "failure_count": state.failure_count,
                "success_count": state.success_count,
                "failure_threshold": state.failure_threshold,
                "last_failure_time": state.last_failure_time,
                "recovery_timeout_seconds": state.recovery_timeout_seconds,
            }


class MockAuthenticator:
    """模拟认证器"""

    def __init__(self):
        self.api_keys: dict[str, dict[str, Any]] = {}
        self.jwt_secrets: dict[str, str] = {}
        self.users: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def add_api_key(self, api_key: str, user_id: str, permissions: list[str] = None) -> None:
        """添加API密钥"""
        with self._lock:
            self.api_keys[api_key] = {
                "user_id": user_id,
                "permissions": permissions or [],
                "created_at": datetime.now(),
                "last_used": None,
            }

    def authenticate_api_key(self, api_key: str) -> dict[str, Any] | None:
        """API密钥认证"""
        with self._lock:
            key_info = self.api_keys.get(api_key)
            if key_info:
                key_info["last_used"] = datetime.now()
                return {
                    "user_id": key_info["user_id"],
                    "permissions": key_info["permissions"],
                    "auth_type": "api_key",
                }
            return None

    def authenticate_basic(self, username: str, password: str) -> dict[str, Any] | None:
        """基础认证"""
        with self._lock:
            user = self.users.get(username)
            if user and user.get("password") == password:
                return {
                    "user_id": username,
                    "permissions": user.get("permissions", []),
                    "auth_type": "basic_auth",
                }
            return None

    def authenticate_jwt(self, token: str) -> dict[str, Any] | None:
        """JWT认证（简化版）"""
        # 简化的JWT验证，实际应该使用专业的JWT库
        try:
            # 这里只是模拟，实际应该验证签名
            if token.startswith("valid_jwt_"):
                user_id = token.replace("valid_jwt_", "")
                return {"user_id": user_id, "permissions": ["read", "write"], "auth_type": "jwt"}
        except Exception:
            pass
        return None

    def authenticate_request(
        self, request: HttpRequest, auth_type: AuthenticationType
    ) -> dict[str, Any] | None:
        """认证请求"""
        if auth_type == AuthenticationType.NONE:
            return {"user_id": "anonymous", "permissions": [], "auth_type": "none"}

        elif auth_type == AuthenticationType.API_KEY:
            api_key = request.headers.get("X-API-Key")
            if api_key:
                return self.authenticate_api_key(api_key)

        elif auth_type == AuthenticationType.JWT:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                token = auth_header[7:]
                return self.authenticate_jwt(token)

        elif auth_type == AuthenticationType.BASIC_AUTH:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Basic "):
                # 简化的基础认证解析
                credentials = auth_header[6:]
                if ":" in credentials:
                    username, password = credentials.split(":", 1)
                    return self.authenticate_basic(username, password)

        return None


# 测试类
class TestApiGatewayRoutingBasic:
    """API网关和路由管理基础测试"""

    @pytest.fixture
    def service_registry(self):
        """服务注册中心夹具"""
        return MockServiceRegistry()

    @pytest.fixture
    def load_balancer(self):
        """负载均衡器夹具"""
        return MockLoadBalancer()

    @pytest.fixture
    def rate_limiter(self):
        """限流器夹具"""
        return MockRateLimiter()

    @pytest.fixture
    def circuit_breaker(self):
        """断路器夹具"""
        return MockCircuitBreaker()

    @pytest.fixture
    def authenticator(self):
        """认证器夹具"""
        return MockAuthenticator()

    def test_service_registration_and_discovery(self, service_registry):
        """测试服务注册和发现"""
        # 注册服务端点
        endpoint1 = ServiceEndpoint(id="service1-1", host="localhost", port=8001, weight=1)

        endpoint2 = ServiceEndpoint(id="service1-2", host="localhost", port=8002, weight=2)

        # 注册服务
        assert service_registry.register_service("user-service", endpoint1)
        assert service_registry.register_service("user-service", endpoint2)

        # 发现服务
        endpoints = service_registry.get_service_endpoints("user-service")
        assert len(endpoints) == 2
        assert endpoints[0].id in ["service1-1", "service1-2"]
        assert endpoints[1].id in ["service1-1", "service1-2"]

        # 更新服务状态
        assert service_registry.update_endpoint_status(
            "user-service", "service1-1", ServiceStatus.UNHEALTHY
        )

        # 只应该返回健康的端点
        healthy_endpoints = service_registry.get_service_endpoints("user-service")
        assert len(healthy_endpoints) == 1
        assert healthy_endpoints[0].id == "service1-2"

        # 健康检查
        health_status = service_registry.health_check("user-service")
        assert health_status["total_endpoints"] == 2
        assert health_status["healthy_endpoints"] == 1
        assert health_status["unhealthy_endpoints"] == 1

    def test_load_balancing_strategies(self, load_balancer):
        """测试负载均衡策略"""
        # 创建测试端点
        endpoints = [
            ServiceEndpoint(id="ep1", host="host1", port=8001, weight=1),
            ServiceEndpoint(id="ep2", host="host2", port=8002, weight=2),
            ServiceEndpoint(id="ep3", host="host3", port=8003, weight=3),
        ]

        request = HttpRequest(
            id="test-req", method=RouteMethod.GET, path="/api/users", client_ip="192.168.1.100"
        )

        # 测试轮询策略
        load_balancer.strategy = LoadBalanceStrategy.ROUND_ROBIN
        selected_endpoints = []
        for _ in range(6):
            endpoint = load_balancer.select_endpoint("test-service", endpoints, request)
            selected_endpoints.append(endpoint.id)

        # 应该按顺序轮询
        expected_pattern = ["ep1", "ep2", "ep3", "ep1", "ep2", "ep3"]
        assert selected_endpoints == expected_pattern

        # 测试加权轮询策略
        load_balancer.strategy = LoadBalanceStrategy.WEIGHTED_ROUND_ROBIN
        load_balancer.round_robin_counters.clear()  # 重置计数器

        selected_endpoints = []
        for _ in range(12):  # 权重总和是6，测试2轮
            endpoint = load_balancer.select_endpoint("test-service", endpoints, request)
            selected_endpoints.append(endpoint.id)

        # 验证权重分布
        ep1_count = selected_endpoints.count("ep1")
        ep2_count = selected_endpoints.count("ep2")
        ep3_count = selected_endpoints.count("ep3")

        # 权重比例应该是 1:2:3
        assert ep1_count == 2  # 1/6 * 12 = 2
        assert ep2_count == 4  # 2/6 * 12 = 4
        assert ep3_count == 6  # 3/6 * 12 = 6

        # 测试最少连接策略
        load_balancer.strategy = LoadBalanceStrategy.LEAST_CONNECTIONS
        endpoints[0].current_connections = 5
        endpoints[1].current_connections = 2
        endpoints[2].current_connections = 8

        endpoint = load_balancer.select_endpoint("test-service", endpoints, request)
        assert endpoint.id == "ep2"  # 连接数最少

        # 测试IP哈希策略
        load_balancer.strategy = LoadBalanceStrategy.IP_HASH

        # 相同IP应该总是路由到相同端点
        endpoint1 = load_balancer.select_endpoint("test-service", endpoints, request)
        endpoint2 = load_balancer.select_endpoint("test-service", endpoints, request)
        assert endpoint1.id == endpoint2.id

        # 不同IP应该可能路由到不同端点
        request.client_ip = "192.168.1.200"
        _ = load_balancer.select_endpoint("test-service", endpoints, request)
        # 注意：由于哈希的特性，不同IP可能路由到相同端点，所以这里不做强制断言

    def test_rate_limiting(self, rate_limiter):
        """测试限流功能"""
        # 创建限流规则
        rule = RateLimitRule(
            id="api-limit", type=RateLimitType.PER_IP, requests_per_minute=5, window_size_minutes=1
        )

        rate_limiter.add_rule(rule)

        # 创建测试请求
        request = HttpRequest(
            id="test-req", method=RouteMethod.GET, path="/api/users", client_ip="192.168.1.100"
        )

        # 前5个请求应该被允许
        for _i in range(5):
            assert rate_limiter.is_allowed(request, "api-limit")

        # 第6个请求应该被拒绝
        assert not rate_limiter.is_allowed(request, "api-limit")

        # 不同IP的请求应该被允许
        request.client_ip = "192.168.1.200"
        assert rate_limiter.is_allowed(request, "api-limit")

        # 检查限流状态
        request.client_ip = "192.168.1.100"
        status = rate_limiter.get_rate_limit_status(request, "api-limit")
        assert status["current_requests"] == 5
        assert status["remaining"] == 0
        assert status["limit"] == 5

    def test_circuit_breaker(self, circuit_breaker):
        """测试断路器功能"""
        service_name = "test-service"

        # 初始状态应该允许请求
        assert circuit_breaker.is_request_allowed(service_name)

        # 记录一些成功请求
        for _ in range(3):
            circuit_breaker.record_success(service_name)

        assert circuit_breaker.is_request_allowed(service_name)

        # 记录失败请求，但未达到阈值
        for _ in range(4):
            circuit_breaker.record_failure(service_name)

        assert circuit_breaker.is_request_allowed(service_name)

        # 再记录一次失败，达到阈值（默认5次）
        circuit_breaker.record_failure(service_name)

        # 断路器应该打开，拒绝请求
        assert not circuit_breaker.is_request_allowed(service_name)

        # 检查断路器状态
        state = circuit_breaker.get_circuit_state(service_name)
        assert state["is_open"] is True
        assert state["failure_count"] == 5

        # 模拟恢复超时后的半开状态
        circuit_state = circuit_breaker.get_or_create_state(service_name)
        circuit_state.last_failure_time = datetime.now() - timedelta(seconds=70)

        # 现在应该允许一个请求（半开状态）
        assert circuit_breaker.is_request_allowed(service_name)

        # 如果这个请求成功，断路器应该关闭
        circuit_breaker.record_success(service_name)
        assert circuit_breaker.is_request_allowed(service_name)

        state = circuit_breaker.get_circuit_state(service_name)
        assert state["is_open"] is False

    def test_authentication_mechanisms(self, authenticator):
        """测试认证机制"""
        # 添加测试数据
        authenticator.add_api_key("test-api-key-123", "user1", ["read", "write"])
        authenticator.users["testuser"] = {"password": "testpass", "permissions": ["read"]}

        # 测试API密钥认证
        request = HttpRequest(
            id="test-req",
            method=RouteMethod.GET,
            path="/api/users",
            headers={"X-API-Key": "test-api-key-123"},
        )

        auth_result = authenticator.authenticate_request(request, AuthenticationType.API_KEY)
        assert auth_result is not None
        assert auth_result["user_id"] == "user1"
        assert "read" in auth_result["permissions"]
        assert "write" in auth_result["permissions"]

        # 测试无效API密钥
        request.headers["X-API-Key"] = "invalid-key"
        auth_result = authenticator.authenticate_request(request, AuthenticationType.API_KEY)
        assert auth_result is None

        # 测试JWT认证
        request.headers = {"Authorization": "Bearer valid_jwt_user2"}
        auth_result = authenticator.authenticate_request(request, AuthenticationType.JWT)
        assert auth_result is not None
        assert auth_result["user_id"] == "user2"
        assert auth_result["auth_type"] == "jwt"

        # 测试基础认证
        request.headers = {"Authorization": "Basic testuser:testpass"}
        auth_result = authenticator.authenticate_request(request, AuthenticationType.BASIC_AUTH)
        assert auth_result is not None
        assert auth_result["user_id"] == "testuser"
        assert auth_result["permissions"] == ["read"]

        # 测试无认证
        auth_result = authenticator.authenticate_request(request, AuthenticationType.NONE)
        assert auth_result is not None
        assert auth_result["user_id"] == "anonymous"


class TestApiGatewayRoutingIntegration:
    """API网关和路由管理集成测试"""

    @pytest.fixture
    def integrated_gateway(self):
        """集成网关系统夹具"""
        service_registry = MockServiceRegistry()
        load_balancer = MockLoadBalancer()
        rate_limiter = MockRateLimiter()
        circuit_breaker = MockCircuitBreaker()
        authenticator = MockAuthenticator()

        # 设置测试数据
        # 注册服务
        endpoints = [
            ServiceEndpoint(id="user-1", host="user-service-1", port=8001, weight=1),
            ServiceEndpoint(id="user-2", host="user-service-2", port=8002, weight=2),
            ServiceEndpoint(id="order-1", host="order-service-1", port=8003, weight=1),
        ]

        service_registry.register_service("user-service", endpoints[0])
        service_registry.register_service("user-service", endpoints[1])
        service_registry.register_service("order-service", endpoints[2])

        # 配置认证
        authenticator.add_api_key("admin-key-123", "admin", ["read", "write", "delete"])
        authenticator.add_api_key("user-key-456", "user1", ["read"])
        authenticator.users["testuser"] = {"password": "testpass", "permissions": ["read", "write"]}

        # 配置限流规则
        rate_limiter.add_rule(
            RateLimitRule(id="global-limit", type=RateLimitType.GLOBAL, requests_per_minute=100)
        )

        rate_limiter.add_rule(
            RateLimitRule(id="user-api-limit", type=RateLimitType.PER_API, requests_per_minute=20)
        )

        return {
            "service_registry": service_registry,
            "load_balancer": load_balancer,
            "rate_limiter": rate_limiter,
            "circuit_breaker": circuit_breaker,
            "authenticator": authenticator,
            "routes": [
                RouteRule(
                    id="user-route",
                    path_pattern="/api/users/*",
                    methods=[RouteMethod.GET, RouteMethod.POST],
                    service_name="user-service",
                    auth_required=True,
                    auth_type=AuthenticationType.API_KEY,
                ),
                RouteRule(
                    id="order-route",
                    path_pattern="/api/orders/*",
                    methods=[RouteMethod.GET, RouteMethod.POST, RouteMethod.PUT],
                    service_name="order-service",
                    auth_required=True,
                    auth_type=AuthenticationType.JWT,
                    circuit_breaker_enabled=True,
                ),
                RouteRule(
                    id="public-route",
                    path_pattern="/api/public/*",
                    methods=[RouteMethod.GET],
                    service_name="user-service",
                    auth_required=False,
                ),
            ],
        }

    def test_end_to_end_request_routing(self, integrated_gateway):
        """测试端到端请求路由"""
        gateway = integrated_gateway

        # 模拟完整的请求处理流程
        def process_request(request: HttpRequest, route: RouteRule) -> HttpResponse:
            """处理请求的完整流程"""
            start_time = time.time()

            try:
                # 1. 认证检查
                if route.auth_required:
                    auth_result = gateway["authenticator"].authenticate_request(
                        request, route.auth_type
                    )
                    if not auth_result:
                        return HttpResponse(
                            status_code=401,
                            body="Unauthorized",
                            processing_time_ms=(time.time() - start_time) * 1000,
                        )
                    request.user_id = auth_result["user_id"]

                # 2. 限流检查
                if not gateway["rate_limiter"].is_allowed(request, "global-limit"):
                    return HttpResponse(
                        status_code=429,
                        body="Rate limit exceeded",
                        processing_time_ms=(time.time() - start_time) * 1000,
                    )

                # 3. 断路器检查
                if route.circuit_breaker_enabled and not gateway[
                    "circuit_breaker"
                ].is_request_allowed(route.service_name):
                    return HttpResponse(
                        status_code=503,
                        body="Service unavailable",
                        processing_time_ms=(time.time() - start_time) * 1000,
                    )

                # 4. 服务发现
                endpoints = gateway["service_registry"].get_service_endpoints(route.service_name)
                if not endpoints:
                    return HttpResponse(
                        status_code=503,
                        body="No healthy endpoints",
                        processing_time_ms=(time.time() - start_time) * 1000,
                    )

                # 5. 负载均衡
                selected_endpoint = gateway["load_balancer"].select_endpoint(
                    route.service_name, endpoints, request
                )

                if not selected_endpoint:
                    return HttpResponse(
                        status_code=503,
                        body="No available endpoint",
                        processing_time_ms=(time.time() - start_time) * 1000,
                    )

                # 6. 模拟服务调用
                selected_endpoint.current_connections += 1

                try:
                    # 模拟服务处理时间
                    service_processing_time = random.uniform(10, 100)  # 10-100ms
                    time.sleep(service_processing_time / 1000)

                    # 模拟成功响应
                    if route.circuit_breaker_enabled:
                        gateway["circuit_breaker"].record_success(route.service_name)

                    return HttpResponse(
                        status_code=200,
                        body=f"Response from {selected_endpoint.id}",
                        service_endpoint=selected_endpoint.url,
                        processing_time_ms=(time.time() - start_time) * 1000,
                    )

                finally:
                    selected_endpoint.current_connections -= 1

            except Exception as e:
                if route.circuit_breaker_enabled:
                    gateway["circuit_breaker"].record_failure(route.service_name)

                return HttpResponse(
                    status_code=500,
                    body=f"Internal server error: {str(e)}",
                    processing_time_ms=(time.time() - start_time) * 1000,
                )

        # 测试成功的认证请求
        request = HttpRequest(
            id="test-1",
            method=RouteMethod.GET,
            path="/api/users/123",
            headers={"X-API-Key": "admin-key-123"},
            client_ip="192.168.1.100",
        )

        route = gateway["routes"][0]  # user-route
        response = process_request(request, route)

        assert response.status_code == 200
        assert "user-" in response.service_endpoint
        assert response.processing_time_ms > 0

        # 测试未认证请求
        request.headers = {}
        response = process_request(request, route)
        assert response.status_code == 401

        # 测试公共路由（无需认证）
        request.path = "/api/public/info"
        route = gateway["routes"][2]  # public-route
        response = process_request(request, route)
        assert response.status_code == 200

        # 测试负载均衡
        request.headers = {"X-API-Key": "admin-key-123"}
        request.path = "/api/users/456"
        route = gateway["routes"][0]

        responses = []
        for _ in range(6):
            response = process_request(request, route)
            responses.append(response.service_endpoint)

        # 应该在两个用户服务端点之间轮询
        unique_endpoints = set(responses)
        assert len(unique_endpoints) <= 2
        assert all("user-service" in endpoint for endpoint in unique_endpoints)

    def test_rate_limiting_under_load(self, integrated_gateway):
        """测试负载下的限流功能"""
        gateway = integrated_gateway

        # 配置严格的限流规则
        strict_rule = RateLimitRule(
            id="strict-limit",
            type=RateLimitType.PER_IP,
            requests_per_minute=10,
            window_size_minutes=1,
        )
        gateway["rate_limiter"].add_rule(strict_rule)

        # 并发测试
        results = []
        errors = []

        def make_requests(client_ip: str, num_requests: int):
            """发送请求的工作函数"""
            thread_results = []

            for i in range(num_requests):
                request = HttpRequest(
                    id=f"req-{client_ip}-{i}",
                    method=RouteMethod.GET,
                    path="/api/public/test",
                    client_ip=client_ip,
                )

                try:
                    allowed = gateway["rate_limiter"].is_allowed(request, "strict-limit")
                    thread_results.append(
                        {
                            "client_ip": client_ip,
                            "request_id": request.id,
                            "allowed": allowed,
                            "timestamp": datetime.now(),
                        }
                    )
                except Exception as e:
                    errors.append(f"Error for {client_ip}: {str(e)}")

            results.extend(thread_results)

        # 启动多个客户端的并发请求
        threads = []
        client_ips = ["192.168.1.100", "192.168.1.101", "192.168.1.102"]

        for client_ip in client_ips:
            thread = threading.Thread(
                target=make_requests,
                args=(client_ip, 15),  # 每个客户端发送15个请求
            )
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 45  # 3个客户端 × 15个请求

        # 分析每个客户端的限流效果
        for client_ip in client_ips:
            client_results = [r for r in results if r["client_ip"] == client_ip]
            allowed_count = sum(1 for r in client_results if r["allowed"])
            denied_count = sum(1 for r in client_results if not r["allowed"])

            # 每个客户端应该有10个请求被允许，5个被拒绝
            assert allowed_count == 10
            assert denied_count == 5

        # 验证限流状态
        test_request = HttpRequest(
            id="status-check", method=RouteMethod.GET, path="/api/test", client_ip="192.168.1.100"
        )

        status = gateway["rate_limiter"].get_rate_limit_status(test_request, "strict-limit")
        assert status["current_requests"] == 10
        assert status["remaining"] == 0

    def test_circuit_breaker_integration(self, integrated_gateway):
        """测试断路器集成功能"""
        gateway = integrated_gateway

        # 模拟服务故障场景
        def simulate_service_call(service_name: str, should_fail: bool = False) -> bool:
            """模拟服务调用"""
            if should_fail:
                gateway["circuit_breaker"].record_failure(service_name)
                return False
            else:
                gateway["circuit_breaker"].record_success(service_name)
                return True

        service_name = "order-service"

        # 初始状态：断路器关闭，请求正常
        assert gateway["circuit_breaker"].is_request_allowed(service_name)

        # 模拟一些成功的调用
        for _ in range(3):
            assert simulate_service_call(service_name, should_fail=False)
            assert gateway["circuit_breaker"].is_request_allowed(service_name)

        # 模拟服务开始出现故障
        failure_count = 0
        for i in range(10):
            # 70%的请求失败
            should_fail = i % 10 < 7

            if gateway["circuit_breaker"].is_request_allowed(service_name):
                success = simulate_service_call(service_name, should_fail)
                if not success:
                    failure_count += 1

        # 检查断路器状态
        state = gateway["circuit_breaker"].get_circuit_state(service_name)

        # 如果失败次数达到阈值，断路器应该打开
        if failure_count >= 5:
            assert state["is_open"] is True
            assert not gateway["circuit_breaker"].is_request_allowed(service_name)

        # 模拟恢复场景
        if state["is_open"]:
            # 等待恢复超时
            circuit_state = gateway["circuit_breaker"].get_or_create_state(service_name)
            circuit_state.last_failure_time = datetime.now() - timedelta(seconds=70)

            # 现在应该允许请求（半开状态）
            assert gateway["circuit_breaker"].is_request_allowed(service_name)

            # 模拟成功的恢复调用
            assert simulate_service_call(service_name, should_fail=False)

            # 断路器应该关闭
            assert gateway["circuit_breaker"].is_request_allowed(service_name)

            final_state = gateway["circuit_breaker"].get_circuit_state(service_name)
            assert final_state["is_open"] is False

    def test_multi_service_routing_with_failover(self, integrated_gateway):
        """测试多服务路由和故障转移"""
        gateway = integrated_gateway

        # 添加更多服务端点
        backup_endpoint = ServiceEndpoint(
            id="user-backup",
            host="user-backup-service",
            port=8004,
            weight=1,
            status=ServiceStatus.HEALTHY,
        )

        gateway["service_registry"].register_service("user-service", backup_endpoint)

        # 模拟主服务故障
        gateway["service_registry"].update_endpoint_status(
            "user-service", "user-1", ServiceStatus.UNHEALTHY
        )

        # 获取健康的端点
        healthy_endpoints = gateway["service_registry"].get_service_endpoints("user-service")

        # 应该只有2个健康端点（user-2 和 user-backup）
        assert len(healthy_endpoints) == 2
        healthy_ids = {ep.id for ep in healthy_endpoints}
        assert "user-1" not in healthy_ids
        assert "user-2" in healthy_ids
        assert "user-backup" in healthy_ids

        # 测试负载均衡在故障转移场景下的表现
        request = HttpRequest(
            id="failover-test",
            method=RouteMethod.GET,
            path="/api/users/test",
            client_ip="192.168.1.100",
        )

        selected_endpoints = []
        for _ in range(10):
            endpoint = gateway["load_balancer"].select_endpoint(
                "user-service", healthy_endpoints, request
            )
            selected_endpoints.append(endpoint.id)

        # 所有选择的端点都应该是健康的
        unique_selected = set(selected_endpoints)
        assert unique_selected.issubset({"user-2", "user-backup"})

        # 恢复主服务
        gateway["service_registry"].update_endpoint_status(
            "user-service", "user-1", ServiceStatus.HEALTHY
        )

        # 现在应该有3个健康端点
        recovered_endpoints = gateway["service_registry"].get_service_endpoints("user-service")
        assert len(recovered_endpoints) == 3

    def test_authentication_and_authorization_flow(self, integrated_gateway):
        """测试认证和授权流程"""
        gateway = integrated_gateway

        # 测试不同认证类型的请求
        test_cases = [
            {
                "name": "Admin API Key",
                "request": HttpRequest(
                    id="admin-test",
                    method=RouteMethod.POST,
                    path="/api/users/create",
                    headers={"X-API-Key": "admin-key-123"},
                    client_ip="192.168.1.100",
                ),
                "route": RouteRule(
                    id="admin-route",
                    path_pattern="/api/users/*",
                    methods=[RouteMethod.POST],
                    service_name="user-service",
                    auth_required=True,
                    auth_type=AuthenticationType.API_KEY,
                ),
                "expected_auth": True,
            },
            {
                "name": "User API Key (insufficient permissions)",
                "request": HttpRequest(
                    id="user-test",
                    method=RouteMethod.DELETE,
                    path="/api/users/123",
                    headers={"X-API-Key": "user-key-456"},
                    client_ip="192.168.1.100",
                ),
                "route": RouteRule(
                    id="delete-route",
                    path_pattern="/api/users/*",
                    methods=[RouteMethod.DELETE],
                    service_name="user-service",
                    auth_required=True,
                    auth_type=AuthenticationType.API_KEY,
                ),
                "expected_auth": True,  # 认证成功，但权限不足需要在业务层处理
            },
            {
                "name": "JWT Authentication",
                "request": HttpRequest(
                    id="jwt-test",
                    method=RouteMethod.GET,
                    path="/api/orders/123",
                    headers={"Authorization": "Bearer valid_jwt_user123"},
                    client_ip="192.168.1.100",
                ),
                "route": RouteRule(
                    id="jwt-route",
                    path_pattern="/api/orders/*",
                    methods=[RouteMethod.GET],
                    service_name="order-service",
                    auth_required=True,
                    auth_type=AuthenticationType.JWT,
                ),
                "expected_auth": True,
            },
            {
                "name": "Basic Authentication",
                "request": HttpRequest(
                    id="basic-test",
                    method=RouteMethod.GET,
                    path="/api/profile",
                    headers={"Authorization": "Basic testuser:testpass"},
                    client_ip="192.168.1.100",
                ),
                "route": RouteRule(
                    id="basic-route",
                    path_pattern="/api/profile",
                    methods=[RouteMethod.GET],
                    service_name="user-service",
                    auth_required=True,
                    auth_type=AuthenticationType.BASIC_AUTH,
                ),
                "expected_auth": True,
            },
            {
                "name": "Invalid Authentication",
                "request": HttpRequest(
                    id="invalid-test",
                    method=RouteMethod.GET,
                    path="/api/users/me",
                    headers={"X-API-Key": "invalid-key"},
                    client_ip="192.168.1.100",
                ),
                "route": RouteRule(
                    id="protected-route",
                    path_pattern="/api/users/*",
                    methods=[RouteMethod.GET],
                    service_name="user-service",
                    auth_required=True,
                    auth_type=AuthenticationType.API_KEY,
                ),
                "expected_auth": False,
            },
        ]

        for test_case in test_cases:
            auth_result = gateway["authenticator"].authenticate_request(
                test_case["request"], test_case["route"].auth_type
            )

            if test_case["expected_auth"]:
                assert auth_result is not None, f"Authentication failed for {test_case['name']}"
                assert "user_id" in auth_result
                assert "auth_type" in auth_result
            else:
                assert (
                    auth_result is None
                ), f"Authentication should have failed for {test_case['name']}"

    def test_performance_under_high_concurrency(self, integrated_gateway):
        """测试高并发下的性能表现"""
        gateway = integrated_gateway

        # 并发测试参数
        num_threads = 20
        requests_per_thread = 50

        results = []
        errors = []

        def worker_thread(thread_id: int):
            """工作线程"""
            thread_results = []

            for i in range(requests_per_thread):
                request_start = time.time()

                try:
                    # 创建请求
                    request = HttpRequest(
                        id=f"perf-{thread_id}-{i}",
                        method=RouteMethod.GET,
                        path="/api/public/test",
                        client_ip=f"192.168.1.{100 + (thread_id % 50)}",  # 模拟不同IP
                    )

                    # 模拟网关处理流程
                    # 1. 路由匹配
                    route = gateway["routes"][2]  # public-route

                    # 2. 限流检查
                    rate_limit_allowed = gateway["rate_limiter"].is_allowed(request, "global-limit")

                    # 3. 服务发现和负载均衡
                    if rate_limit_allowed:
                        endpoints = gateway["service_registry"].get_service_endpoints(
                            route.service_name
                        )

                        if endpoints:
                            selected_endpoint = gateway["load_balancer"].select_endpoint(
                                route.service_name, endpoints, request
                            )

                            if selected_endpoint:
                                # 模拟服务调用延迟
                                service_delay = random.uniform(1, 10) / 1000  # 1-10ms
                                time.sleep(service_delay)

                                status_code = 200
                            else:
                                status_code = 503
                        else:
                            status_code = 503
                    else:
                        status_code = 429

                    processing_time = (time.time() - request_start) * 1000

                    thread_results.append(
                        {
                            "thread_id": thread_id,
                            "request_id": request.id,
                            "status_code": status_code,
                            "processing_time_ms": processing_time,
                            "rate_limited": not rate_limit_allowed,
                        }
                    )

                except Exception as e:
                    errors.append(f"Thread {thread_id}, Request {i}: {str(e)}")

            results.extend(thread_results)

        # 启动并发线程
        start_time = time.time()
        threads = []

        for i in range(num_threads):
            thread = threading.Thread(target=worker_thread, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        total_time = time.time() - start_time

        # 验证结果
        assert len(errors) == 0, f"Errors occurred: {errors[:10]}"  # 只显示前10个错误

        total_requests = num_threads * requests_per_thread
        assert len(results) == total_requests

        # 分析性能指标
        successful_requests = [r for r in results if r["status_code"] == 200]
        rate_limited_requests = [r for r in results if r["rate_limited"]]

        # 计算吞吐量
        throughput = len(successful_requests) / total_time

        # 计算延迟统计
        processing_times = [r["processing_time_ms"] for r in successful_requests]

        if processing_times:
            avg_latency = sum(processing_times) / len(processing_times)
            p95_latency = sorted(processing_times)[int(len(processing_times) * 0.95)]
            p99_latency = sorted(processing_times)[int(len(processing_times) * 0.99)]

            # 性能断言
            assert throughput > 100, f"Throughput too low: {throughput} req/s"
            assert avg_latency < 50, f"Average latency too high: {avg_latency}ms"
            assert p95_latency < 100, f"P95 latency too high: {p95_latency}ms"
            assert p99_latency < 200, f"P99 latency too high: {p99_latency}ms"

        # 验证限流效果
        # 全局限流是100请求/分钟，在高并发下应该有一些请求被限流
        if len(rate_limited_requests) > 0:
            rate_limit_ratio = len(rate_limited_requests) / total_requests
            # 限流比例应该合理（不能太高，否则说明限流过于严格）
            assert rate_limit_ratio < 0.5, f"Too many requests rate limited: {rate_limit_ratio}"

        print("Performance test results:")
        print(f"  Total requests: {total_requests}")
        print(f"  Successful requests: {len(successful_requests)}")
        print(f"  Rate limited requests: {len(rate_limited_requests)}")
        print(f"  Throughput: {throughput:.2f} req/s")
        if processing_times:
            print(f"  Average latency: {avg_latency:.2f}ms")
            print(f"  P95 latency: {p95_latency:.2f}ms")
            print(f"  P99 latency: {p99_latency:.2f}ms")


if __name__ == "__main__":
    pytest.main([__file__])
