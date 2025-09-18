#!/usr/bin/env python3
"""
消息队列和事件处理集成测试

本模块提供消息队列系统、事件处理、异步通信等功能的集成测试。
测试覆盖：
- 消息发布和订阅
- 事件驱动架构
- 消息路由和过滤
- 死信队列处理
- 消息持久化和恢复
- 负载均衡和分区
- 事务性消息处理
- 消息重试和幂等性
"""

import random
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


# 枚举类定义
class MessageType(Enum):
    """消息类型枚举"""

    COMMAND = "command"
    EVENT = "event"
    QUERY = "query"
    NOTIFICATION = "notification"
    HEARTBEAT = "heartbeat"
    ERROR = "error"


class MessagePriority(Enum):
    """消息优先级枚举"""

    LOW = 1
    NORMAL = 2
    HIGH = 3
    CRITICAL = 4
    URGENT = 5


class DeliveryMode(Enum):
    """投递模式枚举"""

    AT_MOST_ONCE = "at_most_once"  # 最多一次
    AT_LEAST_ONCE = "at_least_once"  # 至少一次
    EXACTLY_ONCE = "exactly_once"  # 恰好一次


class QueueType(Enum):
    """队列类型枚举"""

    DIRECT = "direct"  # 直接队列
    TOPIC = "topic"  # 主题队列
    FANOUT = "fanout"  # 广播队列
    HEADERS = "headers"  # 头部匹配队列
    PRIORITY = "priority"  # 优先级队列
    DELAY = "delay"  # 延迟队列
    DEAD_LETTER = "dead_letter"  # 死信队列


class ConsumerState(Enum):
    """消费者状态枚举"""

    IDLE = "idle"
    CONSUMING = "consuming"
    PROCESSING = "processing"
    ERROR = "error"
    STOPPED = "stopped"


class MessageStatus(Enum):
    """消息状态枚举"""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"
    DEAD_LETTER = "dead_letter"


# 数据类定义
@dataclass
class Message:
    """消息数据类"""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: MessageType = MessageType.EVENT
    topic: str = ""
    payload: Any = None
    headers: dict[str, Any] = field(default_factory=dict)
    priority: MessagePriority = MessagePriority.NORMAL
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: datetime | None = None
    retry_count: int = 0
    max_retries: int = 3
    delivery_mode: DeliveryMode = DeliveryMode.AT_LEAST_ONCE
    correlation_id: str | None = None
    reply_to: str | None = None
    content_type: str = "application/json"
    encoding: str = "utf-8"
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return datetime.now() > self.expires_at

    @property
    def can_retry(self) -> bool:
        return self.retry_count < self.max_retries

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "id": self.id,
            "type": self.type.value,
            "topic": self.topic,
            "payload": self.payload,
            "headers": self.headers,
            "priority": self.priority.value,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "retry_count": self.retry_count,
            "max_retries": self.max_retries,
            "delivery_mode": self.delivery_mode.value,
            "correlation_id": self.correlation_id,
            "reply_to": self.reply_to,
            "content_type": self.content_type,
            "encoding": self.encoding,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Message":
        """从字典创建消息"""
        msg = cls(
            id=data["id"],
            type=MessageType(data["type"]),
            topic=data["topic"],
            payload=data["payload"],
            headers=data.get("headers", {}),
            priority=MessagePriority(data.get("priority", MessagePriority.NORMAL.value)),
            retry_count=data.get("retry_count", 0),
            max_retries=data.get("max_retries", 3),
            delivery_mode=DeliveryMode(data.get("delivery_mode", DeliveryMode.AT_LEAST_ONCE.value)),
            correlation_id=data.get("correlation_id"),
            reply_to=data.get("reply_to"),
            content_type=data.get("content_type", "application/json"),
            encoding=data.get("encoding", "utf-8"),
            metadata=data.get("metadata", {}),
        )

        if data.get("created_at"):
            msg.created_at = datetime.fromisoformat(data["created_at"])
        if data.get("expires_at"):
            msg.expires_at = datetime.fromisoformat(data["expires_at"])

        return msg


@dataclass
class QueueConfig:
    """队列配置数据类"""

    name: str
    queue_type: QueueType = QueueType.DIRECT
    durable: bool = True
    auto_delete: bool = False
    max_length: int | None = None
    max_priority: int = 5
    message_ttl: int | None = None  # 秒
    dead_letter_exchange: str | None = None
    dead_letter_routing_key: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConsumerConfig:
    """消费者配置数据类"""

    queue_name: str
    consumer_tag: str = field(default_factory=lambda: f"consumer_{uuid.uuid4().hex[:8]}")
    auto_ack: bool = False
    exclusive: bool = False
    prefetch_count: int = 1
    prefetch_size: int = 0
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class MessageStats:
    """消息统计数据类"""

    published: int = 0
    consumed: int = 0
    acknowledged: int = 0
    rejected: int = 0
    redelivered: int = 0
    expired: int = 0
    dead_lettered: int = 0
    processing_time_total: float = 0.0
    avg_processing_time: float = 0.0

    def update_avg_processing_time(self):
        if self.consumed > 0:
            self.avg_processing_time = self.processing_time_total / self.consumed


@dataclass
class EventPattern:
    """事件模式数据类"""

    pattern: str
    event_type: str | None = None
    source: str | None = None
    headers: dict[str, Any] = field(default_factory=dict)
    priority_min: MessagePriority | None = None
    priority_max: MessagePriority | None = None


