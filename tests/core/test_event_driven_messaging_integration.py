#!/usr/bin/env python3
"""
事件驱动架构和消息传递集成测试

测试目标：
1. 事件发布和订阅机制
2. 消息路由和分发
3. 事件存储和重放
4. 消息持久化和可靠性
5. 事件溯源和CQRS模式
6. 分布式事件处理
7. 消息幂等性和去重
8. 事件驱动的微服务通信
"""

import json
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


# 枚举类定义
class EventType(Enum):
    """事件类型"""

    USER_CREATED = "user_created"
    USER_UPDATED = "user_updated"
    USER_DELETED = "user_deleted"
    ORDER_PLACED = "order_placed"
    ORDER_CONFIRMED = "order_confirmed"
    ORDER_SHIPPED = "order_shipped"
    ORDER_DELIVERED = "order_delivered"
    ORDER_CANCELLED = "order_cancelled"
    PAYMENT_INITIATED = "payment_initiated"
    PAYMENT_COMPLETED = "payment_completed"
    PAYMENT_FAILED = "payment_failed"
    INVENTORY_UPDATED = "inventory_updated"
    NOTIFICATION_SENT = "notification_sent"
    SYSTEM_ALERT = "system_alert"
    AUDIT_LOG = "audit_log"


class MessagePriority(Enum):
    """消息优先级"""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class DeliveryMode(Enum):
    """消息投递模式"""

    AT_MOST_ONCE = "at_most_once"  # 最多一次
    AT_LEAST_ONCE = "at_least_once"  # 至少一次
    EXACTLY_ONCE = "exactly_once"  # 恰好一次


class EventStatus(Enum):
    """事件状态"""

    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"
    RETRYING = "retrying"
    DEAD_LETTER = "dead_letter"


class SubscriptionType(Enum):
    """订阅类型"""

    PUSH = "push"  # 推送模式
    PULL = "pull"  # 拉取模式
    STREAMING = "streaming"  # 流式模式


# 数据类定义
@dataclass
class Event:
    """事件数据结构"""

    event_id: str
    event_type: EventType
    aggregate_id: str  # 聚合根ID
    aggregate_type: str  # 聚合根类型
    event_data: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)
    version: int = 1
    correlation_id: str | None = None
    causation_id: str | None = None
    source_service: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value,
            "aggregate_id": self.aggregate_id,
            "aggregate_type": self.aggregate_type,
            "event_data": self.event_data,
            "metadata": self.metadata,
            "timestamp": self.timestamp.isoformat(),
            "version": self.version,
            "correlation_id": self.correlation_id,
            "causation_id": self.causation_id,
            "source_service": self.source_service,
        }


@dataclass
class Message:
    """消息数据结构"""

    message_id: str
    topic: str
    payload: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)
    priority: MessagePriority = MessagePriority.NORMAL
    delivery_mode: DeliveryMode = DeliveryMode.AT_LEAST_ONCE
    timestamp: datetime = field(default_factory=datetime.now)
    expiry_time: datetime | None = None
    retry_count: int = 0
    max_retries: int = 3
    dead_letter_topic: str | None = None

    def is_expired(self) -> bool:
        """检查消息是否过期"""
        return self.expiry_time is not None and datetime.now() > self.expiry_time

    def should_retry(self) -> bool:
        """检查是否应该重试"""
        return self.retry_count < self.max_retries


@dataclass
class Subscription:
    """订阅配置"""

    subscription_id: str
    topic: str
    subscriber_id: str
    subscription_type: SubscriptionType
    filter_expression: str | None = None
    batch_size: int = 1
    max_wait_time: int = 1000  # 毫秒
    auto_ack: bool = True
    dead_letter_enabled: bool = True
    created_at: datetime = field(default_factory=datetime.now)

    def matches_message(self, message: Message) -> bool:
        """检查消息是否匹配订阅条件"""
        if self.topic != message.topic:
            return False

        if self.filter_expression:
            # 简单的过滤表达式匹配（实际实现会更复杂）
            return self.filter_expression in str(message.payload)

        return True


@dataclass
class EventStore:
    """事件存储配置"""

    store_id: str
    aggregate_type: str
    events: list[Event] = field(default_factory=list)
    snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    snapshot_frequency: int = 10  # 每10个事件创建一个快照

    def append_event(self, event: Event) -> bool:
        """追加事件"""
        if event.aggregate_type == self.aggregate_type:
            self.events.append(event)

            # 检查是否需要创建快照
            if len(self.events) % self.snapshot_frequency == 0:
                self._create_snapshot(event.aggregate_id)
            # 总是更新快照以反映最新状态
            else:
                self._create_snapshot(event.aggregate_id)

            return True
        return False

    def get_events(self, aggregate_id: str, from_version: int = 0) -> list[Event]:
        """获取聚合的事件"""
        return [
            event
            for event in self.events
            if event.aggregate_id == aggregate_id and event.version > from_version
        ]

    def _create_snapshot(self, aggregate_id: str):
        """创建快照"""
        events = self.get_events(aggregate_id)
        if events:
            # 简化的快照创建逻辑
            self.snapshots[aggregate_id] = {
                "aggregate_id": aggregate_id,
                "version": events[-1].version,
                "timestamp": datetime.now(),
                "data": {"event_count": len(events)},
            }


# 模拟类定义
class MockEventBus:
    """模拟事件总线"""

    def __init__(self):
        self.subscribers: dict[EventType, list[Callable]] = defaultdict(list)
        self.published_events: list[Event] = []
        self.processing_errors: list[dict[str, Any]] = []
        self.event_handlers: dict[str, Callable] = {}

    def subscribe(self, event_type: EventType, handler: Callable) -> str:
        """订阅事件"""
        handler_id = str(uuid.uuid4())
        self.subscribers[event_type].append(handler)
        self.event_handlers[handler_id] = handler
        return handler_id

    def unsubscribe(self, event_type: EventType, handler_id: str) -> bool:
        """取消订阅"""
        if handler_id in self.event_handlers:
            handler = self.event_handlers[handler_id]
            if handler in self.subscribers[event_type]:
                self.subscribers[event_type].remove(handler)
                del self.event_handlers[handler_id]
                return True
        return False

    def publish(self, event: Event) -> bool:
        """发布事件"""
        try:
            self.published_events.append(event)

            # 通知所有订阅者
            for handler in self.subscribers[event.event_type]:
                try:
                    handler(event)
                except Exception as e:
                    self.processing_errors.append(
                        {
                            "event_id": event.event_id,
                            "handler": str(handler),
                            "error": str(e),
                            "timestamp": datetime.now(),
                        }
                    )

            return True
        except Exception as e:
            self.processing_errors.append(
                {"event_id": event.event_id, "error": str(e), "timestamp": datetime.now()}
            )
            return False

    def get_published_events(self, event_type: EventType | None = None) -> list[Event]:
        """获取已发布的事件"""
        if event_type:
            return [e for e in self.published_events if e.event_type == event_type]
        return self.published_events.copy()


