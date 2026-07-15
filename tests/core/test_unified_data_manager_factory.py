"""Unified data manager factory tests.
Test UnifiedDataManagerFactory factory pattern implementation, including:
- SingletonFactory base class inheritance
- Multi-instance management
- Thread safety
- Configuration management
"""

import threading
import unittest
from unittest.mock import MagicMock, patch

from zinfra.persistence.unified_data_manager_factory import (
    UnifiedDataManagerFactory,
    clear_configured_unified_data_manager_factory_for_tests,
    configure_unified_data_manager_factory,
    reset_unified_data_manager_factory,
    resolve_unified_data_manager_factory,
)


class TestUnifiedDataManagerFactory(unittest.TestCase):
    """Test UnifiedDataManagerFactory class"""

    def setUp(self):
        """Reset factory state before test"""
        reset_unified_data_manager_factory()
        self.factory = UnifiedDataManagerFactory()
        configure_unified_data_manager_factory(lambda: self.factory)

    def tearDown(self):
        """Reset factory state after test"""
        reset_unified_data_manager_factory()
        clear_configured_unified_data_manager_factory_for_tests()

    @patch('zinfra.persistence.unified_data_manager.UnifiedDataManager')
    def test_singleton_factory_pattern(self, mock_manager_class):
        """Test singleton factory pattern"""
        mock_instance = MagicMock()
        mock_manager_class.return_value = mock_instance

        # Test singleton instance acquisition - get business instance directly from factory class
        instance1 = UnifiedDataManagerFactory.get_instance()
        instance2 = UnifiedDataManagerFactory.get_instance()

        # Verify singleton behavior
        self.assertIs(instance1, instance2)

    @patch('zinfra.persistence.unified_data_manager.UnifiedDataManager')
    def test_multi_instance_management(self, mock_class):
        """Test multi-instance management"""
        # Return different Mock instances for each call
        mock_instance1 = MagicMock()
        mock_instance2 = MagicMock()
        mock_class.side_effect = [mock_instance1, mock_instance2]

        # Clear all existing instances first
        UnifiedDataManagerFactory.clear_instances()

        # Create different named instances
        instance1 = UnifiedDataManagerFactory.get_instance(instance_key="test1")
        instance2 = UnifiedDataManagerFactory.get_instance(instance_key="test2")

        # Verify different instances are returned
        self.assertIsNot(instance1, instance2)
        self.assertEqual(instance1, mock_instance1)
        self.assertEqual(instance2, mock_instance2)

        # Verify same key returns same instance
        instance1_again = UnifiedDataManagerFactory.get_instance(instance_key="test1")
        self.assertIs(instance1_again, instance1)

    @patch('zinfra.persistence.unified_data_manager.UnifiedDataManager')
    def test_force_new_instance(self, mock_class):
        """Test force new instance creation"""
        # Return different Mock instances for each call
        mock_instance1 = MagicMock()
        mock_instance2 = MagicMock()
        mock_class.side_effect = [mock_instance1, mock_instance2]

        # Clear all existing instances first
        UnifiedDataManagerFactory.clear_instances()

        # Create first instance
        instance1 = UnifiedDataManagerFactory.get_instance()

        # Force create new instance
        instance2 = UnifiedDataManagerFactory.get_instance(force_new=True)

        # Verify different instances are returned
        self.assertIsNot(instance1, instance2)
        self.assertEqual(instance1, mock_instance1)
        self.assertEqual(instance2, mock_instance2)

    def test_thread_safety(self):
        """Test thread safety"""
        instances = []

        def create_instance():
            factory = UnifiedDataManagerFactory()
            instance = factory.get_instance()
            instances.append(instance)

        with patch('zinfra.persistence.unified_data_manager.UnifiedDataManager') as mock_class:
            mock_instance = MagicMock()
            mock_class.return_value = mock_instance

            # Create multiple threads to get instances simultaneously.
            threads = []
            for _ in range(10):
                thread = threading.Thread(target=create_instance)
                threads.append(thread)
                thread.start()

            # Wait for all threads to complete
            for thread in threads:
                thread.join()

        # Verify all instances are the same (in singleton mode)
        if instances:
            first_instance = instances[0]
            for instance in instances[1:]:
                self.assertIs(instance, first_instance)

    @patch('zinfra.persistence.unified_data_manager.UnifiedDataManager')
    def test_config_management(self, mock_class):
        """Test configuration management"""
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance

        # Clear all existing instances first to ensure new instance creation
        UnifiedDataManagerFactory.clear_instances()

        # Create instance with configuration
        config = {"test_key": "test_value"}
        instance = UnifiedDataManagerFactory.get_instance(config=config)

        # Verify UnifiedDataManager is called correctly
        mock_class.assert_called_once()
        call_args = mock_class.call_args
        self.assertIn('config', call_args.kwargs)
        self.assertEqual(call_args.kwargs['config']['test_key'], 'test_value')

        # Verify Mock instance is returned
        self.assertEqual(instance, mock_instance)

    def test_clear_instances(self):
        """Test clear instances"""
        with patch('zinfra.persistence.unified_data_manager.UnifiedDataManager') as mock_class:
            mock_instance = MagicMock()
            mock_class.return_value = mock_instance

            # Clear all existing instances first
            UnifiedDataManagerFactory.clear_instances()

            # Create some instances
            UnifiedDataManagerFactory.get_instance(instance_key="test1")
            UnifiedDataManagerFactory.get_instance(instance_key="test2")
            UnifiedDataManagerFactory.get_instance()  # Singleton instance

            # Verify instances exist
            self.assertEqual(UnifiedDataManagerFactory.get_instance_count(), 3)

            # Clear all instances
            UnifiedDataManagerFactory.clear_instances()

            # Verify instances are cleared
            self.assertEqual(UnifiedDataManagerFactory.get_instance_count(), 0)
            self.assertEqual(len(UnifiedDataManagerFactory.get_instance_keys()), 0)

    def test_get_instance_keys(self):
        """Test get instance keys"""
        with patch('zinfra.persistence.unified_data_manager.UnifiedDataManager') as mock_class:
            mock_instance = MagicMock()
            mock_class.return_value = mock_instance

            # Clear all existing instances first
            UnifiedDataManagerFactory.clear_instances()

            # Create named instances
            UnifiedDataManagerFactory.get_instance(instance_key="test1")
            UnifiedDataManagerFactory.get_instance(instance_key="test2")

            # Verify keys
            keys = UnifiedDataManagerFactory.get_instance_keys()
            self.assertIn("test1", keys)
            self.assertIn("test2", keys)
            self.assertEqual(len(keys), 2)


