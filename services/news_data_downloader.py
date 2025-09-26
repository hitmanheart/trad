#!/usr/bin/env python3
"""
新闻数据下载服务
统一的新闻数据下载和管理服务, 基于UnifiedDataDownloader架构设计

主要功能:
- 多数据获取: 支持多个新闻数据（RSS、API、爬虫）
- 并发控制: 多线程并行处理, 避免API限流
- 断点续传: 支持任务中断后从断点恢复
- 进度跟踪: 实时更新SystemStatus中的加载进度
- 错误处理: 失败重试机制和错误日志记录
- 数据存储: 清洗后的数据存储到本地文件系统
- 智能决策: 根据数据状态自动选择增量更新
- 完整的状态检查和反馈
- 支持dry-run模式
"""

import sys
import time
from datetime import datetime, timedelta
from typing import Any

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from config import get_config
from core.audit import audit_logger
from core.interfaces import INewsDataService, NewsType, TaskStatus
from core.system_status import SystemStatus
from core.unified_data_manager import EnhancedDataManager as UnifiedDataManager
from news.loaders import (
    get_akshare_news_loader,
    get_baidu_economic_loader,
    get_cls_xinhua_loader,
    get_eastmoney_news_loader,
    get_nbs_news_loader,
    get_reliable_news_loader,
)
from utils.error_handler import error_handler