class MockMessageBroker:
    """模拟消息代理"""

    def __init__(self):
        self.topics: dict[str, list[Message]] = defaultdict(list)
        self.subscriptions: dict[str, Subscription] = {}
        self.message_handlers: dict[str, Callable] = {}
        self.delivery_confirmations: dict[str, bool] = {}
        self.dead_letter_queue: list[Message] = []
        self.processing_stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {"sent": 0, "delivered": 0, "failed": 0, "retried": 0}
        )

    def create_topic(self, topic_name: str) -> bool:
        """创建主题"""
        if topic_name not in self.topics:
            self.topics[topic_name] = []
            return True
        return False

    def subscribe(self, subscription: Subscription, handler: Callable) -> bool:
        """订阅主题"""
        self.subscriptions[subscription.subscription_id] = subscription
        self.message_handlers[subscription.subscription_id] = handler
        return True

    def unsubscribe(self, subscription_id: str) -> bool:
        """取消订阅"""
        if subscription_id in self.subscriptions:
            del self.subscriptions[subscription_id]
            del self.message_handlers[subscription_id]
            return True
        return False

    def publish(self, message: Message) -> bool:
        """发布消息"""
        try:
            if message.is_expired():
                return False

            # 确保主题存在
            if message.topic not in self.topics:
                self.create_topic(message.topic)

            self.topics[message.topic].append(message)
            self.processing_stats[message.topic]["sent"] += 1

            # 立即分发给匹配的订阅者
            self._distribute_message(message)

            return True
        except Exception:
            self.processing_stats[message.topic]["failed"] += 1
            return False

    def _distribute_message(self, message: Message):
        """分发消息给订阅者"""
        for subscription_id, subscription in self.subscriptions.items():
            if subscription.matches_message(message):
                handler = self.message_handlers[subscription_id]

                try:
                    # 根据订阅类型处理消息
                    if subscription.subscription_type == SubscriptionType.PUSH:
                        handler(message)
                        self.processing_stats[message.topic]["delivered"] += 1

                        if subscription.auto_ack:
                            self.delivery_confirmations[message.message_id] = True

                except Exception as e:
                    self.processing_stats[message.topic]["failed"] += 1

                    # 重试逻辑
                    if message.should_retry():
                        message.retry_count += 1
                        self.processing_stats[message.topic]["retried"] += 1
                        # 延迟重试（简化实现）
                        self.topics[message.topic].append(message)
                    else:
                        # 发送到死信队列
                        if message.dead_letter_topic:
                            dead_letter_msg = Message(
                                message_id=str(uuid.uuid4()),
                                topic=message.dead_letter_topic,
                                payload={
                                    "original_message": message.payload,
                                    "error": str(e),
                                    "retry_count": message.retry_count,
                                },
                            )
                            self.dead_letter_queue.append(dead_letter_msg)

    def get_messages(self, topic: str, limit: int = 10) -> list[Message]:
        """获取主题消息"""
        return self.topics[topic][:limit]

    def acknowledge(self, message_id: str) -> bool:
        """确认消息处理"""
        self.delivery_confirmations[message_id] = True
        return True


class MockEventStore:
    """模拟事件存储"""

    def __init__(self):
        self.stores: dict[str, EventStore] = {}
        self.global_event_log: list[Event] = []
        self.projections: dict[str, dict[str, Any]] = {}

    def get_or_create_store(self, aggregate_type: str) -> EventStore:
        """获取或创建事件存储"""
        if aggregate_type not in self.stores:
            self.stores[aggregate_type] = EventStore(
                store_id=str(uuid.uuid4()), aggregate_type=aggregate_type
            )
        return self.stores[aggregate_type]

    def append_event(self, event: Event) -> bool:
        """追加事件到存储"""
        store = self.get_or_create_store(event.aggregate_type)
        success = store.append_event(event)

        if success:
            self.global_event_log.append(event)
            self._update_projections(event)

        return success

    def get_events(
        self, aggregate_type: str, aggregate_id: str, from_version: int = 0
    ) -> list[Event]:
        """获取聚合事件"""
        if aggregate_type in self.stores:
            return self.stores[aggregate_type].get_events(aggregate_id, from_version)
        return []

    def get_all_events(self, from_timestamp: datetime | None = None) -> list[Event]:
        """获取所有事件"""
        if from_timestamp:
            return [e for e in self.global_event_log if e.timestamp >= from_timestamp]
        return self.global_event_log.copy()

    def _update_projections(self, event: Event):
        """更新投影"""
        projection_key = f"{event.aggregate_type}:{event.aggregate_id}"

        if projection_key not in self.projections:
            self.projections[projection_key] = {
                "aggregate_id": event.aggregate_id,
                "aggregate_type": event.aggregate_type,
                "version": 0,
                "last_updated": event.timestamp,
                "event_count": 0,
            }

        projection = self.projections[projection_key]
        projection["version"] = event.version
        projection["last_updated"] = event.timestamp
        projection["event_count"] += 1

        # 根据事件类型更新投影数据
        if event.event_type == EventType.USER_CREATED:
            projection["status"] = "active"
            projection["created_at"] = event.timestamp
        elif event.event_type == EventType.USER_DELETED:
            projection["status"] = "deleted"
            projection["deleted_at"] = event.timestamp

    def get_projection(self, aggregate_type: str, aggregate_id: str) -> dict[str, Any] | None:
        """获取投影"""
        projection_key = f"{aggregate_type}:{aggregate_id}"
        return self.projections.get(projection_key)


