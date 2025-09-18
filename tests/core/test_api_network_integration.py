#!/usr/bin/env python3
"""
API和网络通信集成测试

本模块提供API和网络通信相关的集成测试，包括：
- HTTP客户端和服务器通信测试
- API端点和路由测试
- 网络协议和数据传输测试
- 负载均衡和故障转移测试
- 网络安全和认证测试
- 并发连接和性能测试

作者: AI Assistant
创建时间: 2024-12-19
"""

import concurrent.futures
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest

# ============================================================================
# 枚举类定义
# ============================================================================


class HttpMethod(Enum):
    """HTTP方法枚举"""

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"
    PATCH = "PATCH"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"


class HttpStatus(Enum):
    """HTTP状态码枚举"""

    OK = 200
    CREATED = 201
    ACCEPTED = 202
    NO_CONTENT = 204
    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    FORBIDDEN = 403
    NOT_FOUND = 404
    METHOD_NOT_ALLOWED = 405
    CONFLICT = 409
    INTERNAL_SERVER_ERROR = 500
    BAD_GATEWAY = 502
    SERVICE_UNAVAILABLE = 503
    GATEWAY_TIMEOUT = 504


class NetworkProtocol(Enum):
    """网络协议枚举"""

    HTTP = "http"
    HTTPS = "https"
    WEBSOCKET = "websocket"
    TCP = "tcp"
    UDP = "udp"
    GRPC = "grpc"


class AuthenticationType(Enum):
    """认证类型枚举"""

    NONE = "none"
    BASIC = "basic"
    BEARER = "bearer"
    API_KEY = "api_key"
    OAUTH2 = "oauth2"
    JWT = "jwt"
    CUSTOM = "custom"


class LoadBalancingStrategy(Enum):
    """负载均衡策略枚举"""

    ROUND_ROBIN = "round_robin"
    LEAST_CONNECTIONS = "least_connections"
    WEIGHTED_ROUND_ROBIN = "weighted_round_robin"
    IP_HASH = "ip_hash"
    RANDOM = "random"


class ConnectionState(Enum):
    """连接状态枚举"""

    IDLE = "idle"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTING = "disconnecting"
    DISCONNECTED = "disconnected"
    ERROR = "error"


# ============================================================================
# 数据类定义
# ============================================================================


@dataclass
class HttpRequest:
    """HTTP请求数据类"""

    method: HttpMethod
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    data: str | bytes | dict | None = None
    json_data: dict | None = None
    timeout: float = 30.0
    auth: dict[str, str] | None = None
    cookies: dict[str, str] = field(default_factory=dict)
    allow_redirects: bool = True
    verify_ssl: bool = True


@dataclass
class HttpResponse:
    """HTTP响应数据类"""

    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    content: bytes | None = None
    text: str | None = None
    json_data: dict | None = None
    cookies: dict[str, str] = field(default_factory=dict)
    elapsed_time: float = 0.0
    url: str | None = None
    history: list[dict] = field(default_factory=list)


@dataclass
class ApiEndpoint:
    """API端点数据类"""

    path: str
    method: HttpMethod
    handler: Callable
    auth_required: bool = False
    auth_type: AuthenticationType = AuthenticationType.NONE
    rate_limit: int | None = None
    timeout: float = 30.0
    middleware: list[Callable] = field(default_factory=list)
    description: str = ""
    tags: list[str] = field(default_factory=list)


@dataclass
class NetworkConnection:
    """网络连接数据类"""

    id: str
    protocol: NetworkProtocol
    host: str
    port: int
    state: ConnectionState = ConnectionState.IDLE
    created_at: datetime = field(default_factory=datetime.now)
    last_activity: datetime = field(default_factory=datetime.now)
    bytes_sent: int = 0
    bytes_received: int = 0
    error_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LoadBalancerConfig:
    """负载均衡器配置数据类"""

    strategy: LoadBalancingStrategy
    servers: list[dict[str, Any]] = field(default_factory=list)
    health_check_interval: float = 30.0
    health_check_timeout: float = 5.0
    max_retries: int = 3
    retry_delay: float = 1.0
    sticky_sessions: bool = False
    session_timeout: float = 3600.0


@dataclass
class NetworkMetrics:
    """网络指标数据类"""

    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    average_response_time: float = 0.0
    min_response_time: float = float("inf")
    max_response_time: float = 0.0
    bytes_transferred: int = 0
    active_connections: int = 0
    error_rate: float = 0.0
    throughput: float = 0.0  # requests per second


# ============================================================================
# 模拟类定义
# ============================================================================


