"""Test state manager

Provide unified test state management and cleanup mechanism to ensure complete isolation between tests."""

import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)
TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS = (
    AttributeError,
    ImportError,
    ModuleNotFoundError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


@dataclass
class TestContext:
    """Test context"""

    test_name: str
    test_id: str
    start_time: float
    singletons_reset: list[str]
    caches_cleared: list[str]
    containers_isolated: bool = False
    isolation_level: str = "function"

    @property
    def reset_components(self) -> list[str]:
        """Reset components list (compatibility property)"""
        return self.singletons_reset


class SingletonResetter(Protocol):
    """Singleton resetter protocol"""

    def reset_instance(self) -> None: ...


@runtime_checkable
class _ClearInstancesFactory(Protocol):
    def clear_instances(self) -> None: ...


class TestStateManager:
    """Test state manager

    Responsible for managing test environment state isolation, including:
    - Singleton instance reset
    - Cache clearing
    - Container state isolation
    - Global variable reset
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
        """Get singleton instance"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def register_singleton_resetter(self, name: str, resetter: SingletonResetter) -> None:
        """Register singleton resetter"""
        self._singleton_resetters[name] = resetter
        self.logger.debug("Register singleton resetter: %s", name)

    def register_cache_clearer(self, name: str, clearer: Any) -> None:
        """Register cache clearer"""
        self._cache_clearers[name] = clearer
        self.logger.debug("Register cache clearer: %s", name)

    def reset_all_singletons(self) -> list[str]:
        """Reset all registered singletons"""
        reset_list = []

        for name, resetter in self._singleton_resetters.items():
            try:
                resetter.reset_instance()
                reset_list.append(name)
                self.logger.debug("Reset singleton: %s", name)
            except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.warning("Failed to reset singleton %s: %s", name, e)

        # Reset known global singletons
        self._reset_known_singletons(reset_list)

        return reset_list

    def clear_all_caches(self) -> list[str]:
        """Clear all registered caches"""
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
                self.logger.debug("Clear cache: %s", name)
            except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.warning("Failed to clear cache %s: %s", name, e)

        return cleared_list

    def _reset_known_singletons(self, reset_list: list[str]) -> None:
        """Reset known system singletons"""
        try:
            # Reset AppConfig global instance
            from zinfra.app_config import reset_app

            reset_app()
            reset_list.append("AppConfig")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset AppConfig: %s", e)

        try:
            # Reset lazy unified config cache without loading config files.
            import config.unified_config_v2 as unified_config

            manager = unified_config.config_manager
            manager._config = None
            manager._config_data = None
            manager._main_config_data = None
            manager._main_config_path = None
            manager._dirty_non_persistable_paths = set()
            reset_list.append("UnifiedConfigV2")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset UnifiedConfigV2: %s", e)

        try:
            # Stop web performance background schedulers before resetting DI.
            from zinfra.web_performance.optimization_engine.optimization_scheduler import (
                shutdown_all_optimization_schedulers_for_tests,
            )
            from zinfra.web_performance.smart_refresh_engine.refresh_scheduler import (
                shutdown_all_refresh_schedulers_for_tests,
            )

            shutdown_all_refresh_schedulers_for_tests()
            shutdown_all_optimization_schedulers_for_tests()
            reset_list.append("WebPerformanceSchedulers")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset WebPerformanceSchedulers: %s", e)

        try:
            # Reset Container
            from zinfra.di.bootstrap import reset_container

            reset_container()
            reset_list.append("Container")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset Container: %s", e)

        try:
            # Reset UnifiedDataManagerFactory
            from zinfra.persistence.unified_data_manager_factory import (
                get_unified_data_manager_factory,
                reset_unified_data_manager_factory,
            )

            reset_unified_data_manager_factory()
            factory = get_unified_data_manager_factory()
            if isinstance(factory, _ClearInstancesFactory):
                factory.clear_instances()
            reset_list.append("UnifiedDataManagerFactory")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset UnifiedDataManagerFactory: %s", e)

        try:
            # Reset PathConfig
            from config.path_manager import reset_path_manager

            reset_path_manager()
            reset_list.append("PathConfig")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset PathConfig: %s", e)

        # ServiceLocator 已退役；容器重置由 reset_container 负责。

        try:
            # Reset ModelPersistenceFactory cache
            from zinfra.persistence.model_persistence_factory import ModelPersistenceFactory

            ModelPersistenceFactory.clear_cache()
            reset_list.append("ModelPersistenceFactory")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset ModelPersistenceFactory: %s", e)

        try:
            # Reset cache manager
            from zinfra.web_performance.unified_cache_engine import get_unified_cache_engine

            cache_manager = get_unified_cache_engine()
            cache_manager.clear()
            reset_list.append("UnifiedCacheEngine")
        except TEST_STATE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.debug("Failed to reset UnifiedCacheEngine: %s", e)

    @contextmanager
    def isolate_test_environment(self, test_name: str):
        """Create isolated test environment context"""
        test_id = f"{test_name}_{int(time.time() * 1000)}"
        start_time = time.time()

        self.logger.info("Start test environment isolation: %s", test_name)

        # Reset state
        singletons_reset = self.reset_all_singletons()
        caches_cleared = self.clear_all_caches()

        # Create test context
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
            # Clean up test environment
            self.cleanup_test_environment(context)
            if test_id in self._active_contexts:
                del self._active_contexts[test_id]

    def cleanup_test_environment(self, context: TestContext) -> None:
        """Clean up test environment"""
        duration = time.time() - context.start_time

        # Clean up state again (ensure cleanliness after test)
        self.reset_all_singletons()
        self.clear_all_caches()

        self.logger.info(
            "Test environment cleanup completed: %s, Duration: %.2fs, "
            "Reset singletons: %d, Clear caches: %d",
            context.test_name,
            duration,
            len(context.singletons_reset),
            len(context.caches_cleared),
        )

    def get_active_contexts(self) -> dict[str, TestContext]:
        """Get active test contexts"""
        return self._active_contexts.copy()

    @classmethod
    def reset_manager(cls) -> None:
        """Reset manager instance (for testing only)"""
        with cls._lock:
            cls._instance = None


# Global instance
def get_test_state_manager() -> TestStateManager:
    """Get test state manager instance"""
    return TestStateManager.get_instance()
