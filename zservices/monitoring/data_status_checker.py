"""
文件路径：zservices/monitoring/data_status_checker.py
文件名：data_status_checker.py
主要职责：基于本地路径 SSOT（zinfra.config.path_settings）检查数据落盘状态（UI/治理健康检查）。

约束：
- 只读本地文件/SSOT；不得触网取数；
- 缺失时 fail-fast（返回 exists/has_data=False），禁止伪造"看起来正常"的状态。
"""

from __future__ import annotations

import json
import os
from datetime import datetime

# 修复导入路径
from zinfra.base.audit import AuditAction, AuditLevel, get_audit_logger
from zinfra.config.path_settings import DEFAULT_DATA_DIR, resolve_data_dir

# 获取审计日志记录器
audit_logger = get_audit_logger()
JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


class DataStatusChecker:
    """数据状态检查器"""

    def __init__(self, data_dir: str | None = None, config_manager: object | None = None) -> None:
        """初始化状态检查器"""
        # data_dir 的 SSOT 在 zinfra.config.path_settings；这里不再硬编码 "data"
        self.data_dir = data_dir or resolve_data_dir(default=DEFAULT_DATA_DIR)
        # 对齐 DataMetaManager：<TRAD_DATA_ROOT>/metadata/stock/metadata.json
        self.metadata_path = os.path.join(
            self.data_dir,
            "metadata",
            "stock",
            "metadata.json",
        )
        self.config_manager = config_manager

    def check_data_status(self, symbol: str) -> JsonDict:
        """检查股票数据状态"""
        status: JsonDict = {
            "symbol": symbol,
            "exists": False,
            "last_update": None,
            "data_range": None,
            "file_size": 0,
        }
        try:
            # 统一数据目录（SSOT）：<TRAD_DATA_ROOT>/unified/raw/stock/*
            candidates: list[str] = [
                os.path.join(self.data_dir, "unified", "raw", "stock", f"{symbol}.csv"),
            ]

            # 兼容：部分历史实现以 daily 子目录组织（按 symbol 分目录）
            daily_dir = os.path.join(
                self.data_dir,
                "unified",
                "raw",
                "stock",
                "daily",
                symbol,
            )
            if os.path.isdir(daily_dir):
                csv_files = [
                    os.path.join(daily_dir, f)
                    for f in os.listdir(daily_dir)
                    if f.endswith(".csv")
                ]
                if csv_files:
                    newest = max(csv_files, key=lambda p: os.path.getmtime(p))
                    candidates.append(newest)

            # 兼容：极旧目录结构（不推荐）
            candidates.append(os.path.join(self.data_dir, "stocks", f"{symbol}.csv"))

            selected = next((p for p in candidates if os.path.exists(p)), None)
            if selected:
                status["exists"] = True
                status["file_size"] = os.path.getsize(selected)
                status["last_update"] = datetime.fromtimestamp(
                    os.path.getmtime(selected)
                ).isoformat()

            # 元数据（若存在则覆盖 last_update / data_range）
            if os.path.exists(self.metadata_path):
                with open(self.metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)
                if isinstance(metadata, dict) and symbol in metadata:
                    info = _dict_or_empty(metadata.get(symbol))
                    status["last_update"] = info.get("last_update", status["last_update"])
                    status["data_range"] = info.get("date_range")
            return status
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="data_status_checker",
                level=AuditLevel.ERROR,
                details={"symbol": symbol, "error": str(e), "status": "failed"},
            )
            return status

    def get_recommended_action_text(self, status: JsonDict) -> str:
        """
        获取推荐操作文本

        Args:
            status: 数据状态信息
        Returns:
            推荐操作文本
        """
        symbol = status.get("symbol", "Unknown")
        if not status["exists"]:
            return f" 警告:{symbol} 数据不存在，需要下载"

        last_update = status["last_update"]
        if not isinstance(last_update, str) or not last_update:
            return f" 错误:{symbol} 数据需要更新"

        # 检查数据是否过期超过1天
        try:
            last_update_date = datetime.fromisoformat(last_update.replace("Z", "+00:00"))
            days_diff = (datetime.now() - last_update_date).days
            if days_diff > 1:
                return f" 错误:{symbol} 数据已过期{days_diff}天，需要更新"
            else:
                return f" 正常:{symbol} 数据最新的"
        except (TypeError, ValueError):
            return f" 错误:{symbol} 数据未知"

    def check(self) -> JsonDict:
        """检查整体数据状态
        Returns:
            JsonDict: 包含数据状态信息的字典
                - has_data: 是否有数据
                - latest_date: 数据日期
                - message: 状态消息
        """
        status: JsonDict = {"has_data": False, "latest_date": None, "message": "寻找数据"}
        try:
            # 检查数据目录，支持统一数据目录结构
            stocks_dirs = [
                os.path.join(self.data_dir, "unified", "raw", "stock"),  # canonical
                os.path.join(self.data_dir, "unified", "raw", "stock", "daily"),  # 兼容
                os.path.join(self.data_dir, "stocks"),  # 极旧兼容
            ]
            stock_files = []
            stocks_dir = None
            # 寻找存在的股票数据目录
            for dir_path in stocks_dirs:
                if os.path.exists(dir_path):
                    stocks_dir = dir_path
                    if dir_path.endswith("daily"):  # 格式化，子目录中CSV文件
                        for subdir in os.listdir(dir_path):
                            subdir_path = os.path.join(dir_path, subdir)
                            if os.path.isdir(subdir_path):
                                csv_files = [
                                    f for f in os.listdir(subdir_path) if f.endswith(".csv")
                                ]
                                stock_files.extend(csv_files)
                    else:  # 股票版，直接CSV文件
                        stock_files = [f for f in os.listdir(dir_path) if f.endswith(".csv")]
                    break
            if not stocks_dir or not stock_files:
                return status
            status["has_data"] = True
            # 检查元数据
            if os.path.exists(self.metadata_path):
                with open(self.metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)
                # 提取日期
                latest_date = None
                metadata_dict = _dict_or_empty(metadata)
                for info_raw in metadata_dict.values():
                    info = _dict_or_empty(info_raw)
                    date_range = _dict_or_empty(info.get("date_range"))
                    end_date_raw = date_range.get("end")
                    if isinstance(end_date_raw, str):
                        if latest_date is None or end_date_raw > latest_date:
                            latest_date = end_date_raw
                if latest_date:
                    status["latest_date"] = latest_date
                    # 检查数据是否过期
                    try:
                        latest_date_obj = datetime.strptime(latest_date, "%Y-%m-%d")
                        days_diff = (datetime.now() - latest_date_obj).days
                        if days_diff > 7:
                            status["message"] = f" 数据滞后{days_diff}天，需要更新"
                        elif days_diff > 1:
                            status["message"] = f" 数据有滞后{days_diff}天，建议更新"
                        else:
                            status["message"] = " 数据最新的"
                    except (TypeError, ValueError):
                        status["message"] = " 无法解析日期"
                else:
                    status["message"] = " 数据不完整，缺少日期信息"
            else:
                status["message"] = " 数据不完整，缺少元数据"
            # 检查数据量达标
            if len(stock_files) < 10:  # 假设至少应有10只股票
                status["message"] = f" 数据不完整，仅有{len(stock_files)}只"
            return status
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="data_status_checker",
                level=AuditLevel.ERROR,
                details={"error": str(e), "status": "failed"},
            )
            status["message"] = f"检查数据状态失败: {e}"
            return status