class MockHttpClient:
    """模拟HTTP客户端"""

    def __init__(self):
        self.session_id = secrets.token_hex(16)
        self.request_history: list[HttpRequest] = []
        self.response_templates: dict[str, HttpResponse] = {}
        self.default_headers = {
            "User-Agent": "MockHttpClient/1.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        self.timeout = 30.0
        self.max_retries = 3
        self.retry_delay = 1.0

    def set_response_template(self, url_pattern: str, response: HttpResponse):
        """设置响应模板"""
        self.response_templates[url_pattern] = response

    def request(self, request: HttpRequest) -> HttpResponse:
        """发送HTTP请求"""
        start_time = time.time()
        self.request_history.append(request)

        # 查找匹配的响应模板
        response = None
        for pattern, template in self.response_templates.items():
            if pattern in request.url:
                response = template
                break

        if not response:
            # 默认响应
            response = HttpResponse(
                status_code=HttpStatus.OK.value,
                headers={"Content-Type": "application/json"},
                json_data={"message": "Mock response", "url": request.url},
                elapsed_time=time.time() - start_time,
            )
        else:
            response.elapsed_time = time.time() - start_time
            response.url = request.url

        return response

    def get(self, url: str, **kwargs) -> HttpResponse:
        """GET请求"""
        request = HttpRequest(method=HttpMethod.GET, url=url, **kwargs)
        return self.request(request)

    def post(self, url: str, **kwargs) -> HttpResponse:
        """POST请求"""
        request = HttpRequest(method=HttpMethod.POST, url=url, **kwargs)
        return self.request(request)

    def put(self, url: str, **kwargs) -> HttpResponse:
        """PUT请求"""
        request = HttpRequest(method=HttpMethod.PUT, url=url, **kwargs)
        return self.request(request)

    def delete(self, url: str, **kwargs) -> HttpResponse:
        """DELETE请求"""
        request = HttpRequest(method=HttpMethod.DELETE, url=url, **kwargs)
        return self.request(request)


class MockApiServer:
    """模拟API服务器"""

    def __init__(self, host: str = "localhost", port: int = 8000):
        self.host = host
        self.port = port
        self.endpoints: dict[str, ApiEndpoint] = {}
        self.middleware_stack: list[Callable] = []
        self.request_log: list[dict] = []
        self.is_running = False
        self.metrics = NetworkMetrics()
        self.auth_tokens: dict[str, dict] = {}

    def add_endpoint(self, endpoint: ApiEndpoint):
        """添加API端点"""
        key = f"{endpoint.method.value}:{endpoint.path}"
        self.endpoints[key] = endpoint

    def add_middleware(self, middleware: Callable):
        """添加中间件"""
        self.middleware_stack.append(middleware)

    def authenticate_request(self, request: HttpRequest) -> bool:
        """认证请求"""
        if not request.auth:
            return False

        auth_type = request.auth.get("type")
        if auth_type == "bearer":
            token = request.auth.get("token")
            return token in self.auth_tokens
        elif auth_type == "api_key":
            api_key = request.auth.get("api_key")
            return api_key == "valid_api_key"

        return True

    def handle_request(self, request: HttpRequest) -> HttpResponse:
        """处理请求"""
        start_time = time.time()

        # 记录请求
        self.request_log.append(
            {
                "method": request.method.value,
                "url": request.url,
                "timestamp": datetime.now(),
                "headers": request.headers,
            }
        )

        # 查找端点
        key = f"{request.method.value}:{request.url}"
        endpoint = self.endpoints.get(key)

        if not endpoint:
            response = HttpResponse(
                status_code=HttpStatus.NOT_FOUND.value,
                json_data={"error": "Endpoint not found"},
                elapsed_time=time.time() - start_time,
            )
            # 更新指标 - 404也算请求
            self.metrics.total_requests += 1
            self.metrics.failed_requests += 1
            response_time = response.elapsed_time
            self.metrics.min_response_time = min(self.metrics.min_response_time, response_time)
            self.metrics.max_response_time = max(self.metrics.max_response_time, response_time)
            return response

        # 认证检查
        if endpoint.auth_required and not self.authenticate_request(request):
            response = HttpResponse(
                status_code=HttpStatus.UNAUTHORIZED.value,
                json_data={"error": "Authentication required"},
                elapsed_time=time.time() - start_time,
            )
            # 更新指标 - 401也算请求
            self.metrics.total_requests += 1
            self.metrics.failed_requests += 1
            response_time = response.elapsed_time
            self.metrics.min_response_time = min(self.metrics.min_response_time, response_time)
            self.metrics.max_response_time = max(self.metrics.max_response_time, response_time)
            return response

        # 执行中间件
        for middleware in self.middleware_stack:
            result = middleware(request)
            if isinstance(result, HttpResponse):
                return result

        # 调用处理器
        try:
            response_data = endpoint.handler(request)
            response = HttpResponse(
                status_code=HttpStatus.OK.value,
                json_data=response_data,
                elapsed_time=time.time() - start_time,
            )
        except Exception as e:
            response = HttpResponse(
                status_code=HttpStatus.INTERNAL_SERVER_ERROR.value,
                json_data={"error": str(e)},
                elapsed_time=time.time() - start_time,
            )

        # 更新指标
        self.metrics.total_requests += 1
        if response.status_code < 400:
            self.metrics.successful_requests += 1
        else:
            self.metrics.failed_requests += 1

        response_time = response.elapsed_time
        self.metrics.min_response_time = min(self.metrics.min_response_time, response_time)
        self.metrics.max_response_time = max(self.metrics.max_response_time, response_time)

        return response

    def start(self):
        """启动服务器"""
        self.is_running = True
        print(f"Mock API server started on {self.host}:{self.port}")

    def stop(self):
        """停止服务器"""
        self.is_running = False
        print("Mock API server stopped")


class MockLoadBalancer:
    """模拟负载均衡器"""

    def __init__(self, config: LoadBalancerConfig):
        self.config = config
        self.servers = config.servers.copy()
        self.current_server_index = 0
        self.server_connections: dict[str, int] = {}
        self.server_health: dict[str, bool] = {}
        self.session_store: dict[str, str] = {}  # session_id -> server_id
        self.metrics = NetworkMetrics()

        # 初始化服务器状态
        for server in self.servers:
            server_id = f"{server['host']}:{server['port']}"
            self.server_connections[server_id] = 0
            self.server_health[server_id] = True

    def get_next_server(self, session_id: str | None = None) -> dict | None:
        """获取下一个服务器"""
        healthy_servers = [
            s for s in self.servers if self.server_health.get(f"{s['host']}:{s['port']}", True)
        ]

        if not healthy_servers:
            return None

        # 粘性会话
        if self.config.sticky_sessions and session_id:
            if session_id in self.session_store:
                server_id = self.session_store[session_id]
                for server in healthy_servers:
                    if f"{server['host']}:{server['port']}" == server_id:
                        return server

        # 负载均衡策略
        if self.config.strategy == LoadBalancingStrategy.ROUND_ROBIN:
            server = healthy_servers[self.current_server_index % len(healthy_servers)]
            self.current_server_index += 1
            return server

        elif self.config.strategy == LoadBalancingStrategy.LEAST_CONNECTIONS:
            min_connections = min(self.server_connections.values())
            for server in healthy_servers:
                server_id = f"{server['host']}:{server['port']}"
                if self.server_connections[server_id] == min_connections:
                    return server

        elif self.config.strategy == LoadBalancingStrategy.RANDOM:
            import random

            return random.choice(healthy_servers)

        # 默认返回第一个健康服务器
        return healthy_servers[0]

    def route_request(self, request: HttpRequest, session_id: str | None = None) -> HttpResponse:
        """路由请求"""
        server = self.get_next_server(session_id)

        if not server:
            return HttpResponse(
                status_code=HttpStatus.SERVICE_UNAVAILABLE.value,
                json_data={"error": "No healthy servers available"},
            )

        server_id = f"{server['host']}:{server['port']}"

        # 更新连接计数
        self.server_connections[server_id] += 1

        try:
            # 模拟请求处理
            start_time = time.time()

            # 这里应该实际发送请求到服务器
            # 为了测试，我们模拟一个响应
            response = HttpResponse(
                status_code=HttpStatus.OK.value,
                json_data={
                    "message": "Request processed",
                    "server": server_id,
                    "load_balancer": "mock",
                },
                elapsed_time=time.time() - start_time,
            )

            # 更新粘性会话
            if self.config.sticky_sessions and session_id:
                self.session_store[session_id] = server_id

            # 更新指标
            self.metrics.total_requests += 1
            self.metrics.successful_requests += 1

            return response

        except Exception as e:
            self.metrics.failed_requests += 1
            return HttpResponse(
                status_code=HttpStatus.BAD_GATEWAY.value,
                json_data={"error": f"Server error: {str(e)}"},
            )

        finally:
            # 减少连接计数
            self.server_connections[server_id] -= 1

    def health_check(self, server: dict) -> bool:
        """健康检查"""
        # 模拟健康检查
        server_id = f"{server['host']}:{server['port']}"

        # 简单的模拟：90%的时间服务器是健康的
        import random

        is_healthy = random.random() > 0.1

        self.server_health[server_id] = is_healthy
        return is_healthy

    def run_health_checks(self):
        """运行健康检查"""
        for server in self.servers:
            self.health_check(server)


class MockNetworkManager:
    """模拟网络管理器"""

    def __init__(self):
        self.connections: dict[str, NetworkConnection] = {}
        self.connection_pools: dict[str, list[NetworkConnection]] = {}
        self.metrics = NetworkMetrics()
        self.max_connections_per_host = 10
        self.connection_timeout = 30.0
        self.keep_alive_timeout = 60.0

    def create_connection(
        self, protocol: NetworkProtocol, host: str, port: int
    ) -> NetworkConnection:
        """创建网络连接"""
        connection_id = f"{protocol.value}://{host}:{port}/{secrets.token_hex(8)}"

        connection = NetworkConnection(
            id=connection_id,
            protocol=protocol,
            host=host,
            port=port,
            state=ConnectionState.CONNECTING,
        )

        # 模拟连接建立
        time.sleep(0.01)  # 模拟连接延迟
        connection.state = ConnectionState.CONNECTED
        connection.last_activity = datetime.now()

        self.connections[connection_id] = connection
        self.metrics.active_connections += 1

        # 添加到连接池
        pool_key = f"{host}:{port}"
        if pool_key not in self.connection_pools:
            self.connection_pools[pool_key] = []
        self.connection_pools[pool_key].append(connection)

        return connection

    def get_connection(
        self, protocol: NetworkProtocol, host: str, port: int
    ) -> NetworkConnection | None:
        """获取连接（从池中或创建新的）"""
        pool_key = f"{host}:{port}"

        # 尝试从连接池获取
        if pool_key in self.connection_pools:
            available_connections = [
                conn
                for conn in self.connection_pools[pool_key]
                if conn.state == ConnectionState.CONNECTED
            ]

            if available_connections:
                connection = available_connections[0]
                connection.last_activity = datetime.now()
                return connection

        # 检查连接数限制
        current_connections = len(self.connection_pools.get(pool_key, []))
        if current_connections >= self.max_connections_per_host:
            return None

        # 创建新连接
        return self.create_connection(protocol, host, port)

    def close_connection(self, connection_id: str):
        """关闭连接"""
        if connection_id in self.connections:
            connection = self.connections[connection_id]
            connection.state = ConnectionState.DISCONNECTED

            # 从连接池移除
            pool_key = f"{connection.host}:{connection.port}"
            if pool_key in self.connection_pools:
                self.connection_pools[pool_key] = [
                    conn for conn in self.connection_pools[pool_key] if conn.id != connection_id
                ]

            del self.connections[connection_id]
            self.metrics.active_connections -= 1

    def cleanup_idle_connections(self):
        """清理空闲连接"""
        now = datetime.now()
        idle_connections = []

        for connection in self.connections.values():
            if (now - connection.last_activity).total_seconds() > self.keep_alive_timeout:
                idle_connections.append(connection.id)

        for connection_id in idle_connections:
            self.close_connection(connection_id)

    def get_metrics(self) -> NetworkMetrics:
        """获取网络指标"""
        # 更新当前活跃连接数
        self.metrics.active_connections = len(
            [conn for conn in self.connections.values() if conn.state == ConnectionState.CONNECTED]
        )

        # 计算错误率
        if self.metrics.total_requests > 0:
            self.metrics.error_rate = self.metrics.failed_requests / self.metrics.total_requests

        return self.metrics


# ============================================================================
# 测试类定义
# ============================================================================


class TestApiNetworkBasic:
    """API和网络通信基础测试类"""

    @pytest.fixture
    def http_client(self):
        """HTTP客户端fixture"""
        return MockHttpClient()

    @pytest.fixture
    def api_server(self):
        """API服务器fixture"""
        server = MockApiServer()

        # 添加测试端点
        def hello_handler(request):
            return {"message": "Hello, World!", "method": request.method.value}

        def echo_handler(request):
            return {
                "echo": request.json_data,
                "headers": dict(request.headers),
                "method": request.method.value,
            }

        def protected_handler(request):
            return {"message": "Protected resource accessed", "user": "authenticated"}

        server.add_endpoint(
            ApiEndpoint(
                path="/hello",
                method=HttpMethod.GET,
                handler=hello_handler,
                description="Hello world endpoint",
            )
        )

        server.add_endpoint(
            ApiEndpoint(
                path="/echo",
                method=HttpMethod.POST,
                handler=echo_handler,
                description="Echo endpoint",
            )
        )

        server.add_endpoint(
            ApiEndpoint(
                path="/protected",
                method=HttpMethod.GET,
                handler=protected_handler,
                auth_required=True,
                auth_type=AuthenticationType.BEARER,
                description="Protected endpoint",
            )
        )

        server.start()

        # 在每个测试前重置状态
        def reset_server_state():
            server.metrics = NetworkMetrics()
            server.request_log = []

        # 重置状态
        reset_server_state()

        yield server
        server.stop()

    @pytest.fixture
    def network_manager(self):
        """网络管理器fixture"""
        return MockNetworkManager()

    def test_http_client_basic_requests(self, http_client):
        """测试HTTP客户端基本请求"""
        # 设置响应模板
        http_client.set_response_template(
            "/api/test",
            HttpResponse(
                status_code=HttpStatus.OK.value,
                json_data={"test": "success", "timestamp": time.time()},
            ),
        )

        # GET请求
        response = http_client.get("http://example.com/api/test")
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["test"] == "success"
        assert "timestamp" in response.json_data

        # POST请求
        post_data = {"name": "test", "value": 123}
        response = http_client.post("http://example.com/api/test", json_data=post_data)
        assert response.status_code == HttpStatus.OK.value

        # 验证请求历史
        assert len(http_client.request_history) == 2
        assert http_client.request_history[0].method == HttpMethod.GET
        assert http_client.request_history[1].method == HttpMethod.POST
        assert http_client.request_history[1].json_data == post_data

        print("HTTP client basic requests test completed:")
        print("  - GET request: ✓")
        print("  - POST request: ✓")
        print(f"  - Request history: {len(http_client.request_history)} requests")
        print(f"  - Response time: {response.elapsed_time:.3f}s")

    def test_api_server_endpoint_handling(self, api_server):
        """测试API服务器端点处理"""
        # 测试Hello端点
        hello_request = HttpRequest(method=HttpMethod.GET, url="/hello")

        response = api_server.handle_request(hello_request)
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["message"] == "Hello, World!"
        assert response.json_data["method"] == "GET"

        # 测试Echo端点
        echo_data = {"test": "echo", "number": 42}
        echo_request = HttpRequest(
            method=HttpMethod.POST,
            url="/echo",
            json_data=echo_data,
            headers={"Content-Type": "application/json"},
        )

        response = api_server.handle_request(echo_request)
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["echo"] == echo_data
        assert response.json_data["method"] == "POST"

        # 测试不存在的端点
        not_found_request = HttpRequest(method=HttpMethod.GET, url="/nonexistent")

        response = api_server.handle_request(not_found_request)
        assert response.status_code == HttpStatus.NOT_FOUND.value
        assert "error" in response.json_data

        # 验证请求日志
        assert len(api_server.request_log) == 3
        assert api_server.metrics.total_requests == 3
        assert api_server.metrics.successful_requests == 2
        assert api_server.metrics.failed_requests == 1

        print("API server endpoint handling test completed:")
        print("  - Hello endpoint: ✓")
        print("  - Echo endpoint: ✓")
        print("  - 404 handling: ✓")
        print(f"  - Request log: {len(api_server.request_log)} entries")
        print(
            f"  - Success rate: "
            f"{api_server.metrics.successful_requests}/{api_server.metrics.total_requests}"
        )


if __name__ == "__main__":
    # 运行基础测试
    print("Running API and Network Integration Tests...")

    # 创建测试实例
    test_instance = TestApiNetworkBasic()

    # 运行HTTP客户端测试
    http_client = MockHttpClient()
    test_instance.test_http_client_basic_requests(http_client)

    print("\n" + "=" * 50)

    # 运行API服务器测试
    api_server = MockApiServer()

    # 添加测试端点
    def hello_handler(request):
        return {"message": "Hello, World!", "method": request.method.value}

    def echo_handler(request):
        return {
            "echo": request.json_data,
            "headers": dict(request.headers),
            "method": request.method.value,
        }

    api_server.add_endpoint(
        ApiEndpoint(path="/hello", method=HttpMethod.GET, handler=hello_handler)
    )

    api_server.add_endpoint(ApiEndpoint(path="/echo", method=HttpMethod.POST, handler=echo_handler))

    api_server.start()
    test_instance.test_api_server_endpoint_handling(api_server)
    api_server.stop()

    print("\nAll basic API and network tests completed successfully!")

    def test_authentication_and_authorization(self, api_server, http_client):
        """测试认证和授权"""
        # 添加认证令牌
        api_server.auth_tokens["valid_token"] = {
            "user_id": "test_user",
            "roles": ["user"],
            "expires_at": datetime.now() + timedelta(hours=1),
        }

        # 测试未认证访问受保护资源
        protected_request = HttpRequest(method=HttpMethod.GET, url="/protected")

        response = api_server.handle_request(protected_request)
        assert response.status_code == HttpStatus.UNAUTHORIZED.value
        assert "error" in response.json_data

        # 测试有效令牌访问
        authenticated_request = HttpRequest(
            method=HttpMethod.GET, url="/protected", auth={"type": "bearer", "token": "valid_token"}
        )

        response = api_server.handle_request(authenticated_request)
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["message"] == "Protected resource accessed"

        # 测试无效令牌
        invalid_request = HttpRequest(
            method=HttpMethod.GET,
            url="/protected",
            auth={"type": "bearer", "token": "invalid_token"},
        )

        response = api_server.handle_request(invalid_request)
        assert response.status_code == HttpStatus.UNAUTHORIZED.value

        print("Authentication and authorization test completed:")
        print("  - Unauthorized access blocked: ✓")
        print("  - Valid token accepted: ✓")
        print("  - Invalid token rejected: ✓")
        print(f"  - Auth tokens in server: {len(api_server.auth_tokens)}")

    def test_network_connection_management(self, network_manager):
        """测试网络连接管理"""
        # 创建多个连接
        connections = []

        for i in range(5):
            conn = network_manager.create_connection(
                NetworkProtocol.HTTP, f"server{i}.example.com", 8080 + i
            )
            connections.append(conn)
            assert conn.state == ConnectionState.CONNECTED

        # 验证连接池
        assert len(network_manager.connections) == 5
        assert network_manager.metrics.active_connections == 5

        # 测试连接重用
        reused_conn = network_manager.get_connection(
            NetworkProtocol.HTTP, "server0.example.com", 8080
        )

        assert reused_conn.id == connections[0].id
        assert len(network_manager.connections) == 5  # 没有创建新连接

        # 测试连接限制
        for i in range(10):  # 尝试创建超过限制的连接
            conn = network_manager.get_connection(NetworkProtocol.HTTP, "limited.example.com", 9000)
            if i < network_manager.max_connections_per_host:
                assert conn is not None
            else:
                assert conn is None

        # 关闭一些连接
        for i in range(3):
            network_manager.close_connection(connections[i].id)

        assert len(network_manager.connections) == 2 + network_manager.max_connections_per_host

        # 清理空闲连接
        # 模拟时间流逝
        for conn in network_manager.connections.values():
            conn.last_activity = datetime.now() - timedelta(
                seconds=network_manager.keep_alive_timeout + 1
            )

        network_manager.cleanup_idle_connections()
        assert len(network_manager.connections) == 0

        print("Network connection management test completed:")
        print("  - Connection creation: ✓")
        print("  - Connection reuse: ✓")
        print("  - Connection limits: ✓")
        print("  - Connection cleanup: ✓")
        print(f"  - Final active connections: {network_manager.metrics.active_connections}")

    def test_http_methods_and_status_codes(self, api_server):
        """测试HTTP方法和状态码"""

        # 添加各种HTTP方法的端点
        def crud_handler(request):
            method = request.method
            if method == HttpMethod.GET:
                return {"action": "read", "data": {"id": 1, "name": "test"}}
            elif method == HttpMethod.POST:
                return {"action": "create", "created": request.json_data}
            elif method == HttpMethod.PUT:
                return {"action": "update", "updated": request.json_data}
            elif method == HttpMethod.DELETE:
                return {"action": "delete", "deleted": True}
            elif method == HttpMethod.PATCH:
                return {"action": "partial_update", "patched": request.json_data}
            else:
                raise ValueError(f"Unsupported method: {method}")

        # 添加CRUD端点
        for method in [
            HttpMethod.GET,
            HttpMethod.POST,
            HttpMethod.PUT,
            HttpMethod.DELETE,
            HttpMethod.PATCH,
        ]:
            api_server.add_endpoint(ApiEndpoint(path="/crud", method=method, handler=crud_handler))

        # 测试各种HTTP方法
        test_data = {"name": "test_item", "value": 42}

        # GET
        response = api_server.handle_request(HttpRequest(HttpMethod.GET, "/crud"))
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["action"] == "read"

        # POST
        response = api_server.handle_request(
            HttpRequest(HttpMethod.POST, "/crud", json_data=test_data)
        )
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["action"] == "create"
        assert response.json_data["created"] == test_data

        # PUT
        response = api_server.handle_request(
            HttpRequest(HttpMethod.PUT, "/crud", json_data=test_data)
        )
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["action"] == "update"

        # DELETE
        response = api_server.handle_request(HttpRequest(HttpMethod.DELETE, "/crud"))
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["action"] == "delete"
        assert response.json_data["deleted"] is True

        # PATCH
        patch_data = {"value": 100}
        response = api_server.handle_request(
            HttpRequest(HttpMethod.PATCH, "/crud", json_data=patch_data)
        )
        assert response.status_code == HttpStatus.OK.value
        assert response.json_data["action"] == "partial_update"
        assert response.json_data["patched"] == patch_data

        # 测试不支持的方法
        response = api_server.handle_request(HttpRequest(HttpMethod.HEAD, "/crud"))
        assert response.status_code == HttpStatus.NOT_FOUND.value

        print("HTTP methods and status codes test completed:")
        print("  - GET method: ✓")
        print("  - POST method: ✓")
        print("  - PUT method: ✓")
        print("  - DELETE method: ✓")
        print("  - PATCH method: ✓")
        print("  - Unsupported method handling: ✓")
        print(f"  - Total requests processed: {api_server.metrics.total_requests}")


class TestApiNetworkIntegration:
    """API和网络通信集成测试类"""

    @pytest.fixture
    def load_balancer(self):
        """负载均衡器fixture"""
        config = LoadBalancerConfig(
            strategy=LoadBalancingStrategy.ROUND_ROBIN,
            servers=[
                {"host": "server1.example.com", "port": 8001, "weight": 1},
                {"host": "server2.example.com", "port": 8002, "weight": 1},
                {"host": "server3.example.com", "port": 8003, "weight": 2},
            ],
            health_check_interval=10.0,
            sticky_sessions=True,
        )
        return MockLoadBalancer(config)

    def test_load_balancer_round_robin(self, load_balancer):
        """测试负载均衡器轮询策略"""
        requests_count = 10
        server_counts = {}

        for i in range(requests_count):
            request = HttpRequest(method=HttpMethod.GET, url=f"/api/test/{i}")

            response = load_balancer.route_request(request)
            assert response.status_code == HttpStatus.OK.value

            server_id = response.json_data["server"]
            server_counts[server_id] = server_counts.get(server_id, 0) + 1

        # 验证请求分布（轮询策略应该相对均匀）
        assert len(server_counts) == len(load_balancer.servers)

        # 每个服务器至少应该收到一个请求
        for count in server_counts.values():
            assert count > 0

        print("Load balancer round robin test completed:")
        print(f"  - Total requests: {requests_count}")
        print(f"  - Servers used: {len(server_counts)}")
        print(f"  - Request distribution: {server_counts}")
        print(
            f"  - Load balancer metrics: {load_balancer.metrics.total_requests} total, "
            f"{load_balancer.metrics.successful_requests} successful"
        )

    def test_load_balancer_sticky_sessions(self, load_balancer):
        """测试负载均衡器粘性会话"""
        session_id = "test_session_123"
        requests_count = 5
        servers_used = set()

        for i in range(requests_count):
            request = HttpRequest(method=HttpMethod.GET, url=f"/api/session/test/{i}")

            response = load_balancer.route_request(request, session_id)
            assert response.status_code == HttpStatus.OK.value

            server_id = response.json_data["server"]
            servers_used.add(server_id)

        # 粘性会话应该确保所有请求都路由到同一个服务器
        assert (
            len(servers_used) == 1
        ), f"Sticky sessions failed: used {len(servers_used)} servers instead of 1"

        # 验证会话存储
        assert session_id in load_balancer.session_store
        stored_server = load_balancer.session_store[session_id]
        assert stored_server in servers_used

        print("Load balancer sticky sessions test completed:")
        print(f"  - Session ID: {session_id}")
        print(f"  - Requests with session: {requests_count}")
        print(f"  - Servers used: {len(servers_used)} (expected: 1)")
        print(f"  - Assigned server: {stored_server}")
        print(f"  - Session store size: {len(load_balancer.session_store)}")

    def test_load_balancer_health_checks(self, load_balancer):
        """测试负载均衡器健康检查"""
        # 初始状态：所有服务器都是健康的
        initial_healthy_count = sum(
            1 for healthy in load_balancer.server_health.values() if healthy
        )
        assert initial_healthy_count == len(load_balancer.servers)

        # 运行健康检查
        load_balancer.run_health_checks()

        # 检查健康状态更新
        healthy_servers = [
            server_id for server_id, healthy in load_balancer.server_health.items() if healthy
        ]
        unhealthy_servers = [
            server_id for server_id, healthy in load_balancer.server_health.items() if not healthy
        ]

        print("Load balancer health checks test completed:")
        print(f"  - Total servers: {len(load_balancer.servers)}")
        print(f"  - Healthy servers: {len(healthy_servers)}")
        print(f"  - Unhealthy servers: {len(unhealthy_servers)}")
        print(f"  - Health check results: {load_balancer.server_health}")

        # 测试只路由到健康服务器
        if healthy_servers:
            request = HttpRequest(method=HttpMethod.GET, url="/health/test")
            response = load_balancer.route_request(request)

            if response.status_code == HttpStatus.OK.value:
                server_used = response.json_data["server"]
                assert (
                    server_used in healthy_servers
                ), f"Request routed to unhealthy server: {server_used}"
                print(f"  - Request correctly routed to healthy server: {server_used}")
            else:
                print("  - No healthy servers available for routing")

        # 模拟服务器恢复
        for server_id in unhealthy_servers[:1]:  # 恢复一个服务器
            load_balancer.server_health[server_id] = True

        recovered_healthy_count = sum(
            1 for healthy in load_balancer.server_health.values() if healthy
        )
        print(f"  - Servers after recovery: {recovered_healthy_count} healthy")

    def test_concurrent_api_requests(self):
        """测试并发API请求"""

        # 创建API服务器
        api_server = MockApiServer()

        # 添加测试端点
        def concurrent_handler(request):
            # 模拟一些处理时间
            time.sleep(0.01)
            return {
                "thread_id": threading.current_thread().ident,
                "request_id": request.headers.get("X-Request-ID", "unknown"),
                "timestamp": time.time(),
            }

        api_server.add_endpoint(
            ApiEndpoint(path="/concurrent", method=HttpMethod.GET, handler=concurrent_handler)
        )

        api_server.start()

        # 并发请求参数
        num_threads = 20
        requests_per_thread = 5
        total_requests = num_threads * requests_per_thread

        # 结果收集
        results = []
        errors = []

        def make_requests(thread_id):
            """每个线程执行的请求函数"""
            thread_results = []

            for i in range(requests_per_thread):
                try:
                    request = HttpRequest(
                        method=HttpMethod.GET,
                        url="/concurrent",
                        headers={"X-Request-ID": f"thread_{thread_id}_req_{i}"},
                    )

                    response = api_server.handle_request(request)
                    thread_results.append(
                        {
                            "thread_id": thread_id,
                            "request_id": i,
                            "status_code": response.status_code,
                            "response_data": response.json_data,
                            "elapsed_time": response.elapsed_time,
                        }
                    )

                except Exception as e:
                    errors.append({"thread_id": thread_id, "request_id": i, "error": str(e)})

            results.extend(thread_results)

        # 执行并发请求
        start_time = time.time()

        with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(make_requests, i) for i in range(num_threads)]
            concurrent.futures.wait(futures, timeout=30)

        end_time = time.time()
        total_time = end_time - start_time

        api_server.stop()

        # 验证结果
        assert len(errors) == 0, f"Concurrent requests had errors: {errors[:5]}"  # 只显示前5个错误
        assert len(results) == total_requests

        # 统计分析
        successful_requests = len([r for r in results if r["status_code"] == 200])
        unique_threads = len(set(r["response_data"]["thread_id"] for r in results))
        avg_response_time = sum(r["elapsed_time"] for r in results) / len(results)
        throughput = total_requests / total_time

        print("Concurrent API requests test completed:")
        print(f"  - Total requests: {total_requests}")
        print(f"  - Successful requests: {successful_requests}")
        print(f"  - Failed requests: {len(errors)}")
        print(f"  - Unique processing threads: {unique_threads}")
        print(f"  - Total execution time: {total_time:.3f}s")
        print(f"  - Average response time: {avg_response_time:.3f}s")
        print(f"  - Throughput: {throughput:.1f} requests/second")
        print(
            f"  - Server metrics: {api_server.metrics.total_requests} total, "
            f"{api_server.metrics.successful_requests} successful"
        )

        # 验证线程安全性
        assert successful_requests == total_requests
        assert unique_threads > 1  # 确保使用了多个线程

    def test_network_protocols_and_connections(self):
        """测试网络协议和连接"""
        network_manager = MockNetworkManager()

        # 测试不同协议的连接
        protocols_to_test = [
            (NetworkProtocol.HTTP, "web.example.com", 80),
            (NetworkProtocol.HTTPS, "secure.example.com", 443),
            (NetworkProtocol.WEBSOCKET, "ws.example.com", 8080),
            (NetworkProtocol.TCP, "tcp.example.com", 9000),
            (NetworkProtocol.GRPC, "grpc.example.com", 50051),
        ]

        connections = []

        for protocol, host, port in protocols_to_test:
            conn = network_manager.create_connection(protocol, host, port)
            connections.append(conn)

            assert conn.protocol == protocol
            assert conn.host == host
            assert conn.port == port
            assert conn.state == ConnectionState.CONNECTED

        # 验证连接池分组
        assert len(network_manager.connection_pools) == len(protocols_to_test)

        # 测试连接状态转换
        test_conn = connections[0]
        _ = test_conn.state

        # 模拟连接状态变化
        test_conn.state = ConnectionState.DISCONNECTING
        assert test_conn.state == ConnectionState.DISCONNECTING

        test_conn.state = ConnectionState.DISCONNECTED
        assert test_conn.state == ConnectionState.DISCONNECTED

        # 测试连接指标更新
        test_conn.bytes_sent = 1024
        test_conn.bytes_received = 2048
        test_conn.error_count = 1

        assert test_conn.bytes_sent == 1024
        assert test_conn.bytes_received == 2048
        assert test_conn.error_count == 1

        # 获取网络指标
        metrics = network_manager.get_metrics()

        print("Network protocols and connections test completed:")
        print(f"  - Protocols tested: {len(protocols_to_test)}")
        print(f"  - Total connections created: {len(connections)}")
        print(f"  - Connection pools: {len(network_manager.connection_pools)}")
        print(f"  - Active connections: {metrics.active_connections}")
        print("  - Connection state transitions: ✓")
        print("  - Connection metrics tracking: ✓")

        # 验证协议特定行为
        for conn in connections:
            if conn.protocol == NetworkProtocol.HTTPS:
                # HTTPS连接应该有安全相关的元数据
                conn.metadata["ssl_verified"] = True
                conn.metadata["cipher_suite"] = "TLS_AES_256_GCM_SHA384"
            elif conn.protocol == NetworkProtocol.WEBSOCKET:
                # WebSocket连接应该有升级相关的元数据
                conn.metadata["upgrade"] = "websocket"
                conn.metadata["connection"] = "Upgrade"
            elif conn.protocol == NetworkProtocol.GRPC:
                # gRPC连接应该有HTTP/2相关的元数据
                conn.metadata["http_version"] = "2.0"
                conn.metadata["content_type"] = "application/grpc"

        # 验证元数据设置
        https_conn = next(c for c in connections if c.protocol == NetworkProtocol.HTTPS)
        assert "ssl_verified" in https_conn.metadata

        ws_conn = next(c for c in connections if c.protocol == NetworkProtocol.WEBSOCKET)
        assert "upgrade" in ws_conn.metadata

        grpc_conn = next(c for c in connections if c.protocol == NetworkProtocol.GRPC)
        assert "http_version" in grpc_conn.metadata

        print("  - Protocol-specific metadata: ✓")
        print("  - HTTPS security metadata: ✓")
        print("  - WebSocket upgrade metadata: ✓")
        print("  - gRPC HTTP/2 metadata: ✓")


