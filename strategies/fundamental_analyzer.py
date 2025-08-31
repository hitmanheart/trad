from typing import Dict, Optional

import pandas as pd

from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from core.logging.log_config import get_logger

# 统一日志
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
        :param data_processor: 数据处理器实例
        """
        self.config = config or {
            "pe_threshold": 30,  # 市盈率阈值
            "pb_threshold": 5,  # 市净率阈值
            "growth_threshold": 0.1,  # 增长率阈值
            "roe_threshold": 0.15,  # ROE阈值
            "cluster_num": 5,  # 聚类数量
        }
        # 初始化模型
        self.scaler = StandardScaler()
        self.cluster_model = KMeans(n_clusters=self.config["cluster_num"], random_state=42)
        # 数据处理器
        self.data_processor = data_processor

    def analyze_valuation(self, financial_data: pd.DataFrame) -> Dict:
        """
        分析估值指标
        :param financial_data: 财务数据
        :return: 估值分析结果
        """
        try:
            # 计算估值指标
            pe_ratio = financial_data["pe"].iloc[-1] if "pe" in financial_data.columns else None
            pb_ratio = financial_data["pb"].iloc[-1] if "pb" in financial_data.columns else None
            ps_ratio = financial_data["ps"].iloc[-1] if "ps" in financial_data.columns else None
            pc_ratio = financial_data["pcf"].iloc[-1] if "pcf" in financial_data.columns else None

            # 估值评分
            valuation_score = 0
            metrics_count = 0

            if pe_ratio is not None:
                valuation_score += (
                    min(10 - (pe_ratio / self.config["pe_threshold"]) * 5, 10)
                    if pe_ratio < self.config["pe_threshold"]
                    else 0
                )
                metrics_count += 1
            if pb_ratio is not None:
                valuation_score += (
                    min(10 - (pb_ratio / self.config["pb_threshold"]) * 5, 10)
                    if pb_ratio < self.config["pb_threshold"]
                    else 0
                )
                metrics_count += 1
            if ps_ratio is not None and ps_ratio < 10:
                valuation_score += 10 - ps_ratio
                metrics_count += 1

            valuation_score = (valuation_score / metrics_count) if metrics_count > 0 else 0

            result = {
                "pe_ratio": pe_ratio,
                "pb_ratio": pb_ratio,
                "ps_ratio": ps_ratio,
                "pc_ratio": pc_ratio,
                "valuation_score": valuation_score,
                "is_undervalued": valuation_score > 7,
            }

            logger.info(f"估值分析完成，评分: {result['valuation_score']:.2f}")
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
            # 计算成长指标
            revenue_growth = (
                financial_data["revenue_growth"].iloc[-1] if "revenue_growth" in financial_data.columns else None
            )
            profit_growth = (
                financial_data["profit_growth"].iloc[-1] if "profit_growth" in financial_data.columns else None
            )
            eps_growth = financial_data["eps_growth"].iloc[-1] if "eps_growth" in financial_data.columns else None

            # 成长评分
            growth_score = 0
            metrics_count = 0

            if revenue_growth is not None:
                growth_score += (
                    min(revenue_growth / self.config["growth_threshold"] * 10, 10) if revenue_growth > 0 else 0
                )
                metrics_count += 1
            if profit_growth is not None:
                growth_score += (
                    min(profit_growth / self.config["growth_threshold"] * 10, 10) if profit_growth > 0 else 0
                )
                metrics_count += 1
            if eps_growth is not None:
                growth_score += min(eps_growth / self.config["growth_threshold"] * 10, 10) if eps_growth > 0 else 0
                metrics_count += 1

            growth_score = (growth_score / metrics_count) if metrics_count > 0 else 0

            # 趋势分析
            growth_trend = "up" if growth_score > 7 else ("down" if growth_score < 3 else "stable")

            result = {
                "revenue_growth": revenue_growth,
                "profit_growth": profit_growth,
                "eps_growth": eps_growth,
                "growth_score": growth_score,
                "growth_trend": growth_trend,
            }

            logger.info(f"成长能力分析完成，评分: {result['growth_score']:.2f}")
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
            # 计算盈利能力指标
            roe = financial_data["roe"].iloc[-1] if "roe" in financial_data.columns else None
            roa = financial_data["roa"].iloc[-1] if "roa" in financial_data.columns else None
            net_margin = financial_data["net_margin"].iloc[-1] if "net_margin" in financial_data.columns else None
            gross_margin = financial_data["gross_margin"].iloc[-1] if "gross_margin" in financial_data.columns else None

            # 盈利能力评分
            profitability_score = 0
            metrics_count = 0

            if roe is not None:
                profitability_score += min(roe / self.config["roe_threshold"] * 10, 10) if roe > 0 else 0
                metrics_count += 1
            if roa is not None and roa > 0:
                profitability_score += min(roa * 100, 10)
                metrics_count += 1
            if net_margin is not None and net_margin > 0:
                profitability_score += min(net_margin * 100, 10)
                metrics_count += 1

            profitability_score = (profitability_score / metrics_count) if metrics_count > 0 else 0

            result = {
                "roe": roe,
                "roa": roa,
                "net_margin": net_margin,
                "gross_margin": gross_margin,
                "profitability_score": profitability_score,
                "is_profitable": profitability_score > 6,
            }

            logger.info(f"盈利能力分析完成，评分: {result['profitability_score']:.2f}")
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
            # 计算偿债能力指标
            debt_ratio = financial_data["debt_ratio"].iloc[-1] if "debt_ratio" in financial_data.columns else None
            current_ratio = (
                financial_data["current_ratio"].iloc[-1] if "current_ratio" in financial_data.columns else None
            )
            quick_ratio = financial_data["quick_ratio"].iloc[-1] if "quick_ratio" in financial_data.columns else None

            # 偿债能力评分
            solvency_score = 0
            metrics_count = 0

            if debt_ratio is not None:
                solvency_score += min(10 - debt_ratio * 10, 10) if debt_ratio < 1 else 0
                metrics_count += 1
            if current_ratio is not None:
                solvency_score += min(current_ratio * 5, 10) if current_ratio > 1 else 0
                metrics_count += 1
            if quick_ratio is not None:
                solvency_score += min(quick_ratio * 5, 10) if quick_ratio > 0.5 else 0
                metrics_count += 1

            solvency_score = (solvency_score / metrics_count) if metrics_count > 0 else 0

            result = {
                "debt_ratio": debt_ratio,
                "current_ratio": current_ratio,
                "quick_ratio": quick_ratio,
                "solvency_score": solvency_score,
                "is_solvent": solvency_score > 6,
            }

            logger.info(f"偿债能力分析完成，评分: {result['solvency_score']:.2f}")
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
            # 计算股东结构指标
            institution_hold_ratio = (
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
            major_holder_ratio = shareholder_data["hold_ratio"].sum() if not shareholder_data.empty else 0

            # 股东集中度
            top5_hold_ratio = shareholder_data["hold_ratio"].head(5).sum() if not shareholder_data.empty else 0
            herfindahl_index = (
                ((shareholder_data["hold_ratio"] / 100.0) ** 2).sum() if not shareholder_data.empty else 0
            )

            # 股东结构评分
            shareholder_score = 0
            if institution_hold_ratio > 0.3:
                shareholder_score += 3
            if foreign_hold_ratio > 0.1:
                shareholder_score += 2
            if 0.5 < top5_hold_ratio < 0.7:
                shareholder_score += 3
            elif top5_hold_ratio >= 0.7:
                shareholder_score += 1
            else:
                shareholder_score += 0

            shareholder_score = min(shareholder_score, 10)

            result = {
                "institution_hold_ratio": institution_hold_ratio,
                "fund_hold_ratio": fund_hold_ratio,
                "foreign_hold_ratio": foreign_hold_ratio,
                "major_holder_ratio": major_holder_ratio,
                "top5_hold_ratio": top5_hold_ratio,
                "herfindahl_index": herfindahl_index,
                "shareholder_score": shareholder_score,
                "is_concentrated": herfindahl_index > 0.2,
            }

            logger.info(f"股东结构分析完成，评分: {result['shareholder_score']:.2f}")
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
            # 各个维度分析
            valuation_result = self.analyze_valuation(financial_data)
            growth_result = self.analyze_growth(financial_data)
            profitability_result = self.analyze_profitability(financial_data)
            solvency_result = self.analyze_solvency(financial_data)

            # 股东结构分析
            shareholder_result = {} if shareholder_data is None else self.analyze_shareholders(shareholder_data)

            # 综合评分（权重：估值30%，成长25%，盈利25%，偿债10%，股东10%）
            comprehensive_score = (
                valuation_result.get("valuation_score", 0) * 0.3
                + growth_result.get("growth_score", 0) * 0.25
                + profitability_result.get("profitability_score", 0) * 0.25
                + solvency_result.get("solvency_score", 0) * 0.1
                + shareholder_result.get("shareholder_score", 0) * 0.1
            )

            # 投资建议
            if comprehensive_score > 8:
                investment_suggestion = "强烈推荐"
            elif comprehensive_score > 6:
                investment_suggestion = "推荐"
            elif comprehensive_score > 4:
                investment_suggestion = "观望"
            else:
                investment_suggestion = "回避"

            result = {
                "valuation": valuation_result,
                "growth": growth_result,
                "profitability": profitability_result,
                "solvency": solvency_result,
                "shareholder": shareholder_result,
                "comprehensive_score": comprehensive_score,
                "investment_suggestion": investment_suggestion,
            }

            logger.info(
                f"综合基本面分析完成，评分: {result['comprehensive_score']:.2f}, 建议: {result['investment_suggestion']}"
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
            # 提取公司关键指标
            company_pe = financial_data["pe"].iloc[-1] if "pe" in financial_data.columns else None
            company_pb = financial_data["pb"].iloc[-1] if "pb" in financial_data.columns else None
            company_roe = financial_data["roe"].iloc[-1] if "roe" in financial_data.columns else None
            company_growth = (
                financial_data["revenue_growth"].iloc[-1] if "revenue_growth" in financial_data.columns else None
            )

            # 提取行业平均指标
            industry_pe = industry_data["pe"].mean() if "pe" in industry_data.columns else None
            industry_pb = industry_data["pb"].mean() if "pb" in industry_data.columns else None
            industry_roe = industry_data["roe"].mean() if "roe" in industry_data.columns else None
            industry_growth = (
                industry_data["revenue_growth"].mean() if "revenue_growth" in industry_data.columns else None
            )

            # 计算相对位置
            pe_ratio = company_pe / industry_pe if company_pe and industry_pe else None
            pb_ratio = company_pb / industry_pb if company_pb and industry_pb else None
            roe_ratio = company_roe / industry_roe if company_roe and industry_roe else None
            growth_ratio = company_growth / industry_growth if company_growth and industry_growth else None

            # 行业排名
            if "pe" in industry_data.columns and company_pe is not None:
                pe_rank = (
                    sum(1 for x in industry_data["pe"] if x < company_pe) / len(industry_data) * 100
                    if len(industry_data) > 0
                    else None
                )
            else:
                pe_rank = None

            result = {
                "company": {"pe": company_pe, "pb": company_pb, "roe": company_roe, "growth": company_growth},
                "industry": {"pe": industry_pe, "pb": industry_pb, "roe": industry_roe, "growth": industry_growth},
                "relative_ratio": {
                    "pe_ratio": pe_ratio,
                    "pb_ratio": pb_ratio,
                    "roe_ratio": roe_ratio,
                    "growth_ratio": growth_ratio,
                },
                "pe_rank": pe_rank,
                "is_industry_leader": roe_ratio > 1.2 and growth_ratio > 1.2 if roe_ratio and growth_ratio else False,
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
        # 更新模型参数
        self.cluster_model = KMeans(n_clusters=self.config["cluster_num"], random_state=42)
        logger.info(f"更新基本面分析模块参数: {params}")


if __name__ == "__main__":
    # 测试代码
    from trad_data.data_processor import DataProcessor

    data_processor = DataProcessor()
    analyzer = FundamentalAnalyzer(data_processor=data_processor)
    print("基本面分析模块初始化完成")

    # 生成模拟财务数据
    dates = pd.date_range(start="2023-01-01", periods=4, freq="Q")  #  quarterly data
    financial_data = pd.DataFrame(
        {
            "date": dates,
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

    # 生成模拟股东数据
    shareholder_data = pd.DataFrame(
        {
            "shareholder_name": ["机构A", "机构B", "基金C", "外资D", "大股东E"],
            "shareholder_type": ["institution", "institution", "fund", "foreign", "major"],
            "hold_ratio": [15, 10, 8, 6, 20],
        }
    )

    # 生成模拟行业数据
    industry_data = pd.DataFrame(
        {
            "pe": [20, 22, 18, 25, 19],
            "pb": [4, 4.5, 3.8, 5, 4.2],
            "roe": [0.12, 0.14, 0.13, 0.11, 0.12],
            "revenue_growth": [0.1, 0.12, 0.09, 0.11, 0.08],
        }
    )

    valuation_result = analyzer.analyze_valuation(financial_data)
    print("估值分析结果:", valuation_result)
    growth_result = analyzer.analyze_growth(financial_data)
    print("成长分析结果:", growth_result)
    profitability_result = analyzer.analyze_profitability(financial_data)
    print("盈利能力分析结果:", profitability_result)
    solvency_result = analyzer.analyze_solvency(financial_data)
    print("偿债能力分析结果:", solvency_result)
    shareholder_result = analyzer.analyze_shareholders(shareholder_data)
    print("股东结构分析结果:", shareholder_result)
    comprehensive_result = analyzer.comprehensive_analysis(financial_data, shareholder_data)
    print("综合分析结果:", comprehensive_result)
    industry_result = analyzer.industry_comparison(financial_data, industry_data)
    print("行业对比分析结果:", industry_result)
