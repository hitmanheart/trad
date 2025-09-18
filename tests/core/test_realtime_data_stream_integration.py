#!/usr/bin/env python3
"""
实时数据流处理集成测试

测试实时数据流处理的完整功能，包括：
- 数据流接收和缓冲
- 流式数据处理和转换
- 实时聚合和窗口计算
- 流式数据路由和分发
- 背压控制和流量管理
- 流处理性能监控
"""

import asyncio
import statistics
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import pytest


class StreamStatus(Enum):
    """流状态"""

    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    ERROR = "error"


class WindowType(Enum):
    """窗口类型"""

    TUMBLING = "tumbling"  # 滚动窗口
    SLIDING = "sliding"  # 滑动窗口
    SESSION = "session"  # 会话窗口


class BackpressureStrategy(Enum):
    """背压策略"""

    DROP_OLDEST = "drop_oldest"
    DROP_NEWEST = "drop_newest"
    BLOCK = "block"
    SAMPLE = "sample"


@dataclass
class StreamEvent:
    """流事件"""

    event_id: str
    timestamp: datetime
    event_type: str
    data: dict[str, Any]
    source: str = ""
    partition_key: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class StreamWindow:
    """流窗口"""

    window_id: str
    window_type: WindowType
    start_time: datetime
    end_time: datetime
    events: list[StreamEvent] = field(default_factory=list)
    aggregated_data: dict[str, Any] = field(default_factory=dict)
    is_closed: bool = False


@dataclass
class StreamMetrics:
    """流指标"""

    events_processed: int = 0
    events_per_second: float = 0.0
    processing_latency_ms: float = 0.0
    buffer_utilization: float = 0.0
    error_count: int = 0
    last_updated: datetime = field(default_factory=datetime.now)


class MockStreamBuffer:
    """模拟流缓冲区"""

    def __init__(
        self,
        max_size: int = 10000,
        backpressure_strategy: BackpressureStrategy = BackpressureStrategy.DROP_OLDEST,
    ):
        self.max_size = max_size
        self.backpressure_strategy = backpressure_strategy
        self.buffer = deque(
            maxlen=max_size if backpressure_strategy == BackpressureStrategy.DROP_OLDEST else None
        )
        self.total_received = 0
        self.total_dropped = 0
        self._lock = asyncio.Lock()

    async def put(self, event: StreamEvent) -> bool:
        """添加事件到缓冲区"""
        async with self._lock:
            self.total_received += 1

            if self.backpressure_strategy == BackpressureStrategy.DROP_OLDEST:
                if len(self.buffer) >= self.max_size:
                    self.buffer.popleft()
                    self.total_dropped += 1
                self.buffer.append(event)
                return True

            elif self.backpressure_strategy == BackpressureStrategy.DROP_NEWEST:
                if len(self.buffer) >= self.max_size:
                    self.total_dropped += 1
                    return False
                self.buffer.append(event)
                return True

            elif self.backpressure_strategy == BackpressureStrategy.BLOCK:
                while len(self.buffer) >= self.max_size:
                    await asyncio.sleep(0.001)  # 等待缓冲区有空间
                self.buffer.append(event)
                return True

            elif self.backpressure_strategy == BackpressureStrategy.SAMPLE:
                if len(self.buffer) >= self.max_size:
                    # 采样策略：随机丢弃一半事件
                    if self.total_received % 2 == 0:
                        self.total_dropped += 1
                        return False
                self.buffer.append(event)
                return True

    async def get(self) -> StreamEvent | None:
        """从缓冲区获取事件"""
        async with self._lock:
            if self.buffer:
                return self.buffer.popleft()
            return None

    async def get_batch(self, batch_size: int) -> list[StreamEvent]:
        """批量获取事件"""
        async with self._lock:
            batch = []
            for _ in range(min(batch_size, len(self.buffer))):
                if self.buffer:
                    batch.append(self.buffer.popleft())
            return batch

    def size(self) -> int:
        """获取缓冲区大小"""
        return len(self.buffer)

    def utilization(self) -> float:
        """获取缓冲区利用率"""
        return len(self.buffer) / self.max_size if self.max_size > 0 else 0.0

    def get_stats(self) -> dict[str, Any]:
        """获取统计信息"""
        return {
            "size": len(self.buffer),
            "max_size": self.max_size,
            "utilization": self.utilization(),
            "total_received": self.total_received,
            "total_dropped": self.total_dropped,
            "drop_rate": self.total_dropped / self.total_received
            if self.total_received > 0
            else 0.0,
        }


