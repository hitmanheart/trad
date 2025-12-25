"""告警业务逻辑模块

此模块提供告警相关的业务逻辑函数（Mock数据）。
采用纯函数设计，供主脚本调用。
"""

from datetime import datetime, timedelta


def get_realtime_alerts_mock() -> list[dict]:
    """获取实时告警数据（Mock）

    Returns:
        list[dict]: 实时告警列表
    """
    return [
        {
            "id": "ALT001",
            "title": "股票价格异常波动",
            "severity": "high",
            "type": "price",
            "symbol": "600519.SH",
            "message": "贵州茅台价格5分钟内上涨超过3%",
            "timestamp": datetime.now() - timedelta(minutes=2),
            "status": "active",
        },
        {
            "id": "ALT002",
            "title": "成交量异常",
            "severity": "medium",
            "type": "volume",
            "symbol": "000001.SZ",
            "message": "平安银行成交量突破日均值2倍",
            "timestamp": datetime.now() - timedelta(minutes=5),
            "status": "active",
        },
        {
            "id": "ALT003",
            "title": "涨停板监测",
            "severity": "info",
            "type": "limit_up",
            "symbol": "300750.SZ",
            "message": "宁德时代触及涨停板",
            "timestamp": datetime.now() - timedelta(minutes=10),
            "status": "active",
        },
        {
            "id": "ALT004",
            "title": "资金流向异常",
            "severity": "high",
            "type": "money_flow",
            "symbol": "601318.SH",
            "message": "中国平安资金净流出超过5亿",
            "timestamp": datetime.now() - timedelta(minutes=15),
            "status": "active",
        },
        {
            "id": "ALT005",
            "title": "技术指标突破",
            "severity": "medium",
            "type": "indicator",
            "symbol": "000858.SZ",
            "message": "五粮液MACD金叉",
            "timestamp": datetime.now() - timedelta(minutes=20),
            "status": "active",
        },
    ]


def get_filtered_alerts_mock(
    search_term: str | None = None,
    severity_filter: str | None = None,
    date_filter: tuple | None = None,
) -> list[dict]:
    """获取过滤后的告警历史（Mock）

    Args:
        search_term: 搜索关键词
        severity_filter: 严重程度过滤（"all", "high", "medium", "info"）
        date_filter: 日期范围过滤（start_date, end_date）

    Returns:
        list[dict]: 过滤后的告警列表
    """
    # 生成Mock历史数据
    base_alerts = [
        {
            "id": f"ALT{i:03d}",
            "title": ["价格异常", "成交量异常", "涨停监测", "资金流向", "技术指标"][i % 5],
            "severity": ["high", "medium", "info"][i % 3],
            "type": ["price", "volume", "limit_up", "money_flow", "indicator"][i % 5],
            "symbol": (
                f"{['600519', '000001', '300750', '601318', '000858'][i % 5]}"
                f".{'SH' if i % 2 == 0 else 'SZ'}"
            ),
            "message": f"告警消息 {i}",
            "timestamp": datetime.now() - timedelta(hours=i),
            "status": "resolved" if i % 3 == 0 else "active",
        }
        for i in range(1, 51)
    ]

    # 应用过滤条件
    filtered = base_alerts

    if search_term:
        filtered = [
            alert
            for alert in filtered
            if search_term.lower() in alert["title"].lower()
            or search_term.lower() in alert["symbol"].lower()
            or search_term.lower() in alert["message"].lower()
        ]

    if severity_filter and severity_filter != "all":
        filtered = [alert for alert in filtered if alert["severity"] == severity_filter]

    if date_filter:
        start_date, end_date = date_filter
        filtered = [
            alert for alert in filtered if start_date <= alert["timestamp"].date() <= end_date
        ]

    return filtered


def load_alert_config_mock() -> dict:
    """加载告警配置（Mock）

    Returns:
        dict: 告警配置信息
    """
    return {
        "rules": [
            {
                "id": "RULE001",
                "name": "价格异常波动规则",
                "type": "price",
                "enabled": True,
                "threshold": 3.0,
                "timeframe": "5分钟",
                "severity": "high",
                "notification": ["邮件", "短信"],
            },
            {
                "id": "RULE002",
                "name": "成交量监控规则",
                "type": "volume",
                "enabled": True,
                "threshold": 2.0,
                "timeframe": "1小时",
                "severity": "medium",
                "notification": ["邮件"],
            },
            {
                "id": "RULE003",
                "name": "涨停板提醒",
                "type": "limit_up",
                "enabled": True,
                "threshold": 1.0,
                "timeframe": "实时",
                "severity": "info",
                "notification": ["APP推送"],
            },
            {
                "id": "RULE004",
                "name": "资金流向监控",
                "type": "money_flow",
                "enabled": False,
                "threshold": 500000000,
                "timeframe": "1天",
                "severity": "high",
                "notification": ["邮件", "短信", "APP推送"],
            },
            {
                "id": "RULE005",
                "name": "技术指标突破",
                "type": "indicator",
                "enabled": True,
                "threshold": 0.0,
                "timeframe": "1小时",
                "severity": "medium",
                "notification": ["邮件"],
            },
        ],
        "global_settings": {
            "max_alerts_per_hour": 100,
            "alert_retention_days": 30,
            "enable_sound": True,
            "enable_popup": False,
        },
    }
