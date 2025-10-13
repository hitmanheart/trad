"""
模型特定指标计算器单元测�?
测试 ModelSpecificMetricsCalculator 类的各项功能�?- 预测准确率分�?- 特征重要性排�?- 过拟合检测指�?- 模型置信度分�?"""

import unittest
from datetime import datetime

import numpy as np
import pandas as pd

from zui.utils.model_specific_metrics_calculator import ModelSpecificMetricsCalculator


class TestModelSpecificMetricsCalculator(unittest.TestCase):
    """模型特定指标计算器测试类"""
    
    def setUp(self):
        """设置测试数据"""
        # 设置随机种子确保测试结果可重�?        np.random.seed(42)
        
        # 创建模拟预测数据
        dates = pd.date_range(start='2023-01-01', end='2023-12-31', freq='D')
        n_samples = len(dates)
        
        # 模拟预测vs实际数据
        actual_returns = np.random.normal(0.001, 0.02, n_samples)  # 日收益率
        predicted_returns = actual_returns + np.random.normal(0, 0.005, n_samples)  # 添加预测误差
        
        self.model_predictions = pd.DataFrame({
            'timestamp': dates,
            'predicted': predicted_returns,
            'actual': actual_returns
        })
        
        # 模拟实际收益数据
        portfolio_values = [100000]  # 初始资金
        for ret in actual_returns:
            portfolio_values.append(portfolio_values[-1] * (1 + ret))
        
        self.actual_returns = pd.DataFrame({
            'date': dates,
            'total_value': portfolio_values[1:],  # 去掉初始�?            'daily_return': actual_returns
        })
        
        # 模拟特征重要性数�?        self.feature_importance = {
            'price_momentum': 0.25,
            'volume_trend': 0.18,
            'rsi_indicator': 0.15,
            'macd_signal': 0.12,
            'bollinger_position': 0.10,
            'moving_average_cross': 0.08,
            'volatility_ratio': 0.07,
            'support_resistance': 0.05
        }
        
        # 模拟训练历史数据
        self.training_history = []
        epochs = 50
        for epoch in range(epochs):
            # 模拟训练过程中的指标变化
            base_train_loss = 0.5 * np.exp(-epoch / 20) + 0.1
            base_val_loss = base_train_loss + 0.05 + 0.02 * np.random.random()
            
            self.training_history.append({
                'epoch': epoch + 1,
                'train_loss': base_train_loss + 0.01 * np.random.random(),
                'val_loss': base_val_loss,
                'train_accuracy': min(0.95, 0.5 + 0.4 * (1 - np.exp(-epoch / 15))),
                'val_accuracy': min(0.90, 0.45 + 0.35 * (1 - np.exp(-epoch / 18)))
            })
        
        # 模拟置信度数�?        confidence_scores = np.random.beta(2, 2, n_samples) * 0.8 + 0.2  # 生成0.2-1.0的置信度
        self.model_confidence = pd.DataFrame({
            'timestamp': dates,
            'confidence_score': confidence_scores
        })
        
        # 初始化计算器
        self.calculator = ModelSpecificMetricsCalculator(
            model_predictions=self.model_predictions,
            actual_returns=self.actual_returns,
            feature_importance=self.feature_importance,
            training_history=self.training_history,
            model_confidence=self.model_confidence
        )
    
    def test_data_preprocessing(self):
        """测试数据预处理功�?""
        # 测试预测数据预处�?        self.assertIsInstance(self.calculator.model_predictions, pd.DataFrame)
        self.assertIn('predicted', self.calculator.model_predictions.columns)
        self.assertIn('actual', self.calculator.model_predictions.columns)
        
        # 测试特征重要性数�?        self.assertIsInstance(self.calculator.feature_importance, dict)
        self.assertGreater(len(self.calculator.feature_importance), 0)
        
        # 测试训练历史数据
        self.assertIsInstance(self.calculator.training_history, list)
        self.assertGreater(len(self.calculator.training_history), 0)
        
        # 测试置信度数�?        self.assertIsInstance(self.calculator.model_confidence, pd.DataFrame)
        self.assertIn('confidence_score', self.calculator.model_confidence.columns)
    
    def test_prediction_accuracy_analysis(self):
        """测试预测准确率分�?""
        accuracy_metrics = self.calculator.calculate_prediction_accuracy()
        
        # 验证返回的指标结�?        expected_keys = [
            'direction_accuracy', 'magnitude_accuracy', 'precision', 
            'recall', 'f1_score', 'mape', 'rmse'
        ]
        for key in expected_keys:
            self.assertIn(key, accuracy_metrics)
        
        # 验证指标值的合理�?        self.assertGreaterEqual(accuracy_metrics['direction_accuracy'], 0)
        self.assertLessEqual(accuracy_metrics['direction_accuracy'], 1)
        
        self.assertGreaterEqual(accuracy_metrics['magnitude_accuracy'], 0)
        self.assertLessEqual(accuracy_metrics['magnitude_accuracy'], 1)
        
        self.assertGreaterEqual(accuracy_metrics['precision'], 0)
        self.assertLessEqual(accuracy_metrics['precision'], 1)
        
        self.assertGreaterEqual(accuracy_metrics['recall'], 0)
        self.assertLessEqual(accuracy_metrics['recall'], 1)
        
        self.assertGreaterEqual(accuracy_metrics['f1_score'], 0)
        self.assertLessEqual(accuracy_metrics['f1_score'], 1)
        
        self.assertGreaterEqual(accuracy_metrics['mape'], 0)
        self.assertGreaterEqual(accuracy_metrics['rmse'], 0)
    
    def test_feature_importance_ranking(self):
        """测试特征重要性排�?""
        importance_metrics = self.calculator.calculate_feature_importance_ranking()
        
        # 验证返回的指标结�?        expected_keys = [
            'top_features', 'feature_count', 'importance_concentration',
            'importance_distribution'
        ]
        for key in expected_keys:
            self.assertIn(key, importance_metrics)
        
        # 验证�?0重要特征
        top_features = importance_metrics['top_features']
        self.assertIsInstance(top_features, list)
        self.assertLessEqual(len(top_features), 10)
        
        if top_features:
            # 验证特征按重要性降序排�?            importances = [feature['importance'] for feature in top_features]
            self.assertEqual(importances, sorted(importances, reverse=True))
            
            # 验证特征结构
            for feature in top_features:
                self.assertIn('name', feature)
                self.assertIn('importance', feature)
                self.assertGreaterEqual(feature['importance'], 0)
                self.assertLessEqual(feature['importance'], 1)
        
        # 验证特征数量
        self.assertEqual(importance_metrics['feature_count'], len(self.feature_importance))
        
        # 验证重要性集中度
        concentration = importance_metrics['importance_concentration']
        self.assertGreaterEqual(concentration, 0)
        self.assertLessEqual(concentration, 1)
        
        # 验证重要性分布统�?        distribution = importance_metrics['importance_distribution']
        self.assertIn('mean', distribution)
        self.assertIn('std', distribution)
        self.assertIn('min', distribution)
        self.assertIn('max', distribution)
    
    def test_overfitting_detection(self):
        """测试过拟合检测指�?""
        overfitting_metrics = self.calculator.calculate_overfitting_detection()
        
        # 验证返回的指标结�?        expected_keys = [
            'overfitting_score', 'training_validation_gap', 'early_stopping_epoch',
            'convergence_stability', 'overfitting_risk'
        ]
        for key in expected_keys:
            self.assertIn(key, overfitting_metrics)
        
        # 验证过拟合评�?        overfitting_score = overfitting_metrics['overfitting_score']
        self.assertGreaterEqual(overfitting_score, 0)
        self.assertLessEqual(overfitting_score, 1)
        
        # 验证训练验证差距
        gap = overfitting_metrics['training_validation_gap']
        self.assertGreaterEqual(gap, 0)
        
        # 验证早停轮次
        early_stop = overfitting_metrics['early_stopping_epoch']
        self.assertGreaterEqual(early_stop, 1)
        self.assertLessEqual(early_stop, len(self.training_history))
        
        # 验证收敛稳定�?        stability = overfitting_metrics['convergence_stability']
        self.assertGreaterEqual(stability, 0)
        self.assertLessEqual(stability, 1)
        
        # 验证风险等级
        risk_level = overfitting_metrics['overfitting_risk']
        valid_risks = ['minimal', 'low', 'medium', 'high']
        self.assertIn(risk_level, valid_risks)
    
    def test_model_confidence_distribution(self):
        """测试模型置信度分�?""
        confidence_metrics = self.calculator.calculate_model_confidence_distribution()
        
        # 验证返回的指标结�?        expected_keys = [
            'confidence_stats', 'confidence_distribution', 'high_confidence_ratio',
            'confidence_trend', 'calibration_score'
        ]
        for key in expected_keys:
            self.assertIn(key, confidence_metrics)
        
        # 验证置信度统�?        stats = confidence_metrics['confidence_stats']
        self.assertIn('mean', stats)
        self.assertIn('std', stats)
        self.assertIn('min', stats)
        self.assertIn('max', stats)
        
        # 验证置信度分�?        distribution = confidence_metrics['confidence_distribution']
        self.assertIn('very_high', distribution)
        self.assertIn('high', distribution)
        self.assertIn('medium', distribution)
        self.assertIn('low', distribution)
        self.assertIn('very_low', distribution)
        
        # 验证分布比例总和约为1
        total_ratio = sum(distribution.values())
        self.assertAlmostEqual(total_ratio, 1.0, places=2)
        
        # 验证高置信度比例
        high_conf_ratio = confidence_metrics['high_confidence_ratio']
        self.assertGreaterEqual(high_conf_ratio, 0)
        self.assertLessEqual(high_conf_ratio, 1)
        
        # 验证置信度趋�?        confidence_trend = confidence_metrics['confidence_trend']
        valid_trends = ['improving', 'declining', 'stable']
        self.assertIn(confidence_trend, valid_trends)
        
        # 验证校准评分
        calibration_score = confidence_metrics['calibration_score']
        self.assertGreaterEqual(calibration_score, 0)
        self.assertLessEqual(calibration_score, 1)
    
    def test_calculate_all_model_metrics(self):
        """测试计算所有模型指�?""
        all_metrics = self.calculator.calculate_all_model_metrics()
        
        # 验证返回的指标结�?        expected_keys = [
            'prediction_accuracy', 'feature_importance_ranking',
            'overfitting_detection', 'model_confidence_distribution'
        ]
        for key in expected_keys:
            self.assertIn(key, all_metrics)
        
        # 验证每个子指标都不为�?        for key in expected_keys:
            self.assertIsInstance(all_metrics[key], dict)
            self.assertGreater(len(all_metrics[key]), 0)
    
    def test_edge_cases(self):
        """测试边界情况"""
        # 测试空数�?        empty_calculator = ModelSpecificMetricsCalculator(
            model_predictions=pd.DataFrame(),
            actual_returns=pd.DataFrame(),
            feature_importance={},
            training_history=[],
            model_confidence=pd.DataFrame()
        )
        
        # 应该能正常处理空数据而不抛出异常
        try:
            accuracy_metrics = empty_calculator.calculate_prediction_accuracy()
            self.assertIsInstance(accuracy_metrics, dict)
            
            importance_metrics = empty_calculator.calculate_feature_importance_ranking()
            self.assertIsInstance(importance_metrics, dict)
            
            overfitting_metrics = empty_calculator.calculate_overfitting_detection()
            self.assertIsInstance(overfitting_metrics, dict)
            
            confidence_metrics = empty_calculator.calculate_model_confidence_distribution()
            self.assertIsInstance(confidence_metrics, dict)
            
        except Exception as e:
            self.fail(f"边界情况处理失败: {e}")
    
    def test_single_prediction_case(self):
        """测试单个预测的情�?""
        # 创建只有一个预测的数据
        single_prediction = pd.DataFrame({
            'timestamp': [datetime.now()],
            'predicted': [0.01],
            'actual': [0.015]
        })
        
        single_calculator = ModelSpecificMetricsCalculator(
            model_predictions=single_prediction,
            actual_returns=pd.DataFrame({'total_value': [100, 101.5]}),
            feature_importance={'feature1': 1.0},
            training_history=[{'epoch': 1, 'train_loss': 0.5, 'val_loss': 0.6}],
            model_confidence=pd.DataFrame({
                'timestamp': [datetime.now()],
                'confidence_score': [0.8]
            })
        )
        
        # 应该能处理单个预测的情况
        try:
            metrics = single_calculator.calculate_all_model_metrics()
            self.assertIsInstance(metrics, dict)
        except Exception as e:
            self.fail(f"单个预测情况处理失败: {e}")
    
    def test_perfect_predictions(self):
        """测试完美预测的情�?""
        # 创建完美预测数据（预测值等于实际值）
        dates = pd.date_range(start='2023-01-01', periods=10, freq='D')
        actual_values = np.random.normal(0.001, 0.02, 10)
        
        perfect_predictions = pd.DataFrame({
            'timestamp': dates,
            'predicted': actual_values,  # 完美预测
            'actual': actual_values
        })
        
        perfect_calculator = ModelSpecificMetricsCalculator(
            model_predictions=perfect_predictions,
            actual_returns=self.actual_returns.head(10),
            feature_importance=self.feature_importance,
            training_history=self.training_history[:10],
            model_confidence=self.model_confidence.head(10)
        )
        
        accuracy_metrics = perfect_calculator.calculate_prediction_accuracy()
        
        # 完美预测应该有很高的准确�?        self.assertGreaterEqual(accuracy_metrics['direction_accuracy'], 0.8)
        self.assertEqual(accuracy_metrics['mape'], 0.0)  # 完美预测MAPE应为0
        self.assertEqual(accuracy_metrics['rmse'], 0.0)  # 完美预测RMSE应为0


if __name__ == '__main__':
    unittest.main()
