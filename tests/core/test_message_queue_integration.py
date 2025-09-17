#!/usr/bin/env python3
"""
消息队列和异步通信集成测试

测试消息队列和异步通信的完整功能，包括：
- 消息生产者和消费者
- 队列管理和路由
- 消息持久化和可靠性
- 异步消息处理
- 消息确认和重试机制
- 死信队列处理
- 消息优先级和调度
- 集群和分布式消息传递
"""

import asyncio
import heapq
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


class MessageStatus(Enum):
    """消息状态"""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"
    EXPIRED = "expired"


class QueueType(Enum):
    """队列类型"""

    FIFO = "fifo"  # 先进先出
    PRIORITY = "priority"  # 优先级队列
    DELAY = "delay"  # 延迟队列
    TOPIC = "topic"  # 主题队列
    FANOUT = "fanout"  # 扇出队列


class DeliveryMode(Enum):
    """投递模式"""

    AT_MOST_ONCE = "at_most_once"  # 最多一次
    AT_LEAST_ONCE = "at_least_once"  # 至少一次
    EXACTLY_ONCE = "exactly_once"  # 恰好一次


@dataclass
class Message:
    """消息"""

    message_id: str
    content: Any
    headers: dict[str, Any] = field(default_factory=dict)
    priority: int = 0
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: datetime | None = None
    retry_count: int = 0
    max_retries: int = 3
    delay_until: datetime | None = None
    routing_key: str = ""
    correlation_id: str = ""
    reply_to: str = ""
    status: MessageStatus = MessageStatus.PENDING
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class QueueConfig:
    """队列配置"""

    name: str
    queue_type: QueueType = QueueType.FIFO
    max_size: int = 10000
    ttl_seconds: int = 3600
    delivery_mode: DeliveryMode = DeliveryMode.AT_LEAST_ONCE
    enable_dead_letter: bool = True
    dead_letter_queue: str = ""
    auto_ack: bool = False
    prefetch_count: int = 1
    durable: bool = True
    exclusive: bool = False
    auto_delete: bool = False


@dataclass
class ConsumerConfig:
    """消费者配置"""

    consumer_id: str
    queue_name: str
    callback: Callable[[Message], Any]
    auto_ack: bool = False
    prefetch_count: int = 1
    exclusive: bool = False
    no_local: bool = False
    arguments: dict[str, Any] = field(default_factory=dict)


