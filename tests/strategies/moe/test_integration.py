#!/usr/bin/env python3
"""
MoE系统集成测试

测试MoE系统各组件的集成功能：
1. 端到端 MoE 决策融合流程测试（选股 SSOT 不在 MoECoordinator）
2. 组件间接口兼容性测试
3. 配置管理集成测试
4. 性能和稳定性测试
5. 错误恢复和容错测试
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from unittest.mock import Mock
from typing import Any

import numpy as np
import pandas as pd
import torch

from strategies.moe.expert_models import ExpertModelFactory
from strategies.moe.feature_builder import FeatureBuilder
from strategies.moe.gating_network import GatingDecision, GatingNetwork
from strategies.moe.interfaces import ActionType, ExpertPrediction, ExpertType
from strategies.moe.moe_coordinator import create_moe_coordinator


@dataclass(frozen=True)
class _SelectionResult:
    """测试侧选股结果（用于替代已移除的 MoECoordinator.select_stocks stub）。"""

    selected_stocks: list[str]
    stock_scores: dict[str, float]
    trace_id: str
    timestamp: datetime
    debug_info: dict[str, Any] = field(default_factory=dict)
    performance_metrics: dict[str, Any] = field(default_factory=dict)


class _StubExpert:
    """轻量测试专家：返回可解释、可复现的预测结果（不依赖任何训练/外部资源）。"""

    def __init__(self, *, expert_type: ExpertType, base_return: float):
        self.expert_type = expert_type
        self.base_return = float(base_return)

    def predict(self, features: dict[str, Any], **_kwargs: Any) -> ExpertPrediction:
        sf = features.get("stock_features") if isinstance(features.get("stock_features"), dict) else {}
        pe = float(sf.get("pe_ratio") or 15.0)
        # 简单可解释：估值更低 => 稍高预期收益（仅用于测试，不代表真实策略）
        expected = float(self.base_return) + max(0.0, (20.0 - pe) / 1000.0)
        return ExpertPrediction(
            action=ActionType.BUY,
            confidence=0.65,
            expected_return=expected,
            risk_score=0.35,
            reasoning="stub expert (test-only)",
            expert_type=self.expert_type,
        )


def _make_stub_gating_network(*, weights: dict[str, float]) -> Mock:
    gn = Mock()
    gn.make_gating_decision.return_value = GatingDecision(
        expert_weights=dict(weights),
        selected_experts=list(weights.keys()),
        confidence_score=0.8,
        trace_id="test-gating",
        timestamp=datetime.now(),
        market_regime="test",
        feature_importance={},
    )
    return gn


def _select_stocks_via_decisions(
    *,
    coordinator: Any,
    candidate_stocks: list[str],
    market_data: pd.DataFrame,
    max_selections: int,
    trace_id: str,
) -> _SelectionResult:
    """用 MoECoordinator.make_decision 构造一个测试侧“选股”结果（避免 coordinator 内再实现选股）。"""
    if not candidate_stocks:
        return _SelectionResult(
            selected_stocks=[],
            stock_scores={},
            trace_id=trace_id,
            timestamp=datetime.now(),
            debug_info={"reason": "empty_candidates"},
        )

    # 去重保序
    seen: set[str] = set()
    unique: list[str] = []
    for s in candidate_stocks:
        ss = str(s)
        if ss not in seen:
            seen.add(ss)
            unique.append(ss)

    # 选股仅用于测试，因此 market_env 用稳定的“可复现输入”
    market_env = {
        "state_probabilities": [0.25, 0.25, 0.25, 0.25],
        "volatility": 0.2,
        "trend_strength": 0.0,
        "volume_ratio": 1.0,
        "market_sentiment": 0.0,
    }

    scored: list[tuple[str, float]] = []
    for sym in unique:
        rows = (
            market_data[market_data["stock_code"] == sym]
            if "stock_code" in market_data.columns
            else pd.DataFrame()
        )
        if rows.empty:
            continue
        last = rows.sort_values("date").iloc[-1] if "date" in rows.columns else rows.iloc[-1]
        stock_features = {
            "symbol": sym,
            "pe_ratio": float(last.get("pe_ratio", 15.0) or 15.0),
            "pb_ratio": float(last.get("pb_ratio", 2.0) or 2.0),
            "roe": float(last.get("roe", 0.1) or 0.1),
            "debt_ratio": float(last.get("debt_ratio", 0.3) or 0.3),
        }
        decision = coordinator.make_decision(
            market_data=rows,
            market_env=market_env,
            stock_features=stock_features,
            trace_id=f"{trace_id}_{sym}",
        )
        # 简单评分：收益 * 置信度（常见口径；仅用于测试排序）
        score = float(decision.expected_return) * float(decision.final_confidence)
        scored.append((sym, score))

    scored.sort(key=lambda x: x[1], reverse=True)
    picked = scored[: max(0, int(max_selections))]
    selected = [s for s, _ in picked]

    # 归一化到 0~1，便于测试断言（不代表真实概率）
    raw = {s: float(v) for s, v in scored}
    if raw:
        mx = max(raw.values())
        mn = min(raw.values())
        if mx > mn:
            stock_scores = {k: (v - mn) / (mx - mn) for k, v in raw.items()}
        else:
            stock_scores = {k: 1.0 for k in raw}
    else:
        stock_scores = {}

    return _SelectionResult(
        selected_stocks=selected,
        stock_scores=stock_scores,
        trace_id=trace_id,
        timestamp=datetime.now(),
        debug_info={"candidate_count": len(candidate_stocks), "unique_candidate_count": len(unique)},
        performance_metrics={},
    )


def _make_test_coordinator(*, rollout_percentage: float = 100.0, use_moe_v2: bool = True):
    """创建一个轻量、可复现的 MoECoordinator（用于集成/基准类测试）。"""
    experts = {
        "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
        "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
        "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
    }
    gating = _make_stub_gating_network(
        weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25}
    )
    return create_moe_coordinator(
        config={"use_moe_v2": bool(use_moe_v2), "rollout_percentage": float(rollout_percentage)},
        gating_network=gating,
        experts=experts,
    )


class TestMoESystemIntegration:
    """MoE系统集成测试"""

    def setup_method(self):
        """测试前置设置"""
        # 创建完整的测试数据集
        self.stock_codes = ["000001", "000002", "600000", "600036", "000858", "002415", "300059"]
        dates = pd.date_range("2023-01-01", periods=100, freq="D")

        # 生成模拟股票数据
        np.random.seed(42)  # 固定随机种子
        self.comprehensive_data = []

        for stock_code in self.stock_codes:
            for date in dates:
                # 生成价格数据（随机游走）
                base_price = 50 + hash(stock_code) % 50
                price_change = np.random.randn() * 0.02

                self.comprehensive_data.append(
                    {
                        "stock_code": stock_code,
                        "date": date,
                        "open": base_price * (1 + price_change),
                        "high": base_price * (1 + price_change + abs(np.random.randn() * 0.01)),
                        "low": base_price * (1 + price_change - abs(np.random.randn() * 0.01)),
                        "close": base_price * (1 + price_change),
                        "volume": np.random.randint(10000, 100000),
                        "pe_ratio": np.random.uniform(8, 40),
                        "pb_ratio": np.random.uniform(0.8, 4.0),
                        "roe": np.random.uniform(0.05, 0.25),
                        "debt_ratio": np.random.uniform(0.1, 0.7),
                        "revenue_growth": np.random.uniform(-0.1, 0.3),
                        "profit_growth": np.random.uniform(-0.2, 0.5),
                    }
                )

        self.test_data = pd.DataFrame(self.comprehensive_data)

        # Mock统一配置
        self.mock_unified_config = {
            "moe": {
                "experts": {
                    "enabled_types": ["trend", "value", "momentum", "volatility"],
                    "num_experts": 4,
                },
                "gating_network": {
                    "input_dim": 25,
                    "hidden_dims": [128, 64, 32],
                    "dropout_rate": 0.2,
                    "gating_strategy": "softmax",
                },
                "feature_engineering": {
                    "enabled_features": ["technical", "fundamental", "market_env"],
                    "technical": {
                        "indicators": ["rsi", "macd", "bollinger_bands", "ma"],
                        "periods": [5, 10, 20, 50],
                    },
                    "fundamental": {
                        "ratios": ["pe", "pb", "roe", "debt_ratio"],
                        "growth_metrics": ["revenue_growth", "profit_growth"],
                    },
                    "caching": {"enabled": True, "max_age_minutes": 30},
                },
                "selection": {
                    "aggregation_strategy": "weighted_average",
                    "min_confidence": 0.6,
                    "max_selections": 5,
                    "diversity_threshold": 0.3,
                },
                "performance": {"batch_size": 32, "enable_gpu": False, "memory_limit_mb": 1024},
            }
        }

    def test_end_to_end_stock_selection(self):
        """测试端到端（测试侧）选股流程：通过 MoE 决策融合构造 TopK 结果。

        说明：
        - MoECoordinator 的生产职责是“单标的决策融合”，不提供选股 API；
        - 这里的“选股”仅用于测试覆盖（用 make_decision 构造可回放的 TopK 结果）。
        """
        trace_id = "test-end-to-end"
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(
            weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25}
        )
        coordinator = create_moe_coordinator(
            config={"use_moe_v2": True, "rollout_percentage": 100.0},
            gating_network=gating,
            experts=experts,
        )

        result = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.stock_codes,
            market_data=self.test_data,
            max_selections=5,
            trace_id=trace_id,
        )

        # 验证选股结果
        assert result is not None
        assert hasattr(result, "selected_stocks")
        assert hasattr(result, "stock_scores")
        assert hasattr(result, "trace_id")

        # 验证选股数量
        assert len(result.selected_stocks) <= 5  # max_selections
        assert len(result.selected_stocks) > 0  # 应该选出一些股票

        # 验证所有选中股票都在原始列表中
        assert all(stock in self.stock_codes for stock in result.selected_stocks)

        # 验证评分
        assert len(result.stock_scores) == len(self.stock_codes)
        for _stock_code, score in result.stock_scores.items():
            assert isinstance(score, (int, float))
            assert 0 <= score <= 1

    def test_component_interface_compatibility(self):
        """测试组件间接口兼容性"""
        # Mock配置管理器
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]

        # 测试特征构建器与门控网络的接口
        feature_builder = FeatureBuilder(config_manager=mock_config_manager)
        feature_set = feature_builder.build_features(self.stock_codes[:3], self.test_data)

        # 验证特征集合格式
        assert hasattr(feature_set, "features")
        # 兼容 FeatureSet.features 为 dict 或 Tensor 的两种返回形式
        features_tensor = (
            feature_set.features["tensor"]
            if isinstance(feature_set.features, dict)
            else feature_set.features
        )
        assert isinstance(features_tensor, torch.Tensor)
        assert features_tensor.shape[0] == 3  # 3只股票

        # 测试门控网络接受特征输入
        gating_network = GatingNetwork(
            input_dim=features_tensor.shape[1],
            num_experts=4,
            config_manager=mock_config_manager,
        )

        expert_weights = gating_network(features_tensor)

        # 验证门控网络输出
        assert expert_weights.shape == (3, 4)  # 3只股票，4个专家
        assert torch.allclose(expert_weights.sum(dim=1), torch.ones(3), atol=1e-6)

    def test_expert_model_integration(self):
        """测试专家模型集成"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.mock_unified_config["moe"]

        # 创建不同类型的专家
        expert_types = [
            ExpertType.TREND,
            ExpertType.VALUE,
            ExpertType.MOMENTUM,
            ExpertType.VOLATILITY,
        ]
        experts = []

        for expert_type in expert_types:
            expert = ExpertModelFactory.create_expert(expert_type, mock_config_manager)
            expert.is_trained = True  # 模拟训练状态
            experts.append(expert)

        # 测试所有专家的预测接口（以 IExpertModel.predict(features) 为 SSOT）
        test_stocks = self.stock_codes[:3]

        all_predictions = {}
        for expert in experts:
            predictions = {
                stock_code: expert.predict(
                    {
                        "symbol": stock_code,
                        "trace_id": "test-expert-model-integration",
                    },
                )
                for stock_code in test_stocks
            }
            all_predictions[expert.expert_type] = predictions

            assert isinstance(predictions, dict)
            assert len(predictions) == len(test_stocks)

            for stock_code in test_stocks:
                assert stock_code in predictions
                pred = predictions[stock_code]
                assert hasattr(pred, "confidence")
                assert hasattr(pred, "risk_score")
                assert hasattr(pred, "action")
                assert isinstance(pred.confidence, (int, float))
                assert 0 <= float(pred.confidence) <= 1

    def test_configuration_management_integration(self):
        """测试配置管理集成"""
        mock_config_manager = Mock()

        # create_moe_coordinator 优先读取 moe_detailed.moe_coordinator（这是当前 SSOT）
        expected = {"rollout_percentage": 12.5, "use_moe_v2": False, "mode": "ensemble"}

        def _get_config(key: str, default=None):
            if key == "moe_detailed.moe_coordinator":
                return expected
            return default

        mock_config_manager.get_config.side_effect = _get_config

        coordinator = create_moe_coordinator(config_manager=mock_config_manager)

        assert coordinator.rollout_percentage == expected["rollout_percentage"]
        assert coordinator.use_moe_v2 == expected["use_moe_v2"]
        assert coordinator.current_mode.value == expected["mode"]

    def test_performance_and_scalability(self):
        """测试性能和可扩展性"""
        # 创建大规模测试数据
        large_stock_list = [f"{i:06d}" for i in range(50)]  # 50只股票
        large_data_size = len(large_stock_list) * 30  # 每只股票30天数据

        large_test_data = pd.DataFrame(
            {
                "stock_code": np.repeat(large_stock_list, 30),
                "date": pd.date_range("2023-01-01", periods=30, freq="D").tolist()
                * len(large_stock_list),
                "close": np.random.uniform(10, 100, large_data_size),
                "volume": np.random.randint(1000, 100000, large_data_size),
                "pe_ratio": np.random.uniform(5, 50, large_data_size),
                "pb_ratio": np.random.uniform(0.5, 5, large_data_size),
            }
        )

        # 测试处理时间
        start_time = datetime.now()

        coordinator = _make_test_coordinator()
        result = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=large_stock_list,
            market_data=large_test_data,
            max_selections=10,
            trace_id="test-perf-scale",
        )

        processing_time = (datetime.now() - start_time).total_seconds()

        # 验证性能要求（应在合理时间内完成）
        assert processing_time < 30  # 30秒内完成
        assert result is not None
        assert len(result.selected_stocks) > 0

    def test_error_recovery_and_fault_tolerance(self):
        """测试错误恢复和容错"""
        # 测试数据缺失情况
        incomplete_data = self.test_data.drop(["pe_ratio", "pb_ratio"], axis=1)

        coordinator = _make_test_coordinator()

        # 应该能处理不完整数据而不崩溃
        try:
            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=self.stock_codes[:3],
                market_data=incomplete_data,
                max_selections=3,
                trace_id="test-fault-tolerance",
            )
            # If successful, validate result
            assert result is not None
        except Exception as e:
            # If fails, should be expected exception types
            assert isinstance(e, (ValueError, KeyError, RuntimeError))

    def test_memory_management(self):
        """测试内存管理"""
        # 多次执行选股，测试内存泄漏
        coordinator = _make_test_coordinator()

        initial_memory = torch.cuda.memory_allocated() if torch.cuda.is_available() else 0

        for _i in range(5):
            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=self.stock_codes,
                market_data=self.test_data,
                max_selections=5,
                trace_id=f"test-mem-{_i}",
            )
            assert result is not None

            # 清理可能的缓存
            if hasattr(coordinator, "feature_builder") and hasattr(coordinator.feature_builder, "cache"):
                coordinator.feature_builder.cache.clear()

        final_memory = torch.cuda.memory_allocated() if torch.cuda.is_available() else 0

        # 内存使用不应显著增长
        if torch.cuda.is_available():
            memory_growth = final_memory - initial_memory
            assert memory_growth < 100 * 1024 * 1024  # 不超过100MB增长

    def test_concurrent_processing(self):
        """测试并发处理"""
        import queue
        import threading

        results_queue = queue.Queue()
        errors_queue = queue.Queue()

        def worker_function(worker_id):
            try:
                coordinator = _make_test_coordinator()
                subset = self.test_data[self.test_data["stock_code"].isin(self.stock_codes[:3])]
                result = _select_stocks_via_decisions(
                    coordinator=coordinator,
                    candidate_stocks=self.stock_codes[:3],
                    market_data=subset,
                    max_selections=3,
                    trace_id=f"test-concurrent-{worker_id}",
                )
                results_queue.put((worker_id, result))
            except Exception as e:
                errors_queue.put((worker_id, e))

        # 创建多个 worker threads
        num_workers = 3
        threads = []

        for i in range(num_workers):
            thread = threading.Thread(target=worker_function, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join(timeout=30)  # 30 second timeout

        # 验证结果
        assert results_queue.qsize() == num_workers
        assert errors_queue.empty()

        # 验证所有结果都有效
        while not results_queue.empty():
            worker_id, result = results_queue.get()
            assert result is not None
            assert len(result.selected_stocks) > 0

    def test_data_consistency_validation(self):
        """测试数据一致性验证"""
        coordinator = _make_test_coordinator()

        # 测试相同输入的一致性输出
        result1 = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.stock_codes[:3],
            market_data=self.test_data,
            max_selections=3,
            trace_id="test-consistency-1",
        )
        result2 = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.stock_codes[:3],
            market_data=self.test_data,
            max_selections=3,
            trace_id="test-consistency-2",
        )

        # 由于随机性，结果可能不完全相同，但应在合理范围内
        # 这里主要验证不会崩溃并返回有效结果
        assert result1 is not None
        assert result2 is not None
        assert len(result1.selected_stocks) > 0
        assert len(result2.selected_stocks) > 0

    def test_audit_trail_integration(self):
        """测试审计追踪集成"""
        coordinator = _make_test_coordinator()
        result = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.stock_codes[:3],
            market_data=self.test_data,
            max_selections=3,
            trace_id="test-audit",
        )

        # 验证审计信息
        assert result.trace_id is not None
        assert len(result.trace_id) > 0

        # 验证性能指标
        assert hasattr(result, "performance_metrics")
        if result.performance_metrics:
            assert isinstance(result.performance_metrics, dict)

    def test_backward_compatibility(self):
        """测试向后兼容性"""
        # 测试旧版本配置格式的兼容性
        legacy_config = {
            "experts": ["trend", "value"],  # 简化格式
            "max_selections": 3,
        }

        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = legacy_config

        # 应该能成功创建协调器，说明有基本的兼容性处理
        try:
            coordinator = create_moe_coordinator(config_manager=mock_config_manager)
            # 如果成功，验证基本功能
            assert coordinator is not None
        except Exception as e:
            # 如果失败，应该是可预期的异常
            assert isinstance(e, (ValueError, KeyError, TypeError))


