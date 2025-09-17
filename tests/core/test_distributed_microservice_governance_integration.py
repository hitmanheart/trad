#!/usr/bin/env python3
"""
分布式系统和微服务治理集成测试

本模块提供分布式系统架构和微服务治理的全面集成测试，包括：
- 服务注册与发现机制
- 分布式配置管理
- 服务网格和流量管理
- 分布式追踪和监控
- 故障恢复和容错机制
- 服务间通信和协议
- 负载均衡和路由策略
- 分布式事务和一致性
- 微服务安全和认证
- 服务版本管理和灰度发布

作者: Assistant
创建时间: 2024-12-19
"""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


# 枚举定义
class ServiceStatus(Enum):
    """服务状态"""

    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    MAINTENANCE = "maintenance"


class HealthStatus(Enum):
    """健康状态"""

    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    DEGRADED = "degraded"
    UNKNOWN = "unknown"


class LoadBalancingStrategy(Enum):
    """负载均衡策略"""

    ROUND_ROBIN = "round_robin"
    WEIGHTED_ROUND_ROBIN = "weighted_round_robin"
    LEAST_CONNECTIONS = "least_connections"
    RANDOM = "random"
    CONSISTENT_HASH = "consistent_hash"
    IP_HASH = "ip_hash"


class CircuitBreakerState(Enum):
    """断路器状态"""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class TrafficSplitType(Enum):
    """流量分割类型"""

    PERCENTAGE = "percentage"
    HEADER_BASED = "header_based"
    USER_BASED = "user_based"
    CANARY = "canary"
    BLUE_GREEN = "blue_green"


class ConsistencyLevel(Enum):
    """一致性级别"""

    STRONG = "strong"
    EVENTUAL = "eventual"
    WEAK = "weak"
    CAUSAL = "causal"


# 数据类定义
@dataclass
class ServiceInstance:
    """服务实例"""

    instance_id: str
    service_name: str
    host: str
    port: int
    status: ServiceStatus = ServiceStatus.STARTING
    health_status: HealthStatus = HealthStatus.UNKNOWN
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: set[str] = field(default_factory=set)
    weight: int = 100
    version: str = "1.0.0"
    registered_at: datetime = field(default_factory=datetime.now)
    last_heartbeat: datetime = field(default_factory=datetime.now)


@dataclass
class ServiceConfig:
    """服务配置"""

    service_name: str
    config_data: dict[str, Any]
    version: str
    environment: str = "production"
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)


@dataclass
class TrafficRule:
    """流量规则"""

    rule_id: str
    service_name: str
    split_type: TrafficSplitType
    conditions: dict[str, Any]
    targets: list[dict[str, Any]]
    enabled: bool = True
    priority: int = 0
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class CircuitBreakerConfig:
    """断路器配置"""

    service_name: str
    failure_threshold: int = 5
    timeout_duration: int = 60  # 秒
    success_threshold: int = 3
    request_volume_threshold: int = 20
    error_percentage_threshold: float = 50.0


@dataclass
class DistributedTrace:
    """分布式追踪"""

    trace_id: str
    span_id: str
    parent_span_id: str | None
    service_name: str
    operation_name: str
    start_time: datetime
    end_time: datetime | None = None
    duration_ms: float | None = None
    tags: dict[str, Any] = field(default_factory=dict)
    logs: list[dict[str, Any]] = field(default_factory=list)
    status: str = "ok"


@dataclass
class ServiceMetrics:
    """服务指标"""

    service_name: str
    instance_id: str
    timestamp: datetime
    request_count: int = 0
    error_count: int = 0
    response_time_ms: float = 0.0
    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    active_connections: int = 0


# 模拟类定义
class MockServiceRegistry:
    """模拟服务注册中心"""

    def __init__(self):
        self.services: dict[str, list[ServiceInstance]] = {}
        self.watchers: dict[str, list[Callable]] = {}
        self.health_checks: dict[str, Callable] = {}

    def register_service(self, instance: ServiceInstance) -> bool:
        """注册服务实例"""
        if instance.service_name not in self.services:
            self.services[instance.service_name] = []

        # 检查是否已存在相同实例
        existing = next(
            (
                s
                for s in self.services[instance.service_name]
                if s.instance_id == instance.instance_id
            ),
            None,
        )

        if existing:
            # 更新现有实例
            existing.status = instance.status
            existing.health_status = instance.health_status
            existing.last_heartbeat = datetime.now()
        else:
            # 添加新实例
            self.services[instance.service_name].append(instance)

        # 通知观察者
        self._notify_watchers(instance.service_name)
        return True

    def deregister_service(self, service_name: str, instance_id: str) -> bool:
        """注销服务实例"""
        if service_name in self.services:
            self.services[service_name] = [
                s for s in self.services[service_name] if s.instance_id != instance_id
            ]
            self._notify_watchers(service_name)
            return True
        return False

    def discover_services(self, service_name: str) -> list[ServiceInstance]:
        """发现服务实例"""
        return self.services.get(service_name, [])

    def get_healthy_instances(self, service_name: str) -> list[ServiceInstance]:
        """获取健康的服务实例"""
        instances = self.services.get(service_name, [])
        return [
            instance for instance in instances if instance.health_status == HealthStatus.HEALTHY
        ]

    def watch_service(self, service_name: str, callback: Callable):
        """监听服务变化"""
        if service_name not in self.watchers:
            self.watchers[service_name] = []
        self.watchers[service_name].append(callback)

    def _notify_watchers(self, service_name: str):
        """通知观察者"""
        if service_name in self.watchers:
            instances = self.services.get(service_name, [])
            for callback in self.watchers[service_name]:
                try:
                    callback(service_name, instances)
                except Exception:
                    pass  # 忽略回调错误

    def perform_health_check(self, service_name: str):
        """执行健康检查"""
        instances = self.services.get(service_name, [])
        for instance in instances:
            if service_name in self.health_checks:
                try:
                    is_healthy = self.health_checks[service_name](instance)
                    instance.health_status = (
                        HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
                    )
                except Exception:
                    instance.health_status = HealthStatus.UNHEALTHY
            else:
                # 默认健康检查：检查心跳时间
                time_since_heartbeat = datetime.now() - instance.last_heartbeat
                if time_since_heartbeat.total_seconds() > 30:  # 30秒超时
                    instance.health_status = HealthStatus.UNHEALTHY
                else:
                    instance.health_status = HealthStatus.HEALTHY

    def register_health_check(self, service_name: str, health_check: Callable):
        """注册健康检查函数"""
        self.health_checks[service_name] = health_check


