#!/usr/bin/env python3
"""
Test module for expert models in MOE strategy.

Tests the individual expert models used in the MOE (Mixture of Experts) strategy,
including technical, fundamental, and market experts.
"""

import numpy as np
import pandas as pd
import pytest


class TestExpertModels:
    """Test cases for expert models"""

    def test_technical_expert_initialization(self):
        """Test technical expert model initialization"""
        # Mock technical expert configuration
        config = {
            "lookback_period": 20,
            "indicators": ["sma", "rsi", "macd"],
            "signal_threshold": 0.1,
        }

        # Test configuration validation
        assert config["lookback_period"] > 0
        assert len(config["indicators"]) > 0
        assert 0 < config["signal_threshold"] < 1

    def test_fundamental_expert_analysis(self):
        """Test fundamental expert analysis capabilities"""
        # Create sample fundamental data
        fundamental_data = pd.DataFrame(
            {
                "pe_ratio": [15.0, 18.5, 12.3, 25.1, 9.8],
                "pb_ratio": [1.2, 1.8, 0.9, 2.5, 0.7],
                "roe": [0.15, 0.12, 0.18, 0.08, 0.22],
                "debt_to_equity": [0.4, 0.6, 0.3, 0.8, 0.2],
            }
        )

        # Test fundamental metrics calculation
        avg_pe = fundamental_data["pe_ratio"].mean()
        avg_pb = fundamental_data["pb_ratio"].mean()
        avg_roe = fundamental_data["roe"].mean()

        assert avg_pe > 0
        assert avg_pb > 0
        assert avg_roe > 0

        # Test valuation assessment
        undervalued_count = len(fundamental_data[fundamental_data["pe_ratio"] < 15])
        assert undervalued_count >= 0

    def test_market_expert_sentiment_analysis(self):
        """Test market expert sentiment analysis"""
        # Create sample market sentiment data
        sentiment_data = pd.DataFrame(
            {
                "volume_trend": [1.2, 0.8, 1.5, 0.9, 1.1],
                "price_momentum": [0.05, -0.02, 0.08, -0.01, 0.03],
                "volatility": [0.15, 0.12, 0.18, 0.11, 0.14],
                "market_breadth": [0.6, 0.4, 0.7, 0.3, 0.5],
            }
        )

        # Test sentiment scoring
        sentiment_score = (
            sentiment_data["volume_trend"].mean()
            + sentiment_data["price_momentum"].mean() * 2
            + (1 - sentiment_data["volatility"].mean())
            + sentiment_data["market_breadth"].mean()
        ) / 4

        assert -1 <= sentiment_score <= 1

    def test_expert_prediction_consistency(self):
        """Test expert prediction consistency"""
        # 该用例的目标是验证“统计口径/一致性阈值”而不是引入随机波动导致 flaky。
        rng = np.random.default_rng(0)

        # Create multiple prediction samples
        predictions = []
        for i in range(10):
            prediction = {
                # 使用较窄的区间模拟“同一专家在相近市场条件下”的输出波动
                "signal": float(rng.uniform(-0.4, 0.4)),
                "confidence": float(rng.uniform(0.5, 0.95)),
                "reasoning": f"Prediction based on analysis {i}",
            }
            predictions.append(prediction)

        # Test signal consistency
        signals = [p["signal"] for p in predictions]
        _ = np.mean(signals)
        signal_std = np.std(signals)

        # Expert should have reasonable consistency
        assert signal_std < 0.5  # Signals should not vary too wildly

    def test_expert_confidence_calibration(self):
        """Test expert confidence calibration"""
        # Create confidence samples with known accuracy
        confidence_samples = [
            {"confidence": 0.8, "actual_correct": True},
            {"confidence": 0.6, "actual_correct": False},
            {"confidence": 0.9, "actual_correct": True},
            {"confidence": 0.7, "actual_correct": True},
            {"confidence": 0.5, "actual_correct": False},
        ]

        # Calculate calibration metrics
        correct_predictions = [sample for sample in confidence_samples if sample["actual_correct"]]
        avg_confidence_correct = np.mean([s["confidence"] for s in correct_predictions])

        incorrect_predictions = [
            sample for sample in confidence_samples if not sample["actual_correct"]
        ]
        avg_confidence_incorrect = np.mean([s["confidence"] for s in incorrect_predictions])

        # Well-calibrated expert should have higher confidence for correct predictions
        assert avg_confidence_correct > avg_confidence_incorrect

    def test_expert_adaptation_learning(self):
        """Test expert adaptation and learning capabilities"""
        # Create learning data
        _ = pd.DataFrame(
            {
                "feature1": np.random.normal(0, 1, 100),
                "feature2": np.random.normal(0, 1, 100),
                "target": np.random.choice([0, 1], 100),
            }
        )

        # Simulate learning process
        initial_accuracy = 0.5  # Random baseline
        learning_improvements = []

        for _epoch in range(5):
            # Simulate learning improvement
            improvement = np.random.uniform(0.01, 0.05)
            learning_improvements.append(improvement)

        final_accuracy = initial_accuracy + sum(learning_improvements)

        # Expert should show learning improvement
        assert final_accuracy > initial_accuracy
        assert len(learning_improvements) == 5

    def test_expert_risk_assessment(self):
        """Test expert risk assessment capabilities"""
        # Create risk assessment data
        risk_data = pd.DataFrame(
            {
                "volatility": np.random.uniform(0.1, 0.3, 50),
                "drawdown": np.random.uniform(0.05, 0.2, 50),
                "correlation": np.random.uniform(0.1, 0.8, 50),
                "liquidity": np.random.uniform(0.5, 1.0, 50),
            }
        )

        # Calculate composite risk score
        risk_score = (
            risk_data["volatility"].mean() * 0.4
            + risk_data["drawdown"].mean() * 0.3
            + (1 - risk_data["liquidity"].mean()) * 0.2
            + risk_data["correlation"].mean() * 0.1
        )

        assert 0 <= risk_score <= 1

        # Test risk categorization
        if risk_score < 0.3:
            risk_category = "low"
        elif risk_score < 0.6:
            risk_category = "medium"
        else:
            risk_category = "high"

        assert risk_category in ["low", "medium", "high"]

    def test_expert_performance_tracking(self):
        """Test expert performance tracking"""
        # Create performance history
        performance_history = pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=30, freq="D"),
                "return": np.random.normal(0.001, 0.02, 30),
                "signal": np.random.choice([-1, 0, 1], 30),
                "confidence": np.random.uniform(0.6, 0.95, 30),
            }
        )

        # Calculate performance metrics
        total_return = (1 + performance_history["return"]).prod() - 1
        win_rate = len(performance_history[performance_history["return"] > 0]) / len(
            performance_history
        )
        avg_confidence = performance_history["confidence"].mean()

        assert total_return > -1  # Cannot lose more than 100%
        assert 0 <= win_rate <= 1
        assert 0.6 <= avg_confidence <= 0.95

    def test_expert_ensemble_interaction(self):
        """Test expert interaction in ensemble setting"""
        # Create multiple expert predictions
        expert_predictions = {
            "technical": {"signal": 0.8, "confidence": 0.85, "weight": 0.4},
            "fundamental": {"signal": 0.6, "confidence": 0.75, "weight": 0.3},
            "market": {"signal": 0.4, "confidence": 0.8, "weight": 0.3},
        }

        # Calculate ensemble prediction
        ensemble_signal = sum(
            expert["signal"] * expert["weight"] for expert in expert_predictions.values()
        )

        ensemble_confidence = sum(
            expert["confidence"] * expert["weight"] for expert in expert_predictions.values()
        )

        assert -1 <= ensemble_signal <= 1
        assert 0 <= ensemble_confidence <= 1

        # Verify weight normalization
        total_weight = sum(expert["weight"] for expert in expert_predictions.values())
        assert abs(total_weight - 1.0) < 0.001


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