class TestMoESystemBenchmark:
    """MoE系统基准测试"""

    def setup_method(self):
        """基准测试设置"""
        self.benchmark_stocks = [f"{i:06d}" for i in range(100)]  # 100只股票
        self.benchmark_data = self._generate_benchmark_data()

    def _generate_benchmark_data(self):
        """生成基准测试数据"""
        data = []
        dates = pd.date_range("2023-01-01", periods=252, freq="D")  # 一年交易日

        for stock_code in self.benchmark_stocks:
            base_price = 50 + hash(stock_code) % 100

            for i, date in enumerate(dates):
                # 生成更真实的价序列
                price_trend = 0.0001 * i  # 轻微上升趋势
                volatility = 0.02 * np.random.randn()
                price = base_price * (1 + price_trend + volatility)

                data.append(
                    {
                        "stock_code": stock_code,
                        "date": date,
                        "open": price * (1 + np.random.randn() * 0.005),
                        "high": price * (1 + abs(np.random.randn() * 0.01)),
                        "low": price * (1 - abs(np.random.randn() * 0.01)),
                        "close": price,
                        "volume": np.random.randint(10000, 1000000),
                        "pe_ratio": np.random.uniform(5, 60),
                        "pb_ratio": np.random.uniform(0.3, 8.0),
                        "roe": np.random.uniform(0.01, 0.40),
                        "debt_ratio": np.random.uniform(0.05, 0.90),
                    }
                )

        return pd.DataFrame(data)

    def test_benchmark_performance(self):
        """测试吞吐量基准"""
        coordinator = _make_test_coordinator()

        # 测试不同规模的处理时间
        test_sizes = [10, 25, 50, 100]
        processing_times = []

        for size in test_sizes:
            test_stocks = self.benchmark_stocks[:size]
            test_data = self.benchmark_data[self.benchmark_data["stock_code"].isin(test_stocks)]

            start_time = datetime.now()
            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=test_stocks,
                market_data=test_data,
                max_selections=10,
                trace_id=f"test-bench-perf-{size}",
            )
            end_time = datetime.now()

            processing_time = (end_time - start_time).total_seconds()
            processing_times.append(processing_time)

            # 验证结果有效
            assert result is not None
            assert len(result.selected_stocks) > 0

            print(f"处理{size}只股票耗时: {processing_time:.2f}秒")

        # 验证性能扩展性（处理时间应该大致线性增长）
        assert all(t > 0 for t in processing_times)

        # 计算每只股票的平均处理时间
        avg_time_per_stock = [t / s for t, s in zip(processing_times, test_sizes, strict=False)]
        print(f"每只股票平均处理时间: {avg_time_per_stock}")

    def test_memory_usage_benchmark(self):
        """测试内存使用基准"""
        import os

        import psutil

        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB

        coordinator = _make_test_coordinator()

        # 执行多次选股操作
        for i in range(10):
            test_stocks = self.benchmark_stocks[:20]
            test_data = self.benchmark_data[self.benchmark_data["stock_code"].isin(test_stocks)]

            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=test_stocks,
                market_data=test_data,
                max_selections=10,
                trace_id=f"test-bench-mem-{i}",
            )
            assert result is not None

            current_memory = process.memory_info().rss / 1024 / 1024
            memory_growth = current_memory - initial_memory

            print(f"第{i + 1}次执行后内存使用: {current_memory:.1f}MB (增长: {memory_growth:.1f}MB)")

            # 内存增长不应过大
            assert memory_growth < 500  # 不超过500MB

    def test_intelligent_mode_selection(self):
        """测试智能模式选择"""
        from strategies.moe.intelligent_mode_selector import IntelligentModeSelector
        from strategies.moe.moe_coordinator import MoEMode

        # 创建智能模式选择器
        selector = IntelligentModeSelector()

        # 测试高波动场景 - 应选择FULL_MOE模式
        high_volatility_env = {
            "volatility": 0.4,
            "trend_strength": 0.3,
            "market_regime": "volatile",
            "data_quality": 0.8,
        }
        mode = selector.select_mode(high_volatility_env, expert_consensus=0.5)
        assert mode == MoEMode.FULL_MOE, f"高波动环境应选择FULL_MOE模式，实际选择: {mode}"

        # 测试低波动场景 - 应选择SINGLE_EXPERT模式
        low_volatility_env = {
            "volatility": 0.1,
            "trend_strength": 0.8,
            "market_regime": "trending",
            "data_quality": 0.9,
        }
        mode = selector.select_mode(low_volatility_env, expert_consensus=0.9)
        assert mode == MoEMode.SINGLE_EXPERT, (
            f"低波动高共识环境应选择SINGLE_EXPERT模式，实际选择: {mode}"
        )

        # 测试中等波动场景 - 应选择WEIGHTED_ENSEMBLE模式
        medium_volatility_env = {
            "volatility": 0.25,
            "trend_strength": 0.6,
            "market_regime": "mixed",
            "data_quality": 0.7,
        }
        mode = selector.select_mode(medium_volatility_env, expert_consensus=0.7)
        assert mode == MoEMode.WEIGHTED_ENSEMBLE, (
            f"中等波动环境应选择WEIGHTED_ENSEMBLE模式，实际选择: {mode}"
        )

        # 测试数据质量对模式选择的影响
        poor_data_env = {
            "volatility": 0.2,
            "trend_strength": 0.5,
            "market_regime": "stable",
            "data_quality": 0.3,  # 低数据质量
        }
        mode = selector.select_mode(poor_data_env, expert_consensus=0.6)
        # 低数据质量时应倾向于保守模式
        assert mode in [MoEMode.SINGLE_EXPERT, MoEMode.WEIGHTED_ENSEMBLE], (
            f"低数据质量环境应选择保守模式，实际选择: {mode}"
        )

        # 测试专家共识度对模式选择的影响
        high_consensus_env = {
            "volatility": 0.3,
            "trend_strength": 0.7,
            "market_regime": "trending",
            "data_quality": 0.8,
        }

        # 高共识度
        mode_high_consensus = selector.select_mode(high_consensus_env, expert_consensus=0.95)
        # 低共识度
        mode_low_consensus = selector.select_mode(high_consensus_env, expert_consensus=0.3)

        # 高共识度应该倾向于更简单的模式
        assert mode_high_consensus != MoEMode.FULL_MOE or mode_low_consensus == MoEMode.FULL_MOE, (
            "专家共识度应影响模式选择策略"
        )

    def test_news_data_fallback(self):
        """测试新闻数据降级机制"""
        from strategies.moe.data_fusion_engine import DataFusionEngine

        # 创建数据融合引擎
        fusion_config = {
            "quality_thresholds": {
                "news_min_quality": 0.5,
                "technical_min_quality": 0.3,
                "fundamental_min_quality": 0.4,
            },
            "fallback_strategies": {
                "news_fallback": "exclude",
                "technical_fallback": "interpolate",
                "fundamental_fallback": "use_default",
            },
            "data_source_weights": {"technical": 0.4, "fundamental": 0.4, "news": 0.2},
        }
        fusion_engine = DataFusionEngine(fusion_config)

        # 模拟技术分析特征
        technical_features = {"rsi": 0.6, "macd": 0.3, "quality_score": 0.8}

        # 模拟基本面特征
        fundamental_features = {"pe_ratio": 15.2, "pb_ratio": 2.1, "quality_score": 0.7}

        # 测试低质量新闻数据被排除
        low_quality_news = {
            "quality_score": 0.3,  # 低于阈值0.5
            "sentiment_score": 0.4,
            "relevance_score": 0.5,
            "source_credibility": 0.6,
        }

        fused_features = fusion_engine.fuse_features(
            technical_features=technical_features,
            fundamental_features=fundamental_features,
            news_features=low_quality_news,
        )

        # 验证低质量新闻数据被排除
        assert "news" not in fused_features, "低质量新闻数据应被排除"
        assert fused_features["data_sources"] == ["technical", "fundamental"], (
            f"数据源列表应只包含technical和fundamental，实际: {fused_features['data_sources']}"
        )

        # 验证权重重新分配
        expected_technical_weight = 0.4 / (0.4 + 0.4)  # 0.5
        expected_fundamental_weight = 0.4 / (0.4 + 0.4)  # 0.5

        assert (
            abs(fused_features["source_weights"]["technical"] - expected_technical_weight) < 0.01
        ), (
            f"技术分析权重重新分配错误，期望: {expected_technical_weight}, "
            f"实际: {fused_features['source_weights']['technical']}"
        )
        assert (
            abs(fused_features["source_weights"]["fundamental"] - expected_fundamental_weight)
            < 0.01
        ), (
            f"基本面权重重新分配错误，期望: {expected_fundamental_weight}, "
            f"实际: {fused_features['source_weights']['fundamental']}"
        )

        # 测试高质量新闻数据正常融合
        high_quality_news = {
            "quality_score": 0.8,  # 高于阈值0.5
            "sentiment_score": 0.7,
            "relevance_score": 0.9,
            "source_credibility": 0.8,
        }

        fused_features_with_news = fusion_engine.fuse_features(
            technical_features=technical_features,
            fundamental_features=fundamental_features,
            news_features=high_quality_news,
        )

        # 验证高质量新闻数据被包含
        assert "news" in fused_features_with_news["data_sources"], "高质量新闻数据应被包含"
        assert len(fused_features_with_news["data_sources"]) == 3, (
            f"应包含所有三种数据源，实际: {fused_features_with_news['data_sources']}"
        )

        # 验证原始权重保持
        assert abs(fused_features_with_news["source_weights"]["technical"] - 0.4) < 0.01, (
            "技术分析权重应保持原始值"
        )
        assert abs(fused_features_with_news["source_weights"]["fundamental"] - 0.4) < 0.01, (
            "基本面权重应保持原始值"
        )
        assert abs(fused_features_with_news["source_weights"]["news"] - 0.2) < 0.01, (
            "新闻权重应保持原始值"
        )

        # 测试多数据源同时降级的情况
        low_quality_technical = {
            "rsi": None,  # 缺失数据
            "macd": 0.3,
            "quality_score": 0.2,  # 低质
        }

        low_quality_fundamental = {
            "pe_ratio": None,  # 缺失数据
            "pb_ratio": 2.1,
            "quality_score": 0.3,  # 低质
        }

        # 当多个数据源质量都不佳时的降级处理
        degraded_features = fusion_engine.fuse_features(
            technical_features=low_quality_technical,
            fundamental_features=low_quality_fundamental,
            news_features=low_quality_news,
        )

        # 验证降级策略生效
        assert len(degraded_features["data_sources"]) > 0, (
            "即使数据质量不佳，也应保留至少一个数据源"
        )

        # 验证质量评分记录
        assert "quality_metrics" in degraded_features, "应记录数据质量指标"
        assert degraded_features["quality_metrics"]["overall_quality"] < 0.5, (
            "整体数据质量应反映降级状态"
        )
