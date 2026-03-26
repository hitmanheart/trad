import logging
from pathlib import Path
from typing import Any

import pandas as pd

# Optional dependency: scikit-learn wheels may be unavailable for some Python versions.
# Keep module importable so callers/tests that don't use clustering still work.
try:  # pragma: no cover
    from sklearn.cluster import KMeans as _SklearnKMeans
    from sklearn.preprocessing import StandardScaler as _SklearnStandardScaler
except Exception:  # noqa: BLE001
    _SklearnKMeans = None
    _SklearnStandardScaler = None

logger = logging.getLogger(__name__)
from strategies.fundamental_analyzer_heavy_mixin import FundamentalAnalyzerHeavyMixin


class _IdentityScaler:
    def fit_transform(self, x):  # noqa: ANN001
        return x

    def transform(self, x):  # noqa: ANN001
        return x


class _UnavailableClusterModel:
    def __init__(self, *, reason: str) -> None:
        self._reason = reason

    def fit(self, _x):  # noqa: ANN001
        raise RuntimeError(self._reason)

    def predict(self, _x):  # noqa: ANN001
        raise RuntimeError(self._reason)


def _build_scaler_and_cluster_model(*, n_clusters: int):
    if _SklearnStandardScaler is None or _SklearnKMeans is None:
        msg = (
            "scikit-learn 不可用：FundamentalAnalyzer 的聚类能力被禁用。"
            "如需启用，请在运行环境安装 requirements.txt 中的 scikit-learn。"
        )
        return _IdentityScaler(), _UnavailableClusterModel(reason=msg)

    scaler = _SklearnStandardScaler()
    cluster_model = _SklearnKMeans(n_clusters=int(n_clusters), random_state=42, n_init=10)
    return scaler, cluster_model



