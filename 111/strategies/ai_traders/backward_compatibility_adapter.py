"""向后兼容性适配器

为现有BaseEnvTrader子类和news/ml模块提供适配器，
确保现有代码无需修改即可使用新的统一训练引擎。
"""

import datetime
import logging
import warnings

from typing import Any, Dict, List

from .model_persistence_manager import ModelPersistenceManager
from .unified_training_coordinator import TaskPriority, TrainingTask, UnifiedTrainingCoordinator
from .unified_training_engine import TrainingConfig, TrainingResult
from .unified_training_evaluator import EvaluationConfig, EvaluationResult, UnifiedTrainingEvaluator

# 配置日志
logger = logging.getLogger(__name__)


class LegacyTrainingManagerAdapter:
    """传统训练管理器适配器
    
    为strategies/training_manager.py提供向后兼容的接口。
    """
    
    def __init__(self, config_path: str = None):
        """初始化适配器
        
        Args:
            config_path: 配置文件路径（保持向后兼容）
        """
        self.config_path = config_path
        self.unified_coordinator = UnifiedTrainingCoordinator()
        self.unified_engine = None  # 将在需要时由具体实现注入
        self.model_manager = ModelPersistenceManager()
        
        # 传统接口状态
        self.training_status = {
            'stage': 'initialized',
            'current_trader': None,
            'progress': 0.0,
            'last_update': datetime.datetime.now()
        }
        
        logger.info("传统训练管理器适配器初始化完成")
    
    def setup(self, config: Dict[str, Any] = None):
        """设置训练环境（兼容原有接口）"""
        warnings.warn(
            "TrainingManager.setup() 已废弃，请使用 UnifiedTrainingCoordinator",
            DeprecationWarning,
            stacklevel=2
        )
        
        if config:
            # 转换传统配置为新格式
            training_config = self._convert_legacy_config(config)
            self.unified_engine.configure(training_config)
        
        logger.info("传统训练管理器设置完成")
    
    def stage_one_training(self, **kwargs) -> Dict[str, Any]:
        """第一阶段训练（兼容原有接口）"""
        warnings.warn(
            "TrainingManager.stage_one_training() 已废弃，请使用 UnifiedTrainingEngine.train()",
            DeprecationWarning,
            stacklevel=2
        )
        
        # 转换参数
        training_config = TrainingConfig(
            model_type="rl",
            training_mode="reinforcement_learning",
            max_episodes=kwargs.get('max_episodes', 1000),
            max_steps_per_episode=kwargs.get('max_steps', 10000),
            learning_rate=kwargs.get('learning_rate', 0.001),
            batch_size=kwargs.get('batch_size', 32)
        )
        
        # 使用统一训练引擎
        result = self.unified_engine.train(
            training_data=kwargs.get('training_data'),
            config=training_config
        )
        
        # 更新状态
        self.training_status.update({
            'stage': 'stage_one_completed',
            'progress': 0.5,
            'last_update': datetime.datetime.now()
        })
        
        # 转换结果格式以保持兼容性
        return {
            'success': result.success,
            'final_reward': result.final_metrics.get('reward', 0),
            'training_time': result.training_duration,
            'model_path': result.model_path,
            'metrics': result.final_metrics
        }
    
    def stage_two_training(self, **kwargs) -> Dict[str, Any]:
        """第二阶段训练（兼容原有接口）"""
        warnings.warn(
            "TrainingManager.stage_two_training() 已废弃，请使用 UnifiedTrainingEngine.train()",
            DeprecationWarning,
            stacklevel=2
        )
        
        # 多轮训练配置
        training_config = TrainingConfig(
            model_type="rl",
            training_mode="multi_round",
            max_episodes=kwargs.get('rounds', 5) * kwargs.get('episodes_per_round', 200),
            max_steps_per_episode=kwargs.get('max_steps', 10000),
            learning_rate=kwargs.get('learning_rate', 0.0005),
            batch_size=kwargs.get('batch_size', 64)
        )
        
        result = self.unified_engine.train(
            training_data=kwargs.get('training_data'),
            config=training_config
        )
        
        # 更新状态
        self.training_status.update({
            'stage': 'stage_two_completed',
            'progress': 1.0,
            'last_update': datetime.datetime.now()
        })
        
        return {
            'success': result.success,
            'final_reward': result.final_metrics.get('reward', 0),
            'training_time': result.training_duration,
            'model_path': result.model_path,
            'metrics': result.final_metrics,
            'rounds_completed': kwargs.get('rounds', 5)
        }
    
    def load_training_status(self) -> Dict[str, Any]:
        """加载训练状态（兼容原有接口）"""
        return self.training_status.copy()
    
    def save_training_status(self, status: Dict[str, Any]):
        """保存训练状态（兼容原有接口）"""
        self.training_status.update(status)
        self.training_status['last_update'] = datetime.datetime.now()
    
    def get_training_status(self) -> Dict[str, Any]:
        """获取训练状态（兼容原有接口）"""
        return self.training_status.copy()
    
    def _convert_legacy_config(self, config: Dict[str, Any]) -> TrainingConfig:
        """转换传统配置为新格式"""
        return TrainingConfig(
            model_type=config.get('model_type', 'rl'),
            training_mode=config.get('training_mode', 'reinforcement_learning'),
            max_episodes=config.get('max_episodes', 1000),
            max_steps_per_episode=config.get('max_steps_per_episode', 10000),
            learning_rate=config.get('learning_rate', 0.001),
            batch_size=config.get('batch_size', 32),
            validation_split=config.get('validation_split', 0.2),
            early_stopping_patience=config.get('early_stopping_patience', 10),
            save_best_model=config.get('save_best_model', True),
            model_save_path=config.get('model_save_path', 'models/'),
            enable_tensorboard=config.get('enable_tensorboard', True),
            tensorboard_log_dir=config.get('tensorboard_log_dir', 'logs/')
        )


