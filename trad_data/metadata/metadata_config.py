"""元数据配置文件

定义各数据类型的元数据结构规范和配置参数。
"""

from datetime import datetime
from typing import Any

from config.path_manager import get_path_manager

# 元数据文件版本
METADATA_VERSION = "1.0.0"

# 默认元数据结构模板
DEFAULT_METADATA_TEMPLATE = {
    "version": METADATA_VERSION,
    "data_type": "",
    "created_at": None,
    "updated_at": None,
    "summary": {
        "file_count": 0,
        "total_size_bytes": 0,
        "total_size_mb": 0.0,
        "date_range_start": None,
        "date_range_end": None,
        "date_range_days": 0,
        "status": "unknown",  # healthy, warning, error, unknown
        "quality_score": 0.0,  # 0-100
        "quality_issues_count": 0,
        "last_scan_time": None,
    },
    "files": [],
    "quality_issues": [],
    "cache_info": {"cache_enabled": True, "cache_hit_rate": 0.0, "last_cache_update": None},
}

# 各数据类型的特定配置
DATA_TYPE_CONFIGS = {
    "stock": {
        "display_name": "股票日线数据",
        "description": "股票日线价格、成交量等OHLC数据",
        # SSOT: 股票日线已收敛到 stock/stock_daily（date snapshot + per-symbol）。
        # 这里使用目录根以覆盖 daily/ 与 symbol/ 子目录。
        "data_directory": "unified/raw/stock/stock_daily",
        "metadata_storage": "storage/stock",  # 相对metadata根
        "file_patterns": ["*daily*.csv", "*_daily.csv", "*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "key_columns": ["open", "high", "low", "close", "volume", "amount"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "price_data_valid",
            "volume_data_valid",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 12,
        "scan_interval_hours": 3,  # 每3小时扫描一次，交易日收盘后额外扫描
    },
    "stock_minute": {
        "display_name": "股票分钟数据",
        "description": "股票分钟级价格、成交量等高频数据",
        "data_directory": "unified/raw/stock/minute",
        "metadata_storage": "storage/stock_minute",
        "file_patterns": ["*minute*.csv", "*_minute.csv", "*1min*.csv", "*.csv"],
        "date_columns": ["datetime", "timestamp", "date", "Date", "DATE", "trade_time"],
        "key_columns": ["open", "high", "low", "close", "volume", "amount"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "price_data_valid",
            "volume_data_valid",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 6,
        "scan_interval_hours": 3,  # 分钟数据也调整为3小时，减少扫描频率
    },
    "stock_fundamental": {
        "display_name": "股票基本面数据",
        "description": "股本结构、市值、估值指标等基本面数据",
        "data_directory": "unified/raw/stock/fundamental",
        "metadata_storage": "storage/stock_fundamental",
        "file_patterns": [
            "*share_capital*.csv",
            "*daily_basic*.csv",
            "*fundamental*.csv",
            "*basic_info*.csv",
            "*.csv",
        ],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "key_columns": [
            "total_shares",
            "float_shares",
            "free_shares",  # 股本字段
            "total_market_value",
            "float_market_value",  # 市值字段
            "pe_ratio",
            "pb_ratio",
            "ps_ratio",
            "pcf_ratio",  # 估值字段
        ],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "share_data_valid",
            "market_value_valid",
            "valuation_ratios_valid",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 3,  # 每3小时扫描一次，交易日收盘后额外扫描
    },
    "stock_technical": {
        "display_name": "股票技术指标数据",
        "description": "技术分析指标、量价关系等衍生数据",
        "data_directory": "unified/raw/stock/technical",
        "metadata_storage": "storage/stock_technical",
        "file_patterns": ["*technical*.csv", "*indicator*.csv", "*ta*.csv", "*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "key_columns": ["ma5", "ma10", "ma20", "rsi", "macd", "kdj", "bollinger"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "indicator_data_valid",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 12,
        "scan_interval_hours": 3,  # 每3小时扫描一次，交易日收盘后额外扫描
    },
    "news": {
        "display_name": "新闻数据",
        "description": "财经新闻、公告、研报等文本数据",
        "data_directory": "unified/raw/news",
        "metadata_storage": "storage/news",
        "file_patterns": ["*.csv", "*.json", "*news*.csv", "*announcement*.csv"],
        "date_columns": ["date", "Date", "DATE", "publish_date", "created_at", "日期", "发布日期"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "text_content_valid",
            "encoding_check",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 48,
        "scan_interval_hours": 3,  # 新闻数据也调整为3小时扫描
    },
    "share_capital": {
        "display_name": "股本数据",
        "description": "股本结构、市值、估值指标等基本面数据",
        "data_directory": "unified/raw/stock/share_capital",
        "metadata_storage": "storage/share_capital",
        "file_patterns": [
            "*share_capital*.csv",
            "*daily_basic*.csv",
            "*fundamental*.csv",
            "*basic_info*.csv",
        ],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "key_columns": [
            "total_shares",
            "float_shares",
            "free_shares",  # 股本字段
            "total_market_value",
            "float_market_value",  # 市值字段
            "pe_ratio",
            "pb_ratio",
            "ps_ratio",
            "pcf_ratio",  # 估值字段
        ],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "share_data_valid",
            "market_value_valid",
            "valuation_ratios_valid",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 3,  # 每3小时扫描一次，交易日收盘后额外扫描
    },
    "policy": {
        "display_name": "政策数据",
        "description": "政策法规、监管公告、行业政策等数据",
        "data_directory": "unified/raw/policy",
        "metadata_storage": "storage/policy",
        "file_patterns": ["*.csv", "*.json", "*policy*.csv", "*regulation*.csv"],
        "date_columns": [
            "date",
            "Date",
            "DATE",
            "publish_date",
            "effective_date",
            "日期",
            "发布日期",
            "生效日期",
        ],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "policy_content_valid",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 72,
        "scan_interval_hours": 6,  # 政策数据更新频率较低，6小时扫描一次
    },
    "fund_data": {
        "display_name": "基金数据",
        "description": "基金相关数据（统一类型）",
        "data_directory": "unified/raw/fund/flow",
        "metadata_storage": "storage/fund_data",
        "file_patterns": [
            "*.csv",
            "*fund*.csv",
            "*基金*.csv",
            "*dragon_tiger*.csv",
            "*enhanced_money*.csv",
            "*institutional*.csv",
            "*money_flow*.csv",
            "*capital_flow*.csv",
        ],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "data_completeness",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 3,  # 基金数据每3小时扫描一次
    },
    "enhanced_money_flow": {
        "display_name": "增强资金流数据",
        "description": "资金流强化数据（与基金流向类共用存储结构）",
        "data_directory": "unified/raw/fund/enhanced_money_flow",
        "metadata_storage": "storage/enhanced_money_flow",
        "file_patterns": [
            "*enhanced_money*.csv",
            "*money_flow*.csv",
            "*capital_flow*.csv",
            "*.csv",
        ],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "data_completeness",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 3,
    },
    "index_daily": {
        "display_name": "指数日线数据",
        "description": "指数价格和成交量数据",
        "data_directory": "unified/raw/index/daily",
        "metadata_storage": "storage/index_daily",
        "file_patterns": ["*index*.csv", "*指数*.csv", "*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "key_columns": ["open", "high", "low", "close", "volume", "amount"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "price_data_valid",
            "volume_data_valid",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 12,
        "scan_interval_hours": 3,  # 指数日线数据每3小时扫描一次
    },
    "stock_basic": {
        "display_name": "股票基本信息",
        "description": "股票基本信息和上市状态",
        "data_directory": "unified/raw/stock/basic",
        "metadata_storage": "storage/stock_basic",
        "file_patterns": ["*basic*.csv", "*股票基本*.csv", "*.csv"],
        "date_columns": ["date", "Date", "DATE", "list_date", "delist_date", "日期", "上市日期"],
        "key_columns": ["ts_code", "symbol", "name", "area", "industry", "market"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "data_completeness",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 48,
        "scan_interval_hours": 6,  # 股票基本信息更新频率较低，6小时扫描一次
    },
    "dragon_tiger_list": {
        "display_name": "龙虎榜数据",
        "description": "每日龙虎榜数据，包含机构和游资的交易明细",
        "data_directory": "unified/raw/dragon_tiger",  # canonical SSOT dir (trade-date snapshots)
        "metadata_storage": "storage/dragon_tiger_list",
        "file_patterns": ["*dragon_tiger*.csv", "*龙虎榜*.csv", "*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "日期", "交易日期"],
        "key_columns": [
            "symbol",
            "code",
            "股票代码",
            "buy_amount",
            "sell_amount",
            "买入金额",
            "卖出金额",
            "institution_name",
            "机构名称",
        ],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "data_completeness",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 3,
    },
    "institutional_flow": {
        "display_name": "机构资金流数据",
        "description": "机构资金流向数据，追踪机构投资者的交易行为",
        "data_directory": "unified/raw/fund/institutional_flow",
        "metadata_storage": "storage/institutional_flow",
        "file_patterns": ["*institutional*.csv", "*机构资金*.csv", "*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "日期", "交易日期"],
        "key_columns": [
            "symbol",
            "code",
            "股票代码",
            "institutional_inflow",
            "institutional_outflow",
            "机构流入",
            "机构流出",
            "institution_type",
            "机构类型",
        ],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "data_completeness",
            "duplicate_detection",
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 3,
    },
}

# 数据质量检查配置
QUALITY_CHECK_CONFIGS = {
    "file_exists": {
        "name": "文件存在性检查",
        "description": "检查数据文件是否存在",
        "severity": "error",
    },
    "file_readable": {
        "name": "文件可读性检查",
        "description": "检查数据文件是否可读",
        "severity": "error",
    },
    "date_range_valid": {
        "name": "日期范围有效性检查",
        "description": "检查日期范围是否合理",
        "severity": "warning",
    },
    "data_completeness": {
        "name": "数据完整性检查",
        "description": "检查数据是否完整，无缺失值过多",
        "severity": "warning",
    },
    "duplicate_detection": {
        "name": "重复数据检测",
        "description": "检测是否存在重复数据",
        "severity": "info",
    },
    "price_data_valid": {
        "name": "价格数据有效性检查",
        "description": "检查股票价格数据是否合理",
        "severity": "warning",
    },
    "volume_data_valid": {
        "name": "成交量数据有效性检查",
        "description": "检查成交量数据是否合理",
        "severity": "warning",
    },
    "text_content_valid": {
        "name": "文本内容有效性检查",
        "description": "检查文本内容是否有效",
        "severity": "warning",
    },
    "encoding_check": {
        "name": "编码格式检查",
        "description": "检查文件编码格式",
        "severity": "info",
    },
    "policy_content_valid": {
        "name": "政策内容有效性检查",
        "description": "检查政策内容是否完整",
        "severity": "warning",
    },
    "share_data_valid": {
        "name": "股本数据有效性检查",
        "description": "检查股本数据是否合理（总股本、流通股本等）",
        "severity": "warning",
    },
    "market_value_valid": {
        "name": "市值数据有效性检查",
        "description": "检查市值数据是否合理",
        "severity": "warning",
    },
    "valuation_ratios_valid": {
        "name": "估值比率有效性检查",
        "description": "检查PE、PB等估值比率是否合理",
        "severity": "warning",
    },
    "indicator_data_valid": {
        "name": "技术指标数据有效性检查",
        "description": "检查技术指标数据是否合理（MA、RSI、MACD等）",
        "severity": "warning",
    },
}

# 数据状态定义
DATA_STATUS = {
    "healthy": {
        "name": "健康",
        "description": "数据完整，无质量问题",
        "color": "green",
        "icon": "✅",
    },
    "warning": {
        "name": "警告",
        "description": "数据基本可用，但存在一些质量问题",
        "color": "yellow",
        "icon": "⚠️",
    },
    "error": {
        "name": "错误",
        "description": "数据存在严重问题，不建议使用",
        "color": "red",
        "icon": "❌",
    },
    "unknown": {
        "name": "未知",
        "description": "数据状态未知，需要进一步检查",
        "color": "gray",
        "icon": "❓",
    },
}


def _abspath_for_data(path_str: str) -> str:
    """标准化数据目录：
    - 相对路径：视为 unified 子路径，经 PathManager 解析；
    - 绝对路径且前缀为 /app/trad_data/unified：提取相对子路径后经 PathManager 解析；
    - 其它绝对路径：按原值返回（避免误改非标准根）。
    """
    if not path_str:
        return path_str

    pm = get_path_manager()
    s = str(path_str)
    prefix = "/app/trad_data/unified/"

    if s.startswith(prefix):
        sub = s[len(prefix) :]
        return str(pm.get_data_path(sub))

    # 非以 / 开头，按相对路径处理
    if not s.startswith("/"):
        return str(pm.get_data_path(s))

    # 其它绝对路径，保持不变
    return s


def _abspath_for_metadata(path_str: str) -> str:
    """标准化元数据目录：
    - 相对路径：视为 metadata 子路径，经 PathManager 解析；
    - 绝对路径且前缀为 /app/trad_data/metadata：提取相对子路径后经 PathManager 解析；
    - 其它绝对路径：按原值返回（避免误改非标准根）。
    """
    if not path_str:
        return path_str

    pm = get_path_manager()
    s = str(path_str)
    prefix = "/app/trad_data/metadata/"

    if s.startswith(prefix):
        sub = s[len(prefix) :]
        return str(pm.get_metadata_dir(sub))

    if not s.startswith("/"):
        return str(pm.get_metadata_dir(s))

    return s


def get_data_type_config(data_type: str) -> dict[str, Any]:
    """获取指定数据类型的配置

    返回时将data_directory与metadata_storage标准化为基于 PathManager 的绝对路径，避免硬编码。
    """
    if data_type not in DATA_TYPE_CONFIGS:
        raise ValueError(
            f"不支持的数据类型: {data_type}. 支持的类型: {list(DATA_TYPE_CONFIGS.keys())}",
        )

    cfg = DATA_TYPE_CONFIGS[data_type].copy()

    # 统一解析目录（相对与标准绝对路径均归一到 PathManager）
    raw_dir = cfg.get("data_directory")
    if raw_dir:
        cfg["data_directory"] = _abspath_for_data(raw_dir)

    meta_dir = cfg.get("metadata_storage")
    if meta_dir:
        cfg["metadata_storage"] = _abspath_for_metadata(meta_dir)

    return cfg


def get_quality_check_config(check_name: str) -> dict[str, Any]:
    """获取质量检查配置

    Args:
        check_name: 检查名称

    Returns:
        质量检查配置字典

    """
    return QUALITY_CHECK_CONFIGS.get(
        check_name,
        {"name": check_name, "description": "未知检查", "severity": "info"},
    )


def get_status_info(status: str) -> dict[str, Any]:
    """获取状态信息

    Args:
        status: 状态名称

    Returns:
        状态信息字典

    """
    return DATA_STATUS.get(status, DATA_STATUS["unknown"])


def create_metadata_template(data_type: str) -> dict[str, Any]:
    """创建指定数据类型的元数据模板

    Args:
        data_type: 数据类型

    Returns:
        元数据模板字典

    """
    template = DEFAULT_METADATA_TEMPLATE.copy()
    template["data_type"] = data_type
    template["created_at"] = datetime.now().isoformat()
    template["updated_at"] = datetime.now().isoformat()

    return template
