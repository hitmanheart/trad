#!/usr/bin/env python3
"""统一时间窗口配置管理器

设计目标：
1. 集中管理所有时间窗口相关配置，消除硬编码
2. 提供统一的时间窗口计算接口
3. 支持不同数据类型的时间窗口配置
4. 提供配置验证和默认值
5. 支持环境变量覆盖和动态配置
6. 完整的审计日志记录
"""

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

from zinfra.base.audit import audit_logger, generate_trace_id

logger = logging.getLogger(__name__)


class TimeWindowType(Enum):
    """时间窗口类型枚举"""

    DATA_DOWNLOAD = "data_download"  # 数据下载窗口
    GAP_ANALYSIS = "gap_analysis"  # 缺口分析窗口
    INTEGRITY_CHECK = "integrity_check"  # 完整性检查窗口
    BACKTEST = "backtest"  # 回测窗口
    STRATEGY = "strategy"  # 策略窗口


class DataTypeCategory(Enum):
    """数据类型分类"""

    STOCK = "stock"  # 股票数据
    FUND_DATA = "fund_data"  # 资金数据（标准键名）
    INDEX = "index"  # 指数数据
    NEWS = "news"  # 新闻数据
    TECHNICAL = "technical"  # 技术指标数据


@dataclass
class TimeWindowSpec:
    """时间窗口规格定义"""

    years: int = 3  # 年数
    days: int | None = None  # 天数（优先级高于年数）
    description: str = ""  # 描述
    min_days: int = 1  # 最小天数
    max_days: int = 3650  # 最大天数（10年）

    def __post_init__(self):
        """后处理验证"""
        if self.days is None:
            self.days = self.years * 365

        # 验证范围
        if not (self.min_days <= self.days <= self.max_days):
            raise ValueError(
                f"时间窗口天数 {self.days} 超出范围 [{self.min_days}, {self.max_days}]",
            )

    def to_timedelta(self) -> timedelta:
        """转换为timedelta对象"""
        days = self.days if self.days is not None else self.years * 365
        return timedelta(days=int(days))

    def calculate_start_date(self, end_date: datetime | date | str | None = None) -> str:
        """计算开始日期

        Args:
            end_date: 结束日期，支持datetime、date、字符串或None（默认当前日期）

        Returns:
            开始日期字符串（YYYY-MM-DD格式）

        """
        if end_date is None:
            end_dt = datetime.now()
        elif isinstance(end_date, str):
            end_dt = datetime.strptime(end_date, "%Y-%m-%d")
        elif isinstance(end_date, datetime):
            end_dt = end_date
        elif isinstance(end_date, date):
            end_dt = datetime.combine(end_date, datetime.min.time())
        else:
            end_dt = datetime.now()

        start_dt = end_dt - self.to_timedelta()
        return start_dt.strftime("%Y-%m-%d")


