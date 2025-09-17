#!/usr/bin/env python3
"""
依赖注入容器集成测试

测试core/di依赖注入系统的完整功能：
1. 服务注册和解析机制
2. 生命周期管理（单例、瞬态）
3. 循环依赖检测和处理
4. 服务定位器模式验证
5. 运行时依赖解析性能
"""

import threading
import time
from abc import ABC, abstractmethod
from typing import Any

import pytest

from core.di.container import Container, LifecycleType
from core.di.service_locator import ServiceLocator
from core.exceptions import CircularDependencyException, ServiceNotFoundException


# 测试用的接口和实现类
class IDataSource(ABC):
    """数据源接口"""

    @abstractmethod
    def get_data(self) -> dict[str, Any]:
        pass


class IDataProcessor(ABC):
    """数据处理器接口"""

    @abstractmethod
    def process(self, data: dict[str, Any]) -> dict[str, Any]:
        pass


class ILogger(ABC):
    """日志接口"""

    @abstractmethod
    def log(self, message: str) -> None:
        pass


class MockDataSource(IDataSource):
    """模拟数据源"""

    def __init__(self, logger: ILogger | None = None):
        self.logger = logger
        self.call_count = 0

    def get_data(self) -> dict[str, Any]:
        self.call_count += 1
        if self.logger:
            self.logger.log(f"获取数据，调用次数: {self.call_count}")
        return {"data": f"mock_data_{self.call_count}", "timestamp": time.time()}


class MockDataProcessor(IDataProcessor):
    """模拟数据处理器"""

    def __init__(self, data_source: IDataSource, logger: ILogger | None = None):
        self.data_source = data_source
        self.logger = logger
        self.process_count = 0

    def process(self, data: dict[str, Any]) -> dict[str, Any]:
        self.process_count += 1
        if self.logger:
            self.logger.log(f"处理数据，处理次数: {self.process_count}")

        source_data = self.data_source.get_data()
        return {
            "processed": True,
            "original": data,
            "source_data": source_data,
            "process_count": self.process_count,
        }


class MockLogger(ILogger):
    """模拟日志器"""

    def __init__(self):
        self.logs: list[str] = []
        self.log_count = 0

    def log(self, message: str) -> None:
        self.log_count += 1
        log_entry = f"[{self.log_count}] {message}"
        self.logs.append(log_entry)


class CircularDependencyA:
    """循环依赖测试类A"""

    def __init__(self, b_service):
        self.b_service = b_service


class CircularDependencyB:
    """循环依赖测试类B"""

    def __init__(self, a_service):
        self.a_service = a_service