# 模拟类定义
class MockMessageQueue:
    """模拟消息队列"""

    def __init__(self, config: QueueConfig):
        self.config = config
        self.messages = deque()
        self.dead_letter_messages = deque()
        self.consumers = {}
        self.stats = MessageStats()
        self.is_running = True
        self._lock = threading.RLock()

        # 优先级队列支持
        if config.queue_type == QueueType.PRIORITY:
            self.priority_queues = {i: deque() for i in range(1, config.max_priority + 1)}

    def publish(self, message: Message) -> bool:
        """发布消息"""
        with self._lock:
            if not self.is_running:
                return False

            # 检查队列长度限制
            if self.config.max_length and len(self.messages) >= self.config.max_length:
                return False

            # 检查消息是否过期
            if message.is_expired:
                self.stats.expired += 1
                return False

            # 设置消息TTL
            if self.config.message_ttl and not message.expires_at:
                message.expires_at = datetime.now() + timedelta(seconds=self.config.message_ttl)

            # 根据队列类型处理消息
            if self.config.queue_type == QueueType.PRIORITY:
                priority = min(message.priority.value, self.config.max_priority)
                self.priority_queues[priority].append(message)
            else:
                self.messages.append(message)

            self.stats.published += 1
            return True

    def consume(self, consumer_config: ConsumerConfig, callback: Callable[[Message], bool]) -> str:
        """注册消费者"""
        with self._lock:
            consumer_id = consumer_config.consumer_tag

            consumer = {
                "config": consumer_config,
                "callback": callback,
                "state": ConsumerState.IDLE,
                "processed_count": 0,
                "error_count": 0,
                "last_activity": datetime.now(),
            }

            self.consumers[consumer_id] = consumer
            return consumer_id

    def start_consuming(self, consumer_id: str) -> bool:
        """开始消费消息"""
        if consumer_id not in self.consumers:
            return False

        consumer = self.consumers[consumer_id]
        consumer["state"] = ConsumerState.CONSUMING

        # 启动消费线程
        thread = threading.Thread(target=self._consume_messages, args=(consumer_id,), daemon=True)
        thread.start()

        return True

    def _consume_messages(self, consumer_id: str):
        """消费消息的内部方法"""
        consumer = self.consumers[consumer_id]
        consumer["config"]
        callback = consumer["callback"]

        while self.is_running and consumer["state"] == ConsumerState.CONSUMING:
            try:
                message = self._get_next_message()
                if message is None:
                    time.sleep(0.01)  # 短暂休息
                    continue

                # 检查消息是否过期
                if message.is_expired:
                    self._handle_expired_message(message)
                    continue

                consumer["state"] = ConsumerState.PROCESSING
                consumer["last_activity"] = datetime.now()

                start_time = time.time()

                try:
                    # 调用回调处理消息
                    success = callback(message)

                    processing_time = time.time() - start_time
                    self.stats.processing_time_total += processing_time

                    if success:
                        self._acknowledge_message(message)
                        consumer["processed_count"] += 1
                    else:
                        self._reject_message(message)
                        consumer["error_count"] += 1

                except Exception as e:
                    self._handle_processing_error(message, e)
                    consumer["error_count"] += 1

                finally:
                    consumer["state"] = ConsumerState.CONSUMING
                    self.stats.consumed += 1
                    self.stats.update_avg_processing_time()

            except Exception:
                consumer["state"] = ConsumerState.ERROR
                time.sleep(1)  # 错误后等待

    def _get_next_message(self) -> Message | None:
        """获取下一条消息"""
        with self._lock:
            if self.config.queue_type == QueueType.PRIORITY:
                # 优先级队列：从高优先级开始
                for priority in range(self.config.max_priority, 0, -1):
                    if self.priority_queues[priority]:
                        return self.priority_queues[priority].popleft()
                return None
            else:
                return self.messages.popleft() if self.messages else None

    def _acknowledge_message(self, message: Message):
        """确认消息"""
        self.stats.acknowledged += 1

    def _reject_message(self, message: Message, requeue: bool = True):
        """拒绝消息"""
        self.stats.rejected += 1

        if requeue and message.can_retry:
            message.retry_count += 1
            self.stats.redelivered += 1

            # 重新入队
            if self.config.queue_type == QueueType.PRIORITY:
                priority = min(message.priority.value, self.config.max_priority)
                self.priority_queues[priority].appendleft(message)
            else:
                self.messages.appendleft(message)
        else:
            self._send_to_dead_letter(message)

    def _handle_expired_message(self, message: Message):
        """处理过期消息"""
        self.stats.expired += 1
        self._send_to_dead_letter(message)

    def _handle_processing_error(self, message: Message, error: Exception):
        """处理处理错误"""
        message.metadata["last_error"] = str(error)
        message.metadata["error_timestamp"] = datetime.now().isoformat()

        self._reject_message(message)

    def _send_to_dead_letter(self, message: Message):
        """发送到死信队列"""
        message.metadata["dead_letter_timestamp"] = datetime.now().isoformat()
        message.metadata["dead_letter_reason"] = "max_retries_exceeded"

        self.dead_letter_messages.append(message)
        self.stats.dead_lettered += 1

    def stop_consuming(self, consumer_id: str) -> bool:
        """停止消费"""
        if consumer_id in self.consumers:
            self.consumers[consumer_id]["state"] = ConsumerState.STOPPED
            return True
        return False

    def get_queue_info(self) -> dict[str, Any]:
        """获取队列信息"""
        with self._lock:
            if self.config.queue_type == QueueType.PRIORITY:
                message_count = sum(len(q) for q in self.priority_queues.values())
            else:
                message_count = len(self.messages)

            return {
                "name": self.config.name,
                "type": self.config.queue_type.value,
                "message_count": message_count,
                "consumer_count": len(
                    [
                        c
                        for c in self.consumers.values()
                        if c["state"] in [ConsumerState.CONSUMING, ConsumerState.PROCESSING]
                    ]
                ),
                "dead_letter_count": len(self.dead_letter_messages),
                "stats": self.stats,
            }

    def purge(self) -> int:
        """清空队列"""
        with self._lock:
            if self.config.queue_type == QueueType.PRIORITY:
                count = sum(len(q) for q in self.priority_queues.values())
                for q in self.priority_queues.values():
                    q.clear()
            else:
                count = len(self.messages)
                self.messages.clear()

            return count

    def close(self):
        """关闭队列"""
        self.is_running = False
        for consumer in self.consumers.values():
            consumer["state"] = ConsumerState.STOPPED


