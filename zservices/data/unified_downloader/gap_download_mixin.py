#!/usr/bin/env python3
"""
缺口下载混入类 - 提供统一的缺口数据下载逻辑
用于在数据工作流中处理数据缺口的下载任务
"""

from collections.abc import Callable
from typing import Any


# 使用一个简单的模拟审计日志记录器来避免导入问题
class SimpleAuditLogger:
    def log(self, stage: str, event: str, data: dict | None = None, trace_id: str | None = None, level: str = "INFO"):
        # 简单打印日志信息
        print(f"Audit Log - Stage: {stage}, Event: {event}, Data: {data}, Trace ID: {trace_id}")

# 创建全局审计日志记录器实例
audit_logger = SimpleAuditLogger()

from trad_data.metadata.manager_factory import MetaManagerFactory


class GapDownloadMixin:
    """缺口下载混入类 - 提供统一的缺口数据下载方法"""

    def execute_gap_download_template(
        self,
        gaps: list[dict[str, Any]],
        data_type: str,
        data_getter: Callable[[str, str, str], Any],
        validator_saver: Callable[[str, Any, str, str], bool],
        trace_id: str | None = None,
        display_name: str | None = None,
        stage: str | None = None
    ) -> bool:
        """缺口下载模板方法 - 统一处理逻辑

        Args:
            gaps: 数据缺口列表
            data_type: 数据类型标识
            data_getter: 数据获取函数 (symbol, start_date, end_date) -> data
            validator_saver: 验证保存函数 (symbol, data, start_date, end_date) -> bool
            trace_id: 跟踪ID
            display_name: 显示名称, 默认使用data_type
            stage: 阶段状态名称,默认为f"{data_type}_gap_download"

        Returns:
            bool: 是否成功
        """
        if not gaps:
            display = display_name or data_type
            print(f"没有{display}数据缺口, 跳过下载")
            return True

        # 设置默认值
        display = display_name or data_type
        audit_stage = stage or f"{data_type}_gap_download"

        # 记录开始日志
        audit_logger.log(
            stage=audit_stage,
            event="download_started",
            data={
                "gaps_count": len(gaps),
                "symbols_sample": [gap.get("symbol") for gap in gaps[:10]],
                "data_type": data_type,
            },
            trace_id=trace_id or "",
        )

        success_count = 0
        failed_count = 0

        print(f"开始下载{len(gaps)} {data_type} 数据缺口")

        # 逐个处理缺口
        for i, gap in enumerate(gaps, 1):
            # 初始化变量
            symbol = ""
            start_date = ""
            end_date = ""

            try:
                symbol = gap.get("symbol", "")
                date_range = gap.get("date_range", {})
                start_date = date_range.get("start", "")
                end_date = date_range.get("end", "")

                if not all([symbol, start_date, end_date]):
                    print(f"警告:缺口信息不完整 {gap}")
                    failed_count += 1
                    continue

                print(f"[{i}/{len(gaps)}] 下载 {symbol} {display} 数据: "
                      f"{start_date} 至 {end_date}")

                # 获取数据
                data = data_getter(symbol, start_date, end_date)

                # 验证并保存数据
                if validator_saver(symbol, data, start_date, end_date):
                    success_count += 1
                    print(f"{symbol} {display} 数据下载成功")
                else:
                    failed_count += 1
                    print(f"⚠️ {symbol} {display} 数据为空,跳过")

            except Exception as e:
                failed_count += 1
                print(f"{symbol} {display} 数据下载失败: {e}")

                # 记录失败日志
                audit_logger.log(
                    stage=audit_stage,
                    event="download_failed",
                    data={
                        "symbol": symbol,
                        "error": str(e),
                        "start_date": start_date,
                        "end_date": end_date,
                    },
                    trace_id=trace_id or "",
                )
                continue

        # 记录完成日志
        audit_logger.log(
            stage=audit_stage,
            event="download_completed",
            data={
                "success_count": success_count,
                "failed_count": failed_count,
                "total_gaps": len(gaps),
                "data_type": data_type,
            },
            trace_id=trace_id or "",
        )

        # 统一结果输出并返回总状态
        if success_count > 0:
            print(f"成功下载 {success_count} 个{display}数据缺失")
            if failed_count > 0:
                print(f"⚠️ {failed_count} 个缺失下载失败")
            # 下载完成后刷新元数据缓存并导出保存缓存与文件状态同步
            try:
                self._refresh_metadata_for_data_type(data_type, trace_id)
            except Exception as e:
                audit_logger.log(
                    stage=audit_stage,
                    event="metadata_refresh_failed",
                    data={
                        "data_type": data_type,
                        "error": str(e),
                    },
                    trace_id=trace_id or "",
                )
            return True
        else:
            print(f"没有成功下载任何{display}数据缺口")
            return False

    def _refresh_metadata_for_data_type(self, data_type: str, trace_id: str | None = None) -> None:
        """根据数据类型刷新与导出元数据

        将数据类型的标准化元数据通过 MetaManagerFactory实例 刷新缓存并导出元数据
        """
        # 归一化到工厂类型
        type_mapping = {
            "stock": "stock_daily",
            "stock_daily": "stock_daily",
            "index": "index_daily",
            "index_daily": "index_daily",
            "fund": "fund_data",
            "fund_data": "fund_data",
        }
        normalized_type = type_mapping.get(data_type, data_type)

        manager = MetaManagerFactory.get_manager(normalized_type)
        if manager is None:
            audit_logger.log(
                stage=f"{normalized_type}_metadata",
                event="meta_manager_missing",
                data={"data_type": data_type, "normalized_type": normalized_type},
                trace_id=trace_id or "",
            )
            return

        # 刷新并导出元数据
        manager.refresh_cache()
        manager.export_metadata()

        audit_logger.log(
            stage=f"{normalized_type}_metadata",
            event="metadata_refreshed",
            data={"data_type": data_type, "normalized_type": normalized_type},
            trace_id=trace_id or "",
        )