class MockSagaOrchestrator:
    """模拟Saga编排器"""

    def __init__(self, event_bus: MockEventBus, message_broker: MockMessageBroker):
        self.event_bus = event_bus
        self.message_broker = message_broker
        self.active_sagas: dict[str, dict[str, Any]] = {}
        self.completed_sagas: list[dict[str, Any]] = []
        self.failed_sagas: list[dict[str, Any]] = []

        # 订阅关键事件以处理Saga状态变化
        self.event_bus.subscribe(EventType.INVENTORY_UPDATED, self._handle_saga_event)
        self.event_bus.subscribe(EventType.PAYMENT_COMPLETED, self._handle_saga_event)
        self.event_bus.subscribe(EventType.PAYMENT_FAILED, self._handle_saga_event)

    def start_saga(self, saga_id: str, saga_type: str, initial_event: Event) -> bool:
        """启动Saga"""
        try:
            saga = {
                "saga_id": saga_id,
                "saga_type": saga_type,
                "status": "running",
                "steps": [],
                "current_step": 0,
                "started_at": datetime.now(),
                "correlation_id": initial_event.correlation_id or str(uuid.uuid4()),
                "compensations": [],  # 补偿操作
            }

            self.active_sagas[saga_id] = saga

            # 处理初始事件
            self._process_saga_step(saga, initial_event)

            return True
        except Exception:
            return False

    def _process_saga_step(self, saga: dict[str, Any], event: Event):
        """处理Saga步骤"""
        step = {
            "step_id": len(saga["steps"]) + 1,
            "event_type": event.event_type.value,
            "event_id": event.event_id,
            "processed_at": datetime.now(),
            "status": "completed",
        }

        saga["steps"].append(step)
        saga["current_step"] += 1

        # 根据Saga类型和当前步骤决定下一步操作
        if saga["saga_type"] == "order_processing":
            self._handle_order_saga(saga, event)
        elif saga["saga_type"] == "user_registration":
            self._handle_user_registration_saga(saga, event)

    def _handle_order_saga(self, saga: dict[str, Any], event: Event):
        """处理订单Saga"""
        if event.event_type == EventType.ORDER_PLACED:
            # 下一步：验证库存
            next_event = Event(
                event_id=str(uuid.uuid4()),
                event_type=EventType.INVENTORY_UPDATED,
                aggregate_id=event.aggregate_id,
                aggregate_type="inventory",
                event_data={"action": "reserve", "quantity": event.event_data.get("quantity", 1)},
                correlation_id=saga["correlation_id"],
            )
            self.event_bus.publish(next_event)

        elif event.event_type == EventType.INVENTORY_UPDATED:
            # 下一步：处理支付
            next_event = Event(
                event_id=str(uuid.uuid4()),
                event_type=EventType.PAYMENT_INITIATED,
                aggregate_id=event.aggregate_id,
                aggregate_type="payment",
                event_data={"amount": event.event_data.get("amount", 100)},
                correlation_id=saga["correlation_id"],
            )
            correlation_info = (
                f"Saga publishing PAYMENT_INITIATED event with correlation_id: "
                f"{next_event.correlation_id}"
            )
            print(correlation_info)
            self.event_bus.publish(next_event)

        elif event.event_type == EventType.PAYMENT_COMPLETED:
            # Saga完成
            self._complete_saga(saga["saga_id"])

        elif event.event_type == EventType.PAYMENT_FAILED:
            # 需要补偿
            self._compensate_saga(saga["saga_id"], "payment_failed")

    def _handle_user_registration_saga(self, saga: dict[str, Any], event: Event):
        """处理用户注册Saga"""
        if event.event_type == EventType.USER_CREATED:
            # 发送欢迎通知
            notification_event = Event(
                event_id=str(uuid.uuid4()),
                event_type=EventType.NOTIFICATION_SENT,
                aggregate_id=event.aggregate_id,
                aggregate_type="notification",
                event_data={"type": "welcome", "user_id": event.aggregate_id},
                correlation_id=saga["correlation_id"],
            )
            self.event_bus.publish(notification_event)

        elif event.event_type == EventType.NOTIFICATION_SENT:
            # Saga完成
            self._complete_saga(saga["saga_id"])

    def _complete_saga(self, saga_id: str):
        """完成Saga"""
        if saga_id in self.active_sagas:
            saga = self.active_sagas[saga_id]
            saga["status"] = "completed"
            saga["completed_at"] = datetime.now()

            self.completed_sagas.append(saga)
            del self.active_sagas[saga_id]

    def _compensate_saga(self, saga_id: str, reason: str):
        """补偿Saga"""
        if saga_id in self.active_sagas:
            saga = self.active_sagas[saga_id]
            saga["status"] = "compensating"

            # 执行补偿操作（简化实现）
            for step in reversed(saga["steps"]):
                compensation = {
                    "step_id": step["step_id"],
                    "compensation_action": f"undo_{step['event_type']}",
                    "executed_at": datetime.now(),
                }
                saga["compensations"].append(compensation)

            saga["status"] = "failed"
            saga["failed_at"] = datetime.now()
            saga["failure_reason"] = reason

            self.failed_sagas.append(saga)
            del self.active_sagas[saga_id]

    def _handle_saga_event(self, event: Event):
        """处理Saga相关事件"""
        # 只处理有correlation_id的事件
        if not event.correlation_id:
            return

        # 根据correlation_id找到对应的Saga
        for _saga_id, saga in list(self.active_sagas.items()):
            if saga["correlation_id"] == event.correlation_id:
                self._process_saga_step(saga, event)
                break


class MockEventSourcingRepository:
    """模拟事件溯源仓储"""

    def __init__(self, event_store: MockEventStore):
        self.event_store = event_store
        self.aggregate_cache: dict[str, dict[str, Any]] = {}

    def save_events(self, aggregate_id: str, events: list[Event], expected_version: int) -> bool:
        """保存事件"""
        try:
            # 版本冲突检查
            existing_events = self.event_store.get_events(events[0].aggregate_type, aggregate_id)
            current_version = len(existing_events)

            if current_version != expected_version:
                raise ValueError(
                    f"Version conflict: expected {expected_version}, got {current_version}"
                )

            # 保存所有事件
            for i, event in enumerate(events):
                event.version = current_version + i + 1
                self.event_store.append_event(event)

            # 清除缓存
            cache_key = f"{events[0].aggregate_type}:{aggregate_id}"
            if cache_key in self.aggregate_cache:
                del self.aggregate_cache[cache_key]

            return True
        except Exception:
            return False

    def get_aggregate(self, aggregate_type: str, aggregate_id: str) -> dict[str, Any] | None:
        """获取聚合根"""
        cache_key = f"{aggregate_type}:{aggregate_id}"

        # 检查缓存
        if cache_key in self.aggregate_cache:
            return self.aggregate_cache[cache_key]

        # 从事件重建聚合
        events = self.event_store.get_events(aggregate_type, aggregate_id)
        if not events:
            return None

        # 简化的聚合重建逻辑
        aggregate = {
            "id": aggregate_id,
            "type": aggregate_type,
            "version": events[-1].version,
            "created_at": events[0].timestamp,
            "updated_at": events[-1].timestamp,
            "event_count": len(events),
        }

        # 根据事件类型应用状态变更
        for event in events:
            self._apply_event_to_aggregate(aggregate, event)

        # 缓存聚合
        self.aggregate_cache[cache_key] = aggregate

        return aggregate

    def _apply_event_to_aggregate(self, aggregate: dict[str, Any], event: Event):
        """将事件应用到聚合"""
        if event.event_type == EventType.USER_CREATED:
            aggregate["status"] = "active"
            aggregate["email"] = event.event_data.get("email")
            aggregate["name"] = event.event_data.get("name")
        elif event.event_type == EventType.USER_UPDATED:
            aggregate["name"] = event.event_data.get("name", aggregate.get("name"))
            aggregate["email"] = event.event_data.get("email", aggregate.get("email"))
        elif event.event_type == EventType.USER_DELETED:
            aggregate["status"] = "deleted"
        elif event.event_type == EventType.ORDER_PLACED:
            aggregate["status"] = "placed"
            aggregate["total_amount"] = event.event_data.get("total_amount")
            aggregate["items"] = event.event_data.get("items", [])
        elif event.event_type == EventType.ORDER_CONFIRMED:
            aggregate["status"] = "confirmed"
        elif event.event_type == EventType.ORDER_SHIPPED:
            aggregate["status"] = "shipped"
            aggregate["tracking_number"] = event.event_data.get("tracking_number")
        elif event.event_type == EventType.ORDER_DELIVERED:
            aggregate["status"] = "delivered"
        elif event.event_type == EventType.ORDER_CANCELLED:
            aggregate["status"] = "cancelled"
            aggregate["cancellation_reason"] = event.event_data.get("reason")


