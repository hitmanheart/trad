#!/usr/bin/env python3
"""
指数数据下载工作流
专门处理指数数据的下载、验证和保存流程，从UnifiedDataDownloader中提取覆盖的指数相关逻辑
"""
from typing import Any

import pandas as pd

from .gap_download_mixin import GapDownloadMixin
from .validation import DataValidator


class IndexDownloadWorkflow(GapDownloadMixin):
    """指数数据下载工作流"""

    def __init__(self, config_manager):
        """初始化工作流
        Args:
            config_manager: 配置管理器
        """
        self.config_manager = config_manager
        # 数据加载器和管理器将通过依赖注入获取
        self.data_loader = None  # 将通过工厂获取
        self.validator = DataValidator(config_manager)
        # 延迟数据管理器
        self._dsm = None
        # 错误处理配置
        self.fail_fast = config_manager.get_config_value("downloader.fail_fast", True)
        # 指数代码配置
        self.index_symbols = config_manager.get_config_value(
            "downloader.index_symbols", ["000001.SH", "399001.SZ", "399006.SZ"]  # 默认指数
        )

    def _get_dsm(self):
        """获得统一数据管理器（延迟加载）"""
        if self._dsm is None:
            # 数据管理器将通过依赖注入获取
            self._dsm = None  # 需要通过工厂或服务定位器获取
            if self._dsm and self.data_loader:
                self._dsm.set_data_loader(self.data_loader)
        return self._dsm

    def execute_gap_download(self, gaps: list[dict[str, Any]], trace_id: str) -> bool:
        """指数数据缺失下载（调用基类模板方法）
        Args:
            gaps: 数据缺失列表
            trace_id: 跟踪ID
        Returns:
            bool: 是否成功
        """
        def data_getter(symbol: str, start_date: str, end_date: str):
            """指数数据获取"""
            return self._download_index_data(symbol, start_date, end_date)

        def validator_saver(symbol: str, data, start_date: str, end_date: str) -> bool:
            """指数数据验证保存"""
            return self.validator.validate_and_save_index_data(
                symbol, data, start_date, end_date
            )

        return self.execute_gap_download_template(
            gaps=gaps,
            data_type="index",
            data_getter=data_getter,
            validator_saver=validator_saver,
            trace_id=trace_id,
            display_name="指数",
            stage="index_gap_download"
        )

    def download_all_index_data(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> bool:
        """下载预配置的指数数据
        Args:
            start_date: 开始日期，格式YYYY-MM-DD
            end_date: 结束日期，格式YYYY-MM-DD
        Returns:
            是否成功启动下载任务
        """
        try:
            if start_date and end_date:
                # 直接下载指定日期范围
                gaps = [
                    {"symbol": symbol, "date_range": {"start": start_date, "end": end_date}}
                    for symbol in self.index_symbols
                ]
                print(f"下载 {len(self.index_symbols)} 个指数数据，日期范围: {start_date} ~{end_date}")
                # 生成trace_id
                from zinfra.base.audit import generate_trace_id
                trace_id = generate_trace_id()
                return self.execute_gap_download(gaps, trace_id)
            else:
                print("需要指定开始和结束日期")
                return False
        except Exception as e:
            print(f"下载指数数据失败: {e}")
            return False

    def _download_index_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """下载单个指数数据
        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期
        Returns:
            指数数据DataFrame
        """
        try:
            # 使用统一数据管理器下载数据
            dsm = self._get_dsm()
            # 调用数据管理器的下载方法
            index_data = dsm.download_index_daily_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date
            )
            if index_data is None or (isinstance(index_data, pd.DataFrame) and index_data.empty):
                print(f"⚠️ {symbol} 获取不到指数数据")
                return pd.DataFrame()
            return index_data
        except Exception as e:
            print(f"{symbol} 指数数据下载异常: {e}")
            raise e