class LegacyTrainingCoordinatorAdapter:
    """传统训练协调器适配器
    
    为news/training_coordinator.py提供向后兼容的接口。
    """
    
    def __init__(self):
        """初始化适配器"""
        self.unified_coordinator = UnifiedTrainingCoordinator()
        self.task_history_file = "data_cache/training_task_history.json"
        
        logger.info("传统训练协调器适配器初始化完成")
    
    def add_training_task(
        self,
        task_type: str,
        model_name: str,
        data_source: str,
        priority: str = "normal",
        **kwargs
    ) -> str:
        """添加训练任务（兼容原有接口）"""
        warnings.warn(
            "TrainingCoordinator.add_training_task() 接口已更新，建议使用新的 UnifiedTrainingCoordinator",
            DeprecationWarning,
            stacklevel=2
        )
        
        # 转换优先级
        priority_map = {
            "low": TaskPriority.LOW,
            "normal": TaskPriority.NORMAL,
            "high": TaskPriority.HIGH,
            "urgent": TaskPriority.URGENT
        }
        
        # 创建训练任务
        task = TrainingTask(
            task_id=f"{model_name}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
            model_name=model_name,
            task_type=task_type,
            priority=priority_map.get(priority, TaskPriority.NORMAL),
            training_data_path=data_source,
            config_params=kwargs,
            created_at=datetime.datetime.now()
        )
        
        # 添加到统一协调器
        return self.unified_coordinator.add_task(task)
    
    def trigger_emergency_training(
        self,
        model_name: str,
        reason: str,
        **kwargs
    ) -> str:
        """触发紧急训练（兼容原有接口）"""
        warnings.warn(
            "TrainingCoordinator.trigger_emergency_training() 接口已更新",
            DeprecationWarning,
            stacklevel=2
        )
        
        # 创建紧急任务
        task = TrainingTask(
            task_id=f"emergency_{model_name}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
            model_name=model_name,
            task_type="emergency_training",
            priority=TaskPriority.URGENT,
            training_data_path=kwargs.get('data_source', ''),
            config_params={
                'reason': reason,
                **kwargs
            },
            created_at=datetime.datetime.now()
        )
        
        return self.unified_coordinator.add_task(task)
    
    def start_scheduler(self):
        """启动调度器（兼容原有接口）"""
        warnings.warn(
            "TrainingCoordinator.start_scheduler() 接口保持兼容",
            DeprecationWarning,
            stacklevel=2
        )
        
        self.unified_coordinator.start()
    
    def stop_scheduler(self):
        """停止调度器（兼容原有接口）"""
        warnings.warn(
            "TrainingCoordinator.stop_scheduler() 接口保持兼容",
            DeprecationWarning,
            stacklevel=2
        )
        
        self.unified_coordinator.stop()
    
    def get_status(self) -> Dict[str, Any]:
        """获取状态（兼容原有接口）"""
        status = self.unified_coordinator.get_status()
        
        # 转换为传统格式
        return {
            'is_running': status['is_running'],
            'queue_size': status['queue_size'],
            'active_tasks': status['active_tasks'],
            'completed_tasks': status['completed_tasks'],
            'failed_tasks': status['failed_tasks'],
            'last_activity': status.get('last_activity', datetime.datetime.now()).isoformat()
        }
    
    def get_task_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """获取任务历史（兼容原有接口）"""
        history = self.unified_coordinator.get_task_history(limit)
        
        # 转换为传统格式
        legacy_history = []
        for task_info in history:
            legacy_history.append({
                'task_id': task_info['task_id'],
                'model_name': task_info['model_name'],
                'task_type': task_info['task_type'],
                'status': task_info['status'],
                'created_at': task_info['created_at'],
                'completed_at': task_info.get('completed_at'),
                'result': task_info.get('result', {})
            })
        
        return legacy_history