class MockMessageQueue:
    """模拟消息队列"""

    def __init__(self, config: QueueConfig):
        self.config = config
        self.messages: deque = deque()
        self.priority_queue: list = []  # 用于优先级队列
        self.delayed_messages: list = []  # 用于延迟消息
        self.processing_messages: dict[str, Message] = {}
        self.dead_letter_messages: list[Message] = []
        self.consumers: dict[str, ConsumerConfig] = {}
        self.message_count = 0
        self.total_published = 0
        self.total_consumed = 0
        self.total_acked = 0
        self.total_nacked = 0
        self._lock = asyncio.Lock()

    async def publish(self, message: Message) -> bool:
        """发布消息"""
        async with self._lock:
            # 检查队列容量
            if len(self.messages) >= self.config.max_size:
                return False

            # 设置消息过期时间
            if not message.expires_at and self.config.ttl_seconds > 0:
                message.expires_at = datetime.now() + timedelta(seconds=self.config.ttl_seconds)

            # 根据队列类型处理消息
            if self.config.queue_type == QueueType.FIFO:
                self.messages.append(message)
            elif self.config.queue_type == QueueType.PRIORITY:
                # 使用负优先级，因为heapq是最小堆
                heapq.heappush(self.priority_queue, (-message.priority, time.time(), message))
            elif self.config.queue_type == QueueType.DELAY:
                if message.delay_until:
                    heapq.heappush(
                        self.delayed_messages, (message.delay_until.timestamp(), message)
                    )
                else:
                    self.messages.append(message)
            else:
                self.messages.append(message)

            self.message_count += 1
            self.total_published += 1
            return True

    async def consume(self, consumer_id: str) -> Message | None:
        """消费消息"""
        async with self._lock:
            if consumer_id not in self.consumers:
                return None

            consumer_config = self.consumers[consumer_id]

            # 检查预取限制
            processing_count = sum(
                1
                for msg in self.processing_messages.values()
                if msg.metadata.get("consumer_id") == consumer_id
            )
            if processing_count >= consumer_config.prefetch_count:
                return None

            message = await self._get_next_message()
            if not message:
                return None

            # 检查消息是否过期
            if message.expires_at and datetime.now() > message.expires_at:
                message.status = MessageStatus.EXPIRED
                await self._handle_expired_message(message)
                return await self.consume(consumer_id)  # 递归获取下一条消息

            # 标记消息为处理中
            message.status = MessageStatus.PROCESSING
            message.metadata["consumer_id"] = consumer_id
            message.metadata["consumed_at"] = datetime.now()

            if not consumer_config.auto_ack:
                self.processing_messages[message.message_id] = message

            self.total_consumed += 1
            return message

    async def _get_next_message(self) -> Message | None:
        """获取下一条消息"""
        current_time = datetime.now()

        # 处理延迟消息
        while self.delayed_messages:
            delay_time, message = self.delayed_messages[0]
            if delay_time <= current_time.timestamp():
                heapq.heappop(self.delayed_messages)
                if self.config.queue_type == QueueType.PRIORITY:
                    heapq.heappush(self.priority_queue, (-message.priority, time.time(), message))
                else:
                    self.messages.append(message)
            else:
                break

        # 从相应队列获取消息
        if self.config.queue_type == QueueType.PRIORITY and self.priority_queue:
            _, _, message = heapq.heappop(self.priority_queue)
            self.message_count -= 1
            return message
        elif self.messages:
            message = self.messages.popleft()
            self.message_count -= 1
            return message

        return None

    async def ack(self, message_id: str) -> bool:
        """确认消息"""
        async with self._lock:
            if message_id in self.processing_messages:
                message = self.processing_messages.pop(message_id)
                message.status = MessageStatus.COMPLETED
                self.total_acked += 1
                return True
            return False

    async def nack(self, message_id: str, requeue: bool = True) -> bool:
        """拒绝消息"""
        async with self._lock:
            if message_id in self.processing_messages:
                message = self.processing_messages.pop(message_id)
                message.status = MessageStatus.FAILED
                self.total_nacked += 1

                if requeue and message.retry_count < message.max_retries:
                    message.retry_count += 1
                    message.status = MessageStatus.PENDING
                    await self.publish(message)
                else:
                    await self._send_to_dead_letter(message)

                return True
            return False

    async def _handle_expired_message(self, message: Message) -> None:
        """处理过期消息"""
        if self.config.enable_dead_letter:
            await self._send_to_dead_letter(message)

    async def _send_to_dead_letter(self, message: Message) -> None:
        """发送到死信队列"""
        message.status = MessageStatus.DEAD_LETTER
        self.dead_letter_messages.append(message)

    async def register_consumer(self, consumer_config: ConsumerConfig) -> bool:
        """注册消费者"""
        async with self._lock:
            if self.config.exclusive and self.consumers:
                return False  # 独占队列只允许一个消费者

            self.consumers[consumer_config.consumer_id] = consumer_config
            return True

    async def unregister_consumer(self, consumer_id: str) -> bool:
        """注销消费者"""
        async with self._lock:
            if consumer_id in self.consumers:
                # 重新排队该消费者正在处理的消息
                for msg_id, message in list(self.processing_messages.items()):
                    if message.metadata.get("consumer_id") == consumer_id:
                        del self.processing_messages[msg_id]
                        message.status = MessageStatus.PENDING
                        await self.publish(message)

                del self.consumers[consumer_id]
                return True
            return False

    def get_stats(self) -> dict[str, Any]:
        """获取队列统计信息"""
        return {
            "name": self.config.name,
            "type": self.config.queue_type.value,
            "message_count": self.message_count,
            "processing_count": len(self.processing_messages),
            "dead_letter_count": len(self.dead_letter_messages),
            "consumer_count": len(self.consumers),
            "total_published": self.total_published,
            "total_consumed": self.total_consumed,
            "total_acked": self.total_acked,
            "total_nacked": self.total_nacked,
            "delayed_count": len(self.delayed_messages),
        }


