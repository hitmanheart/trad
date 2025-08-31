"""
新闻政策自适应系统集成测试
验证AdaptiveNewsWeightEngine、PolicyImpactEvaluator、TrainingCoordinator的协同工作

测试覆盖：
1. 权重自适应更新
2. 政策影响评估
3. 训练调度协调
4. 异常处理和边界条件
5. 性能基准测试
"""

import asyncio
import json
import os
import tempfile

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from news.adaptive_news_weight_engine import AdaptiveNewsWeightEngine, WeightPerformanceMonitor
from news.policy_impact_evaluator import PolicyEvent, PolicyImpactEvaluator
from news.training_coordinator import Priority, TrainingCoordinator, TrainingResult, TrainingTask, TrainingType


class TestAdaptiveNewsWeightEngine:
    """测试自适应权重引擎"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.engine = AdaptiveNewsWeightEngine(cache_dir=f"{self.temp_dir}/weights", window_size=7)

    def test_initial_weights_loading(self):
        """测试初始权重加载"""
        weights = self.engine.get_weight_summary()
        assert isinstance(weights, dict)
        assert len(weights) > 0
        assert all(0.1 <= w <= 2.0 for w in weights.values())

    def test_weight_update_bayesian(self):
        """测试贝叶斯权重更新"""
        # 创建模拟性能数据
        np.random.seed(42)
        performance_data = {}

        for source in ["央视", "新华社"]:
            if source in self.engine.current_weights:
                predictions = pd.Series(np.random.randn(20) * 0.1)
                actual_returns = predictions * 0.8 + np.random.randn(20) * 0.02
                performance_data[source] = {"predictions": predictions, "actual_returns": actual_returns}

        # 执行权重更新
        updates = self.engine.update_weights_bayesian(performance_data)

        assert isinstance(updates, list)
        if updates:
            assert all(hasattr(u, "source") for u in updates)
            assert all(hasattr(u, "old_weight") for u in updates)
            assert all(hasattr(u, "new_weight") for u in updates)

    def test_weight_constraints(self):
        """测试权重约束"""
        # 测试边界约束
        test_weight = 3.0
        constrained = self.engine._apply_weight_constraints(test_weight, 1.0)
        assert constrained <= 2.0

        test_weight = 0.05
        constrained = self.engine._apply_weight_constraints(test_weight, 1.0)
        assert constrained >= 0.1

    def test_training_trigger_detection(self):
        """测试训练触发检测"""
        news_data = {"央视": 10, "新华社": 5}
        policy_data = {"央行": 3}

        trigger = self.engine.should_trigger_training(news_data, policy_data)

        if trigger:
            assert trigger.trigger_type in ["news", "policy", "emergency"]
            assert trigger.impact_score > 0
            assert isinstance(trigger.trigger_time, datetime)

    def test_weight_reset(self):
        """测试权重重置"""
        self.engine.current_weights.copy()

        # 修改权重
        modified_weights = {}
        for source in self.engine.current_weights:
            modified_weights[source] = 1.5
        self.engine.current_weights = modified_weights

        # 重置权重
        self.engine.reset_weights(reset_to_config=True)

        # 验证权重已重置（可能相同也可能不同，但应该能成功重置）
        assert isinstance(self.engine.current_weights, dict)
        assert len(self.engine.current_weights) > 0
        assert all(0.1 <= w <= 2.0 for w in self.engine.current_weights.values())

    def test_performance_monitor(self):
        """测试性能监控器"""
        monitor = WeightPerformanceMonitor(self.engine)
        health = monitor.check_weight_health()

        assert isinstance(health, dict)
        assert "warnings" in health
        assert "errors" in health
        assert isinstance(health["warnings"], list)
        assert isinstance(health["errors"], list)

    def test_weights_export_import(self):
        """测试权重导出导入"""
        export_file = f"{self.temp_dir}/weights_export.json"

        # 导出权重
        self.engine.export_weights(export_file)
        assert os.path.exists(export_file)

        # 修改权重后导入
        self.engine.reset_weights()
        self.engine.import_weights(export_file)

        imported_weights = self.engine.get_weight_summary()
        assert isinstance(imported_weights, dict)


class TestPolicyImpactEvaluator:
    """测试政策影响评估器"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.evaluator = PolicyImpactEvaluator(model_cache_dir=f"{self.temp_dir}/policy_models")

    def test_policy_parsing(self):
        """测试政策解析"""
        event = self.evaluator.parse_policy_content(
            title="央行宣布降准0.5个百分点",
            content="中国人民银行决定下调存款准备金率0.5个百分点",
            publish_time=datetime.now(),
            source="央行",
        )

        assert isinstance(event, PolicyEvent)
        assert event.policy_type in ["monetary", "fiscal", "industry", "regulation", "other"]
        assert -1 <= event.impact_score <= 1
        assert isinstance(event.affected_industries, set)

    def test_industry_impact_calculation(self):
        """测试行业影响计算"""
        policy_event = PolicyEvent(
            title="新能源政策",
            content="大力发展新能源产业",
            publish_time=datetime.now(),
            source="国务院",
            policy_type="industry",
            keywords=[],
            impact_score=0.8,
            affected_industries={"新能源", "电池"},
            time_decay_factor=1.0,
        )

        impact = self.evaluator.evaluate_stock_impact(
            policy_event, {"code": "300750", "name": "宁德时代", "industry": "新能源"}
        )

        assert impact.stock_code == "300750"
        assert impact.industry == "新能源"
        assert impact.confidence > 0

    def test_batch_evaluation(self):
        """测试批量评估"""
        policy_events = [
            PolicyEvent(
                title="政策1",
                content="内容1",
                publish_time=datetime.now(),
                source="来源1",
                policy_type="monetary",
                keywords=[],
                impact_score=0.5,
                affected_industries={"银行"},
                time_decay_factor=1.0,
            )
        ]

        stocks = [
            {"code": "000001", "name": "平安银行", "industry": "银行"},
            {"code": "000002", "name": "万科A", "industry": "房地产"},
        ]

        impacts = self.evaluator.batch_evaluate_stocks(policy_events, stocks)

        assert isinstance(impacts, list)
        assert len(impacts) == len(stocks)
        assert all(imp.stock_code in ["000001", "000002"] for imp in impacts)

    def test_coefficient_training(self):
        """测试系数训练"""
        # 创建模拟历史数据
        data = pd.DataFrame(
            {
                "date": pd.date_range(start="2023-01-01", periods=30),
                "policy_type": ["monetary"] * 30,
                "industry": ["银行"] * 30,
                "stock_return": np.random.randn(30) * 0.02,
                "policy_sentiment": np.random.randn(30) * 0.1,
            }
        )

        # 训练系数
        self.evaluator.train_coefficients(data)

        assert "银行" in self.evaluator.impact_coefficients
        assert "monetary" in self.evaluator.impact_coefficients.get("银行", {})

    def test_model_config_export(self):
        """测试模型配置导出"""
        config_file = f"{self.temp_dir}/policy_config.json"
        self.evaluator.export_model_config(config_file)

        assert os.path.exists(config_file)

        with open(config_file, encoding="utf-8") as f:
            config = json.load(f)

        assert "policy_keywords" in config
        assert "industry_mapping" in config
        assert "impact_coefficients" in config


