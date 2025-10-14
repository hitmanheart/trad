"""标准字段池定义 - 系统中所有标准字段的声明、分类与使用指导为不同角色/模块提供字段分配"""

from dataclasses import dataclass
from typing import ClassVar


@dataclass
class FieldUsageInfo:
    """字段使用信息"""

    name: str
    dtype: str  # 'float', 'int', 'string', 'datetime'
    category: str  # 'price', 'volume', 'financial', 'market', 'tech', 'date', 'basic'
    importance: str  # 'critical', 'important', 'optional'
    primary_users: list[str]  # 主要使用该字段的角色或模块
    description: str


class StandardFieldsPool:
    """标准字段池：系统中所有可用的标准字段"""

    # 核心价格字段
    PRICE_FIELDS: ClassVar[dict[str, FieldUsageInfo]] = {
        "date": FieldUsageInfo("date", "datetime", "date", "critical", ["all"], "日期"),
        "symbol": FieldUsageInfo("symbol", "string", "basic", "critical", ["all"], "股票代码"),
        "open": FieldUsageInfo(
            "open",
            "float",
            "price",
            "critical",
            ["trend_trader", "stable_trader"],
            "开盘价",
        ),
        "high": FieldUsageInfo(
            "high",
            "float",
            "price",
            "critical",
            ["trend_trader", "market_env"],
            "最高价",
        ),
        "low": FieldUsageInfo(
            "low",
            "float",
            "price",
            "critical",
            ["trend_trader", "market_env"],
            "最低价",
        ),
        "close": FieldUsageInfo("close", "float", "price", "critical", ["all"], "收盘价"),
        "pre_close": FieldUsageInfo(
            "pre_close",
            "float",
            "price",
            "optional",
            [],
            "前收盘价（可计算得出）",
        ),
        "change": FieldUsageInfo(
            "change",
            "float",
            "price",
            "optional",
            [],
            "涨跌幅（可计算得出）",
        ),
        "pct_chg": FieldUsageInfo(
            "pct_chg",
            "float",
            "price",
            "important",
            ["market_env", "trend_trader"],
            "涨跌幅百分比",
        ),
    }

    # 成交量/成交额字段
    VOLUME_FIELDS: ClassVar[dict[str, FieldUsageInfo]] = {
        "volume": FieldUsageInfo(
            "volume",
            "float",
            "volume",
            "critical",
            ["opportunity_trader", "market_env"],
            "成交量",
        ),
        "amount": FieldUsageInfo(
            "amount",
            "float",
            "volume",
            "important",
            ["opportunity_trader"],
            "成交额",
        ),
        "turnover_rate": FieldUsageInfo(
            "turnover_rate",
            "float",
            "volume",
            "important",
            ["opportunity_trader"],
            "换手率",
        ),
    }

    # 财务核心字段
    FINANCIAL_FIELDS: ClassVar[dict[str, FieldUsageInfo]] = {
        "report_date": FieldUsageInfo(
            "report_date",
            "datetime",
            "date",
            "critical",
            ["stable_trader"],
            "财报发布日期",
        ),
        "total_assets": FieldUsageInfo(
            "total_assets",
            "float",
            "financial",
            "important",
            ["stable_trader"],
            "总资产",
        ),
        "total_liabilities": FieldUsageInfo(
            "total_liabilities",
            "float",
            "financial",
            "important",
            ["stable_trader"],
            "总负债",
        ),
        "revenue": FieldUsageInfo(
            "revenue",
            "float",
            "financial",
            "critical",
            ["stable_trader"],
            "营业收入",
        ),
        "net_profit": FieldUsageInfo(
            "net_profit",
            "float",
            "financial",
            "critical",
            ["stable_trader"],
            "净利润",
        ),
        "eps": FieldUsageInfo(
            "eps",
            "float",
            "financial",
            "critical",
            ["stable_trader"],
            "每股收益",
        ),
        "roe": FieldUsageInfo(
            "roe",
            "float",
            "financial",
            "critical",
            ["stable_trader"],
            "净资产收益率",
        ),
        "pe_ratio": FieldUsageInfo(
            "pe_ratio",
            "float",
            "financial",
            "important",
            ["stable_trader"],
            "市盈率",
        ),
        "pb_ratio": FieldUsageInfo(
            "pb_ratio",
            "float",
            "financial",
            "important",
            ["stable_trader"],
            "市净率",
        ),
    }

    # 资金流向字段（机会型交易员关注）
    MONEY_FLOW_FIELDS: ClassVar[dict[str, FieldUsageInfo]] = {
        "main_net_inflow": FieldUsageInfo(
            "main_net_inflow",
            "float",
            "money_flow",
            "critical",
            ["opportunity_trader"],
            "主力净流入",
        ),
        "super_large_net_inflow": FieldUsageInfo(
            "super_large_net_inflow",
            "float",
            "money_flow",
            "important",
            ["opportunity_trader"],
            "超大单净流入",
        ),
        "large_net_inflow": FieldUsageInfo(
            "large_net_inflow",
            "float",
            "money_flow",
            "important",
            ["opportunity_trader"],
            "大单净流入",
        ),
        "medium_net_inflow": FieldUsageInfo(
            "medium_net_inflow",
            "float",
            "money_flow",
            "optional",
            ["opportunity_trader"],
            "中单净流入",
        ),
        "small_net_inflow": FieldUsageInfo(
            "small_net_inflow",
            "float",
            "money_flow",
            "optional",
            ["opportunity_trader"],
            "小单净流入",
        ),
    }

    # 技术指标字段（计算字段）
    TECHNICAL_FIELDS: ClassVar[dict[str, FieldUsageInfo]] = {
        "ma5": FieldUsageInfo("ma5", "float", "tech", "important", ["trend_trader"], "5日均线"),
        "ma10": FieldUsageInfo("ma10", "float", "tech", "important", ["trend_trader"], "10日均线"),
        "ma20": FieldUsageInfo("ma20", "float", "tech", "important", ["trend_trader"], "20日均线"),
        "rsi": FieldUsageInfo(
            "rsi",
            "float",
            "tech",
            "important",
            ["trend_trader"],
            "相对强弱指标",
        ),
        "macd": FieldUsageInfo("macd", "float", "tech", "important", ["trend_trader"], "MACD指标"),
        "volatility": FieldUsageInfo(
            "volatility",
            "float",
            "tech",
            "important",
            ["market_env"],
            "波动率",
        ),
        # 布林带
        "bb_upper": FieldUsageInfo(
            "bb_upper",
            "float",
            "tech",
            "important",
            ["trend_trader", "opportunity_trader"],
            "布林带上轨",
        ),
        "bb_middle": FieldUsageInfo(
            "bb_middle",
            "float",
            "tech",
            "important",
            ["trend_trader", "opportunity_trader"],
            "布林带中轨",
        ),
        "bb_lower": FieldUsageInfo(
            "bb_lower",
            "float",
            "tech",
            "important",
            ["trend_trader", "opportunity_trader"],
            "布林带下轨",
        ),
        # EMA
        "ema_12": FieldUsageInfo(
            "ema_12",
            "float",
            "tech",
            "important",
            ["trend_trader"],
            "12日指数移动平均",
        ),
        "ema_26": FieldUsageInfo(
            "ema_26",
            "float",
            "tech",
            "important",
            ["trend_trader"],
            "26日指数移动平均",
        ),
        # MACD 分解
        "dif": FieldUsageInfo("dif", "float", "tech", "important", ["trend_trader"], "MACD DIF线"),
        "dea": FieldUsageInfo("dea", "float", "tech", "important", ["trend_trader"], "MACD DEA线"),
        # 环境指标
        "amount_pulse": FieldUsageInfo(
            "amount_pulse",
            "float",
            "tech",
            "critical",
            ["market_env"],
            "成交额脉冲指标",
        ),
        "rs_relative_strength": FieldUsageInfo(
            "rs_relative_strength",
            "float",
            "tech",
            "critical",
            ["market_env"],
            "相对强度指标",
        ),
        "parkinson_vol": FieldUsageInfo(
            "parkinson_vol",
            "float",
            "tech",
            "critical",
            ["market_env"],
            "Parkinson波动率",
        ),
        "heat_score": FieldUsageInfo(
            "heat_score",
            "float",
            "tech",
            "critical",
            ["market_env"],
            "市场热度得分",
        ),
        # 其他技术指标
        "atr": FieldUsageInfo(
            "atr",
            "float",
            "tech",
            "important",
            ["trend_trader", "risk_manager"],
            "平均真实波幅",
        ),
        "kdj_k": FieldUsageInfo(
            "kdj_k",
            "float",
            "tech",
            "important",
            ["opportunity_trader"],
            "KDJ K值",
        ),
        "kdj_d": FieldUsageInfo(
            "kdj_d",
            "float",
            "tech",
            "important",
            ["opportunity_trader"],
            "KDJ D值",
        ),
        "kdj_j": FieldUsageInfo(
            "kdj_j",
            "float",
            "tech",
            "important",
            ["opportunity_trader"],
            "KDJ J值",
        ),
        "roc": FieldUsageInfo("roc", "float", "tech", "important", ["trend_trader"], "变动率指标"),
        "cci": FieldUsageInfo(
            "cci",
            "float",
            "tech",
            "important",
            ["opportunity_trader"],
            "商品通道指标",
        ),
    }

    # 市场环境字段
    MARKET_ENV_FIELDS: ClassVar[dict[str, FieldUsageInfo]] = {
        "market_cap": FieldUsageInfo(
            "market_cap",
            "float",
            "market",
            "important",
            ["market_env", "stable_trader"],
            "总市值",
        ),
        "circ_mv": FieldUsageInfo(
            "circ_mv",
            "float",
            "market",
            "important",
            ["market_env"],
            "流通市值",
        ),
        "industry": FieldUsageInfo(
            "industry",
            "string",
            "market",
            "important",
            ["market_env"],
            "所属行业",
        ),
        "concept": FieldUsageInfo(
            "concept",
            "string",
            "market",
            "optional",
            ["market_env"],
            "概念板块",
        ),
    }

    # ---------------- 公共方法 ----------------
    @classmethod
    def get_all_fields(cls) -> dict[str, FieldUsageInfo]:
        """返回所有字段字典"""
        all_fields: dict[str, FieldUsageInfo] = {}
        for group in [
            cls.PRICE_FIELDS,
            cls.VOLUME_FIELDS,
            cls.FINANCIAL_FIELDS,
            cls.MONEY_FLOW_FIELDS,
            cls.TECHNICAL_FIELDS,
            cls.MARKET_ENV_FIELDS,
        ]:
            all_fields.update(group)
        return all_fields

    @classmethod
    def get_fields_for_role(cls, role: str) -> set[str]:
        """根据角色返回所需字段集合"""
        all_fields = cls.get_all_fields()
        return {
            name
            for name, info in all_fields.items()
            if (role in info.primary_users) or ("all" in info.primary_users)
        }

    @classmethod
    def get_critical_fields(cls) -> set[str]:
        """返回所有关键字段名称集合"""
        all_fields = cls.get_all_fields()
        return {name for name, info in all_fields.items() if info.importance == "critical"}

    @classmethod
    def get_stock_data_fields(cls) -> list[str]:
        """股票日线/分钟数据的字段（去除可推导的字段）"""
        fields = list(cls.PRICE_FIELDS.keys()) + list(cls.VOLUME_FIELDS.keys())
        excluded = {"pre_close", "change"}
        return [f for f in fields if f not in excluded]

    @classmethod
    def get_index_data_fields(cls) -> list[str]:
        """指数数据字段（包含价格和成交量字段，支持分钟级数据）"""
        fields = list(cls.PRICE_FIELDS.keys()) + list(cls.VOLUME_FIELDS.keys())
        excluded = {"pre_close", "change"}
        return [f for f in fields if f not in excluded]

    @classmethod
    def get_financial_data_fields(cls) -> list[str]:
        """财务数据字段"""
        return list(cls.FINANCIAL_FIELDS.keys())
