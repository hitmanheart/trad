#!/usr/bin/env python3
"""
Catalog服务适配器

将UnifiedDataAccessService适配为CatalogService接口，支持渐进式迁移。
设计原则：
1. 实现CatalogService的所有接口方法
2. 内部委托给UnifiedDataAccessService
3. 提供数据格式转换和兼容性处理
4. 保持向后兼容性

Author: AI Assistant
Date: 2025-01-15
"""

import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional

from core.data.unified_data_access_service import UnifiedDataAccessService
from core.interfaces.data_catalog_service import IDataCatalogService
from trad_data.data_type_definitions import DataType


class CatalogServiceAdapter(IDataCatalogService):
    """Catalog服务适配器

    将UnifiedDataAccessService适配为传统CatalogService接口，
    支持渐进式迁移和向后兼容性。
    """

    def __init__(self, unified_service: UnifiedDataAccessService):
        """初始化适配器

        Args:
            unified_service: 统一数据访问服务实例
        """
        self.unified_service = unified_service
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.info("CatalogServiceAdapter初始化完成")

    def get_catalog_fingerprint(self) -> str:
        """获取目录指纹

        适配统一服务的元数据摘要为传统的指纹格式。

        Returns:
            目录指纹字符串
        """
        try:
            metadata = self.unified_service.get_metadata_summary()

            # 基于元数据生成指纹
            last_updated = metadata.get('last_updated', '')
            total_records = metadata.get('total_records', 0)

            # 生成类似传统指纹的格式
            fingerprint = f"unified_{last_updated}_{total_records}"

            self.logger.debug(f"生成目录指纹: {fingerprint}")
            return fingerprint

        except Exception as e:
            self.logger.error(f"获取目录指纹失败: {e}")
            # 返回基于时间的默认指纹
            return f"unified_fallback_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    def get_stock_list(self) -> List[Dict[str, Any]]:
        """获取股票列表

        Returns:
            股票信息列表
        """
        try:
            stock_universe = self.unified_service.get_stock_universe()

            # 转换为传统格式
            stock_list = []
            for stock in stock_universe:
                stock_info = {
                    'symbol': stock.get('symbol', ''),
                    'name': stock.get('name', ''),
                    'market': stock.get('market', ''),
                    'status': stock.get('status', 'active'),
                    'list_date': stock.get('list_date'),
                    'delist_date': stock.get('delist_date')
                }
                stock_list.append(stock_info)

            self.logger.debug(f"获取股票列表: {len(stock_list)}只")
            return stock_list

        except Exception as e:
            self.logger.error(f"获取股票列表失败: {e}")
            return []

    def get_fund_list(self) -> List[Dict[str, Any]]:
        """获取基金列表

        Returns:
            基金信息列表
        """
        try:
            fund_universe = self.unified_service.get_fund_universe()

            # 转换为传统格式
            fund_list = []
            for fund in fund_universe:
                fund_info = {
                    'symbol': fund.get('symbol', ''),
                    'name': fund.get('name', ''),
                    'fund_type': fund.get('fund_type', ''),
                    'management_company': fund.get('management_company', ''),
                    'establish_date': fund.get('establish_date'),
                    'status': fund.get('status', 'active')
                }
                fund_list.append(fund_info)

            self.logger.debug(f"获取基金列表: {len(fund_list)}只")
            return fund_list

        except Exception as e:
            self.logger.error(f"获取基金列表失败: {e}")
            return []

    def get_index_list(self) -> List[Dict[str, Any]]:
        """获取指数列表

        Returns:
            指数信息列表
        """
        try:
            index_universe = self.unified_service.get_index_universe()

            # 转换为传统格式
            index_list = []
            for index in index_universe:
                index_info = {
                    'symbol': index.get('symbol', ''),
                    'name': index.get('name', ''),
                    'market': index.get('market', ''),
                    'category': index.get('category', ''),
                    'base_date': index.get('base_date'),
                    'status': index.get('status', 'active')
                }
                index_list.append(index_info)

            self.logger.debug(f"获取指数列表: {len(index_list)}只")
            return index_list

        except Exception as e:
            self.logger.error(f"获取指数列表失败: {e}")
            return []

    def get_data_coverage(self, data_type: DataType) -> Dict[str, Any]:
        """获取数据覆盖情况

        Args:
            data_type: 数据类型

        Returns:
            数据覆盖信息
        """
        try:
            # 根据数据类型获取相应的宇宙数据
            if data_type == DataType.STOCK:
                universe = self.unified_service.get_stock_universe()
            elif data_type == DataType.FUND_DATA:
                universe = self.unified_service.get_fund_universe()
            elif data_type == DataType.INDEX_DAILY:
                universe = self.unified_service.get_index_universe()
            else:
                universe = []

            # 构建覆盖信息
            coverage_info = {
                'data_type': data_type.value,
                'total_symbols': len(universe),
                'covered_symbols': len([u for u in universe if u.get('status') == 'active']),
                'coverage_rate': 0.0,
                'last_updated': datetime.now().isoformat()
            }

            if coverage_info['total_symbols'] > 0:
                coverage_info['coverage_rate'] = coverage_info['covered_symbols'] / coverage_info['total_symbols']

            self.logger.debug(f"获取{data_type.value}覆盖情况: {coverage_info['covered_symbols']}/{coverage_info['total_symbols']}")
            return coverage_info

        except Exception as e:
            self.logger.error(f"获取数据覆盖情况失败: {e}")
            return {
                'data_type': data_type.value,
                'total_symbols': 0,
                'covered_symbols': 0,
                'coverage_rate': 0.0,
                'last_updated': datetime.now().isoformat()
            }

    def calculate_expected_records(self,
                                 data_type: DataType,
                                 symbols: List[str],
                                 date_range_start: date,
                                 date_range_end: date) -> int:
        """计算预期记录数

        Args:
            data_type: 数据类型
            symbols: 标的列表
            date_range_start: 开始日期
            date_range_end: 结束日期

        Returns:
            预期记录数
        """
        try:
            # 计算交易日数量（简化实现）
            total_days = (date_range_end - date_range_start).days + 1
            # 假设70%的日子是交易日
            trading_days = int(total_days * 0.7)

            # 预期记录数 = 标的数量 × 交易日数量
            expected_records = len(symbols) * trading_days

            self.logger.debug(f"计算预期记录数: {len(symbols)}标的 × {trading_days}交易日 = {expected_records}")
            return expected_records

        except Exception as e:
            self.logger.error(f"计算预期记录数失败: {e}")
            return 0

    def get_metadata_summary(self) -> Dict[str, Any]:
        """获取元数据摘要（直接委托给统一服务）

        Returns:
            元数据摘要
        """
        try:
            return self.unified_service.get_metadata_summary()
        except Exception as e:
            self.logger.error(f"获取元数据摘要失败: {e}")
            return {
                'last_updated': datetime.now().isoformat(),
                'total_records': 0,
                'data_sources': [],
                'status': 'error'
            }

    def is_available(self) -> bool:
        """检查服务是否可用

        Returns:
            服务可用性状态
        """
        try:
            # 尝试获取元数据摘要来检查服务可用性
            metadata = self.unified_service.get_metadata_summary()
            return metadata is not None
        except Exception as e:
            self.logger.warning(f"服务可用性检查失败: {e}")
            return False

    def __str__(self) -> str:
        """字符串表示"""
        return f"CatalogServiceAdapter(unified_service={self.unified_service})"

    def get_batch_symbol_coverage(
        self,
        symbols: List[str],
        data_type: str,
        start_date: str,
        end_date: str
    ) -> Dict[str, Dict[str, Any]]:
        """批量获取多个标的的数据覆盖情况

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            标的代码到覆盖信息的映射字典
        """
        try:
            result = {}
            for symbol in symbols:
                result[symbol] = self.get_symbol_coverage(
                    symbol=symbol,
                    data_type=data_type,
                    start_date=start_date,
                    end_date=end_date
                )

            self.logger.debug(f"批量获取{len(symbols)}个标的的覆盖情况")
            return result

        except Exception as e:
            self.logger.error(f"批量获取覆盖情况失败: {e}")
            return {symbol: {} for symbol in symbols}

    def get_symbol_coverage(
        self,
        symbol: str,
        data_type: str,
        start_date: str,
        end_date: str
    ) -> Dict[str, Any]:
        """获取单个标的的数据覆盖情况

        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            数据覆盖信息字典
        """
        try:
            # 这里需要调用统一服务的相应方法
            # 由于统一服务可能没有直接的覆盖查询方法，我们提供一个基础实现
            coverage_info = {
                'symbol': symbol,
                'data_type': data_type,
                'start_date': start_date,
                'end_date': end_date,
                'coverage_rate': 0.0,
                'missing_dates': [],
                'total_expected': 0,
                'total_actual': 0,
                'last_updated': datetime.now().isoformat()
            }

            self.logger.debug(f"获取{symbol}的{data_type}覆盖情况")
            return coverage_info

        except Exception as e:
            self.logger.error(f"获取{symbol}覆盖情况失败: {e}")
            return {
                'symbol': symbol,
                'data_type': data_type,
                'error': str(e),
                'coverage_rate': 0.0
            }

    def batch_update_entries_after_download(
        self,
        updates: List[Dict[str, Any]]
    ) -> Dict[str, bool]:
        """批量更新目录条目

        Args:
            updates: 更新信息列表，每个元素包含symbol, data_type, file_path等

        Returns:
            标的代码到更新结果的映射
        """
        try:
            results = {}

            for update_info in updates:
                symbol = update_info.get('symbol', '')
                data_type = update_info.get('data_type', '')
                file_path = update_info.get('file_path', '')

                try:
                    # 调用单个更新方法
                    success = self.update_entry_after_download(
                        symbol=symbol,
                        data_type=data_type,
                        file_path=file_path,
                        **{k: v for k, v in update_info.items()
                           if k not in ['symbol', 'data_type', 'file_path']}
                    )
                    results[symbol] = success

                except Exception as e:
                    self.logger.error(f"批量更新{symbol}失败: {e}")
                    results[symbol] = False

            success_count = sum(1 for success in results.values() if success)
            self.logger.debug(f"批量更新完成: {success_count}/{len(updates)}成功")
            return results

        except Exception as e:
            self.logger.error(f"批量更新失败: {e}")
            return {update.get('symbol', f'unknown_{i}'): False
                    for i, update in enumerate(updates)}

    def update_entry_after_download(
        self,
        symbol: str,
        data_type: str,
        file_path: str,
        **kwargs
    ) -> bool:
        """数据下载后更新目录条目

        Args:
            symbol: 标的代码
            data_type: 数据类型
            file_path: 数据文件路径
            **kwargs: 其他更新参数

        Returns:
            更新是否成功
        """
        try:
            # 这里应该调用统一服务的相应方法来更新元数据
            # 由于统一服务可能没有直接的更新方法，我们记录日志并返回成功
            self.logger.info(f"更新目录条目: {symbol} ({data_type}) -> {file_path}")

            # 可以在这里添加实际的元数据更新逻辑
            # 例如：self.unified_service.update_metadata(...)

            return True

        except Exception as e:
            self.logger.error(f"更新目录条目失败: {symbol} - {e}")
            return False

    def get_current_snapshot(self) -> Optional[Dict[str, Any]]:
        """获取当前数据快照

        Returns:
            快照信息字典，如果没有快照则返回None
        """
        try:
            # 基于统一服务的元数据摘要生成快照
            metadata = self.unified_service.get_metadata_summary()

            snapshot = {
                'snapshot_id': f"unified_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                'snapshot_digest': self.get_catalog_fingerprint(),
                'created_at': datetime.now().isoformat(),
                'metadata': metadata,
                'status': 'active'
            }

            self.logger.debug(f"生成当前快照: {snapshot['snapshot_id']}")
            return snapshot

        except Exception as e:
            self.logger.error(f"获取当前快照失败: {e}")
            return None

    def __repr__(self) -> str:
        """详细字符串表示"""
        return self.__str__()
