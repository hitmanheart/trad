"""
文件路径：strategies/fundamental_analyzer_heavy_mixin.py
文件名：fundamental_analyzer_heavy_mixin.py
主要职责：FundamentalAnalyzer 的重型分析方法同层拆分（超大文件治理，>800）。

说明：
- 仅做同层拆分与职责聚合，不改业务语义；
- 对外 import surface 保持由 fundamental_analyzer.py 统一提供。
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)


class FundamentalAnalyzerHeavyMixin:
    def analyze_profitability(self, financial_data: pd.DataFrame) -> dict:
        """分析盈利能力（增强版：包含质量指标）
        :param financial_data: 财务数据
        :return: 盈利能力分析结果
        """
        try:
            # 基础盈利指标
            roe = financial_data["roe"].iloc[-1] if "roe" in financial_data.columns else None
            roa = financial_data["roa"].iloc[-1] if "roa" in financial_data.columns else None
            net_margin = (
                financial_data["net_margin"].iloc[-1]
                if "net_margin" in financial_data.columns
                else None
            )

            # 新增：盈利质量指标
            gross_margin = (
                financial_data["gross_margin"].iloc[-1]
                if "gross_margin" in financial_data.columns
                else None
            )
            operating_margin = (
                financial_data["operating_margin"].iloc[-1]
                if "operating_margin" in financial_data.columns
                else None
            )
            selling_expense_ratio = (
                financial_data["selling_expense_ratio"].iloc[-1]
                if "selling_expense_ratio" in financial_data.columns
                else None
            )
            admin_expense_ratio = (
                financial_data["admin_expense_ratio"].iloc[-1]
                if "admin_expense_ratio" in financial_data.columns
                else None
            )

            profitability_score = 0
            metrics_count = 0

            # ROE评分（权重高）
            if pd.notna(roe):
                profitability_score += (
                    min(roe / self.config["roe_threshold"] * 10, 10) if roe > 0 else 0
                )
                metrics_count += 1

            # ROA评分
            if pd.notna(roa) and roa > 0:
                profitability_score += min(roa * 100, 10)
                metrics_count += 1

            # 净利率评分
            if pd.notna(net_margin) and net_margin > 0:
                profitability_score += min(net_margin * 100, 10)
                metrics_count += 1

            # 毛利率评分（新增）
            if pd.notna(gross_margin) and gross_margin > 0:
                # 毛利率>40%为优秀（10分），<20%为较差（<5分）
                profitability_score += min(gross_margin * 25, 10)
                metrics_count += 1

            # 营业利润率评分（新增）
            if pd.notna(operating_margin) and operating_margin > 0:
                profitability_score += min(operating_margin * 50, 10)
                metrics_count += 1

            final_score = (profitability_score / metrics_count) * 10 if metrics_count > 0 else 0

            # 盈利质量评级
            quality_rating = (
                "A+"
                if final_score >= 90
                else "A"
                if final_score >= 80
                else "B"
                if final_score >= 70
                else "C"
                if final_score >= 60
                else "D"
            )

            result = {
                # 基础指标
                "roe": roe,
                "roa": roa,
                "net_margin": net_margin,
                # 新增质量指标
                "gross_margin": gross_margin,
                "operating_margin": operating_margin,
                "selling_expense_ratio": selling_expense_ratio,
                "admin_expense_ratio": admin_expense_ratio,
                # 评分
                "profitability_score": final_score,
                "quality_rating": quality_rating,
                "is_profitable": final_score > 60,
                # 费用控制评估
                "expense_control": self._evaluate_expense_control(
                    selling_expense_ratio, admin_expense_ratio
                ),
            }
            logger.info(f"盈利能力分析完成，评分: {final_score:.2f}，评级: {quality_rating}")
            return result
        except Exception as e:
            logger.error(f"盈利能力分析失败: {e}")
            return {"error": str(e)}

    def analyze_solvency(self, financial_data: pd.DataFrame) -> dict:
        """分析财务健康状况（增强版：偿债能力+资产质量+运营效率）
        :param financial_data: 财务数据
        :return: 财务健康分析结果
        """
        try:
            # 基础偿债能力指标
            debt_ratio = (
                financial_data["debt_ratio"].iloc[-1]
                if "debt_ratio" in financial_data.columns
                else None
            )
            current_ratio = (
                financial_data["current_ratio"].iloc[-1]
                if "current_ratio" in financial_data.columns
                else None
            )
            quick_ratio = (
                financial_data["quick_ratio"].iloc[-1]
                if "quick_ratio" in financial_data.columns
                else None
            )

            # 新增：现金流动性指标
            cash_ratio = (
                financial_data["cash_ratio"].iloc[-1]
                if "cash_ratio" in financial_data.columns
                else None
            )

            # 新增：运营效率指标
            inventory_turnover = (
                financial_data["inventory_turnover"].iloc[-1]
                if "inventory_turnover" in financial_data.columns
                else None
            )
            receivables_turnover = (
                financial_data["receivables_turnover"].iloc[-1]
                if "receivables_turnover" in financial_data.columns
                else None
            )
            asset_turnover = (
                financial_data["asset_turnover"].iloc[-1]
                if "asset_turnover" in financial_data.columns
                else None
            )

            # 偿债能力评分
            solvency_score = 0
            solvency_count = 0

            # 负债率评分（越低越好）
            if pd.notna(debt_ratio):
                if debt_ratio < 0.3:
                    solvency_score += 10  # 优秀
                elif debt_ratio < 0.5:
                    solvency_score += 8  # 良好
                elif debt_ratio < 0.7:
                    solvency_score += 6  # 中等
                else:
                    solvency_score += 3  # 较差
                solvency_count += 1

            # 流动比率评分（>2为优秀）
            if pd.notna(current_ratio):
                if current_ratio >= 2.0:
                    solvency_score += 10
                elif current_ratio >= 1.5:
                    solvency_score += 8
                elif current_ratio >= 1.0:
                    solvency_score += 6
                else:
                    solvency_score += 3
                solvency_count += 1

            # 速动比率评分（>1为良好）
            if pd.notna(quick_ratio):
                if quick_ratio >= 1.0:
                    solvency_score += 10
                elif quick_ratio >= 0.7:
                    solvency_score += 7
                elif quick_ratio >= 0.5:
                    solvency_score += 5
                else:
                    solvency_score += 2
                solvency_count += 1

            # 现金比率评分（新增）
            if pd.notna(cash_ratio):
                if cash_ratio >= 0.5:
                    solvency_score += 10
                elif cash_ratio >= 0.3:
                    solvency_score += 7
                elif cash_ratio >= 0.2:
                    solvency_score += 5
                else:
                    solvency_score += 3
                solvency_count += 1

            final_solvency = (solvency_score / solvency_count) if solvency_count > 0 else 0

            # 运营效率评分（新增）
            efficiency_score = 0
            efficiency_count = 0

            # 存货周转率（越高越好，通常>5为优秀）
            if pd.notna(inventory_turnover):
                if inventory_turnover >= 5:
                    efficiency_score += 10
                elif inventory_turnover >= 3:
                    efficiency_score += 7
                elif inventory_turnover >= 2:
                    efficiency_score += 5
                else:
                    efficiency_score += 3
                efficiency_count += 1

            # 应收账款周转率（越高越好，通常>6为优秀）
            if pd.notna(receivables_turnover):
                if receivables_turnover >= 6:
                    efficiency_score += 10
                elif receivables_turnover >= 4:
                    efficiency_score += 7
                elif receivables_turnover >= 2:
                    efficiency_score += 5
                else:
                    efficiency_score += 3
                efficiency_count += 1

            # 资产周转率（越高越好，通常>0.8为优秀）
            if pd.notna(asset_turnover):
                if asset_turnover >= 0.8:
                    efficiency_score += 10
                elif asset_turnover >= 0.5:
                    efficiency_score += 7
                elif asset_turnover >= 0.3:
                    efficiency_score += 5
                else:
                    efficiency_score += 3
                efficiency_count += 1

            final_efficiency = (efficiency_score / efficiency_count) if efficiency_count > 0 else 0

            # 综合财务健康评分（偿债60% + 效率40%）
            final_score = (
                final_solvency * 0.6 + final_efficiency * 0.4
                if (solvency_count > 0 and efficiency_count > 0)
                else final_solvency
                if solvency_count > 0
                else final_efficiency
                if efficiency_count > 0
                else 0
            )

            final_score = final_score * 10  # 转换为0-100分

            # 财务健康等级
            health_rating = (
                "A+"
                if final_score >= 90
                else "A"
                if final_score >= 80
                else "B"
                if final_score >= 70
                else "C"
                if final_score >= 60
                else "D"
            )

            result = {
                # 偿债能力指标
                "debt_ratio": debt_ratio,
                "current_ratio": current_ratio,
                "quick_ratio": quick_ratio,
                "cash_ratio": cash_ratio,  # 新增
                # 运营效率指标（新增）
                "inventory_turnover": inventory_turnover,
                "receivables_turnover": receivables_turnover,
                "asset_turnover": asset_turnover,
                # 评分
                "solvency_score": final_solvency * 10,  # 偿债能力分数
                "efficiency_score": final_efficiency * 10,  # 运营效率分数
                "financial_health_score": final_score,  # 综合财务健康分数
                "health_rating": health_rating,  # 健康等级
                "is_healthy": final_score > 60,
                # 风险评估
                "risk_assessment": self._assess_financial_risk(
                    debt_ratio, current_ratio, quick_ratio, cash_ratio
                ),
            }
            logger.info(f"财务健康分析完成，评分: {final_score:.2f}，评级: {health_rating}")
            return result
        except Exception as e:
            logger.error(f"财务健康分析失败: {e}")
            return {"error": str(e)}

    def calculate_advanced_valuation(self, financial_data: pd.DataFrame) -> dict:
        """计算高级估值指标（PEG、EV/EBITDA等）

        Args:
            financial_data: 财务数据DataFrame

        Returns:
            高级估值指标字典
        """
        try:
            result = {}

            # PEG（市盈率相对盈利增长比率）
            pe_ratio = (
                financial_data["pe_ratio"].iloc[-1]
                if "pe_ratio" in financial_data.columns
                else None
            )
            if pe_ratio is None:
                pe_ratio = financial_data["pe"].iloc[-1] if "pe" in financial_data.columns else None

            eps_growth = (
                financial_data["eps_growth"].iloc[-1]
                if "eps_growth" in financial_data.columns
                else None
            )

            if pd.notna(pe_ratio) and pd.notna(eps_growth) and eps_growth > 0:
                peg = pe_ratio / (eps_growth * 100)  # eps_growth通常是0.15（15%），需要*100
                result["peg"] = peg
                # PEG < 1视为低估，1-2合理，>2高估
                result["peg_rating"] = (
                    "undervalued" if peg < 1 else "fair" if peg <= 2 else "overvalued"
                )
            else:
                result["peg"] = None
                result["peg_rating"] = "N/A"

            # EV/EBITDA（企业价值倍数）
            market_cap = (
                financial_data["market_cap"].iloc[-1]
                if "market_cap" in financial_data.columns
                else None
            )
            total_debt = (
                financial_data["total_debt"].iloc[-1]
                if "total_debt" in financial_data.columns
                else None
            )
            cash = financial_data["cash"].iloc[-1] if "cash" in financial_data.columns else None
            ebitda = (
                financial_data["ebitda"].iloc[-1] if "ebitda" in financial_data.columns else None
            )

            if all(pd.notna(v) for v in [market_cap, total_debt, cash, ebitda]) and ebitda > 0:
                ev = market_cap + total_debt - cash  # Enterprise Value
                ev_ebitda = ev / ebitda
                result["ev_ebitda"] = ev_ebitda
                # EV/EBITDA < 8视为合理，8-12一般，>12高估
                result["ev_ebitda_rating"] = (
                    "undervalued" if ev_ebitda < 8 else "fair" if ev_ebitda <= 12 else "overvalued"
                )
            else:
                result["ev_ebitda"] = None
                result["ev_ebitda_rating"] = "N/A"

            # 股息率
            dividend_yield = (
                financial_data["dividend_yield"].iloc[-1]
                if "dividend_yield" in financial_data.columns
                else None
            )
            if pd.notna(dividend_yield):
                result["dividend_yield"] = dividend_yield
                # 股息率>3%为高，1-3%中等，<1%低
                result["dividend_rating"] = (
                    "high"
                    if dividend_yield > 0.03
                    else "medium"
                    if dividend_yield > 0.01
                    else "low"
                )
            else:
                result["dividend_yield"] = None
                result["dividend_rating"] = "N/A"

            logger.info("高级估值指标计算完成")
            return result
        except Exception as e:
            logger.error(f"高级估值指标计算失败: {e}")
            return {"error": str(e)}

    def comprehensive_analysis(
        self, symbol: str, financial_data: pd.DataFrame | None = None
    ) -> dict:
        """综合分析：整合估值、成长、盈利、财务健康等维度

        Args:
            symbol: 股票代码
            financial_data: 财务数据（可选）

        Returns:
            综合分析结果，包含各维度评分和最终评级
        """
        try:
            logger.info(f"开始对{symbol}进行综合基本面分析...")

            # 如果没有提供数据，尝试获取
            if financial_data is None or financial_data.empty:
                financial_data = self.get_fundamental_data([symbol])
                if financial_data.empty:
                    return {"error": "无法获取财务数据"}

            # 1. 估值分析
            valuation = self.analyze_valuation(financial_data)
            valuation_score = valuation.get("valuation_score", 0) if "error" not in valuation else 0

            # 2. 成长能力分析
            growth = self.analyze_growth(financial_data)
            growth_score = growth.get("growth_score", 0) if "error" not in growth else 0

            # 3. 盈利能力分析
            profitability = self.analyze_profitability(financial_data)
            profitability_score = (
                profitability.get("profitability_score", 0) if "error" not in profitability else 0
            )

            # 4. 财务健康分析
            health = self.analyze_solvency(financial_data)
            health_score = health.get("financial_health_score", 0) if "error" not in health else 0

            # 5. 高级估值指标
            advanced_val = self.calculate_advanced_valuation(financial_data)

            # 综合评分（加权平均）
            # 估值25% + 成长25% + 盈利30% + 健康20%
            comprehensive_score = (
                valuation_score * 0.25
                + growth_score * 0.25
                + profitability_score * 0.30
                + health_score * 0.20
            )

            # 综合评级
            if comprehensive_score >= 90:
                rating = "A+"
                recommendation = "强烈推荐"
            elif comprehensive_score >= 80:
                rating = "A"
                recommendation = "推荐"
            elif comprehensive_score >= 70:
                rating = "B"
                recommendation = "谨慎推荐"
            elif comprehensive_score >= 60:
                rating = "C"
                recommendation = "观望"
            else:
                rating = "D"
                recommendation = "不推荐"

            # 优势与劣势分析
            strengths = []
            weaknesses = []

            if profitability_score >= 80:
                strengths.append("盈利能力强")
            elif profitability_score < 60:
                weaknesses.append("盈利能力弱")

            if growth_score >= 80:
                strengths.append("成长性好")
            elif growth_score < 60:
                weaknesses.append("成长性不足")

            if health_score >= 80:
                strengths.append("财务健康")
            elif health_score < 60:
                weaknesses.append("财务风险较高")

            if valuation_score >= 70:
                strengths.append("估值合理或低估")
            elif valuation_score < 50:
                weaknesses.append("估值偏高")

            # PEG分析
            if advanced_val.get("peg_rating") == "undervalued":
                strengths.append("PEG低估")
            elif advanced_val.get("peg_rating") == "overvalued":
                weaknesses.append("PEG高估")

            result = {
                "symbol": symbol,
                "comprehensive_score": comprehensive_score,
                "rating": rating,
                "recommendation": recommendation,
                # 各维度评分
                "scores": {
                    "valuation": valuation_score,
                    "growth": growth_score,
                    "profitability": profitability_score,
                    "health": health_score,
                },
                # 各维度评级
                "ratings": {
                    "profitability": profitability.get("quality_rating", "N/A"),
                    "health": health.get("health_rating", "N/A"),
                },
                # 高级估值指标
                "advanced_valuation": {
                    "peg": advanced_val.get("peg"),
                    "peg_rating": advanced_val.get("peg_rating"),
                    "ev_ebitda": advanced_val.get("ev_ebitda"),
                    "ev_ebitda_rating": advanced_val.get("ev_ebitda_rating"),
                    "dividend_yield": advanced_val.get("dividend_yield"),
                    "dividend_rating": advanced_val.get("dividend_rating"),
                },
                # 优势与劣势
                "strengths": strengths,
                "weaknesses": weaknesses,
                # 风险评估
                "risk_assessment": health.get("risk_assessment", {}),
            }

            logger.info(f"{symbol}综合分析完成，评分: {comprehensive_score:.2f}，评级: {rating}")
            return result

        except Exception as e:
            logger.error(f"综合分析失败: {e}")
            return {"error": str(e)}
