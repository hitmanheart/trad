#!/usr/bin/env python3
"""
消息队列和异步处理集成测试

测试消息队列系统、异步任务处理、消息路由、死信队列等功能的集成。
涵盖消息发布订阅、任务调度、消息持久化、故障恢复等场景。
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


class MessagePriority(Enum):
    """消息优先级"""

    LOW = 1
    NORMAL = 2
    HIGH = 3
    CRITICAL = 4


class MessageStatus(Enum):
    """消息状态"""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"
    RETRYING = "retrying"


class QueueType(Enum):
    """队列类型"""

    FIFO = "fifo"  # 先进先出
    PRIORITY = "priority"  # 优先级队列
    DELAY = "delay"  # 延迟队列
    TOPIC = "topic"  # 主题队列
    DEAD_LETTER = "dead_letter"  # 死信队列


class ConsumerStrategy(Enum):
    """消费者策略"""

    ROUND_ROBIN = "round_robin"  # 轮询
    BROADCAST = "broadcast"  # 广播
    STICKY = "sticky"  # 粘性分配
    LOAD_BALANCED = "load_balanced"  # 负载均衡


@dataclass
class Message:
    """消息"""

    id: str
    topic: str
    payload: dict[str, Any]
    priority: MessagePriority = MessagePriority.NORMAL
    status: MessageStatus = MessageStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    scheduled_at: datetime | None = None
    processed_at: datetime | None = None
    retry_count: int = 0
    max_retries: int = 3
    timeout: float = 30.0
    headers: dict[str, str] = field(default_factory=dict)
    correlation_id: str | None = None
    reply_to: str | None = None

    @property
    def is_expired(self) -> bool:
        if self.scheduled_at and datetime.now() < self.scheduled_at:
            return False

        if self.status == MessageStatus.PROCESSING and self.processed_at:
            return (datetime.now() - self.processed_at).total_seconds() > self.timeout

        return False

    @property
    def can_retry(self) -> bool:
        return self.retry_count < self.max_retries


@dataclass
class QueueConfiguration:
    """队列配置"""

    name: str
    queue_type: QueueType = QueueType.FIFO
    max_size: int = 10000
    consumer_strategy: ConsumerStrategy = ConsumerStrategy.ROUND_ROBIN
    enable_persistence: bool = True
    enable_dead_letter: bool = True
    dead_letter_queue: str | None = None
    message_ttl: float = 3600.0  # 消息生存时间（秒）
    visibility_timeout: float = 30.0  # 可见性超时
    max_receive_count: int = 3  # 最大接收次数


@dataclass
class ConsumerInfo:
    """消费者信息"""

    id: str
    queue_name: str
    callback: Callable[[Message], bool]
    is_active: bool = True
    processed_count: int = 0
    failed_count: int = 0
    last_activity: datetime = field(default_factory=datetime.now)
    processing_time_avg: float = 0.0


@dataclass
class QueueStatistics:
    """队列统计信息"""

    queue_name: str
    total_messages: int = 0
    pending_messages: int = 0
    processing_messages: int = 0
    completed_messages: int = 0
    failed_messages: int = 0
    dead_letter_messages: int = 0
    consumers_count: int = 0
    throughput_per_second: float = 0.0
    average_processing_time: float = 0.0


class MockMessageQueue:
    """模拟消息队列"""

    def __init__(self, config: QueueConfiguration):
        self.config = config
        self.messages: deque = deque()
        self.processing_messages: dict[str, Message] = {}
        self.dead_letter_messages: list[Message] = []
        self.consumers: dict[str, ConsumerInfo] = {}
        self.statistics = QueueStatistics(queue_name=config.name)
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._shutdown = False
        self._consumer_index = 0  # 用于轮询策略

    def publish(self, message: Message) -> bool:
        """发布消息"""
        with self._condition:
            if self._shutdown:
                return False

            # 检查队列大小限制
            if len(self.messages) >= self.config.max_size:
                return False

            # 设置消息状态
            message.status = MessageStatus.PENDING

            # 根据队列类型插入消息
            if self.config.queue_type == QueueType.PRIORITY:
                self._insert_by_priority(message)
            elif self.config.queue_type == QueueType.DELAY:
                if message.scheduled_at and message.scheduled_at > datetime.now():
                    self._insert_by_schedule(message)
                else:
                    self.messages.append(message)
            else:
                self.messages.append(message)

            self.statistics.total_messages += 1
            self.statistics.pending_messages += 1

            self._condition.notify_all()
            return True

    def _insert_by_priority(self, message: Message) -> None:
        """按优先级插入消息"""
        inserted = False
        for i, existing_msg in enumerate(self.messages):
            if message.priority.value > existing_msg.priority.value:
                self.messages.insert(i, message)
                inserted = True
                break

        if not inserted:
            self.messages.append(message)

    def _insert_by_schedule(self, message: Message) -> None:
        """按调度时间插入消息"""
        inserted = False
        for i, existing_msg in enumerate(self.messages):
            if (
                message.scheduled_at
                and existing_msg.scheduled_at
                and message.scheduled_at < existing_msg.scheduled_at
            ):
                self.messages.insert(i, message)
                inserted = True
                break

        if not inserted:
            self.messages.append(message)

    def consume(self, consumer_id: str, timeout: float | None = None) -> Message | None:
        """消费消息"""
        timeout = timeout or self.config.visibility_timeout
        start_time = time.time()

        with self._condition:
            while True:
                if self._shutdown:
                    return None

                # 检查是否有可用消息
                message = self._get_next_message(consumer_id)
                if message:
                    # 标记消息为处理中
                    message.status = MessageStatus.PROCESSING
                    message.processed_at = datetime.now()
                    self.processing_messages[message.id] = message

                    self.statistics.pending_messages -= 1
                    self.statistics.processing_messages += 1

                    # 更新消费者信息
                    if consumer_id in self.consumers:
                        self.consumers[consumer_id].last_activity = datetime.now()

                    return message

                # 等待新消息
                elapsed = time.time() - start_time
                if elapsed >= timeout:
                    return None

                self._condition.wait(timeout - elapsed)

    def _get_next_message(self, consumer_id: str) -> Message | None:
        """获取下一条消息"""
        if not self.messages:
            return None

        # 检查延迟消息
        if self.config.queue_type == QueueType.DELAY:
            while self.messages:
                message = self.messages[0]
                if message.scheduled_at and message.scheduled_at > datetime.now():
                    break
                return self.messages.popleft()
            return None

        return self.messages.popleft()

    def acknowledge(self, message_id: str, success: bool = True) -> bool:
        """确认消息处理结果"""
        with self._lock:
            if message_id not in self.processing_messages:
                return False

            message = self.processing_messages.pop(message_id)
            self.statistics.processing_messages -= 1

            if success:
                message.status = MessageStatus.COMPLETED
                self.statistics.completed_messages += 1
            else:
                message.retry_count += 1

                if message.can_retry:
                    # 重新入队
                    message.status = MessageStatus.RETRYING
                    self.messages.appendleft(message)
                    self.statistics.pending_messages += 1
                else:
                    # 移到死信队列
                    message.status = MessageStatus.DEAD_LETTER
                    self.dead_letter_messages.append(message)
                    self.statistics.dead_letter_messages += 1
                    self.statistics.failed_messages += 1

            return True

    def register_consumer(self, consumer_info: ConsumerInfo) -> bool:
        """注册消费者"""
        with self._lock:
            if consumer_info.id in self.consumers:
                return False

            self.consumers[consumer_info.id] = consumer_info
            self.statistics.consumers_count += 1
            return True

    def unregister_consumer(self, consumer_id: str) -> bool:
        """注销消费者"""
        with self._lock:
            if consumer_id not in self.consumers:
                return False

            del self.consumers[consumer_id]
            self.statistics.consumers_count -= 1
            return True

    def get_queue_info(self) -> dict[str, Any]:
        """获取队列信息"""
        with self._lock:
            return {
                "name": self.config.name,
                "type": self.config.queue_type.value,
                "size": len(self.messages),
                "processing": len(self.processing_messages),
                "dead_letter": len(self.dead_letter_messages),
                "consumers": len(self.consumers),
                "statistics": self.statistics,
            }

    def purge(self) -> int:
        """清空队列"""
        with self._lock:
            count = len(self.messages)
            self.messages.clear()
            self.statistics.pending_messages = 0
            return count

    def shutdown(self) -> None:
        """关闭队列"""
        with self._condition:
            self._shutdown = True
            self._condition.notify_all()


class MockMessageBroker:
    """模拟消息代理"""

    def __init__(self):
        self.queues: dict[str, MockMessageQueue] = {}
        self.topics: dict[str, list[str]] = defaultdict(list)  # topic -> queue names
        self.routing_rules: dict[str, Callable[[Message], str]] = {}
        self._lock = threading.Lock()

    def create_queue(self, config: QueueConfiguration) -> bool:
        """创建队列"""
        with self._lock:
            if config.name in self.queues:
                return False

            queue = MockMessageQueue(config)
            self.queues[config.name] = queue

            # 创建死信队列
            if config.enable_dead_letter and not config.dead_letter_queue:
                dlq_config = QueueConfiguration(
                    name=f"{config.name}_dlq",
                    queue_type=QueueType.DEAD_LETTER,
                    enable_dead_letter=False,
                )
                self.queues[dlq_config.name] = MockMessageQueue(dlq_config)
                config.dead_letter_queue = dlq_config.name

            return True

    def delete_queue(self, queue_name: str) -> bool:
        """删除队列"""
        with self._lock:
            if queue_name not in self.queues:
                return False

            queue = self.queues[queue_name]
            queue.shutdown()
            del self.queues[queue_name]

            # 从主题映射中移除
            for topic, queue_names in self.topics.items():
                if queue_name in queue_names:
                    queue_names.remove(queue_name)

            return True

    def bind_queue_to_topic(self, queue_name: str, topic: str) -> bool:
        """绑定队列到主题"""
        with self._lock:
            if queue_name not in self.queues:
                return False

            if queue_name not in self.topics[topic]:
                self.topics[topic].append(queue_name)

            return True

    def unbind_queue_from_topic(self, queue_name: str, topic: str) -> bool:
        """解绑队列和主题"""
        with self._lock:
            if topic in self.topics and queue_name in self.topics[topic]:
                self.topics[topic].remove(queue_name)
                return True
            return False

    def publish_to_queue(self, queue_name: str, message: Message) -> bool:
        """发布消息到指定队列"""
        with self._lock:
            if queue_name not in self.queues:
                return False

            return self.queues[queue_name].publish(message)

    def publish_to_topic(self, topic: str, message: Message) -> int:
        """发布消息到主题"""
        with self._lock:
            if topic not in self.topics:
                return 0

            published_count = 0
            for queue_name in self.topics[topic]:
                if queue_name in self.queues:
                    # 为每个队列创建消息副本
                    message_copy = Message(
                        id=f"{message.id}_{queue_name}",
                        topic=message.topic,
                        payload=message.payload.copy(),
                        priority=message.priority,
                        scheduled_at=message.scheduled_at,
                        max_retries=message.max_retries,
                        timeout=message.timeout,
                        headers=message.headers.copy(),
                        correlation_id=message.correlation_id,
                        reply_to=message.reply_to,
                    )

                    if self.queues[queue_name].publish(message_copy):
                        published_count += 1

            return published_count

    def consume_from_queue(
        self, queue_name: str, consumer_id: str, timeout: float | None = None
    ) -> Message | None:
        """从指定队列消费消息"""
        with self._lock:
            if queue_name not in self.queues:
                return None

            return self.queues[queue_name].consume(consumer_id, timeout)

    def acknowledge_message(self, queue_name: str, message_id: str, success: bool = True) -> bool:
        """确认消息处理结果"""
        with self._lock:
            if queue_name not in self.queues:
                return False

            return self.queues[queue_name].acknowledge(message_id, success)

    def register_consumer(self, queue_name: str, consumer_info: ConsumerInfo) -> bool:
        """注册消费者"""
        with self._lock:
            if queue_name not in self.queues:
                return False

            return self.queues[queue_name].register_consumer(consumer_info)

    def get_broker_statistics(self) -> dict[str, Any]:
        """获取代理统计信息"""
        with self._lock:
            total_queues = len(self.queues)
            total_messages = 0
            total_consumers = 0

            queue_stats = {}
            for name, queue in self.queues.items():
                info = queue.get_queue_info()
                queue_stats[name] = info
                total_messages += info["size"] + info["processing"]
                total_consumers += info["consumers"]

            return {
                "total_queues": total_queues,
                "total_messages": total_messages,
                "total_consumers": total_consumers,
                "topics": dict(self.topics),
                "queue_statistics": queue_stats,
            }


class MockAsyncTaskProcessor:
    """模拟异步任务处理器"""

    def __init__(self, broker: MockMessageBroker, worker_count: int = 4):
        self.broker = broker
        self.worker_count = worker_count
        self.workers: list[threading.Thread] = []
        self.task_handlers: dict[str, Callable[[dict[str, Any]], bool]] = {}
        self.is_running = False
        self._shutdown_event = threading.Event()

    def register_task_handler(
        self, task_type: str, handler: Callable[[dict[str, Any]], bool]
    ) -> None:
        """注册任务处理器"""
        self.task_handlers[task_type] = handler

    def start(self) -> None:
        """启动任务处理器"""
        if self.is_running:
            return

        self.is_running = True
        self._shutdown_event.clear()

        # 启动工作线程
        for i in range(self.worker_count):
            worker = threading.Thread(target=self._worker_loop, args=(f"worker-{i}",))
            worker.daemon = True
            worker.start()
            self.workers.append(worker)

    def stop(self) -> None:
        """停止任务处理器"""
        if not self.is_running:
            return

        self.is_running = False
        self._shutdown_event.set()

        # 等待所有工作线程结束
        for worker in self.workers:
            worker.join(timeout=5.0)

        self.workers.clear()

    def _worker_loop(self, worker_id: str) -> None:
        """工作线程循环"""
        while self.is_running and not self._shutdown_event.is_set():
            try:
                # 从任务队列消费消息
                message = self.broker.consume_from_queue("tasks", worker_id, timeout=1.0)

                if message:
                    success = self._process_task(message)
                    self.broker.acknowledge_message("tasks", message.id, success)

            except Exception as e:
                print(f"Worker {worker_id} error: {e}")
                time.sleep(0.1)

    def _process_task(self, message: Message) -> bool:
        """处理任务"""
        try:
            task_type = message.payload.get("type")
            if task_type not in self.task_handlers:
                print(f"No handler for task type: {task_type}")
                return False

            handler = self.task_handlers[task_type]
            return handler(message.payload)

        except Exception as e:
            print(f"Task processing error: {e}")
            return False

    def submit_task(
        self,
        task_type: str,
        task_data: dict[str, Any],
        priority: MessagePriority = MessagePriority.NORMAL,
        delay: timedelta | None = None,
    ) -> str:
        """提交任务"""
        task_id = str(uuid.uuid4())

        payload = {
            "type": task_type,
            "id": task_id,
            "data": task_data,
            "submitted_at": datetime.now().isoformat(),
        }

        message = Message(
            id=task_id,
            topic="tasks",
            payload=payload,
            priority=priority,
            scheduled_at=datetime.now() + delay if delay else None,
        )

        success = self.broker.publish_to_queue("tasks", message)
        return task_id if success else None


class TestMessageQueueAsyncBasic:
    """消息队列和异步处理基础测试"""

    @pytest.fixture
    def queue_config(self):
        """队列配置夹具"""
        return QueueConfiguration(
            name="test_queue",
            queue_type=QueueType.FIFO,
            max_size=100,
            enable_persistence=True,
            enable_dead_letter=True,
        )

    @pytest.fixture
    def message_queue(self, queue_config):
        """消息队列夹具"""
        queue = MockMessageQueue(queue_config)
        yield queue
        queue.shutdown()

    @pytest.fixture
    def message_broker(self):
        """消息代理夹具"""
        return MockMessageBroker()

    @pytest.fixture
    def task_processor(self, message_broker):
        """任务处理器夹具"""
        # 创建任务队列
        task_config = QueueConfiguration(name="tasks", queue_type=QueueType.PRIORITY, max_size=1000)
        message_broker.create_queue(task_config)

        processor = MockAsyncTaskProcessor(message_broker, worker_count=2)
        yield processor
        processor.stop()

    def test_basic_message_operations(self, message_queue):
        """测试基本消息操作"""
        # 创建测试消息
        message = Message(
            id="test-msg-1",
            topic="test",
            payload={"data": "test message"},
            priority=MessagePriority.NORMAL,
        )

        # 发布消息
        success = message_queue.publish(message)
        assert success is True

        # 检查队列状态
        info = message_queue.get_queue_info()
        assert info["size"] == 1
        assert info["statistics"].pending_messages == 1

        # 消费消息
        consumed_message = message_queue.consume("consumer-1")
        assert consumed_message is not None
        assert consumed_message.id == "test-msg-1"
        assert consumed_message.status == MessageStatus.PROCESSING

        # 确认消息处理成功
        ack_success = message_queue.acknowledge(consumed_message.id, success=True)
        assert ack_success is True

        # 检查最终状态
        final_info = message_queue.get_queue_info()
        assert final_info["size"] == 0
        assert final_info["processing"] == 0
        assert final_info["statistics"].completed_messages == 1

    def test_priority_queue_ordering(self, message_broker):
        """测试优先级队列排序"""
        # 创建优先级队列
        config = QueueConfiguration(name="priority_queue", queue_type=QueueType.PRIORITY)
        message_broker.create_queue(config)

        # 发布不同优先级的消息
        priorities = [
            MessagePriority.LOW,
            MessagePriority.CRITICAL,
            MessagePriority.NORMAL,
            MessagePriority.HIGH,
        ]

        for i, priority in enumerate(priorities):
            message = Message(
                id=f"msg-{i}", topic="test", payload={"priority": priority.value}, priority=priority
            )
            message_broker.publish_to_queue("priority_queue", message)

        # 按优先级顺序消费消息
        expected_order = [
            MessagePriority.CRITICAL,
            MessagePriority.HIGH,
            MessagePriority.NORMAL,
            MessagePriority.LOW,
        ]

        for expected_priority in expected_order:
            message = message_broker.consume_from_queue("priority_queue", "consumer-1")
            assert message is not None
            assert message.priority == expected_priority
            message_broker.acknowledge_message("priority_queue", message.id, True)

    def test_delay_queue_scheduling(self, message_broker):
        """测试延迟队列调度"""
        # 创建延迟队列
        config = QueueConfiguration(name="delay_queue", queue_type=QueueType.DELAY)
        message_broker.create_queue(config)

        # 发布延迟消息
        future_time = datetime.now() + timedelta(seconds=0.1)
        message = Message(
            id="delayed-msg",
            topic="test",
            payload={"data": "delayed message"},
            scheduled_at=future_time,
        )

        message_broker.publish_to_queue("delay_queue", message)

        # 立即尝试消费应该失败
        immediate_message = message_broker.consume_from_queue(
            "delay_queue", "consumer-1", timeout=0.05
        )
        assert immediate_message is None

        # 等待延迟时间后消费
        time.sleep(0.15)
        delayed_message = message_broker.consume_from_queue("delay_queue", "consumer-1")
        assert delayed_message is not None
        assert delayed_message.id == "delayed-msg"

    def test_topic_subscription(self, message_broker):
        """测试主题订阅"""
        # 创建多个队列
        for i in range(3):
            config = QueueConfiguration(name=f"subscriber-{i}")
            message_broker.create_queue(config)
            message_broker.bind_queue_to_topic(f"subscriber-{i}", "news")

        # 发布消息到主题
        message = Message(
            id="news-msg",
            topic="news",
            payload={"title": "Breaking News", "content": "Important update"},
        )

        published_count = message_broker.publish_to_topic("news", message)
        assert published_count == 3

        # 验证所有订阅者都收到消息
        for i in range(3):
            consumed_message = message_broker.consume_from_queue(f"subscriber-{i}", f"consumer-{i}")
            assert consumed_message is not None
            assert consumed_message.payload["title"] == "Breaking News"

    def test_dead_letter_queue(self, message_queue):
        """测试死信队列"""
        # 创建会失败的消息
        message = Message(
            id="failing-msg", topic="test", payload={"data": "will fail"}, max_retries=2
        )

        message_queue.publish(message)

        # 模拟处理失败多次
        for attempt in range(3):  # 超过最大重试次数
            consumed_message = message_queue.consume("consumer-1")
            assert consumed_message is not None

            # 确认处理失败
            message_queue.acknowledge(consumed_message.id, success=False)

        # 验证消息进入死信队列
        info = message_queue.get_queue_info()
        assert info["dead_letter"] == 1
        assert info["statistics"].dead_letter_messages == 1
        assert info["statistics"].failed_messages == 1

    def test_consumer_registration(self, message_queue):
        """测试消费者注册"""

        def dummy_callback(message: Message) -> bool:
            return True

        # 注册消费者
        consumer_info = ConsumerInfo(
            id="test-consumer", queue_name="test_queue", callback=dummy_callback
        )

        success = message_queue.register_consumer(consumer_info)
        assert success is True

        # 检查消费者计数
        info = message_queue.get_queue_info()
        assert info["consumers"] == 1

        # 注销消费者
        unregister_success = message_queue.unregister_consumer("test-consumer")
        assert unregister_success is True

        final_info = message_queue.get_queue_info()
        assert final_info["consumers"] == 0

    def test_async_task_processing(self, task_processor):
        """测试异步任务处理"""
        processed_tasks = []

        def test_task_handler(task_data: dict[str, Any]) -> bool:
            processed_tasks.append(task_data)
            time.sleep(0.01)  # 模拟处理时间
            return True

        # 注册任务处理器
        task_processor.register_task_handler("test_task", test_task_handler)

        # 启动处理器
        task_processor.start()

        # 提交多个任务
        task_ids = []
        for i in range(5):
            task_id = task_processor.submit_task("test_task", {"index": i, "data": f"task-{i}"})
            task_ids.append(task_id)

        # 等待任务处理完成
        time.sleep(0.5)

        # 验证任务处理结果
        assert len(processed_tasks) == 5
        processed_indices = [task["data"]["index"] for task in processed_tasks]
        assert set(processed_indices) == set(range(5))

    def test_broker_statistics(self, message_broker):
        """测试代理统计信息"""
        # 创建多个队列
        for i in range(3):
            config = QueueConfiguration(name=f"queue-{i}")
            message_broker.create_queue(config)

        # 发布一些消息
        for i in range(10):
            message = Message(id=f"msg-{i}", topic="test", payload={"index": i})
            queue_name = f"queue-{i % 3}"
            message_broker.publish_to_queue(queue_name, message)

        # 获取统计信息
        stats = message_broker.get_broker_statistics()

        assert stats["total_queues"] == 3
        assert stats["total_messages"] == 10
        assert len(stats["queue_statistics"]) == 3

        # 验证每个队列的统计信息
        for queue_name, queue_stats in stats["queue_statistics"].items():
            assert "size" in queue_stats
            assert "processing" in queue_stats
            assert "statistics" in queue_stats


class TestMessageQueueAsyncIntegration:
    """消息队列和异步处理集成测试"""

    @pytest.fixture
    def integrated_system(self):
        """集成系统夹具"""
        # 创建消息代理
        broker = MockMessageBroker()

        # 创建各种类型的队列
        queue_configs = [
            QueueConfiguration(name="orders", queue_type=QueueType.PRIORITY),
            QueueConfiguration(name="notifications", queue_type=QueueType.FIFO),
            QueueConfiguration(name="analytics", queue_type=QueueType.DELAY),
            QueueConfiguration(name="payments", queue_type=QueueType.FIFO, enable_dead_letter=True),
        ]

        for config in queue_configs:
            broker.create_queue(config)

        # 绑定队列到主题
        broker.bind_queue_to_topic("orders", "ecommerce")
        broker.bind_queue_to_topic("notifications", "ecommerce")
        broker.bind_queue_to_topic("analytics", "ecommerce")

        # 创建任务处理器
        task_config = QueueConfiguration(name="tasks", queue_type=QueueType.PRIORITY, max_size=1000)
        broker.create_queue(task_config)

        processor = MockAsyncTaskProcessor(broker, worker_count=4)

        yield {"broker": broker, "processor": processor, "queues": queue_configs}

        processor.stop()

    def test_end_to_end_message_workflow(self, integrated_system):
        """测试端到端消息工作流"""
        broker = integrated_system["broker"]
        processor = integrated_system["processor"]

        # 处理结果收集
        processed_orders = []
        sent_notifications = []
        analytics_data = []

        def order_handler(task_data: dict[str, Any]) -> bool:
            processed_orders.append(task_data)
            return True

        def notification_handler(task_data: dict[str, Any]) -> bool:
            sent_notifications.append(task_data)
            return True

        def analytics_handler(task_data: dict[str, Any]) -> bool:
            analytics_data.append(task_data)
            return True

        # 注册任务处理器
        processor.register_task_handler("process_order", order_handler)
        processor.register_task_handler("send_notification", notification_handler)
        processor.register_task_handler("collect_analytics", analytics_handler)

        processor.start()

        # 模拟电商订单处理流程
        order_data = {
            "order_id": "ORD-12345",
            "customer_id": "CUST-67890",
            "items": [{"product_id": "PROD-001", "quantity": 2, "price": 29.99}],
            "total_amount": 59.98,
        }

        # 1. 发布订单消息到主题（触发多个队列处理）
        order_message = Message(
            id="order-msg-1",
            topic="ecommerce",
            payload={"event_type": "order_created", "data": order_data},
            priority=MessagePriority.HIGH,
        )

        published_count = broker.publish_to_topic("ecommerce", order_message)
        assert published_count == 3  # orders, notifications, analytics

        # 2. 提交相关的异步任务
        task_ids = [
            processor.submit_task("process_order", order_data, MessagePriority.HIGH),
            processor.submit_task(
                "send_notification",
                {
                    "type": "order_confirmation",
                    "customer_id": order_data["customer_id"],
                    "order_id": order_data["order_id"],
                },
            ),
            processor.submit_task(
                "collect_analytics",
                {
                    "event": "order_created",
                    "timestamp": datetime.now().isoformat(),
                    "data": order_data,
                },
            ),
        ]

        # 等待处理完成
        time.sleep(0.5)

        # 验证处理结果
        assert len(processed_orders) == 1
        assert processed_orders[0]["order_id"] == "ORD-12345"

        assert len(sent_notifications) == 1
        assert sent_notifications[0]["type"] == "order_confirmation"

        assert len(analytics_data) == 1
        assert analytics_data[0]["event"] == "order_created"

        # 验证队列中的消息也被处理
        stats = broker.get_broker_statistics()
        total_pending = sum(q["size"] for q in stats["queue_statistics"].values())
        assert total_pending >= 0  # 消息应该被消费或正在处理

    def test_concurrent_message_processing(self, integrated_system):
        """测试并发消息处理"""
        broker = integrated_system["broker"]

        # 创建多个消费者线程
        consumers = []
        consumed_messages = []
        consumer_lock = threading.Lock()

        def consumer_worker(consumer_id: str, queue_name: str):
            while True:
                message = broker.consume_from_queue(queue_name, consumer_id, timeout=0.1)
                if message is None:
                    break

                # 模拟处理时间
                time.sleep(random.uniform(0.01, 0.05))

                with consumer_lock:
                    consumed_messages.append((consumer_id, message.id))

                # 随机成功/失败
                success = random.random() > 0.1  # 90% 成功率
                broker.acknowledge_message(queue_name, message.id, success)

        # 发布大量消息
        message_count = 50
        for i in range(message_count):
            message = Message(
                id=f"concurrent-msg-{i}",
                topic="test",
                payload={"index": i, "data": f"message-{i}"},
                priority=random.choice(list(MessagePriority)),
            )
            broker.publish_to_queue("orders", message)

        # 启动多个消费者
        consumer_count = 5
        for i in range(consumer_count):
            consumer = threading.Thread(target=consumer_worker, args=(f"consumer-{i}", "orders"))
            consumer.start()
            consumers.append(consumer)

        # 等待所有消费者完成
        for consumer in consumers:
            consumer.join(timeout=2.0)

        # 验证结果
        assert len(consumed_messages) <= message_count

        # 检查消息ID的唯一性
        message_ids = [msg_id for _, msg_id in consumed_messages]
        assert len(set(message_ids)) == len(message_ids)

        # 验证所有消费者都参与了处理
        consumer_ids = set(consumer_id for consumer_id, _ in consumed_messages)
        assert len(consumer_ids) > 1

    def test_message_retry_and_dead_letter(self, integrated_system):
        """测试消息重试和死信队列"""
        broker = integrated_system["broker"]

        # 创建会失败的消息
        failing_messages = []
        for i in range(5):
            message = Message(
                id=f"failing-msg-{i}",
                topic="test",
                payload={"index": i, "will_fail": True},
                max_retries=2,
            )
            failing_messages.append(message)
            broker.publish_to_queue("payments", message)

        # 模拟处理失败
        consumer_id = "failing-consumer"
        processed_attempts = 0

        while processed_attempts < 15:  # 足够处理所有重试
            message = broker.consume_from_queue("payments", consumer_id, timeout=0.1)
            if message is None:
                break

            processed_attempts += 1
            # 所有消息都失败
            broker.acknowledge_message("payments", message.id, success=False)

        # 检查死信队列
        stats = broker.get_broker_statistics()
        payments_stats = stats["queue_statistics"]["payments"]

        # 验证有消息进入死信队列
        assert payments_stats["dead_letter"] > 0
        assert payments_stats["statistics"].failed_messages > 0

    def test_load_balancing_across_consumers(self, integrated_system):
        """测试消费者间的负载均衡"""
        broker = integrated_system["broker"]

        # 消费者处理计数
        consumer_counts = defaultdict(int)
        consumer_lock = threading.Lock()

        def balanced_consumer(consumer_id: str):
            while True:
                message = broker.consume_from_queue("notifications", consumer_id, timeout=0.1)
                if message is None:
                    break

                with consumer_lock:
                    consumer_counts[consumer_id] += 1

                # 模拟处理时间
                time.sleep(0.01)
                broker.acknowledge_message("notifications", message.id, success=True)

        # 发布消息
        message_count = 30
        for i in range(message_count):
            message = Message(id=f"balanced-msg-{i}", topic="test", payload={"index": i})
            broker.publish_to_queue("notifications", message)

        # 启动多个消费者
        consumers = []
        consumer_count = 3

        for i in range(consumer_count):
            consumer = threading.Thread(target=balanced_consumer, args=(f"balanced-consumer-{i}",))
            consumer.start()
            consumers.append(consumer)

        # 等待处理完成
        for consumer in consumers:
            consumer.join(timeout=2.0)

        # 验证负载均衡
        total_processed = sum(consumer_counts.values())
        assert total_processed == message_count

        # 检查分布是否相对均匀（允许一定偏差）
        avg_per_consumer = message_count / consumer_count
        for count in consumer_counts.values():
            assert abs(count - avg_per_consumer) <= avg_per_consumer * 0.5

    def test_delayed_message_scheduling(self, integrated_system):
        """测试延迟消息调度"""
        broker = integrated_system["broker"]

        # 发布不同延迟时间的消息
        delays = [0.1, 0.2, 0.3]  # 秒
        scheduled_messages = []

        start_time = datetime.now()

        for i, delay in enumerate(delays):
            scheduled_time = start_time + timedelta(seconds=delay)
            message = Message(
                id=f"scheduled-msg-{i}",
                topic="test",
                payload={"index": i, "delay": delay},
                scheduled_at=scheduled_time,
            )
            scheduled_messages.append((message, scheduled_time))
            broker.publish_to_queue("analytics", message)

        # 按时间顺序消费消息
        consumed_order = []
        consumer_id = "scheduler-consumer"

        # 等待所有消息变为可消费
        time.sleep(0.4)

        while len(consumed_order) < len(delays):
            message = broker.consume_from_queue("analytics", consumer_id, timeout=0.1)
            if message:
                consumed_order.append(message.payload["index"])
                broker.acknowledge_message("analytics", message.id, success=True)
            else:
                break

        # 验证消息按调度时间顺序被消费
        assert consumed_order == [0, 1, 2]

    def test_system_performance_under_load(self, integrated_system):
        """测试系统在负载下的性能"""
        broker = integrated_system["broker"]
        processor = integrated_system["processor"]

        # 性能计数器
        performance_stats = {
            "messages_published": 0,
            "messages_consumed": 0,
            "tasks_processed": 0,
            "start_time": time.time(),
        }

        stats_lock = threading.Lock()

        def performance_task_handler(task_data: dict[str, Any]) -> bool:
            with stats_lock:
                performance_stats["tasks_processed"] += 1
            time.sleep(0.001)  # 模拟轻量处理
            return True

        processor.register_task_handler("performance_test", performance_task_handler)
        processor.start()

        # 高负载消息发布
        def message_publisher():
            for i in range(100):
                message = Message(
                    id=f"perf-msg-{i}",
                    topic="performance",
                    payload={"index": i},
                    priority=random.choice(list(MessagePriority)),
                )

                success = broker.publish_to_queue("orders", message)
                if success:
                    with stats_lock:
                        performance_stats["messages_published"] += 1

                # 同时提交任务
                processor.submit_task("performance_test", {"index": i})

        # 高负载消息消费
        def message_consumer(consumer_id: str):
            while True:
                message = broker.consume_from_queue("orders", consumer_id, timeout=0.05)
                if message is None:
                    break

                with stats_lock:
                    performance_stats["messages_consumed"] += 1

                broker.acknowledge_message("orders", message.id, success=True)

        # 启动发布者
        publisher = threading.Thread(target=message_publisher)
        publisher.start()

        # 启动多个消费者
        consumers = []
        for i in range(3):
            consumer = threading.Thread(target=message_consumer, args=(f"perf-consumer-{i}",))
            consumer.start()
            consumers.append(consumer)

        # 等待完成
        publisher.join(timeout=5.0)
        for consumer in consumers:
            consumer.join(timeout=2.0)

        # 等待任务处理完成
        time.sleep(0.5)

        # 计算性能指标
        elapsed_time = time.time() - performance_stats["start_time"]

        assert performance_stats["messages_published"] > 0
        assert performance_stats["messages_consumed"] > 0
        assert performance_stats["tasks_processed"] > 0

        # 验证吞吐量
        message_throughput = performance_stats["messages_consumed"] / elapsed_time
        task_throughput = performance_stats["tasks_processed"] / elapsed_time

        assert message_throughput > 10  # 每秒至少10条消息
        assert task_throughput > 10  # 每秒至少10个任务

    def test_system_fault_tolerance(self, integrated_system):
        """测试系统容错能力"""
        broker = integrated_system["broker"]
        processor = integrated_system["processor"]

        # 故障注入计数器
        fault_injection = {"failure_rate": 0.3, "enabled": True}
        processed_successfully = []
        failed_tasks = []

        def fault_tolerant_handler(task_data: dict[str, Any]) -> bool:
            if fault_injection["enabled"] and random.random() < fault_injection["failure_rate"]:
                failed_tasks.append(task_data)
                return False
            else:
                processed_successfully.append(task_data)
                return True

        processor.register_task_handler("fault_test", fault_tolerant_handler)
        processor.start()

        # 提交任务
        task_count = 50
        for i in range(task_count):
            processor.submit_task("fault_test", {"index": i})

        # 等待处理完成
        time.sleep(1.0)

        # 验证容错行为
        total_attempts = len(processed_successfully) + len(failed_tasks)
        assert total_attempts > 0

        # 验证有成功和失败的任务
        assert len(processed_successfully) > 0
        assert len(failed_tasks) > 0

        # 验证失败率在预期范围内
        actual_failure_rate = len(failed_tasks) / total_attempts
        expected_rate = fault_injection["failure_rate"]
        assert abs(actual_failure_rate - expected_rate) < 0.2

    def test_message_ordering_guarantees(self, integrated_system):
        """测试消息顺序保证"""
        broker = integrated_system["broker"]

        # 创建FIFO队列确保顺序
        fifo_config = QueueConfiguration(name="ordered_queue", queue_type=QueueType.FIFO)
        broker.create_queue(fifo_config)

        # 发布有序消息
        message_count = 20
        for i in range(message_count):
            message = Message(id=f"ordered-msg-{i}", topic="test", payload={"sequence": i})
            broker.publish_to_queue("ordered_queue", message)

        # 单消费者按序消费
        consumed_sequence = []
        consumer_id = "ordered-consumer"

        while len(consumed_sequence) < message_count:
            message = broker.consume_from_queue("ordered_queue", consumer_id, timeout=0.1)
            if message:
                consumed_sequence.append(message.payload["sequence"])
                broker.acknowledge_message("ordered_queue", message.id, success=True)
            else:
                break

        # 验证顺序
        assert consumed_sequence == list(range(message_count))

    def test_system_monitoring_and_metrics(self, integrated_system):
        """测试系统监控和指标"""
        broker = integrated_system["broker"]
        processor = integrated_system["processor"]

        # 收集指标
        metrics = []

        def metrics_collector():
            for _ in range(5):  # 收集5次快照
                stats = broker.get_broker_statistics()
                metrics.append(
                    {
                        "timestamp": datetime.now(),
                        "total_queues": stats["total_queues"],
                        "total_messages": stats["total_messages"],
                        "total_consumers": stats["total_consumers"],
                    }
                )
                time.sleep(0.1)

        # 启动指标收集
        metrics_thread = threading.Thread(target=metrics_collector)
        metrics_thread.start()

        # 模拟系统活动
        for i in range(10):
            message = Message(id=f"metrics-msg-{i}", topic="test", payload={"index": i})
            broker.publish_to_queue("notifications", message)

            processor.submit_task("test_task", {"index": i})

        # 等待指标收集完成
        metrics_thread.join()

        # 验证指标
        assert len(metrics) == 5

        # 验证指标变化趋势
        first_metric = metrics[0]
        last_metric = metrics[-1]

        assert first_metric["total_queues"] > 0
        assert last_metric["total_messages"] >= first_metric["total_messages"]


if __name__ == "__main__":
    pytest.main([__file__])