class BaseEnvTraderAdapter:
    """BaseEnvTrader适配器
    
    为现有BaseEnvTrader子类提供统一训练引擎的适配。
    """
    
    def __init__(self, trader_instance: Any):
        """初始化适配器
        
        Args:
            trader_instance: BaseEnvTrader实例
        """
        self.trader = trader_instance
        self.unified_engine = None  # 将在需要时由具体实现注入
        self.unified_evaluator = UnifiedTrainingEvaluator()
        
        # 检查trader是否有必要的方法
        required_methods = ['train', 'predict', 'save_model', 'load_model']
        for method in required_methods:
            if not hasattr(trader_instance, method):
                logger.warning(f"Trader实例缺少方法: {method}")
        
        logger.info(f"BaseEnvTrader适配器初始化完成: {type(trader_instance).__name__}")
    
    def train_with_unified_engine(
        self,
        training_data: Any,
        config: Dict[str, Any] = None
    ) -> TrainingResult:
        """使用统一训练引擎进行训练"""
        # 转换配置
        training_config = self._convert_trader_config(config or {})
        
        # 包装trader的训练方法
        def wrapped_train_func(data, cfg):
            if hasattr(self.trader, 'train'):
                return self.trader.train(data, **cfg.__dict__)
            else:
                raise NotImplementedError("Trader未实现train方法")
        
        # 使用统一引擎训练
        self.unified_engine.set_custom_train_function(wrapped_train_func)
        result = self.unified_engine.train(training_data, training_config)
        
        return result
    
    def evaluate_with_unified_evaluator(
        self,
        test_data: Any,
        config: Dict[str, Any] = None
    ) -> EvaluationResult:
        """使用统一评估器进行评估"""
        # 转换配置
        eval_config = EvaluationConfig(
            n_episodes=config.get('n_episodes', 10) if config else 10,
            start_date=config.get('start_date') if config else None,
            end_date=config.get('end_date') if config else None
        )
        
        # 使用统一评估器
        result = self.unified_evaluator.evaluate(
            self.trader, test_data, eval_config
        )
        
        return result
    
    def _convert_trader_config(self, config: Dict[str, Any]) -> TrainingConfig:
        """转换trader配置为统一格式"""
        return TrainingConfig(
            model_type="rl",  # BaseEnvTrader通常是强化学习
            training_mode="reinforcement_learning",
            max_episodes=config.get('max_episodes', 1000),
            max_steps_per_episode=config.get('max_steps_per_episode', 10000),
            learning_rate=config.get('learning_rate', 0.001),
            batch_size=config.get('batch_size', 32),
            validation_split=config.get('validation_split', 0.2),
            early_stopping_patience=config.get('early_stopping_patience', 10),
            save_best_model=config.get('save_best_model', True)
        )


class NewsMLAdapter:
    """News ML模块适配器
    
    为news/ml模块提供统一训练引擎的适配。
    """
    
    def __init__(self):
        """初始化适配器"""
        self.unified_engine = None  # 将在需要时由具体实现注入
        self.unified_evaluator = UnifiedTrainingEvaluator()
        self.model_manager = ModelPersistenceManager()
        
        logger.info("News ML适配器初始化完成")
    
    def adapt_model_trainer(
        self,
        trainer_instance: Any
    ) -> 'AdaptedModelTrainer':
        """适配ModelTrainer实例"""
        return AdaptedModelTrainer(trainer_instance, self)
    
    def adapt_anomaly_detector(
        self,
        detector_instance: Any
    ) -> 'AdaptedAnomalyDetector':
        """适配AnomalyDetector实例"""
        return AdaptedAnomalyDetector(detector_instance, self)