@dataclass
class TimeWindowConfig:
    """时间窗口配置类"""

    # 默认配置
    default_window: TimeWindowSpec = field(
        default_factory=lambda: TimeWindowSpec(years=3, description="默认3年时间窗口"),
    )

    # 按窗口类型配置
    window_by_type: dict[TimeWindowType, TimeWindowSpec] = field(default_factory=dict)

    # 按数据类型配置
    window_by_data_type: dict[DataTypeCategory, TimeWindowSpec] = field(default_factory=dict)

    # 组合配置：窗口类型 + 数据类型
    window_by_combination: dict[
        tuple[TimeWindowType, DataTypeCategory],
        TimeWindowSpec,
    ] = field(default_factory=dict)

    def __post_init__(self):
        """初始化默认配置"""
        self._init_default_configs()

    def _init_default_configs(self):
        """初始化默认配置"""
        # 按窗口类型的默认配置
        if not self.window_by_type:
            self.window_by_type = {
                TimeWindowType.DATA_DOWNLOAD: TimeWindowSpec(
                    years=3,
                    description="数据下载默认3年窗口",
                ),
                TimeWindowType.GAP_ANALYSIS: TimeWindowSpec(
                    years=3,
                    description="缺口分析默认3年窗口",
                ),
                TimeWindowType.INTEGRITY_CHECK: TimeWindowSpec(
                    years=3,
                    description="完整性检查默认3年窗口",
                ),
                TimeWindowType.BACKTEST: TimeWindowSpec(
                    years=3,
                    description="回测默认3年窗口",
                ),
                TimeWindowType.STRATEGY: TimeWindowSpec(
                    days=252,
                    description="策略默认1年窗口（252个交易日）",
                ),
            }

        # 按数据类型的默认配置
        if not self.window_by_data_type:
            self.window_by_data_type = {
                DataTypeCategory.STOCK: TimeWindowSpec(
                    years=3,
                    description="股票数据默认3年窗口",
                ),
                DataTypeCategory.FUND_DATA: TimeWindowSpec(
                    years=3,
                    description="资金数据默认3年窗口",
                ),
                DataTypeCategory.INDEX: TimeWindowSpec(years=3, description="指数数据默认3年窗口"),
                DataTypeCategory.NEWS: TimeWindowSpec(years=3, description="新闻数据默认3年窗口"),
                DataTypeCategory.TECHNICAL: TimeWindowSpec(
                    days=252,
                    description="技术指标默认1年窗口",
                ),
            }

    def get_window_spec(
        self,
        window_type: TimeWindowType | None = None,
        data_type: DataTypeCategory | None = None,
    ) -> TimeWindowSpec:
        """获取时间窗口规格

        优先级：组合配置 > 窗口类型配置 > 数据类型配置 > 默认配置

        Args:
            window_type: 窗口类型
            data_type: 数据类型

        Returns:
            时间窗口规格

        """
        # 1. 优先查找组合配置
        if window_type and data_type:
            combination_key = (window_type, data_type)
            if combination_key in self.window_by_combination:
                return self.window_by_combination[combination_key]

        # 2. 查找窗口类型配置
        if window_type and window_type in self.window_by_type:
            return self.window_by_type[window_type]

        # 3. 查找数据类型配置
        if data_type and data_type in self.window_by_data_type:
            return self.window_by_data_type[data_type]

        # 4. 返回默认配置
        return self.default_window

    def calculate_date_range(
        self,
        window_type: TimeWindowType | None = None,
        data_type: DataTypeCategory | None = None,
        end_date: datetime | date | str | None = None,
    ) -> tuple[str, str]:
        """计算日期范围

        Args:
            window_type: 窗口类型
            data_type: 数据类型
            end_date: 结束日期

        Returns:
            (开始日期, 结束日期) 元组，格式为 YYYY-MM-DD

        """
        spec = self.get_window_spec(window_type, data_type)

        if end_date is None:
            end_date_str = datetime.now().strftime("%Y-%m-%d")
        elif isinstance(end_date, (datetime, date)):
            end_date_str = end_date.strftime("%Y-%m-%d")
        else:
            end_date_str = str(end_date)

        start_date_str = spec.calculate_start_date(end_date)

        return start_date_str, end_date_str