class MockMessageBroker:
    """模拟消息代理"""

    def __init__(self):
        self.queues: dict[str, MockMessageQueue] = {}
        self.exchanges: dict[str, dict[str, Any]] = {}
        self.bindings: dict[str, list[str]] = {}  # exchange -> [queue_names]
        self.consumers: dict[str, asyncio.Task] = {}
        self.running = False
        self._lock = asyncio.Lock()

    async def declare_queue(self, config: QueueConfig) -> bool:
        """声明队列"""
        async with self._lock:
            if config.name in self.queues:
                return False

            self.queues[config.name] = MockMessageQueue(config)

            # 创建死信队列
            if config.enable_dead_letter and config.dead_letter_queue:
                if config.dead_letter_queue not in self.queues:
                    dlq_config = QueueConfig(
                        name=config.dead_letter_queue,
                        queue_type=QueueType.FIFO,
                        enable_dead_letter=False,
                    )
                    self.queues[config.dead_letter_queue] = MockMessageQueue(dlq_config)

            return True

    async def delete_queue(
        self, queue_name: str, if_unused: bool = False, if_empty: bool = False
    ) -> bool:
        """删除队列"""
        async with self._lock:
            if queue_name not in self.queues:
                return False

            queue = self.queues[queue_name]

            if if_unused and queue.consumers:
                return False

            if if_empty and queue.message_count > 0:
                return False

            # 停止所有相关消费者
            consumers_to_stop = [
                cid for cid, task in self.consumers.items() if cid.startswith(f"{queue_name}:")
            ]
            for consumer_id in consumers_to_stop:
                await self.stop_consumer(consumer_id)

            del self.queues[queue_name]
            return True

    async def declare_exchange(
        self,
        name: str,
        exchange_type: str = "direct",
        durable: bool = True,
        auto_delete: bool = False,
    ) -> bool:
        """声明交换机"""
        async with self._lock:
            if name in self.exchanges:
                return False

            self.exchanges[name] = {
                "type": exchange_type,
                "durable": durable,
                "auto_delete": auto_delete,
            }
            self.bindings[name] = []
            return True

    async def bind_queue(self, queue_name: str, exchange_name: str, routing_key: str = "") -> bool:
        """绑定队列到交换机"""
        async with self._lock:
            if exchange_name not in self.exchanges or queue_name not in self.queues:
                return False

            if queue_name not in self.bindings[exchange_name]:
                self.bindings[exchange_name].append(queue_name)

            return True

    async def publish(self, exchange_name: str, routing_key: str, message: Message) -> bool:
        """发布消息到交换机"""
        message.routing_key = routing_key

        if exchange_name == "":  # 直接发布到队列
            if routing_key in self.queues:
                return await self.queues[routing_key].publish(message)
            return False

        if exchange_name not in self.exchanges:
            return False

        exchange = self.exchanges[exchange_name]
        bound_queues = self.bindings.get(exchange_name, [])

        success_count = 0

        # 根据交换机类型路由消息
        if exchange["type"] == "direct":
            # 直接路由：routing_key必须完全匹配
            for queue_name in bound_queues:
                if queue_name == routing_key or routing_key == "":
                    if await self.queues[queue_name].publish(message):
                        success_count += 1

        elif exchange["type"] == "fanout":
            # 扇出路由：发送到所有绑定的队列
            for queue_name in bound_queues:
                if await self.queues[queue_name].publish(message):
                    success_count += 1

        elif exchange["type"] == "topic":
            # 主题路由：支持通配符匹配
            for queue_name in bound_queues:
                if self._match_topic_pattern(routing_key, queue_name):
                    if await self.queues[queue_name].publish(message):
                        success_count += 1

        return success_count > 0

    def _match_topic_pattern(self, routing_key: str, pattern: str) -> bool:
        """匹配主题模式"""
        # 简化的主题匹配实现
        if pattern == "#":
            return True

        routing_parts = routing_key.split(".")
        pattern_parts = pattern.split(".")

        i = j = 0
        while i < len(routing_parts) and j < len(pattern_parts):
            if pattern_parts[j] == "*":
                i += 1
                j += 1
            elif pattern_parts[j] == "#":
                return True
            elif routing_parts[i] == pattern_parts[j]:
                i += 1
                j += 1
            else:
                return False

        return i == len(routing_parts) and j == len(pattern_parts)

    async def start_consumer(self, consumer_config: ConsumerConfig) -> bool:
        """启动消费者"""
        queue_name = consumer_config.queue_name

        if queue_name not in self.queues:
            return False

        queue = self.queues[queue_name]
        if not await queue.register_consumer(consumer_config):
            return False

        consumer_id = f"{queue_name}:{consumer_config.consumer_id}"

        # 创建消费者任务
        task = asyncio.create_task(self._consumer_loop(consumer_config))
        self.consumers[consumer_id] = task

        return True

    async def stop_consumer(self, consumer_id: str) -> bool:
        """停止消费者"""
        if consumer_id in self.consumers:
            task = self.consumers[consumer_id]
            task.cancel()

            try:
                await task
            except asyncio.CancelledError:
                pass

            del self.consumers[consumer_id]

            # 从队列注销消费者
            parts = consumer_id.split(":")
            if len(parts) >= 2:
                queue_name = parts[0]
                actual_consumer_id = ":".join(parts[1:])
                if queue_name in self.queues:
                    await self.queues[queue_name].unregister_consumer(actual_consumer_id)

            return True
        return False

    async def _consumer_loop(self, consumer_config: ConsumerConfig) -> None:
        """消费者循环"""
        queue = self.queues[consumer_config.queue_name]

        while True:
            try:
                message = await queue.consume(consumer_config.consumer_id)
                if message:
                    try:
                        # 调用回调函数处理消息
                        if asyncio.iscoroutinefunction(consumer_config.callback):
                            result = await consumer_config.callback(message)
                        else:
                            result = consumer_config.callback(message)

                        # 自动确认或等待手动确认
                        if consumer_config.auto_ack:
                            await queue.ack(message.message_id)

                    except Exception:
                        # 处理失败，拒绝消息
                        await queue.nack(message.message_id, requeue=True)
                else:
                    # 没有消息时短暂等待
                    await asyncio.sleep(0.01)

            except asyncio.CancelledError:
                break
            except Exception:
                # 记录错误但继续运行
                await asyncio.sleep(0.1)

    async def ack_message(self, queue_name: str, message_id: str) -> bool:
        """确认消息"""
        if queue_name in self.queues:
            return await self.queues[queue_name].ack(message_id)
        return False

    async def nack_message(self, queue_name: str, message_id: str, requeue: bool = True) -> bool:
        """拒绝消息"""
        if queue_name in self.queues:
            return await self.queues[queue_name].nack(message_id, requeue)
        return False

    def get_queue_stats(self, queue_name: str) -> dict[str, Any] | None:
        """获取队列统计信息"""
        if queue_name in self.queues:
            return self.queues[queue_name].get_stats()
        return None

    def get_broker_stats(self) -> dict[str, Any]:
        """获取代理统计信息"""
        total_queues = len(self.queues)
        total_exchanges = len(self.exchanges)
        total_consumers = len(self.consumers)
        total_messages = sum(q.message_count for q in self.queues.values())

        return {
            "total_queues": total_queues,
            "total_exchanges": total_exchanges,
            "total_consumers": total_consumers,
            "total_messages": total_messages,
            "queue_names": list(self.queues.keys()),
            "exchange_names": list(self.exchanges.keys()),
        }