class AdaptedModelTrainer:
    """适配的ModelTrainer"""
    
    def __init__(self, trainer_instance: Any, adapter: NewsMLAdapter):
        self.trainer = trainer_instance
        self.adapter = adapter
        
        # 保持原有接口
        for attr_name in dir(trainer_instance):
            if not attr_name.startswith('_') and not hasattr(self, attr_name):
                setattr(self, attr_name, getattr(trainer_instance, attr_name))
    
    def train_with_unified_engine(
        self,
        training_data: Dict[str, Any],
        config: Dict[str, Any] = None
    ) -> TrainingResult:
        """使用统一训练引擎进行训练"""
        # 转换配置
        training_config = TrainingConfig(
            model_type="supervised",
            training_mode="supervised_learning",
            max_epochs=config.get('max_epochs', 100) if config else 100,
            learning_rate=config.get('learning_rate', 0.001) if config else 0.001,
            batch_size=config.get('batch_size', 32) if config else 32,
            validation_split=config.get('validation_split', 0.2) if config else 0.2
        )
        
        # 包装训练方法
        def wrapped_train_func(data, cfg):
            if hasattr(self.trainer, 'train'):
                return self.trainer.train(
                    data['X'], data['y'],
                    epochs=cfg.max_epochs,
                    learning_rate=cfg.learning_rate,
                    batch_size=cfg.batch_size,
                    validation_split=cfg.validation_split
                )
            else:
                raise NotImplementedError("ModelTrainer未实现train方法")
        
        # 使用统一引擎
        self.adapter.unified_engine.set_custom_train_function(wrapped_train_func)
        result = self.adapter.unified_engine.train(training_data, training_config)
        
        return result
    
    def evaluate_with_unified_evaluator(
        self,
        test_data: Dict[str, Any],
        config: Dict[str, Any] = None
    ) -> EvaluationResult:
        """使用统一评估器进行评估"""
        eval_config = EvaluationConfig(
            mode=config.get('mode', 'backtest') if config else 'backtest'
        )
        
        result = self.adapter.unified_evaluator.evaluate(
            self.trainer, test_data, eval_config, model_type="supervised"
        )
        
        return result


class AdaptedAnomalyDetector:
    """适配的AnomalyDetector"""
    
    def __init__(self, detector_instance: Any, adapter: NewsMLAdapter):
        self.detector = detector_instance
        self.adapter = adapter
        
        # 保持原有接口
        for attr_name in dir(detector_instance):
            if not attr_name.startswith('_') and not hasattr(self, attr_name):
                setattr(self, attr_name, getattr(detector_instance, attr_name))
    
    def train_with_unified_engine(
        self,
        training_data: Any,
        config: Dict[str, Any] = None
    ) -> TrainingResult:
        """使用统一训练引擎进行异常检测模型训练"""
        training_config = TrainingConfig(
            model_type="unsupervised",
            training_mode="anomaly_detection",
            max_epochs=config.get('max_epochs', 50) if config else 50,
            learning_rate=config.get('learning_rate', 0.001) if config else 0.001,
            batch_size=config.get('batch_size', 64) if config else 64
        )
        
        # 包装训练方法
        def wrapped_train_func(data, cfg):
            if hasattr(self.detector, 'fit'):
                return self.detector.fit(data)
            elif hasattr(self.detector, 'train'):
                return self.detector.train(data, **cfg.__dict__)
            else:
                raise NotImplementedError("AnomalyDetector未实现fit或train方法")
        
        self.adapter.unified_engine.set_custom_train_function(wrapped_train_func)
        result = self.adapter.unified_engine.train(training_data, training_config)
        
        return result