class TestGlobalFactoryFunctions(unittest.TestCase):
    """Test global factory functions"""

    def setUp(self):
        """Reset factory state before test"""
        reset_unified_data_manager_factory()

    def tearDown(self):
        """Reset factory state after test"""
        reset_unified_data_manager_factory()

    def test_get_unified_data_manager_factory_singleton(self):
        """Test singleton behavior of global factory function"""
        factory1 = resolve_unified_data_manager_factory()
        factory2 = resolve_unified_data_manager_factory()

        # Verify same instance is returned
        self.assertIs(factory1, factory2)

    def test_reset_unified_data_manager_factory(self):
        """Reset only cached instances; composition root ownership remains stable."""
        # Get factory instance
        factory1 = resolve_unified_data_manager_factory()

        # Reset factory
        reset_unified_data_manager_factory()

        # Get factory instance again
        factory2 = resolve_unified_data_manager_factory()

        # The configured composition root owns the factory lifetime.
        self.assertIs(factory1, factory2)

    def test_thread_safe_global_factory(self):
        """Test thread safety of global factory"""
        factories = []

        def get_factory():
            factory = resolve_unified_data_manager_factory()
            factories.append(factory)

        # Create multiple threads to get factories simultaneously
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=get_factory)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all factories are the same instance
        first_factory = factories[0]
        for factory in factories[1:]:
            self.assertIs(factory, first_factory)


if __name__ == "__main__":
    unittest.main()