class TestContainerBasicFunctionality:
    """容器基本功能测试"""

    def setup_method(self):
        """测试前设置"""
        self.container = Container()

    def test_service_registration_and_resolution(self):
        """测试服务注册和解析"""
        # 注册服务
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.SINGLETON
        )

        # 解析服务
        logger1 = self.container.resolve(ILogger)
        logger2 = self.container.resolve(ILogger)

        # 验证服务类型
        assert isinstance(logger1, MockLogger), "解析的服务应该是MockLogger实例"
        assert isinstance(logger2, MockLogger), "解析的服务应该是MockLogger实例"

        # 验证单例行为
        assert logger1 is logger2, "单例服务应该返回同一个实例"

    def test_transient_lifecycle(self):
        """测试瞬态生命周期"""
        # 注册瞬态服务
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.TRANSIENT
        )

        # 解析多次
        logger1 = self.container.resolve(ILogger)
        logger2 = self.container.resolve(ILogger)

        # 验证不同实例
        assert isinstance(logger1, MockLogger), "解析的服务应该是MockLogger实例"
        assert isinstance(logger2, MockLogger), "解析的服务应该是MockLogger实例"
        assert logger1 is not logger2, "瞬态服务应该返回不同实例"

    def test_dependency_injection(self):
        """测试依赖注入"""
        # 注册依赖服务
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.SINGLETON
        )

        # 注册需要依赖的服务
        self.container.register(
            interface=IDataSource,
            implementation=MockDataSource,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"logger": ILogger},
        )

        # 解析服务
        data_source = self.container.resolve(IDataSource)

        # 验证依赖注入
        assert isinstance(data_source, MockDataSource), "应该是MockDataSource实例"
        assert isinstance(data_source.logger, MockLogger), "依赖应该被正确注入"

        # 验证依赖功能
        data = data_source.get_data()
        assert len(data_source.logger.logs) > 0, "依赖的日志器应该被调用"

    def test_complex_dependency_chain(self):
        """测试复杂依赖链"""
        # 注册依赖链：Logger -> DataSource -> DataProcessor
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.SINGLETON
        )

        self.container.register(
            interface=IDataSource,
            implementation=MockDataSource,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"logger": ILogger},
        )

        self.container.register(
            interface=IDataProcessor,
            implementation=MockDataProcessor,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"data_source": IDataSource, "logger": ILogger},
        )

        # 解析顶层服务
        processor = self.container.resolve(IDataProcessor)

        # 验证依赖链
        assert isinstance(processor, MockDataProcessor), "应该是MockDataProcessor实例"
        assert isinstance(processor.data_source, MockDataSource), "数据源依赖应该被注入"
        assert isinstance(processor.logger, MockLogger), "日志器依赖应该被注入"

        # 验证依赖共享（单例）
        data_source = self.container.resolve(IDataSource)
        logger = self.container.resolve(ILogger)

        assert processor.data_source is data_source, "应该共享同一个数据源实例"
        assert processor.logger is logger, "应该共享同一个日志器实例"
        assert data_source.logger is logger, "数据源的日志器应该是同一个实例"

    def test_service_not_found_exception(self):
        """测试服务未找到异常"""
        with pytest.raises(ServiceNotFoundException):
            self.container.resolve(IDataSource)

    def test_service_override(self):
        """测试服务覆盖"""
        # 首次注册
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.SINGLETON
        )

        logger1 = self.container.resolve(ILogger)

        # 覆盖注册
        class AnotherLogger(ILogger):
            def log(self, message: str) -> None:
                pass

        self.container.register(
            interface=ILogger, implementation=AnotherLogger, lifecycle=LifecycleType.SINGLETON
        )

        logger2 = self.container.resolve(ILogger)

        # 验证覆盖生效
        assert type(logger1) != type(logger2), "服务应该被覆盖"
        assert isinstance(logger2, AnotherLogger), "应该是新注册的服务类型"


class TestCircularDependencyDetection:
    """循环依赖检测测试"""

    def setup_method(self):
        """测试前设置"""
        self.container = Container()

    def test_direct_circular_dependency_detection(self):
        """测试直接循环依赖检测"""
        # 注册循环依赖的服务
        self.container.register(
            interface="ServiceA",
            implementation=CircularDependencyA,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"b_service": "ServiceB"},
        )

        self.container.register(
            interface="ServiceB",
            implementation=CircularDependencyB,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"a_service": "ServiceA"},
        )

        # 尝试解析应该抛出循环依赖异常
        with pytest.raises(CircularDependencyException) as exc_info:
            self.container.resolve("ServiceA")

        # 验证异常信息
        assert "ServiceA" in str(exc_info.value)
        assert "ServiceB" in str(exc_info.value)

    def test_indirect_circular_dependency_detection(self):
        """测试间接循环依赖检测"""

        # 创建间接循环依赖：A -> B -> C -> A
        class ServiceA:
            def __init__(self, b_service):
                self.b_service = b_service

        class ServiceB:
            def __init__(self, c_service):
                self.c_service = c_service

        class ServiceC:
            def __init__(self, a_service):
                self.a_service = a_service

        # 注册服务
        self.container.register(
            interface="ServiceA",
            implementation=ServiceA,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"b_service": "ServiceB"},
        )

        self.container.register(
            interface="ServiceB",
            implementation=ServiceB,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"c_service": "ServiceC"},
        )

        self.container.register(
            interface="ServiceC",
            implementation=ServiceC,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"a_service": "ServiceA"},
        )

        # 尝试解析应该抛出循环依赖异常
        with pytest.raises(CircularDependencyException) as exc_info:
            self.container.resolve("ServiceA")

        # 验证异常包含循环路径信息
        error_message = str(exc_info.value)
        assert "ServiceA" in error_message
        assert "ServiceB" in error_message
        assert "ServiceC" in error_message

    def test_self_dependency_detection(self):
        """测试自依赖检测"""

        class SelfDependentService:
            def __init__(self, self_service):
                self.self_service = self_service

        # 注册自依赖服务
        self.container.register(
            interface="SelfService",
            implementation=SelfDependentService,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"self_service": "SelfService"},
        )

        # 尝试解析应该抛出循环依赖异常
        with pytest.raises(CircularDependencyException) as exc_info:
            self.container.resolve("SelfService")

        assert "SelfService" in str(exc_info.value)


