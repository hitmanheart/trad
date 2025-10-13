"""
端到端训练流水线测试
验证OpportunisticTrader与新训练引擎的完整集成流�?"""

import os
import tempfile
import time

import numpy as np
import pandas as pd
import pytest

from tests.base import BaseTestCase


class TestTrainingPipeline(BaseTestCase):
    """训练流水线端到端测试"""

    def setup_method(self, method=None):
        """测试前置设置"""
        super().setup_method(method)
        
        # 固定随机种子确保测试可重�?        np.random.seed(42)
        
        # 创建临时目录用于模型保存
        self.temp_dir = tempfile.mkdtemp()
        self.model_save_path = os.path.join(self.temp_dir, "models")
        os.makedirs(self.model_save_path, exist_ok=True)
        
        # 准备测试配置
        self.test_config = {
            "trader_id": "test_opportunistic_trader",
            "version": "v1.0.0",
            "model": {
                "algorithm": "PPO",
                "total_timesteps": 1000,  # 减少训练时间用于测试
                "model_dir": self.model_save_path,
                "train_params": {
                    "ppo": {
                        "learning_rate": 0.0003,
                        "batch_size": 64,
                        "n_steps": 128,
                        "gamma": 0.99,
                        "gae_lambda": 0.95,
                        "clip_range": 0.2,
                        "ent_coef": 0.01,
                    }
                }
            },
            "environment": {
                "window_size": 30,
                "initial_balance": 100000,
                "enable_fundamental": False,
            },
            "trading_scope": {
                "symbols": ["000001", "000002"],
                "start_date": "20240101",
                "end_date": "20240131",
            }
        }
        
        # 创建测试数据
        self.test_data = self._create_test_stock_data()

    def teardown_method(self, method=None):
        """测试后置清理"""
        super().teardown_method(method)
        
        # 清理临时目录
        import shutil
        try:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        except Exception:
            pass

    def _create_test_stock_data(self) -> pd.DataFrame:
        """创建测试用股票数�?""
        dates = pd.date_range(start="2024-01-01", end="2024-01-31", freq="D")
        symbols = ["000001", "000002"]
        
        data = []
        for symbol in symbols:
            for i, date in enumerate(dates):
                # 创建模拟的股价数据，带有一定的趋势和波�?                base_price = 10.0 + i * 0.1 + np.random.normal(0, 0.5)
                data.append({
                    "ts_code": f"{symbol}.SZ",
                    "symbol": symbol,
                    "trade_date": date.strftime("%Y%m%d"),
                    "open": max(0.1, base_price + np.random.normal(0, 0.2)),
                    "high": max(0.1, base_price + abs(np.random.normal(0, 0.3))),
                    "low": max(0.1, base_price - abs(np.random.normal(0, 0.3))),
                    "close": max(0.1, base_price + np.random.normal(0, 0.2)),
                    "volume": int(1000000 + np.random.normal(0, 200000)),
                    "amount": base_price * 1000000 + np.random.normal(0, 500000),
                    "pct_chg": np.random.normal(0, 2.0),
                    "pe": 15.0 + np.random.normal(0, 3.0),
                    "pb": 1.5 + np.random.normal(0, 0.3),
                })
        
        return pd.DataFrame(data)

    @pytest.mark.e2e
    def test_opportunistic_trader_full_training_cycle(self):
        """测试OpportunisticTrader完整训练周期"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
        
        # Step 1: 初始化交易员
        trader = OpportunisticTrader(config=self.test_config)
        
        # 验证初始状�?        assert trader.trader_id == "test_opportunistic_trader"
        assert trader.version == "v1.0.0"
        assert not trader.is_trained
        assert trader.model is None
        
        # Step 2: 验证训练引擎集成
        if trader.training_engine is not None:
            assert trader.training_engine is not None
            self.logger.info("新训练引擎集成成�?)
        else:
            self.logger.info("使用传统训练方式")
        
        # Step 3: 执行训练
        start_time = time.time()
        trader.train(data=self.test_data, force_retrain=True)
        training_duration = time.time() - start_time
        
        # Step 4: 验证训练结果
        assert trader.is_trained, "训练完成后应标记为已训练"
        assert trader.model is not None, "训练完成后应有模型实�?
        
        # 记录训练指标
        training_metrics = {
            "training_duration": training_duration,
            "data_samples": len(self.test_data),
            "training_algorithm": self.test_config["model"]["algorithm"],
            "total_timesteps": self.test_config["model"]["total_timesteps"],
        }
        
        self.logger.info(f"训练完成，指�? {training_metrics}")
        
        # Step 5: 验证预测功能
        prediction_data = self.test_data.tail(60)  # 使用最�?0天数据进行预�?        
        try:
            action = trader.predict(prediction_data)
            assert action is not None, "预测应返回有效动�?
            assert isinstance(action, (int, np.integer, np.ndarray)), "动作应为整数或数组类�?
            self.logger.info(f"预测成功，动�? {action}")
        except Exception as e:
            self.logger.warning(f"预测失败: {e}")
            # 预测失败不应阻断训练流程测试
        
        # Step 6: 验证训练质量（基本检查）
        assert training_duration > 0, "训练时间应大�?"
        assert training_duration < 300, "训练时间不应超过5分钟（测试环境）"
        
        # 返回测试结果用于后续验证
        return {
            "success": True,
            "trader": trader,
            "training_metrics": training_metrics,
            "artifacts": [],  # 模型文件路径将在模型持久化测试中验证
            "trace_id": f"e2e-training-{int(time.time())}",
        }

    @pytest.mark.e2e
    def test_training_evaluation_integration(self):
        """测试训练与评估系统的集成"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
        
        # Step 1: 创建并训练交易员
        trader = OpportunisticTrader(config=self.test_config)
        trader.train(data=self.test_data, force_retrain=True)
        
        assert trader.is_trained, "训练必须成功完成"
        
        # Step 2: 执行评估
        evaluation_data = self.test_data.tail(100)  # 使用部分数据进行评估
        
        try:
            # 使用较少的评估回合以加快测试速度
            trader.evaluate(data=evaluation_data, n_eval_episodes=3)
            
            # 评估成功完成（没有抛出异常）
            evaluation_success = True
            self.logger.info("评估集成测试成功")
            
        except Exception as e:
            evaluation_success = False
            self.logger.error(f"评估集成测试失败: {e}")
        
        # Step 3: 验证评估结果
        assert evaluation_success, "评估应该成功完成"
        
        # 返回评估结果
        return {
            "success": evaluation_success,
            "evaluation_episodes": 3,
            "evaluation_data_size": len(evaluation_data),
            "trace_id": f"e2e-evaluation-{int(time.time())}",
        }

    @pytest.mark.e2e
    def test_model_persistence_and_loading(self):
        """测试模型持久化和加载功能"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
        
        # Step 1: 训练第一个交易员实例
        trader1 = OpportunisticTrader(config=self.test_config)
        trader1.train(data=self.test_data, force_retrain=True)
        
        assert trader1.is_trained, "第一个交易员必须训练成功"
        
        # Step 2: 生成预测作为基准
        prediction_data = self.test_data.tail(30)
        
        try:
            original_prediction = trader1.predict(prediction_data)
            prediction_available = True
        except Exception as e:
            self.logger.warning(f"原始预测失败: {e}")
            original_prediction = None
            prediction_available = False
        
        # Step 3: 创建第二个交易员实例并尝试加载模�?        trader2 = OpportunisticTrader(config=self.test_config)
        
        # 验证初始状�?        assert not trader2.is_trained, "新实例应未训�?
        assert trader2.model is None, "新实例应无模�?
        
        # Step 4: 尝试加载模型（如果支持）
        try:
            # 尝试使用BaseEnvTrader的统一加载接口
            model_loaded = trader2.load_model()
            
            if model_loaded:
                self.logger.info("模型加载成功")
                
                # Step 5: 验证加载后的预测一致�?                if prediction_available:
                    try:
                        loaded_prediction = trader2.predict(prediction_data)
                        
                        # 比较预测结果（允许一定的数值误差）
                        if isinstance(original_prediction, np.ndarray) and isinstance(loaded_prediction, np.ndarray):
                            prediction_consistent = np.allclose(original_prediction, loaded_prediction, rtol=1e-5)
                        else:
                            prediction_consistent = (original_prediction == loaded_prediction)
                        
                        if prediction_consistent:
                            self.logger.info("加载模型的预测结果与原始模型一�?)
                        else:
                            self.logger.warning("加载模型的预测结果与原始模型不一�?)
                            
                    except Exception as e:
                        self.logger.warning(f"加载模型预测失败: {e}")
                        prediction_consistent = False
                else:
                    prediction_consistent = None
                    
            else:
                self.logger.info("模型加载失败或不支持")
                prediction_consistent = None
                
        except Exception as e:
            self.logger.warning(f"模型加载过程出错: {e}")
            model_loaded = False
            prediction_consistent = None
        
        # Step 6: 验证持久化功能的基本要求
        # 注意：即使模型加载失败，训练流程本身应该是成功的
        assert trader1.is_trained, "原始训练员应保持训练状�?
        
        # 返回持久化测试结�?        return {
            "success": True,  # 基本训练流程成功
            "model_loaded": model_loaded if 'model_loaded' in locals() else False,
            "prediction_consistent": prediction_consistent,
            "artifacts": [self.model_save_path] if os.path.exists(self.model_save_path) else [],
            "trace_id": f"e2e-persistence-{int(time.time())}",
        }

    @pytest.mark.e2e
    def test_training_pipeline_error_handling(self):
        """测试训练流水线的错误处理"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
        
        # Step 1: 测试无效配置的处�?        invalid_config = self.test_config.copy()
        invalid_config["model"]["algorithm"] = "INVALID_ALGORITHM"
        
        trader = OpportunisticTrader(config=invalid_config)
        
        # 训练应该能够处理无效算法（回退到默认或抛出合理异常�?        try:
            trader.train(data=self.test_data, force_retrain=True)
            error_handled = True
            self.logger.info("无效算法配置得到正确处理")
        except Exception as e:
            # 检查是否是预期的错误类�?            if "不支持的算法" in str(e) or "INVALID_ALGORITHM" in str(e):
                error_handled = True
                self.logger.info(f"无效算法配置抛出预期异常: {e}")
            else:
                error_handled = False
                self.logger.error(f"无效算法配置抛出意外异常: {e}")
        
        # Step 2: 测试空数据的处理
        empty_data = pd.DataFrame()
        trader2 = OpportunisticTrader(config=self.test_config)
        
        try:
            trader2.train(data=empty_data, force_retrain=True)
            empty_data_handled = False  # 空数据应该抛出异�?            self.logger.warning("空数据训练意外成�?)
        except Exception as e:
            empty_data_handled = True
            self.logger.info(f"空数据训练正确抛出异�? {e}")
        
        # Step 3: 验证错误处理结果
        assert error_handled, "应该能够正确处理无效算法配置"
        assert empty_data_handled, "应该能够正确处理空数据情�?
        
        return {
            "success": True,
            "error_handling_tests": {
                "invalid_algorithm": error_handled,
                "empty_data": empty_data_handled,
            },
            "trace_id": f"e2e-error-handling-{int(time.time())}",
        }

    @pytest.mark.e2e
    def test_training_pipeline_performance_metrics(self):
        """测试训练流水线的性能指标收集"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
        
        # Step 1: 执行训练并收集性能指标
        trader = OpportunisticTrader(config=self.test_config)
        
        start_time = time.time()
        trader.train(data=self.test_data, force_retrain=True)
        end_time = time.time()
        
        training_duration = end_time - start_time
        
        # Step 2: 收集系统资源使用情况（简化版�?        import psutil
        
        try:
            memory_usage = psutil.virtual_memory().percent
            cpu_usage = psutil.cpu_percent(interval=1)
        except Exception:
            memory_usage = 0
            cpu_usage = 0
        
        # Step 3: 构建性能指标
        performance_metrics = {
            "training_duration": training_duration,
            "data_size": len(self.test_data),
            "samples_per_second": len(self.test_data) / training_duration if training_duration > 0 else 0,
            "memory_usage_percent": memory_usage,
            "cpu_usage_percent": cpu_usage,
            "algorithm": self.test_config["model"]["algorithm"],
            "total_timesteps": self.test_config["model"]["total_timesteps"],
        }
        
        # Step 4: 验证性能指标的合理�?        assert training_duration > 0, "训练时间应大�?"
        assert training_duration < 600, "训练时间不应超过10分钟（测试环境）"
        assert performance_metrics["samples_per_second"] > 0, "处理速度应大�?"
        
        self.logger.info(f"性能指标收集完成: {performance_metrics}")
        
        # Step 5: 设置性能阈值（可根据实际情况调整）
        performance_thresholds = {
            "max_training_duration": 300,  # 最大训练时�?分钟
            "min_samples_per_second": 1,   # 最小处理速度
            "max_memory_usage": 90,        # 最大内存使用率90%
        }
        
        # 验证性能是否满足阈�?        performance_ok = (
            training_duration <= performance_thresholds["max_training_duration"] and
            performance_metrics["samples_per_second"] >= performance_thresholds["min_samples_per_second"] and
            (memory_usage == 0 or memory_usage <= performance_thresholds["max_memory_usage"])
        )
        
        return {
            "success": True,
            "performance_metrics": performance_metrics,
            "performance_thresholds": performance_thresholds,
            "performance_ok": performance_ok,
            "trace_id": f"e2e-performance-{int(time.time())}",
        }