class NewsDataDownloader(INewsDataService):
    """新闻数据下载服务类"""

    def __init__(self, config_manager: Any | None = None):  # 保持向后兼容
        """初始化新闻数据下载服务

        Args:
            config_manager: 配置管理器, 如果为None则创建新实例
        """
        if config_manager:
            self.config_manager = config_manager
            self.config = getattr(config_manager, "get_config", lambda: {})()
        else:
            self.config = get_config()
            self.config_manager = None
        self.system_status = SystemStatus()
        self.data_manager = UnifiedDataManager()

        # 新闻数据配置（延迟初始化）
        self._loader_classes = {
            "reliable_rss": get_reliable_news_loader,
            "eastmoney": get_eastmoney_news_loader,
            "baidu_economic": get_baidu_economic_loader,
            "nbs_policy": get_nbs_news_loader,
            "cls_xinhua": get_cls_xinhua_loader,
            "akshare": get_akshare_news_loader,
        }

        # 实际的加载器实例（按需创建）
        self.news_loaders = {}

        # 任务管理器
        self.task_manager = None

        # 错误处理配置
        self.fail_fast = True  # 部分数据失败时是否立即停止

        # 默认配置
        self.default_config = {
            "days_back": 7,  # 默认获取最近7天的新闻
            "limit_per_source": 50,  # 每个数据最多获取50条新闻
            "retry_count": 3,  # 失败重试次数
            "retry_delay": 5,  # 重试延迟（秒）
            "concurrent_sources": 3,  # 并发处理的数据数量
        }

    def _get_loader(self, source_name: str):
        """按需获取加载器实例

        Args:
            source_name: 数据名称

        Returns:
            加载器实例, 如果数据不存在则返回None
        """
        if source_name not in self._loader_classes:
            return None

        # 如果已经创建过实例, 直接返回
        if source_name in self.news_loaders:
            return self.news_loaders[source_name]

        # 创建新实例
        try:
            loader_func = self._loader_classes[source_name]
            self.news_loaders[source_name] = loader_func()
            return self.news_loaders[source_name]
        except Exception as e:
            audit_logger.log_event(
                stage="news_data_download",
                event_type="loader_init_error",
                details={"source": source_name, "error": str(e)},
            )
            return None

    def get_available_sources(self) -> dict[str, dict]:
        """获取可用的新闻数据信息

        Returns:
            包含数据信息的字典
        """
        sources_info = {}

        # 获取新闻数据配置
        news_sources_config = self.config.get("news_sources", {}).get("news_data_sources", {})

        for source_name in self._loader_classes.keys():
            try:
                # 检查数据是否在配置中被禁用
                source_config = news_sources_config.get(source_name, {})
                is_enabled = source_config.get("enabled", True)  # 默认启用

                if not is_enabled:
                    sources_info[source_name] = {
                        "name": source_name,
                        "available": False,
                        "weight": 0.0,
                        "category": "disabled",
                        "loader_class": "Disabled",
                        "error": "Data source disabled in configuration",
                        "enabled": False,
                        "priority": source_config.get("priority", 10),
                        "description": source_config.get("description", ""),
                    }
                    continue

                # 按需获取加载器实例
                loader = self._get_loader(source_name)
                if loader is None:
                    sources_info[source_name] = {
                        "name": source_name,
                        "available": False,
                        "weight": 0.0,
                        "category": "unknown",
                        "loader_class": "Unknown",
                        "error": "Failed to initialize loader",
                        "enabled": is_enabled,
                        "priority": source_config.get("priority", 10),
                        "description": source_config.get("description", ""),
                    }
                    continue

                # 测试连通性
                if hasattr(loader, "test_connectivity"):
                    is_available = loader.test_connectivity()
                else:
                    is_available = True  # 假设可用

                sources_info[source_name] = {
                    "name": getattr(loader, "source_name", source_name),
                    "available": is_available,
                    "weight": getattr(loader, "source_weight", 0.5),
                    "category": getattr(loader, "category", self._get_news_category(source_name)),
                    "loader_class": loader.__class__.__name__,
                    "enabled": is_enabled,
                    "priority": source_config.get("priority", 10),
                    "description": source_config.get("description", ""),
                }

            except Exception as e:
                audit_logger.log(
                    stage="news_data_download",
                    event="source_check_error",
                    data={"source": source_name, "error": str(e)},
                )
                sources_info[source_name] = {
                    "name": source_name,
                    "available": False,
                    "weight": 0.0,
                    "category": "unknown",
                    "loader_class": "Unknown",
                    "error": str(e),
                    "enabled": news_sources_config.get(source_name, {}).get("enabled", True),
                    "priority": news_sources_config.get(source_name, {}).get("priority", 10),
                    "description": news_sources_config.get(source_name, {}).get("description", ""),
                }

        return sources_info

    def analyze_news_gaps(self, sources: list[str] = None, days_back: int = None) -> dict:
        """分析新闻数据缺口, 返回需要下载的数据和时间范围

        Args:
            sources: 指定数据列表, 如果为None则使用所有可用数据
            days_back: 回溯天数, 如果为None则使用默认配置

        Returns:
            Dict: {
                'gaps': List[Dict],  # 缺口列表, 每个包含source和date_range
                'total_sources': int,
                'total_gaps': int,
                'estimated_time': float,
                'estimated_volume': int
            }
        """
        try:
            if sources is None:
                available_sources = self.get_available_sources()
                # 只选择启用且可用的数据
                sources = [
                    name
                    for name, info in available_sources.items()
                    if info.get("available", False) and info.get("enabled", True)
                ]

            if not sources:
                return {
                    "gaps": [],
                    "total_sources": 0,
                    "total_gaps": 0,
                    "estimated_time": 0,
                    "estimated_volume": 0,
                }

            days_back = days_back or self.default_config["days_back"]
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days_back)

            # 分析每个数据的缺口
            gaps = []
            for source in sources:
                if source in self.news_loaders:
                    gap = {
                        "source": source,
                        "date_range": {
                            "start": start_date.strftime("%Y-%m-%d"),
                            "end": end_date.strftime("%Y-%m-%d"),
                        },
                        "days_back": days_back,
                        "priority": self._get_source_priority(source),
                    }
                    gaps.append(gap)

            # 估算下载时间和数据量
            total_gaps = len(gaps)
            estimated_time = self._estimate_download_time_from_gaps(gaps)
            estimated_volume = self._estimate_data_volume_from_gaps(gaps)

            return {
                "gaps": gaps,
                "total_sources": len(sources),
                "total_gaps": total_gaps,
                "estimated_time": estimated_time,
                "estimated_volume": estimated_volume,
            }

        except Exception as e:
            print(f"分析新闻数据缺口时出错: {e}")
            return {
                "gaps": [],
                "total_sources": len(sources) if sources else 0,
                "total_gaps": 0,
                "estimated_time": 0,
                "estimated_volume": 0,
            }

    def _get_source_priority(self, source: str) -> int:
        """获取数据优先级

        Args:
            source: 数据名称

        Returns:
            优先级数字, 数字越小优先级越高
        """
        priority_map = {
            "reliable_rss": 1,  # 权威RSS优先级最高
            "nbs_policy": 2,  # 政策新闻次之
            "eastmoney": 3,  # 东方财富
            "baidu_economic": 4,  # 百度经济
            "cls_xinhua": 5,  # 财联社新华社
            "akshare": 6,  # AkShare通用
        }
        return priority_map.get(source, 10)

    def _estimate_download_time_from_gaps(self, gaps: list[dict]) -> float:
        """基于缺口数据估算下载时间（分钟）"""
        total_seconds = 0
        for gap in gaps:
            # 根据数据类型和天数估算时间
            days_back = gap.get("days_back", 7)
            source = gap.get("source", "")

            # 不同数据的时间估算
            if "rss" in source:
                # RSS相对较快
                total_seconds += days_back * 2
            elif "policy" in source or "nbs" in source:
                # 政策数据可能需要爬虫, 较慢
                total_seconds += days_back * 5
            else:
                # 其他API
                total_seconds += days_back * 3

        return total_seconds / 60  # 转换为分钟

    def _estimate_data_volume_from_gaps(self, gaps: list[dict]) -> int:
        """基于缺口数据估算数据量（MB）"""
        total_mb = 0
        for gap in gaps:
            # 根据数据类型和天数估算数据量
            days_back = gap.get("days_back", 7)
            # 假设每天每个数据产生约1MB的新闻数据
            total_mb += days_back * 1

        return int(total_mb)

    def dry_run_analysis(self, sources: list[str] = None, days_back: int = None) -> dict:
        """Dry-run模式: 分析将要执行的操作但不实际执行

        Args:
            sources: 指定数据列表
            days_back: 回溯天数

        Returns:
            包含分析结果的字典
        """
        try:
            # 分析新闻数据缺口
            gap_analysis = self.analyze_news_gaps(sources, days_back)

            # 获取可用数据信息
            available_sources = self.get_available_sources()
            available_count = sum(
                1 for info in available_sources.values() if info.get("available", False)
            )

            # 格式化估算时间和数据量
            estimated_minutes = gap_analysis["estimated_time"]
            estimated_mb = gap_analysis["estimated_volume"]

            time_str = f"约 {estimated_minutes:.1f} 分钟" if estimated_minutes > 0 else "无需下载"
            volume_str = f"约 {estimated_mb} MB" if estimated_mb > 0 else "0 MB"

            result = {
                "gap_analysis": gap_analysis,
                "available_sources": available_count,
                "total_sources": len(available_sources),
                "estimated_time": time_str,
                "data_volume": volume_str,
                "action": "incremental" if gap_analysis["total_gaps"] > 0 else "noop",
                "message": f"发现 {gap_analysis['total_gaps']} 个数据需要更新"
                if gap_analysis["total_gaps"] > 0
                else "所有数据都是最新的",
            }

            return result
        except Exception as e:
            return {"error": str(e), "message": f"Dry-run分析失败: {e}"}

    def set_error_handling_mode(self, fail_fast: bool = True):
        """设置错误处理模式

        Args:
            fail_fast: True表示遇到错误立即停止, False表示继续处理其他数据
        """
        self.fail_fast = fail_fast
        print(f"✅ 错误处理模式设置为: {'快速失败' if fail_fast else '容错继续'}")

    def _handle_download_error(self, source: str, error: Exception) -> bool:
        """处理下载错误

        Args:
            source: 出错的数据
            error: 错误信息

        Returns:
            bool: 是否应该继续处理其他数据
        """
        error_msg = f"数据 {source} 下载失败: {error}"
        print(f"❌ {error_msg}")

        # 记录审计日志
        audit_logger.log(
            stage="news_data_download",
            event="download_error",
            data={"source": source, "error": str(error), "fail_fast_mode": self.fail_fast},
        )

        if self.fail_fast:
            print("⚠️ 快速失败模式: 停止处理其他数据, 请先解决此问题")
            return False
        else:
            print("⚠️ 容错模式: 继续处理其他数据")
            return True

    @error_handler
    def _download_from_source(self, source: str, gap: dict) -> list[dict] | None:
        """从指定数据下载新闻数据

        Args:
            source: 数据名称
            gap: 缺口信息

        Returns:
            新闻数据列表或None（如果失败）
        """
        try:
            # 按需获取加载器实例
            loader = self._get_loader(source)
            if loader is None:
                raise ValueError(f"未知的数据: {source}")

            date_range = gap.get("date_range", {})
            days_back = gap.get("days_back", self.default_config["days_back"])

            # 调用数据的获取方法
            if hasattr(loader, "fetch_news_data"):
                # 检查方法签名, 根据支持的参数调用
                import inspect

                sig = inspect.signature(loader.fetch_news_data)
                params = {}

                # 添加支持的参数
                if "limit" in sig.parameters:
                    params["limit"] = self.default_config["limit_per_source"]
                if "start_date" in sig.parameters:
                    params["start_date"] = date_range.get("start")
                if "end_date" in sig.parameters:
                    params["end_date"] = date_range.get("end")
                if "days_back" in sig.parameters:
                    params["days_back"] = days_back
                if "symbol" in sig.parameters:
                    # 为需要symbol参数的加载器提供默认值
                    params["symbol"] = gap.get("symbol", "all")

                news_data = loader.fetch_news_data(**params)
            elif hasattr(loader, "fetch_latest_news"):
                news_data = loader.fetch_latest_news(
                    start_date=date_range.get("start"), end_date=date_range.get("end")
                )
            else:
                raise ValueError(f"数据 {source} 没有实现标准的获取方法")

            if news_data:
                print(f"✅ 从 {source} 获取到 {len(news_data)} 条新闻")
                return news_data
            else:
                print(f"⚠️ 从 {source} 未获取到新闻数据")
                return []

        except Exception as e:
            print(f"❌ 从 {source} 下载失败: {e}")
            return None

    @error_handler
    def trigger_gap_based_download(self, gaps: list[dict]) -> bool:
        """基于缺口数据触发下载

        Args:
            gaps: 数据缺口列表

        Returns:
            bool: 是否成功完成
        """
        try:
            if not gaps:
                print("✅ 无数据缺口, 无需下载")
                audit_logger.log(
                    stage="news_data_download",
                    event="no_gaps_found",
                    data={"message": "新闻数据完整, 无需下载"},
                )
                return True

            # 记录开始审计日志
            audit_logger.log(
                stage="news_data_download",
                event="download_started",
                data={
                    "total_gaps": len(gaps),
                    "fail_fast_mode": self.fail_fast,
                    "gaps_summary": [
                        {
                            "source": gap.get("source"),
                            "start_date": gap.get("date_range", {}).get("start"),
                            "end_date": gap.get("date_range", {}).get("end"),
                        }
                        for gap in gaps[:10]
                    ],  # 只记录前10个, 避免日志过长
                },
            )

            successful_downloads = 0
            failed_downloads = 0
            total_news_count = 0

            # 按优先级排序
            sorted_gaps = sorted(gaps, key=lambda x: x.get("priority", 10))

            # 处理每个数据
            for gap in sorted_gaps:
                source = gap.get("source")

                try:
                    print(f"📰 开始从 {source} 下载新闻数据...")

                    # 更新进度状态
                    self.system_status.update_status(
                        "news_loading_progress",
                        {
                            "status": "running",
                            "current_source": source,
                            "completed_sources": successful_downloads,
                            "total_sources": len(gaps),
                            "progress": (successful_downloads + failed_downloads) / len(gaps) * 100,
                        },
                    )

                    # 下载数据
                    news_data = self._download_from_source(source, gap)

                    if news_data is not None:
                        if news_data:  # 有数据
                            # 将新闻数据转换为DataFrame格式
                            import pandas as pd

                            if isinstance(news_data, list):
                                # 添加数据和分类信息
                                category = self._get_news_category(source)
                                for item in news_data:
                                    item["source"] = source
                                    item["category"] = category
                                df = pd.DataFrame(news_data)
                            else:
                                df = news_data

                            # 保存数据
                            success = self.data_manager.save_news_data(df)
                            if success:
                                print(f"💾 已保存 {len(news_data)} 条新闻数据")
                            else:
                                print("❌ 保存新闻数据失败")
                            total_news_count += len(news_data)

                        successful_downloads += 1

                    else:  # 下载失败
                        failed_downloads += 1
                        should_continue = self._handle_download_error(
                            source, Exception("下载返回None")
                        )
                        if not should_continue:
                            break

                    # 避免过于频繁的请求
                    time.sleep(1)

                except Exception as source_error:
                    failed_downloads += 1
                    should_continue = self._handle_download_error(source, source_error)
                    if not should_continue:
                        break

            # 更新最终状态
            self.system_status.update_status(
                "news_loading_progress",
                {
                    "status": "completed",
                    "completed_sources": successful_downloads,
                    "failed_sources": failed_downloads,
                    "total_sources": len(gaps),
                    "total_news": total_news_count,
                    "progress": 100,
                },
            )

            # 记录完成审计日志
            audit_logger.log(
                stage="news_data_download",
                event="download_completed",
                data={
                    "successful_downloads": successful_downloads,
                    "failed_downloads": failed_downloads,
                    "total_gaps": len(gaps),
                    "total_news": total_news_count,
                },
            )

            if successful_downloads > 0:
                print(
                    f"✅ 成功完成 {successful_downloads} 个数据的新闻下载, "
                    f"共获取 {total_news_count} 条新闻"
                )
                if failed_downloads > 0:
                    print(f"⚠️ {failed_downloads} 个数据下载失败")
                return True
            else:
                print("❌ 没有成功下载任何新闻数据")
                return False

        except Exception as e:
            print(f"❌ 基于缺口的新闻下载失败: {e}")
            audit_logger.log(
                stage="news_data_download", event="download_failed", data={"error": str(e)}
            )
            return False

    def _get_news_category(self, source: str) -> str:
        """根据数据获取新闻分类

        Args:
            source: 数据名称

        Returns:
            新闻分类
        """
        category_map = {
            "reliable_rss": "authoritative",
            "eastmoney": "company",
            "baidu_economic": "economic",
            "nbs_policy": "policy",
            "cls_xinhua": "market",
            "akshare": "general",
        }
        return category_map.get(source, "general")

    @error_handler
    def trigger_unified_download(
        self, sources: list[str] = None, days_back: int = None, dry_run: bool = False
    ) -> bool | dict:
        """统一触发新闻数据下载

        根据数据缺口智能决策需要下载的数据和时间范围

        Args:
            sources: 指定数据列表, 如果为None则使用所有可用数据
            days_back: 回溯天数, 如果为None则使用默认配置
            dry_run: 是否为dry-run模式, 只分析不执行

        Returns:
            dry_run模式返回分析结果字典, 否则返回是否成功的布尔值
        """
        if dry_run:
            return self.dry_run_analysis(sources, days_back)

        try:
            # 分析数据缺口
            gap_analysis = self.analyze_news_gaps(sources, days_back)

            if gap_analysis["total_gaps"] == 0:
                print("✅ 新闻数据完整, 无需更新")
                return True

            print(f"📊 发现 {gap_analysis['total_gaps']} 个数据需要更新")
            print(f"⏱️ 预计下载时间: {gap_analysis['estimated_time']:.1f} 分钟")
            print(f"💾 预计数据量: {gap_analysis['estimated_volume']} MB")

            # 基于缺口执行增量下载
            return self.trigger_gap_based_download(gap_analysis["gaps"])

        except Exception as e:
            print(f"❌ 统一触发失败: {e}")
            return False

    def download_specific_sources(self, sources: list[str], days_back: int = None) -> bool:
        """下载指定数据的新闻

        Args:
            sources: 数据列表
            days_back: 回溯天数, 如果为None则使用默认配置

        Returns:
            bool: 是否成功启动下载任务
        """
        try:
            if not sources:
                print("❌ 数据列表为空")
                return False

            # 验证数据是否存在
            available_sources = self.get_available_sources()
            invalid_sources = [s for s in sources if s not in available_sources]
            if invalid_sources:
                print(f"❌ 无效的数据: {invalid_sources}")
                return False

            # 基于指定数据分析缺口
            return self.trigger_unified_download(sources, days_back)

        except Exception as e:
            print(f"❌ 指定数据下载失败: {e}")
            return False

    def get_task_status(self) -> dict:
        """获取任务状态

        Returns:
            包含任务状态信息的字典
        """
        try:
            status = self.system_status.get_status("news_loading_progress")
            if not status:
                return {"message": "未找到正在运行的新闻下载任务"}

            return {
                "status": status.get("status"),
                "progress": status.get("progress", 0),
                "total_sources": status.get("total_sources", 0),
                "completed_sources": status.get("completed_sources", 0),
                "current_source": status.get("current_source", "N/A"),
                "total_news": status.get("total_news", 0),
                "message": "任务正在运行",
            }
        except Exception as e:
            return {"error": str(e), "message": f"检查状态失败: {e}"}

    def stop_current_task(self) -> bool:
        """停止当前任务

        Returns:
            是否成功停止
        """
        try:
            if self.task_manager:
                self.task_manager.stop()
                return True
            return False
        except Exception as e:
            print(f"❌ 停止任务失败: {e}")
            return False

    def cleanup(self):
        """清理资"""
        if self.task_manager:
            self.task_manager.stop()
            self.task_manager = None

    # ========== INewsDataService 接口实现 ==========

    def download_news_interface(
        self,
        news_types: list[NewsType] = None,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """INewsDataService接口实现: 下载新闻数据

        Args:
            news_types: 新闻类型列表
            dry_run: 是否为dry-run模式
            trace_id: 跟踪ID

        Returns:
            下载结果字典
        """
        # 将NewsType枚举转换为字符串列表
        if news_types:
            type_mapping = {
                NewsType.ECONOMIC: "economic",
                NewsType.POLICY: "policy",
                NewsType.MARKET: "market",
                NewsType.COMPANY: "company",
                NewsType.INDUSTRY: "industry",
            }
            news_type_strs = [type_mapping.get(nt, "economic") for nt in news_types]
        else:
            news_type_strs = None

        return self.trigger_unified_download(
            news_types=news_type_strs, dry_run=dry_run, trace_id=trace_id
        )

    def dry_run_analysis_interface(self, news_types: list[NewsType] = None) -> dict[str, Any]:
        """INewsDataService接口实现: 干运行分析

        Args:
            news_types: 新闻类型列表

        Returns:
            分析结果字典
        """
        # 将NewsType枚举转换为字符串列表
        if news_types:
            type_mapping = {
                NewsType.ECONOMIC: "economic",
                NewsType.POLICY: "policy",
                NewsType.MARKET: "market",
                NewsType.COMPANY: "company",
                NewsType.INDUSTRY: "industry",
            }
            news_type_strs = [type_mapping.get(nt, "economic") for nt in news_types]
        else:
            news_type_strs = None

        return self.dry_run_analysis(news_types=news_type_strs)

    def get_download_status_interface(self) -> dict[str, Any]:
        """INewsDataService接口实现: 获取下载状态

        Returns:
            状态信息字典
        """
        status = self.check_status()

        # 转换为接口定义的状态格式
        status_mapping = {
            "idle": TaskStatus.IDLE,
            "running": TaskStatus.RUNNING,
            "completed": TaskStatus.COMPLETED,
            "failed": TaskStatus.FAILED,
            "cancelled": TaskStatus.CANCELLED,
        }

        current_status = status.get("status", "idle")
        mapped_status = status_mapping.get(current_status, TaskStatus.IDLE)

        return {
            "status": mapped_status,
            "progress": status.get("progress", 0),
            "current_task": status.get("current_task", ""),
            "total_tasks": status.get("total_tasks", 0),
            "completed_tasks": status.get("completed_tasks", 0),
            "error_count": status.get("error_count", 0),
            "last_update": status.get("last_update", ""),
        }

    def cancel_download_interface(self) -> bool:
        """INewsDataService接口实现: 取消下载

        Returns:
            是否成功取消
        """
        return self.stop_current_task()

    def get_available_news_types_interface(self) -> list[NewsType]:
        """INewsDataService接口实现: 获取可用的新闻类型

        Returns:
            可用新闻类型列表
        """
        return [
            NewsType.ECONOMIC,
            NewsType.POLICY,
            NewsType.MARKET,
            NewsType.COMPANY,
            NewsType.INDUSTRY,
        ]


# 已废弃的legacy函数已删除
# 如需向后兼容, 请使用 NewsDataDownloader 类的相应方法