class TimeWindowConfigManager:
    """时间窗口配置管理器

    单例模式，提供全局统一的时间窗口配置访问
    """

    _instance: "TimeWindowConfigManager | None" = None
    _initialized: bool = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not self._initialized:
            self.logger = logging.getLogger(__name__)
            self._config_cache: dict[str, TimeWindowConfig] = {}
            self._global_settings: dict[str, Any] = {}
            self.config_file = self._get_config_file_path()
            self._config: TimeWindowConfig | None = TimeWindowConfig()
            self._load_config()
            TimeWindowConfigManager._initialized = True

    def _get_config_file_path(self) -> Path:
        """获取配置文件路径"""
        # 优先使用环境变量指定的配置文件
        config_path = os.getenv("TIME_WINDOW_CONFIG_PATH")
        if config_path:
            return Path(config_path)

        # 默认配置文件路径
        return Path("config/time_window_config.json")

    def _load_config(self):
        """加载配置文件"""
        try:
            if self.config_file.exists():
                self._load_from_file()
                logger.info(f"时间窗口配置已从 {self.config_file} 加载")
            else:
                logger.info("配置文件不存在，使用默认配置")
                self._config = TimeWindowConfig()
                self._load_enhanced_defaults()
                self._save_default_config()
        except Exception as e:
            logger.error(f"加载时间窗口配置失败: {e}，使用默认配置")
            self._config = TimeWindowConfig()
            self._load_enhanced_defaults()

    def _load_from_file(self):
        """从JSON文件加载配置"""
        with open(self.config_file, encoding="utf-8") as f:
            config_data = json.load(f)

        # 加载全局设置
        self._global_settings = config_data.get("global_settings", {})

        # 解析并加载配置
        self._config = self._parse_config(config_data)

        # 加载增强的默认配置
        self._load_enhanced_defaults()

    def _load_enhanced_defaults(self):
        """加载增强的默认配置"""
        # 增强的默认配置定义，用于系统初始化
        self._enhanced_defaults = {
            "data_download": TimeWindowSpec(years=3, description="数据下载增强配置"),
            "system_check": TimeWindowSpec(years=3, description="系统状态检查配置"),
            "ui_default": TimeWindowSpec(years=3, description="UI界面默认配置"),
        }

        # 默认全局设置
        if not self._global_settings:
            self._global_settings = {
                "default_timezone": "Asia/Shanghai",
                "business_days_only": False,
                "cache_ttl_seconds": 3600,
                "audit_enabled": True,
            }

    def _parse_config(self, config_data: dict[str, Any]) -> TimeWindowConfig:
        """解析配置数据"""
        # 这里可以添加更复杂的配置解析逻辑
        # 目前使用默认配置
        return TimeWindowConfig()

    def _save_default_config(self):
        """保存默认配置到文件"""
        try:
            self.config_file.parent.mkdir(parents=True, exist_ok=True)

            # 构建配置数据
            config_data = {
                "description": "统一时间窗口配置文件",
                "version": "1.0.0",
                "default_window": {"years": 3, "description": "默认3年时间窗口"},
                "window_types": {
                    "data_download": {"years": 3, "description": "数据下载默认3年窗口"},
                    "gap_analysis": {"years": 3, "description": "缺口分析默认3年窗口"},
                    "integrity_check": {"years": 3, "description": "完整性检查默认3年窗口"},
                    "backtest": {"years": 3, "description": "回测默认3年窗口"},
                    "strategy": {"days": 252, "description": "策略默认1年窗口"},
                },
                "data_types": {
                    "stock": {"years": 3, "description": "股票数据默认3年窗口"},
                    "fund": {"years": 3, "description": "资金数据默认3年窗口"},
                    "index": {"years": 3, "description": "指数数据默认3年窗口"},
                    "news": {"years": 3, "description": "新闻数据默认3年窗口"},
                    "technical": {"days": 252, "description": "技术指标默认1年窗口"},
                },
            }

            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)

            logger.info(f"默认时间窗口配置已保存到 {self.config_file}")
        except Exception as e:
            logger.error(f"保存默认配置失败: {e}")

    def get_config(self) -> TimeWindowConfig:
        """获取配置对象"""
        cfg = self._config
        if cfg is None:
            cfg = TimeWindowConfig()
            self._config = cfg
        return cfg

    def get_config_by_name(self, config_name: str) -> TimeWindowConfig | None:
        """获取指定的时间窗口配置"""
        return self._config_cache.get(config_name)

    def get_all_configs(self) -> dict[str, TimeWindowConfig]:
        """获取所有时间窗口配置"""
        return self._config_cache.copy()

    def get_global_setting(self, key: str, default=None):
        """获取全局设置"""
        return self._global_settings.get(key, default)

    def add_config(self, name: str, config: TimeWindowConfig):
        """添加新的时间窗口配置"""
        self._config_cache[name] = config
        self.logger.info(f"添加时间窗口配置: {name}")
        self._audit_config_change("ADD", name, None, config)

    def update_config(self, name: str, config: TimeWindowConfig):
        """更新时间窗口配置"""
        if name in self._config_cache:
            old_config = self._config_cache[name]
            self._config_cache[name] = config
            self.logger.info(f"更新时间窗口配置: {name}")
            self._audit_config_change("UPDATE", name, old_config, config)
        else:
            raise KeyError(f"配置项不存在: {name}")

    def get_window_spec(
        self,
        window_type: TimeWindowType | None = None,
        data_type: DataTypeCategory | None = None,
    ) -> TimeWindowSpec:
        """获取时间窗口规格"""
        return self.get_config().get_window_spec(window_type, data_type)

    def calculate_date_range(
        self,
        window_type: TimeWindowType | None = None,
        data_type: DataTypeCategory | None = None,
        end_date: datetime | date | str | None = None,
        trace_id: str | None = None,
    ) -> tuple[str, str]:
        """计算日期范围（带审计）

        Args:
            window_type: 窗口类型
            data_type: 数据类型
            end_date: 结束日期
            trace_id: 追踪ID

        Returns:
            (开始日期, 结束日期) 元组

        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 确定配置来源
        config_source = self._determine_config_source(window_type, data_type)
        window_spec = self.get_window_spec(window_type, data_type)

        start_date, end_date_str = self.get_config().calculate_date_range(
            window_type,
            data_type,
            end_date,
        )

        # 记录增强的审计日志
        try:
            audit_data: dict[str, Any] = {
                "window_type": (
                    window_type.value
                    if window_type and hasattr(window_type, "value")
                    else str(window_type)
                    if window_type
                    else None
                ),
                "data_type": (
                    data_type.value
                    if data_type and hasattr(data_type, "value")
                    else str(data_type)
                    if data_type
                    else None
                ),
                "input_end_date": str(end_date) if end_date else None,
                "calculated_start_date": start_date,
                "calculated_end_date": end_date_str,
                "window_days": window_spec.days,
                "config_source": config_source,
                "config_details": {
                    "years": window_spec.years,
                    "days": window_spec.days,
                    "description": window_spec.description,
                },
                "calculation_context": {
                    "user_context": os.getenv("USER", "system"),
                    "timestamp": datetime.now().isoformat(),
                    "config_file": str(self.config_file),
                },
            }

            audit_logger.log(
                stage="time_window_calculation",
                event="calculate_date_range",
                data=audit_data,
                trace_id=trace_id,
            )

            self.logger.debug(
                f"时间窗口计算完成: {window_type.value if window_type else 'default'} "
                f"[{start_date} - {end_date_str}] [trace_id: {trace_id}]",
            )

        except Exception as e:
            self.logger.warning(f"记录时间窗口计算审计日志失败: {e}")

        return start_date, end_date_str

    def _determine_config_source(
        self,
        window_type: TimeWindowType | None = None,
        data_type: DataTypeCategory | None = None,
    ) -> str:
        """确定配置来源"""
        cfg = self.get_config()
        # 检查组合配置
        if window_type and data_type:
            combination_key = (window_type, data_type)
            if combination_key in cfg.window_by_combination:
                return f"combination_{window_type.value}_{data_type.value}"

        # 检查窗口类型配置
        if window_type and window_type in cfg.window_by_type:
            return f"window_type_{window_type.value}"

        # 检查数据类型配置
        if data_type and data_type in cfg.window_by_data_type:
            return f"data_type_{data_type.value}"

        # 默认配置
        return "default_config"

    def _get_current_config_name(self) -> str:
        """获取当前配置名称"""
        return "time_window_config"

    def audit_data_state_decision(
        self,
        data_state: str,
        decision_result: str,
        decision_factors: dict[str, Any],
        trace_id: str | None = None,
    ) -> None:
        """记录数据状态判定的审计日志

        Args:
            data_state: 数据状态
            decision_result: 判定结果 (PASS/WARN/BLOCK)
            decision_factors: 判定因素
            trace_id: 追踪ID

        """
        if not self._global_settings.get("audit_enabled", True):
            return

        try:
            if trace_id is None:
                trace_id = generate_trace_id()

            audit_data = {
                "data_state": data_state,
                "decision_result": decision_result,
                "decision_factors": decision_factors,
                "timestamp": datetime.now().isoformat(),
                "user_context": os.getenv("USER", "system"),
                "config_context": {
                    "current_config": self._get_current_config_name(),
                    "config_file": str(self.config_file),
                },
            }

            # 添加风险评估信息
            if decision_result == "BLOCK":
                audit_data["risk_level"] = "HIGH"
            elif decision_result == "WARN":
                audit_data["risk_level"] = "MEDIUM"
            else:
                audit_data["risk_level"] = "LOW"

            audit_logger.log(
                stage="data_state_decision",
                event=f"decision_{decision_result.lower()}",
                data=audit_data,
                trace_id=trace_id,
            )

            self.logger.info(
                f"数据状态判定审计记录完成: {data_state} -> {decision_result} "
                f"[trace_id: {trace_id}]",
            )

        except Exception as e:
            self.logger.warning(f"记录数据状态判定审计日志失败: {e}")

    def audit_config_usage(
        self,
        usage_context: str,
        config_details: dict[str, Any],
        performance_metrics: dict[str, Any] | None = None,
        trace_id: str | None = None,
    ) -> None:
        """记录配置使用情况的审计日志

        Args:
            usage_context: 使用上下文
            config_details: 配置详情
            performance_metrics: 性能指标（可选）
            trace_id: 追踪ID

        """
        if not self._global_settings.get("audit_enabled", True):
            return

        try:
            if trace_id is None:
                trace_id = generate_trace_id()

            audit_data = {
                "usage_context": usage_context,
                "config_details": config_details,
                "timestamp": datetime.now().isoformat(),
                "user_context": os.getenv("USER", "system"),
            }

            if performance_metrics:
                audit_data["performance_metrics"] = performance_metrics

            audit_logger.log(
                stage="config_usage",
                event="config_accessed",
                data=audit_data,
                trace_id=trace_id,
            )

            self.logger.debug(f"配置使用审计记录完成: {usage_context} [trace_id: {trace_id}]")

        except Exception as e:
            self.logger.warning(f"记录配置使用审计日志失败: {e}")

    def reload_config(self):
        """重新加载配置"""
        self._load_config()
        logger.info("时间窗口配置已重新加载")

    def save_config(self):
        """保存当前配置到文件"""
        try:
            config_data = {"time_windows": {}, "global_settings": self._global_settings}

            # 确保配置目录存在
            self.config_file.parent.mkdir(parents=True, exist_ok=True)

            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)

            self.logger.info(f"配置已保存到: {self.config_file}")
        except Exception as e:
            self.logger.error(f"保存配置失败: {e}")
            raise

    def _audit_config_change(
        self,
        action: str,
        config_name: str,
        old_config: TimeWindowConfig | None,
        new_config: TimeWindowConfig | None,
        trace_id: str | None = None,
    ):
        """记录配置变更的审计日志

        Args:
            action: 操作类型 (ADD/UPDATE/DELETE)
            config_name: 配置名称
            old_config: 旧配置
            new_config: 新配置
            trace_id: 追踪ID

        """
        if not self._global_settings.get("audit_enabled", True):
            return

        try:
            if trace_id is None:
                trace_id = generate_trace_id()

            audit_data: dict[str, Any] = {
                "action": action,
                "config_name": config_name,
                "timestamp": datetime.now().isoformat(),
                "user_context": os.getenv("USER", "system"),
                "config_file_path": str(self.config_file),
            }

            # 记录配置变更详情
            if action == "ADD" and new_config:
                audit_data["new_config_summary"] = self._summarize_config(new_config)
            elif action == "UPDATE" and old_config and new_config:
                audit_data["old_config_summary"] = self._summarize_config(old_config)
                audit_data["new_config_summary"] = self._summarize_config(new_config)
                audit_data["changes"] = self._detect_config_changes(old_config, new_config)
            elif action == "DELETE" and old_config:
                audit_data["deleted_config_summary"] = self._summarize_config(old_config)

            audit_logger.log(
                stage="time_window_config_change",
                event=f"config_{action.lower()}",
                data=audit_data,
                trace_id=trace_id,
            )

            self.logger.info(f"配置变更审计记录完成: {action} {config_name} [trace_id: {trace_id}]")

        except Exception as e:
            self.logger.warning(f"记录审计日志失败: {e}")

    def _summarize_config(self, config: TimeWindowConfig) -> dict[str, Any]:
        """生成配置摘要"""
        return {
            "default_window_days": config.default_window.days
            or (config.default_window.years * 365),
            "window_types_count": len(config.window_by_type),
            "data_types_count": len(config.window_by_data_type),
            "combinations_count": len(config.window_by_combination),
        }

    def _detect_config_changes(
        self,
        old_config: TimeWindowConfig,
        new_config: TimeWindowConfig,
    ) -> list[str]:
        """检测配置变更"""
        changes = []

        # 检查默认窗口变更
        if old_config.default_window.days != new_config.default_window.days:
            changes.append(
                f"default_window_days: {old_config.default_window.days} -> "
                f"{new_config.default_window.days}",
            )

        # 检查窗口类型变更
        old_types = set(old_config.window_by_type.keys())
        new_types = set(new_config.window_by_type.keys())

        added_types = new_types - old_types
        removed_types = old_types - new_types

        if added_types:
            changes.append(f"added_window_types: {[t.value for t in added_types]}")
        if removed_types:
            changes.append(f"removed_window_types: {[t.value for t in removed_types]}")

        return changes


# 全局单例实例
_time_window_config_manager = TimeWindowConfigManager()


def get_time_window_config_manager() -> TimeWindowConfigManager:
    """获取时间窗口配置管理器实例"""
    return _time_window_config_manager


def get_time_window_spec(
    window_type: TimeWindowType | None = None,
    data_type: DataTypeCategory | None = None,
) -> TimeWindowSpec:
    """便捷函数：获取时间窗口规格"""
    return _time_window_config_manager.get_window_spec(window_type, data_type)


def calculate_date_range(
    window_type: TimeWindowType | None = None,
    data_type: DataTypeCategory | None = None,
    end_date: datetime | date | str | None = None,
    trace_id: str | None = None,
) -> tuple[str, str]:
    """便捷函数：计算日期范围"""
    # trace_id参数用于审计日志，但当前实现中暂不使用
    return _time_window_config_manager.calculate_date_range(window_type, data_type, end_date)


def get_config_by_name(config_name: str) -> TimeWindowConfig | None:
    """获取指定名称的配置"""
    return _time_window_config_manager.get_config_by_name(config_name)


def get_all_configs() -> dict[str, TimeWindowConfig]:
    """获取所有配置"""
    return _time_window_config_manager.get_all_configs()


def get_global_setting(key: str, default=None):
    """获取全局设置"""
    return _time_window_config_manager.get_global_setting(key, default)


def reload_config():
    """重新加载配置"""
    _time_window_config_manager.reload_config()


def save_config():
    """保存配置"""
    _time_window_config_manager.save_config()


def get_lookback_years(config_name: str) -> int:
    """获取指定配置的回看年数

    Args:
        config_name: 配置名称

    Returns:
        回看年数，默认为3年

    """
    try:
        config = _time_window_config_manager.get_config_by_name(config_name)
        if config and hasattr(config, "lookback_years"):
            return config.lookback_years

        # 如果没有找到配置或配置中没有lookback_years，使用默认值
        default_years = _time_window_config_manager.get_global_setting("default_lookback_years", 3)
        return default_years
    except Exception as e:
        # 异常情况下返回默认值
        logging.getLogger(__name__).warning(f"获取回看年数失败，使用默认值: {e}")
        return 3


# 向后兼容的便捷函数
def get_default_date_range(end_date: datetime | date | str | None = None) -> tuple[str, str]:
    """获取默认日期范围（3年窗口）

    向后兼容函数，替代原有的硬编码 timedelta(days=3*365) 计算
    """
    return calculate_date_range(end_date=end_date)


def get_data_download_date_range(
    data_type_str: str = "stock",
    end_date: datetime | date | str | None = None,
) -> tuple[str, str]:
    """获取数据下载日期范围

    Args:
        data_type_str: 数据类型字符串 ("stock", "fund", "index", "news")
        end_date: 结束日期

    Returns:
        (开始日期, 结束日期) 元组

    """
    # 字符串到枚举的映射
    data_type_mapping = {
        "stock": DataTypeCategory.STOCK,
        "fund_data": DataTypeCategory.FUND_DATA,  # 标准键名
        "index": DataTypeCategory.INDEX,
        "news": DataTypeCategory.NEWS,
        "technical": DataTypeCategory.TECHNICAL,
    }

    data_type = data_type_mapping.get(data_type_str.lower(), DataTypeCategory.STOCK)

    return calculate_date_range(
        window_type=TimeWindowType.DATA_DOWNLOAD,
        data_type=data_type,
        end_date=end_date,
    )