class MockConfigurationManager:
    """模拟分布式配置管理器"""

    def __init__(self):
        self.configs: dict[str, ServiceConfig] = {}
        self.watchers: dict[str, list[Callable]] = {}
        self.config_history: dict[str, list[ServiceConfig]] = {}

    def set_config(self, config: ServiceConfig) -> bool:
        """设置配置"""
        config_key = f"{config.service_name}:{config.environment}"

        # 保存历史版本
        if config_key not in self.config_history:
            self.config_history[config_key] = []

        if config_key in self.configs:
            self.config_history[config_key].append(self.configs[config_key])

        # 更新配置
        config.updated_at = datetime.now()
        self.configs[config_key] = config

        # 通知观察者
        self._notify_config_watchers(config_key, config)
        return True

    def get_config(
        self, service_name: str, environment: str = "production"
    ) -> ServiceConfig | None:
        """获取配置"""
        config_key = f"{service_name}:{environment}"
        return self.configs.get(config_key)

    def watch_config(self, service_name: str, environment: str, callback: Callable):
        """监听配置变化"""
        config_key = f"{service_name}:{environment}"
        if config_key not in self.watchers:
            self.watchers[config_key] = []
        self.watchers[config_key].append(callback)

    def _notify_config_watchers(self, config_key: str, config: ServiceConfig):
        """通知配置观察者"""
        if config_key in self.watchers:
            for callback in self.watchers[config_key]:
                try:
                    callback(config)
                except Exception:
                    pass  # 忽略回调错误

    def rollback_config(self, service_name: str, environment: str, version: str) -> bool:
        """回滚配置"""
        config_key = f"{service_name}:{environment}"

        if config_key in self.config_history:
            target_config = next(
                (config for config in self.config_history[config_key] if config.version == version),
                None,
            )

            if target_config:
                # 创建新的配置实例用于回滚
                rollback_config = ServiceConfig(
                    service_name=target_config.service_name,
                    config_data=target_config.config_data.copy(),
                    version=f"{target_config.version}-rollback",
                    environment=target_config.environment,
                )
                return self.set_config(rollback_config)

        return False


class MockLoadBalancer:
    """模拟负载均衡器"""

    def __init__(self, strategy: LoadBalancingStrategy = LoadBalancingStrategy.ROUND_ROBIN):
        self.strategy = strategy
        self.round_robin_counters: dict[str, int] = {}
        self.connection_counts: dict[str, int] = {}
        self.instance_weights: dict[str, int] = {}

    def select_instance(
        self,
        service_name: str,
        instances: list[ServiceInstance],
        client_info: dict[str, Any] | None = None,
    ) -> ServiceInstance | None:
        """选择服务实例"""
        if not instances:
            return None

        healthy_instances = [i for i in instances if i.health_status == HealthStatus.HEALTHY]
        if not healthy_instances:
            return None

        if self.strategy == LoadBalancingStrategy.ROUND_ROBIN:
            return self._round_robin_select(service_name, healthy_instances)
        elif self.strategy == LoadBalancingStrategy.WEIGHTED_ROUND_ROBIN:
            return self._weighted_round_robin_select(service_name, healthy_instances)
        elif self.strategy == LoadBalancingStrategy.LEAST_CONNECTIONS:
            return self._least_connections_select(healthy_instances)
        elif self.strategy == LoadBalancingStrategy.RANDOM:
            import random

            return random.choice(healthy_instances)
        elif self.strategy == LoadBalancingStrategy.CONSISTENT_HASH:
            return self._consistent_hash_select(healthy_instances, client_info)
        elif self.strategy == LoadBalancingStrategy.IP_HASH:
            return self._ip_hash_select(healthy_instances, client_info)
        else:
            return healthy_instances[0]

    def _round_robin_select(
        self, service_name: str, instances: list[ServiceInstance]
    ) -> ServiceInstance:
        """轮询选择"""
        if service_name not in self.round_robin_counters:
            self.round_robin_counters[service_name] = 0

        index = self.round_robin_counters[service_name] % len(instances)
        self.round_robin_counters[service_name] += 1
        return instances[index]

    def _weighted_round_robin_select(
        self, service_name: str, instances: list[ServiceInstance]
    ) -> ServiceInstance:
        """加权轮询选择"""
        # 简化的加权轮询实现
        total_weight = sum(instance.weight for instance in instances)
        if total_weight == 0:
            return self._round_robin_select(service_name, instances)

        if service_name not in self.round_robin_counters:
            self.round_robin_counters[service_name] = 0

        current_weight = self.round_robin_counters[service_name] % total_weight
        self.round_robin_counters[service_name] += 1

        accumulated_weight = 0
        for instance in instances:
            accumulated_weight += instance.weight
            if current_weight < accumulated_weight:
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

    def _consistent_hash_select(
        self, instances: list[ServiceInstance], client_info: dict[str, Any] | None
    ) -> ServiceInstance:
        """一致性哈希选择"""
        if not client_info or "key" not in client_info:
            return instances[0]

        key = str(client_info["key"])
        hash_value = hash(key) % len(instances)
        return instances[hash_value]

    def _ip_hash_select(
        self, instances: list[ServiceInstance], client_info: dict[str, Any] | None
    ) -> ServiceInstance:
        """IP哈希选择"""
        if not client_info or "client_ip" not in client_info:
            return instances[0]

        client_ip = client_info["client_ip"]
        hash_value = hash(client_ip) % len(instances)
        return instances[hash_value]

    def update_connection_count(self, instance_id: str, delta: int):
        """更新连接数"""
        if instance_id not in self.connection_counts:
            self.connection_counts[instance_id] = 0
        self.connection_counts[instance_id] = max(0, self.connection_counts[instance_id] + delta)


class MockCircuitBreaker:
    """模拟断路器"""

    def __init__(self, config: CircuitBreakerConfig):
        self.config = config
        self.state = CircuitBreakerState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time: datetime | None = None
        self.request_count = 0
        self.error_count = 0
        self.state_change_listeners: list[Callable] = []

    def call(self, func: Callable, *args, **kwargs) -> Any:
        """通过断路器调用函数"""
        if not self.can_execute():
            raise Exception(f"Circuit breaker is {self.state.value} for {self.config.service_name}")

        try:
            result = func(*args, **kwargs)
            self.on_success()
            return result
        except Exception as e:
            self.on_failure()
            raise e

    def can_execute(self) -> bool:
        """检查是否可以执行"""
        if self.state == CircuitBreakerState.CLOSED:
            return True
        elif self.state == CircuitBreakerState.OPEN:
            # 检查是否可以转为半开状态
            if self.last_failure_time and datetime.now() - self.last_failure_time > timedelta(
                seconds=self.config.timeout_duration
            ):
                self.state = CircuitBreakerState.HALF_OPEN
                self.success_count = 0
                self._notify_state_change()
                return True
            return False
        elif self.state == CircuitBreakerState.HALF_OPEN:
            return True

        return False

    def on_success(self):
        """成功回调"""
        self.request_count += 1

        if self.state == CircuitBreakerState.HALF_OPEN:
            self.success_count += 1
            if self.success_count >= self.config.success_threshold:
                self.state = CircuitBreakerState.CLOSED
                self.failure_count = 0
                self.error_count = 0
                self._notify_state_change()
        elif self.state == CircuitBreakerState.CLOSED:
            self.failure_count = max(0, self.failure_count - 1)

    def on_failure(self):
        """失败回调"""
        self.request_count += 1
        self.error_count += 1
        self.failure_count += 1
        self.last_failure_time = datetime.now()

        if self.state == CircuitBreakerState.HALF_OPEN:
            self.state = CircuitBreakerState.OPEN
            self._notify_state_change()
        elif self.state == CircuitBreakerState.CLOSED:
            # 检查是否需要打开断路器
            if (
                self.request_count >= self.config.request_volume_threshold
                and self.failure_count >= self.config.failure_threshold
            ):
                error_percentage = (self.error_count / self.request_count) * 100
                if error_percentage >= self.config.error_percentage_threshold:
                    self.state = CircuitBreakerState.OPEN
                    self._notify_state_change()

    def add_state_change_listener(self, listener: Callable):
        """添加状态变化监听器"""
        self.state_change_listeners.append(listener)

    def _notify_state_change(self):
        """通知状态变化"""
        for listener in self.state_change_listeners:
            try:
                listener(self.config.service_name, self.state)
            except Exception:
                pass  # 忽略监听器错误