class MockEventBus:
    """模拟事件总线"""

    def __init__(self):
        self.subscribers = defaultdict(list)  # topic -> [handlers]
        self.pattern_subscribers = []  # [(pattern, handler)]
        self.event_history = []
        self.stats = {
            "events_published": 0,
            "events_delivered": 0,
            "delivery_failures": 0,
            "subscribers_count": 0,
        }
        self._lock = threading.RLock()

    def subscribe(
        self, topic: str, handler: Callable[[Message], None], pattern: EventPattern | None = None
    ) -> str:
        """订阅事件"""
        with self._lock:
            subscription_id = str(uuid.uuid4())

            subscription = {
                "id": subscription_id,
                "handler": handler,
                "pattern": pattern,
                "created_at": datetime.now(),
                "message_count": 0,
                "error_count": 0,
            }

            if pattern:
                self.pattern_subscribers.append((pattern, subscription))
            else:
                self.subscribers[topic].append(subscription)

            self.stats["subscribers_count"] += 1
            return subscription_id

    def unsubscribe(self, subscription_id: str) -> bool:
        """取消订阅"""
        with self._lock:
            # 从主题订阅中查找
            for _topic, subscriptions in self.subscribers.items():
                for i, sub in enumerate(subscriptions):
                    if sub["id"] == subscription_id:
                        subscriptions.pop(i)
                        self.stats["subscribers_count"] -= 1
                        return True

            # 从模式订阅中查找
            for i, (_pattern, sub) in enumerate(self.pattern_subscribers):
                if sub["id"] == subscription_id:
                    self.pattern_subscribers.pop(i)
                    self.stats["subscribers_count"] -= 1
                    return True

            return False

    def publish(self, message: Message) -> int:
        """发布事件"""
        with self._lock:
            self.event_history.append(message)
            self.stats["events_published"] += 1

            delivered_count = 0

            # 直接主题匹配
            if message.topic in self.subscribers:
                for subscription in self.subscribers[message.topic]:
                    if self._deliver_message(message, subscription):
                        delivered_count += 1

            # 模式匹配
            for pattern, subscription in self.pattern_subscribers:
                if self._match_pattern(message, pattern):
                    if self._deliver_message(message, subscription):
                        delivered_count += 1

            self.stats["events_delivered"] += delivered_count
            return delivered_count

    def _match_pattern(self, message: Message, pattern: EventPattern) -> bool:
        """检查消息是否匹配模式"""
        # 简单的通配符匹配
        if pattern.pattern != "*" and not self._wildcard_match(message.topic, pattern.pattern):
            return False

        # 事件类型匹配
        if pattern.event_type and message.type.value != pattern.event_type:
            return False

        # 来源匹配
        if pattern.source and message.headers.get("source") != pattern.source:
            return False

        # 优先级范围匹配
        if pattern.priority_min and message.priority.value < pattern.priority_min.value:
            return False
        if pattern.priority_max and message.priority.value > pattern.priority_max.value:
            return False

        # 头部匹配
        for key, value in pattern.headers.items():
            if message.headers.get(key) != value:
                return False

        return True

    def _wildcard_match(self, text: str, pattern: str) -> bool:
        """通配符匹配"""
        if "*" not in pattern:
            return text == pattern

        parts = pattern.split("*")
        if len(parts) == 2:
            prefix, suffix = parts
            return text.startswith(prefix) and text.endswith(suffix)

        # 更复杂的通配符匹配可以在这里实现
        return True

    def _deliver_message(self, message: Message, subscription: dict[str, Any]) -> bool:
        """投递消息给订阅者"""
        try:
            subscription["handler"](message)
            subscription["message_count"] += 1
            return True
        except Exception:
            subscription["error_count"] += 1
            self.stats["delivery_failures"] += 1
            return False

    def get_stats(self) -> dict[str, Any]:
        """获取统计信息"""
        with self._lock:
            return self.stats.copy()

    def get_event_history(self, limit: int = 100) -> list[Message]:
        """获取事件历史"""
        with self._lock:
            return self.event_history[-limit:]

    def clear_history(self):
        """清空事件历史"""
        with self._lock:
            self.event_history.clear()