class MockStreamProcessor:
    """模拟流处理器"""

    def __init__(self, processor_id: str):
        self.processor_id = processor_id
        self.status = StreamStatus.CREATED
        self.input_buffer = MockStreamBuffer()
        self.output_buffer = MockStreamBuffer()
        self.processing_functions: list[Callable] = []
        self.metrics = StreamMetrics()
        self._processing_task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()

    def add_processing_function(self, func: Callable[[StreamEvent], StreamEvent]) -> None:
        """添加处理函数"""
        self.processing_functions.append(func)

    async def start(self) -> None:
        """启动流处理器"""
        if self.status == StreamStatus.RUNNING:
            return

        self.status = StreamStatus.RUNNING
        self._stop_event.clear()
        self._processing_task = asyncio.create_task(self._process_stream())

    async def stop(self) -> None:
        """停止流处理器"""
        if self.status != StreamStatus.RUNNING:
            return

        self.status = StreamStatus.STOPPED
        self._stop_event.set()

        if self._processing_task:
            await self._processing_task

    async def pause(self) -> None:
        """暂停流处理器"""
        if self.status == StreamStatus.RUNNING:
            self.status = StreamStatus.PAUSED

    async def resume(self) -> None:
        """恢复流处理器"""
        if self.status == StreamStatus.PAUSED:
            self.status = StreamStatus.RUNNING

    async def _process_stream(self) -> None:
        """处理流数据"""
        last_metrics_update = time.time()
        processed_count = 0

        while not self._stop_event.is_set():
            try:
                if self.status == StreamStatus.PAUSED:
                    await asyncio.sleep(0.1)
                    continue

                # 批量处理事件
                events = await self.input_buffer.get_batch(100)
                if not events:
                    await asyncio.sleep(0.001)
                    continue

                start_time = time.time()

                for event in events:
                    processed_event = event

                    # 应用所有处理函数
                    for func in self.processing_functions:
                        try:
                            processed_event = func(processed_event)
                        except Exception:
                            self.metrics.error_count += 1
                            # 记录错误但继续处理
                            continue

                    # 输出处理后的事件
                    await self.output_buffer.put(processed_event)
                    processed_count += 1

                # 更新指标
                processing_time = time.time() - start_time
                self.metrics.processing_latency_ms = processing_time * 1000

                # 每秒更新一次吞吐量指标
                current_time = time.time()
                if current_time - last_metrics_update >= 1.0:
                    self.metrics.events_per_second = processed_count / (
                        current_time - last_metrics_update
                    )
                    self.metrics.events_processed += processed_count
                    self.metrics.buffer_utilization = self.input_buffer.utilization()
                    self.metrics.last_updated = datetime.now()

                    processed_count = 0
                    last_metrics_update = current_time
                else:
                    # 即使不到1秒也要更新总处理数，确保指标准确
                    self.metrics.events_processed += processed_count
                    processed_count = 0

            except Exception:
                self.metrics.error_count += 1
                self.status = StreamStatus.ERROR
                break

    async def send_event(self, event: StreamEvent) -> bool:
        """发送事件到处理器"""
        return await self.input_buffer.put(event)

    async def receive_event(self) -> StreamEvent | None:
        """从处理器接收事件"""
        return await self.output_buffer.get()

    def get_metrics(self) -> StreamMetrics:
        """获取处理器指标"""
        return self.metrics