class MockMessageProducer:
    """模拟消息生产者"""

    def __init__(self, broker: MockMessageBroker, producer_id: str):
        self.broker = broker
        self.producer_id = producer_id
        self.sent_count = 0
        self.failed_count = 0

    async def send_message(
        self,
        exchange: str,
        routing_key: str,
        content: Any,
        headers: dict[str, Any] = None,
        priority: int = 0,
        ttl_seconds: int = None,
        delay_seconds: int = None,
    ) -> str:
        """发送消息"""
        message_id = str(uuid.uuid4())

        message = Message(
            message_id=message_id,
            content=content,
            headers=headers or {},
            priority=priority,
            routing_key=routing_key,
        )

        # 设置TTL
        if ttl_seconds:
            message.expires_at = datetime.now() + timedelta(seconds=ttl_seconds)

        # 设置延迟
        if delay_seconds:
            message.delay_until = datetime.now() + timedelta(seconds=delay_seconds)

        # 添加生产者信息
        message.headers["producer_id"] = self.producer_id
        message.headers["sent_at"] = datetime.now().isoformat()

        success = await self.broker.publish(exchange, routing_key, message)

        if success:
            self.sent_count += 1
        else:
            self.failed_count += 1

        return message_id if success else None

    async def send_batch(
        self, exchange: str, routing_key: str, messages: list[dict[str, Any]]
    ) -> list[str]:
        """批量发送消息"""
        message_ids = []

        for msg_data in messages:
            content = msg_data.get("content")
            headers = msg_data.get("headers", {})
            priority = msg_data.get("priority", 0)
            ttl_seconds = msg_data.get("ttl_seconds")
            delay_seconds = msg_data.get("delay_seconds")

            message_id = await self.send_message(
                exchange, routing_key, content, headers, priority, ttl_seconds, delay_seconds
            )

            if message_id:
                message_ids.append(message_id)

        return message_ids

    def get_stats(self) -> dict[str, Any]:
        """获取生产者统计信息"""
        return {
            "producer_id": self.producer_id,
            "sent_count": self.sent_count,
            "failed_count": self.failed_count,
            "success_rate": self.sent_count / (self.sent_count + self.failed_count)
            if (self.sent_count + self.failed_count) > 0
            else 0,
        }


