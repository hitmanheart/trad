import pathlib

path = pathlib.Path('tests/contracts/test_performance_metrics_contract.py')
text = path.read_text(encoding='utf-8')
start = text.index('    def test_field_completeness_40_fields(self):\n')
end = text.index('    def test_field_types_consistency(self):\n')
new_block = '''    def test_field_completeness_40_fields(self):
        """测试40字段完整性"""
        metrics = PerformanceMetrics()

        expected_fields = [
            "total_return", "annualized_return", "cumulative_return",
            "volatility", "max_drawdown", "var_95", "cvar_95", "downside_deviation",
            "sharpe_ratio", "sortino_ratio", "calmar_ratio", "information_ratio",
            "win_rate", "profit_factor", "recovery_factor", "stability_score", "consistency_score",
            "trade_frequency", "avg_holding_period", "turnover_rate",
            "alpha", "beta", "tracking_error",
            "total_trades", "winning_trades", "losing_trades", "avg_trade_duration",
            "volatility_adaptation", "trend_adaptation", "trade_efficiency", "position_efficiency",
            "novelty_score", "diversity_score", "innovation_index",
            "mean_reward", "std_reward", "policy_entropy", "value_loss", "policy_loss",
            "overall_fitness"
        ]

        for field in expected_fields:
            assert hasattr(metrics, field), f"缺少必需字段: {field}"

        actual_fields = [field_meta.name for field_meta in fields(PerformanceMetrics)]
        assert len(actual_fields) == 40, f"字段数量错误: 实际{len(actual_fields)}, 期望40"
        assert set(actual_fields) == set(expected_fields)

'''
text = text[:start] + new_block + text[end:]
path.write_text(text, encoding='utf-8')