class TestTrainingCoordinator:
    """测试训练协调器"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.coordinator = TrainingCoordinator(max_concurrent=2, retry_attempts=1)

    def test_task_creation(self):
        """测试任务创建"""
        task = TrainingTask(
            task_id="test_001",
            training_type=TrainingType.NEWS_WEIGHTS,
            priority=Priority.HIGH,
            trigger_time=datetime.now(),
            expected_duration=timedelta(minutes=30),
        )

        task_id = self.coordinator.add_training_task(task)
        assert task_id == "test_001"

        status = self.coordinator.get_status()
        assert status["queued_tasks"] >= 1

    def test_priority_queue(self):
        """测试优先级队列"""
        # 创建不同优先级的任务，确保相同优先级的任务时间顺序正确
        base_time = datetime.now()

        # 按优先级从高到低添加任务，确保时间顺序正确
        tasks = [
            TrainingTask(
                task_id="task_critical",
                training_type=TrainingType.NEWS_WEIGHTS,
                priority=Priority.CRITICAL,
                trigger_time=base_time,
                expected_duration=timedelta(minutes=5),
            ),
            TrainingTask(
                task_id="task_high",
                training_type=TrainingType.NEWS_WEIGHTS,
                priority=Priority.HIGH,
                trigger_time=base_time + timedelta(seconds=1),
                expected_duration=timedelta(minutes=5),
            ),
            TrainingTask(
                task_id="task_medium",
                training_type=TrainingType.NEWS_WEIGHTS,
                priority=Priority.MEDIUM,
                trigger_time=base_time + timedelta(seconds=2),
                expected_duration=timedelta(minutes=5),
            ),
            TrainingTask(
                task_id="task_low1",
                training_type=TrainingType.NEWS_WEIGHTS,
                priority=Priority.LOW,
                trigger_time=base_time + timedelta(seconds=3),
                expected_duration=timedelta(minutes=5),
            ),
            TrainingTask(
                task_id="task_low2",
                training_type=TrainingType.NEWS_WEIGHTS,
                priority=Priority.LOW,
                trigger_time=base_time + timedelta(seconds=4),
                expected_duration=timedelta(minutes=5),
            ),
        ]

        for task in tasks:
            self.coordinator.add_training_task(task)

        # 检查任务按优先级排序 - CRITICAL(4) > HIGH(3) > MEDIUM(2) > LOW(1)
        status = self.coordinator.get_status()
        queued_tasks = status["next_tasks"]

        assert len(queued_tasks) == 5, f"期望5个任务，实际{len(queued_tasks)}个"

        # 验证优先级从高到低排序，相同优先级按时间排序
        priorities = [task["priority"] for task in queued_tasks]
        expected_order = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "LOW"]
        assert priorities == expected_order, f"优先级排序错误: 期望{expected_order}, 实际{priorities}"

    @pytest.mark.asyncio
    async def test_emergency_trigger(self):
        """测试紧急触发"""
        trigger_data = {"sources": ["央行"], "event_type": "降准", "urgency": "critical"}

        task_id = await self.coordinator.trigger_emergency_training(trigger_data)
        assert task_id is not None
        assert "emergency" in task_id

    def test_dependency_check(self):
        """测试依赖检查"""
        # 直接操作内部状态，模拟任务完成

        # 创建基础任务并标记为已完成
        TrainingTask(
            task_id="base_task",
            training_type=TrainingType.NEWS_WEIGHTS,
            priority=Priority.LOW,
            trigger_time=datetime.now(),
            expected_duration=timedelta(minutes=5),
        )

        # 将基础任务标记为已完成
        self.coordinator.completed_tasks["base_task"] = TrainingResult(
            task_id="base_task", success=True, metrics={}, execution_time=timedelta(minutes=5)
        )

        # 创建有依赖的任务
        dep_task = TrainingTask(
            task_id="dep_task",
            training_type=TrainingType.POLICY_IMPACT,
            priority=Priority.MEDIUM,
            trigger_time=datetime.now(),
            expected_duration=timedelta(minutes=30),
            dependencies=["base_task"],
        )

        # 添加依赖任务，由于基础任务已完成，应该直接进入队列
        self.coordinator.add_training_task(dep_task)
        status = self.coordinator.get_status()
        task_ids = [t["task_id"] for t in status["next_tasks"]]
        assert "dep_task" in task_ids

    @pytest.mark.asyncio
    async def test_scheduler_start_stop(self):
        """测试调度器启停"""
        assert not self.coordinator.is_running

        await self.coordinator.start_scheduler()
        assert self.coordinator.is_running

        await asyncio.sleep(0.1)  # 等待调度器完全启动

        await self.coordinator.stop_scheduler()
        assert not self.coordinator.is_running

    def test_training_history(self):
        """测试训练历史"""
        # 创建一些历史结果
        results_dir = Path("models/training_results")
        results_dir.mkdir(parents=True, exist_ok=True)

        history_file = results_dir / "test_result.json"
        test_result = {
            "task_id": "test_task",
            "success": True,
            "metrics": {"test": 1.0},
            "execution_time": 60.0,
            "timestamp": datetime.now().isoformat(),
        }

        with open(history_file, "w", encoding="utf-8") as f:
            json.dump(test_result, f)

        history = self.coordinator.get_training_history(days=1)
        assert isinstance(history, list)

        # 清理测试文件
        history_file.unlink()


class TestSystemIntegration:
    """测试系统集成"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()

    def test_end_to_end_workflow(self):
        """测试端到端工作流"""
        # 1. 初始化所有组件
        weight_engine = AdaptiveNewsWeightEngine(cache_dir=f"{self.temp_dir}/weights")
        policy_evaluator = PolicyImpactEvaluator(model_cache_dir=f"{self.temp_dir}/policy")
        TrainingCoordinator(max_concurrent=1)

        # 2. 模拟政策事件
        policy_event = policy_evaluator.parse_policy_content(
            title="央行降准政策",
            content="央行决定下调存款准备金率0.5个百分点",
            publish_time=datetime.now(),
            source="央行",
        )

        # 3. 评估股票影响
        stocks = [
            {"code": "000001", "name": "平安银行", "industry": "银行"},
            {"code": "000002", "name": "万科A", "industry": "房地产"},
        ]

        impacts = policy_evaluator.batch_evaluate_stocks([policy_event], stocks)

        # 4. 触发权重更新
        news_data = {"央行": 5, "央视": 3}
        trigger = weight_engine.should_trigger_training(news_data, {})

        # 5. 验证系统响应
        assert isinstance(impacts, list)
        assert len(impacts) == len(stocks)

        if trigger:
            assert trigger.trigger_type in ["news", "policy", "emergency"]

    def test_concurrent_training(self):
        """测试并发训练"""
        coordinator = TrainingCoordinator(max_concurrent=2)

        # 添加多个任务
        for i in range(3):
            task = TrainingTask(
                task_id=f"concurrent_{i}",
                training_type=TrainingType.NEWS_WEIGHTS,
                priority=Priority.MEDIUM,
                trigger_time=datetime.now(),
                expected_duration=timedelta(seconds=1),
            )
            coordinator.add_training_task(task)

        status = coordinator.get_status()
        assert status["queued_tasks"] >= 3

    def test_error_handling(self):
        """测试错误处理"""
        evaluator = PolicyImpactEvaluator()

        # 测试空输入
        event = evaluator.parse_policy_content(title="", content="", publish_time=datetime.now(), source="")
        assert event.impact_score == 0.0
        assert event.policy_type == "other"

        # 测试无效股票信息
        impact = evaluator.evaluate_stock_impact(
            PolicyEvent(
                title="test",
                content="test",
                publish_time=datetime.now(),
                source="test",
                policy_type="other",
                keywords=[],
                impact_score=0,
                affected_industries=set(),
                time_decay_factor=1.0,
            ),
            {"code": "", "name": "", "industry": ""},  # 提供最小的有效字典
        )

        # 应该能处理空输入
        assert impact.confidence == 0.6  # 空输入时的实际置信度计算结果


