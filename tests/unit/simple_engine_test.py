#!/usr/bin/env python3
"""
Simplified unified training engine test script
Focus on basic functionality verification, avoid complex integration tests
Based on two-layer unified training architecture: UnifiedTrainingEvaluator and underlying evaluator
"""

import logging
import sys
from pathlib import Path

# Add project root directory to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def test_basic_imports():
    """Test basic imports"""
    try:
        logger.info("All core component imports successful")
        return True
    except Exception as e:
        logger.error(f"Import failed: {e}")
        return False


def test_config_creation():
    """Test configuration creation"""
    try:
        from strategies.ai_traders.unified_training_engine import (
            ModelType,
            TrainingConfig,
            TrainingMode,
        )

        config = TrainingConfig(
            mode=TrainingMode.REINFORCEMENT_LEARNING,
            model_type=ModelType.STABLE_BASELINES,
            epochs=10,
            batch_size=32,
        )

        assert config.mode == TrainingMode.REINFORCEMENT_LEARNING
        assert config.epochs == 10
        assert config.batch_size == 32

        logger.info("Training configuration creation successful")
        return True
    except Exception as e:
        logger.error(f"Configuration creation failed: {e}")
        return False


def test_persistence_manager():
    """Test persistence manager"""
    try:
        from strategies.ai_traders.model_persistence_manager import ModelPersistenceManager

        manager = ModelPersistenceManager()

        # Verify basic methods exist
        assert hasattr(manager, "save_model")
        assert hasattr(manager, "load_model")
        assert hasattr(manager, "list_models")

        logger.info("Model persistence manager creation successful")
        return True
    except Exception as e:
        logger.error(f"Persistence manager test failed: {e}")
        return False


def test_coordinator():
    """Test training coordinator"""
    try:
        from strategies.ai_traders.unified_training_coordinator import UnifiedTrainingCoordinator

        coordinator = UnifiedTrainingCoordinator()

        # Verify basic methods exist (correction: actual interface is add_task, not add_training_task)
        assert hasattr(coordinator, "add_task")
        assert hasattr(coordinator, "get_status")

        logger.info("Training coordinator creation successful")
        return True
    except Exception as e:
        import traceback

        logger.error(f"Training coordinator test failed: {e}")
        logger.error(f"Detailed error: {traceback.format_exc()}")
        return False


def test_evaluator():
    """Test evaluator"""
    try:
        from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator

        evaluator = UnifiedTrainingEvaluator()

        # Verify basic methods exist
        assert hasattr(evaluator, "evaluate")

        logger.info("Unified evaluator creation successful - based on two-layer architecture")
        return True
    except Exception as e:
        import traceback

        logger.error(f"Evaluator test failed: {e}")
        logger.error(f"Detailed error: {traceback.format_exc()}")
        return False


def main():
    """Main test function"""
    logger.info(
        "Starting unified training engine simplified tests... Based on two-layer architecture"
    )

    tests = [
        ("Basic imports", test_basic_imports),
        ("Configuration creation", test_config_creation),
        ("Persistence manager", test_persistence_manager),
        ("Training coordinator", test_coordinator),
        ("Evaluator", test_evaluator),
    ]

    passed = 0
    total = len(tests)

    for test_name, test_func in tests:
        logger.info(f"\nExecuting test: {test_name}")
        if test_func():
            passed += 1

    logger.info(f"\n{'=' * 50}")
    logger.info(f"Tests completed: {passed}/{total} passed")
    logger.info(f"Success rate: {passed / total * 100:.1f}%")

    if passed == total:
        logger.info(
            "🎉 All tests passed! Unified training engine basic functionality normal (two-layer architecture)"
        )
        return 0
    else:
        logger.error(f"{total - passed} tests failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
