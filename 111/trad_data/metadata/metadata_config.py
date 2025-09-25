"""元数据配置文件

定义各数据类型的元数据结构规范和配置参数。
"""

from datetime import datetime
from typing import Any, Dict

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
        "last_scan_time": None
    },
    "files": [],
    "quality_issues": [],
    "cache_info": {
        "cache_enabled": True,
        "cache_hit_rate": 0.0,
        "last_cache_update": None
    }
}

# 各数据类型的特定配置
DATA_TYPE_CONFIGS = {
    "fund": {
        "display_name": "资金数据",
        "description": "股票资金流向、大单净流入等资金相关数据",
        "data_directory": "/app/trad_data/unified/raw/fund",
        "metadata_storage": "/app/trad_data/metadata/storage/fund",
        "file_patterns": ["*.csv", "*fund*.csv", "*capital*.csv", "*money*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "fund_data_types": [
            "moneyflow", "capital_flow", "main_money", "retail_money",
            "net_inflow", "big_order", "small_order", "medium_order"
        ],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "data_completeness",
            "duplicate_detection"
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 6
    },
    "stock": {
        "display_name": "股票数据",
        "description": "股票价格、成交量、技术指标等股票相关数据",
        "data_directory": "/app/trad_data/unified/raw/stock",
        "metadata_storage": "/app/trad_data/metadata/storage/stock",
        "file_patterns": ["*.csv", "*stock*.csv", "*price*.csv", "*ohlc*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "price_data_valid",
            "volume_data_valid",
            "duplicate_detection"
        ],
        "cache_ttl_hours": 12,
        "scan_interval_hours": 4
    },
    "news": {
        "display_name": "新闻数据",
        "description": "财经新闻、公告、研报等文本数据",
        "data_directory": "/app/trad_data/unified/raw/news",
        "metadata_storage": "/app/trad_data/metadata/storage/news",
        "file_patterns": ["*.csv", "*.json", "*news*.csv", "*announcement*.csv"],
        "date_columns": ["date", "Date", "DATE", "publish_date", "created_at", "日期", "发布日期"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "text_content_valid",
            "encoding_check",
            "duplicate_detection"
        ],
        "cache_ttl_hours": 48,
        "scan_interval_hours": 12
    },
    "share_capital": {
        "display_name": "股本数据",
        "description": "股本结构、市值、估值指标等基本面数据",
        "data_directory": "/app/trad_data/unified/raw/stock/fundamental",
        "metadata_storage": "/app/trad_data/metadata/storage/share_capital",
        "file_patterns": ["*share_capital*.csv", "*daily_basic*.csv", "*fundamental*.csv", "*basic_info*.csv"],
        "date_columns": ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        "key_columns": [
            "total_shares", "float_shares", "free_shares",  # 股本字段
            "total_market_value", "float_market_value",    # 市值字段
            "pe_ratio", "pb_ratio", "ps_ratio", "pcf_ratio" # 估值字段
        ],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "share_data_valid",
            "market_value_valid",
            "valuation_ratios_valid",
            "duplicate_detection"
        ],
        "cache_ttl_hours": 24,
        "scan_interval_hours": 6
    },
    "policy": {
        "display_name": "政策数据",
        "description": "政策法规、监管公告、行业政策等数据",
        "data_directory": "/app/trad_data/unified/raw/policy",
        "metadata_storage": "/app/trad_data/metadata/storage/policy",
        "file_patterns": ["*.csv", "*.json", "*policy*.csv", "*regulation*.csv"],
        "date_columns": ["date", "Date", "DATE", "publish_date", "effective_date", "日期", "发布日期", "生效日期"],
        "quality_checks": [
            "file_exists",
            "file_readable",
            "date_range_valid",
            "policy_content_valid",
            "duplicate_detection"
        ],
        "cache_ttl_hours": 72,
        "scan_interval_hours": 24
    }
}

# 数据质量检查配置
QUALITY_CHECK_CONFIGS = {
    "file_exists": {
        "name": "文件存在性检查",
        "description": "检查数据文件是否存在",
        "severity": "error"
    },
    "file_readable": {
        "name": "文件可读性检查",
        "description": "检查数据文件是否可读",
        "severity": "error"
    },
    "date_range_valid": {
        "name": "日期范围有效性检查",
        "description": "检查日期范围是否合理",
        "severity": "warning"
    },
    "data_completeness": {
        "name": "数据完整性检查",
        "description": "检查数据是否完整，无缺失值过多",
        "severity": "warning"
    },
    "duplicate_detection": {
        "name": "重复数据检测",
        "description": "检测是否存在重复数据",
        "severity": "info"
    },
    "price_data_valid": {
        "name": "价格数据有效性检查",
        "description": "检查股票价格数据是否合理",
        "severity": "warning"
    },
    "volume_data_valid": {
        "name": "成交量数据有效性检查",
        "description": "检查成交量数据是否合理",
        "severity": "warning"
    },
    "text_content_valid": {
        "name": "文本内容有效性检查",
        "description": "检查文本内容是否有效",
        "severity": "warning"
    },
    "encoding_check": {
        "name": "编码格式检查",
        "description": "检查文件编码格式",
        "severity": "info"
    },
    "policy_content_valid": {
        "name": "政策内容有效性检查",
        "description": "检查政策内容是否完整",
        "severity": "warning"
    }
}

# 数据状态定义
DATA_STATUS = {
    "healthy": {
        "name": "健康",
        "description": "数据完整，无质量问题",
        "color": "green",
        "icon": "✅"
    },
    "warning": {
        "name": "警告",
        "description": "数据基本可用，但存在一些质量问题",
        "color": "yellow",
        "icon": "⚠️"
    },
    "error": {
        "name": "错误",
        "description": "数据存在严重问题，不建议使用",
        "color": "red",
        "icon": "❌"
    },
    "unknown": {
        "name": "未知",
        "description": "数据状态未知，需要进一步检查",
        "color": "gray",
        "icon": "❓"
    }
}


def get_data_type_config(data_type: str) -> Dict[str, Any]:
    """获取指定数据类型的配置
    
    Args:
        data_type: 数据类型
        
    Returns:
        数据类型配置字典
        
    Raises:
        ValueError: 不支持的数据类型
    """
    if data_type not in DATA_TYPE_CONFIGS:
        raise ValueError(
            f"不支持的数据类型: {data_type}. "
            f"支持的类型: {list(DATA_TYPE_CONFIGS.keys())}"
        )
    
    return DATA_TYPE_CONFIGS[data_type].copy()


def get_quality_check_config(check_name: str) -> Dict[str, Any]:
    """获取质量检查配置
    
    Args:
        check_name: 检查名称
        
    Returns:
        质量检查配置字典
    """
    return QUALITY_CHECK_CONFIGS.get(check_name, {
        "name": check_name,
        "description": "未知检查",
        "severity": "info"
    })


def get_status_info(status: str) -> Dict[str, Any]:
    """获取状态信息
    
    Args:
        status: 状态名称
        
    Returns:
        状态信息字典
    """
    return DATA_STATUS.get(status, DATA_STATUS["unknown"])


def create_metadata_template(data_type: str) -> Dict[str, Any]:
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
