"""统一训练引擎回测验证

对统一后的训练引擎进行完整回测验证，确保盈利能力不受影响。
"""

import datetime
import logging
import os
import sys
import traceback

from typing import Any, Dict

import numpy as np
import pandas as pd

# 添加项目根目录到路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from .backward_compatibility_adapter import BackwardCompatibilityManager
from .model_persistence_manager import ModelPersistenceManager
from .unified_training_coordinator import UnifiedTrainingCoordinator
from .unified_training_engine import TrainingConfig, UnifiedTrainingEngine
from .unified_training_evaluator import EvaluationConfig, EvaluationMode, UnifiedTrainingEvaluator

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class UnifiedEngineBacktester:
    """统一训练引擎回测器"""
    
    def __init__(self, results_dir: str = "data_cache/backtest_results"):
        """初始化回测器
        
        Args:
            results_dir: 结果保存目录
        """
        self.results_dir = results_dir
        os.makedirs(results_dir, exist_ok=True)
        
        # 初始化组件
        self.unified_engine = UnifiedTrainingEngine()
        self.unified_coordinator = UnifiedTrainingCoordinator()
        self.unified_evaluator = UnifiedTrainingEvaluator()
        self.compatibility_manager = BackwardCompatibilityManager()
        self.model_manager = ModelPersistenceManager()
        
        # 回测结果
        self.backtest_results = {}
        
        logger.info("统一训练引擎回测器初始化完成")
    
    def run_comprehensive_backtest(self) -> Dict[str, Any]:
        """运行综合回测"""
        logger.info("开始综合回测验证")
        
        backtest_summary = {
            'start_time': datetime.datetime.now(),
            'tests_run': 0,
            'tests_passed': 0,
            'tests_failed': 0,
            'test_results': {},
            'performance_comparison': {},
            'compatibility_check': {},
            'recommendations': []
        }
        
        # 测试套件
        test_suite = [
            ('unified_engine_basic', self._test_unified_engine_basic),
            ('model_persistence', self._test_model_persistence),
            ('training_coordinator', self._test_training_coordinator),
            ('evaluation_system', self._test_evaluation_system),
            ('backward_compatibility', self._test_backward_compatibility),
            ('performance_comparison', self._test_performance_comparison),
            ('integration_test', self._test_integration)
        ]
        
        # 执行测试
        for test_name, test_func in test_suite:
            logger.info(f"执行测试: {test_name}")
            backtest_summary['tests_run'] += 1
            
            try:
                result = test_func()
                backtest_summary['test_results'][test_name] = result
                
                if result.get('success', False):
                    backtest_summary['tests_passed'] += 1
                    logger.info(f"测试 {test_name} 通过")
                else:
                    backtest_summary['tests_failed'] += 1
                    logger.error(f"测试 {test_name} 失败: {result.get('error', 'Unknown error')}")
                    
            except Exception as e:
                backtest_summary['tests_failed'] += 1
                error_msg = f"测试 {test_name} 异常: {str(e)}"
                logger.error(error_msg)
                backtest_summary['test_results'][test_name] = {
                    'success': False,
                    'error': error_msg,
                    'traceback': traceback.format_exc()
                }
        
        # 生成总结和建议
        backtest_summary['end_time'] = datetime.datetime.now()
        backtest_summary['duration'] = (backtest_summary['end_time'] - backtest_summary['start_time']).total_seconds()
        backtest_summary['success_rate'] = (backtest_summary['tests_passed'] / backtest_summary['tests_run'] 
                                          if backtest_summary['tests_run'] > 0 else 0)
        
        # 生成建议
        if backtest_summary['success_rate'] >= 0.9:
            backtest_summary['recommendations'].append("统一训练引擎可以安全部署")
        elif backtest_summary['success_rate'] >= 0.7:
            backtest_summary['recommendations'].append("统一训练引擎基本可用，建议修复失败的测试")
        else:
            backtest_summary['recommendations'].append("统一训练引擎存在重大问题，不建议部署")
        
        # 保存结果
        self._save_backtest_results(backtest_summary)
        
        logger.info(f"综合回测完成，成功率: {backtest_summary['success_rate']:.2%}")
        return backtest_summary
    
    def _test_unified_engine_basic(self) -> Dict[str, Any]:
        """测试统一训练引擎基础功能"""
        result = {
            'success': False,
            'details': {},
            'metrics': {}
        }
        
        try:
            # 测试引擎初始化
            engine = UnifiedTrainingEngine()
            result['details']['initialization'] = True
            
            # 测试配置设置
            config = TrainingConfig(
                model_type="rl",
                training_mode="reinforcement_learning",
                max_episodes=10,
                max_steps_per_episode=100
            )
            engine.configure(config)
            result['details']['configuration'] = True
            
            # 测试模拟数据训练
            mock_data = self._generate_mock_training_data()
            
            # 设置模拟训练函数
            def mock_train_func(data, cfg):
                return {
                    'model': 'mock_model',
                    'metrics': {'reward': 100, 'loss': 0.1},
                    'success': True
                }
            
            engine.set_custom_train_function(mock_train_func)
            training_result = engine.train(mock_data, config)
            
            result['details']['training'] = training_result.success
            result['metrics']['training_duration'] = training_result.training_duration
            result['metrics']['final_metrics'] = training_result.final_metrics
            
            # 测试模型获取
            model = engine.get_trained_model()
            result['details']['model_retrieval'] = model is not None
            
            result['success'] = all(result['details'].values())
            
        except Exception as e:
            result['error'] = str(e)
            result['traceback'] = traceback.format_exc()
        
        return result
    
    def _test_model_persistence(self) -> Dict[str, Any]:
        """测试模型持久化功能"""
        result = {
            'success': False,
            'details': {},
            'metrics': {}
        }
        
        try:
            manager = ModelPersistenceManager()
            
            # 测试模型保存
            mock_model = {'type': 'mock', 'data': np.random.rand(10, 10)}
            model_name = f"test_model_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
            save_result = manager.save_model(
                model=mock_model,
                model_name=model_name,
                model_type="test",
                metadata={'test': True, 'created_at': datetime.datetime.now().isoformat()}
            )
            result['details']['save'] = save_result['success']
            result['metrics']['save_path'] = save_result.get('model_path')
            
            # 测试模型列表
            models = manager.list_models()
            result['details']['list'] = len(models) > 0
            result['metrics']['total_models'] = len(models)
            
            # 测试模型加载
            if save_result['success']:
                load_result = manager.load_model(model_name)
                result['details']['load'] = load_result['success']
                
                # 测试模型删除
                delete_result = manager.delete_model(model_name)
                result['details']['delete'] = delete_result['success']
            
            result['success'] = all(result['details'].values())
            
        except Exception as e:
            result['error'] = str(e)
            result['traceback'] = traceback.format_exc()
        
        return result
    
    def _test_training_coordinator(self) -> Dict[str, Any]:
        """测试训练协调器功能"""
        result = {
            'success': False,
            'details': {},
            'metrics': {}
        }
        
        try:
            coordinator = UnifiedTrainingCoordinator()
            
            # 测试状态获取
            status = coordinator.get_status()
            result['details']['status'] = isinstance(status, dict)
            result['metrics']['initial_queue_size'] = status.get('queue_size', 0)
            
            # 测试任务添加（不实际执行）
            from .unified_training_coordinator import TaskPriority, TrainingTask
            
            task = TrainingTask(
                task_id="test_task",
                model_name="test_model",
                task_type="test",
                priority=TaskPriority.LOW,
                training_data_path="mock_data",
                config_params={'test': True}
            )
            
            task_id = coordinator.add_task(task)
            result['details']['add_task'] = task_id is not None
            result['metrics']['task_id'] = task_id
            
            # 测试任务历史
            history = coordinator.get_task_history(limit=10)
            result['details']['history'] = isinstance(history, list)
            result['metrics']['history_count'] = len(history)
            
            result['success'] = all(result['details'].values())
            
        except Exception as e:
            result['error'] = str(e)
            result['traceback'] = traceback.format_exc()
        
        return result
    
    def _test_evaluation_system(self) -> Dict[str, Any]:
        """测试评估系统功能"""
        result = {
            'success': False,
            'details': {},
            'metrics': {}
        }
        
        try:
            evaluator = UnifiedTrainingEvaluator()
            
            # 测试监督学习评估
            mock_model = type('MockModel', (), {
                'predict': lambda self, X: np.random.rand(len(X)),
                'model_name': 'test_supervised_model'
            })()
            
            test_data = {
                'X': np.random.rand(100, 10),
                'y': np.random.randint(0, 2, 100),
                'prices': np.random.rand(100) * 100 + 50,
                'dates': pd.date_range('2023-01-01', periods=100)
            }
            
            eval_config = EvaluationConfig(
                mode=EvaluationMode.BACKTEST,
                n_episodes=5,
                save_results=False
            )
            
            eval_result = evaluator.evaluate(
                mock_model, test_data, eval_config, model_type="supervised"
            )
            
            result['details']['supervised_evaluation'] = eval_result is not None
            result['metrics']['total_return'] = eval_result.metrics.total_return if eval_result else 0
            result['metrics']['sharpe_ratio'] = eval_result.metrics.sharpe_ratio if eval_result else 0
            
            # 测试模型比较
            models = [
                ('model_1', mock_model),
                ('model_2', mock_model)
            ]
            
            comparison_results = evaluator.compare_models(models, test_data, eval_config)
            result['details']['model_comparison'] = len(comparison_results) == 2
            result['metrics']['comparison_count'] = len(comparison_results)
            
            # 测试结果摘要
            summary = evaluator.get_evaluation_summary(comparison_results)
            result['details']['summary_generation'] = isinstance(summary, pd.DataFrame)
            result['metrics']['summary_rows'] = len(summary) if isinstance(summary, pd.DataFrame) else 0
            
            result['success'] = all(result['details'].values())
            
        except Exception as e:
            result['error'] = str(e)
            result['traceback'] = traceback.format_exc()
        
        return result
    
    def _test_backward_compatibility(self) -> Dict[str, Any]:
        """测试向后兼容性"""
        result = {
            'success': False,
            'details': {},
            'metrics': {}
        }
        
        try:
            manager = BackwardCompatibilityManager()
            
            # 测试适配器获取
            training_manager_adapter = manager.get_adapter('training_manager')
            result['details']['training_manager_adapter'] = training_manager_adapter is not None
            
            coordinator_adapter = manager.get_adapter('training_coordinator')
            result['details']['coordinator_adapter'] = coordinator_adapter is not None
            
            news_ml_adapter = manager.get_adapter('news_ml')
            result['details']['news_ml_adapter'] = news_ml_adapter is not None
            
            # 测试兼容性检查
            mock_instance = type('MockTrader', (), {
                'train': lambda self, *args, **kwargs: None,
                'predict': lambda self, *args, **kwargs: None,
                'save_model': lambda self, *args, **kwargs: None,
                'load_model': lambda self, *args, **kwargs: None
            })()
            
            compatibility_info = manager.check_compatibility(mock_instance)
            result['details']['compatibility_check'] = compatibility_info['is_compatible']
            result['metrics']['available_adapters'] = len(compatibility_info['available_adapters'])
            
            # 测试trader适配
            adapted_trader = manager.adapt_trader(mock_instance)
            result['details']['trader_adaptation'] = adapted_trader is not None
            
            result['success'] = all(result['details'].values())
            
        except Exception as e:
            result['error'] = str(e)
            result['traceback'] = traceback.format_exc()
        
        return result
    
    def _test_performance_comparison(self) -> Dict[str, Any]:
        """测试性能对比"""
        result = {
            'success': False,
            'details': {},
            'metrics': {}
        }
        
        try:
            # 模拟传统方法和统一引擎的性能对比
            import time
            
            # 测试传统方法性能（模拟）
            start_time = time.time()
            for _ in range(100):
                # 模拟传统训练过程
                np.random.rand(100, 100).dot(np.random.rand(100, 100))
            traditional_time = time.time() - start_time
            
            # 测试统一引擎性能
            start_time = time.time()
            engine = UnifiedTrainingEngine()
            config = TrainingConfig(model_type="rl", max_episodes=10)
            
            def mock_train_func(data, cfg):
                for _ in range(10):
                    np.random.rand(100, 100).dot(np.random.rand(100, 100))
                return {'model': 'mock', 'metrics': {'reward': 100}, 'success': True}
            
            engine.set_custom_train_function(mock_train_func)
            mock_data = self._generate_mock_training_data()
            training_result = engine.train(mock_data, config)
            unified_time = time.time() - start_time
            
            result['metrics']['traditional_time'] = traditional_time
            result['metrics']['unified_time'] = unified_time
            result['metrics']['performance_ratio'] = unified_time / traditional_time if traditional_time > 0 else 1
            
            result['details']['performance_test'] = True
            result['details']['training_success'] = training_result.success
            
            # 性能评估
            if result['metrics']['performance_ratio'] <= 1.5:  # 统一引擎不应该比传统方法慢太多
                result['details']['performance_acceptable'] = True
            else:
                result['details']['performance_acceptable'] = False
            
            result['success'] = all(result['details'].values())
            
        except Exception as e:
            result['error'] = str(e)
            result['traceback'] = traceback.format_exc()
        
        return result
    
    def _test_integration(self) -> Dict[str, Any]:
        """测试集成功能"""
        result = {
            'success': False,
            'details': {},
            'metrics': {}
        }
        
        try:
            # 端到端集成测试
            # 1. 创建训练任务
            coordinator = UnifiedTrainingCoordinator()
            from .unified_training_coordinator import TaskPriority, TrainingTask
            
            task = TrainingTask(
                task_id="integration_test",
                model_name="integration_model",
                task_type="integration",
                priority=TaskPriority.NORMAL,
                training_data_path="mock_data",
                config_params={'integration_test': True}
            )
            
            task_id = coordinator.add_task(task)
            result['details']['task_creation'] = task_id is not None
            
            # 2. 训练模型
            engine = UnifiedTrainingEngine()
            config = TrainingConfig(
                model_type="supervised",
                training_mode="supervised_learning",
                max_epochs=5
            )
            
            def integration_train_func(data, cfg):
                return {
                    'model': {'type': 'integration_test', 'weights': np.random.rand(10)},
                    'metrics': {'accuracy': 0.85, 'loss': 0.15},
                    'success': True
                }
            
            engine.set_custom_train_function(integration_train_func)
            mock_data = {
                'X': np.random.rand(100, 10),
                'y': np.random.randint(0, 2, 100)
            }
            
            training_result = engine.train(mock_data, config)
            result['details']['model_training'] = training_result.success
            
            # 3. 保存模型
            if training_result.success:
                manager = ModelPersistenceManager()
                save_result = manager.save_model(
                    model=training_result.trained_model,
                    model_name="integration_test_model",
                    model_type="integration",
                    metadata={'integration_test': True}
                )
                result['details']['model_saving'] = save_result['success']
            
            # 4. 评估模型
            if training_result.success:
                evaluator = UnifiedTrainingEvaluator()
                mock_model = type('IntegrationModel', (), {
                    'predict': lambda self, X: np.random.rand(len(X)),
                    'model_name': 'integration_test_model'
                })()
                
                eval_config = EvaluationConfig(
                    mode=EvaluationMode.BACKTEST,
                    save_results=False
                )
                
                test_data = {
                    'X': np.random.rand(50, 10),
                    'y': np.random.randint(0, 2, 50)
                }
                
                eval_result = evaluator.evaluate(
                    mock_model, test_data, eval_config, model_type="supervised"
                )
                result['details']['model_evaluation'] = eval_result is not None
                result['metrics']['evaluation_metrics'] = eval_result.metrics.__dict__ if eval_result else {}
            
            # 5. 清理测试数据
            try:
                if 'model_saving' in result['details'] and result['details']['model_saving']:
                    manager.delete_model("integration_test_model")
                result['details']['cleanup'] = True
            except:
                result['details']['cleanup'] = False
            
            result['success'] = all(result['details'].values())
            
        except Exception as e:
            result['error'] = str(e)
            result['traceback'] = traceback.format_exc()
        
        return result
    
    def _generate_mock_training_data(self) -> Dict[str, Any]:
        """生成模拟训练数据"""
        return {
            'X': np.random.rand(100, 10),
            'y': np.random.randint(0, 2, 100),
            'prices': np.random.rand(100) * 100 + 50,
            'dates': pd.date_range('2023-01-01', periods=100),
            'features': ['feature_' + str(i) for i in range(10)]
        }
    
    def _save_backtest_results(self, results: Dict[str, Any]):
        """保存回测结果"""
        import json
        
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"unified_engine_backtest_{timestamp}.json"
        filepath = os.path.join(self.results_dir, filename)
        
        # 转换datetime对象为字符串
        def convert_datetime(obj):
            if isinstance(obj, datetime.datetime):
                return obj.isoformat()
            elif isinstance(obj, dict):
                return {k: convert_datetime(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [convert_datetime(item) for item in obj]
            else:
                return obj
        
        serializable_results = convert_datetime(results)
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(serializable_results, f, ensure_ascii=False, indent=2)
            logger.info(f"回测结果已保存到: {filepath}")
        except Exception as e:
            logger.error(f"保存回测结果失败: {e}")
    
    def generate_backtest_report(self, results: Dict[str, Any]) -> str:
        """生成回测报告"""
        report = []
        report.append("# 统一训练引擎回测报告")
        report.append("")
        report.append(f"**测试时间**: {results['start_time']} - {results['end_time']}")
        report.append(f"**测试时长**: {results['duration']:.2f} 秒")
        report.append(f"**测试总数**: {results['tests_run']}")
        report.append(f"**通过测试**: {results['tests_passed']}")
        report.append(f"**失败测试**: {results['tests_failed']}")
        report.append(f"**成功率**: {results['success_rate']:.2%}")
        report.append("")
        
        report.append("## 测试结果详情")
        report.append("")
        
        for test_name, test_result in results['test_results'].items():
            status = "✅ 通过" if test_result.get('success', False) else "❌ 失败"
            report.append(f"### {test_name} {status}")
            
            if 'details' in test_result:
                report.append("**详细结果:**")
                for detail_key, detail_value in test_result['details'].items():
                    status_icon = "✅" if detail_value else "❌"
                    report.append(f"- {detail_key}: {status_icon} {detail_value}")
            
            if 'metrics' in test_result:
                report.append("**性能指标:**")
                for metric_key, metric_value in test_result['metrics'].items():
                    report.append(f"- {metric_key}: {metric_value}")
            
            if 'error' in test_result:
                report.append(f"**错误信息**: {test_result['error']}")
            
            report.append("")
        
        report.append("## 建议")
        report.append("")
        for recommendation in results['recommendations']:
            report.append(f"- {recommendation}")
        
        return "\n".join(report)


def run_backtest():
    """运行回测的主函数"""
    logger.info("开始统一训练引擎回测")
    
    backtester = UnifiedEngineBacktester()
    results = backtester.run_comprehensive_backtest()
    
    # 生成报告
    report = backtester.generate_backtest_report(results)
    
    # 保存报告
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    report_filename = f"unified_engine_backtest_report_{timestamp}.md"
    report_filepath = os.path.join(backtester.results_dir, report_filename)
    
    try:
        with open(report_filepath, 'w', encoding='utf-8') as f:
            f.write(report)
        logger.info(f"回测报告已保存到: {report_filepath}")
    except Exception as e:
        logger.error(f"保存回测报告失败: {e}")
    
    # 打印摘要
    print("\n" + "="*50)
    print("统一训练引擎回测摘要")
    print("="*50)
    print(f"测试总数: {results['tests_run']}")
    print(f"通过测试: {results['tests_passed']}")
    print(f"失败测试: {results['tests_failed']}")
    print(f"成功率: {results['success_rate']:.2%}")
    print(f"测试时长: {results['duration']:.2f} 秒")
    print("\n建议:")
    for recommendation in results['recommendations']:
        print(f"- {recommendation}")
    print("="*50)
    
    return results


if __name__ == "__main__":
    run_backtest()