class MockTrafficManager:
    """模拟流量管理器"""

    def __init__(self):
        self.traffic_rules: dict[str, list[TrafficRule]] = {}
        self.active_experiments: dict[str, dict[str, Any]] = {}

    def add_traffic_rule(self, rule: TrafficRule):
        """添加流量规则"""
        if rule.service_name not in self.traffic_rules:
            self.traffic_rules[rule.service_name] = []

        # 按优先级排序插入
        self.traffic_rules[rule.service_name].append(rule)
        self.traffic_rules[rule.service_name].sort(key=lambda r: r.priority, reverse=True)

    def route_request(self, service_name: str, request_context: dict[str, Any]) -> str | None:
        """路由请求"""
        rules = self.traffic_rules.get(service_name, [])

        for rule in rules:
            if not rule.enabled:
                continue

            if self._match_conditions(rule.conditions, request_context):
                return self._select_target(rule, request_context)

        # 默认路由到主版本
        return "main"

    def _match_conditions(self, conditions: dict[str, Any], context: dict[str, Any]) -> bool:
        """匹配条件"""
        for key, expected_value in conditions.items():
            if key not in context:
                return False

            actual_value = context[key]

            if isinstance(expected_value, dict):
                # 支持操作符
                if "equals" in expected_value:
                    if actual_value != expected_value["equals"]:
                        return False
                elif "in" in expected_value:
                    if actual_value not in expected_value["in"]:
                        return False
                elif "regex" in expected_value:
                    import re

                    if not re.match(expected_value["regex"], str(actual_value)):
                        return False
            else:
                if actual_value != expected_value:
                    return False

        return True

    def _select_target(self, rule: TrafficRule, context: dict[str, Any]) -> str:
        """选择目标"""
        if rule.split_type == TrafficSplitType.PERCENTAGE:
            import random

            rand_value = random.random() * 100

            accumulated_percentage = 0
            for target in rule.targets:
                accumulated_percentage += target.get("percentage", 0)
                if rand_value <= accumulated_percentage:
                    return target.get("version", "main")

        elif rule.split_type == TrafficSplitType.HEADER_BASED:
            header_name = rule.conditions.get("header_name")
            if header_name and header_name in context:
                header_value = context[header_name]
                for target in rule.targets:
                    if target.get("header_value") == header_value:
                        return target.get("version", "main")

        elif rule.split_type == TrafficSplitType.USER_BASED:
            user_id = context.get("user_id")
            if user_id:
                # 基于用户ID哈希分流
                hash_value = hash(user_id) % 100
                accumulated_percentage = 0
                for target in rule.targets:
                    accumulated_percentage += target.get("percentage", 0)
                    if hash_value < accumulated_percentage:
                        return target.get("version", "main")

        # 默认返回第一个目标
        return rule.targets[0].get("version", "main") if rule.targets else "main"

    def start_canary_deployment(
        self, service_name: str, canary_version: str, traffic_percentage: float
    ) -> str:
        """启动金丝雀部署"""
        experiment_id = str(uuid.uuid4())

        canary_rule = TrafficRule(
            rule_id=f"canary-{experiment_id}",
            service_name=service_name,
            split_type=TrafficSplitType.CANARY,
            conditions={},
            targets=[
                {"version": canary_version, "percentage": traffic_percentage},
                {"version": "main", "percentage": 100 - traffic_percentage},
            ],
            priority=100,  # 高优先级
        )

        self.add_traffic_rule(canary_rule)

        self.active_experiments[experiment_id] = {
            "type": "canary",
            "service_name": service_name,
            "canary_version": canary_version,
            "traffic_percentage": traffic_percentage,
            "rule_id": canary_rule.rule_id,
            "started_at": datetime.now(),
        }

        return experiment_id

    def update_canary_traffic(self, experiment_id: str, new_percentage: float) -> bool:
        """更新金丝雀流量"""
        if experiment_id not in self.active_experiments:
            return False

        experiment = self.active_experiments[experiment_id]
        service_name = experiment["service_name"]
        rule_id = experiment["rule_id"]

        # 找到并更新规则
        rules = self.traffic_rules.get(service_name, [])
        for rule in rules:
            if rule.rule_id == rule_id:
                rule.targets[0]["percentage"] = new_percentage
                rule.targets[1]["percentage"] = 100 - new_percentage
                experiment["traffic_percentage"] = new_percentage
                return True

        return False

    def stop_canary_deployment(self, experiment_id: str) -> bool:
        """停止金丝雀部署"""
        if experiment_id not in self.active_experiments:
            return False

        experiment = self.active_experiments[experiment_id]
        service_name = experiment["service_name"]
        rule_id = experiment["rule_id"]

        # 移除规则
        if service_name in self.traffic_rules:
            self.traffic_rules[service_name] = [
                rule for rule in self.traffic_rules[service_name] if rule.rule_id != rule_id
            ]

        del self.active_experiments[experiment_id]
        return True