class BackwardCompatibilityManager:
    """向后兼容性管理器
    
    统一管理所有适配器，提供便捷的兼容性接口。
    """
    
    def __init__(self):
        """初始化管理器"""
        self.training_manager_adapter = LegacyTrainingManagerAdapter()
        self.training_coordinator_adapter = LegacyTrainingCoordinatorAdapter()
        self.news_ml_adapter = NewsMLAdapter()
        
        # 适配器注册表
        self.adapters = {
            'training_manager': self.training_manager_adapter,
            'training_coordinator': self.training_coordinator_adapter,
            'news_ml': self.news_ml_adapter
        }
        
        logger.info("向后兼容性管理器初始化完成")
    
    def get_adapter(self, adapter_type: str):
        """获取指定类型的适配器"""
        if adapter_type not in self.adapters:
            raise ValueError(f"不支持的适配器类型: {adapter_type}")
        
        return self.adapters[adapter_type]
    
    def adapt_trader(self, trader_instance: Any) -> BaseEnvTraderAdapter:
        """适配BaseEnvTrader实例"""
        return BaseEnvTraderAdapter(trader_instance)
    
    def adapt_model_trainer(self, trainer_instance: Any) -> AdaptedModelTrainer:
        """适配ModelTrainer实例"""
        return self.news_ml_adapter.adapt_model_trainer(trainer_instance)
    
    def adapt_anomaly_detector(self, detector_instance: Any) -> AdaptedAnomalyDetector:
        """适配AnomalyDetector实例"""
        return self.news_ml_adapter.adapt_anomaly_detector(detector_instance)
    
    def check_compatibility(self, instance: Any) -> Dict[str, Any]:
        """检查实例的兼容性"""
        compatibility_info = {
            'instance_type': type(instance).__name__,
            'is_compatible': False,
            'missing_methods': [],
            'available_adapters': [],
            'recommendations': []
        }
        
        # 检查BaseEnvTrader兼容性
        trader_methods = ['train', 'predict', 'save_model', 'load_model']
        if all(hasattr(instance, method) for method in trader_methods):
            compatibility_info['is_compatible'] = True
            compatibility_info['available_adapters'].append('BaseEnvTraderAdapter')
        else:
            missing = [m for m in trader_methods if not hasattr(instance, m)]
            compatibility_info['missing_methods'].extend(missing)
        
        # 检查ModelTrainer兼容性
        trainer_methods = ['train', 'predict', 'save_model']
        if all(hasattr(instance, method) for method in trainer_methods):
            compatibility_info['is_compatible'] = True
            compatibility_info['available_adapters'].append('AdaptedModelTrainer')
        
        # 检查AnomalyDetector兼容性
        detector_methods = ['fit', 'predict']
        if all(hasattr(instance, method) for method in detector_methods):
            compatibility_info['is_compatible'] = True
            compatibility_info['available_adapters'].append('AdaptedAnomalyDetector')
        
        # 生成建议
        if not compatibility_info['is_compatible']:
            compatibility_info['recommendations'].append(
                "实例缺少必要方法，建议实现缺失的方法或使用适配器包装"
            )
        else:
            compatibility_info['recommendations'].append(
                f"可以使用以下适配器: {', '.join(compatibility_info['available_adapters'])}"
            )
        
        return compatibility_info
    
    def migrate_legacy_code(self, code_path: str) -> Dict[str, Any]:
        """分析并提供传统代码迁移建议"""
        migration_info = {
            'file_path': code_path,
            'legacy_patterns': [],
            'migration_suggestions': [],
            'estimated_effort': 'low'
        }
        
        try:
            with open(code_path, encoding='utf-8') as f:
                content = f.read()
            
            # 检查传统模式
            legacy_patterns = [
                ('from strategies.training_manager import TrainingManager',
                 '使用 LegacyTrainingManagerAdapter 或迁移到 UnifiedTrainingCoordinator'),
                ('from news.training_coordinator import TrainingCoordinator',
                 '使用 LegacyTrainingCoordinatorAdapter 或迁移到 UnifiedTrainingCoordinator'),
                ('BaseEnvTrader',
                 '考虑使用 BaseEnvTraderAdapter 包装现有实例'),
                ('ModelTrainer',
                 '考虑使用 AdaptedModelTrainer 包装现有实例')
            ]
            
            for pattern, suggestion in legacy_patterns:
                if pattern in content:
                    migration_info['legacy_patterns'].append(pattern)
                    migration_info['migration_suggestions'].append(suggestion)
            
            # 估算迁移工作量
            if len(migration_info['legacy_patterns']) > 5:
                migration_info['estimated_effort'] = 'high'
            elif len(migration_info['legacy_patterns']) > 2:
                migration_info['estimated_effort'] = 'medium'
            
        except Exception as e:
            logger.error(f"分析文件失败: {e}")
            migration_info['error'] = str(e)
        
        return migration_info


# 全局兼容性管理器实例
compatibility_manager = BackwardCompatibilityManager()


# 便捷函数
def adapt_trader(trader_instance: Any) -> BaseEnvTraderAdapter:
    """适配BaseEnvTrader实例的便捷函数"""
    return compatibility_manager.adapt_trader(trader_instance)


def adapt_model_trainer(trainer_instance: Any) -> AdaptedModelTrainer:
    """适配ModelTrainer实例的便捷函数"""
    return compatibility_manager.adapt_model_trainer(trainer_instance)


def adapt_anomaly_detector(detector_instance: Any) -> AdaptedAnomalyDetector:
    """适配AnomalyDetector实例的便捷函数"""
    return compatibility_manager.adapt_anomaly_detector(detector_instance)


def check_compatibility(instance: Any) -> Dict[str, Any]:
    """检查实例兼容性的便捷函数"""
    return compatibility_manager.check_compatibility(instance)
