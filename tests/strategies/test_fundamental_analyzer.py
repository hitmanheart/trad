import numpy as np
import pandas as pd
import pytest

from strategies.fundamental_analyzer import FundamentalAnalyzer


@pytest.fixture
def sample_financial_data():
    """创建模拟的财务数据"""
    return pd.DataFrame(
        {
            "pe": [15, 14, 16, 18],
            "pb": [3, 2.8, 3.2, 3.5],
            "ps": [4, 3.8, 4.2, 4.5],
            "pcf": [10, 9.5, 10.5, 11],
            "revenue_growth": [0.15, 0.18, 0.2, 0.22],
            "profit_growth": [0.2, 0.25, 0.28, 0.3],
            "eps_growth": [0.18, 0.22, 0.25, 0.27],
            "roe": [0.18, 0.19, 0.2, 0.21],
            "roa": [0.1, 0.11, 0.12, 0.13],
            "net_margin": [0.25, 0.26, 0.27, 0.28],
            "gross_margin": [0.4, 0.42, 0.43, 0.45],
            "debt_ratio": [0.4, 0.38, 0.35, 0.32],
            "current_ratio": [1.5, 1.6, 1.7, 1.8],
            "quick_ratio": [1.2, 1.3, 1.4, 1.5],
        }
    )


@pytest.fixture
def sample_shareholder_data():
    """创建模拟的股东数据"""
    return pd.DataFrame(
        {
            "shareholder_name": ["机构A", "机构B", "基金C", "外资D", "大股东E"],
            "shareholder_type": ["institution", "institution", "fund", "foreign", "major"],
            "hold_ratio": [15, 10, 8, 6, 20],
        }
    )


@pytest.fixture
def sample_industry_data():
    """创建模拟的行业数据"""
    return pd.DataFrame(
        {
            "pe": [20, 22, 18, 25, 19],
            "pb": [4, 4.5, 3.8, 5, 4.2],
            "roe": [0.12, 0.14, 0.13, 0.11, 0.12],
            "revenue_growth": [0.1, 0.12, 0.09, 0.11, 0.08],
        }
    )


@pytest.fixture
def fundamental_analyzer():
    """创建FundamentalAnalyzer实例"""
    return FundamentalAnalyzer()


def test_analyze_valuation(fundamental_analyzer, sample_financial_data):
    """测试估值分析功能"""
    result = fundamental_analyzer.analyze_valuation(sample_financial_data)
    assert "pe_ratio" in result
    assert "pb_ratio" in result
    assert "ps_ratio" in result
    assert "valuation_score" in result
    assert "is_undervalued" in result
    assert isinstance(result["valuation_score"], float)
    assert 0 <= result["valuation_score"] <= 100


def test_analyze_growth(fundamental_analyzer, sample_financial_data):
    """测试成长能力分析功能"""
    result = fundamental_analyzer.analyze_growth(sample_financial_data)
    assert "revenue_growth" in result
    assert "profit_growth" in result
    assert "eps_growth" in result
    assert "growth_score" in result
    assert isinstance(result["growth_score"], float)
    assert 0 <= result["growth_score"] <= 100


def test_analyze_profitability(fundamental_analyzer, sample_financial_data):
    """测试盈利能力分析功能"""
    result = fundamental_analyzer.analyze_profitability(sample_financial_data)
    assert "roe" in result
    assert "roa" in result
    assert "net_margin" in result
    assert "profitability_score" in result
    assert "is_profitable" in result
    assert isinstance(result["profitability_score"], float)
    assert 0 <= result["profitability_score"] <= 100


def test_analyze_solvency(fundamental_analyzer, sample_financial_data):
    """测试偿债能力分析功能"""
    result = fundamental_analyzer.analyze_solvency(sample_financial_data)
    assert "debt_ratio" in result
    assert "current_ratio" in result
    assert "quick_ratio" in result
    assert "solvency_score" in result
    assert "is_solvent" in result
    assert isinstance(result["solvency_score"], float)
    assert 0 <= result["solvency_score"] <= 100


def test_analyze_shareholders(fundamental_analyzer, sample_shareholder_data):
    """测试股东结构分析功能"""
    result = fundamental_analyzer.analyze_shareholders(sample_shareholder_data)
    assert "inst_hold_ratio" in result
    assert "fund_hold_ratio" in result
    assert "foreign_hold_ratio" in result
    assert "top5_hold_ratio" in result
    assert "herfindahl_index" in result
    assert "shareholder_score" in result
    assert "is_concentrated" in result
    assert isinstance(result["shareholder_score"], int)
    assert 0 <= result["shareholder_score"] <= 9


def test_comprehensive_analysis(
    fundamental_analyzer, sample_financial_data, sample_shareholder_data
):
    """测试综合基本面分析功能"""
    result = fundamental_analyzer.comprehensive_analysis(
        sample_financial_data, sample_shareholder_data
    )
    assert "valuation" in result
    assert "growth" in result
    assert "profitability" in result
    assert "solvency" in result
    assert "shareholder" in result
    assert "comprehensive_score" in result
    assert "investment_suggestion" in result
    assert isinstance(result["comprehensive_score"], float)
    assert 0 <= result["comprehensive_score"] <= 100


def test_industry_comparison(fundamental_analyzer, sample_financial_data, sample_industry_data):
    """测试行业对比分析功能"""
    result = fundamental_analyzer.industry_comparison(sample_financial_data, sample_industry_data)
    assert "company" in result
    assert "industry" in result
    assert "relative_ratio" in result
    assert "is_industry_leader" in result
    assert isinstance(result["is_industry_leader"], (bool, np.bool_))


def test_update_parameters(fundamental_analyzer):
    """测试参数更新功能"""
    new_params = {"pe_threshold": 25, "pb_threshold": 4, "growth_threshold": 0.15}
    fundamental_analyzer.update_parameters(new_params)
    assert fundamental_analyzer.config["pe_threshold"] == 25
    assert fundamental_analyzer.config["pb_threshold"] == 4
    assert fundamental_analyzer.config["growth_threshold"] == 0.15


def test_error_handling(fundamental_analyzer):
    """测试错误处理能力"""
    # 传入空数据
    empty_data = pd.DataFrame()
    result = fundamental_analyzer.analyze_valuation(empty_data)
    assert "error" in result

    # 传入格式错误的数据
    bad_data = pd.DataFrame({"invalid_column": [1, 2, 3]})
    result = fundamental_analyzer.analyze_valuation(bad_data)
    assert "error" in result