class MockWindowManager:
    """模拟窗口管理器"""

    def __init__(self):
        self.windows: dict[str, StreamWindow] = {}
        self.window_configs: dict[str, dict[str, Any]] = {}
        self.aggregation_functions: dict[str, Callable] = {}

    def create_window_config(
        self, config_id: str, window_type: WindowType, size_seconds: int, slide_seconds: int = None
    ) -> None:
        """创建窗口配置"""
        self.window_configs[config_id] = {
            "window_type": window_type,
            "size_seconds": size_seconds,
            "slide_seconds": slide_seconds or size_seconds,
        }

    def add_aggregation_function(self, name: str, func: Callable[[list[StreamEvent]], Any]) -> None:
        """添加聚合函数"""
        self.aggregation_functions[name] = func

    def process_event(self, event: StreamEvent, config_id: str) -> list[StreamWindow]:
        """处理事件并返回完成的窗口"""
        if config_id not in self.window_configs:
            return []

        config = self.window_configs[config_id]
        completed_windows = []

        if config["window_type"] == WindowType.TUMBLING:
            completed_windows.extend(self._process_tumbling_window(event, config))
        elif config["window_type"] == WindowType.SLIDING:
            completed_windows.extend(self._process_sliding_window(event, config))
        elif config["window_type"] == WindowType.SESSION:
            completed_windows.extend(self._process_session_window(event, config))

        return completed_windows

    def _process_tumbling_window(
        self, event: StreamEvent, config: dict[str, Any]
    ) -> list[StreamWindow]:
        """处理滚动窗口"""
        size_seconds = config["size_seconds"]

        # 计算事件所属的窗口
        window_start = datetime.fromtimestamp(
            (event.timestamp.timestamp() // size_seconds) * size_seconds
        )
        window_end = window_start + timedelta(seconds=size_seconds)
        window_id = f"tumbling_{window_start.isoformat()}"

        # 获取或创建窗口
        if window_id not in self.windows:
            self.windows[window_id] = StreamWindow(
                window_id=window_id,
                window_type=WindowType.TUMBLING,
                start_time=window_start,
                end_time=window_end,
            )

        window = self.windows[window_id]
        window.events.append(event)

        # 检查窗口是否应该关闭
        completed_windows = []
        current_time = datetime.now()

        for win_id, win in list(self.windows.items()):
            if win.window_type == WindowType.TUMBLING and not win.is_closed:
                if current_time >= win.end_time:
                    win.is_closed = True
                    self._aggregate_window(win)
                    completed_windows.append(win)
                    del self.windows[win_id]

        return completed_windows

    def _process_sliding_window(
        self, event: StreamEvent, config: dict[str, Any]
    ) -> list[StreamWindow]:
        """处理滑动窗口"""
        size_seconds = config["size_seconds"]
        slide_seconds = config["slide_seconds"]

        completed_windows = []
        current_time = datetime.now()

        # 为滑动窗口创建多个重叠的窗口
        window_start = datetime.fromtimestamp(
            (event.timestamp.timestamp() // slide_seconds) * slide_seconds
        )

        # 创建当前事件可能属于的所有窗口
        for i in range(size_seconds // slide_seconds):
            start_time = window_start - timedelta(seconds=i * slide_seconds)
            end_time = start_time + timedelta(seconds=size_seconds)

            if start_time <= event.timestamp < end_time:
                window_id = f"sliding_{start_time.isoformat()}"

                if window_id not in self.windows:
                    self.windows[window_id] = StreamWindow(
                        window_id=window_id,
                        window_type=WindowType.SLIDING,
                        start_time=start_time,
                        end_time=end_time,
                    )

                self.windows[window_id].events.append(event)

        # 检查并关闭过期的窗口
        for win_id, win in list(self.windows.items()):
            if win.window_type == WindowType.SLIDING and not win.is_closed:
                if current_time >= win.end_time:
                    win.is_closed = True
                    self._aggregate_window(win)
                    completed_windows.append(win)
                    del self.windows[win_id]

        return completed_windows

    def _process_session_window(
        self, event: StreamEvent, config: dict[str, Any]
    ) -> list[StreamWindow]:
        """处理会话窗口"""
        session_timeout = config.get("session_timeout", 300)  # 默认5分钟超时
        partition_key = event.partition_key or "default"

        completed_windows = []
        current_time = datetime.now()

        # 查找活跃的会话窗口
        active_window = None
        for window in self.windows.values():
            if (
                window.window_type == WindowType.SESSION
                and not window.is_closed
                and window.window_id.endswith(partition_key)
            ):
                # 检查事件是否在会话超时时间内
                if window.events:
                    last_event_time = max(e.timestamp for e in window.events)
                    if (event.timestamp - last_event_time).seconds <= session_timeout:
                        active_window = window
                        break

        # 如果没有活跃窗口，创建新的会话窗口
        if not active_window:
            window_id = f"session_{event.timestamp.isoformat()}_{partition_key}"
            active_window = StreamWindow(
                window_id=window_id,
                window_type=WindowType.SESSION,
                start_time=event.timestamp,
                end_time=event.timestamp + timedelta(seconds=session_timeout),
            )
            self.windows[window_id] = active_window

        # 添加事件到会话窗口
        active_window.events.append(event)
        active_window.end_time = event.timestamp + timedelta(seconds=session_timeout)

        # 检查并关闭超时的会话窗口
        for win_id, win in list(self.windows.items()):
            if win.window_type == WindowType.SESSION and not win.is_closed:
                if current_time >= win.end_time:
                    win.is_closed = True
                    self._aggregate_window(win)
                    completed_windows.append(win)
                    del self.windows[win_id]

        return completed_windows

    def _aggregate_window(self, window: StreamWindow) -> None:
        """聚合窗口数据"""
        if not window.events:
            return

        # 应用所有聚合函数
        for name, func in self.aggregation_functions.items():
            try:
                window.aggregated_data[name] = func(window.events)
            except Exception:
                # 聚合失败时跳过
                continue

    def get_active_windows(self) -> list[StreamWindow]:
        """获取活跃窗口"""
        return [w for w in self.windows.values() if not w.is_closed]

    def cleanup_old_windows(self, max_age_seconds: int = 3600) -> int:
        """清理旧窗口"""
        current_time = datetime.now()
        old_windows = []

        for win_id, window in self.windows.items():
            if (current_time - window.end_time).seconds > max_age_seconds:
                old_windows.append(win_id)

        for win_id in old_windows:
            del self.windows[win_id]

        return len(old_windows)


class MockStreamRouter:
    """模拟流路由器"""

    def __init__(self):
        self.routes: dict[str, list[str]] = {}  # event_type -> [destination_ids]
        self.destinations: dict[str, MockStreamProcessor] = {}
        self.routing_functions: dict[str, Callable[[StreamEvent], list[str]]] = {}

    def add_route(self, event_type: str, destination_id: str) -> None:
        """添加路由规则"""
        if event_type not in self.routes:
            self.routes[event_type] = []
        self.routes[event_type].append(destination_id)

    def add_destination(self, destination_id: str, processor: MockStreamProcessor) -> None:
        """添加目标处理器"""
        self.destinations[destination_id] = processor

    def add_routing_function(self, name: str, func: Callable[[StreamEvent], list[str]]) -> None:
        """添加自定义路由函数"""
        self.routing_functions[name] = func

    async def route_event(self, event: StreamEvent) -> dict[str, bool]:
        """路由事件到目标处理器"""
        destinations = set()

        # 基于事件类型的路由
        if event.event_type in self.routes:
            destinations.update(self.routes[event.event_type])

        # 应用自定义路由函数
        for func in self.routing_functions.values():
            try:
                custom_destinations = func(event)
                destinations.update(custom_destinations)
            except Exception:
                # 路由函数失败时跳过
                continue

        # 发送事件到所有目标
        results = {}
        for dest_id in destinations:
            if dest_id in self.destinations:
                success = await self.destinations[dest_id].send_event(event)
                results[dest_id] = success
            else:
                results[dest_id] = False

        return results

    def get_route_stats(self) -> dict[str, Any]:
        """获取路由统计"""
        return {
            "total_routes": sum(len(dests) for dests in self.routes.values()),
            "event_types": list(self.routes.keys()),
            "destinations": list(self.destinations.keys()),
            "routing_functions": list(self.routing_functions.keys()),
        }


class MockStreamMonitor:
    """模拟流监控器"""

    def __init__(self):
        self.processors: dict[str, MockStreamProcessor] = {}
        self.global_metrics = StreamMetrics()
        self.alerts: list[dict[str, Any]] = []
        self.thresholds = {
            "max_latency_ms": 1000,
            "min_throughput_eps": 100,
            "max_error_rate": 0.05,
            "max_buffer_utilization": 0.8,
        }

    def register_processor(self, processor_id: str, processor: MockStreamProcessor) -> None:
        """注册处理器"""
        self.processors[processor_id] = processor

    def set_threshold(self, metric: str, value: float) -> None:
        """设置阈值"""
        self.thresholds[metric] = value

    def collect_metrics(self) -> dict[str, Any]:
        """收集指标"""
        all_metrics = {}
        total_events = 0
        total_errors = 0
        total_latency = 0.0
        active_processors = 0

        for proc_id, processor in self.processors.items():
            metrics = processor.get_metrics()
            all_metrics[proc_id] = {
                "events_processed": metrics.events_processed,
                "events_per_second": metrics.events_per_second,
                "processing_latency_ms": metrics.processing_latency_ms,
                "buffer_utilization": metrics.buffer_utilization,
                "error_count": metrics.error_count,
                "status": processor.status.value,
            }

            if processor.status == StreamStatus.RUNNING:
                active_processors += 1
                total_events += metrics.events_processed
                total_errors += metrics.error_count
                total_latency += metrics.processing_latency_ms

        # 计算全局指标
        if active_processors > 0:
            self.global_metrics.events_processed = total_events
            self.global_metrics.error_count = total_errors
            self.global_metrics.processing_latency_ms = total_latency / active_processors

        all_metrics["global"] = {
            "total_events_processed": self.global_metrics.events_processed,
            "total_error_count": self.global_metrics.error_count,
            "average_latency_ms": self.global_metrics.processing_latency_ms,
            "active_processors": active_processors,
            "total_processors": len(self.processors),
        }

        return all_metrics

    def check_alerts(self) -> list[dict[str, Any]]:
        """检查告警"""
        new_alerts = []

        for proc_id, processor in self.processors.items():
            metrics = processor.get_metrics()

            # 检查延迟告警
            if metrics.processing_latency_ms > self.thresholds["max_latency_ms"]:
                new_alerts.append(
                    {
                        "type": "high_latency",
                        "processor_id": proc_id,
                        "value": metrics.processing_latency_ms,
                        "threshold": self.thresholds["max_latency_ms"],
                        "timestamp": datetime.now(),
                    }
                )

            # 检查吞吐量告警
            if metrics.events_per_second < self.thresholds["min_throughput_eps"]:
                new_alerts.append(
                    {
                        "type": "low_throughput",
                        "processor_id": proc_id,
                        "value": metrics.events_per_second,
                        "threshold": self.thresholds["min_throughput_eps"],
                        "timestamp": datetime.now(),
                    }
                )

            # 检查错误率告警
            if metrics.events_processed > 0:
                error_rate = metrics.error_count / metrics.events_processed
                if error_rate > self.thresholds["max_error_rate"]:
                    new_alerts.append(
                        {
                            "type": "high_error_rate",
                            "processor_id": proc_id,
                            "value": error_rate,
                            "threshold": self.thresholds["max_error_rate"],
                            "timestamp": datetime.now(),
                        }
                    )

            # 检查缓冲区利用率告警
            if metrics.buffer_utilization > self.thresholds["max_buffer_utilization"]:
                new_alerts.append(
                    {
                        "type": "high_buffer_utilization",
                        "processor_id": proc_id,
                        "value": metrics.buffer_utilization,
                        "threshold": self.thresholds["max_buffer_utilization"],
                        "timestamp": datetime.now(),
                    }
                )

        self.alerts.extend(new_alerts)
        return new_alerts

    def get_alerts(self, alert_type: str = None, since: datetime = None) -> list[dict[str, Any]]:
        """获取告警"""
        filtered_alerts = self.alerts

        if alert_type:
            filtered_alerts = [a for a in filtered_alerts if a["type"] == alert_type]

        if since:
            filtered_alerts = [a for a in filtered_alerts if a["timestamp"] >= since]

        return filtered_alerts

    def clear_alerts(self) -> None:
        """清空告警"""
        self.alerts.clear()


class TestStreamBuffer:
    """流缓冲区测试"""

    @pytest.fixture
    def sample_events(self):
        return [
            StreamEvent(
                event_id=f"event_{i}",
                timestamp=datetime.now(),
                event_type="test_event",
                data={"value": i},
            )
            for i in range(10)
        ]

    @pytest.mark.asyncio
    async def test_buffer_basic_operations(self, sample_events):
        """测试缓冲区基本操作"""
        buffer = MockStreamBuffer(max_size=5)

        # 测试添加事件
        for event in sample_events[:3]:
            result = await buffer.put(event)
            assert result is True

        assert buffer.size() == 3

        # 测试获取事件
        event = await buffer.get()
        assert event is not None
        assert event.event_id == "event_0"
        assert buffer.size() == 2

        # 测试批量获取
        batch = await buffer.get_batch(2)
        assert len(batch) == 2
        assert batch[0].event_id == "event_1"
        assert batch[1].event_id == "event_2"
        assert buffer.size() == 0

    @pytest.mark.asyncio
    async def test_backpressure_drop_oldest(self, sample_events):
        """测试丢弃最旧事件的背压策略"""
        buffer = MockStreamBuffer(
            max_size=3, backpressure_strategy=BackpressureStrategy.DROP_OLDEST
        )

        # 填满缓冲区并超出容量
        for event in sample_events[:5]:
            await buffer.put(event)

        assert buffer.size() == 3

        # 验证最旧的事件被丢弃
        first_event = await buffer.get()
        assert first_event.event_id == "event_2"  # event_0和event_1被丢弃

        stats = buffer.get_stats()
        assert stats["total_received"] == 5
        assert stats["total_dropped"] == 2

    @pytest.mark.asyncio
    async def test_backpressure_drop_newest(self, sample_events):
        """测试丢弃最新事件的背压策略"""
        buffer = MockStreamBuffer(
            max_size=3, backpressure_strategy=BackpressureStrategy.DROP_NEWEST
        )

        # 填满缓冲区
        for event in sample_events[:3]:
            result = await buffer.put(event)
            assert result is True

        # 尝试添加更多事件，应该被拒绝
        for event in sample_events[3:5]:
            result = await buffer.put(event)
            assert result is False

        assert buffer.size() == 3

        # 验证原始事件仍在缓冲区
        first_event = await buffer.get()
        assert first_event.event_id == "event_0"

    @pytest.mark.asyncio
    async def test_buffer_utilization(self, sample_events):
        """测试缓冲区利用率"""
        buffer = MockStreamBuffer(max_size=10)

        assert buffer.utilization() == 0.0

        # 添加5个事件
        for event in sample_events[:5]:
            await buffer.put(event)

        assert buffer.utilization() == 0.5

        # 添加更多事件
        for event in sample_events[5:]:
            await buffer.put(event)

        assert buffer.utilization() == 1.0


class TestStreamProcessor:
    """流处理器测试"""

    @pytest.fixture
    def processor(self):
        return MockStreamProcessor("test_processor")

    @pytest.fixture
    def sample_events(self):
        return [
            StreamEvent(
                event_id=f"event_{i}",
                timestamp=datetime.now(),
                event_type="test_event",
                data={"value": i},
            )
            for i in range(5)
        ]

    @pytest.mark.asyncio
    async def test_processor_lifecycle(self, processor):
        """测试处理器生命周期"""
        assert processor.status == StreamStatus.CREATED

        # 启动处理器
        await processor.start()
        assert processor.status == StreamStatus.RUNNING

        # 暂停处理器
        await processor.pause()
        assert processor.status == StreamStatus.PAUSED

        # 恢复处理器
        await processor.resume()
        assert processor.status == StreamStatus.RUNNING

        # 停止处理器
        await processor.stop()
        assert processor.status == StreamStatus.STOPPED

    @pytest.mark.asyncio
    async def test_event_processing(self, processor, sample_events):
        """测试事件处理"""

        # 添加处理函数
        def double_value(event: StreamEvent) -> StreamEvent:
            new_event = StreamEvent(
                event_id=event.event_id,
                timestamp=event.timestamp,
                event_type=event.event_type,
                data={"value": event.data["value"] * 2},
            )
            return new_event

        processor.add_processing_function(double_value)

        # 启动处理器
        await processor.start()

        # 发送事件
        for event in sample_events:
            await processor.send_event(event)

        # 等待处理完成
        await asyncio.sleep(0.1)

        # 接收处理后的事件
        processed_events = []
        for _ in range(len(sample_events)):
            event = await processor.receive_event()
            if event:
                processed_events.append(event)

        assert len(processed_events) == len(sample_events)

        # 验证处理结果
        for i, event in enumerate(processed_events):
            assert event.data["value"] == i * 2

        await processor.stop()

    @pytest.mark.asyncio
    async def test_processing_metrics(self, processor, sample_events):
        """测试处理指标"""
        await processor.start()

        # 发送事件
        for event in sample_events:
            await processor.send_event(event)

        # 等待处理和指标更新
        await asyncio.sleep(1.1)  # 超过1秒以触发指标更新

        metrics = processor.get_metrics()
        assert metrics.events_processed >= 0
        assert metrics.events_per_second >= 0
        assert metrics.processing_latency_ms >= 0

        await processor.stop()


class TestWindowManager:
    """窗口管理器测试"""

    @pytest.fixture
    def window_manager(self):
        manager = MockWindowManager()

        # 添加聚合函数
        manager.add_aggregation_function("count", lambda events: len(events))
        manager.add_aggregation_function(
            "sum", lambda events: sum(e.data.get("value", 0) for e in events)
        )
        manager.add_aggregation_function(
            "avg",
            lambda events: statistics.mean(e.data.get("value", 0) for e in events) if events else 0,
        )

        return manager

    @pytest.fixture
    def sample_events(self):
        base_time = datetime.now()
        return [
            StreamEvent(
                event_id=f"event_{i}",
                timestamp=base_time + timedelta(seconds=i),
                event_type="test_event",
                data={"value": i + 1},
            )
            for i in range(10)
        ]

    def test_tumbling_window(self, window_manager, sample_events):
        """测试滚动窗口"""
        # 创建5秒滚动窗口
        window_manager.create_window_config("tumbling_5s", WindowType.TUMBLING, 5)

        completed_windows = []

        # 处理事件
        for event in sample_events:
            windows = window_manager.process_event(event, "tumbling_5s")
            completed_windows.extend(windows)

        # 验证窗口创建
        active_windows = window_manager.get_active_windows()
        assert len(active_windows) >= 1

        # 验证窗口包含正确的事件
        for window in active_windows:
            assert window.window_type == WindowType.TUMBLING
            assert len(window.events) > 0

            # 验证所有事件都在窗口时间范围内
            for event in window.events:
                assert window.start_time <= event.timestamp < window.end_time

    def test_sliding_window(self, window_manager, sample_events):
        """测试滑动窗口"""
        # 创建5秒窗口，2秒滑动
        window_manager.create_window_config("sliding_5s_2s", WindowType.SLIDING, 5, 2)

        completed_windows = []

        # 处理事件
        for event in sample_events[:6]:  # 只处理前6个事件
            windows = window_manager.process_event(event, "sliding_5s_2s")
            completed_windows.extend(windows)

        # 滑动窗口应该创建多个重叠的窗口
        active_windows = window_manager.get_active_windows()

        # 验证窗口重叠
        if len(active_windows) >= 2:
            window1, window2 = active_windows[0], active_windows[1]
            # 检查是否有时间重叠
            overlap = (
                min(window1.end_time, window2.end_time)
                - max(window1.start_time, window2.start_time)
            ).total_seconds()
            assert overlap > 0  # 应该有重叠

    def test_session_window(self, window_manager, sample_events):
        """测试会话窗口"""
        # 创建会话窗口，30秒超时
        window_manager.create_window_config("session_30s", WindowType.SESSION, 0)
        window_manager.window_configs["session_30s"]["session_timeout"] = 30

        # 为事件设置分区键
        for i, event in enumerate(sample_events[:5]):
            event.partition_key = "user1" if i < 3 else "user2"

        completed_windows = []

        # 处理事件
        for event in sample_events[:5]:
            windows = window_manager.process_event(event, "session_30s")
            completed_windows.extend(windows)

        # 验证为不同用户创建了不同的会话窗口
        active_windows = window_manager.get_active_windows()
        user1_windows = [w for w in active_windows if "user1" in w.window_id]
        user2_windows = [w for w in active_windows if "user2" in w.window_id]

        assert len(user1_windows) >= 1
        assert len(user2_windows) >= 1

    def test_window_aggregation(self, window_manager, sample_events):
        """测试窗口聚合"""
        # 创建窗口并强制关闭以触发聚合
        window_manager.create_window_config("test_agg", WindowType.TUMBLING, 10)

        # 处理事件
        for event in sample_events[:5]:
            window_manager.process_event(event, "test_agg")

        # 手动关闭窗口以触发聚合
        active_windows = window_manager.get_active_windows()
        if active_windows:
            window = active_windows[0]
            window.is_closed = True
            window_manager._aggregate_window(window)

            # 验证聚合结果
            assert "count" in window.aggregated_data
            assert "sum" in window.aggregated_data
            assert "avg" in window.aggregated_data

            assert window.aggregated_data["count"] == len(window.events)
            assert window.aggregated_data["sum"] == sum(e.data["value"] for e in window.events)


class TestStreamRouter:
    """流路由器测试"""

    @pytest.fixture
    def setup_routing_system(self):
        router = MockStreamRouter()

        # 创建目标处理器
        processor1 = MockStreamProcessor("processor1")
        processor2 = MockStreamProcessor("processor2")
        processor3 = MockStreamProcessor("processor3")

        router.add_destination("proc1", processor1)
        router.add_destination("proc2", processor2)
        router.add_destination("proc3", processor3)

        return router, [processor1, processor2, processor3]

    @pytest.mark.asyncio
    async def test_basic_routing(self, setup_routing_system):
        """测试基本路由"""
        router, processors = setup_routing_system

        # 添加路由规则
        router.add_route("type_a", "proc1")
        router.add_route("type_b", "proc2")
        router.add_route("type_c", "proc3")

        # 创建测试事件
        event_a = StreamEvent("1", datetime.now(), "type_a", {"data": "a"})
        event_b = StreamEvent("2", datetime.now(), "type_b", {"data": "b"})

        # 路由事件
        result_a = await router.route_event(event_a)
        result_b = await router.route_event(event_b)

        # 验证路由结果
        assert "proc1" in result_a
        assert result_a["proc1"] is True

        assert "proc2" in result_b
        assert result_b["proc2"] is True

    @pytest.mark.asyncio
    async def test_multicast_routing(self, setup_routing_system):
        """测试多播路由"""
        router, processors = setup_routing_system

        # 同一事件类型路由到多个处理器
        router.add_route("broadcast", "proc1")
        router.add_route("broadcast", "proc2")
        router.add_route("broadcast", "proc3")

        event = StreamEvent("1", datetime.now(), "broadcast", {"data": "test"})
        result = await router.route_event(event)

        # 验证事件被发送到所有处理器
        assert len(result) == 3
        assert all(success for success in result.values())

    @pytest.mark.asyncio
    async def test_custom_routing_function(self, setup_routing_system):
        """测试自定义路由函数"""
        router, processors = setup_routing_system

        # 添加自定义路由函数
        def value_based_routing(event: StreamEvent) -> list[str]:
            value = event.data.get("value", 0)
            if value < 5:
                return ["proc1"]
            elif value < 10:
                return ["proc2"]
            else:
                return ["proc3"]

        router.add_routing_function("value_routing", value_based_routing)

        # 测试不同值的路由
        event1 = StreamEvent("1", datetime.now(), "test", {"value": 3})
        event2 = StreamEvent("2", datetime.now(), "test", {"value": 7})
        event3 = StreamEvent("3", datetime.now(), "test", {"value": 15})

        result1 = await router.route_event(event1)
        result2 = await router.route_event(event2)
        result3 = await router.route_event(event3)

        # 验证路由结果
        assert "proc1" in result1
        assert "proc2" in result2
        assert "proc3" in result3

    def test_route_statistics(self, setup_routing_system):
        """测试路由统计"""
        router, processors = setup_routing_system

        # 添加一些路由规则
        router.add_route("type_a", "proc1")
        router.add_route("type_a", "proc2")
        router.add_route("type_b", "proc3")

        stats = router.get_route_stats()

        assert stats["total_routes"] == 3
        assert "type_a" in stats["event_types"]
        assert "type_b" in stats["event_types"]
        assert len(stats["destinations"]) == 3


class TestStreamMonitor:
    """流监控器测试"""

    @pytest.fixture
    def setup_monitoring_system(self):
        monitor = MockStreamMonitor()

        # 创建处理器
        processor1 = MockStreamProcessor("proc1")
        processor2 = MockStreamProcessor("proc2")

        monitor.register_processor("proc1", processor1)
        monitor.register_processor("proc2", processor2)

        return monitor, [processor1, processor2]

    def test_metrics_collection(self, setup_monitoring_system):
        """测试指标收集"""
        monitor, processors = setup_monitoring_system

        # 模拟一些指标数据
        processors[0].metrics.events_processed = 100
        processors[0].metrics.events_per_second = 50.0
        processors[0].metrics.processing_latency_ms = 10.0
        processors[0].status = StreamStatus.RUNNING

        processors[1].metrics.events_processed = 200
        processors[1].metrics.events_per_second = 75.0
        processors[1].metrics.processing_latency_ms = 15.0
        processors[1].status = StreamStatus.RUNNING

        # 收集指标
        metrics = monitor.collect_metrics()

        # 验证处理器指标
        assert "proc1" in metrics
        assert "proc2" in metrics
        assert metrics["proc1"]["events_processed"] == 100
        assert metrics["proc2"]["events_processed"] == 200

        # 验证全局指标
        assert "global" in metrics
        assert metrics["global"]["total_events_processed"] == 300
        assert metrics["global"]["active_processors"] == 2
        assert metrics["global"]["average_latency_ms"] == 12.5

    def test_alert_generation(self, setup_monitoring_system):
        """测试告警生成"""
        monitor, processors = setup_monitoring_system

        # 设置告警阈值
        monitor.set_threshold("max_latency_ms", 20.0)
        monitor.set_threshold("min_throughput_eps", 60.0)
        monitor.set_threshold("max_error_rate", 0.1)

        # 模拟超出阈值的指标
        processors[0].metrics.processing_latency_ms = 25.0  # 超出延迟阈值
        processors[0].metrics.events_per_second = 50.0  # 低于吞吐量阈值
        processors[0].metrics.events_processed = 100
        processors[0].metrics.error_count = 15  # 15%错误率

        # 检查告警
        alerts = monitor.check_alerts()

        # 验证告警
        alert_types = [alert["type"] for alert in alerts]
        assert "high_latency" in alert_types
        assert "low_throughput" in alert_types
        assert "high_error_rate" in alert_types

    def test_alert_filtering(self, setup_monitoring_system):
        """测试告警过滤"""
        monitor, processors = setup_monitoring_system

        # 添加一些测试告警
        test_time = datetime.now()
        monitor.alerts = [
            {"type": "high_latency", "processor_id": "proc1", "timestamp": test_time},
            {
                "type": "low_throughput",
                "processor_id": "proc1",
                "timestamp": test_time - timedelta(minutes=5),
            },
            {
                "type": "high_latency",
                "processor_id": "proc2",
                "timestamp": test_time - timedelta(minutes=2),
            },
        ]

        # 测试按类型过滤
        latency_alerts = monitor.get_alerts(alert_type="high_latency")
        assert len(latency_alerts) == 2

        # 测试按时间过滤
        recent_alerts = monitor.get_alerts(since=test_time - timedelta(minutes=3))
        assert len(recent_alerts) == 2

        # 测试组合过滤
        recent_latency_alerts = monitor.get_alerts(
            alert_type="high_latency", since=test_time - timedelta(minutes=3)
        )
        assert len(recent_latency_alerts) == 2


class TestRealtimeStreamIntegration:
    """实时数据流处理集成测试"""

    @pytest.fixture
    def stream_system(self):
        """创建完整的流处理系统"""
        # 创建组件
        processor1 = MockStreamProcessor("data_processor")
        processor2 = MockStreamProcessor("analytics_processor")
        processor3 = MockStreamProcessor("alert_processor")

        window_manager = MockWindowManager()
        router = MockStreamRouter()
        monitor = MockStreamMonitor()

        # 配置窗口管理器
        window_manager.create_window_config("realtime_5s", WindowType.TUMBLING, 5)
        window_manager.create_window_config("sliding_10s_2s", WindowType.SLIDING, 10, 2)
        window_manager.add_aggregation_function("count", lambda events: len(events))
        window_manager.add_aggregation_function(
            "avg_value",
            lambda events: statistics.mean(e.data.get("value", 0) for e in events) if events else 0,
        )

        # 配置路由器
        router.add_destination("data_proc", processor1)
        router.add_destination("analytics_proc", processor2)
        router.add_destination("alert_proc", processor3)

        router.add_route("sensor_data", "data_proc")
        router.add_route("user_action", "analytics_proc")
        router.add_route("system_alert", "alert_proc")

        # 配置监控器
        monitor.register_processor("data_proc", processor1)
        monitor.register_processor("analytics_proc", processor2)
        monitor.register_processor("alert_proc", processor3)

        return {
            "processors": [processor1, processor2, processor3],
            "window_manager": window_manager,
            "router": router,
            "monitor": monitor,
        }

    @pytest.mark.asyncio
    async def test_end_to_end_stream_processing(self, stream_system):
        """测试端到端流处理"""
        processors = stream_system["processors"]
        router = stream_system["router"]
        window_manager = stream_system["window_manager"]

        # 启动所有处理器
        for processor in processors:
            await processor.start()

        # 创建测试事件流
        events = [
            StreamEvent(
                f"sensor_{i}",
                datetime.now(),
                "sensor_data",
                {"value": i * 10, "sensor_id": "temp_01"},
            )
            for i in range(20)
        ]

        # 发送事件到路由器
        routing_results = []
        for event in events:
            result = await router.route_event(event)
            routing_results.append(result)

        # 等待处理完成
        await asyncio.sleep(0.5)

        # 验证路由结果
        successful_routes = sum(1 for result in routing_results if any(result.values()))
        assert successful_routes == len(events)

        # 处理窗口事件
        completed_windows = []
        for event in events:
            windows = window_manager.process_event(event, "realtime_5s")
            completed_windows.extend(windows)

        # 验证窗口处理
        active_windows = window_manager.get_active_windows()
        assert len(active_windows) >= 1

        # 停止处理器
        for processor in processors:
            await processor.stop()

    @pytest.mark.asyncio
    async def test_high_throughput_processing(self, stream_system):
        """测试高吞吐量处理"""
        processors = stream_system["processors"]
        monitor = stream_system["monitor"]

        # 启动处理器
        for processor in processors:
            await processor.start()

        # 生成大量事件
        event_count = 1000
        events = [
            StreamEvent(
                f"high_throughput_{i}",
                datetime.now(),
                "sensor_data",
                {"value": i, "batch_id": i // 100},
            )
            for i in range(event_count)
        ]

        # 并发发送事件
        start_time = time.time()

        async def send_batch(processor, batch):
            for event in batch:
                await processor.send_event(event)

        # 分批并发发送
        batch_size = 100
        tasks = []
        for i in range(0, event_count, batch_size):
            batch = events[i : i + batch_size]
            # 轮询发送到不同处理器
            processor = processors[i // batch_size % len(processors)]
            tasks.append(send_batch(processor, batch))

        await asyncio.gather(*tasks)

        end_time = time.time()
        processing_time = end_time - start_time

        # 等待处理完成
        await asyncio.sleep(1.0)

        # 等待处理器更新指标（处理器每秒更新一次指标）
        await asyncio.sleep(1.5)

        # 收集性能指标
        metrics = monitor.collect_metrics()

        # 验证性能
        throughput = event_count / processing_time
        assert throughput > 100  # 至少100 events/second

        # 验证所有处理器都处理了事件
        total_processed = metrics["global"]["total_events_processed"]
        assert total_processed > 0

        # 停止处理器
        for processor in processors:
            await processor.stop()

    @pytest.mark.asyncio
    async def test_backpressure_handling(self, stream_system):
        """测试背压处理"""
        processors = stream_system["processors"]

        # 配置小缓冲区以快速触发背压
        for processor in processors:
            processor.input_buffer = MockStreamBuffer(
                max_size=10, backpressure_strategy=BackpressureStrategy.DROP_OLDEST
            )

        # 启动处理器但不处理事件（暂停状态）
        for processor in processors:
            await processor.start()
            await processor.pause()

        # 发送大量事件以触发背压
        events = [
            StreamEvent(f"backpressure_{i}", datetime.now(), "test", {"value": i})
            for i in range(50)
        ]

        # 发送事件到第一个处理器
        processor = processors[0]
        for event in events:
            await processor.send_event(event)

        # 验证背压效果
        buffer_stats = processor.input_buffer.get_stats()
        assert buffer_stats["total_received"] == 50
        assert buffer_stats["total_dropped"] > 0  # 应该有事件被丢弃
        assert buffer_stats["size"] <= 10  # 缓冲区大小

        # 恢复处理器并验证剩余事件被处理
        await processor.resume()
        await asyncio.sleep(0.5)

        # 停止处理器
        await processor.stop()

    @pytest.mark.asyncio
    async def test_window_based_analytics(self, stream_system):
        """测试基于窗口的分析"""
        window_manager = stream_system["window_manager"]

        # 创建时间序列事件
        base_time = datetime.now()
        events = []

        # 生成3个时间窗口的数据
        for window in range(3):
            for i in range(5):
                timestamp = base_time + timedelta(seconds=window * 6 + i)
                event = StreamEvent(
                    f"analytics_{window}_{i}",
                    timestamp,
                    "analytics_data",
                    {"value": (window + 1) * 10 + i, "category": f"cat_{window}"},
                )
                events.append(event)

        # 处理事件并收集完成的窗口
        completed_windows = []
        for event in events:
            windows = window_manager.process_event(event, "realtime_5s")
            completed_windows.extend(windows)

        # 强制关闭活跃窗口以进行测试
        active_windows = window_manager.get_active_windows()
        for window in active_windows:
            window.is_closed = True
            window_manager._aggregate_window(window)
            completed_windows.append(window)

        # 验证窗口分析结果
        assert len(completed_windows) >= 1

        for window in completed_windows:
            if window.events:
                assert "count" in window.aggregated_data
                assert "avg_value" in window.aggregated_data
                assert window.aggregated_data["count"] == len(window.events)

    @pytest.mark.asyncio
    async def test_error_handling_and_recovery(self, stream_system):
        """测试错误处理和恢复"""
        processors = stream_system["processors"]
        monitor = stream_system["monitor"]

        # 添加会产生错误的处理函数
        def error_prone_function(event: StreamEvent) -> StreamEvent:
            if event.data.get("value", 0) % 5 == 0:
                raise ValueError("Simulated processing error")
            return event

        processor = processors[0]
        processor.add_processing_function(error_prone_function)

        # 启动处理器
        await processor.start()

        # 发送包含会触发错误的事件
        events = [
            StreamEvent(f"error_test_{i}", datetime.now(), "test", {"value": i}) for i in range(20)
        ]

        for event in events:
            await processor.send_event(event)

        # 等待处理完成
        await asyncio.sleep(0.5)

        # 验证错误被正确处理
        metrics = processor.get_metrics()
        assert metrics.error_count > 0  # 应该有错误记录

        # 验证处理器仍在运行（错误恢复）
        assert processor.status == StreamStatus.RUNNING

        # 检查监控告警
        monitor.set_threshold("max_error_rate", 0.1)  # 10%错误率阈值
        alerts = monitor.check_alerts()

        # 如果错误率超过阈值，应该有告警
        if metrics.events_processed > 0:
            error_rate = metrics.error_count / metrics.events_processed
            if error_rate > 0.1:
                error_alerts = [a for a in alerts if a["type"] == "high_error_rate"]
                assert len(error_alerts) > 0

        await processor.stop()

    @pytest.mark.asyncio
    async def test_dynamic_scaling(self, stream_system):
        """测试动态扩缩容"""
        processors = stream_system["processors"]
        router = stream_system["router"]
        monitor = stream_system["monitor"]

        # 启动初始处理器
        initial_processor = processors[0]
        await initial_processor.start()

        # 发送中等负载
        events = [
            StreamEvent(f"scaling_{i}", datetime.now(), "sensor_data", {"value": i})
            for i in range(100)
        ]

        for event in events:
            await router.route_event(event)

        await asyncio.sleep(0.5)

        # 收集初始指标
        initial_metrics = monitor.collect_metrics()
        initial_throughput = initial_metrics["data_proc"]["events_per_second"]

        # 模拟高负载，启动额外处理器
        additional_processor = processors[1]
        router.add_route("sensor_data", "analytics_proc")  # 添加到第二个处理器
        await additional_processor.start()

        # 发送高负载
        high_load_events = [
            StreamEvent(f"high_load_{i}", datetime.now(), "sensor_data", {"value": i})
            for i in range(500)
        ]

        for event in high_load_events:
            await router.route_event(event)

        await asyncio.sleep(1.0)

        # 收集扩容后指标
        scaled_metrics = monitor.collect_metrics()

        # 验证扩容效果
        assert scaled_metrics["global"]["active_processors"] == 2
        total_throughput = (
            scaled_metrics["data_proc"]["events_per_second"]
            + scaled_metrics["analytics_proc"]["events_per_second"]
        )

        # 总吞吐量应该有所提升
        assert total_throughput >= initial_throughput

        # 停止处理器
        await initial_processor.stop()
        await additional_processor.stop()

    def test_stream_system_configuration(self, stream_system):
        """测试流系统配置"""
        processors = stream_system["processors"]
        window_manager = stream_system["window_manager"]
        router = stream_system["router"]
        monitor = stream_system["monitor"]

        # 验证处理器配置
        assert len(processors) == 3
        for processor in processors:
            assert processor.status == StreamStatus.CREATED
            assert isinstance(processor.input_buffer, MockStreamBuffer)
            assert isinstance(processor.output_buffer, MockStreamBuffer)

        # 验证窗口管理器配置
        assert "realtime_5s" in window_manager.window_configs
        assert "sliding_10s_2s" in window_manager.window_configs
        assert "count" in window_manager.aggregation_functions
        assert "avg_value" in window_manager.aggregation_functions

        # 验证路由器配置
        route_stats = router.get_route_stats()
        assert route_stats["total_routes"] >= 3
        assert "sensor_data" in route_stats["event_types"]
        assert "user_action" in route_stats["event_types"]
        assert "system_alert" in route_stats["event_types"]

        # 验证监控器配置
        assert len(monitor.processors) == 3
        assert "data_proc" in monitor.processors
        assert "analytics_proc" in monitor.processors
        assert "alert_proc" in monitor.processors


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v", "--tb=short"])