class FundamentalAnalyzer(FundamentalAnalyzerHeavyMixin):
    """基本面分析模块，负责分析公司的财报指标、股东结构和估值水平
    整合财报数据和股东数据，提供估值、成长和盈利能力分析
    """

    def __init__(
        self,
        config: dict | None = None,
        data_processor=None,
        tushare_loader: Any | None = None,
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
        self.scaler, self.cluster_model = _build_scaler_and_cluster_model(
            n_clusters=self.config["cluster_num"]
        )
        self.data_processor = data_processor
        self.tushare_loader = tushare_loader

        if self.tushare_loader is None:
            logger.warning(
                "未注入 tushare_loader，FundamentalAnalyzer 将处于无数据模式（返回空数据）"
            )
        logger.info("基本面分析模块初始化完成")

    def get_fundamental_data(
        self,
        symbols: str | list[str],
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """获取基本面数据（包含股本数据）
        :param symbols: 股票代码列表
        :param start_date: 开始日期，格式YYYYMMDD
        :param end_date: 结束日期，格式YYYYMMDD
        :return: 基本面数据DataFrame
        """
        # 兼容历史调用：部分模块把 symbols 当作单个字符串传入（例如 TradingEnv）。
        # 若不做兼容会导致把 '000001' 误当作字符序列循环。
        sym_list = [str(symbols).strip()] if isinstance(symbols, str) else [str(s).strip() for s in (symbols or [])]
        sym_list = [s for s in sym_list if s]

        local_df = self._try_get_fundamental_data_from_local(
            symbols=sym_list,
            start_date=start_date,
            end_date=end_date,
        )
        if local_df is not None and not local_df.empty:
            return local_df

        if self.tushare_loader is None:
            logger.warning("未注入 tushare_loader 且本地无 fundamental 数据，返回空数据")
            return pd.DataFrame()

        try:
            # 获取股本数据（包含PE、PB、PS等估值指标）
            share_data = self.tushare_loader.get_share_capital_data(
                symbols=sym_list,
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

    def _try_get_fundamental_data_from_local(
        self,
        *,
        symbols: list[str],
        start_date: str | None,
        end_date: str | None,
    ) -> pd.DataFrame | None:
        """本地优先：从 unified/raw/stock/fundamental/{symbol}_fundamental.csv 读取 daily_basic 口径子集。

        设计目标：业务模块优先消费本地落盘事实，避免隐式在线请求。
        """
        try:
            if not symbols:
                return pd.DataFrame()

            root = Path("trad_data") / "unified" / "raw" / "stock" / "fundamental"
            if not root.exists():
                return pd.DataFrame()

            start_ymd = str(start_date or "").strip()
            end_ymd = str(end_date or "").strip()
            start_i = int(start_ymd) if start_ymd.isdigit() else None
            end_i = int(end_ymd) if end_ymd.isdigit() else None

            frames: list[pd.DataFrame] = []
            for symbol in symbols:
                p = root / f"{symbol}_fundamental.csv"
                if not p.exists():
                    continue
                try:
                    df = pd.read_csv(p)
                except Exception:
                    continue
                if df is None or df.empty:
                    continue

                # 统一日期列（trade_date -> date）
                if "trade_date" in df.columns and "date" not in df.columns:
                    df = df.copy()
                    df["date"] = df["trade_date"]

                if "date" in df.columns:
                    s = pd.to_numeric(df["date"], errors="coerce")
                    if start_i is not None:
                        df = df[s >= start_i]
                    if end_i is not None:
                        df = df[s <= end_i]

                if df is None or df.empty:
                    continue

                # 映射到 FundamentalAnalyzer 期望的列名（兼容既有分析逻辑）
                out = df.copy()
                if "ts_code" in out.columns and "symbol" not in out.columns:
                    out["symbol"] = out["ts_code"]

                rename = {
                    "pe": "pe_ratio",
                    "pb": "pb_ratio",
                    "ps": "ps_ratio",
                    "total_share": "total_shares",
                    "float_share": "float_shares",
                    "total_mv": "total_market_value",
                    "circ_mv": "float_market_value",
                }
                for src, dst in rename.items():
                    if src in out.columns and dst not in out.columns:
                        out[dst] = out[src]

                if "pcf_ratio" not in out.columns:
                    out["pcf_ratio"] = pd.NA

                frames.append(out)

            if not frames:
                return pd.DataFrame()

            merged = pd.concat(frames, ignore_index=True, copy=False)
            return merged
        except Exception:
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
            # 兼容本地 SSOT 的 fundamental 快照：可能只包含估值/市值字段，不包含成长字段。
            # 若缺失则返回 None，不抛 KeyError（避免训练时大量报错日志污染与误导）。
            revenue_growth = (
                financial_data["revenue_growth"].iloc[-1]
                if "revenue_growth" in financial_data.columns
                else None
            )
            profit_growth = (
                financial_data["profit_growth"].iloc[-1]
                if "profit_growth" in financial_data.columns
                else None
            )
            eps_growth = (
                financial_data["eps_growth"].iloc[-1]
                if "eps_growth" in financial_data.columns
                else None
            )

            growth_score = 0
            metrics_count = 0

            if revenue_growth is not None and pd.notna(revenue_growth):
                growth_score += (
                    min(revenue_growth / self.config["growth_threshold"] * 10, 10)
                    if revenue_growth > 0
                    else 0
                )
                metrics_count += 1
            if profit_growth is not None and pd.notna(profit_growth):
                growth_score += (
                    min(profit_growth / self.config["growth_threshold"] * 10, 10)
                    if profit_growth > 0
                    else 0
                )
                metrics_count += 1
            if eps_growth is not None and pd.notna(eps_growth):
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
        self.scaler, self.cluster_model = _build_scaler_and_cluster_model(
            n_clusters=self.config["cluster_num"]
        )
        logger.info("更新基本面分析模块参数: %s", params)




if __name__ == "__main__":
    # 本文件禁止内置“模拟数据演示”逻辑（避免误导业务与污染回放/训练链路）。
    # 如需验证能力，请通过调度器/服务层入口运行，并确保数据来源为真实落盘数据。
    logger.info("FundamentalAnalyzer 模块不提供 __main__ 演示入口。")
