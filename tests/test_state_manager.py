"""测试状态管理器

提供统一的测试状态管理和清理机制，确保测试间的完全隔离。"""

import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Optional, Protocol

import zinfra.persistence.unified_data_manager

logger = logging.getLogger(__name__)


@dataclass
class TestContext:
    """测试上下文"""

    test_name: str
    test_id: str
    start_time: float
    singletons_reset: list[str]
    caches_cleared: list[str]
    containers_isolated: bool = False
    isolation_level: str = "function"

    @property
    def reset_components(self) -> list[str]:
        """重置的组件列表（兼容性属性）"""
        return self.singletons_reset


class SingletonResetter(Protocol):
    """单例重置器协议"""

    def reset_instance(self) -> None: ...


class TestStateManager:
    """测试状态管理器

    负责管理测试环境的状态隔离，包括：
    - 单例实例重置
    - 缓存清理
    - 容器状态隔离
    - 全局变量重置
    """

    _instance: Optional["TestStateManager"] = None
    _lock = threading.Lock()

    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)
        self._singleton_resetters: dict[str, SingletonResetter] = {}
        self._cache_clearers: dict[str, Any] = {}
        self._active_contexts: dict[str, TestContext] = {}

    @classmethod
    def get_instance(cls) -> "TestStateManager":
        """获取单例实例"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def register_singleton_resetter(self, name: str, resetter: SingletonResetter) -> None:
        """注册单例重置器"""
        self._singleton_resetters[name] = resetter
        self.logger.debug(f"注册单例重置器: {name}")

    def register_cache_clearer(self, name: str, clearer: Any) -> None:
        """注册缓存清理器"""
        self._cache_clearers[name] = clearer
        self.logger.debug(f"注册缓存清理器: {name}")

    def reset_all_singletons(self) -> list[str]:
        """重置所有已注册的单例"""
        reset_list = []

        for name, resetter in self._singleton_resetters.items():
            try:
                resetter.reset_instance()
                reset_list.append(name)
                self.logger.debug(f"重置单例: {name}")
            except Exception as e:
                self.logger.warning(f"重置单例 {name} 失败: {e}")

        # 重置已知的全局单例
        self._reset_known_singletons(reset_list)

        return reset_list

    def clear_all_caches(self) -> list[str]:
        """清理所有已注册的缓存"""
        cleared_list = []

        for name, clearer in self._cache_clearers.items():
            try:
                if hasattr(clearer, "clear_cache"):
                    clearer.clear_cache()
                elif hasattr(clearer, "clear"):
                    clearer.clear()
                elif callable(clearer):
                    clearer()

                cleared_list.append(name)
                self.logger.debug(f"清理缓存: {name}")
            except Exception as e:
                self.logger.warning(f"清理缓存 {name} 失败: {e}")

        return cleared_list

    def _reset_known_singletons(self, reset_list: list[str]) -> None:
        """重置已知的系统单例"""
        try:
            # 重置AppConfig全局实例
            from zinfra.app_config import reset_app

            reset_app()
            reset_list.append("AppConfig")
        except Exception as e:
            self.logger.debug(f"重置AppConfig失败: {e}")

        try:
            # 重置Container
            from zinfra.di import reset_container

            reset_container()
            reset_list.append("Container")
        except Exception as e:
            self.logger.debug(f"重置Container失败: {e}")

        try:
            # 重置UnifiedDataManagerFactory
            from zinfra.persistence.unified_data_manager_factory import (
                get_unified_data_manager_factory,
            )

            get_unified_data_manager_factory().clear_instances()
            reset_list.append("UnifiedDataManagerFactory")
        except Exception as e:
            self.logger.debug(f"重置UnifiedDataManagerFactory失败: {e}")

        try:
            # 重置UnifiedDataManager全局实例
            if hasattr(zinfra.persistence.unified_data_manager, "_unified_data_manager"):
                # 重置统一数据管理器实例（已迁移到 zinfra）
                zinfra.persistence.unified_data_manager._unified_data_manager = None
                reset_list.append("UnifiedDataManager")
        except Exception as e:
            self.logger.debug(f"重置UnifiedDataManager失败: {e}")

        try:
            # 重置PathConfig
            from config.path_config import reset_path_config

            reset_path_config()
            reset_list.append("PathConfig")
        except Exception as e:
            self.logger.debug(f"重置PathConfig失败: {e}")

        try:
            # 重置AppBootstrap
            from zservices.bootstrap.app_bootstrap import reset_app as reset_bootstrap

            reset_bootstrap()
            reset_list.append("AppBootstrap")
        except Exception as e:
            self.logger.debug(f"重置AppBootstrap失败: {e}")

        try:
            # 重置ServiceLocator
            from zinfra.service_locator import ServiceLocator

            ServiceLocator.clear()
            reset_list.append("ServiceLocator")
        except Exception as e:
            self.logger.debug(f"重置ServiceLocator失败: {e}")

        try:
            # 重置ModelPersistenceFactory缓存
            from zinfra.persistence.model_persistence_factory import ModelPersistenceFactory

            ModelPersistenceFactory.clear_cache()
            reset_list.append("ModelPersistenceFactory")
        except Exception as e:
            self.logger.debug(f"重置ModelPersistenceFactory失败: {e}")

        try:
            # 重置缓存管理器
            from zinfra.web_performance.unified_cache_engine import get_unified_cache_engine

            cache_manager = get_unified_cache_engine()
            cache_manager.clear()
            reset_list.append("UnifiedCacheEngine")
        except Exception as e:
            self.logger.debug(f"重置UnifiedCacheEngine失败: {e}")

    @contextmanager
    def isolate_test_environment(self, test_name: str):
        """创建隔离的测试环境上下文"""
        test_id = f"{test_name}_{int(time.time() * 1000)}"
        start_time = time.time()

        self.logger.info(f"开始测试环境隔离: {test_name}")

        # 重置状态
        singletons_reset = self.reset_all_singletons()
        caches_cleared = self.clear_all_caches()

        # 创建测试上下文
        context = TestContext(
            test_name=test_name,
            test_id=test_id,
            start_time=start_time,
            singletons_reset=singletons_reset,
            caches_cleared=caches_cleared,
        )

        self._active_contexts[test_id] = context

        try:
            yield context
        finally:
            # 清理测试环境
            self.cleanup_test_environment(context)
            if test_id in self._active_contexts:
                del self._active_contexts[test_id]

    def cleanup_test_environment(self, context: TestContext) -> None:
        """清理测试环境"""
        duration = time.time() - context.start_time

        # 再次清理状态（确保测试后的清洁）
        self.reset_all_singletons()
        self.clear_all_caches()

        self.logger.info(
            f"测试环境清理完成: {context.test_name}, "
            f"耗时: {duration:.2f}s, "
            f"重置单例: {len(context.singletons_reset)}, "
            f"清理缓存: {len(context.caches_cleared)}"
        )

    def get_active_contexts(self) -> dict[str, TestContext]:
        """获取活跃的测试上下文"""
        return self._active_contexts.copy()

    @classmethod
    def reset_manager(cls) -> None:
        """重置管理器实例（仅用于测试）"""
        with cls._lock:
            cls._instance = None


# 全局实例
def get_test_state_manager() -> TestStateManager:
    """获取测试状态管理器实例"""
    return TestStateManager.get_instance()
