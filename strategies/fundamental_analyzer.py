from typing import Dict, Optional

import pandas as pd

from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class FundamentalAnalyzer:
    """
    基本面分析模块，负责分析公司的财务指标、股东结构和估值水平
    整合财务数据和股东数据，提供估值、成长和盈利能力分析
    """

    def __init__(self, config: Optional[Dict] = None, data_processor=None):
        """
        初始化基本面分析模块
        :param config: 配置字典
        """
        default_config = {
            "pe_threshold": 30,
            "pb_threshold": 5,
            "growth_threshold": 0.1,
            "roe_threshold": 0.15,
            "cluster_num": 5,
        }
        if config:
            default_config.update(config)
        self.config = default_config
        self.scaler = StandardScaler()
        self.cluster_model = KMeans(n_clusters=self.config["cluster_num"], random_state=42, n_init=10)
        self.data_processor = data_processor
        logger.info("基本面分析模块初始化完成")

    def analyze_valuation(self, financial_data: pd.DataFrame) -> Dict:
        """
        分析估值指标
        :param financial_data: 财务数据
        :return: 估值分析结果
        """
        try:
            pe_ratio = financial_data["pe"].iloc[-1]
            pb_ratio = financial_data["pb"].iloc[-1]
            ps_ratio = financial_data["ps"].iloc[-1]

            valuation_score = 0
            metrics_count = 0

            if pd.notna(pe_ratio):
                valuation_score += (
                    min(10 - (pe_ratio / self.config["pe_threshold"]) * 5, 10)
                    if pe_ratio < self.config["pe_threshold"]
                    else 0
                )
                metrics_count += 1
            if pd.notna(pb_ratio):
                valuation_score += (
                    min(10 - (pb_ratio / self.config["pb_threshold"]) * 5, 10)
                    if pb_ratio < self.config["pb_threshold"]
                    else 0
                )
                metrics_count += 1
            if pd.notna(ps_ratio) and ps_ratio < 10:
                valuation_score += 10 - ps_ratio
                metrics_count += 1

            final_score = (valuation_score / metrics_count) * 10 if metrics_count > 0 else 0

            result = {
                "pe_ratio": pe_ratio,
                "pb_ratio": pb_ratio,
                "ps_ratio": ps_ratio,
                "valuation_score": final_score,
                "is_undervalued": final_score > 7,
            }
            logger.info("估值分析完成，评分: %.2f", result["valuation_score"])
            return result
        except Exception as e:
            logger.error(f"估值分析失败: {e}")
            return {"error": str(e)}

    def analyze_growth(self, financial_data: pd.DataFrame) -> Dict:
        """
        分析成长能力
        :param financial_data: 财务数据
        :return: 成长能力分析结果
        """
        try:
            revenue_growth = financial_data["revenue_growth"].iloc[-1]
            profit_growth = financial_data["profit_growth"].iloc[-1]
            eps_growth = financial_data["eps_growth"].iloc[-1]

            growth_score = 0
            metrics_count = 0

            if pd.notna(revenue_growth):
                growth_score += (
                    min(revenue_growth / self.config["growth_threshold"] * 10, 10) if revenue_growth > 0 else 0
                )
                metrics_count += 1
            if pd.notna(profit_growth):
                growth_score += (
                    min(profit_growth / self.config["growth_threshold"] * 10, 10) if profit_growth > 0 else 0
                )
                metrics_count += 1
            if pd.notna(eps_growth):
                growth_score += min(eps_growth / self.config["growth_threshold"] * 10, 10) if eps_growth > 0 else 0
                metrics_count += 1

            final_score = (growth_score / metrics_count) * 10 if metrics_count > 0 else 0

            result = {
                "revenue_growth": revenue_growth,
                "profit_growth": profit_growth,
                "eps_growth": eps_growth,
                "growth_score": final_score,
            }
            logger.info("成长能力分析完成，评分: %.2f", result["growth_score"])
            return result
        except Exception as e:
            logger.error(f"成长能力分析失败: {e}")
            return {"error": str(e)}

    def analyze_profitability(self, financial_data: pd.DataFrame) -> Dict:
        """
        分析盈利能力
        :param financial_data: 财务数据
        :return: 盈利能力分析结果
        """
        try:
            roe = financial_data["roe"].iloc[-1]
            roa = financial_data["roa"].iloc[-1]
            net_margin = financial_data["net_margin"].iloc[-1]

            profitability_score = 0
            metrics_count = 0

            if pd.notna(roe):
                profitability_score += min(roe / self.config["roe_threshold"] * 10, 10) if roe > 0 else 0
                metrics_count += 1
            if pd.notna(roa) and roa > 0:
                profitability_score += min(roa * 100, 10)
                metrics_count += 1
            if pd.notna(net_margin) and net_margin > 0:
                profitability_score += min(net_margin * 100, 10)
                metrics_count += 1

            final_score = (profitability_score / metrics_count) * 10 if metrics_count > 0 else 0

            result = {
                "roe": roe,
                "roa": roa,
                "net_margin": net_margin,
                "profitability_score": final_score,
                "is_profitable": final_score > 6,
            }
            logger.info("盈利能力分析完成，评分: %.2f", result["profitability_score"])
            return result
        except Exception as e:
            logger.error(f"盈利能力分析失败: {e}")
            return {"error": str(e)}

    def analyze_solvency(self, financial_data: pd.DataFrame) -> Dict:
        """
        分析偿债能力
        :param financial_data: 财务数据
        :return: 偿债能力分析结果
        """
        try:
            debt_ratio = financial_data["debt_ratio"].iloc[-1]
            current_ratio = financial_data["current_ratio"].iloc[-1]
            quick_ratio = financial_data["quick_ratio"].iloc[-1]

            solvency_score = 0
            metrics_count = 0

            if pd.notna(debt_ratio):
                solvency_score += min(10 - debt_ratio * 10, 10) if debt_ratio < 1 else 0
                metrics_count += 1
            if pd.notna(current_ratio):
                solvency_score += min(current_ratio * 5, 10) if current_ratio > 1 else 0
                metrics_count += 1
            if pd.notna(quick_ratio):
                solvency_score += min(quick_ratio * 5, 10) if quick_ratio > 0.5 else 0
                metrics_count += 1

            final_score = (solvency_score / metrics_count) * 10 if metrics_count > 0 else 0

            result = {
                "debt_ratio": debt_ratio,
                "current_ratio": current_ratio,
                "quick_ratio": quick_ratio,
                "solvency_score": final_score,
                "is_solvent": final_score > 6,
            }
            logger.info("偿债能力分析完成，评分: %.2f", result["solvency_score"])
            return result
        except Exception as e:
            logger.error(f"偿债能力分析失败: {e}")
            return {"error": str(e)}

    def analyze_shareholders(self, shareholder_data: pd.DataFrame) -> Dict:
        """
        分析股东结构
        :param shareholder_data: 股东数据
        :return: 股东结构分析结果
        """
        try:
            inst_hold_ratio = (
                shareholder_data[shareholder_data["shareholder_type"] == "institution"]["hold_ratio"].sum()
                if "shareholder_type" in shareholder_data.columns
                else 0
            )
            fund_hold_ratio = (
                shareholder_data[shareholder_data["shareholder_type"] == "fund"]["hold_ratio"].sum()
                if "shareholder_type" in shareholder_data.columns
                else 0
            )
            foreign_hold_ratio = (
                shareholder_data[shareholder_data["shareholder_type"] == "foreign"]["hold_ratio"].sum()
                if "shareholder_type" in shareholder_data.columns
                else 0
            )

            top5_hold_ratio = shareholder_data["hold_ratio"].nlargest(5).sum()
            herfindahl_index = (shareholder_data["hold_ratio"] ** 2).sum() / 10000

            shareholder_score = 0
            if inst_hold_ratio > 0.3:
                shareholder_score += 2
            if fund_hold_ratio > 0.1:
                shareholder_score += 2
            if foreign_hold_ratio > 0.1:
                shareholder_score += 2
            if 0.5 < top5_hold_ratio < 0.7:
                shareholder_score += 3
            elif top5_hold_ratio >= 0.7:
                shareholder_score += 1

            result = {
                "inst_hold_ratio": inst_hold_ratio,
                "fund_hold_ratio": fund_hold_ratio,
                "foreign_hold_ratio": foreign_hold_ratio,
                "top5_hold_ratio": top5_hold_ratio,
                "herfindahl_index": herfindahl_index,
                "shareholder_score": shareholder_score,
                "is_concentrated": herfindahl_index > 0.2,
            }
            logger.info("股东结构分析完成，评分: %.2f", result["shareholder_score"])
            return result
        except Exception as e:
            logger.error(f"股东结构分析失败: {e}")
            return {"error": str(e)}

    def comprehensive_analysis(
        self, financial_data: pd.DataFrame, shareholder_data: Optional[pd.DataFrame] = None
    ) -> Dict:
        """
        综合基本面分析
        :param financial_data: 财务数据
        :param shareholder_data: 股东数据
        :return: 综合分析结果
        """
        try:
            valuation_result = self.analyze_valuation(financial_data)
            growth_result = self.analyze_growth(financial_data)
            profitability_result = self.analyze_profitability(financial_data)
            solvency_result = self.analyze_solvency(financial_data)
            shareholder_result = self.analyze_shareholders(shareholder_data) if shareholder_data is not None else {}

            weights = {"valuation": 0.2, "growth": 0.3, "profitability": 0.3, "solvency": 0.1, "shareholder": 0.1}

            comprehensive_score = (
                valuation_result.get("valuation_score", 0) * weights["valuation"]
                + growth_result.get("growth_score", 0) * weights["growth"]
                + profitability_result.get("profitability_score", 0) * weights["profitability"]
                + solvency_result.get("solvency_score", 0) * weights["solvency"]
                + shareholder_result.get("shareholder_score", 0) * weights["shareholder"]
            )

            suggestion = "持有"
            if comprehensive_score > 8:
                suggestion = "强烈买入"
            elif comprehensive_score > 6:
                suggestion = "买入"
            elif comprehensive_score < 3:
                suggestion = "卖出"

            result = {
                "valuation": valuation_result,
                "growth": growth_result,
                "profitability": profitability_result,
                "solvency": solvency_result,
                "shareholder": shareholder_result,
                "comprehensive_score": comprehensive_score,
                "investment_suggestion": suggestion,
            }
            logger.info(
                "综合基本面分析完成，评分: %.2f, 建议: %s",
                result["comprehensive_score"],
                result["investment_suggestion"],
            )
            return result
        except Exception as e:
            logger.error(f"综合基本面分析失败: {e}")
            return {"error": str(e)}

    def industry_comparison(self, financial_data: pd.DataFrame, industry_data: pd.DataFrame) -> Dict:
        """
        行业对比分析
        :param financial_data: 公司财务数据
        :param industry_data: 行业数据
        :return: 行业对比分析结果
        """
        try:
            company_pe = financial_data["pe"].iloc[-1]
            company_pb = financial_data["pb"].iloc[-1]
            company_roe = financial_data["roe"].iloc[-1]
            company_growth = financial_data["revenue_growth"].iloc[-1]

            industry_pe = industry_data["pe"].mean()
            industry_pb = industry_data["pb"].mean()
            industry_roe = industry_data["roe"].mean()
            industry_growth = industry_data["revenue_growth"].mean()

            pe_ratio = company_pe / industry_pe if industry_pe else None
            pb_ratio = company_pb / industry_pb if industry_pb else None
            roe_ratio = company_roe / industry_roe if industry_roe else None
            growth_ratio = company_growth / industry_growth if industry_growth else None

            is_leader = False
            if roe_ratio and growth_ratio:
                is_leader = roe_ratio > 1.2 and growth_ratio > 1.2

            result = {
                "company": {"pe": company_pe, "pb": company_pb, "roe": company_roe, "growth": company_growth},
                "industry": {"pe": industry_pe, "pb": industry_pb, "roe": industry_roe, "growth": industry_growth},
                "relative_ratio": {
                    "pe_ratio": pe_ratio,
                    "pb_ratio": pb_ratio,
                    "roe_ratio": roe_ratio,
                    "growth_ratio": growth_ratio,
                },
                "is_industry_leader": is_leader,
            }
            logger.info("行业对比分析完成")
            return result
        except Exception as e:
            logger.error(f"行业对比分析失败: {e}")
            return {"error": str(e)}

    def update_parameters(self, params: Dict) -> None:
        """
        更新分析参数
        :param params: 新的参数字典
        """
        self.config.update(params)
        self.cluster_model = KMeans(n_clusters=self.config["cluster_num"], random_state=42, n_init=10)
        logger.info("更新基本面分析模块参数: %s", params)