class MockMessageDeduplicator:
    """模拟消息去重器"""

    def __init__(self, ttl_seconds: int = 3600):
        self.processed_messages: dict[str, datetime] = {}
        self.ttl_seconds = ttl_seconds
        self.duplicate_count = 0

    def is_duplicate(self, message: Message) -> bool:
        """检查消息是否重复"""
        # 清理过期记录
        self._cleanup_expired()

        # 生成去重键
        dedup_key = self._generate_dedup_key(message)

        if dedup_key in self.processed_messages:
            self.duplicate_count += 1
            return True

        # 记录消息
        self.processed_messages[dedup_key] = datetime.now()
        return False

    def _generate_dedup_key(self, message: Message) -> str:
        """生成去重键"""
        # 基于消息ID和关键内容生成去重键
        key_data = {
            "message_id": message.message_id,
            "topic": message.topic,
            "payload_hash": hash(json.dumps(message.payload, sort_keys=True)),
        }
        return json.dumps(key_data, sort_keys=True)

    def _cleanup_expired(self):
        """清理过期记录"""
        now = datetime.now()
        expired_keys = [
            key
            for key, timestamp in self.processed_messages.items()
            if (now - timestamp).total_seconds() > self.ttl_seconds
        ]

        for key in expired_keys:
            del self.processed_messages[key]


# 测试类
class TestEventDrivenMessagingBasic:
    """事件驱动架构和消息传递基础测试"""

    @pytest.fixture
    def event_bus(self):
        """创建事件总线"""
        return MockEventBus()

    @pytest.fixture
    def message_broker(self):
        """创建消息代理"""
        return MockMessageBroker()

    @pytest.fixture
    def event_store(self):
        """创建事件存储"""
        return MockEventStore()

    @pytest.fixture
    def deduplicator(self):
        """创建消息去重器"""
        return MockMessageDeduplicator()

    def test_event_publishing_and_subscription(self, event_bus):
        """测试事件发布和订阅"""
        received_events = []

        def event_handler(event: Event):
            received_events.append(event)

        # 订阅事件
        handler_id = event_bus.subscribe(EventType.USER_CREATED, event_handler)
        assert handler_id

        # 发布事件
        event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_CREATED,
            aggregate_id="user-123",
            aggregate_type="user",
            event_data={"name": "张三", "email": "zhangsan@example.com"},
        )

        success = event_bus.publish(event)
        assert success

        # 验证事件接收
        assert len(received_events) == 1
        assert received_events[0].event_id == event.event_id
        assert received_events[0].event_type == EventType.USER_CREATED

        # 取消订阅
        unsubscribe_success = event_bus.unsubscribe(EventType.USER_CREATED, handler_id)
        assert unsubscribe_success

        # 再次发布事件，不应该被接收
        another_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_CREATED,
            aggregate_id="user-456",
            aggregate_type="user",
            event_data={"name": "李四", "email": "lisi@example.com"},
        )

        event_bus.publish(another_event)
        assert len(received_events) == 1  # 仍然只有一个事件

    def test_message_publishing_and_consumption(self, message_broker):
        """测试消息发布和消费"""
        received_messages = []

        def message_handler(message: Message):
            received_messages.append(message)

        # 创建主题
        topic_name = "user-events"
        assert message_broker.create_topic(topic_name)

        # 创建订阅
        subscription = Subscription(
            subscription_id=str(uuid.uuid4()),
            topic=topic_name,
            subscriber_id="test-subscriber",
            subscription_type=SubscriptionType.PUSH,
        )

        assert message_broker.subscribe(subscription, message_handler)

        # 发布消息
        message = Message(
            message_id=str(uuid.uuid4()),
            topic=topic_name,
            payload={"user_id": "123", "action": "created"},
            priority=MessagePriority.NORMAL,
        )

        success = message_broker.publish(message)
        assert success

        # 验证消息接收
        assert len(received_messages) == 1
        assert received_messages[0].message_id == message.message_id
        assert received_messages[0].payload["user_id"] == "123"

        # 验证消息确认
        ack_success = message_broker.acknowledge(message.message_id)
        assert ack_success
        assert message_broker.delivery_confirmations[message.message_id] is True

    def test_event_store_operations(self, event_store):
        """测试事件存储操作"""
        # 创建用户事件
        user_created_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_CREATED,
            aggregate_id="user-789",
            aggregate_type="user",
            event_data={"name": "王五", "email": "wangwu@example.com"},
        )

        user_updated_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_UPDATED,
            aggregate_id="user-789",
            aggregate_type="user",
            event_data={"name": "王五五", "phone": "13800138000"},
            version=2,
        )

        # 保存事件
        assert event_store.append_event(user_created_event)
        assert event_store.append_event(user_updated_event)

        # 获取事件
        events = event_store.get_events("user", "user-789")
        assert len(events) == 2
        assert events[0].event_type == EventType.USER_CREATED
        assert events[1].event_type == EventType.USER_UPDATED

        # 获取投影
        projection = event_store.get_projection("user", "user-789")
        assert projection is not None
        assert projection["aggregate_id"] == "user-789"
        assert projection["version"] == 2
        assert projection["event_count"] == 2
        assert projection["status"] == "active"

    def test_message_deduplication(self, deduplicator):
        """测试消息去重"""
        # 创建消息
        message = Message(message_id="msg-001", topic="test-topic", payload={"data": "test"})

        # 第一次处理，不应该是重复
        assert not deduplicator.is_duplicate(message)

        # 第二次处理，应该是重复
        assert deduplicator.is_duplicate(message)

        # 验证重复计数
        assert deduplicator.duplicate_count == 1

        # 不同消息不应该被认为是重复
        different_message = Message(
            message_id="msg-002", topic="test-topic", payload={"data": "different"}
        )

        assert not deduplicator.is_duplicate(different_message)

    def test_message_expiry_and_retry(self, message_broker):
        """测试消息过期和重试"""
        # 创建即将过期的消息
        expiry_time = datetime.now() + timedelta(seconds=1)
        message = Message(
            message_id=str(uuid.uuid4()),
            topic="expiry-test",
            payload={"data": "expiring"},
            expiry_time=expiry_time,
            max_retries=2,
        )

        # 立即发布应该成功
        assert message_broker.publish(message)

        # 等待消息过期
        time.sleep(1.1)

        # 过期消息发布应该失败
        expired_message = Message(
            message_id=str(uuid.uuid4()),
            topic="expiry-test",
            payload={"data": "expired"},
            expiry_time=datetime.now() - timedelta(seconds=1),
        )

        assert not message_broker.publish(expired_message)

        # 测试重试机制
        retry_messages = []

        def failing_handler(msg: Message):
            retry_messages.append(msg)
            if msg.retry_count < 1:  # 第一次失败
                raise Exception("Simulated processing error")
            # 第二次成功

        subscription = Subscription(
            subscription_id=str(uuid.uuid4()),
            topic="retry-test",
            subscriber_id="retry-subscriber",
            subscription_type=SubscriptionType.PUSH,
        )

        message_broker.subscribe(subscription, failing_handler)

        retry_message = Message(
            message_id=str(uuid.uuid4()),
            topic="retry-test",
            payload={"data": "retry-test"},
            max_retries=2,
        )

        message_broker.publish(retry_message)

        # 验证重试统计
        stats = message_broker.processing_stats["retry-test"]
        assert stats["sent"] >= 1
        assert stats["retried"] >= 1

    def test_event_filtering_and_routing(self, message_broker):
        """测试事件过滤和路由"""
        # 创建不同的订阅者
        user_messages = []
        order_messages = []
        high_priority_messages = []

        def user_handler(message: Message):
            user_messages.append(message)

        def order_handler(message: Message):
            order_messages.append(message)

        def priority_handler(message: Message):
            high_priority_messages.append(message)

        # 创建主题
        message_broker.create_topic("user-events")
        message_broker.create_topic("order-events")
        message_broker.create_topic("priority-events")

        # 创建订阅
        user_subscription = Subscription(
            subscription_id="user-sub",
            topic="user-events",
            subscriber_id="user-service",
            subscription_type=SubscriptionType.PUSH,
            filter_expression="user",
        )

        order_subscription = Subscription(
            subscription_id="order-sub",
            topic="order-events",
            subscriber_id="order-service",
            subscription_type=SubscriptionType.PUSH,
            filter_expression="order",
        )

        priority_subscription = Subscription(
            subscription_id="priority-sub",
            topic="priority-events",
            subscriber_id="alert-service",
            subscription_type=SubscriptionType.PUSH,
        )

        message_broker.subscribe(user_subscription, user_handler)
        message_broker.subscribe(order_subscription, order_handler)
        message_broker.subscribe(priority_subscription, priority_handler)

        # 发布不同类型的消息
        messages = [
            Message(
                message_id="msg-user-1",
                topic="user-events",
                payload={"type": "user", "action": "created"},
                priority=MessagePriority.NORMAL,
            ),
            Message(
                message_id="msg-order-1",
                topic="order-events",
                payload={"type": "order", "action": "placed"},
                priority=MessagePriority.NORMAL,
            ),
            Message(
                message_id="msg-priority-1",
                topic="priority-events",
                payload={"type": "alert", "level": "critical"},
                priority=MessagePriority.CRITICAL,
            ),
        ]

        for message in messages:
            message_broker.publish(message)

        # 验证消息路由
        assert len(user_messages) == 1
        assert user_messages[0].payload["type"] == "user"

        assert len(order_messages) == 1
        assert order_messages[0].payload["type"] == "order"

        assert len(high_priority_messages) == 1
        assert high_priority_messages[0].payload["type"] == "alert"

    def test_dead_letter_queue_handling(self, message_broker):
        """测试死信队列处理"""
        failed_messages = []

        def always_failing_handler(message: Message):
            failed_messages.append(message)
            raise Exception("Always fails")

        # 创建主题和死信主题
        message_broker.create_topic("main-topic")
        message_broker.create_topic("dead-letter-topic")

        # 创建订阅
        subscription = Subscription(
            subscription_id="failing-sub",
            topic="main-topic",
            subscriber_id="failing-service",
            subscription_type=SubscriptionType.PUSH,
        )

        message_broker.subscribe(subscription, always_failing_handler)

        # 发布会失败的消息
        message = Message(
            message_id=str(uuid.uuid4()),
            topic="main-topic",
            payload={"data": "will-fail"},
            max_retries=2,
            dead_letter_topic="dead-letter-topic",
        )

        message_broker.publish(message)

        # 验证重试和死信队列
        # 由于处理器总是失败，消息应该被重试然后进入死信队列
        assert len(failed_messages) >= 1  # 至少处理了一次

        # 检查死信队列
        # 注意：在实际实现中，需要等待重试完成
        time.sleep(0.1)  # 给重试一些时间

        # 验证统计信息
        stats = message_broker.processing_stats["main-topic"]
        assert stats["sent"] >= 1
        assert stats["failed"] >= 1