class TestServiceLocatorIntegration:
    """服务定位器集成测试"""

    def setup_method(self):
        """测试前设置"""
        self.container = Container()
        self.service_locator = ServiceLocator(self.container)

    def test_service_locator_basic_functionality(self):
        """测试服务定位器基本功能"""
        # 注册服务
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.SINGLETON
        )

        # 通过服务定位器获取服务
        logger = self.service_locator.get_service(ILogger)

        # 验证服务
        assert isinstance(logger, MockLogger), "应该返回正确的服务实例"

        # 验证单例行为
        logger2 = self.service_locator.get_service(ILogger)
        assert logger is logger2, "应该返回同一个单例实例"

    def test_service_locator_with_dependencies(self):
        """测试服务定位器处理依赖"""
        # 注册依赖服务
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.SINGLETON
        )

        self.container.register(
            interface=IDataSource,
            implementation=MockDataSource,
            lifecycle=LifecycleType.SINGLETON,
            dependencies={"logger": ILogger},
        )

        # 通过服务定位器获取服务
        data_source = self.service_locator.get_service(IDataSource)

        # 验证依赖注入
        assert isinstance(data_source, MockDataSource), "应该返回正确的服务实例"
        assert isinstance(data_source.logger, MockLogger), "依赖应该被正确注入"

    def test_service_locator_caching(self):
        """测试服务定位器缓存机制"""
        # 注册瞬态服务
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.TRANSIENT
        )

        # 多次获取服务
        logger1 = self.service_locator.get_service(ILogger)
        logger2 = self.service_locator.get_service(ILogger)

        # 瞬态服务应该返回不同实例
        assert logger1 is not logger2, "瞬态服务应该返回不同实例"

        # 注册单例服务
        self.container.register(
            interface=IDataSource, implementation=MockDataSource, lifecycle=LifecycleType.SINGLETON
        )

        # 多次获取单例服务
        source1 = self.service_locator.get_service(IDataSource)
        source2 = self.service_locator.get_service(IDataSource)

        # 单例服务应该返回同一实例
        assert source1 is source2, "单例服务应该返回同一实例"