# 测试类
class TestMessageQueueEventBasic:
    """消息队列和事件处理基础测试"""

    @pytest.fixture
    def queue_system(self):
        """创建队列系统fixture"""
        return {
            "direct_queue": MockMessageQueue(
                QueueConfig(name="test_direct", queue_type=QueueType.DIRECT)
            ),
            "priority_queue": MockMessageQueue(
                QueueConfig(name="test_priority", queue_type=QueueType.PRIORITY, max_priority=5)
            ),
            "event_bus": MockEventBus(),
        }

    def test_basic_message_publishing_and_consuming(self, queue_system):
        """测试基本消息发布和消费"""
        queue = queue_system["direct_queue"]
        received_messages = []

        def message_handler(message: Message) -> bool:
            received_messages.append(message)
            return True

        # 注册消费者
        consumer_config = ConsumerConfig(queue_name="test_direct")
        consumer_id = queue.consume(consumer_config, message_handler)

        # 发布消息
        test_messages = [
            Message(type=MessageType.COMMAND, topic="test.command", payload={"action": "create"}),
            Message(type=MessageType.EVENT, topic="test.event", payload={"event": "user_created"}),
            Message(type=MessageType.QUERY, topic="test.query", payload={"query": "get_user"}),
        ]

        for msg in test_messages:
            assert queue.publish(msg) is True

        # 开始消费
        assert queue.start_consuming(consumer_id) is True

        # 等待消息处理
        time.sleep(0.5)

        # 验证消息接收
        assert len(received_messages) == len(test_messages)

        for i, received_msg in enumerate(received_messages):
            original_msg = test_messages[i]
            assert received_msg.id == original_msg.id
            assert received_msg.type == original_msg.type
            assert received_msg.topic == original_msg.topic
            assert received_msg.payload == original_msg.payload

        # 验证统计信息
        stats = queue.stats
        assert stats.published == len(test_messages)
        assert stats.consumed == len(test_messages)
        assert stats.acknowledged == len(test_messages)

        # 获取队列信息
        queue_info = queue.get_queue_info()
        assert queue_info["message_count"] == 0  # 所有消息都被消费
        assert queue_info["consumer_count"] == 1

        print("Basic message publishing and consuming test completed:")
        print(f"  - Published: {stats.published}")
        print(f"  - Consumed: {stats.consumed}")
        print(f"  - Acknowledged: {stats.acknowledged}")
        print(f"  - Avg processing time: {stats.avg_processing_time * 1000:.2f}ms")

        # 清理
        queue.stop_consuming(consumer_id)
        queue.close()

    def test_priority_queue_message_ordering(self, queue_system):
        """测试优先级队列消息排序"""
        queue = queue_system["priority_queue"]
        received_messages = []

        def priority_handler(message: Message) -> bool:
            received_messages.append(message)
            return True

        # 注册消费者
        consumer_config = ConsumerConfig(queue_name="test_priority")
        consumer_id = queue.consume(consumer_config, priority_handler)

        # 发布不同优先级的消息
        messages = [
            Message(topic="test.low", payload="low priority", priority=MessagePriority.LOW),
            Message(
                topic="test.critical",
                payload="critical priority",
                priority=MessagePriority.CRITICAL,
            ),
            Message(
                topic="test.normal", payload="normal priority", priority=MessagePriority.NORMAL
            ),
            Message(topic="test.high", payload="high priority", priority=MessagePriority.HIGH),
            Message(
                topic="test.urgent", payload="urgent priority", priority=MessagePriority.URGENT
            ),
        ]

        # 随机顺序发布
        random.shuffle(messages)
        for msg in messages:
            assert queue.publish(msg) is True

        # 开始消费
        assert queue.start_consuming(consumer_id) is True
        time.sleep(0.5)

        # 验证消息按优先级顺序接收
        assert len(received_messages) == len(messages)

        expected_order = [
            MessagePriority.URGENT,
            MessagePriority.CRITICAL,
            MessagePriority.HIGH,
            MessagePriority.NORMAL,
            MessagePriority.LOW,
        ]

        for i, msg in enumerate(received_messages):
            assert msg.priority == expected_order[i]

        print("Priority queue message ordering test completed:")
        print(f"  - Message order: {[msg.priority.name for msg in received_messages]}")

        queue.stop_consuming(consumer_id)
        queue.close()

    def test_event_bus_subscription_and_publishing(self, queue_system):
        """测试事件总线订阅和发布"""
        event_bus = queue_system["event_bus"]
        received_events = []

        def event_handler(message: Message):
            received_events.append(message)

        # 订阅不同主题
        sub1 = event_bus.subscribe("user.created", event_handler)
        sub2 = event_bus.subscribe("user.updated", event_handler)
        sub3 = event_bus.subscribe("user.*", event_handler, EventPattern(pattern="user.*"))

        # 发布事件
        events = [
            Message(
                type=MessageType.EVENT,
                topic="user.created",
                payload={"user_id": 1, "name": "Alice"},
            ),
            Message(
                type=MessageType.EVENT,
                topic="user.updated",
                payload={"user_id": 1, "name": "Alice Updated"},
            ),
            Message(type=MessageType.EVENT, topic="user.deleted", payload={"user_id": 1}),
            Message(type=MessageType.EVENT, topic="order.created", payload={"order_id": 100}),
        ]

        delivered_counts = []
        for event in events:
            count = event_bus.publish(event)
            delivered_counts.append(count)

        # 验证事件投递
        assert delivered_counts[0] == 2  # user.created: 直接订阅 + 模式订阅
        assert delivered_counts[1] == 2  # user.updated: 直接订阅 + 模式订阅
        assert delivered_counts[2] == 1  # user.deleted: 仅模式订阅
        assert delivered_counts[3] == 0  # order.created: 无订阅

        # 验证接收的事件数量
        expected_received = 2 + 2 + 1  # 总共5个事件投递
        assert len(received_events) == expected_received

        # 验证统计信息
        stats = event_bus.get_stats()
        assert stats["events_published"] == len(events)
        assert stats["events_delivered"] == sum(delivered_counts)
        assert stats["subscribers_count"] == 3

        print("Event bus subscription and publishing test completed:")
        print(f"  - Events published: {stats['events_published']}")
        print(f"  - Events delivered: {stats['events_delivered']}")
        print(f"  - Subscribers: {stats['subscribers_count']}")

        # 清理订阅
        event_bus.unsubscribe(sub1)
        event_bus.unsubscribe(sub2)
        event_bus.unsubscribe(sub3)

    def test_message_retry_and_dead_letter_handling(self, queue_system):
        """测试消息重试和死信处理"""
        queue = queue_system["direct_queue"]
        processing_attempts = []

        def failing_handler(message: Message) -> bool:
            processing_attempts.append(message.id)
            # 模拟处理失败
            if len(processing_attempts) <= 3:  # 前3次失败
                return False
            return True

        # 注册消费者
        consumer_config = ConsumerConfig(queue_name="test_direct")
        consumer_id = queue.consume(consumer_config, failing_handler)

        # 发布会失败的消息
        failing_message = Message(
            topic="test.failing",
            payload={"data": "will fail"},
            max_retries=2,  # 最多重试2次
        )

        assert queue.publish(failing_message) is True

        # 开始消费
        assert queue.start_consuming(consumer_id) is True
        time.sleep(1.0)  # 等待重试完成

        # 验证重试次数
        message_attempts = [
            attempt for attempt in processing_attempts if attempt == failing_message.id
        ]
        assert len(message_attempts) == 3  # 初始尝试 + 2次重试

        # 验证死信队列
        queue_info = queue.get_queue_info()
        assert queue_info["dead_letter_count"] == 1

        # 验证统计信息
        stats = queue.stats
        assert stats.rejected > 0
        assert stats.dead_lettered == 1

        print("Message retry and dead letter handling test completed:")
        print(f"  - Processing attempts: {len(message_attempts)}")
        print(f"  - Dead letter messages: {queue_info['dead_letter_count']}")
        print(f"  - Rejected messages: {stats.rejected}")

        queue.stop_consuming(consumer_id)
        queue.close()

    def test_message_expiration_handling(self, queue_system):
        """测试消息过期处理"""
        queue = queue_system["direct_queue"]
        received_messages = []

        def expiration_handler(message: Message) -> bool:
            received_messages.append(message)
            return True

        # 注册消费者
        consumer_config = ConsumerConfig(queue_name="test_direct")
        consumer_id = queue.consume(consumer_config, expiration_handler)

        # 发布即将过期的消息
        now = datetime.now()
        messages = [
            Message(topic="test.normal", payload="normal message"),
            Message(
                topic="test.expired",
                payload="expired message",
                expires_at=now - timedelta(seconds=1),
            ),  # 已过期
            Message(
                topic="test.expiring",
                payload="expiring message",
                expires_at=now + timedelta(milliseconds=100),
            ),  # 即将过期
        ]

        for msg in messages:
            queue.publish(msg)

        # 等待消息过期
        time.sleep(0.2)

        # 开始消费
        assert queue.start_consuming(consumer_id) is True
        time.sleep(0.5)

        # 验证只有未过期的消息被处理
        assert len(received_messages) == 1
        assert received_messages[0].topic == "test.normal"

        # 验证过期统计
        stats = queue.stats
        assert stats.expired >= 1  # 至少有一个过期消息

        print("Message expiration handling test completed:")
        print(f"  - Received messages: {len(received_messages)}")
        print(f"  - Expired messages: {stats.expired}")

        queue.stop_consuming(consumer_id)
        queue.close()


