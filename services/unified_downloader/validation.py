#!/usr/bin/env python3
"""
数据验证和保存模块

统一的数据验证、清洗和保存逻辑。
消除原有的重复保存方法，提供标准化的数据处理流程。
"""

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.unified_data_manager import get_unified_data_manager
from infra.persistence.data_validation_framework import DataValidationFramework


class DataValidator:
    """数据验证器
    
    提供统一的数据验证、清洗和保存功能。
    """
    
    def __init__(self, config_manager, data_dir: str = "/app/data"):
        """初始化验证器
        
        Args:
            config_manager: 配置管理器
            data_dir: 数据根目录
        """
        self.config_manager = config_manager
        self.data_validator = DataValidationFramework()
        self.data_dir = Path(data_dir)
        
        # 初始化各类型数据目录
        self.fund_data_dir = self.data_dir / "trad_data" / "unified" / "raw" / "fund"
        self.fund_data_dir.mkdir(parents=True, exist_ok=True)
        
        # 延迟初始化数据管理器
        self._dsm = None
    
    def _get_dsm(self):
        """获取统一数据管理器（延迟初始化）"""
        if self._dsm is None:
            self._dsm = get_unified_data_manager()
        return self._dsm
    
    def validate_and_save_stock_data(
        self, 
        symbol: str, 
        stock_data: pd.DataFrame, 
        start_date: str, 
        end_date: str
    ) -> bool:
        """验证和保存股票数据
        
        Args:
            symbol: 股票代码
            stock_data: 股票数据DataFrame
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            是否成功保存
        """
        if not self._validate_dataframe(stock_data, "股票数据"):
            return False
        
        try:
            # 使用统一数据管理器保存
            self._get_dsm().save_stock_data_to_files(
                symbol=symbol, 
                data=stock_data, 
                start_date=start_date, 
                end_date=end_date
            )
            print(f"  📈 保存 {symbol} 股票数据: {len(stock_data)} 条记录")
            return True
        except Exception as e:
            print(f"保存 {symbol} 股票数据失败: {e}")
            return False
    
    def validate_and_save_fund_data(
        self, 
        symbol: str, 
        fund_data: dict[str, pd.DataFrame], 
        start_date: str, 
        end_date: str
    ) -> bool:
        """验证和保存资金数据
        
        Args:
            symbol: 股票代码
            fund_data: 资金数据字典
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            是否成功保存
        """
        if not fund_data or not isinstance(fund_data, dict):
            return False
        
        # 检查是否有有效数据
        valid_data_types = []
        for data_type, df in fund_data.items():
            if self._validate_dataframe(df, f"资金数据-{data_type}"):
                valid_data_types.append(data_type)
        
        if not valid_data_types:
            return False
        
        try:
            self._save_fund_data_to_files(symbol, fund_data, start_date, end_date)
            print(f"  💰 保存 {symbol} 资金数据: {', '.join(valid_data_types)}")
            return True
        except Exception as e:
            print(f"保存 {symbol} 资金数据失败: {e}")
            return False
    
    def validate_and_save_index_data(
        self, 
        symbol: str, 
        index_data: pd.DataFrame, 
        start_date: str, 
        end_date: str
    ) -> bool:
        """验证和保存指数数据
        
        Args:
            symbol: 指数代码
            index_data: 指数数据DataFrame
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            是否成功保存
        """
        if not self._validate_dataframe(index_data, "指数数据"):
            return False
        
        try:
            # 使用统一数据管理器保存
            self._get_dsm().save_index_data_to_files(
                symbol=symbol, 
                data=index_data, 
                start_date=start_date, 
                end_date=end_date
            )
            print(f"  📊 保存 {symbol} 指数数据: {len(index_data)} 条记录")
            return True
        except Exception as e:
            print(f"保存 {symbol} 指数数据失败: {e}")
            return False
    
    def _validate_dataframe(self, data: Any, data_type: str) -> bool:
        """验证DataFrame数据
        
        Args:
            data: 待验证的数据
            data_type: 数据类型描述
            
        Returns:
            是否通过验证
        """
        if data is None:
            print(f"  ⚠️  {data_type}为空")
            return False
        
        if not isinstance(data, pd.DataFrame):
            print(f"  ⚠️  {data_type}不是DataFrame格式")
            return False
        
        if data.empty:
            print(f"  ⚠️  {data_type}DataFrame为空")
            return False
        
        return True
    
    def _save_fund_data_to_files(
        self, 
        symbol: str, 
        fund_data: dict[str, pd.DataFrame], 
        start_date: str, 
        end_date: str
    ) -> None:
        """保存资金数据到文件系统
        
        Args:
            symbol: 股票代码
            fund_data: 资金数据字典
            start_date: 开始日期
            end_date: 结束日期
        """
        # 创建股票专用目录
        symbol_dir = self.fund_data_dir / symbol
        symbol_dir.mkdir(parents=True, exist_ok=True)
        
        # 生成文件名时间戳
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # 保存各类型的资金数据
        for data_type, df in fund_data.items():
            if self._validate_dataframe(df, f"资金数据-{data_type}"):
                # 构建文件名
                filename = (
                    f"{symbol}_{data_type}_{start_date.replace('-', '')}_"
                    f"{end_date.replace('-', '')}_{timestamp}.csv"
                )
                file_path = symbol_dir / filename
                
                try:
                    # 保存为CSV文件
                    df.to_csv(file_path, index=True, encoding="utf-8")
                    print(f"    📁 保存 {data_type} 数据到: {file_path}")
                except Exception as e:
                    print(f"    ❌ 保存 {data_type} 数据失败: {e}")
                    raise e


class DataQualityChecker:
    """数据质量检查器
    
    提供数据质量检查和报告功能。
    """
    
    def __init__(self):
        """初始化质量检查器"""
        self.validation_framework = DataValidationFramework()
    
    def check_data_quality(self, data: pd.DataFrame, data_type: str) -> dict[str, Any]:
        """检查数据质量
        
        Args:
            data: 待检查的数据
            data_type: 数据类型
            
        Returns:
            质量检查结果
        """
        if not isinstance(data, pd.DataFrame) or data.empty:
            return {
                "status": "failed",
                "message": f"{data_type}数据为空或格式错误",
                "issues": ["数据为空"],
                "suggestions": ["检查数据源和下载过程"]
            }
        
        issues = []
        suggestions = []
        
        # 检查数据完整性
        if data.isnull().any().any():
            null_cols = data.columns[data.isnull().any()].tolist()
            issues.append(f"存在空值列: {null_cols}")
            suggestions.append("检查数据源质量，考虑数据清洗")
        
        # 检查数据量
        if len(data) < 10:
            issues.append(f"数据量过少: {len(data)}条")
            suggestions.append("检查日期范围和数据可用性")
        
        # 检查重复数据
        if data.duplicated().any():
            dup_count = data.duplicated().sum()
            issues.append(f"存在重复数据: {dup_count}条")
            suggestions.append("执行数据去重处理")
        
        status = "passed" if not issues else "warning"
        
        return {
            "status": status,
            "message": f"{data_type}数据质量检查完成",
            "record_count": len(data),
            "issues": issues,
            "suggestions": suggestions
        }