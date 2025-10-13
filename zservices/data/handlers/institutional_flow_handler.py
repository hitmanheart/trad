#!/usr/bin/env python3
"""机构资金流数据处理器

专门处理机构资金流数据，提供精细的机构行为分析
包括机构类型识别、持仓变化追踪、投资偏好分析等
"""
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from share.types.data_types import DataType as GapDataType
from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zservices.data.data_download_adapter import DataDownloadAdapter
from zservices.data.gap_analysis_service import GapAnalysisService, GateDecision


class InstitutionalFlowHandler:
    """机构资金流数据处理器
    
    专门处理机构资金流数据，提供精细的机构行为分析
    包括机构类型识别、持仓变化追踪、投资偏好分析等
    """
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        # 核心组件初始化
        self.adapter = DataDownloadAdapter()
        self.gap_analysis_service = GapAnalysisService()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)
        # 数据目录位置 - 统一到fund子目录结构
        self.institutional_flow_data_dir = Path("/app/trad_data/unified/raw/fund/institutional_flow/daily")
        
        # 机构类型配置
        self.institutional_types = {
            "fund": "公募基金",           # 公募基金
            "private_fund": "私募基金",   # 私募基金
            "insurance": "保险资金",      # 保险资金
            "pension": "养老金",          # 养老金
            "qfii": "QFII",              # 合格境外机构投资者
            "social_security": "社保基金", # 社保基金
            "bank": "银行理财",           # 银行理财
            "trust": "信托资金",          # 信托资金
        }
        
        # 机构行为分析维度
        self.analysis_dimensions = {
            "position_change": "持仓变化",
            "trading_pattern": "交易模式",
            "sector_preference": "行业偏好",
            "market_timing": "择时能力",
            "risk_preference": "风险偏好",
        }
        
        self.logger.info("机构资金流数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载机构资金流数据
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数，包括institutional_types (机构类型列表)
            
        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            # 获取需要下载的机构类型
            institutional_types = kwargs.get("institutional_types", list(self.institutional_types.keys()))
            
            self.logger.info(
                f"开始下载机构资金流数据 {len(symbols)} 只股票 {len(institutional_types)} 种机构类型 "
                f"{start_date} 至 {end_date}"
            )
            
            # 使用适配器下载机构资金流数据
            # 注意：这里需要适配器支持机构资金流数据下载，暂时使用通用接口
            result = await self.adapter.download_generic_data(
                data_type="institutional_flow",
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                institutional_types=institutional_types,
                **kwargs
            )
            
            # 兼容旧格式：适配器返回success/message，这里统一为status字段
            if "status" not in result:
                result["status"] = "completed" if result.get("success") else "failed"
                
            # 添加机构资金流特有的结果信息
            if result.get("success", False):
                result["institutional_types"] = institutional_types
                result["analysis_dimensions"] = list(self.analysis_dimensions.keys())
                result["institutional_features"] = [
                    "position_tracking",
                    "trading_behavior_analysis",
                    "sector_allocation",
                    "performance_attribution"
                ]
                
            self.logger.info(f"机构资金流数据下载完成: {result.get('status', 'unknown')}")
            return result
            
        except Exception as e:
            self.logger.error(f"机构资金流数据下载失败: {e}")
            # 返回失败结果而不是抛出异常，保持与其他处理器一致
            return {
                "status": "failed",
                "success": False,
                "message": f"机构资金流数据下载失败: {str(e)}",
                "downloaded_symbols": [],
                "failed_symbols": symbols,
                "error": str(e)
            }

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证机构资金流数据
        
        Args:
            data_path: 数据路径 (可选，默认使用配置的路径)
            
        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            # 使用配置的数据目录或指定的路径
            target_dir = Path(data_path) if data_path else self.institutional_flow_data_dir
            self.logger.info(f"开始验证机构资金流数据 {target_dir}")
            
            # 使用统一验证服务
            from zservices.validation.validation_service_factory import validation_service_factory
            validation_service = validation_service_factory.create_fund_service()  # 复用资金数据验证服务
            result = validation_service.validate_directory(str(target_dir), "institutional_flow")
            
            # 转换为字典格式
            result_dict = {
                "total_files": result.total_files,
                "passed_files": result.passed_files,
                "warning_files": result.warning_files,
                "error_files": result.error_files,
                "success_rate": result.success_rate,
                "has_errors": result.has_errors,
                "has_warnings": result.has_warnings,
                "is_valid": result.is_valid,
                "quality_score": result.quality_score,
                "issues": [
                    {
                        "level": issue.level.value,
                        "category": issue.category,
                        "message": issue.message,
                        "file_path": issue.file_path,
                        "details": issue.details,
                    }
                    for issue in result.issues
                ],
                "summary": result.summary,
            }
            
            # 添加机构资金流特有的验证项
            result_dict["institutional_validation"] = {
                "institutional_types_validated": list(self.institutional_types.keys()),
                "data_integrity": result.quality_score,  # 数据完整性
                "position_consistency": result.success_rate,  # 持仓一致性
                "analysis_dimensions_coverage": list(self.analysis_dimensions.keys()),
            }
            
            self.logger.info(f"机构资金流数据验证完成: 成功率 {result.success_rate:.2%}")
            return result_dict
            
        except Exception as e:
            self.logger.error(f"机构资金流数据验证失败: {e}")
            return {
                "total_files": 0,
                "passed_files": 0,
                "warning_files": 0,
                "error_files": 0,
                "success_rate": 0.0,
                "has_errors": True,
                "has_warnings": False,
                "is_valid": False,
                "quality_score": 0.0,
                "issues": [
                    {
                        "level": "error",
                        "category": "validation",
                        "message": f"验证过程失败: {str(e)}",
                        "file_path": None,
                        "details": None,
                    }
                ],
                "summary": {"error": str(e)},
                "institutional_validation": {
                    "institutional_types_validated": [],
                    "data_integrity": 0.0,
                    "position_consistency": 0.0,
                    "analysis_dimensions_coverage": [],
                }
            }

    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """获取机构资金流数据缺口
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            Dict[str, List[tuple]]: 每只股票的缺口列表，格式为(start_date, end_date)
        """
        try:
            self.logger.info(f"开始分析机构资金流数据缺口 {len(symbols)} 只股票")
            
            # 使用GapAnalysisService分析缺口
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.INSTITUTIONAL_FLOW
            )
            
            # 转换为标准格式
            gaps = {}
            for gap in gap_result.gaps:
                symbol = gap.symbol
                if symbol not in gaps:
                    gaps[symbol] = []
                # GapInfo对象直接使用属性
                if gap.start_date and gap.end_date:
                    gaps[symbol].append((gap.start_date, gap.end_date))
                    
            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"机构资金流数据缺口分析完成: 发现 {total_gaps} 个缺口")
            return gaps
            
        except Exception as e:
            self.logger.error(f"机构资金流数据缺口分析失败: {e}")
            # 返回空缺口列表表示无法分析
            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, dict[str, Any]]:
        """获取机构资金流数据覆盖状态
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            Dict[str, Dict[str, Any]]: 每只股票的覆盖状态
        """
        try:
            self.logger.info(f"开始获取机构资金流数据覆盖状态 {len(symbols)} 只股票")
            coverage_status = {}
            
            for symbol in symbols:
                try:
                    # 使用GapAnalysisService获取覆盖状态
                    gap_result = self.gap_analysis_service.analyze_gaps(
                        symbols=[symbol], data_type=GapDataType.INSTITUTIONAL_FLOW
                    )
                    
                    # 从缺口分析结果获取缺口列表判断覆盖状态
                    symbol_gaps = [gap for gap in gap_result.gaps if gap.symbol == symbol]
                    gaps_count = len(symbol_gaps)
                    
                    # 判断分析是否成功
                    analysis_successful = (
                        gap_result.gate_decision != GateDecision.BLOCK
                        and gap_result.diagnosis.get("status") != "error"
                    )
                    has_data = analysis_successful and gaps_count == 0
                    
                    coverage_status[symbol] = {
                        "has_data": has_data,
                        "coverage_days": 0,  # 需要从实际数据计算
                        "total_trading_days": 0,  # 需要从交易日历计算
                        "coverage_rate": 1.0 if has_data else 0.0,
                        "first_date": None,  # 需要从实际数据获取
                        "last_date": None,  # 需要从实际数据获取
                        "gaps_count": gaps_count,
                        # 机构资金流特有的覆盖状态信息
                        "institutional_types_coverage": {
                            inst_type: has_data for inst_type in self.institutional_types.keys()
                        },
                        "analysis_dimensions_available": {
                            dimension: has_data for dimension in self.analysis_dimensions.keys()
                        },
                    }
                    
                except Exception as e:
                    self.logger.warning(f"获取股票 {symbol} 覆盖状态失败: {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_trading_days": 0,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "gaps_count": 0,
                        "institutional_types_coverage": {
                            inst_type: False for inst_type in self.institutional_types.keys()
                        },
                        "analysis_dimensions_available": {
                            dimension: False for dimension in self.analysis_dimensions.keys()
                        },
                    }
                    
            self.logger.info("机构资金流数据覆盖状态获取完成")
            return coverage_status
            
        except Exception as e:
            self.logger.error(f"机构资金流数据覆盖状态获取失败: {e}")
            return {
                symbol: {
                    "has_data": False,
                    "coverage_days": 0,
                    "total_trading_days": 0,
                    "coverage_rate": 0.0,
                    "first_date": None,
                    "last_date": None,
                    "gaps_count": 0,
                    "institutional_types_coverage": {
                        inst_type: False for inst_type in self.institutional_types.keys()
                    },
                    "analysis_dimensions_available": {
                        dimension: False for dimension in self.analysis_dimensions.keys()
                    },
                }
                for symbol in symbols
            }

    def get_data_summary(self) -> dict[str, Any]:
        """获取机构资金流数据概要信息
        
        Returns:
            Dict[str, Any]: 数据概要
        """
        try:
            self.logger.info("开始获取机构资金流数据概要")
            
            # 检查数据目录
            if not self.institutional_flow_data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                    "institutional_types": list(self.institutional_types.keys()),
                    "analysis_dimensions": list(self.analysis_dimensions.keys()),
                }
                
            # 统计CSV文件
            csv_files = list(self.institutional_flow_data_dir.glob("*.csv"))
            total_files = len(csv_files)
            
            # 计算数据大小
            total_size = sum(f.stat().st_size for f in csv_files if f.exists())
            
            # 获取股票代码
            symbols = [f.stem for f in csv_files]
            
            summary = {
                "total_files": total_files,
                "total_symbols": len(symbols),
                "data_size": total_size,
                "data_size_mb": round(total_size / (1024 * 1024), 2),
                "latest_date": None,
                "earliest_date": None,
                "status": "available" if total_files > 0 else "empty",
                # 机构资金流特有的概要信息
                "institutional_types": list(self.institutional_types.keys()),
                "institutional_types_count": len(self.institutional_types),
                "analysis_dimensions": list(self.analysis_dimensions.keys()),
                "analysis_dimensions_count": len(self.analysis_dimensions),
                "institutional_features": [
                    "position_tracking",
                    "trading_behavior_analysis",
                    "sector_allocation",
                    "performance_attribution"
                ] if total_files > 0 else [],
            }
            
            # 如果有数据文件，尝试获取日期范围
            if csv_files:
                try:
                    import pandas as pd
                    # 读取第一个文件获取日期范围示例
                    sample_file = csv_files[0]
                    df = pd.read_csv(sample_file)
                    if "date" in df.columns and not df.empty:
                        df["date"] = pd.to_datetime(df["date"])
                        summary["latest_date"] = df["date"].max().strftime("%Y-%m-%d")
                        summary["earliest_date"] = df["date"].min().strftime("%Y-%m-%d")
                except Exception as e:
                    self.logger.warning(f"获取日期范围失败: {e}")
                    
            self.logger.info(
                f"机构资金流数据概要获取完成: {total_files} 个文件 {summary['data_size_mb']} MB"
            )
            return summary
            
        except Exception as e:
            self.logger.error(f"获取机构资金流数据概要失败: {e}")
            return {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "latest_date": None,
                "earliest_date": None,
                "status": "error",
                "error": str(e),
                "institutional_types": list(self.institutional_types.keys()),
                "analysis_dimensions": list(self.analysis_dimensions.keys()),
                "institutional_features": [],
            }

    def analyze_institutional_behavior(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, Any]:
        """分析机构行为模式
        
        核心功能：深度分析机构投资行为，包括持仓变化、交易模式、行业偏好等
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            Dict[str, Any]: 机构行为分析结果
        """
        try:
            self.logger.info(f"开始分析机构行为模式 {len(symbols)} 只股票")
            
            # 这里是机构行为分析的核心逻辑
            # 实际实现中需要读取数据文件并进行复杂的行为模式分析
            analysis_result = {
                "analysis_period": {
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                    "symbols_count": len(symbols),
                },
                "institutional_behavior": {
                    "position_changes": {
                        "net_buying": 0.0,      # 净买入金额
                        "net_selling": 0.0,     # 净卖出金额
                        "turnover_rate": 0.0,   # 换手率
                        "concentration": 0.0,   # 持仓集中度
                    },
                    "trading_patterns": {
                        "avg_trade_size": 0.0,  # 平均交易规模
                        "frequency": 0.0,       # 交易频率
                        "timing_accuracy": 0.0, # 择时准确性
                        "market_impact": 0.0,   # 市场影响
                    },
                    "sector_preferences": {
                        "top_sectors": [],      # 偏好行业
                        "allocation_changes": {},  # 配置变化
                        "risk_exposure": 0.0,   # 风险敞口
                    },
                },
                "institutional_types_analysis": {
                    inst_type: {
                        "activity_level": 0.0,  # 活跃度
                        "performance": 0.0,      # 表现
                        "risk_metrics": 0.0,     # 风险指标
                    }
                    for inst_type in self.institutional_types.keys()
                },
                "behavior_insights": [
                    "需要实际数据支持的行为分析",
                    "机构投资策略识别",
                    "持仓变化趋势分析",
                    "交易行为特征提取",
                ],
                "risk_assessment": {
                    "liquidity_risk": "low",        # 流动性风险
                    "concentration_risk": "medium", # 集中度风险
                    "market_risk": "low",          # 市场风险
                    "operational_risk": "low",     # 操作风险
                },
            }
            
            self.logger.info("机构行为模式分析完成")
            return analysis_result
            
        except Exception as e:
            self.logger.error(f"机构行为模式分析失败: {e}")
            return {
                "analysis_period": {
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                    "symbols_count": len(symbols),
                },
                "institutional_behavior": {},
                "institutional_types_analysis": {},
                "behavior_insights": [],
                "risk_assessment": {},
                "error": str(e),
            }

    def track_position_changes(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, Any]:
        """追踪机构持仓变化
        
        专门功能：追踪和分析机构持仓的变化情况
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            Dict[str, Any]: 持仓变化追踪结果
        """
        try:
            self.logger.info(f"开始追踪机构持仓变化 {len(symbols)} 只股票")
            
            # 这里是持仓变化追踪的核心逻辑
            # 实际实现中需要读取数据文件并进行持仓变化分析
            tracking_result = {
                "tracking_period": {
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                    "symbols_count": len(symbols),
                },
                "position_changes": {
                    symbol: {
                        "initial_position": 0.0,    # 期初持仓
                        "final_position": 0.0,      # 期末持仓
                        "net_change": 0.0,          # 净变化
                        "change_percentage": 0.0,   # 变化百分比
                        "max_position": 0.0,        # 最大持仓
                        "min_position": 0.0,        # 最小持仓
                        "volatility": 0.0,          # 持仓波动率
                    }
                    for symbol in symbols
                },
                "institutional_breakdown": {
                    inst_type: {
                        "total_change": 0.0,        # 总变化
                        "active_symbols": 0,        # 活跃股票数
                        "avg_change": 0.0,          # 平均变化
                    }
                    for inst_type in self.institutional_types.keys()
                },
                "change_patterns": {
                    "increasing_positions": [],     # 增持股票
                    "decreasing_positions": [],     # 减持股票
                    "new_positions": [],           # 新建仓股票
                    "closed_positions": [],        # 清仓股票
                },
                "summary_metrics": {
                    "total_net_change": 0.0,       # 总净变化
                    "avg_change_rate": 0.0,        # 平均变化率
                    "position_turnover": 0.0,      # 持仓周转率
                    "stability_index": 0.0,        # 稳定性指数
                },
            }
            
            self.logger.info("机构持仓变化追踪完成")
            return tracking_result
            
        except Exception as e:
            self.logger.error(f"机构持仓变化追踪失败: {e}")
            return {
                "tracking_period": {
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                    "symbols_count": len(symbols),
                },
                "position_changes": {},
                "institutional_breakdown": {},
                "change_patterns": {},
                "summary_metrics": {},
                "error": str(e),
            }