class TestMessageQueueEventIntegration:
    """消息队列和事件处理集成测试"""

    @pytest.fixture
    def integrated_system(self):
        """创建集成系统fixture"""
        return {
            "queues": {
                "commands": MockMessageQueue(
                    QueueConfig(name="commands", queue_type=QueueType.PRIORITY, max_priority=5)
                ),
                "events": MockMessageQueue(QueueConfig(name="events", queue_type=QueueType.FANOUT)),
                "notifications": MockMessageQueue(
                    QueueConfig(
                        name="notifications",
                        queue_type=QueueType.DIRECT,
                        message_ttl=300,  # 5分钟TTL
                    )
                ),
            },
            "event_bus": MockEventBus(),
            "message_router": {},
            "stats_collector": defaultdict(int),
        }

    def test_end_to_end_message_workflow(self, integrated_system):
        """测试端到端消息工作流"""
        queues = integrated_system["queues"]
        event_bus = integrated_system["event_bus"]
        stats = integrated_system["stats_collector"]

        # 工作流状态跟踪
        workflow_state = {
            "commands_processed": [],
            "events_generated": [],
            "notifications_sent": [],
        }

        def command_processor(message: Message) -> bool:
            """命令处理器"""
            workflow_state["commands_processed"].append(message)
            stats["commands_processed"] += 1

            # 处理命令后生成事件
            if message.payload.get("action") == "create_user":
                event = Message(
                    type=MessageType.EVENT,
                    topic="user.created",
                    payload={
                        "user_id": message.payload.get("user_id"),
                        "timestamp": datetime.now().isoformat(),
                    },
                    correlation_id=message.id,
                )
                event_bus.publish(event)

            return True

        def event_handler(message: Message):
            """事件处理器"""
            workflow_state["events_generated"].append(message)
            stats["events_handled"] += 1

            # 事件处理后发送通知
            if message.topic == "user.created":
                notification = Message(
                    type=MessageType.NOTIFICATION,
                    topic="notification.email",
                    payload={
                        "recipient": "admin@example.com",
                        "subject": "New User Created",
                        "body": f"User {message.payload.get('user_id')} has been created",
                    },
                    correlation_id=message.correlation_id,
                )
                queues["notifications"].publish(notification)

        def notification_processor(message: Message) -> bool:
            """通知处理器"""
            workflow_state["notifications_sent"].append(message)
            stats["notifications_sent"] += 1
            return True

        # 设置消费者
        cmd_consumer = queues["commands"].consume(
            ConsumerConfig(queue_name="commands"), command_processor
        )

        notif_consumer = queues["notifications"].consume(
            ConsumerConfig(queue_name="notifications"), notification_processor
        )

        # 订阅事件
        event_bus.subscribe("user.created", event_handler)

        # 启动消费者
        queues["commands"].start_consuming(cmd_consumer)
        queues["notifications"].start_consuming(notif_consumer)

        # 发送创建用户命令
        create_user_commands = [
            Message(
                type=MessageType.COMMAND,
                topic="command.create_user",
                payload={"action": "create_user", "user_id": i, "name": f"User{i}"},
                priority=MessagePriority.HIGH,
            )
            for i in range(1, 6)
        ]

        for cmd in create_user_commands:
            queues["commands"].publish(cmd)

        # 等待工作流完成
        time.sleep(2.0)

        # 验证工作流完整性
        assert len(workflow_state["commands_processed"]) == 5
        assert len(workflow_state["events_generated"]) == 5
        assert len(workflow_state["notifications_sent"]) == 5

        # 验证关联ID传递
        for i in range(5):
            cmd = workflow_state["commands_processed"][i]
            event = workflow_state["events_generated"][i]
            notification = workflow_state["notifications_sent"][i]

            assert event.correlation_id == cmd.id
            assert notification.correlation_id == cmd.id

        # 验证统计信息
        assert stats["commands_processed"] == 5
        assert stats["events_handled"] == 5
        assert stats["notifications_sent"] == 5

        print("End-to-end message workflow test completed:")
        print(f"  - Commands processed: {stats['commands_processed']}")
        print(f"  - Events handled: {stats['events_handled']}")
        print(f"  - Notifications sent: {stats['notifications_sent']}")

        # 清理
        for queue in queues.values():
            queue.close()

    def test_message_routing_and_filtering(self, integrated_system):
        """测试消息路由和过滤"""
        queues = integrated_system["queues"]
        event_bus = integrated_system["event_bus"]

        # 路由规则和过滤器
        routing_results = {"high_priority": [], "user_events": [], "error_notifications": []}

        def high_priority_handler(message: Message) -> bool:
            if message.priority.value >= MessagePriority.HIGH.value:
                routing_results["high_priority"].append(message)
            return True

        def user_event_handler(message: Message):
            if message.topic.startswith("user."):
                routing_results["user_events"].append(message)

        def error_notification_handler(message: Message) -> bool:
            if message.type == MessageType.ERROR:
                routing_results["error_notifications"].append(message)
            return True

        # 设置路由和过滤
        cmd_consumer = queues["commands"].consume(
            ConsumerConfig(queue_name="commands"), high_priority_handler
        )

        # 事件过滤订阅
        event_bus.subscribe("user.*", user_event_handler, EventPattern(pattern="user.*"))

        notif_consumer = queues["notifications"].consume(
            ConsumerConfig(queue_name="notifications"), error_notification_handler
        )

        # 启动消费者
        queues["commands"].start_consuming(cmd_consumer)
        queues["notifications"].start_consuming(notif_consumer)

        # 发送各种消息
        test_messages = [
            # 高优先级命令
            Message(
                type=MessageType.COMMAND,
                topic="cmd.urgent",
                payload={"action": "urgent_task"},
                priority=MessagePriority.URGENT,
            ),
            Message(
                type=MessageType.COMMAND,
                topic="cmd.normal",
                payload={"action": "normal_task"},
                priority=MessagePriority.NORMAL,
            ),
            # 用户事件
            Message(type=MessageType.EVENT, topic="user.login", payload={"user_id": 1}),
            Message(type=MessageType.EVENT, topic="order.created", payload={"order_id": 100}),
            # 错误通知
            Message(
                type=MessageType.ERROR,
                topic="error.system",
                payload={"error": "database connection failed"},
            ),
            Message(
                type=MessageType.NOTIFICATION,
                topic="notif.info",
                payload={"message": "system update"},
            ),
        ]

        # 发布消息
        for msg in test_messages[:2]:
            queues["commands"].publish(msg)

        for msg in test_messages[2:4]:
            event_bus.publish(msg)

        for msg in test_messages[4:]:
            queues["notifications"].publish(msg)

        # 等待处理
        time.sleep(1.0)

        # 验证路由结果
        assert len(routing_results["high_priority"]) == 1  # 只有urgent命令
        assert routing_results["high_priority"][0].priority == MessagePriority.URGENT

        assert len(routing_results["user_events"]) == 1  # 只有user.login事件
        assert routing_results["user_events"][0].topic == "user.login"

        assert len(routing_results["error_notifications"]) == 1  # 只有错误通知
        assert routing_results["error_notifications"][0].type == MessageType.ERROR

        print("Message routing and filtering test completed:")
        print(f"  - High priority messages: {len(routing_results['high_priority'])}")
        print(f"  - User events: {len(routing_results['user_events'])}")
        print(f"  - Error notifications: {len(routing_results['error_notifications'])}")

        # 清理
        for queue in queues.values():
            queue.close()

    def test_concurrent_message_processing(self, integrated_system):
        """测试并发消息处理"""
        queues = integrated_system["queues"]
        processing_stats = {
            "processed_count": 0,
            "processing_times": [],
            "concurrent_processors": set(),
            "errors": [],
        }
        processing_lock = threading.Lock()

        def concurrent_processor(message: Message) -> bool:
            thread_id = threading.current_thread().ident
            start_time = time.time()

            with processing_lock:
                processing_stats["concurrent_processors"].add(thread_id)

            try:
                # 模拟处理时间
                processing_time = random.uniform(0.01, 0.1)
                time.sleep(processing_time)

                # 模拟偶发错误
                if random.random() < 0.1:  # 10%错误率
                    raise Exception(f"Random processing error for message {message.id}")

                with processing_lock:
                    processing_stats["processed_count"] += 1
                    processing_stats["processing_times"].append(time.time() - start_time)

                return True

            except Exception as e:
                with processing_lock:
                    processing_stats["errors"].append(str(e))
                return False

        # 创建多个消费者模拟并发处理
        consumers = []
        for i in range(3):  # 3个并发消费者
            consumer_id = queues["commands"].consume(
                ConsumerConfig(
                    queue_name="commands", consumer_tag=f"concurrent_consumer_{i}", prefetch_count=2
                ),
                concurrent_processor,
            )
            consumers.append(consumer_id)
            queues["commands"].start_consuming(consumer_id)

        # 发布大量消息
        message_count = 50
        for i in range(message_count):
            message = Message(
                type=MessageType.COMMAND,
                topic=f"cmd.batch_{i}",
                payload={"batch_id": i, "data": f"batch_data_{i}"},
                priority=random.choice(list(MessagePriority)),
            )
            queues["commands"].publish(message)

        # 等待处理完成
        time.sleep(3.0)

        # 验证并发处理结果
        total_processed = processing_stats["processed_count"]
        total_errors = len(processing_stats["errors"])
        concurrent_threads = len(processing_stats["concurrent_processors"])

        assert total_processed + total_errors <= message_count
        assert concurrent_threads >= 2  # 至少有2个线程参与处理

        # 计算性能指标
        if processing_stats["processing_times"]:
            avg_processing_time = sum(processing_stats["processing_times"]) / len(
                processing_stats["processing_times"]
            )
            max_processing_time = max(processing_stats["processing_times"])
            min_processing_time = min(processing_stats["processing_times"])
        else:
            avg_processing_time = max_processing_time = min_processing_time = 0

        print("Concurrent message processing test completed:")
        print(f"  - Messages processed: {total_processed}")
        print(f"  - Processing errors: {total_errors}")
        print(f"  - Concurrent threads: {concurrent_threads}")
        print(f"  - Avg processing time: {avg_processing_time * 1000:.2f}ms")
        min_time_ms = f"{min_processing_time * 1000:.2f}"
        max_time_ms = f"{max_processing_time * 1000:.2f}"
        print(f"  - Processing time range: {min_time_ms}ms - {max_time_ms}ms")

        # 清理
        for consumer_id in consumers:
            queues["commands"].stop_consuming(consumer_id)
        queues["commands"].close()

    def test_message_persistence_and_recovery(self, integrated_system):
        """测试消息持久化和恢复"""
        queues = integrated_system["queues"]

        # 模拟持久化存储
        persistent_storage = {"messages": [], "checkpoints": {}, "recovery_log": []}

        def persistent_processor(message: Message) -> bool:
            # 模拟处理前持久化
            persistent_storage["messages"].append(message.to_dict())

            # 模拟检查点
            persistent_storage["checkpoints"][message.id] = {
                "status": "processing",
                "timestamp": datetime.now().isoformat(),
            }

            # 模拟处理
            time.sleep(0.01)

            # 模拟系统崩溃（随机失败）
            if random.random() < 0.2:  # 20%崩溃率
                persistent_storage["recovery_log"].append(
                    {
                        "message_id": message.id,
                        "status": "crashed",
                        "timestamp": datetime.now().isoformat(),
                    }
                )
                return False

            # 成功处理
            persistent_storage["checkpoints"][message.id] = {
                "status": "completed",
                "timestamp": datetime.now().isoformat(),
            }

            return True

        # 设置持久化消费者
        consumer_id = queues["commands"].consume(
            ConsumerConfig(queue_name="commands"), persistent_processor
        )

        queues["commands"].start_consuming(consumer_id)

        # 发布需要持久化的消息
        persistent_messages = [
            Message(
                type=MessageType.COMMAND,
                topic=f"persistent.cmd_{i}",
                payload={"data": f"persistent_data_{i}", "important": True},
                delivery_mode=DeliveryMode.EXACTLY_ONCE,
            )
            for i in range(20)
        ]

        for msg in persistent_messages:
            queues["commands"].publish(msg)

        # 等待处理
        time.sleep(2.0)

        # 模拟系统恢复
        recovery_stats = {
            "total_messages": len(persistent_storage["messages"]),
            "completed": 0,
            "crashed": 0,
            "recovered": 0,
        }

        for _msg_id, checkpoint in persistent_storage["checkpoints"].items():
            if checkpoint["status"] == "completed":
                recovery_stats["completed"] += 1
            elif checkpoint["status"] == "processing":
                recovery_stats["crashed"] += 1

        # 模拟恢复处理
        for recovery_entry in persistent_storage["recovery_log"]:
            if recovery_entry["status"] == "crashed":
                # 重新处理崩溃的消息
                recovery_stats["recovered"] += 1

        # 验证持久化和恢复
        assert recovery_stats["total_messages"] == len(persistent_messages)
        assert recovery_stats["completed"] + recovery_stats["crashed"] <= len(persistent_messages)

        print("Message persistence and recovery test completed:")
        print(f"  - Total messages: {recovery_stats['total_messages']}")
        print(f"  - Completed: {recovery_stats['completed']}")
        print(f"  - Crashed: {recovery_stats['crashed']}")
        print(f"  - Recovered: {recovery_stats['recovered']}")
        recovery_rate = recovery_stats["recovered"] / max(recovery_stats["crashed"], 1) * 100
        print(f"  - Recovery rate: {recovery_rate:.1f}%")

        # 清理
        queues["commands"].stop_consuming(consumer_id)
        queues["commands"].close()

    def test_load_balancing_and_partitioning(self, integrated_system):
        """测试负载均衡和分区"""
        queues = integrated_system["queues"]

        # 分区处理统计
        partition_stats = defaultdict(
            lambda: {"processed_count": 0, "processor_id": None, "processing_times": []}
        )

        def partitioned_processor(processor_id: str):
            def processor(message: Message) -> bool:
                start_time = time.time()

                # 根据消息内容确定分区
                partition_key = message.payload.get("partition_key", "default")

                # 模拟处理
                processing_time = random.uniform(0.01, 0.05)
                time.sleep(processing_time)

                # 记录统计
                partition_stats[partition_key]["processed_count"] += 1
                partition_stats[partition_key]["processor_id"] = processor_id
                partition_stats[partition_key]["processing_times"].append(time.time() - start_time)

                return True

            return processor

        # 创建多个处理器模拟负载均衡
        processors = []
        for i in range(4):  # 4个处理器
            processor_id = f"processor_{i}"
            consumer_id = queues["commands"].consume(
                ConsumerConfig(
                    queue_name="commands", consumer_tag=f"lb_consumer_{i}", prefetch_count=1
                ),
                partitioned_processor(processor_id),
            )
            processors.append((processor_id, consumer_id))
            queues["commands"].start_consuming(consumer_id)

        # 发布分区消息
        partitions = ["partition_A", "partition_B", "partition_C", "partition_D"]
        messages_per_partition = 15

        for partition in partitions:
            for i in range(messages_per_partition):
                message = Message(
                    type=MessageType.COMMAND,
                    topic=f"partitioned.{partition}",
                    payload={
                        "partition_key": partition,
                        "data": f"{partition}_data_{i}",
                        "sequence": i,
                    },
                    priority=MessagePriority.NORMAL,
                )
                queues["commands"].publish(message)

        # 等待处理完成
        time.sleep(3.0)

        # 分析负载均衡效果
        total_processed = sum(stats["processed_count"] for stats in partition_stats.values())
        partition_distribution = {}
        processor_workload = defaultdict(int)

        for partition, stats in partition_stats.items():
            partition_distribution[partition] = stats["processed_count"]
            if stats["processor_id"]:
                processor_workload[stats["processor_id"]] += stats["processed_count"]

        # 计算负载均衡指标
        if processor_workload:
            workload_values = list(processor_workload.values())
            avg_workload = sum(workload_values) / len(workload_values)
            workload_variance = sum((w - avg_workload) ** 2 for w in workload_values) / len(
                workload_values
            )
            load_balance_score = (
                1 - (workload_variance / (avg_workload**2)) if avg_workload > 0 else 0
            )
        else:
            load_balance_score = 0

        # 验证分区和负载均衡
        assert total_processed == len(partitions) * messages_per_partition
        assert len(partition_stats) == len(partitions)
        assert len(processor_workload) <= len(processors)

        print("Load balancing and partitioning test completed:")
        print(f"  - Total processed: {total_processed}")
        print(f"  - Partitions: {len(partition_stats)}")
        print(f"  - Active processors: {len(processor_workload)}")
        print(f"  - Load balance score: {load_balance_score:.3f}")
        print(f"  - Partition distribution: {dict(partition_distribution)}")
        print(f"  - Processor workload: {dict(processor_workload)}")

        # 清理
        for _processor_id, consumer_id in processors:
            queues["commands"].stop_consuming(consumer_id)
        queues["commands"].close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