class TestEventDrivenMessagingIntegration:
    """事件驱动架构和消息传递集成测试"""

    @pytest.fixture
    def integrated_system(self):
        """创建集成系统"""
        event_bus = MockEventBus()
        message_broker = MockMessageBroker()
        event_store = MockEventStore()
        saga_orchestrator = MockSagaOrchestrator(event_bus, message_broker)
        repository = MockEventSourcingRepository(event_store)
        deduplicator = MockMessageDeduplicator()

        # 连接event_bus和event_store，让发布的事件也存储到event_store中
        # 但要避免重复存储来自repository的事件
        original_publish = event_bus.publish

        def enhanced_publish(event: Event) -> bool:
            result = original_publish(event)
            if result:
                # 只有当事件不是来自repository保存时才存储到event_store
                # repository保存的事件已经通过save_events存储了
                existing_events = event_store.get_events(event.aggregate_type, event.aggregate_id)
                event_exists = any(e.event_id == event.event_id for e in existing_events)
                if not event_exists:
                    event_store.append_event(event)
            return result

        event_bus.publish = enhanced_publish

        return {
            "event_bus": event_bus,
            "message_broker": message_broker,
            "event_store": event_store,
            "saga_orchestrator": saga_orchestrator,
            "repository": repository,
            "deduplicator": deduplicator,
        }

    def test_end_to_end_order_processing_saga(self, integrated_system):
        """测试端到端订单处理Saga"""
        event_bus = integrated_system["event_bus"]
        saga_orchestrator = integrated_system["saga_orchestrator"]
        event_store = integrated_system["event_store"]

        # 启动订单处理Saga
        order_id = "order-001"
        saga_id = f"saga-{order_id}"

        initial_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.ORDER_PLACED,
            aggregate_id=order_id,
            aggregate_type="order",
            event_data={
                "customer_id": "customer-123",
                "items": [{"product_id": "prod-001", "quantity": 2}],
                "total_amount": 200.00,
            },
        )

        # 订阅相关事件以模拟其他服务
        processed_events = []

        def event_collector(event: Event):
            processed_events.append(event)

            # 模拟库存服务响应
            if event.event_type == EventType.INVENTORY_UPDATED:
                inventory_response = Event(
                    event_id=str(uuid.uuid4()),
                    event_type=EventType.INVENTORY_UPDATED,
                    aggregate_id=event.aggregate_id,
                    aggregate_type="inventory",
                    event_data={"status": "reserved", "quantity": 2},
                    correlation_id=event.correlation_id,
                )
                event_bus.publish(inventory_response)

            # 模拟支付服务响应
            elif event.event_type == EventType.PAYMENT_INITIATED:
                payment_response = Event(
                    event_id=str(uuid.uuid4()),
                    event_type=EventType.PAYMENT_COMPLETED,
                    aggregate_id=event.aggregate_id,
                    aggregate_type="payment",
                    event_data={"transaction_id": "txn-001", "amount": 200.00},
                    correlation_id=event.correlation_id,
                )
                event_bus.publish(payment_response)

        # 订阅所有相关事件
        for event_type in [
            EventType.INVENTORY_UPDATED,
            EventType.PAYMENT_INITIATED,
            EventType.PAYMENT_COMPLETED,
        ]:
            event_bus.subscribe(event_type, event_collector)

        # 启动Saga
        success = saga_orchestrator.start_saga(saga_id, "order_processing", initial_event)
        assert success

        # 等待处理完成
        time.sleep(0.1)

        # 验证Saga完成
        assert saga_id not in saga_orchestrator.active_sagas
        assert len(saga_orchestrator.completed_sagas) == 1

        completed_saga = saga_orchestrator.completed_sagas[0]
        assert completed_saga["saga_id"] == saga_id
        assert completed_saga["status"] == "completed"
        assert len(completed_saga["steps"]) >= 3  # 至少包含订单、库存、支付步骤

        # 验证事件存储
        all_events = event_store.get_all_events()
        assert len(all_events) >= 4  # 初始事件 + 库存事件 + 支付事件 + 响应事件

    def test_event_sourcing_with_snapshots(self, integrated_system):
        """测试事件溯源和快照"""
        repository = integrated_system["repository"]
        event_store = integrated_system["event_store"]

        user_id = "user-snapshot-test"

        # 创建多个事件以触发快照
        events = []
        for i in range(15):  # 超过快照频率(10)
            event = Event(
                event_id=str(uuid.uuid4()),
                event_type=EventType.USER_UPDATED if i > 0 else EventType.USER_CREATED,
                aggregate_id=user_id,
                aggregate_type="user",
                event_data={"name": f"用户{i}", "email": f"user{i}@example.com", "update_count": i},
            )
            events.append(event)

        # 保存事件
        success = repository.save_events(user_id, events, 0)
        assert success

        # 验证快照创建
        user_store = event_store.get_or_create_store("user")
        assert user_id in user_store.snapshots

        snapshot = user_store.snapshots[user_id]
        assert snapshot["aggregate_id"] == user_id
        assert snapshot["version"] == 15

        # 验证聚合重建
        aggregate = repository.get_aggregate("user", user_id)
        assert aggregate is not None
        assert aggregate["id"] == user_id
        assert aggregate["version"] == 15
        assert aggregate["event_count"] == 15
        assert aggregate["name"] == "用户14"  # 最后一次更新的名称
        assert aggregate["status"] == "active"

    def test_distributed_event_processing_with_partitioning(self, integrated_system):
        """测试分布式事件处理和分区"""
        integrated_system["event_bus"]
        message_broker = integrated_system["message_broker"]

        # 模拟多个分区的消息处理
        partition_handlers = {"partition-0": [], "partition-1": [], "partition-2": []}

        def create_partition_handler(partition_id: str):
            def handler(message: Message):
                partition_handlers[partition_id].append(message)

            return handler

        # 为每个分区创建订阅
        for partition_id in partition_handlers.keys():
            topic_name = f"events-{partition_id}"
            message_broker.create_topic(topic_name)

            subscription = Subscription(
                subscription_id=f"sub-{partition_id}",
                topic=topic_name,
                subscriber_id=f"processor-{partition_id}",
                subscription_type=SubscriptionType.PUSH,
            )

            message_broker.subscribe(subscription, create_partition_handler(partition_id))

        # 发布消息到不同分区（基于用户ID哈希）
        users = [f"user-{i}" for i in range(30)]

        for user_id in users:
            # 简单的分区策略：基于用户ID哈希
            partition_index = hash(user_id) % 3
            topic_name = f"events-partition-{partition_index}"

            message = Message(
                message_id=str(uuid.uuid4()),
                topic=topic_name,
                payload={
                    "user_id": user_id,
                    "event_type": "user_activity",
                    "timestamp": datetime.now().isoformat(),
                },
            )

            message_broker.publish(message)

        # 验证消息分布
        total_messages = sum(len(messages) for messages in partition_handlers.values())
        assert total_messages == 30

        # 验证每个分区都收到了消息
        for partition_id, messages in partition_handlers.items():
            assert len(messages) > 0, f"分区 {partition_id} 没有收到消息"

            # 验证分区内消息的用户ID一致性
            for message in messages:
                user_id = message.payload["user_id"]
                expected_partition = hash(user_id) % 3
                actual_partition = int(partition_id.split("-")[1])
                assert expected_partition == actual_partition

    def test_event_replay_and_projection_rebuild(self, integrated_system):
        """测试事件重放和投影重建"""
        event_store = integrated_system["event_store"]

        # 创建一系列用户事件
        user_events = [
            Event(
                event_id=str(uuid.uuid4()),
                event_type=EventType.USER_CREATED,
                aggregate_id="user-replay",
                aggregate_type="user",
                event_data={"name": "原始用户", "email": "original@example.com"},
            ),
            Event(
                event_id=str(uuid.uuid4()),
                event_type=EventType.USER_UPDATED,
                aggregate_id="user-replay",
                aggregate_type="user",
                event_data={"name": "更新用户", "phone": "13800138000"},
            ),
            Event(
                event_id=str(uuid.uuid4()),
                event_type=EventType.USER_UPDATED,
                aggregate_id="user-replay",
                aggregate_type="user",
                event_data={"email": "updated@example.com"},
            ),
        ]

        # 保存事件
        for event in user_events:
            event_store.append_event(event)

        # 获取初始投影
        initial_projection = event_store.get_projection("user", "user-replay")
        assert initial_projection is not None
        assert initial_projection["event_count"] == 3

        # 模拟投影损坏，需要重建
        event_store.projections.clear()

        # 重放事件重建投影
        all_events = event_store.get_all_events()
        for event in all_events:
            event_store._update_projections(event)

        # 验证投影重建
        rebuilt_projection = event_store.get_projection("user", "user-replay")
        assert rebuilt_projection is not None
        assert rebuilt_projection["event_count"] == 3
        assert rebuilt_projection["aggregate_id"] == "user-replay"
        assert rebuilt_projection["status"] == "active"

        # 验证投影数据一致性
        assert rebuilt_projection["version"] == initial_projection["version"]
        assert rebuilt_projection["event_count"] == initial_projection["event_count"]

    def test_saga_compensation_on_failure(self, integrated_system):
        """测试Saga失败时的补偿机制"""
        event_bus = integrated_system["event_bus"]
        saga_orchestrator = integrated_system["saga_orchestrator"]

        # 启动会失败的订单处理Saga
        order_id = "order-fail-001"
        saga_id = f"saga-{order_id}"

        correlation_id = str(uuid.uuid4())
        initial_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.ORDER_PLACED,
            aggregate_id=order_id,
            aggregate_type="order",
            event_data={
                "customer_id": "customer-456",
                "items": [{"product_id": "prod-002", "quantity": 1}],
                "total_amount": 100.00,
            },
            correlation_id=correlation_id,
        )

        # 订阅事件并模拟支付失败
        processed_events = set()

        def failing_event_handler(event: Event):
            event_info = (
                f"Failing event handler called with event: {event.event_type}, "
                f"correlation_id: {event.correlation_id}"
            )
            print(event_info)

            # 避免重复处理同一个事件
            event_key = f"{event.event_type.value}_{event.correlation_id}"
            if event_key in processed_events:
                print(f"Event {event_key} already processed, skipping")
                return
            processed_events.add(event_key)

            if event.event_type == EventType.PAYMENT_INITIATED:
                # 支付失败
                payment_failure = Event(
                    event_id=str(uuid.uuid4()),
                    event_type=EventType.PAYMENT_FAILED,
                    aggregate_id=event.aggregate_id,
                    aggregate_type="payment",
                    event_data={"error": "insufficient_funds", "amount": 100.00},
                    correlation_id=event.correlation_id,
                )
                payment_info = (
                    f"Publishing PAYMENT_FAILED event with correlation_id: "
                    f"{payment_failure.correlation_id}"
                )
                print(payment_info)
                event_bus.publish(payment_failure)

        # 添加库存处理器
        def inventory_handler(event: Event):
            inventory_info = (
                f"Inventory handler called with event: {event.event_type}, "
                f"correlation_id: {event.correlation_id}"
            )
            print(inventory_info)
            # 库存处理成功，不需要额外操作，Saga会自动处理
            pass

        # 订阅相关事件
        event_bus.subscribe(EventType.INVENTORY_UPDATED, inventory_handler)
        event_bus.subscribe(EventType.PAYMENT_INITIATED, failing_event_handler)

        # 启动Saga
        success = saga_orchestrator.start_saga(saga_id, "order_processing", initial_event)
        assert success

        # 等待处理完成
        time.sleep(0.1)

        # 验证Saga失败和补偿
        assert saga_id not in saga_orchestrator.active_sagas
        assert len(saga_orchestrator.failed_sagas) == 1

        failed_saga = saga_orchestrator.failed_sagas[0]
        assert failed_saga["saga_id"] == saga_id
        assert failed_saga["status"] == "failed"
        assert failed_saga["failure_reason"] == "payment_failed"
        assert len(failed_saga["compensations"]) > 0  # 应该有补偿操作

        # 验证补偿操作
        compensations = failed_saga["compensations"]
        assert any("undo_" in comp["compensation_action"] for comp in compensations)

    def test_high_throughput_message_processing(self, integrated_system):
        """测试高吞吐量消息处理"""
        message_broker = integrated_system["message_broker"]
        deduplicator = integrated_system["deduplicator"]

        # 创建多个主题和处理器
        topics = [f"high-throughput-{i}" for i in range(5)]
        processed_counts = {topic: 0 for topic in topics}
        processing_times = []

        def create_high_throughput_handler(topic_name: str):
            def handler(message: Message):
                start_time = time.time()

                # 检查重复
                if not deduplicator.is_duplicate(message):
                    processed_counts[topic_name] += 1

                    # 模拟处理时间
                    time.sleep(0.001)  # 1ms处理时间

                processing_times.append(time.time() - start_time)

            return handler

        # 为每个主题创建订阅
        for topic in topics:
            message_broker.create_topic(topic)

            subscription = Subscription(
                subscription_id=f"sub-{topic}",
                topic=topic,
                subscriber_id=f"processor-{topic}",
                subscription_type=SubscriptionType.PUSH,
                batch_size=10,  # 批量处理
            )

            message_broker.subscribe(subscription, create_high_throughput_handler(topic))

        # 并发发布大量消息
        total_messages = 1000
        messages_per_topic = total_messages // len(topics)

        start_time = time.time()

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = []

            for topic in topics:
                for i in range(messages_per_topic):
                    message = Message(
                        message_id=f"{topic}-msg-{i}",
                        topic=topic,
                        payload={
                            "sequence": i,
                            "data": f"high-throughput-data-{i}",
                            "timestamp": datetime.now().isoformat(),
                        },
                        priority=MessagePriority.HIGH,
                    )

                    future = executor.submit(message_broker.publish, message)
                    futures.append(future)

            # 等待所有消息发布完成
            for future in futures:
                future.result()

        end_time = time.time()

        # 等待消息处理完成
        time.sleep(0.5)

        # 验证处理结果
        total_processed = sum(processed_counts.values())
        assert total_processed == total_messages

        # 验证每个主题都处理了预期数量的消息
        for _topic, count in processed_counts.items():
            assert count == messages_per_topic

        # 验证处理性能
        processing_duration = end_time - start_time
        throughput = total_messages / processing_duration

        print(f"处理了 {total_messages} 条消息，耗时 {processing_duration:.2f} 秒")
        print(f"吞吐量: {throughput:.2f} 消息/秒")
        print(f"平均处理时间: {sum(processing_times) / len(processing_times) * 1000:.2f} 毫秒")

        # 基本性能断言
        assert throughput > 100  # 至少100消息/秒
        assert deduplicator.duplicate_count == 0  # 没有重复消息

    def test_cross_service_event_choreography(self, integrated_system):
        """测试跨服务事件编排"""
        event_bus = integrated_system["event_bus"]
        integrated_system["message_broker"]

        # 模拟多个微服务
        service_events = {
            "user-service": [],
            "order-service": [],
            "inventory-service": [],
            "payment-service": [],
            "notification-service": [],
        }

        # 用户服务：处理用户创建，发布用户创建事件
        def user_service_handler(event: Event):
            service_events["user-service"].append(event)

            if event.event_type == EventType.USER_CREATED:
                # 发布欢迎通知事件
                welcome_event = Event(
                    event_id=str(uuid.uuid4()),
                    event_type=EventType.NOTIFICATION_SENT,
                    aggregate_id=event.aggregate_id,
                    aggregate_type="notification",
                    event_data={
                        "type": "welcome",
                        "user_id": event.aggregate_id,
                        "message": "欢迎注册！",
                    },
                    correlation_id=event.correlation_id,
                )
                event_bus.publish(welcome_event)

        # 订单服务：处理订单事件
        def order_service_handler(event: Event):
            service_events["order-service"].append(event)

            if event.event_type == EventType.ORDER_PLACED:
                # 检查库存
                inventory_event = Event(
                    event_id=str(uuid.uuid4()),
                    event_type=EventType.INVENTORY_UPDATED,
                    aggregate_id="inventory-check",
                    aggregate_type="inventory",
                    event_data={
                        "action": "check",
                        "order_id": event.aggregate_id,
                        "items": event.event_data.get("items", []),
                    },
                    correlation_id=event.correlation_id,
                )
                event_bus.publish(inventory_event)

        # 库存服务：处理库存检查
        def inventory_service_handler(event: Event):
            service_events["inventory-service"].append(event)

            if (
                event.event_type == EventType.INVENTORY_UPDATED
                and event.event_data.get("action") == "check"
            ):
                # 库存充足，发布库存确认事件
                inventory_confirmed = Event(
                    event_id=str(uuid.uuid4()),
                    event_type=EventType.INVENTORY_UPDATED,
                    aggregate_id=event.event_data["order_id"],
                    aggregate_type="inventory",
                    event_data={
                        "action": "confirmed",
                        "order_id": event.event_data["order_id"],
                        "status": "available",
                    },
                    correlation_id=event.correlation_id,
                )
                event_bus.publish(inventory_confirmed)

        # 支付服务：处理支付
        def payment_service_handler(event: Event):
            service_events["payment-service"].append(event)

            if (
                event.event_type == EventType.INVENTORY_UPDATED
                and event.event_data.get("action") == "confirmed"
            ):
                # 库存确认后，发起支付
                payment_event = Event(
                    event_id=str(uuid.uuid4()),
                    event_type=EventType.PAYMENT_INITIATED,
                    aggregate_id=event.event_data["order_id"],
                    aggregate_type="payment",
                    event_data={"order_id": event.event_data["order_id"], "amount": 150.00},
                    correlation_id=event.correlation_id,
                )
                event_bus.publish(payment_event)

        # 通知服务：处理通知事件
        def notification_service_handler(event: Event):
            service_events["notification-service"].append(event)

        # 订阅各服务关心的事件
        event_bus.subscribe(EventType.USER_CREATED, user_service_handler)
        event_bus.subscribe(EventType.ORDER_PLACED, order_service_handler)
        event_bus.subscribe(EventType.INVENTORY_UPDATED, inventory_service_handler)
        event_bus.subscribe(EventType.INVENTORY_UPDATED, payment_service_handler)
        event_bus.subscribe(EventType.NOTIFICATION_SENT, notification_service_handler)

        # 启动事件编排：用户注册
        correlation_id = str(uuid.uuid4())

        user_created_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_CREATED,
            aggregate_id="user-choreography",
            aggregate_type="user",
            event_data={"name": "编排测试用户", "email": "choreography@example.com"},
            correlation_id=correlation_id,
        )

        event_bus.publish(user_created_event)

        # 启动订单处理编排
        order_placed_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.ORDER_PLACED,
            aggregate_id="order-choreography",
            aggregate_type="order",
            event_data={
                "customer_id": "user-choreography",
                "items": [{"product_id": "prod-003", "quantity": 1}],
                "total_amount": 150.00,
            },
            correlation_id=correlation_id,
        )

        event_bus.publish(order_placed_event)

        # 等待事件传播
        time.sleep(0.2)

        # 验证事件编排结果
        # 用户服务应该处理了用户创建事件
        assert len(service_events["user-service"]) == 1
        assert service_events["user-service"][0].event_type == EventType.USER_CREATED

        # 订单服务应该处理了订单事件
        assert len(service_events["order-service"]) == 1
        assert service_events["order-service"][0].event_type == EventType.ORDER_PLACED

        # 库存服务应该处理了库存检查和确认
        inventory_events = service_events["inventory-service"]
        assert len(inventory_events) >= 1
        assert any(e.event_data.get("action") == "check" for e in inventory_events)

        # 支付服务应该处理了库存确认事件
        payment_events = service_events["payment-service"]
        assert len(payment_events) >= 1

        # 通知服务应该收到欢迎通知
        notification_events = service_events["notification-service"]
        assert len(notification_events) >= 1
        assert notification_events[0].event_type == EventType.NOTIFICATION_SENT

        # 验证关联ID传播
        all_published_events = event_bus.get_published_events()
        correlated_events = [e for e in all_published_events if e.correlation_id == correlation_id]
        assert len(correlated_events) >= 4  # 至少包含用户创建、订单、库存、通知事件

    def test_event_versioning_and_schema_evolution(self, integrated_system):
        """测试事件版本控制和模式演进"""
        event_store = integrated_system["event_store"]

        # 创建不同版本的用户事件
        user_id = "user-versioning"

        # V1 事件：只有基本信息
        v1_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_CREATED,
            aggregate_id=user_id,
            aggregate_type="user",
            event_data={"name": "版本测试用户", "email": "version@example.com"},
            version=1,
            metadata={"schema_version": "1.0"},
        )

        # V2 事件：增加了电话字段
        v2_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_UPDATED,
            aggregate_id=user_id,
            aggregate_type="user",
            event_data={
                "name": "版本测试用户",
                "email": "version@example.com",
                "phone": "13800138000",  # 新增字段
                "preferences": {"language": "zh-CN"},  # 新增复杂字段
            },
            version=2,
            metadata={"schema_version": "2.0"},
        )

        # V3 事件：字段重命名和结构调整
        v3_event = Event(
            event_id=str(uuid.uuid4()),
            event_type=EventType.USER_UPDATED,
            aggregate_id=user_id,
            aggregate_type="user",
            event_data={
                "full_name": "版本测试用户V3",  # 字段重命名
                "contact": {  # 结构调整
                    "email": "version.v3@example.com",
                    "phone": "13800138001",
                },
                "settings": {  # 字段重命名
                    "locale": "zh-CN",
                    "theme": "dark",
                },
            },
            version=3,
            metadata={"schema_version": "3.0"},
        )

        # 保存不同版本的事件
        events = [v1_event, v2_event, v3_event]
        for event in events:
            event_store.append_event(event)

        # 获取所有事件
        stored_events = event_store.get_events("user", user_id)
        assert len(stored_events) == 3

        # 验证版本信息
        schema_versions = [event.metadata.get("schema_version") for event in stored_events]
        assert "1.0" in schema_versions
        assert "2.0" in schema_versions
        assert "3.0" in schema_versions

        # 模拟向后兼容的事件处理
        def process_user_event_with_compatibility(event: Event) -> dict[str, Any]:
            """兼容不同版本事件的处理器"""
            schema_version = event.metadata.get("schema_version", "1.0")
            event_data = event.event_data

            # 标准化处理结果
            result = {
                "user_id": event.aggregate_id,
                "event_version": schema_version,
                "processed_at": datetime.now(),
            }

            if schema_version == "1.0":
                result.update(
                    {
                        "name": event_data.get("name"),
                        "email": event_data.get("email"),
                        "phone": None,
                        "preferences": {},
                    }
                )
            elif schema_version == "2.0":
                result.update(
                    {
                        "name": event_data.get("name"),
                        "email": event_data.get("email"),
                        "phone": event_data.get("phone"),
                        "preferences": event_data.get("preferences", {}),
                    }
                )
            elif schema_version == "3.0":
                # 处理结构变化
                contact = event_data.get("contact", {})
                settings = event_data.get("settings", {})

                result.update(
                    {
                        "name": event_data.get("full_name"),  # 字段重命名
                        "email": contact.get("email"),
                        "phone": contact.get("phone"),
                        "preferences": {
                            "language": settings.get("locale"),
                            "theme": settings.get("theme"),
                        },
                    }
                )

            return result

        # 处理所有版本的事件
        processed_results = []
        for event in stored_events:
            result = process_user_event_with_compatibility(event)
            processed_results.append(result)

        # 验证兼容性处理
        assert len(processed_results) == 3

        # V1 事件处理结果
        v1_result = processed_results[0]
        assert v1_result["event_version"] == "1.0"
        assert v1_result["name"] == "版本测试用户"
        assert v1_result["phone"] is None

        # V2 事件处理结果
        v2_result = processed_results[1]
        assert v2_result["event_version"] == "2.0"
        assert v2_result["phone"] == "13800138000"
        assert v2_result["preferences"]["language"] == "zh-CN"

        # V3 事件处理结果
        v3_result = processed_results[2]
        assert v3_result["event_version"] == "3.0"
        assert v3_result["name"] == "版本测试用户V3"
        assert v3_result["email"] == "version.v3@example.com"
        assert v3_result["preferences"]["theme"] == "dark"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
