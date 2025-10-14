import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class FundamentalAnalyzer:
    """基本面分析模块，负责分析公司的财报指标、股东结构和估值水平
    整合财报数据和股东数据，提供估值、成长和盈利能力分析
    """

    def __init__(
        self,
        config: dict | None = None,
        data_processor=None,
        tushare_loader: TushareLoader | None = None,
    ):
        """初始化基本面分析模块
        :param config: 配置字典
        :param data_processor: 数据处理器
        :param tushare_loader: Tushare数据加载器实例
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
        self.cluster_model = KMeans(
            n_clusters=self.config["cluster_num"],
            random_state=42,
            n_init=10,
        )
        self.data_processor = data_processor
        self.tushare_loader = tushare_loader

        # 如果没有提供tushare_loader，尝试创建一个默认实例
        if self.tushare_loader is None:
            try:
                # 使用默认配置创建TushareLoader
                tushare_config = TushareConfig()
                self.tushare_loader = TushareLoader(tushare_config)
                logger.info("已创建默认TushareLoader实例")
            except Exception as e:
                logger.warning(f"无法创建TushareLoader实例: {e}，将使用模拟数据模式")
                self.tushare_loader = None
        logger.info("基本面分析模块初始化完成")

    def get_fundamental_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """获取基本面数据（包含股本数据）
        :param symbols: 股票代码列表
        :param start_date: 开始日期，格式YYYYMMDD
        :param end_date: 结束日期，格式YYYYMMDD
        :return: 基本面数据DataFrame
        """
        if self.tushare_loader is None:
            logger.warning("TushareLoader未初始化，返回空数据")
            return pd.DataFrame()

        try:
            # 获取股本数据（包含PE、PB、PS等估值指标）
            share_data = self.tushare_loader.get_share_capital_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                data_types=["daily_basic"],
                save_to_file=False,
            )

            if "daily_basic" in share_data and not share_data["daily_basic"].empty:
                df = share_data["daily_basic"].copy()

                # 数据格式转换和清理
                if "date" in df.columns:
                    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")

                # 确保数值列为数值类型
                numeric_columns = [
                    "pe_ratio",
                    "pb_ratio",
                    "ps_ratio",
                    "pcf_ratio",
                    "total_shares",
                    "float_shares",
                    "total_market_value",
                    "float_market_value",
                ]
                for col in numeric_columns:
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce")

                logger.info(f"成功获取{len(df)}条基本面数据")
                return df
            logger.warning("未获取到有效的基本面数据")
            return pd.DataFrame()

        except Exception as e:
            logger.error(f"获取基本面数据失败: {e}")
            return pd.DataFrame()

    def analyze_valuation(
        self,
        financial_data: pd.DataFrame | None = None,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict:
        """分析估值指标
        :param financial_data: 财务数据（可选，如果不提供则从Tushare获取）
        :param symbols: 股票代码列表（当financial_data为None时使用）
        :param start_date: 开始日期（当financial_data为None时使用）
        :param end_date: 结束日期（当financial_data为None时使用）
        :return: 估值分析结果
        """
        try:
            # 如果没有提供financial_data，则从Tushare获取
            if financial_data is None or financial_data.empty:
                if symbols is None:
                    logger.error("必须提供financial_data或symbols参数")
                    return {"error": "必须提供financial_data或symbols参数"}

                financial_data = self.get_fundamental_data(symbols, start_date, end_date)
                if financial_data.empty:
                    logger.error("无法获取基本面数据")
                    return {"error": "无法获取基本面数据"}

            # 获取最新的估值指标
            if len(financial_data) == 0:
                logger.error("财务数据为空")
                return {"error": "财务数据为空"}

            # 验证数据格式
            required_columns = ["pe_ratio", "pb_ratio", "ps_ratio", "pe", "pb", "ps"]
            if not any(col in financial_data.columns for col in required_columns):
                logger.error("数据格式错误：缺少必要的估值指标列")
                return {"error": "数据格式错误：缺少必要的估值指标列"}

            # 使用标准化的列名
            pe_col = "pe_ratio" if "pe_ratio" in financial_data.columns else "pe"
            pb_col = "pb_ratio" if "pb_ratio" in financial_data.columns else "pb"
            ps_col = "ps_ratio" if "ps_ratio" in financial_data.columns else "ps"

            pe_ratio = financial_data[pe_col].iloc[-1] if pe_col in financial_data.columns else None
            pb_ratio = financial_data[pb_col].iloc[-1] if pb_col in financial_data.columns else None
            ps_ratio = financial_data[ps_col].iloc[-1] if ps_col in financial_data.columns else None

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

            # 计算历史分位数（如果有足够的历史数据）
            percentiles = self.calculate_valuation_percentiles(financial_data)

            result = {
                "pe_ratio": pe_ratio,
                "pb_ratio": pb_ratio,
                "ps_ratio": ps_ratio,
                "valuation_score": final_score,
                "is_undervalued": final_score > 7,
                "percentiles": percentiles,
            }
            logger.info("估值分析完成，评分: %.2f", result["valuation_score"])
            return result
        except Exception as e:
            logger.error(f"估值分析失败: {e}")
            return {"error": str(e)}

    def analyze_growth(self, financial_data: pd.DataFrame) -> dict:
        """分析成长能力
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
                    min(revenue_growth / self.config["growth_threshold"] * 10, 10)
                    if revenue_growth > 0
                    else 0
                )
                metrics_count += 1
            if pd.notna(profit_growth):
                growth_score += (
                    min(profit_growth / self.config["growth_threshold"] * 10, 10)
                    if profit_growth > 0
                    else 0
                )
                metrics_count += 1
            if pd.notna(eps_growth):
                growth_score += (
                    min(eps_growth / self.config["growth_threshold"] * 10, 10)
                    if eps_growth > 0
                    else 0
                )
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

    def _evaluate_expense_control(
        self, selling_ratio: float | None, admin_ratio: float | None
    ) -> dict:
        """评估费用控制能力

        Args:
            selling_ratio: 销售费用率
            admin_ratio: 管理费用率

        Returns:
            费用控制评估结果
        """
        try:
            total_expense_ratio = 0.0
            has_data = False

            if pd.notna(selling_ratio):
                total_expense_ratio += selling_ratio
                has_data = True
            if pd.notna(admin_ratio):
                total_expense_ratio += admin_ratio
                has_data = True

            if not has_data:
                return {"status": "no_data", "level": "unknown"}

            # 费用率评估标准
            # 总费用率<15%为优秀，15-25%为良好，25-35%为一般，>35%为较差
            if total_expense_ratio < 0.15:
                level = "excellent"
                score = 10
            elif total_expense_ratio < 0.25:
                level = "good"
                score = 8
            elif total_expense_ratio < 0.35:
                level = "fair"
                score = 6
            else:
                level = "poor"
                score = 4

            return {
                "status": "success",
                "level": level,
                "score": score,
                "total_expense_ratio": total_expense_ratio,
                "selling_ratio": selling_ratio,
                "admin_ratio": admin_ratio,
            }
        except Exception as e:
            logger.error(f"费用控制评估失败: {e}")
            return {"status": "error", "error": str(e)}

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

    def _assess_financial_risk(
        self,
        debt_ratio: float | None,
        current_ratio: float | None,
        quick_ratio: float | None,
        cash_ratio: float | None,
    ) -> dict:
        """评估财务风险

        Args:
            debt_ratio: 负债率
            current_ratio: 流动比率
            quick_ratio: 速动比率
            cash_ratio: 现金比率

        Returns:
            风险评估结果
        """
        try:
            risks = []
            risk_level = "low"

            # 高负债风险
            if pd.notna(debt_ratio) and debt_ratio > 0.7:
                risks.append(
                    {
                        "type": "high_debt",
                        "severity": "high" if debt_ratio > 0.85 else "medium",
                        "message": f"负债率过高 ({debt_ratio:.1%})",
                        "recommendation": "建议降低负债率，优化资本结构",
                    }
                )
                risk_level = "high"

            # 流动性不足风险
            if pd.notna(current_ratio) and current_ratio < 1.0:
                risks.append(
                    {
                        "type": "liquidity_shortage",
                        "severity": "high" if current_ratio < 0.7 else "medium",
                        "message": f"流动比率过低 ({current_ratio:.2f})",
                        "recommendation": "短期偿债能力不足，需增加流动资产",
                    }
                )
                if risk_level == "low":
                    risk_level = "high"

            # 速动性风险
            if pd.notna(quick_ratio) and quick_ratio < 0.5:
                risks.append(
                    {
                        "type": "quick_ratio_risk",
                        "severity": "medium",
                        "message": f"速动比率偏低 ({quick_ratio:.2f})",
                        "recommendation": "快速变现能力较弱，关注现金流",
                    }
                )
                if risk_level == "low":
                    risk_level = "medium"

            # 现金不足风险
            if pd.notna(cash_ratio) and cash_ratio < 0.2:
                risks.append(
                    {
                        "type": "cash_shortage",
                        "severity": "medium",
                        "message": f"现金比率较低 ({cash_ratio:.2f})",
                        "recommendation": "现金储备不足，需关注资金链安全",
                    }
                )
                if risk_level == "low":
                    risk_level = "medium"

            return {
                "risk_level": risk_level,
                "risk_count": len(risks),
                "risks": risks,
                "summary": f"发现{len(risks)}项财务风险" if risks else "财务状况良好",
            }
        except Exception as e:
            logger.error(f"财务风险评估失败: {e}")
            return {"risk_level": "unknown", "error": str(e)}

    def analyze_shareholders(self, shareholder_data: pd.DataFrame) -> dict:
        """分析股东结构
        :param shareholder_data: 股东数据
        :return: 股东结构分析结果
        """
        try:
            inst_hold_ratio = (
                shareholder_data[shareholder_data["shareholder_type"] == "institution"][
                    "hold_ratio"
                ].sum()
                if "shareholder_type" in shareholder_data.columns
                else 0
            )
            fund_hold_ratio = (
                shareholder_data[shareholder_data["shareholder_type"] == "fund"]["hold_ratio"].sum()
                if "shareholder_type" in shareholder_data.columns
                else 0
            )
            foreign_hold_ratio = (
                shareholder_data[shareholder_data["shareholder_type"] == "foreign"][
                    "hold_ratio"
                ].sum()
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

    def industry_comparison(
        self,
        financial_data: pd.DataFrame,
        industry_data: pd.DataFrame,
    ) -> dict:
        """行业对比分析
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
                "company": {
                    "pe": company_pe,
                    "pb": company_pb,
                    "roe": company_roe,
                    "growth": company_growth,
                },
                "industry": {
                    "pe": industry_pe,
                    "pb": industry_pb,
                    "roe": industry_roe,
                    "growth": industry_growth,
                },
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

    def calculate_valuation_percentiles(
        self,
        financial_data: pd.DataFrame,
        lookback_days: int = 252,
    ) -> dict:
        """计算估值指标的历史分位数
        :param financial_data: 财务数据
        :param lookback_days: 回看天数，默认252天（1年）
        :return: 分位数结果
        """
        try:
            if len(financial_data) < 20:  # 数据点太少
                return {"error": "历史数据不足"}

            # 获取最近lookback_days的数据
            recent_data = financial_data.tail(lookback_days)
            current_values = financial_data.iloc[-1]

            percentiles = {}

            # 计算PE分位数
            if "pe_ratio" in recent_data.columns:
                pe_values = recent_data["pe_ratio"].dropna()
                if len(pe_values) > 0 and pd.notna(current_values.get("pe_ratio")):
                    pe_percentile = (pe_values <= current_values["pe_ratio"]).mean() * 100
                    percentiles["pe_percentile"] = round(pe_percentile, 2)
                    percentiles["pe_median"] = pe_values.median()
                    percentiles["pe_std"] = pe_values.std()

            # 计算PB分位数
            if "pb_ratio" in recent_data.columns:
                pb_values = recent_data["pb_ratio"].dropna()
                if len(pb_values) > 0 and pd.notna(current_values.get("pb_ratio")):
                    pb_percentile = (pb_values <= current_values["pb_ratio"]).mean() * 100
                    percentiles["pb_percentile"] = round(pb_percentile, 2)
                    percentiles["pb_median"] = pb_values.median()
                    percentiles["pb_std"] = pb_values.std()

            # 计算PS分位数
            if "ps_ratio" in recent_data.columns:
                ps_values = recent_data["ps_ratio"].dropna()
                if len(ps_values) > 0 and pd.notna(current_values.get("ps_ratio")):
                    ps_percentile = (ps_values <= current_values["ps_ratio"]).mean() * 100
                    percentiles["ps_percentile"] = round(ps_percentile, 2)
                    percentiles["ps_median"] = ps_values.median()
                    percentiles["ps_std"] = ps_values.std()

            # 计算PCF分位数
            if "pcf_ratio" in recent_data.columns:
                pcf_values = recent_data["pcf_ratio"].dropna()
                if len(pcf_values) > 0 and pd.notna(current_values.get("pcf_ratio")):
                    pcf_percentile = (pcf_values <= current_values["pcf_ratio"]).mean() * 100
                    percentiles["pcf_percentile"] = round(pcf_percentile, 2)
                    percentiles["pcf_median"] = pcf_values.median()
                    percentiles["pcf_std"] = pcf_values.std()

            logger.info("估值分位数计算完成")
            return percentiles

        except Exception as e:
            logger.error(f"计算估值分位数失败: {e}")
            return {"error": str(e)}

    def detect_valuation_deviation(
        self,
        financial_data: pd.DataFrame,
        deviation_threshold: float = 20.0,
    ) -> dict:
        """检测估值偏离
        :param financial_data: 财务数据
        :param deviation_threshold: 偏差阈值（分位数）
        :return: 偏差检测结果
        """
        try:
            percentiles = self.calculate_valuation_percentiles(financial_data)

            if "error" in percentiles:
                return percentiles

            deviation_signals = {
                "undervalued_signals": [],
                "overvalued_signals": [],
                "neutral_signals": [],
            }

            # 检测各指标偏离
            for metric in ["pe_percentile", "pb_percentile", "ps_percentile", "pcf_percentile"]:
                if metric in percentiles:
                    percentile = percentiles[metric]

                    if percentile <= deviation_threshold:
                        deviation_signals["undervalued_signals"].append(
                            {
                                "metric": metric.replace("_percentile", ""),
                                "percentile": percentile,
                                "signal_strength": (deviation_threshold - percentile)
                                / deviation_threshold,
                            },
                        )
                    elif percentile >= (100 - deviation_threshold):
                        deviation_signals["overvalued_signals"].append(
                            {
                                "metric": metric.replace("_percentile", ""),
                                "percentile": percentile,
                                "signal_strength": (percentile - (100 - deviation_threshold))
                                / deviation_threshold,
                            },
                        )
                    else:
                        deviation_signals["neutral_signals"].append(
                            {"metric": metric.replace("_percentile", ""), "percentile": percentile},
                        )

            # 计算综合偏离评分
            undervalued_count = len(deviation_signals["undervalued_signals"])
            overvalued_count = len(deviation_signals["overvalued_signals"])

            if undervalued_count >= 2:
                deviation_type = "undervalued"
                deviation_strength = (
                    sum(s["signal_strength"] for s in deviation_signals["undervalued_signals"])
                    / undervalued_count
                )
            elif overvalued_count >= 2:
                deviation_type = "overvalued"
                deviation_strength = (
                    sum(s["signal_strength"] for s in deviation_signals["overvalued_signals"])
                    / overvalued_count
                )
            else:
                deviation_type = "neutral"
                deviation_strength = 0

            result = {
                "deviation_type": deviation_type,
                "deviation_strength": round(deviation_strength, 3),
                "signals": deviation_signals,
                "percentiles": percentiles,
                "has_significant_deviation": deviation_strength > 0.5,
            }

            logger.info(f"估值偏离检测完成，类型: {deviation_type}, 强度: {deviation_strength:.3f}")
            return result

        except Exception as e:
            logger.error(f"估值偏离检测失败: {e}")
            return {"error": str(e)}

    def update_parameters(self, params: dict) -> None:
        """更新分析参数
        :param params: 新的参数字典
        """
        self.config.update(params)
        self.cluster_model = KMeans(
            n_clusters=self.config["cluster_num"],
            random_state=42,
            n_init=10,
        )
        logger.info("更新基本面分析模块参数: %s", params)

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


if __name__ == "__main__":
    # 创建分析器实例
    analyzer = FundamentalAnalyzer()

    # 示例1：使用真实数据进行分析（需要配置Tushare token）
    try:
        # 分析平安银行的估值情况
        symbols = ["000001"]  # 平安银行
        valuation_result = analyzer.analyze_valuation(symbols=symbols)
        print("真实数据估值分析结果:", valuation_result)
    except Exception as e:
        print(f"真实数据分析失败: {e}")
        print("使用模拟数据进行演示...")

        # 示例2：使用模拟数据进行分析（向后兼容）
        financial_data = pd.DataFrame(
            {
                "pe_ratio": [15, 14, 16, 18],
                "pb_ratio": [3, 2.8, 3.2, 3.5],
                "ps_ratio": [4, 3.8, 4.2, 4.5],
                "pcf_ratio": [10, 9.5, 10.5, 11],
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
            },
        )

        shareholder_data = pd.DataFrame(
            {
                "shareholder_name": ["机构A", "机构B", "基金C", "外资D", "大股东E"],
                "shareholder_type": ["institution", "institution", "fund", "foreign", "major"],
                "hold_ratio": [15, 10, 8, 6, 20],
            },
        )

        industry_data = pd.DataFrame(
            {
                "pe": [20, 22, 18, 25, 19],
                "pb": [4, 4.5, 3.8, 5, 4.2],
                "roe": [0.12, 0.14, 0.13, 0.11, 0.12],
                "revenue_growth": [0.1, 0.12, 0.09, 0.11, 0.08],
            },
        )

        # 执行各种分析
        valuation_result = analyzer.analyze_valuation(financial_data)
        growth_result = analyzer.analyze_growth(financial_data)
        profitability_result = analyzer.analyze_profitability(financial_data)
        solvency_result = analyzer.analyze_solvency(financial_data)
        shareholder_result = analyzer.analyze_shareholders(shareholder_data)
        comprehensive_result = analyzer.comprehensive_analysis(financial_data, shareholder_data)
        industry_comp_result = analyzer.industry_comparison(financial_data, industry_data)

        # 输出结果
        print("模拟数据估值分析结果:", valuation_result)
        print("成长分析结果:", growth_result)
        print("盈利能力分析结果:", profitability_result)
        print("偿债能力分析结果:", solvency_result)
        print("股东结构分析结果:", shareholder_result)
        print("综合分析结果:", comprehensive_result)
        print("行业对比分析结果:", industry_comp_result)
