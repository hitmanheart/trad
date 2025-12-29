#!/usr/bin/env python3
"""数据下载WEB服务（修订版 - 使用现有服务）

为WEB界面提供数据下载相关的服务接口
基于现有服务实现，不重复造轮子
"""

import logging
from datetime import datetime, timedelta
from collections.abc import Callable
from typing import Any

from config.data_download_config import (
    DAILY_UPDATE_DATA_TYPES,
    MONTHLY_UPDATE_DATA_TYPES,
    QUARTERLY_UPDATE_DATA_TYPES,
    STORAGE_MODE_CONFIG,
)
from share.types import DataType
from zservices.data.download_status_manager import DownloadStatusManager
from zservices.trading.calendar_service import get_calendar_service
from zservices.data.download_facade import DataDownloadFacade

logger = logging.getLogger(__name__)


class DataDownloadWebService:
    """数据下载WEB服务"""

    def __init__(self):
        """初始化"""
        self.facade = DataDownloadFacade()
        self.calendar = get_calendar_service()
        self.status_manager = DownloadStatusManager()
        logger.info("DataDownloadWebService initialized (using existing services)")

    def get_today_status(self) -> dict[str, Any]:
        """获取今日更新状态

        Returns:
            状态字典
        """
        today = datetime.now().strftime('%Y-%m-%d')
        return self.status_manager.get_today_status(today)

    def trigger_daily_update(self, data_types: list[DataType] | None = None) -> dict[str, Any]:
        """手动触发当日数据更新

        Args:
            data_types: 要下载的数据类型列表，None则使用默认的每日更新类型

        Returns:
            更新结果
        """
        if data_types is None:
            data_types = DAILY_UPDATE_DATA_TYPES

        today = datetime.now().strftime('%Y-%m-%d')
        logger.info(f"手动触发当日更新: {today}, 数据类型: {[dt.value for dt in data_types]}")

        try:
            # 使用download_single_day下载当日数据
            result = self.download_single_day(
                date=today,
                data_types=data_types,
                force=False
            )

            return {
                "status": "success" if result['status'] == 'completed' else "error",
                "date": today,
                "success": len([r for r in result['results'] if r['status'] == 'success']),
                "failed": len([r for r in result['results'] if r['status'] == 'failed']),
                "total": len(data_types),
                "details": result['results']
            }

        except Exception as e:
            logger.error(f"当日更新失败: {e}")
            return {
                "status": "error",
                "error": str(e)
            }

    def download_initial_data(
        self,
        years: float = 3.0,
        data_types: list[DataType] | None = None,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, Any]:
        """下载初始数据（近N年）

        Args:
            years: 年数
            data_types: 要下载的数据类型列表，None则使用所有数据类型
            progress_callback: 进度回调

        Returns:
            下载结果
        """
        if data_types is None:
            data_types = DAILY_UPDATE_DATA_TYPES + MONTHLY_UPDATE_DATA_TYPES + QUARTERLY_UPDATE_DATA_TYPES

        logger.info(f"开始下载近{years}年初始数据, 数据类型: {[dt.value for dt in data_types]}")

        try:
            # 计算日期范围
            end_date = datetime.now()
            start_date = end_date - timedelta(days=int(years * 365))

            # 获取交易日列表
            trading_days = self.calendar.get_trading_dates(
                start_date.strftime('%Y-%m-%d'),
                end_date.strftime('%Y-%m-%d')
            )

            # 逐日下载
            total_days = len(trading_days)
            results: list[dict[str, Any]] = []

            for i, date in enumerate(trading_days):
                if progress_callback:
                    progress_callback(i + 1, total_days, date)

                result = self.download_single_day(date, data_types, force=True)  # force=True 覆盖已有数据
                results.append(result)

            success_count = sum(1 for r in results if r['status'] == 'completed')
            failed_count = total_days - success_count

            return {
                "status": "success",
                "total_days": total_days,
                "downloaded_days": total_days,  # 已尝试下载的天数
                "success_days": success_count,
                "failed_days": failed_count,
                "success_rate": success_count / total_days if total_days > 0 else 0,
                "results": results
            }

        except Exception as e:
            logger.error(f"初始数据下载失败: {e}")
            return {
                "status": "error",
                "error": str(e)
            }

    def download_single_day(
        self,
        date: str,
        data_types: list[DataType] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """下载单日数据

        Args:
            date: 日期 (YYYY-MM-DD)
            data_types: 数据类型列表
            force: 强制下载（覆盖已有）

        Returns:
            下载结果
        """
        if data_types is None:
            data_types = DAILY_UPDATE_DATA_TYPES

        def _get_symbols_for_data_type(current_type: DataType) -> list[str] | None:
            storage_mode = STORAGE_MODE_CONFIG.get(current_type, "symbol_based")
            if storage_mode in ["date_based", "global_versioned"]:
                return None

            if current_type == DataType.INDEX_DAILY:
                return [
                    "000001.SH",
                    "399001.SZ",
                    "000300.SH",
                    "000905.SH",
                    "399006.SZ",
                    "000852.SH",
                ]

            try:
                import pandas as pd
                from pathlib import Path

                stock_basic_path = Path(
                    "trad_data/unified/raw/stock/basic/stock_basic_20251019.csv"
                )
                if stock_basic_path.exists():
                    df = pd.read_csv(stock_basic_path)
                    symbols_any = df["symbol"].tolist()
                    if isinstance(symbols_any, list) and all(
                        isinstance(item, str) for item in symbols_any
                    ):
                        return symbols_any
            except Exception:
                pass

            try:
                from trad_data.metadata.manager_factory import MetaManagerFactory

                manager = MetaManagerFactory.get_manager(DataType.STOCK.value)
                if manager is None:
                    return ["000001.SZ"]
                metadata = manager.get_metadata(force_refresh=False)
                symbol_index = metadata.get("symbol_index")
                if isinstance(symbol_index, dict):
                    keys = [k for k in symbol_index.keys() if isinstance(k, str)]
                    return keys if keys else ["000001.SZ"]
            except Exception:
                return ["000001.SZ"]

            return ["000001.SZ"]

        # 开始任务
        task_id = self.status_manager.start_daily_update(
            date=date,
            trigger_type='manual',
            data_types=data_types
        )

        results: list[dict[str, Any]] = []
        for data_type in data_types:
            try:
                symbols = _get_symbols_for_data_type(data_type)

                # 使用现有下载服务
                if symbols is None:
                    # 不需要symbols参数的数据类型（date_based或global_versioned）
                    # 对于date_based数据类型，需要传入trade_date参数用于文件命名
                    trade_date_yyyymmdd = date.replace('-', '')  # YYYY-MM-DD -> YYYYMMDD
                    download_result = self.facade.service.core.download_data(
                        data_type=data_type,
                        date_range=(datetime.strptime(date, '%Y-%m-%d'),
                                   datetime.strptime(date, '%Y-%m-%d')),
                        trade_date=trade_date_yyyymmdd  # 传入trade_date用于date_based文件命名
                    )
                else:
                    # 需要symbols参数的数据类型（symbol_based）
                    download_result = self.facade.service.core.download_data(
                        data_type=data_type,
                        symbols=symbols,
                        date_range=(datetime.strptime(date, '%Y-%m-%d'),
                                   datetime.strptime(date, '%Y-%m-%d'))
                    )

                # 记录成功
                self.status_manager.record_download_attempt(
                    date=date,
                    data_type=data_type,
                    status='success',
                    record_count=int(getattr(download_result, 'total_records', 0) or 0),
                )

                results.append({
                    'data_type': data_type.value,
                    'status': 'success'
                })

            except Exception as e:
                # 记录失败
                self.status_manager.record_download_attempt(
                    date=date,
                    data_type=data_type,
                    status='failed',
                    error_msg=str(e)  # 修复：参数名应为 error_msg
                )

                results.append({
                    'data_type': data_type.value,
                    'status': 'failed',
                    'error': str(e)
                })

        # 完成任务
        self.status_manager.complete_daily_update(task_id)

        return {
            'date': date,
            'status': 'completed',
            'results': results
        }

    def check_missing_data(self) -> dict[str, Any]:
        """检查缺失数据

        Returns:
            缺失数据信息
        """
        try:
            missing_dates = self.detect_missing_dates()

            return {
                "status": "success",
                "missing_count": len(missing_dates),
                "missing_dates": missing_dates
            }

        except Exception as e:
            logger.error(f"检查缺失数据失败: {e}")
            return {
                "status": "error",
                "error": str(e),
                "missing_count": 0,
                "missing_dates": []
            }

    def detect_missing_dates(self) -> list[str]:
        """检测缺失交易日

        Returns:
            缺失日期列表
        """
        # 获取所有每日数据类型都成功的最后日期
        last_success_date = self.status_manager.get_overall_last_success_date(DAILY_UPDATE_DATA_TYPES)
        if not last_success_date:
            return []

        # 获取交易日列表
        today = datetime.now().strftime('%Y-%m-%d')
        trading_days = self.calendar.get_trading_dates(last_success_date, today)

        # 获取已下载日期
        downloaded_dates = self.status_manager.get_downloaded_dates(
            last_success_date,
            today
        )

        # 计算缺失
        missing = set(trading_days) - set(downloaded_dates)

        return sorted(list(missing))

    def fill_missing_data(
        self,
        missing_dates: list[str],
        data_types: list[DataType] | None = None,
    ) -> dict[str, Any]:
        """补充缺失数据

        Args:
            missing_dates: 缺失日期列表
            data_types: 要下载的数据类型列表，None则使用所有数据类型

        Returns:
            补充结果
        """
        if len(missing_dates) > 10:
            return {
                "status": "error",
                "error": "缺失数据过多（>10天），请使用'初始数据下载'重新下载"
            }

        if data_types is None:
            # 使用所有数据类型
            data_types = DAILY_UPDATE_DATA_TYPES + MONTHLY_UPDATE_DATA_TYPES + QUARTERLY_UPDATE_DATA_TYPES

        logger.info(f"开始补充{len(missing_dates)}个缺失交易日, 数据类型: {[dt.value for dt in data_types]}")

        results: list[dict[str, Any]] = []
        for date in missing_dates:
            result = self.download_single_day(date, data_types, force=False)  # force=False 增量下载
            results.append(result)

        success_count = sum(1 for r in results if r['status'] == 'completed')

        return {
            "status": "success",
            "filled_dates": len(missing_dates),
            "success_count": success_count,
            "results": results
        }

    def get_download_history(self, days: int = 7) -> list[dict[str, Any]]:
        """获取下载历史

        Args:
            days: 查询天数

        Returns:
            下载历史列表
        """
        try:
            return self.status_manager.get_download_history(days=days)
        except Exception as e:
            logger.error(f"获取下载历史失败: {e}")
            return []

    def check_need_initial_download(self) -> dict:
        """检查是否需要初始数据下载

        通过检查每日数据类型是否有至少3年历史数据

        Returns:
            dict: {
                "need_download": bool,  # 是否需要下载
                "three_years_ago": str,  # 3年前的日期
                "earliest_date": str,  # 最早的数据日期
                "days_diff": int  # 距今天数
            }
        """
        try:
            # 计算3年前的日期
            today = datetime.now()
            three_years_ago = (today - timedelta(days=1095)).strftime('%Y-%m-%d')

            # 检查所有每日数据类型的最早数据日期
            # 使用元数据扫描各数据类型的开始日期
            from trad_data.metadata.manager_factory import MetaManagerFactory

            earliest_dates: list[str] = []
            for data_type in DAILY_UPDATE_DATA_TYPES:
                try:
                    manager = MetaManagerFactory.get_manager(data_type)
                    if manager is None:
                        continue
                    metadata = manager.get_metadata(force_refresh=False)

                    date_range = metadata.get("date_range")
                    if isinstance(date_range, dict):
                        start_date = date_range.get("start_date")
                        if isinstance(start_date, str) and start_date:
                            earliest_dates.append(start_date[:10])
                except Exception as e:
                    logger.debug(f"获取 {data_type.value} 最早日期失败: {e}")
                    continue

            if not earliest_dates:
                # 没有任何数据，需要初始下载
                return {
                    "need_download": True,
                    "three_years_ago": three_years_ago,
                    "earliest_date": None,
                    "days_diff": 0
                }

            # 找出最早的日期
            earliest_date = min(earliest_dates)

            # 计算距今天数
            earliest = datetime.strptime(earliest_date, '%Y-%m-%d')
            days_diff = (today - earliest).days

            # 少于3年（1095天）则需要初始下载
            need_download = days_diff < 1095

            return {
                "need_download": need_download,
                "three_years_ago": three_years_ago,
                "earliest_date": earliest_date,
                "days_diff": days_diff
            }

        except Exception as e:
            logger.error(f"检查初始下载需求失败: {e}")
            # 出错时保守返回需要下载
            three_years_ago = (datetime.now() - timedelta(days=1095)).strftime('%Y-%m-%d')
            return {
                "need_download": True,
                "three_years_ago": three_years_ago,
                "earliest_date": None,
                "days_diff": 0,
                "error": str(e)
            }


# 全局单例
_web_service_instance: DataDownloadWebService | None = None


def get_web_service() -> DataDownloadWebService:
    """获取全局WEB服务实例

    Returns:
        DataDownloadWebService实例
    """
    global _web_service_instance

    if _web_service_instance is None:
        _web_service_instance = DataDownloadWebService()

    return _web_service_instance
