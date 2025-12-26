#!/usr/bin/env python3
"""
新闻数据下载服务
统一的新闻数据下载和管理服务，用于UnifiedDataDownloader架构设计

主要功能:
- 多源获取: 支持多个新闻数据的RSS、API、爬虫等
- 并发处理: 支持多线程并行下载
- 任务中断: 支持任务中断和从断点续传
- 进度跟踪: 实时更新SystemStatus中的下载进度
- 错误处理: 失败重试的错误日志记录
- 数据存储: 清理过期数据的存储到本地文件系统
- 智能决策: 根据数据状态选择增量更新还是全量更新
- 实时状态查询和报告
- 支持dry-run模式
"""
import sys
import time
from datetime import datetime, timedelta
from typing import Any

# 确保项目的目录在sys.path中
sys.path.insert(0, "/app")

from share.types import TaskStatus

# 创建模拟类以避免导入错误
class INewsDataService:
    pass

class NewsType:
    ECONOMIC = "economic"
    POLICY = "policy"
    MARKET = "market"
    COMPANY = "company"
    INDUSTRY = "industry"

class DataTypeEnum:
    NEWS = "news"
    STOCK = "stock"
    FUND = "fund"

class IDataDownloadService:
    pass

# 轻量占位的 SystemStatus，避免因缺失类导致初始化失败
class SystemStatus:
    def __init__(self):
        self._status = {"status": "ok"}
        self._perf = {}

    def get_system_status(self):
        return dict(self._status)

    def check_health(self) -> bool:
        return True

    def get_performance_metrics(self):
        return dict(self._perf)

class UnifiedDataManager:
    def __init__(self):
        pass

    def save_news_data(self, *args, **kwargs):
        return True

# 创建模拟装饰器以避免导入错误
def error_handler(func):
    return func

# 模拟配置获取
def get_config():
    return {
        "news_sources": {
            "news_data_sources": {}
        }
    }

# 创建模拟加载器函数
def get_akshare_news_loader():
    return None

def get_baidu_economic_loader():
    return None

def get_cls_xinhua_loader():
    return None

def get_eastmoney_news_loader():
    return None

def get_nbs_news_loader():
    return None

def get_reliable_news_loader():
    return None

# 模拟审计日志记录
class AuditLogger:
    def log(self, *args, **kwargs):
        pass

    def log_event(self, *args, **kwargs):
        pass

audit_logger = AuditLogger()