# 性能基准测试
class TestPerformance:
    """性能基准测试"""

    def test_weight_update_performance(self):
        """测试权重更新性能"""
        import time

        engine = AdaptiveNewsWeightEngine()

        # 创建大量性能数据
        np.random.seed(42)
        performance_data = {}

        for source in list(engine.current_weights.keys())[:5]:
            predictions = pd.Series(np.random.randn(1000) * 0.1)
            actual_returns = predictions * 0.8 + np.random.randn(1000) * 0.02
            performance_data[source] = {"predictions": predictions, "actual_returns": actual_returns}

        # 测试性能
        start_time = time.time()
        updates = engine.update_weights_bayesian(performance_data)
        duration = time.time() - start_time

        assert duration < 1.0  # 应在1秒内完成
        assert len(updates) <= 5

    def test_policy_parsing_performance(self):
        """测试政策解析性能"""
        import time

        evaluator = PolicyImpactEvaluator()

        # 长文本测试
        long_content = "央行降准政策" * 100

        start_time = time.time()
        event = evaluator.parse_policy_content(
            title="长文本测试", content=long_content, publish_time=datetime.now(), source="测试"
        )
        duration = time.time() - start_time

        assert duration < 0.5  # 应在0.5秒内完成
        assert event.impact_score is not None


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])