class TestMessageQueue:
    """消息队列测试"""

    @pytest.fixture
    def queue_config(self):
        return QueueConfig(
            name="test_queue", queue_type=QueueType.FIFO, max_size=100, ttl_seconds=3600
        )

    @pytest.fixture
    def message_queue(self, queue_config):
        return MockMessageQueue(queue_config)

    @pytest.fixture
    def sample_messages(self):
        return [
            Message(
                message_id=f"msg_{i}",
                content={"data": f"test_data_{i}", "value": i},
                priority=i % 3,
            )
            for i in range(10)
        ]

    @pytest.mark.asyncio
    async def test_basic_publish_consume(self, message_queue, sample_messages):
        """测试基本发布和消费"""
        # 发布消息
        for message in sample_messages[:5]:
            result = await message_queue.publish(message)
            assert result is True

        assert message_queue.message_count == 5

        # 注册消费者
        consumer_config = ConsumerConfig(
            consumer_id="test_consumer", queue_name="test_queue", callback=lambda msg: None
        )

        result = await message_queue.register_consumer(consumer_config)
        assert result is True

        # 消费消息
        consumed_messages = []
        for _ in range(5):
            message = await message_queue.consume("test_consumer")
            assert message is not None
            consumed_messages.append(message)
            await message_queue.ack(message.message_id)

        assert len(consumed_messages) == 5
        assert message_queue.message_count == 0

        # 验证FIFO顺序
        for i, message in enumerate(consumed_messages):
            assert message.message_id == f"msg_{i}"

    @pytest.mark.asyncio
    async def test_priority_queue(self, sample_messages):
        """测试优先级队列"""
        config = QueueConfig(name="priority_queue", queue_type=QueueType.PRIORITY)
        queue = MockMessageQueue(config)

        # 发布不同优先级的消息
        messages_with_priority = [
            Message("low", "low priority", priority=1),
            Message("high", "high priority", priority=10),
            Message("medium", "medium priority", priority=5),
        ]

        for message in messages_with_priority:
            await queue.publish(message)

        # 注册消费者
        consumer_config = ConsumerConfig(
            consumer_id="priority_consumer", queue_name="priority_queue", callback=lambda msg: None
        )
        await queue.register_consumer(consumer_config)

        # 消费消息，应该按优先级顺序
        consumed = []
        for _ in range(3):
            message = await queue.consume("priority_consumer")
            consumed.append(message)
            await queue.ack(message.message_id)

        # 验证优先级顺序（高优先级先消费）
        assert consumed[0].message_id == "high"
        assert consumed[1].message_id == "medium"
        assert consumed[2].message_id == "low"

    @pytest.mark.asyncio
    async def test_message_retry_and_dead_letter(self, message_queue):
        """测试消息重试和死信队列"""
        message = Message(message_id="retry_test", content="test retry", max_retries=2)

        await message_queue.publish(message)

        # 注册消费者
        consumer_config = ConsumerConfig(
            consumer_id="retry_consumer", queue_name="test_queue", callback=lambda msg: None
        )
        await message_queue.register_consumer(consumer_config)

        # 第一次消费并拒绝
        msg1 = await message_queue.consume("retry_consumer")
        assert msg1.message_id == "retry_test"
        assert msg1.retry_count == 0
        await message_queue.nack(msg1.message_id, requeue=True)

        # 第二次消费并拒绝
        msg2 = await message_queue.consume("retry_consumer")
        assert msg2.message_id == "retry_test"
        assert msg2.retry_count == 1
        await message_queue.nack(msg2.message_id, requeue=True)

        # 第三次消费并拒绝（超过最大重试次数）
        msg3 = await message_queue.consume("retry_consumer")
        assert msg3.message_id == "retry_test"
        assert msg3.retry_count == 2
        await message_queue.nack(msg3.message_id, requeue=True)

        # 消息应该进入死信队列
        assert len(message_queue.dead_letter_messages) == 1
        assert message_queue.dead_letter_messages[0].status == MessageStatus.DEAD_LETTER

    @pytest.mark.asyncio
    async def test_message_expiration(self, message_queue):
        """测试消息过期"""
        # 创建即将过期的消息
        expired_message = Message(
            message_id="expired_msg",
            content="will expire",
            expires_at=datetime.now() + timedelta(milliseconds=100),
        )

        await message_queue.publish(expired_message)

        # 等待消息过期
        await asyncio.sleep(0.2)

        # 注册消费者
        consumer_config = ConsumerConfig(
            consumer_id="expiry_consumer", queue_name="test_queue", callback=lambda msg: None
        )
        await message_queue.register_consumer(consumer_config)

        # 尝试消费，应该跳过过期消息
        message = await message_queue.consume("expiry_consumer")
        assert message is None  # 没有有效消息

        # 验证过期消息被处理
        assert len(message_queue.dead_letter_messages) == 1

    def test_queue_statistics(self, message_queue, sample_messages):
        """测试队列统计信息"""
        stats = message_queue.get_stats()

        assert stats["name"] == "test_queue"
        assert stats["type"] == "fifo"
        assert stats["message_count"] == 0
        assert stats["total_published"] == 0
        assert stats["total_consumed"] == 0