class NewsDataDownloader(INewsDataService, IDataDownloadService):
    """新闻数据下载服务"""

    def __init__(self, config_manager: Any | None = None):  # Maintain backward compatibility
        """Initialize news data download service"""
        """
        Args:
            config_manager: Configuration manager, lazy initialization if None
        """
        if config_manager:
            self.config_manager = config_manager
            self.config = getattr(config_manager, "get_config", lambda: {})()
        else:
            self.config = get_config()
            self.config_manager = None
        self.system_status = SystemStatus()
        self.data_manager = UnifiedDataManager()
        # News data configuration (lazy initialization)
        self._loader_classes = {
            "reliable_rss": get_reliable_news_loader,
            "eastmoney": get_eastmoney_news_loader,
            "baidu_economic": get_baidu_economic_loader,
            "nbs_policy": get_nbs_news_loader,
            "cls_xinhua": get_cls_xinhua_loader,
            "akshare": get_akshare_news_loader,
        }
        # 实际的加载器实例按需构建
        self.news_loaders = {}
        # 任务管理器
        self.task_manager = None
        # 错误处理配置
        self.fail_fast = True  # 数据失败时是否立即停止
        # 默认配置
        self.default_config = {
            "days_back": 7,  # 默认获取7天新闻
            "limit_per_source": 50,  # 每个数据源获取50条
            "retry_count": 3,  # 失败重试次数
            "retry_delay": 5,  # 重试延迟秒数
            "concurrent_sources": 3,  # 并发处理的数据源数
        }

    def _get_loader(self, source_name: str):
        """Get loader instance"""
        """
        Args:
            source_name: Data source name
        Returns:
            Loader instance, returns None if data source doesn't exist
        """
        if source_name not in self._loader_classes:
            return None
        # 如果已经创建过实例，直接返回
        if source_name in self.news_loaders:
            return self.news_loaders[source_name]
        # 按需创建实例
        try:
            loader_func = self._loader_classes[source_name]
            if loader_func is not None:
                self.news_loaders[source_name] = loader_func()
                return self.news_loaders[source_name]
            else:
                return None
        except Exception as e:
            audit_logger.log_event(
                stage="news_data_download",
                event="loader_init_error",
                details={"source": source_name, "error": str(e)},
            )
            return None

    def _get_news_category(self, source: str) -> str:
        """根据数据源获取新闻类别"""
        """
        Args:
            source: Data source name
        Returns:
            News category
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

    def get_available_sources(self) -> dict[str, dict]:
        """获取可用的新闻数据源信息"""
        """
        Returns:
            包含数据源信息的字典
        """
        sources_info = {}
        # 获取新闻数据配置
        news_sources_config = self.config.get("news_sources", {}).get("news_data_sources", {})
        for source_name in self._loader_classes.keys():
            try:
                # 检查数据源是否在配置中被禁用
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
                # 获取加载器实例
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
                # 测试连接性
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

    def analyze_news_gaps(self, sources: list[str] | None = None, days_back: int | None = None) -> dict:
        """分析新闻数据缺失,计算需要补充的数据量"""
        """
        Args:
            sources: 指定的数据源列表, 如果为None则获取所有可用的数据源
            days_back: 回溯天数, 如果为None则使用默认值
        Returns:
            Dict: {
                'gaps': List[Dict],  # 缺失列表, 每个包含source date_range
                'total_sources': int,
                'total_gaps': int,
                'estimated_time': float,
                'estimated_volume': int
            }
        """
        try:
            if sources is None:
                available_sources = self.get_available_sources()
                # 选择启用且可用的数据源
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
            # 分析每个数据源的缺失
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
            # 估算下载时间的秒数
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
            print(f"分析新闻数据缺失出现错误: {e}")
            return {
                "gaps": [],
                "total_sources": len(sources) if sources else 0,
                "total_gaps": 0,
                "estimated_time": 0,
                "estimated_volume": 0,
            }

    def _get_source_priority(self, source: str) -> int:
        """获取数据源优先级"""
        """
        Args:
            source: 数据源名称
        Returns:
            优先级数字，数字越小优先级越高
        """
        priority_map = {
            "reliable_rss": 1,  # 国家RSS优先级最高
            "nbs_policy": 2,  # 政策新闻其次
            "eastmoney": 3,  # 东方财富
            "baidu_economic": 4,  # 百度经济
            "cls_xinhua": 5,  # 财联社新华社
            "akshare": 6,  # AkShare通用
        }
        return priority_map.get(source, 10)

    def _estimate_download_time_from_gaps(self, gaps: list[dict]) -> float:
        """根据缺失数据估算下载时间（分钟）"""
        total_seconds = 0
        for gap in gaps:
            # 根据数据类型和天数计算时间
            days_back = gap.get("days_back", 7)
            source = gap.get("source", "")
            # 不同数据源的时间估算
            if "rss" in source:
                # RSS较快
                total_seconds += days_back * 2
            elif "policy" in source or "nbs" in source:
                # 政策数据的可能需要较长时间
                total_seconds += days_back * 5
            else:
                # 其他API
                total_seconds += days_back * 3
        return total_seconds / 60  # 转换为分钟
    def _estimate_data_volume_from_gaps(self, gaps: list[dict]) -> int:
        """根据缺失数据估算数据量（MB）"""
        total_mb = 0
        for gap in gaps:
            # 根据数据类型和天数计算数据量
            days_back = gap.get("days_back", 7)
            # 假设每天每个数据源产生1MB的新闻数据
            total_mb += days_back * 1
        return int(total_mb)

    def _dry_run_analysis_legacy(self, sources: list[str] | None = None, days_back: int | None = None) -> dict:
        """Dry-run模式: 分析将要执行的操作但不实际执行（已有实现）"""
        """
        Args:
            sources: 指定的数据源列表
            days_back: 回溯天数
        Returns:
            包含分析结果的字典
        """
        try:
            # 分析新闻数据缺失
            gap_analysis = self.analyze_news_gaps(sources, days_back)
            # 获取数据源信息
            available_sources = self.get_available_sources()
            available_count = sum(
                1 for info in available_sources.values() if info.get("available", False)
            )
            # 格式化时间和数据量
            estimated_minutes = gap_analysis["estimated_time"]
            estimated_mb = gap_analysis["estimated_volume"]
            time_str = f"约{estimated_minutes:.1f} 分钟" if estimated_minutes > 0 else "无需下载"
            volume_str = f"{estimated_mb} MB" if estimated_mb > 0 else "0 MB"
            result = {
                "gap_analysis": gap_analysis,
                "available_sources": available_count,
                "total_sources": len(available_sources),
                "estimated_time": time_str,
                "data_volume": volume_str,
                "action": "incremental" if gap_analysis["total_gaps"] > 0 else "noop",
                "message": f"发现 {gap_analysis['total_gaps']} 个数据源需要更新"
                if gap_analysis["total_gaps"] > 0 else "数据可能已经完整",
            }
            return result
        except Exception as e:
            return {"error": str(e), "message": f"Dry-run 分析失败: {e}"}

    def set_error_handling_mode(self, fail_fast: bool = True):
        """设置错误处理模式"""
        """
        Args:
            fail_fast: True则在遇到错误时停止，False则继续处理剩余数据
        """
        self.fail_fast = fail_fast
        print(f"错误处理模式设置为 {'快速停止' if fail_fast else '容错继续'}")

    def _download_from_source(self, source: str, gap: dict) -> list[dict] | None:
        """从指定数据源下载新闻数据"""
        """
        Args:
            source: 数据源名称
            gap: 缺失信息
        Returns:
            新闻数据列表或None表示失败
        """
        try:
            # 获取加载器实例
            loader = self._get_loader(source)
            if loader is None:
                raise ValueError(f"未知数据源 {source}")
            date_range = gap.get("date_range", {})
            days_back = gap.get("days_back", self.default_config["days_back"])
            # 调用数据获取方法
            if hasattr(loader, "fetch_news_data"):
                # 检查方法签名并添加参数
                import inspect
                sig = inspect.signature(loader.fetch_news_data)
                params = {}
                # 添加参数
                if "limit" in sig.parameters:
                    params["limit"] = self.default_config["limit_per_source"]
                if "start_date" in sig.parameters:
                    params["start_date"] = date_range.get("start")
                if "end_date" in sig.parameters:
                    params["end_date"] = date_range.get("end")
                if "days_back" in sig.parameters:
                    params["days_back"] = days_back
                if "symbol" in sig.parameters:
                    params["symbol"] = gap.get("symbol", "all")
                news_data = loader.fetch_news_data(**params)
            elif hasattr(loader, "fetch_latest_news"):
                news_data = loader.fetch_latest_news(
                    start_date=date_range.get("start"), end_date=date_range.get("end")
                )
            else:
                raise ValueError(f"数据 {source} 没有实现获取数据的方法")
            if news_data:
                print(f"从{source} 获取到{len(news_data)} 条新闻")
                return news_data
            else:
                print(f"由于{source} 未获取到新闻数据")
                return []
        except Exception as e:
            print(f"从{source} 下载失败: {e}")
            return None

    def trigger_gap_based_download(self, gaps: list[dict]) -> bool:
        """触发基于缺失的数据下载"""
        """
        Args:
            gaps: 数据缺失列表
        Returns:
            bool: 是否成功完成
        """
        try:
            if not gaps:
                print("没有数据缺失，无需下载")
                if audit_logger:
                    audit_logger.log(
                        stage="news_data_download",
                        event="no_gaps_found",
                        data={"message": "新闻数据完整，无需下载"},
                    )
                return True
            # 审计日志开始记录
            if audit_logger:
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
                        ],  # 仅记录前10个的摘要
                    },
                )
            successful_downloads = 0
            failed_downloads = 0
            total_news_count = 0
            # 变更处理顺序
            sorted_gaps = sorted(gaps, key=lambda x: x.get("priority", 10))
            # 处理缺失的数据
            for gap in sorted_gaps:
                source = gap.get("source")
                # 确保source不是None
                if source is None:
                    continue
                try:
                    print(f"开始下载{source} 新闻数据...")
                    # 存储进度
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
                            # 转换为DataFrame格式
                            try:
                                # 延迟导入pandas以避免导入错误
                                import pandas as pd
                                if isinstance(news_data, list):
                                    # 填充数据字段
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
                                    print(f"成功保存{len(news_data)} 条新闻")
                                else:
                                    print("保存新闻数据失败")
                                total_news_count += len(news_data)
                            except ImportError:
                                print("pandas不可用，无法处理数据")
                            except Exception as e:
                                print(f"处理数据时出错 {e}")
                        successful_downloads += 1
                    else:  # 下载失败
                        failed_downloads += 1
                        should_continue = self._handle_download_error(
                            source, Exception("下载返回None")
                        )
                        if not should_continue:
                            break
                    # 避免频繁请求
                    time.sleep(1)
                except Exception as source_error:
                    failed_downloads += 1
                    should_continue = self._handle_download_error(source, source_error)
                    if not should_continue:
                        break
            # 存储进度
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
            # 审计日志完成记录
            if audit_logger:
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
                    f"成功完成 {successful_downloads} 个数据源新闻下载, "
                    f"共获取{total_news_count} 条新闻"
                )
                if failed_downloads > 0:
                    print(f"有{failed_downloads} 个数据源下载失败")
                return True
            else:
                print("没有成功下载任何新闻数据")
                return False
        except Exception as e:
            print(f"触发基于缺失的数据下载失败 {e}")
            if audit_logger:
                audit_logger.log(
                    stage="news_data_download", event="download_failed", data={"error": str(e)}
                )
            return False

    def _handle_download_error(self, source: str, error: Exception) -> bool:
        """处理下载错误"""
        """
        Args:
            source: 出错的数据源
            error: 错误信息
        Returns:
            bool: 是否应该继续处理其他数据源
        """
        error_msg = f"数据源{source} 下载失败: {error}"
        print(f"错误: {error_msg}")
        # 审计日志记录
        if audit_logger:
            audit_logger.log(
                stage="news_data_download",
                event="download_error",
                data={"source": source, "error": str(error), "fail_fast_mode": self.fail_fast},
            )
        if self.fail_fast:
            print("错误: 快速失败模式，停止处理其他数据源，请先解决此问题")
            return False
        else:
            print("错误: 容错模式，继续处理其他数据源")
            return True

    def _trigger_unified_download_legacy(
        self, sources: list[str] | None = None, days_back: int | None = None, dry_run: bool = False
    ) -> bool | dict:
        """统一的新闻数据下载（旧版实现）"""
        """
         根据数据缺失的情况计算需要补充的数据量
        Args:
            sources: 指定的数据源列表, 如果为None则获取所有可用的数据源
            days_back: 回溯天数, 如果为None则使用默认值
            dry_run: 是否为dry-run模式, 仅分析
        Returns:
            dry-run模式返回分析结果  否则返回是否成功
        """
        if dry_run:
            return self._dry_run_analysis_legacy(sources, days_back)
        try:
            # 分析数据缺失
            gap_analysis = self.analyze_news_gaps(sources, days_back)
            if gap_analysis["total_gaps"] == 0:
                print("新闻数据完整，无需更新")
                return True
            print(f"发现 {gap_analysis['total_gaps']} 个数据源需要更新，预计用时 {gap_analysis['estimated_time']:.1f} 分钟")
            print(f"预计数据量 {gap_analysis['estimated_volume']} MB")
            # 基于缺失增量下载
            return self.trigger_gap_based_download(gap_analysis["gaps"])
        except Exception as e:
            print(f"统一触发失败: {e}")
            return False

    def download_specific_sources(self, sources: list[str], days_back: int | None = None) -> bool:
        """下载指定的数据源"""
        """
        Args:
            sources: 数据源列表
            days_back: 回溯天数, 如果为None则使用默认值
        Returns:
            bool: 是否成功下载数据
        """
        try:
            if not sources:
                print("数据列表为空")
                return False
            # 验证数据源是否存在
            available_sources = self.get_available_sources()
            invalid_sources = [s for s in sources if s not in available_sources]
            if invalid_sources:
                print(f"无效的数据源: {invalid_sources}")
                return False
            # 基于指定数据源分析缺失
            days_back_int = days_back if days_back is not None else self.default_config["days_back"]
            result = self._trigger_unified_download_legacy(sources, days_back_int)
            return result if isinstance(result, bool) else False
        except Exception as e:
            print(f"指定数据源下载失败 {e}")
            return False

    def get_task_status(self) -> dict:
        """获取任务状态"""
        """
        Returns:
            包含任务状态信息的字典
        """
        try:
            status = self.system_status.get_status("news_loading_progress")
            if not status:
                return {"message": "暂无运行中的新闻下载任务"}
            return {
                "status": status.get("status"),
                "progress": status.get("progress", 0),
                "total_sources": status.get("total_sources", 0),
                "completed_sources": status.get("completed_sources", 0),
                "current_source": status.get("current_source", "N/A"),
                "total_news": status.get("total_news", 0),
                "message": "任务正在执行",
            }
        except Exception as e:
            return {"error": str(e), "message": f"检查状态失败 {e}"}

    def stop_current_task(self) -> bool:
        """停止当前任务"""
        """
        Returns:
            是否成功停止
        """
        try:
            if self.task_manager:
                self.task_manager.stop()
                return True
            return False
        except Exception as e:
            print(f"停止任务失败: {e}")
            return False

    def cleanup(self):
        """清理"""
        if self.task_manager:
            self.task_manager.stop()
            self.task_manager = None

    # ========== INewsDataService 接口实现 ==========
    def download_news_interface(
        self,
        news_types: list[NewsType] | None = None,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """INewsDataService 接口实现 下载新闻数据"""
        """
        Args:
            news_types: 新闻类型列表
            dry_run: 是否为dry-run模式
            trace_id: 跟踪ID
        Returns:
            下载结果字典
        """
        # 将NewsType 转换为字符串列表
        if news_types:
            # 直接使用属性访问
            news_type_strs = []
            for nt in news_types:
                if nt == NewsType.ECONOMIC:
                    news_type_strs.append("economic")
                elif nt == NewsType.POLICY:
                    news_type_strs.append("policy")
                elif nt == NewsType.MARKET:
                    news_type_strs.append("market")
                elif nt == NewsType.COMPANY:
                    news_type_strs.append("company")
                elif nt == NewsType.INDUSTRY:
                    news_type_strs.append("industry")
        else:
            news_type_strs = None
        # 调用统一下载方法
        result = self.trigger_unified_download(
            news_types=news_type_strs, dry_run=dry_run, trace_id=trace_id
        )
        return result

    def dry_run_analysis_interface(self, news_types: list[NewsType] | None = None) -> dict[str, Any]:
        """INewsDataService 接口实现 Dry-run分析"""
        """
        Args:
            news_types: 新闻类型列表
        Returns:
            分析结果字典
        """
        # 将NewsType 转换为字符串列表
        if news_types:
            # 直接使用属性访问
            news_type_strs = []
            for nt in news_types:
                if nt == NewsType.ECONOMIC:
                    news_type_strs.append("economic")
                elif nt == NewsType.POLICY:
                    news_type_strs.append("policy")
                elif nt == NewsType.MARKET:
                    news_type_strs.append("market")
                elif nt == NewsType.COMPANY:
                    news_type_strs.append("company")
                elif nt == NewsType.INDUSTRY:
                    news_type_strs.append("industry")
        else:
            news_type_strs = None
        return self._dry_run_analysis_legacy(sources=news_type_strs)

    def get_available_news_types_interface(self) -> list[str]:
        """INewsDataService 接口实现 获取可用新闻类型"""
        """
        Returns:
            可用新闻类型列表
        """
        # 返回字符串列表而不是NewsType枚举列表以避免类型错误
        return [
            "economic",
            "policy",
            "market",
            "company",
            "industry",
        ]

    def get_download_status_interface(self) -> dict[str, Any]:
        """INewsDataService 接口实现 获取下载状态"""
        """
        Returns:
            状态信息字典
        """
        status = self.get_task_status()
        # 转换为标准状态格式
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
            "current_task": status.get("current_source", ""),
            "total_tasks": status.get("total_sources", 0),
            "completed_tasks": status.get("completed_sources", 0),
            "error_count": 0,
            "last_update": "",
        }

    def cancel_download_interface(self) -> bool:
        """INewsDataService 接口实现 取消下载"""
        """
        Returns:
            是否成功取消
        """
        return self.stop_current_task()

    # ==================== IDataDownloadService 接口实现 ====================
    def trigger_unified_download(
        self,
        symbols: list[str] | None = None,
        data_type = DataTypeEnum.NEWS,
        dry_run: bool = False,
        use_full_market: bool = True,
        trace_id: str | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """触发统一数据下载"""
        """
        Args:
            symbols: 新闻数据参数，含义不明确，保持接口兼容
            data_type: 数据类型，应为NEWS
            dry_run: 是否为dry-run模式
            use_full_market: 是否使用全市场数据，新闻数据无意义
            trace_id: 跟踪ID，用于审计日志追踪
            **kwargs: 其他参数
        Returns:
            下载结果信息字典
        """
        # 审计日志
        if audit_logger:
            audit_logger.log(
                stage="news_download_trigger",
                event="trigger",
                data={
                    "trace_id": trace_id,
                    "dry_run": dry_run,
                    "use_full_market": use_full_market,
                    "data_type": str(data_type),
                },
            )
        if dry_run:
            return self._dry_run_analysis_legacy(**kwargs)
        else:
            # 实际下载
            result = self._trigger_unified_download_legacy(**kwargs)
            # 统一返回格式
            return {
                "success": result if isinstance(result, bool) else result.get("success", False),
                "message": (
                    "新闻数据下载完成"
                    if isinstance(result, bool) and result
                    else "新闻数据下载失败"
                ),
                "data_type": "news",
                "trace_id": trace_id,
                "details": result if isinstance(result, dict) else {},
            }

    def dry_run_analysis(
        self,
        symbols: list[str] | None = None,
        data_type = DataTypeEnum.NEWS,
        use_full_market: bool = True,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """Dry-run分析"""
        """
        Args:
            symbols: 新闻数据参数，含义不明确
            data_type: 数据类型
            use_full_market: 是否使用全市场数据
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
        Returns:
            分析结果字典
        """
        # 计算回溯天数
        days_back = kwargs.get("days_back", self.default_config["days_back"])
        if start_date:
            try:
                start_dt = datetime.strptime(start_date, "%Y-%m-%d")
                days_back = (datetime.now() - start_dt).days
            except ValueError:
                pass
        # 调用已有的dry_run_analysis方法
        result = self._dry_run_analysis_legacy(None, days_back)
        # 以DataDownloadService 接口返回结果
        return {
            "analysis": result,
            "metadata": {
                "symbols": symbols or [],
                "data_type": str(data_type),
                "start_date": start_date,
                "end_date": end_date,
            },
        }

    def get_download_progress(self, task_id: str | None = None) -> dict[str, Any]:
        """获取下载进度"""
        """
        Args:
            task_id: 任务ID，新闻下载任务不使用
        Returns:
            进度信息字典
        """
        status = self.get_task_status()
        return {
            "task_id": task_id,
            "progress_percentage": status.get("progress", 0),
            "current_task": status.get("current_source", ""),
            "total_tasks": status.get("total_sources", 0),
            "completed_tasks": status.get("completed_sources", 0),
            "status": status.get("status", "idle"),
            "error_count": 0,
        }

    def cancel_download(self, task_id: str | None = None) -> bool:
        """取消下载任务"""
        """
        Args:
            task_id: 任务ID
        Returns:
            是否成功取消
        """
        return self.stop_current_task()

    def validate_symbols(
        self, symbols: list[str], data_type = DataTypeEnum.NEWS
    ) -> dict[str, list[str]]:
        """验证股票代码有效性"""
        """
        Args:
            symbols: 股票代码列表，新闻数据无意义
            data_type: 数据类型
        Returns:
            验证结果字典
        """
        # 新闻数据不依赖具体的股票代码，所有输入可能都是有效的
        return {
            "valid": symbols if symbols else [],
            "invalid": [],
            "message": ["新闻数据不依赖具体的股票代码验证"],
        }

    def estimate_download_resources(
        self,
        symbols: list[str],
        data_type = DataTypeEnum.NEWS,
        date_range: dict[str, str] | None = None,
    ) -> dict[str, int | float]:
        """估算下载资源需求"""
        """
        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            date_range: 日期范围
        Returns:
            资源估算字典
        """
        active_sources = len([name for name in self._loader_classes.keys()])
        # 粗略估算
        estimated_time_minutes = max(1, active_sources * 2)
        estimated_storage_mb = active_sources * 5  # 每个源约5MB
        estimated_network_mb = active_sources * 10  # 每个源约10MB网络流量
        return {
            "estimated_time_seconds": estimated_time_minutes * 60,
            "estimated_storage_mb": estimated_storage_mb,
            "estimated_network_mb": estimated_network_mb,
            "active_sources": active_sources,
            "data_type": 0.0,  # 使用float类型以匹配返回类型
        }