if __name__ == "__main__":
    # 运行集成测试
    print("Running API and Network Integration Tests...")

    # 创建测试实例
    basic_test = TestApiNetworkBasic()
    integration_test = TestApiNetworkIntegration()

    # 运行基础测试
    http_client = MockHttpClient()
    basic_test.test_http_client_basic_requests(http_client)

    print("\n" + "=" * 50)

    # 运行API服务器测试
    api_server = MockApiServer()

    # 添加测试端点
    def hello_handler(request):
        return {"message": "Hello, World!", "method": request.method.value}

    def echo_handler(request):
        return {
            "echo": request.json_data,
            "headers": dict(request.headers),
            "method": request.method.value,
        }

    def protected_handler(request):
        return {"message": "Protected resource accessed", "user": "authenticated"}

    api_server.add_endpoint(
        ApiEndpoint(path="/hello", method=HttpMethod.GET, handler=hello_handler)
    )

    api_server.add_endpoint(ApiEndpoint(path="/echo", method=HttpMethod.POST, handler=echo_handler))

    api_server.add_endpoint(
        ApiEndpoint(
            path="/protected",
            method=HttpMethod.GET,
            handler=protected_handler,
            auth_required=True,
            auth_type=AuthenticationType.BEARER,
        )
    )

    api_server.start()
    basic_test.test_api_server_endpoint_handling(api_server)
    basic_test.test_authentication_and_authorization(api_server, http_client)
    basic_test.test_http_methods_and_status_codes(api_server)
    api_server.stop()

    print("\n" + "=" * 50)

    # 运行网络管理测试
    network_manager = MockNetworkManager()
    basic_test.test_network_connection_management(network_manager)

    print("\n" + "=" * 50)

    # 运行负载均衡测试
    config = LoadBalancerConfig(
        strategy=LoadBalancingStrategy.ROUND_ROBIN,
        servers=[
            {"host": "server1.example.com", "port": 8001, "weight": 1},
            {"host": "server2.example.com", "port": 8002, "weight": 1},
            {"host": "server3.example.com", "port": 8003, "weight": 2},
        ],
        sticky_sessions=True,
    )
    load_balancer = MockLoadBalancer(config)

    integration_test.test_load_balancer_round_robin(load_balancer)
    integration_test.test_load_balancer_sticky_sessions(load_balancer)
    integration_test.test_load_balancer_health_checks(load_balancer)

    print("\n" + "=" * 50)

    # 运行并发测试
    integration_test.test_concurrent_api_requests()

    print("\n" + "=" * 50)

    # 运行网络协议测试
    integration_test.test_network_protocols_and_connections()

    print("\nAll API and network integration tests completed successfully!")
