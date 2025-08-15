"""
标准字段池定义 - 系统中所有标准字段的声明、分类与使用指导
为不同角色/模块提供字段分配
"""

from dataclasses import dataclass
from typing import Dict, List, Set


@dataclass
class FieldUsageInfo:
    """字段使用信息"""

    name: str
    category: str  # 'price', 'volume', 'financial', 'market', 'tech', 'date'
    importance: str  # 'critical', 'important', 'optional'
    primary_users: List[str]  # 主要使用该字段的角色或模块
    description: str


class StandardFieldsPool:
    """标准字段池：系统中所有可用的标准字段"""

    # 核心价格字段
    PRICE_FIELDS = {
        "date": FieldUsageInfo("date", "date", "critical", ["all"], "日期"),
        "symbol": FieldUsageInfo("symbol", "basic", "critical", ["all"], "股票代码"),
        "open": FieldUsageInfo("open", "price", "critical", ["trend_trader", "stable_trader"], "开盘价"),
        "high": FieldUsageInfo("high", "price", "critical", ["trend_trader", "market_env"], "最高价"),
        "low": FieldUsageInfo("low", "price", "critical", ["trend_trader", "market_env"], "最低价"),
        "close": FieldUsageInfo("close", "price", "critical", ["all"], "收盘价"),
        "pre_close": FieldUsageInfo("pre_close", "price", "optional", [], "前收盘价（可计算得出）"),
        "change": FieldUsageInfo("change", "price", "optional", [], "涨跌幅（可计算得出）"),
        "pct_chg": FieldUsageInfo("pct_chg", "price", "important", ["market_env", "trend_trader"], "涨跌幅百分比"),
    }

    # 成交量/成交额字段
    VOLUME_FIELDS = {
        "volume": FieldUsageInfo("volume", "volume", "critical", ["opportunity_trader", "market_env"], "成交量"),
        "amount": FieldUsageInfo("amount", "volume", "important", ["opportunity_trader"], "成交额"),
        "turnover_rate": FieldUsageInfo("turnover_rate", "volume", "important", ["opportunity_trader"], "换手率"),
    }

    # 财务核心字段
    FINANCIAL_FIELDS = {
        "report_date": FieldUsageInfo("report_date", "date", "critical", ["stable_trader"], "财报发布日期"),
        "total_assets": FieldUsageInfo("total_assets", "financial", "important", ["stable_trader"], "总资产"),
        "total_liabilities": FieldUsageInfo("total_liabilities", "financial", "important", ["stable_trader"], "总负债"),
        "revenue": FieldUsageInfo("revenue", "financial", "critical", ["stable_trader"], "营业收入"),
        "net_profit": FieldUsageInfo("net_profit", "financial", "critical", ["stable_trader"], "净利润"),
        "eps": FieldUsageInfo("eps", "financial", "critical", ["stable_trader"], "每股收益"),
        "roe": FieldUsageInfo("roe", "financial", "critical", ["stable_trader"], "净资产收益率"),
        "pe_ratio": FieldUsageInfo("pe_ratio", "financial", "important", ["stable_trader"], "市盈率"),
        "pb_ratio": FieldUsageInfo("pb_ratio", "financial", "important", ["stable_trader"], "市净率"),
    }

    # 资金流向字段（机会型交易员关注）
    MONEY_FLOW_FIELDS = {
        "main_net_inflow": FieldUsageInfo(
            "main_net_inflow", "money_flow", "critical", ["opportunity_trader"], "主力净流入"
        ),
        "super_large_net_inflow": FieldUsageInfo(
            "super_large_net_inflow", "money_flow", "important", ["opportunity_trader"], "超大单净流入"
        ),
        "large_net_inflow": FieldUsageInfo(
            "large_net_inflow", "money_flow", "important", ["opportunity_trader"], "大单净流入"
        ),
        "medium_net_inflow": FieldUsageInfo(
            "medium_net_inflow", "money_flow", "optional", ["opportunity_trader"], "中单净流入"
        ),
        "small_net_inflow": FieldUsageInfo(
            "small_net_inflow", "money_flow", "optional", ["opportunity_trader"], "小单净流入"
        ),
    }

    # 技术指标字段（计算字段）
    TECHNICAL_FIELDS = {
        "ma5": FieldUsageInfo("ma5", "tech", "important", ["trend_trader"], "5日均线"),
        "ma10": FieldUsageInfo("ma10", "tech", "important", ["trend_trader"], "10日均线"),
        "ma20": FieldUsageInfo("ma20", "tech", "important", ["trend_trader"], "20日均线"),
        "rsi": FieldUsageInfo("rsi", "tech", "important", ["trend_trader"], "相对强弱指标"),
        "macd": FieldUsageInfo("macd", "tech", "important", ["trend_trader"], "MACD指标"),
        "volatility": FieldUsageInfo("volatility", "tech", "important", ["market_env"], "波动率"),
        # 新增：布林带指标
        "bb_upper": FieldUsageInfo(
            "bb_upper", "tech", "important", ["trend_trader", "opportunity_trader"], "布林带上轨"
        ),
        "bb_middle": FieldUsageInfo(
            "bb_middle", "tech", "important", ["trend_trader", "opportunity_trader"], "布林带中轨"
        ),
        "bb_lower": FieldUsageInfo(
            "bb_lower", "tech", "important", ["trend_trader", "opportunity_trader"], "布林带下轨"
        ),
        # 新增：EMA指标（作为MACD计算基础）
        "ema_12": FieldUsageInfo("ema_12", "tech", "important", ["trend_trader"], "12日指数移动平均"),
        "ema_26": FieldUsageInfo("ema_26", "tech", "important", ["trend_trader"], "26日指数移动平均"),
        # 新增：MACD分解指标
        "dif": FieldUsageInfo("dif", "tech", "important", ["trend_trader"], "MACD DIF线"),
        "dea": FieldUsageInfo("dea", "tech", "important", ["trend_trader"], "MACD DEA线"),
        # 新增：环境指标
        "amount_pulse": FieldUsageInfo("amount_pulse", "tech", "critical", ["market_env"], "成交额脉冲指标"),
        "rs_relative_strength": FieldUsageInfo(
            "rs_relative_strength", "tech", "critical", ["market_env"], "相对强度指标"
        ),
        "parkinson_vol": FieldUsageInfo("parkinson_vol", "tech", "critical", ["market_env"], "Parkinson波动率"),
        "heat_score": FieldUsageInfo("heat_score", "tech", "critical", ["market_env"], "市场热度得分"),
    }

    # 市场环境字段
    MARKET_ENV_FIELDS = {
        "market_cap": FieldUsageInfo("market_cap", "market", "important", ["market_env", "stable_trader"], "总市值"),
        "circ_mv": FieldUsageInfo("circ_mv", "market", "important", ["market_env"], "流通市值"),
        "industry": FieldUsageInfo("industry", "market", "important", ["market_env"], "所属行业"),
        "concept": FieldUsageInfo("concept", "market", "optional", ["market_env"], "概念板块"),
    }

    @classmethod
    def get_all_fields(cls) -> Dict[str, FieldUsageInfo]:
        """返回所有字段"""
        all_fields = {}
        all_fields.update(cls.PRICE_FIELDS)
        all_fields.update(cls.VOLUME_FIELDS)
        all_fields.update(cls.FINANCIAL_FIELDS)
        all_fields.update(cls.MONEY_FLOW_FIELDS)
        all_fields.update(cls.TECHNICAL_FIELDS)
        all_fields.update(cls.MARKET_ENV_FIELDS)
        return all_fields

    @classmethod
    def get_fields_for_role(cls, role: str) -> Set[str]:
        """根据角色返回所需字段"""
        all_fields = cls.get_all_fields()
        return {name for name, info in all_fields.items() if role in info.primary_users or "all" in info.primary_users}

    @classmethod
    def get_critical_fields(cls) -> Set[str]:
        """返回所有关键字段"""
        all_fields = cls.get_all_fields()
        return {name for name, info in all_fields.items() if info.importance == "critical"}

    @classmethod
    def get_stock_data_fields(cls) -> List[str]:
        """股票日线/分钟数据的字段"""
        fields = list(cls.PRICE_FIELDS.keys()) + list(cls.VOLUME_FIELDS.keys())
        # 排除可计算字段
        return [f for f in fields if f not in ["pre_close", "change"]]

    @classmethod
    def get_index_data_fields(cls) -> List[str]:
        """指数数据字段（包含价格和成交量字段，支持分钟级数据）"""
        # 指数分钟级数据可能包含 volume/amount，为保持兼容性，放宽字段限制
        fields = list(cls.PRICE_FIELDS.keys()) + list(cls.VOLUME_FIELDS.keys())
        # 排除可计算字段
        return [f for f in fields if f not in ["pre_close", "change"]]

    @classmethod
    def get_financial_data_fields(cls) -> List[str]:
        """财务数据字段"""
        return list(cls.FINANCIAL_FIELDS.keys())


# 角色字段分配表（用于验证和指导）
ROLE_FIELD_ALLOCATION = {
    "market_env_analyzer": StandardFieldsPool.get_fields_for_role("market_env"),
    "trend_trader": StandardFieldsPool.get_fields_for_role("trend_trader"),
    "stable_trader": StandardFieldsPool.get_fields_for_role("stable_trader"),
    "opportunity_trader": StandardFieldsPool.get_fields_for_role("opportunity_trader"),
}