class TestConcurrencyAndPerformance:
    """并发和性能测试"""

    def setup_method(self):
        """测试前设置"""
        self.container = Container()

        # 注册测试服务
        self.container.register(
            interface=ILogger, implementation=MockLogger, lifecycle=LifecycleType.SINGLETON
        )

        self.container.register(
            interface=IDataSource,
            implementation=MockDataSource,
            lifecycle=LifecycleType.TRANSIENT,
            dependencies={"logger": ILogger},
        )

    def test_concurrent_service_resolution(self):
        """测试并发服务解析"""
        results = []
        errors = []

        def resolve_service(thread_id: int):
            """工作线程函数"""
            try:
                for i in range(10):
                    # 解析单例服务
                    logger = self.container.resolve(ILogger)

                    # 解析瞬态服务
                    data_source = self.container.resolve(IDataSource)

                    results.append((thread_id, i, id(logger), id(data_source)))
                    time.sleep(0.001)  # 短暂延迟
            except Exception as e:
                errors.append((thread_id, str(e)))

        # 启动多个线程
        threads = []
        for thread_id in range(5):
            thread = threading.Thread(target=resolve_service, args=(thread_id,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证没有错误
        assert len(errors) == 0, f"并发解析出现错误: {errors}"

        # 验证结果数量
        assert len(results) == 50, f"应该有50个结果，实际有{len(results)}个"

        # 验证单例行为（所有logger实例ID应该相同）
        logger_ids = set(result[2] for result in results)
        assert len(logger_ids) == 1, "单例服务在并发环境下应该返回同一实例"

        # 验证瞬态行为（data_source实例ID应该不同）
        data_source_ids = set(result[3] for result in results)
        assert len(data_source_ids) == 50, "瞬态服务应该返回不同实例"

    def test_performance_benchmark(self):
        """测试性能基准"""
        # 预热
        for _ in range(100):
            self.container.resolve(ILogger)
            self.container.resolve(IDataSource)

        # 性能测试
        start_time = time.time()

        for _ in range(1000):
            logger = self.container.resolve(ILogger)
            data_source = self.container.resolve(IDataSource)

        end_time = time.time()
        duration = end_time - start_time

        # 验证性能（1000次解析应该在合理时间内完成）
        assert duration < 1.0, f"1000次服务解析耗时过长: {duration:.3f}秒"

        # 计算每秒解析次数
        resolutions_per_second = 2000 / duration  # 每次循环解析2个服务
        assert resolutions_per_second > 2000, f"解析性能过低: {resolutions_per_second:.0f} 次/秒"

    def test_memory_usage_stability(self):
        """测试内存使用稳定性"""
        import gc

        # 强制垃圾回收
        gc.collect()
        initial_objects = len(gc.get_objects())

        # 大量创建和销毁服务实例
        for _ in range(1000):
            data_source = self.container.resolve(IDataSource)
            # 使用服务
            data_source.get_data()
            # 删除引用
            del data_source

        # 强制垃圾回收
        gc.collect()
        final_objects = len(gc.get_objects())

        # 验证内存泄漏（对象数量增长应该在合理范围内）
        object_growth = final_objects - initial_objects
        assert object_growth < 100, f"可能存在内存泄漏，对象数量增长: {object_growth}"


class TestContainerConfiguration:
    """容器配置测试"""

    def setup_method(self):
        """测试前设置"""
        self.container = Container()

    def test_factory_method_registration(self):
        """测试工厂方法注册"""

        def logger_factory() -> ILogger:
            logger = MockLogger()
            logger.log("通过工厂方法创建")
            return logger

        # 注册工厂方法
        self.container.register_factory(
            interface=ILogger, factory=logger_factory, lifecycle=LifecycleType.SINGLETON
        )

        # 解析服务
        logger = self.container.resolve(ILogger)

        # 验证工厂方法被调用
        assert isinstance(logger, MockLogger), "应该返回MockLogger实例"
        assert len(logger.logs) > 0, "工厂方法应该被调用"
        assert "通过工厂方法创建" in logger.logs[0], "应该包含工厂方法的日志"

    def test_instance_registration(self):
        """测试实例注册"""
        # 创建预配置的实例
        logger_instance = MockLogger()
        logger_instance.log("预配置实例")

        # 注册实例
        self.container.register_instance(interface=ILogger, instance=logger_instance)

        # 解析服务
        logger = self.container.resolve(ILogger)

        # 验证返回预配置实例
        assert logger is logger_instance, "应该返回注册的实例"
        assert "预配置实例" in logger.logs[0], "应该保持预配置状态"

    def test_conditional_registration(self):
        """测试条件注册"""
        # 注册默认实现
        self.container.register(
            interface=ILogger,
            implementation=MockLogger,
            lifecycle=LifecycleType.SINGLETON,
            condition=lambda: True,  # 总是满足条件
        )

        # 注册条件实现
        class DebugLogger(ILogger):
            def log(self, message: str) -> None:
                print(f"DEBUG: {message}")

        debug_mode = False

        self.container.register(
            interface=ILogger,
            implementation=DebugLogger,
            lifecycle=LifecycleType.SINGLETON,
            condition=lambda: debug_mode,  # 条件不满足
        )

        # 解析服务（应该返回默认实现）
        logger = self.container.resolve(ILogger)
        assert isinstance(logger, MockLogger), "应该返回默认实现"

        # 改变条件
        debug_mode = True

        # 重新注册条件实现
        self.container.register(
            interface=ILogger,
            implementation=DebugLogger,
            lifecycle=LifecycleType.SINGLETON,
            condition=lambda: debug_mode,  # 条件满足
        )

        # 解析服务（应该返回条件实现）
        logger2 = self.container.resolve(ILogger)
        assert isinstance(logger2, DebugLogger), "应该返回条件实现"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