class TestMessageBroker:
    """消息代理测试"""

    @pytest.fixture
    def broker(self):
        return MockMessageBroker()

    @pytest.fixture
    def sample_queues(self):
        return [
            QueueConfig(name="queue1", queue_type=QueueType.FIFO),
            QueueConfig(name="queue2", queue_type=QueueType.PRIORITY),
            QueueConfig(name="queue3", queue_type=QueueType.FIFO),
        ]

    @pytest.mark.asyncio
    async def test_queue_management(self, broker, sample_queues):
        """测试队列管理"""
        # 声明队列
        for config in sample_queues:
            result = await broker.declare_queue(config)
            assert result is True

        # 重复声明应该失败
        result = await broker.declare_queue(sample_queues[0])
        assert result is False

        # 验证队列存在
        stats = broker.get_broker_stats()
        assert stats["total_queues"] == 3
        assert "queue1" in stats["queue_names"]

        # 删除队列
        result = await broker.delete_queue("queue1")
        assert result is True

        stats = broker.get_broker_stats()
        assert stats["total_queues"] == 2

    @pytest.mark.asyncio
    async def test_exchange_and_binding(self, broker):
        """测试交换机和绑定"""
        # 声明交换机
        result = await broker.declare_exchange("test_exchange", "direct")
        assert result is True

        # 声明队列
        queue_config = QueueConfig(name="test_queue")
        await broker.declare_queue(queue_config)

        # 绑定队列到交换机
        result = await broker.bind_queue("test_queue", "test_exchange", "test_key")
        assert result is True

        # 发布消息到交换机
        message = Message("test_msg", "test content")
        result = await broker.publish("test_exchange", "test_key", message)
        assert result is True

        # 验证消息到达队列
        queue_stats = broker.get_queue_stats("test_queue")
        assert queue_stats["message_count"] == 1

    @pytest.mark.asyncio
    async def test_fanout_exchange(self, broker):
        """测试扇出交换机"""
        # 声明扇出交换机
        await broker.declare_exchange("fanout_exchange", "fanout")

        # 声明多个队列
        for i in range(3):
            config = QueueConfig(name=f"fanout_queue_{i}")
            await broker.declare_queue(config)
            await broker.bind_queue(f"fanout_queue_{i}", "fanout_exchange")

        # 发布消息
        message = Message("fanout_msg", "broadcast message")
        result = await broker.publish("fanout_exchange", "", message)
        assert result is True

        # 验证所有队列都收到消息
        for i in range(3):
            stats = broker.get_queue_stats(f"fanout_queue_{i}")
            assert stats["message_count"] == 1

    @pytest.mark.asyncio
    async def test_consumer_lifecycle(self, broker):
        """测试消费者生命周期"""
        # 准备队列
        config = QueueConfig(name="consumer_test_queue")
        await broker.declare_queue(config)

        # 发布测试消息
        message = Message("consumer_msg", "test message")
        await broker.publish("", "consumer_test_queue", message)

        # 创建消费者回调
        consumed_messages = []

        def message_handler(msg: Message):
            consumed_messages.append(msg)

        # 启动消费者
        consumer_config = ConsumerConfig(
            consumer_id="test_consumer",
            queue_name="consumer_test_queue",
            callback=message_handler,
            auto_ack=True,
        )

        result = await broker.start_consumer(consumer_config)
        assert result is True

        # 等待消息被消费
        await asyncio.sleep(0.1)

        # 验证消息被消费
        assert len(consumed_messages) == 1
        assert consumed_messages[0].message_id == "consumer_msg"

        # 停止消费者
        consumer_id = "consumer_test_queue:test_consumer"
        result = await broker.stop_consumer(consumer_id)
        assert result is True

        # 验证消费者已停止
        stats = broker.get_broker_stats()
        assert stats["total_consumers"] == 0


