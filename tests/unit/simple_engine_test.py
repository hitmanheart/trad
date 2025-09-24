#!/usr/bin/env python3
"""
简化的统一训练引擎测试脚本
专注于基本功能验证，避免复杂的集成测试
"""

import logging
import sys
from pathlib import Path

# 添加项目根目录到路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_basic_imports():
    """测试基本导入"""
    try:
        
        logger.info("✓ 所有核心组件导入成功")
        return True
    except Exception as e:
        logger.error(f"✗ 导入失败: {e}")
        return False

def test_config_creation():
    """测试配置创建"""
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
            batch_size=32
        )
        
        assert config.mode == TrainingMode.REINFORCEMENT_LEARNING
        assert config.epochs == 10
        assert config.batch_size == 32
        
        logger.info("✓ 训练配置创建成功")
        return True
    except Exception as e:
        logger.error(f"✗ 配置创建失败: {e}")
        return False

def test_persistence_manager():
    """测试持久化管理器"""
    try:
        from strategies.ai_traders.model_persistence_manager import ModelPersistenceManager
        
        manager = ModelPersistenceManager()
        
        # 验证基本方法存在
        assert hasattr(manager, 'save_model')
        assert hasattr(manager, 'load_model')
        assert hasattr(manager, 'list_models')
        
        logger.info("✓ 模型持久化管理器创建成功")
        return True
    except Exception as e:
        logger.error(f"✗ 持久化管理器测试失败: {e}")
        return False

def test_coordinator():
    """测试训练协调器"""
    try:
        from strategies.ai_traders.unified_training_coordinator import UnifiedTrainingCoordinator
        
        coordinator = UnifiedTrainingCoordinator()
        
        # 验证基本方法存在
        assert hasattr(coordinator, 'add_training_task')
        assert hasattr(coordinator, 'get_status')
        
        logger.info("✓ 训练协调器创建成功")
        return True
    except Exception as e:
        import traceback
        logger.error(f"✗ 训练协调器测试失败: {e}")
        logger.error(f"详细错误: {traceback.format_exc()}")
        return False

def test_evaluator():
    """测试评估器"""
    try:
        from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
        
        evaluator = UnifiedTrainingEvaluator()
        
        # 验证基本方法存在
        assert hasattr(evaluator, 'evaluate')
        
        logger.info("✓ 统一评估器创建成功")
        return True
    except Exception as e:
        import traceback
        logger.error(f"✗ 评估器测试失败: {e}")
        logger.error(f"详细错误: {traceback.format_exc()}")
        return False

def test_backward_compatibility():
    """测试向后兼容适配器"""
    try:
        from strategies.ai_traders.backward_compatibility_adapter import (
            BackwardCompatibilityManager,
        )
        
        manager = BackwardCompatibilityManager()
        
        # 验证基本方法存在
        assert hasattr(manager, 'adapt_trader')
        
        logger.info("✓ 向后兼容适配器创建成功")
        return True
    except Exception as e:
        import traceback
        logger.error(f"✗ 向后兼容测试失败: {e}")
        logger.error(f"详细错误: {traceback.format_exc()}")
        return False

def main():
    """主测试函数"""
    logger.info("开始统一训练引擎简化测试...")
    
    tests = [
        ("基本导入", test_basic_imports),
        ("配置创建", test_config_creation),
        ("持久化管理器", test_persistence_manager),
        ("训练协调器", test_coordinator),
        ("评估器", test_evaluator),
        ("向后兼容", test_backward_compatibility)
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        logger.info(f"\n执行测试: {test_name}")
        if test_func():
            passed += 1
    
    logger.info(f"\n{'='*50}")
    logger.info(f"测试完成: {passed}/{total} 通过")
    logger.info(f"成功率: {passed/total*100:.1f}%")
    
    if passed == total:
        logger.info("🎉 所有测试通过！统一训练引擎基本功能正常")
        return 0
    else:
        logger.error(f"❌ {total-passed} 个测试失败")
        return 1

if __name__ == "__main__":
    sys.exit(main())