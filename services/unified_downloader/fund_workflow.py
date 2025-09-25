#!/usr/bin/env python3
"""
资金数据下载工作流模块

专门处理资金数据的下载、验证和保存流程。
从UnifiedDataDownloader中提取的资金相关逻辑。
"""

from typing import Any

import pandas as pd

from core.data_manager_factory import get_loader
from core.unified_data_manager import get_unified_data_manager

from .gap_download_mixin import GapDownloadMixin
from .validation import DataValidator


class FundDownloadWorkflow(GapDownloadMixin):
    """资金数据下载工作流
    
    负责资金数据的完整下载流程。
    """
    
    def __init__(self, config_manager):
        """初始化工作流
        
        Args:
            config_manager: 配置管理器
        """
        self.config_manager = config_manager
        self.data_loader = get_loader(singleton=True)
        self.validator = DataValidator(config_manager)
        
        # 延迟初始化数据管理器
        self._dsm = None
        
        # 错误处理配置
        self.fail_fast = config_manager.get_config_value("downloader.fail_fast", True)
    
    def _get_dsm(self):
        """获取统一数据管理器（延迟初始化）"""
        if self._dsm is None:
            self._dsm = get_unified_data_manager()
            self._dsm.set_data_loader(self.data_loader)
        return self._dsm
    
    def execute_gap_download(self, gaps: list[dict[str, Any]], trace_id: str) -> bool:
        """执行资金数据缺口下载（使用混入类模板方法）
        
        Args:
            gaps: 数据缺口列表
            trace_id: 跟踪ID
            
        Returns:
            bool: 是否成功
        """
        def data_getter(symbol: str, start_date: str, end_date: str):
            """资金数据获取器"""
            return self._download_fund_data(symbol, start_date, end_date)
        
        def validator_saver(symbol: str, data, start_date: str, end_date: str) -> bool:
            """资金数据验证保存器"""
            return self.validator.validate_and_save_fund_data(
                symbol, data, start_date, end_date
            )
        
        return self.execute_gap_download_template(
            gaps=gaps,
            data_type="fund",
            data_getter=data_getter,
            validator_saver=validator_saver,
            trace_id=trace_id,
            display_name="资金",
            stage="fund_incremental_download"
        )
    
    def download_specific_fund_data(
        self, 
        symbols: list[str], 
        start_date: str = None, 
        end_date: str = None
    ) -> bool:
        """下载指定股票的资金数据
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYY-MM-DD
            end_date: 结束日期，格式YYYY-MM-DD
            
        Returns:
            是否成功启动下载任务
        """
        if not symbols:
            print("❌ 股票代码列表为空")
            return False
        
        try:
            if start_date and end_date:
                # 直接下载指定日期范围
                gaps = [
                    {"symbol": symbol, "date_range": {"start": start_date, "end": end_date}}
                    for symbol in symbols
                ]
                
                print(f"📊 指定下载 {len(symbols)} 只股票的资金数据, 日期范围: {start_date} 到 {end_date}")
                
                # 生成trace_id
                from core.audit import generate_trace_id
                trace_id = generate_trace_id()
                
                return self.execute_gap_download(gaps, trace_id)
            else:
                print("❌ 必须指定开始和结束日期")
                return False
                
        except Exception as e:
            print(f"下载指定资金数据失败: {e}")
            return False
    
    def _download_fund_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """下载单只股票的资金数据
        
        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            资金数据DataFrame
        """
        try:
            # 使用统一数据管理器下载数据
            dsm = self._get_dsm()
            
            # 调用数据管理器的下载方法
            fund_data = dsm.download_fund_flow_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date
            )
            
            if fund_data is None or (isinstance(fund_data, pd.DataFrame) and fund_data.empty):
                print(f"  ⚠️  {symbol} 未获取到资金数据")
                return pd.DataFrame()
            
            return fund_data
            
        except Exception as e:
            print(f"  ❌ {symbol} 资金数据下载异常: {e}")
            raise e