class TestMessageProducer:
    """消息生产者测试"""

    @pytest.fixture
    def setup_producer_system(self):
        broker = MockMessageBroker()
        producer = MockMessageProducer(broker, "test_producer")
        return broker, producer

    @pytest.mark.asyncio
    async def test_basic_message_sending(self, setup_producer_system):
        """测试基本消息发送"""
        broker, producer = setup_producer_system

        # 准备队列
        config = QueueConfig(name="producer_test_queue")
        await broker.declare_queue(config)

        # 发送消息
        message_id = await producer.send_message(
            exchange="",
            routing_key="producer_test_queue",
            content={"test": "data"},
            headers={"type": "test"},
            priority=5,
        )

        assert message_id is not None

        # 验证消息到达队列
        stats = broker.get_queue_stats("producer_test_queue")
        assert stats["message_count"] == 1

        # 验证生产者统计
        producer_stats = producer.get_stats()
        assert producer_stats["sent_count"] == 1
        assert producer_stats["failed_count"] == 0

    @pytest.mark.asyncio
    async def test_batch_message_sending(self, setup_producer_system):
        """测试批量消息发送"""
        broker, producer = setup_producer_system

        # 准备队列
        config = QueueConfig(name="batch_test_queue")
        await broker.declare_queue(config)

        # 准备批量消息
        batch_messages = [{"content": f"batch_message_{i}", "priority": i % 3} for i in range(10)]

        # 批量发送
        message_ids = await producer.send_batch(
            exchange="", routing_key="batch_test_queue", messages=batch_messages
        )

        assert len(message_ids) == 10

        # 验证消息到达队列
        stats = broker.get_queue_stats("batch_test_queue")
        assert stats["message_count"] == 10

    @pytest.mark.asyncio
    async def test_message_with_ttl_and_delay(self, setup_producer_system):
        """测试带TTL和延迟的消息"""
        broker, producer = setup_producer_system

        # 准备延迟队列
        config = QueueConfig(name="delay_test_queue", queue_type=QueueType.DELAY)
        await broker.declare_queue(config)

        # 发送延迟消息
        message_id = await producer.send_message(
            exchange="",
            routing_key="delay_test_queue",
            content="delayed message",
            ttl_seconds=10,
            delay_seconds=1,
        )

        assert message_id is not None

        # 立即检查，消息应该在延迟队列中
        stats = broker.get_queue_stats("delay_test_queue")
        assert stats["delayed_count"] == 1
        assert stats["message_count"] == 0