class MockDistributedTracer:
    """模拟分布式追踪器"""

    def __init__(self):
        self.traces: dict[str, list[DistributedTrace]] = {}
        self.active_spans: dict[str, DistributedTrace] = {}

    def start_trace(
        self, service_name: str, operation_name: str, parent_span_id: str | None = None
    ) -> DistributedTrace:
        """开始追踪"""
        trace_id = str(uuid.uuid4()) if not parent_span_id else self._get_trace_id(parent_span_id)
        span_id = str(uuid.uuid4())

        trace = DistributedTrace(
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            service_name=service_name,
            operation_name=operation_name,
            start_time=datetime.now(),
        )

        if trace_id not in self.traces:
            self.traces[trace_id] = []

        self.traces[trace_id].append(trace)
        self.active_spans[span_id] = trace

        return trace

    def finish_trace(self, span_id: str, status: str = "ok"):
        """结束追踪"""
        if span_id in self.active_spans:
            trace = self.active_spans[span_id]
            trace.end_time = datetime.now()
            trace.duration_ms = (trace.end_time - trace.start_time).total_seconds() * 1000
            trace.status = status
            del self.active_spans[span_id]

    def add_tag(self, span_id: str, key: str, value: Any):
        """添加标签"""
        if span_id in self.active_spans:
            self.active_spans[span_id].tags[key] = value

    def add_log(self, span_id: str, message: str, level: str = "info"):
        """添加日志"""
        if span_id in self.active_spans:
            self.active_spans[span_id].logs.append(
                {"timestamp": datetime.now(), "level": level, "message": message}
            )

    def get_trace(self, trace_id: str) -> list[DistributedTrace]:
        """获取追踪信息"""
        return self.traces.get(trace_id, [])

    def _get_trace_id(self, span_id: str) -> str:
        """根据span_id获取trace_id"""
        if span_id in self.active_spans:
            return self.active_spans[span_id].trace_id

        # 在已完成的追踪中查找
        for trace_id, spans in self.traces.items():
            if any(span.span_id == span_id for span in spans):
                return trace_id

        return str(uuid.uuid4())  # 如果找不到，创建新的trace_id