if __name__ == "__main__":
    # 模拟数据
    financial_data = pd.DataFrame(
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

    shareholder_data = pd.DataFrame(
        {
            "shareholder_name": ["机构A", "机构B", "基金C", "外资D", "大股东E"],
            "shareholder_type": ["institution", "institution", "fund", "foreign", "major"],
            "hold_ratio": [15, 10, 8, 6, 20],
        }
    )

    industry_data = pd.DataFrame(
        {
            "pe": [20, 22, 18, 25, 19],
            "pb": [4, 4.5, 3.8, 5, 4.2],
            "roe": [0.12, 0.14, 0.13, 0.11, 0.12],
            "revenue_growth": [0.1, 0.12, 0.09, 0.11, 0.08],
        }
    )

    # 初始化分析器
    analyzer = FundamentalAnalyzer()

    # 执行分析
    valuation_result = analyzer.analyze_valuation(financial_data)
    growth_result = analyzer.analyze_growth(financial_data)
    profitability_result = analyzer.analyze_profitability(financial_data)
    solvency_result = analyzer.analyze_solvency(financial_data)
    shareholder_result = analyzer.analyze_shareholders(shareholder_data)
    comprehensive_result = analyzer.comprehensive_analysis(financial_data, shareholder_data)
    industry_comp_result = analyzer.industry_comparison(financial_data, industry_data)

    # 打印结果
    print("估值分析结果:", valuation_result)
    print("成长分析结果:", growth_result)
    print("盈利能力分析结果:", profitability_result)
    print("偿债能力分析结果:", solvency_result)
    print("股东结构分析结果:", shareholder_result)
    print("综合分析结果:", comprehensive_result)
    print("行业对比分析结果:", industry_comp_result)