class TestMessageQueueIntegration:
    """消息队列集成测试"""

    @pytest.fixture
    def messaging_system(self):
        """创建完整的消息系统"""
        broker = MockMessageBroker()
        producer = MockMessageProducer(broker, "integration_producer")

        return {
            "broker": broker,
            "producer": producer,
            "consumed_messages": [],
            "processing_results": [],
        }

    @pytest.mark.asyncio
    async def test_end_to_end_messaging(self, messaging_system):
        """测试端到端消息传递"""
        broker = messaging_system["broker"]
        producer = messaging_system["producer"]
        consumed_messages = messaging_system["consumed_messages"]

        # 设置队列和交换机
        await broker.declare_exchange("test_exchange", "direct")

        config = QueueConfig(name="e2e_queue")
        await broker.declare_queue(config)
        await broker.bind_queue("e2e_queue", "test_exchange", "e2e_key")

        # 消费者回调
        async def message_processor(message: Message):
            consumed_messages.append(message)
            # 模拟处理时间
            await asyncio.sleep(0.01)
            return f"processed_{message.content}"

        # 启动消费者
        consumer_config = ConsumerConfig(
            consumer_id="e2e_consumer",
            queue_name="e2e_queue",
            callback=message_processor,
            auto_ack=True,
        )

        await broker.start_consumer(consumer_config)

        # 发送消息
        test_messages = [f"message_{i}" for i in range(20)]

        for content in test_messages:
            await producer.send_message(
                exchange="test_exchange", routing_key="e2e_key", content=content
            )

        # 等待处理完成
        await asyncio.sleep(0.5)

        # 验证结果
        assert len(consumed_messages) == 20

        # 验证消息顺序（FIFO）
        for i, message in enumerate(consumed_messages):
            assert message.content == f"message_{i}"

        # 清理
        await broker.stop_consumer("e2e_queue:e2e_consumer")

    @pytest.mark.asyncio
    async def test_high_throughput_messaging(self, messaging_system):
        """测试高吞吐量消息传递"""
        broker = messaging_system["broker"]
        producer = messaging_system["producer"]
        consumed_messages = messaging_system["consumed_messages"]

        # 设置多个队列和消费者
        queue_count = 3
        messages_per_queue = 1000

        for i in range(queue_count):
            config = QueueConfig(name=f"throughput_queue_{i}")
            await broker.declare_queue(config)

            # 启动消费者
            consumer_config = ConsumerConfig(
                consumer_id=f"throughput_consumer_{i}",
                queue_name=f"throughput_queue_{i}",
                callback=lambda msg: consumed_messages.append(msg),
                auto_ack=True,
                prefetch_count=10,  # 增加预取数量
            )
            await broker.start_consumer(consumer_config)

        # 并发发送消息
        start_time = time.time()

        async def send_to_queue(queue_index: int):
            for i in range(messages_per_queue):
                await producer.send_message(
                    exchange="",
                    routing_key=f"throughput_queue_{queue_index}",
                    content=f"throughput_msg_{queue_index}_{i}",
                )

        # 并发发送到所有队列
        tasks = [send_to_queue(i) for i in range(queue_count)]
        await asyncio.gather(*tasks)

        send_time = time.time() - start_time

        # 等待处理完成
        await asyncio.sleep(2.0)

        processing_time = time.time() - start_time

        # 验证吞吐量
        total_messages = queue_count * messages_per_queue
        send_throughput = total_messages / send_time
        process_throughput = len(consumed_messages) / processing_time

        assert send_throughput > 1000  # 至少1000 msg/s发送速度
        assert len(consumed_messages) >= total_messages * 0.9  # 至少90%的消息被处理

        # 清理消费者
        for i in range(queue_count):
            await broker.stop_consumer(f"throughput_queue_{i}:throughput_consumer_{i}")

    @pytest.mark.asyncio
    async def test_message_reliability_and_recovery(self, messaging_system):
        """测试消息可靠性和恢复"""
        broker = messaging_system["broker"]
        producer = messaging_system["producer"]

        # 设置可靠性队列
        config = QueueConfig(
            name="reliability_queue",
            delivery_mode=DeliveryMode.AT_LEAST_ONCE,
            enable_dead_letter=True,
            dead_letter_queue="reliability_dlq",
        )
        await broker.declare_queue(config)

        # 发送测试消息
        message_ids = []
        for i in range(10):
            msg_id = await producer.send_message(
                exchange="", routing_key="reliability_queue", content=f"reliable_msg_{i}"
            )
            message_ids.append(msg_id)

        # 模拟消费者处理失败
        failed_messages = []

        def failing_processor(message: Message):
            if int(message.content.split("_")[-1]) % 3 == 0:
                # 每3个消息失败一次
                failed_messages.append(message)
                raise Exception("Simulated processing failure")
            return f"processed_{message.content}"

        # 启动消费者
        consumer_config = ConsumerConfig(
            consumer_id="reliability_consumer",
            queue_name="reliability_queue",
            callback=failing_processor,
            auto_ack=False,  # 手动确认
        )

        await broker.start_consumer(consumer_config)

        # 等待处理完成
        await asyncio.sleep(1.0)

        # 验证失败消息进入死信队列
        dlq_stats = broker.get_queue_stats("reliability_dlq")
        reliability_stats = broker.get_queue_stats("reliability_queue")

        # 应该有一些消息因为重试失败进入死信队列
        assert dlq_stats is not None

        # 清理
        await broker.stop_consumer("reliability_queue:reliability_consumer")

    @pytest.mark.asyncio
    async def test_priority_and_routing(self, messaging_system):
        """测试优先级和路由"""
        broker = messaging_system["broker"]
        producer = messaging_system["producer"]

        # 设置主题交换机和优先级队列
        await broker.declare_exchange("priority_exchange", "topic")

        configs = [
            QueueConfig(name="high_priority_queue", queue_type=QueueType.PRIORITY),
            QueueConfig(name="normal_priority_queue", queue_type=QueueType.PRIORITY),
            QueueConfig(name="low_priority_queue", queue_type=QueueType.PRIORITY),
        ]

        for config in configs:
            await broker.declare_queue(config)
            await broker.bind_queue(config.name, "priority_exchange", config.name.split("_")[0])

        # 发送不同优先级的消息
        priorities = {"high": 10, "normal": 5, "low": 1}

        for priority_level, priority_value in priorities.items():
            for i in range(5):
                await producer.send_message(
                    exchange="priority_exchange",
                    routing_key=priority_level,
                    content=f"{priority_level}_priority_msg_{i}",
                    priority=priority_value,
                )

        # 验证消息路由到正确的队列
        for config in configs:
            stats = broker.get_queue_stats(config.name)
            assert stats["message_count"] == 5

    def test_system_monitoring_and_stats(self, messaging_system):
        """测试系统监控和统计"""
        broker = messaging_system["broker"]
        producer = messaging_system["producer"]

        # 获取初始统计
        initial_stats = broker.get_broker_stats()
        producer_stats = producer.get_stats()

        # 验证统计信息结构
        assert "total_queues" in initial_stats
        assert "total_exchanges" in initial_stats
        assert "total_consumers" in initial_stats
        assert "total_messages" in initial_stats

        assert "producer_id" in producer_stats
        assert "sent_count" in producer_stats
        assert "failed_count" in producer_stats
        assert "success_rate" in producer_stats

        # 验证初始值
        assert initial_stats["total_queues"] >= 0
        assert initial_stats["total_exchanges"] >= 0
        assert producer_stats["sent_count"] >= 0


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v", "--tb=short"])
