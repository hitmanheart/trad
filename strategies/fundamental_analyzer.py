import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from core.logging.log_config import get_logger
from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader

logger = get_logger(__name__)


class FundamentalAnalyzer:
    """
    基本面分析模块，负责分析公司的财报指标、股东结构和估值水平
    整合财报数据和股东数据，提供估值、成长和盈利能力分析
    """

    def __init__(
        self,
        config: dict | None = None,
        data_processor=None,
        tushare_loader: TushareLoader | None = None,
    ):
        """
        初始化基本面分析模块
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
            n_clusters=self.config["cluster_num"], random_state=42, n_init=10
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
        self, symbols: list[str], start_date: str | None = None, end_date: str | None = None
    ) -> pd.DataFrame:
        """
        获取基本面数据（包含股本数据）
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
            else:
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
        """
        分析估值指标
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
                profitability_score += (
                    min(roe / self.config["roe_threshold"] * 10, 10) if roe > 0 else 0
                )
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

    def analyze_solvency(self, financial_data: pd.DataFrame) -> dict:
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

    def analyze_shareholders(self, shareholder_data: pd.DataFrame) -> dict:
        """
        分析股东结构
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

    def comprehensive_analysis(
        self, financial_data: pd.DataFrame, shareholder_data: pd.DataFrame | None = None
    ) -> dict:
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
            shareholder_result = (
                self.analyze_shareholders(shareholder_data) if shareholder_data is not None else {}
            )

            weights = {
                "valuation": 0.2,
                "growth": 0.3,
                "profitability": 0.3,
                "solvency": 0.1,
                "shareholder": 0.1,
            }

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

    def industry_comparison(
        self, financial_data: pd.DataFrame, industry_data: pd.DataFrame
    ) -> dict:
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
        self, financial_data: pd.DataFrame, lookback_days: int = 252
    ) -> dict:
        """
        计算估值指标的历史分位数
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
        self, financial_data: pd.DataFrame, deviation_threshold: float = 20.0
    ) -> dict:
        """
        检测估值偏离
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
                            }
                        )
                    elif percentile >= (100 - deviation_threshold):
                        deviation_signals["overvalued_signals"].append(
                            {
                                "metric": metric.replace("_percentile", ""),
                                "percentile": percentile,
                                "signal_strength": (percentile - (100 - deviation_threshold))
                                / deviation_threshold,
                            }
                        )
                    else:
                        deviation_signals["neutral_signals"].append(
                            {"metric": metric.replace("_percentile", ""), "percentile": percentile}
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
        """
        更新分析参数
        :param params: 新的参数字典
        """
        self.config.update(params)
        self.cluster_model = KMeans(
            n_clusters=self.config["cluster_num"], random_state=42, n_init=10
        )
        logger.info("更新基本面分析模块参数: %s", params)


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