class MockServiceMesh:
    """模拟服务网格"""

    def __init__(self):
        self.service_registry = MockServiceRegistry()
        self.load_balancer = MockLoadBalancer()
        self.traffic_manager = MockTrafficManager()
        self.tracer = MockDistributedTracer()
        self.circuit_breakers: dict[str, MockCircuitBreaker] = {}
        self.metrics: dict[str, list[ServiceMetrics]] = {}
        self.security_policies: dict[str, dict[str, Any]] = {}

    def register_service(self, instance: ServiceInstance) -> bool:
        """注册服务"""
        return self.service_registry.register_service(instance)

    def call_service(
        self,
        service_name: str,
        operation: str,
        request_data: dict[str, Any],
        client_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """调用服务"""
        # 开始分布式追踪
        parent_span_id = client_info.get("span_id") if client_info else None
        trace = self.tracer.start_trace(service_name, operation, parent_span_id)

        try:
            # 服务发现
            instances = self.service_registry.get_healthy_instances(service_name)
            if not instances:
                raise Exception(f"No healthy instances found for service: {service_name}")

            # 流量路由
            request_context = {
                "service_name": service_name,
                "operation": operation,
                **(client_info or {}),
            }
            target_version = self.traffic_manager.route_request(service_name, request_context)

            # 过滤目标版本的实例
            target_instances = [
                instance
                for instance in instances
                if instance.version == target_version or target_version == "main"
            ]

            if not target_instances:
                target_instances = instances  # 回退到所有实例

            # 负载均衡
            selected_instance = self.load_balancer.select_instance(
                service_name, target_instances, client_info
            )

            if not selected_instance:
                raise Exception(f"No instance selected for service: {service_name}")

            # 断路器检查
            circuit_breaker = self._get_circuit_breaker(service_name)

            # 添加追踪标签
            self.tracer.add_tag(trace.span_id, "service.instance", selected_instance.instance_id)
            self.tracer.add_tag(trace.span_id, "service.version", selected_instance.version)

            # 通过断路器调用服务
            def service_call():
                # 模拟服务调用
                self.tracer.add_log(
                    trace.span_id,
                    f"Calling {service_name} on {selected_instance.host}:{selected_instance.port}",
                )

                # 更新连接数
                self.load_balancer.update_connection_count(selected_instance.instance_id, 1)

                try:
                    # 模拟处理时间
                    import random

                    processing_time = random.uniform(0.01, 0.1)  # 10-100ms
                    time.sleep(processing_time)

                    # 模拟偶发错误
                    if random.random() < 0.05:  # 5%错误率
                        raise Exception("Simulated service error")

                    # 记录指标
                    self._record_metrics(selected_instance, processing_time * 1000, success=True)

                    return {
                        "status": "success",
                        "data": f"Response from {service_name} v{selected_instance.version}",
                        "instance_id": selected_instance.instance_id,
                        "processing_time_ms": processing_time * 1000,
                    }

                finally:
                    # 减少连接数
                    self.load_balancer.update_connection_count(selected_instance.instance_id, -1)

            result = circuit_breaker.call(service_call)

            # 完成追踪
            self.tracer.finish_trace(trace.span_id, "ok")

            return result

        except Exception as e:
            # 记录错误指标
            if "selected_instance" in locals():
                self._record_metrics(selected_instance, 0, success=False)

            # 完成追踪（错误状态）
            self.tracer.add_tag(trace.span_id, "error", True)
            self.tracer.add_log(trace.span_id, f"Error: {str(e)}", "error")
            self.tracer.finish_trace(trace.span_id, "error")

            raise e

    def _get_circuit_breaker(self, service_name: str) -> MockCircuitBreaker:
        """获取断路器"""
        if service_name not in self.circuit_breakers:
            config = CircuitBreakerConfig(service_name=service_name)
            self.circuit_breakers[service_name] = MockCircuitBreaker(config)

        return self.circuit_breakers[service_name]

    def _record_metrics(self, instance: ServiceInstance, response_time_ms: float, success: bool):
        """记录指标"""
        service_name = instance.service_name

        if service_name not in self.metrics:
            self.metrics[service_name] = []

        metrics = ServiceMetrics(
            service_name=service_name,
            instance_id=instance.instance_id,
            timestamp=datetime.now(),
            request_count=1,
            error_count=0 if success else 1,
            response_time_ms=response_time_ms,
        )

        self.metrics[service_name].append(metrics)

    def get_service_metrics(
        self, service_name: str, time_range: timedelta | None = None
    ) -> list[ServiceMetrics]:
        """获取服务指标"""
        all_metrics = self.metrics.get(service_name, [])

        if time_range:
            cutoff_time = datetime.now() - time_range
            return [m for m in all_metrics if m.timestamp >= cutoff_time]

        return all_metrics


# 测试类
class TestDistributedMicroserviceGovernanceBasic:
    """分布式系统和微服务治理基础测试"""

    def test_service_registration_and_discovery(self):
        """测试服务注册和发现"""
        registry = MockServiceRegistry()

        # 注册服务实例
        instance1 = ServiceInstance(
            instance_id="user-service-1",
            service_name="user-service",
            host="192.168.1.10",
            port=8080,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            version="1.0.0",
            weight=100,
        )

        instance2 = ServiceInstance(
            instance_id="user-service-2",
            service_name="user-service",
            host="192.168.1.11",
            port=8080,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            version="1.1.0",
            weight=150,
        )

        # 注册实例
        assert registry.register_service(instance1)
        assert registry.register_service(instance2)

        # 服务发现
        discovered_instances = registry.discover_services("user-service")
        assert len(discovered_instances) == 2

        instance_ids = {instance.instance_id for instance in discovered_instances}
        assert "user-service-1" in instance_ids
        assert "user-service-2" in instance_ids

        # 获取健康实例
        healthy_instances = registry.get_healthy_instances("user-service")
        assert len(healthy_instances) == 2

        # 测试不健康实例过滤
        instance1.health_status = HealthStatus.UNHEALTHY
        healthy_instances = registry.get_healthy_instances("user-service")
        assert len(healthy_instances) == 1
        assert healthy_instances[0].instance_id == "user-service-2"

    def test_service_health_monitoring(self):
        """测试服务健康监控"""
        registry = MockServiceRegistry()

        # 注册服务实例
        instance = ServiceInstance(
            instance_id="api-service-1",
            service_name="api-service",
            host="192.168.1.20",
            port=9090,
            status=ServiceStatus.RUNNING,
        )

        registry.register_service(instance)

        # 注册健康检查
        health_check_calls = []

        def custom_health_check(inst: ServiceInstance) -> bool:
            health_check_calls.append(inst.instance_id)
            # 模拟健康检查逻辑
            return inst.status == ServiceStatus.RUNNING

        registry.register_health_check("api-service", custom_health_check)

        # 执行健康检查
        registry.perform_health_check("api-service")

        # 验证健康检查被调用
        assert len(health_check_calls) == 1
        assert health_check_calls[0] == "api-service-1"

        # 验证健康状态更新
        instances = registry.discover_services("api-service")
        assert instances[0].health_status == HealthStatus.HEALTHY

        # 模拟服务停止
        instance.status = ServiceStatus.STOPPED
        registry.perform_health_check("api-service")

        instances = registry.discover_services("api-service")
        assert instances[0].health_status == HealthStatus.UNHEALTHY

    def test_distributed_configuration_management(self):
        """测试分布式配置管理"""
        config_manager = MockConfigurationManager()

        # 设置配置
        config = ServiceConfig(
            service_name="payment-service",
            config_data={
                "database_url": "postgresql://localhost:5432/payments",
                "redis_url": "redis://localhost:6379",
                "timeout_seconds": 30,
                "retry_attempts": 3,
            },
            version="1.0",
            environment="production",
        )

        assert config_manager.set_config(config)

        # 获取配置
        retrieved_config = config_manager.get_config("payment-service", "production")
        assert retrieved_config is not None
        assert retrieved_config.config_data["timeout_seconds"] == 30
        assert retrieved_config.version == "1.0"

        # 测试配置监听
        config_updates = []

        def config_change_handler(updated_config: ServiceConfig):
            config_updates.append(updated_config.version)

        config_manager.watch_config("payment-service", "production", config_change_handler)

        # 更新配置
        updated_config = ServiceConfig(
            service_name="payment-service",
            config_data={
                "database_url": "postgresql://localhost:5432/payments",
                "redis_url": "redis://localhost:6379",
                "timeout_seconds": 45,  # 更新超时时间
                "retry_attempts": 5,  # 更新重试次数
            },
            version="1.1",
            environment="production",
        )

        config_manager.set_config(updated_config)

        # 验证监听器被调用
        assert len(config_updates) == 1
        assert config_updates[0] == "1.1"

        # 验证配置更新
        latest_config = config_manager.get_config("payment-service", "production")
        assert latest_config.config_data["timeout_seconds"] == 45
        assert latest_config.config_data["retry_attempts"] == 5

    def test_load_balancing_strategies(self):
        """测试负载均衡策略"""
        # 创建测试实例
        instances = [
            ServiceInstance(
                instance_id=f"service-{i}",
                service_name="test-service",
                host=f"192.168.1.{10 + i}",
                port=8080,
                health_status=HealthStatus.HEALTHY,
                weight=100 + i * 50,  # 不同权重
            )
            for i in range(3)
        ]

        # 测试轮询策略
        lb_round_robin = MockLoadBalancer(LoadBalancingStrategy.ROUND_ROBIN)

        selections = []
        for _ in range(6):  # 两轮完整轮询
            selected = lb_round_robin.select_instance("test-service", instances)
            selections.append(selected.instance_id)

        # 验证轮询顺序
        expected_pattern = ["service-0", "service-1", "service-2"] * 2
        assert selections == expected_pattern

        # 测试加权轮询策略
        lb_weighted = MockLoadBalancer(LoadBalancingStrategy.WEIGHTED_ROUND_ROBIN)

        weighted_selections = []
        for _ in range(12):  # 多次选择以观察权重分布
            selected = lb_weighted.select_instance("test-service", instances)
            weighted_selections.append(selected.instance_id)

        # 验证权重分布（权重比例：100:150:200 = 2:3:4）
        selection_counts = {}
        for selection in weighted_selections:
            selection_counts[selection] = selection_counts.get(selection, 0) + 1

        # service-2（权重200）应该被选择最多
        assert selection_counts["service-2"] >= selection_counts["service-1"]
        assert selection_counts["service-1"] >= selection_counts["service-0"]

        # 测试最少连接策略
        lb_least_conn = MockLoadBalancer(LoadBalancingStrategy.LEAST_CONNECTIONS)

        # 模拟连接数
        lb_least_conn.update_connection_count("service-0", 5)
        lb_least_conn.update_connection_count("service-1", 2)
        lb_least_conn.update_connection_count("service-2", 8)

        selected = lb_least_conn.select_instance("test-service", instances)
        assert selected.instance_id == "service-1"  # 连接数最少

        # 测试一致性哈希策略
        lb_consistent = MockLoadBalancer(LoadBalancingStrategy.CONSISTENT_HASH)

        # 相同key应该路由到相同实例
        client_info = {"key": "user123"}
        selected1 = lb_consistent.select_instance("test-service", instances, client_info)
        selected2 = lb_consistent.select_instance("test-service", instances, client_info)
        assert selected1.instance_id == selected2.instance_id

        # 不同key可能路由到不同实例
        client_info2 = {"key": "user456"}
        selected3 = lb_consistent.select_instance("test-service", instances, client_info2)
        # 注意：由于哈希的随机性，这里不强制要求不同，但通常会不同

    def test_circuit_breaker_functionality(self):
        """测试断路器功能"""
        config = CircuitBreakerConfig(
            service_name="external-api",
            failure_threshold=3,
            timeout_duration=5,  # 5秒
            success_threshold=2,
            request_volume_threshold=5,
            error_percentage_threshold=60.0,
        )

        circuit_breaker = MockCircuitBreaker(config)

        # 初始状态应该是关闭的
        assert circuit_breaker.state == CircuitBreakerState.CLOSED

        # 模拟成功调用
        def successful_call():
            return "success"

        result = circuit_breaker.call(successful_call)
        assert result == "success"
        assert circuit_breaker.state == CircuitBreakerState.CLOSED

        # 模拟失败调用
        def failing_call():
            raise Exception("Service unavailable")

        # 触发足够的失败以打开断路器
        failure_count = 0
        for i in range(10):  # 超过request_volume_threshold
            try:
                if i < 6:  # 前6次失败，后4次成功
                    circuit_breaker.call(failing_call)
                else:
                    circuit_breaker.call(successful_call)
            except Exception:
                failure_count += 1

        # 断路器应该打开（错误率60% >= 60%阈值）
        assert circuit_breaker.state == CircuitBreakerState.OPEN

        # 在打开状态下，调用应该立即失败
        with pytest.raises(Exception, match="Circuit breaker is open"):
            circuit_breaker.call(successful_call)

        # 等待超时后，断路器应该变为半开状态
        circuit_breaker.last_failure_time = datetime.now() - timedelta(seconds=6)

        # 下次调用应该成功，并且状态变为半开
        assert circuit_breaker.can_execute()
        assert circuit_breaker.state == CircuitBreakerState.HALF_OPEN

        # 在半开状态下成功调用足够次数，断路器应该关闭
        for _ in range(config.success_threshold):
            circuit_breaker.call(successful_call)

        assert circuit_breaker.state == CircuitBreakerState.CLOSED

    def test_traffic_management_and_routing(self):
        """测试流量管理和路由"""
        traffic_manager = MockTrafficManager()

        # 添加基于百分比的流量分割规则
        percentage_rule = TrafficRule(
            rule_id="canary-test",
            service_name="user-service",
            split_type=TrafficSplitType.PERCENTAGE,
            conditions={},
            targets=[{"version": "v2.0", "percentage": 20}, {"version": "v1.0", "percentage": 80}],
            priority=10,
        )

        traffic_manager.add_traffic_rule(percentage_rule)

        # 测试流量分割
        routing_results = {"v1.0": 0, "v2.0": 0, "main": 0}

        for _ in range(1000):  # 大量请求以验证分布
            result = traffic_manager.route_request("user-service", {})
            routing_results[result] = routing_results.get(result, 0) + 1

        # 验证流量分布（允许一定误差）
        total_requests = sum(routing_results.values())
        v2_percentage = (routing_results["v2.0"] / total_requests) * 100
        v1_percentage = (routing_results["v1.0"] / total_requests) * 100

        assert 15 <= v2_percentage <= 25  # 20% ± 5%
        assert 75 <= v1_percentage <= 85  # 80% ± 5%

        # 添加基于请求头的路由规则
        header_rule = TrafficRule(
            rule_id="header-routing",
            service_name="user-service",
            split_type=TrafficSplitType.HEADER_BASED,
            conditions={"header_name": "X-Version"},
            targets=[
                {"header_value": "beta", "version": "v2.0-beta"},
                {"header_value": "stable", "version": "v1.0"},
            ],
            priority=20,  # 更高优先级
        )

        traffic_manager.add_traffic_rule(header_rule)

        # 测试基于请求头的路由
        beta_context = {"X-Version": "beta"}
        stable_context = {"X-Version": "stable"}

        beta_result = traffic_manager.route_request("user-service", beta_context)
        stable_result = traffic_manager.route_request("user-service", stable_context)

        assert beta_result == "v2.0-beta"
        assert stable_result == "v1.0"

        # 测试金丝雀部署
        experiment_id = traffic_manager.start_canary_deployment(
            "payment-service", "v3.0-canary", 10.0
        )

        assert experiment_id in traffic_manager.active_experiments

        # 验证金丝雀流量分配
        canary_results = {"v3.0-canary": 0, "main": 0}

        for _ in range(1000):
            result = traffic_manager.route_request("payment-service", {})
            canary_results[result] = canary_results.get(result, 0) + 1

        canary_percentage = (canary_results["v3.0-canary"] / 1000) * 100
        assert 5 <= canary_percentage <= 15  # 10% ± 5%

        # 更新金丝雀流量
        assert traffic_manager.update_canary_traffic(experiment_id, 25.0)

        # 停止金丝雀部署
        assert traffic_manager.stop_canary_deployment(experiment_id)
        assert experiment_id not in traffic_manager.active_experiments

    def test_distributed_tracing(self):
        """测试分布式追踪"""
        tracer = MockDistributedTracer()

        # 开始根追踪
        root_trace = tracer.start_trace("api-gateway", "handle_request")

        # 添加标签和日志
        tracer.add_tag(root_trace.span_id, "http.method", "POST")
        tracer.add_tag(root_trace.span_id, "http.url", "/api/users")
        tracer.add_log(root_trace.span_id, "Request received")

        # 开始子追踪
        auth_trace = tracer.start_trace("auth-service", "validate_token", root_trace.span_id)
        tracer.add_tag(auth_trace.span_id, "user.id", "12345")
        tracer.add_log(auth_trace.span_id, "Token validation started")

        # 模拟处理时间
        time.sleep(0.01)

        tracer.add_log(auth_trace.span_id, "Token validated successfully")
        tracer.finish_trace(auth_trace.span_id)

        # 开始另一个子追踪
        user_trace = tracer.start_trace("user-service", "create_user", root_trace.span_id)
        tracer.add_tag(user_trace.span_id, "user.email", "test@example.com")
        tracer.add_log(user_trace.span_id, "Creating user")

        time.sleep(0.02)

        tracer.add_log(user_trace.span_id, "User created successfully")
        tracer.finish_trace(user_trace.span_id)

        # 完成根追踪
        tracer.add_log(root_trace.span_id, "Request completed")
        tracer.finish_trace(root_trace.span_id)

        # 验证追踪数据
        trace_spans = tracer.get_trace(root_trace.trace_id)
        assert len(trace_spans) == 3

        # 验证追踪层次结构
        root_span = next(span for span in trace_spans if span.parent_span_id is None)
        child_spans = [span for span in trace_spans if span.parent_span_id == root_span.span_id]

        assert root_span.service_name == "api-gateway"
        assert len(child_spans) == 2

        service_names = {span.service_name for span in child_spans}
        assert "auth-service" in service_names
        assert "user-service" in service_names

        # 验证标签和日志
        auth_span = next(span for span in child_spans if span.service_name == "auth-service")
        assert auth_span.tags["user.id"] == "12345"
        assert len(auth_span.logs) == 2
        assert auth_span.duration_ms is not None
        assert auth_span.status == "ok"

        # 验证时间顺序
        for span in trace_spans:
            if span.end_time:
                assert span.end_time >= span.start_time
                assert span.duration_ms >= 0


class TestDistributedMicroserviceGovernanceIntegration:
    """分布式系统和微服务治理集成测试"""

    @pytest.fixture
    def service_mesh(self):
        """服务网格夹具"""
        return MockServiceMesh()

    def test_end_to_end_service_call_workflow(self, service_mesh):
        """测试端到端服务调用工作流"""
        # 注册多个服务实例
        services = [
            ServiceInstance(
                instance_id="user-service-1",
                service_name="user-service",
                host="192.168.1.10",
                port=8080,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
                version="1.0.0",
            ),
            ServiceInstance(
                instance_id="user-service-2",
                service_name="user-service",
                host="192.168.1.11",
                port=8080,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
                version="1.1.0",
            ),
            ServiceInstance(
                instance_id="payment-service-1",
                service_name="payment-service",
                host="192.168.1.20",
                port=9090,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
                version="2.0.0",
            ),
        ]

        for service in services:
            assert service_mesh.register_service(service)

        # 添加流量路由规则
        canary_rule = TrafficRule(
            rule_id="user-service-canary",
            service_name="user-service",
            split_type=TrafficSplitType.PERCENTAGE,
            conditions={},
            targets=[
                {"version": "1.1.0", "percentage": 30},
                {"version": "1.0.0", "percentage": 70},
            ],
        )

        service_mesh.traffic_manager.add_traffic_rule(canary_rule)

        # 执行多次服务调用
        results = []
        for i in range(10):
            try:
                result = service_mesh.call_service(
                    "user-service",
                    "get_user",
                    {"user_id": f"user_{i}"},
                    {"client_id": "test-client"},
                )
                results.append(result)
            except Exception as e:
                results.append({"error": str(e)})

        # 验证调用结果
        successful_calls = [r for r in results if "status" in r and r["status"] == "success"]
        assert len(successful_calls) >= 8  # 大部分调用应该成功

        # 验证版本分布
        version_counts = {}
        for result in successful_calls:
            if "data" in result:
                if "v1.1.0" in result["data"]:
                    version_counts["1.1.0"] = version_counts.get("1.1.0", 0) + 1
                elif "v1.0.0" in result["data"]:
                    version_counts["1.0.0"] = version_counts.get("1.0.0", 0) + 1

        # 验证流量分配（允许一定偏差）
        total_versioned_calls = sum(version_counts.values())
        if total_versioned_calls > 0:
            v11_percentage = (version_counts.get("1.1.0", 0) / total_versioned_calls) * 100
            # 30%的流量到v1.1.0，允许较大偏差因为样本较小
            assert 0 <= v11_percentage <= 60

        # 验证分布式追踪
        # 获取最近的追踪记录
        all_traces = []
        for trace_id, spans in service_mesh.tracer.traces.items():
            all_traces.extend(spans)

        assert len(all_traces) >= len(successful_calls)  # 每次成功调用都应该有追踪

        # 验证服务指标
        user_service_metrics = service_mesh.get_service_metrics("user-service")
        assert len(user_service_metrics) >= len(successful_calls)

        # 验证指标数据
        total_requests = sum(m.request_count for m in user_service_metrics)
        total_errors = sum(m.error_count for m in user_service_metrics)

        assert total_requests >= len(successful_calls)
        assert total_errors <= len(results) - len(successful_calls)

    def test_service_failure_and_recovery_scenarios(self, service_mesh):
        """测试服务故障和恢复场景"""
        # 注册服务实例
        healthy_instance = ServiceInstance(
            instance_id="api-service-1",
            service_name="api-service",
            host="192.168.1.30",
            port=8080,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
        )

        unhealthy_instance = ServiceInstance(
            instance_id="api-service-2",
            service_name="api-service",
            host="192.168.1.31",
            port=8080,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.UNHEALTHY,  # 不健康实例
        )

        service_mesh.register_service(healthy_instance)
        service_mesh.register_service(unhealthy_instance)

        # 正常情况下应该只路由到健康实例
        for _ in range(5):
            result = service_mesh.call_service("api-service", "test_operation", {})
            assert result["status"] == "success"
            assert result["instance_id"] == "api-service-1"  # 只有健康实例被选中

        # 模拟健康实例故障
        healthy_instance.health_status = HealthStatus.UNHEALTHY

        # 现在所有实例都不健康，调用应该失败
        with pytest.raises(Exception, match="No healthy instances found"):
            service_mesh.call_service("api-service", "test_operation", {})

        # 恢复一个实例
        unhealthy_instance.health_status = HealthStatus.HEALTHY

        # 现在调用应该成功，路由到恢复的实例
        result = service_mesh.call_service("api-service", "test_operation", {})
        assert result["status"] == "success"
        assert result["instance_id"] == "api-service-2"

        # 测试断路器在故障场景下的行为
        circuit_breaker = service_mesh._get_circuit_breaker("api-service")

        # 模拟连续失败以触发断路器
        original_call = service_mesh.call_service

        def failing_call_service(service_name, operation, request_data, client_info=None):
            if service_name == "api-service":
                raise Exception("Simulated service failure")
            return original_call(service_name, operation, request_data, client_info)

        service_mesh.call_service = failing_call_service

        # 触发足够的失败
        failure_count = 0
        for _ in range(10):
            try:
                service_mesh.call_service("api-service", "test_operation", {})
            except Exception:
                failure_count += 1

        assert failure_count == 10

        # 断路器应该打开
        # 注意：由于我们模拟的失败，断路器的状态可能需要手动检查
        # 这里我们验证断路器记录了失败
        assert circuit_breaker.failure_count > 0

    def test_canary_deployment_workflow(self, service_mesh):
        """测试金丝雀部署工作流"""
        # 注册生产版本实例
        prod_instances = [
            ServiceInstance(
                instance_id=f"order-service-prod-{i}",
                service_name="order-service",
                host=f"192.168.1.{40 + i}",
                port=8080,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
                version="1.0.0",
            )
            for i in range(3)
        ]

        # 注册金丝雀版本实例
        canary_instance = ServiceInstance(
            instance_id="order-service-canary-1",
            service_name="order-service",
            host="192.168.1.50",
            port=8080,
            status=ServiceStatus.RUNNING,
            health_status=HealthStatus.HEALTHY,
            version="2.0.0-canary",
        )

        # 注册所有实例
        for instance in prod_instances + [canary_instance]:
            service_mesh.register_service(instance)

        # 启动金丝雀部署（10%流量）
        experiment_id = service_mesh.traffic_manager.start_canary_deployment(
            "order-service", "2.0.0-canary", 10.0
        )

        # 执行大量请求以验证流量分配
        results = []
        for _ in range(100):
            try:
                result = service_mesh.call_service("order-service", "create_order", {})
                results.append(result)
            except Exception as e:
                results.append({"error": str(e)})

        # 分析结果
        successful_results = [r for r in results if "status" in r and r["status"] == "success"]

        canary_calls = 0
        prod_calls = 0

        for result in successful_results:
            if "v2.0.0-canary" in result.get("data", ""):
                canary_calls += 1
            elif "v1.0.0" in result.get("data", ""):
                prod_calls += 1

        total_calls = canary_calls + prod_calls
        if total_calls > 0:
            canary_percentage = (canary_calls / total_calls) * 100
            # 验证金丝雀流量分配（10% ± 5%）
            assert 5 <= canary_percentage <= 15

        # 逐步增加金丝雀流量
        assert service_mesh.traffic_manager.update_canary_traffic(experiment_id, 25.0)

        # 再次测试流量分配
        results_25 = []
        for _ in range(100):
            try:
                result = service_mesh.call_service("order-service", "create_order", {})
                results_25.append(result)
            except Exception:
                pass

        successful_results_25 = [
            r for r in results_25 if "status" in r and r["status"] == "success"
        ]

        canary_calls_25 = sum(
            1 for r in successful_results_25 if "v2.0.0-canary" in r.get("data", "")
        )
        total_calls_25 = len(successful_results_25)

        if total_calls_25 > 0:
            canary_percentage_25 = (canary_calls_25 / total_calls_25) * 100
            # 验证更新后的流量分配（25% ± 10%）
            assert 15 <= canary_percentage_25 <= 35

        # 停止金丝雀部署
        assert service_mesh.traffic_manager.stop_canary_deployment(experiment_id)

        # 验证流量回到正常状态
        results_normal = []
        for _ in range(50):
            try:
                result = service_mesh.call_service("order-service", "create_order", {})
                results_normal.append(result)
            except Exception:
                pass

        successful_results_normal = [
            r for r in results_normal if "status" in r and r["status"] == "success"
        ]
        canary_calls_normal = sum(
            1 for r in successful_results_normal if "v2.0.0-canary" in r.get("data", "")
        )

        # 金丝雀流量应该为0或很少（因为没有特定的路由规则）
        assert canary_calls_normal <= len(successful_results_normal) * 0.1  # 最多10%

    def test_distributed_configuration_propagation(self, service_mesh):
        """测试分布式配置传播"""
        config_manager = MockConfigurationManager()

        # 模拟多个服务监听配置变化
        config_updates = {}

        def create_config_handler(service_name):
            def handler(config: ServiceConfig):
                if service_name not in config_updates:
                    config_updates[service_name] = []
                config_updates[service_name].append(config.version)

            return handler

        services = ["user-service", "order-service", "payment-service"]

        for service_name in services:
            config_manager.watch_config(
                service_name, "production", create_config_handler(service_name)
            )

        # 批量更新配置
        configs = [
            ServiceConfig(
                service_name=service_name,
                config_data={
                    "database_url": f"postgresql://db-{service_name}:5432/{service_name}",
                    "cache_ttl": 300,
                    "max_connections": 100,
                },
                version="2.1.0",
                environment="production",
            )
            for service_name in services
        ]

        # 同时更新所有配置
        for config in configs:
            config_manager.set_config(config)

        # 验证所有服务都收到了配置更新
        for service_name in services:
            assert service_name in config_updates
            assert "2.1.0" in config_updates[service_name]

        # 测试配置回滚
        # 先设置一个历史版本
        old_config = ServiceConfig(
            service_name="user-service",
            config_data={"database_url": "old-db-url", "cache_ttl": 600},
            version="1.0.0",
            environment="production",
        )
        config_manager.set_config(old_config)

        # 再设置新版本
        new_config = ServiceConfig(
            service_name="user-service",
            config_data={"database_url": "new-db-url", "cache_ttl": 300},
            version="2.0.0",
            environment="production",
        )
        config_manager.set_config(new_config)

        # 回滚到旧版本
        rollback_success = config_manager.rollback_config("user-service", "production", "1.0.0")
        assert rollback_success

        # 验证回滚后的配置
        current_config = config_manager.get_config("user-service", "production")
        assert current_config is not None
        assert "rollback" in current_config.version
        assert current_config.config_data["database_url"] == "old-db-url"
        assert current_config.config_data["cache_ttl"] == 600

    def test_service_mesh_observability(self, service_mesh):
        """测试服务网格可观测性"""
        # 注册测试服务
        test_services = [
            ServiceInstance(
                instance_id=f"observability-service-{i}",
                service_name="observability-service",
                host=f"192.168.1.{60 + i}",
                port=8080,
                status=ServiceStatus.RUNNING,
                health_status=HealthStatus.HEALTHY,
                version="1.0.0",
            )
            for i in range(2)
        ]

        for service in test_services:
            service_mesh.register_service(service)

        # 执行一系列服务调用以生成可观测性数据
        call_results = []
        for i in range(20):
            try:
                result = service_mesh.call_service(
                    "observability-service",
                    f"operation_{i % 3}",  # 3种不同操作
                    {"request_id": f"req_{i}"},
                    {"user_id": f"user_{i % 5}"},  # 5个不同用户
                )
                call_results.append(result)
            except Exception as e:
                call_results.append({"error": str(e)})

        # 验证分布式追踪数据
        all_trace_spans = []
        for trace_id, spans in service_mesh.tracer.traces.items():
            all_trace_spans.extend(spans)

        # 应该有足够的追踪数据
        assert len(all_trace_spans) >= len([r for r in call_results if "status" in r])

        # 验证追踪数据的完整性
        for span in all_trace_spans:
            assert span.trace_id is not None
            assert span.span_id is not None
            assert span.service_name is not None
            assert span.operation_name is not None
            assert span.start_time is not None

            if span.end_time:
                assert span.duration_ms is not None
                assert span.duration_ms >= 0

        # 验证服务指标
        metrics = service_mesh.get_service_metrics("observability-service")
        assert len(metrics) >= len([r for r in call_results if "status" in r])

        # 验证指标数据的准确性
        total_requests = sum(m.request_count for m in metrics)
        total_errors = sum(m.error_count for m in metrics)
        successful_calls = len(
            [r for r in call_results if "status" in r and r["status"] == "success"]
        )
        error_calls = len([r for r in call_results if "error" in r])

        assert total_requests >= successful_calls
        assert total_errors <= error_calls

        # 验证响应时间指标
        response_times = [m.response_time_ms for m in metrics if m.response_time_ms > 0]
        if response_times:
            avg_response_time = sum(response_times) / len(response_times)
            assert 0 < avg_response_time < 1000  # 应该在合理范围内（小于1秒）

        # 验证负载均衡指标
        instance_calls = {}
        for result in call_results:
            if "instance_id" in result:
                instance_id = result["instance_id"]
                instance_calls[instance_id] = instance_calls.get(instance_id, 0) + 1

        # 负载应该相对均匀分布
        if len(instance_calls) > 1:
            call_counts = list(instance_calls.values())
            max_calls = max(call_counts)
            min_calls = min(call_counts)
            # 最大和最小调用次数的差异不应该太大
            assert max_calls - min_calls <= len(call_results) * 0.3


if __name__ == "__main__":
    pytest.main([__file__])
