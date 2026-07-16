"""数据类型定义模块

统一管理数据处理、验证、格式等相关的枚举类型。
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from ..core.base_enums import HealthStatus, TaskStatus
from ..core.base_fields import BaseEntity


class DataType(Enum):
    """数据类型枚举 - 系统统一权威定义

    定义系统中所有支持的数据类型，用于数据下载、处理、存储等场景。
    所有模块必须从此处导入，禁止重复定义。

    注意：此定义与原trad_data.data_type_definitions.DataType完全兼容
    """

    # 股票相关数据
    STOCK = "stock"  # 股票数据（包含 daily/minute/fundamental 等子类型）
    STOCK_BASIC = "stock_basic"  # 股票基本信息
    STOCK_NAMECHANGE = "stock_namechange"  # 股票名称变更历史（历史 ST 状态重建）
    # STOCK_MINUTE = "stock_minute"  # 【已删除】股票分钟数据 - 数据量巨大(60GB/年)且无消费者
    STOCK_FUNDAMENTAL = "stock_fundamental"  # 股票基本面数据
    STOCK_TECHNICAL = "stock_technical"  # 股票技术指标数据
    CYQ_PERF = "cyq_perf"  # 每日筹码平均成本与胜率

    # 基金相关数据
    FUND_DATA = "fund_data"  # 基金数据（统一类型）
    ENHANCED_MONEY_FLOW = "enhanced_money_flow"  # Enhanced money flow data

    # 指数相关数据
    INDEX_DAILY = "index_daily"  # 指数日线数据
    INDEX_MINUTE_30M = "index_minute_30m"  # 指数30分钟线数据（facts-only/shadow）

    # 板块相关数据（同花顺 THS，SSOT：ths_index / ths_member / ths_daily）
    THS_INDEX = "ths_index"  # 同花顺板块列表
    THS_MEMBER = "ths_member"  # 同花顺板块成分股映射
    THS_DAILY = "ths_daily"  # 同花顺板块日行情
    MONEYFLOW_IND_THS = "moneyflow_ind_ths"  # 同花顺行业板块资金流
    MONEYFLOW_CNT_THS = "moneyflow_cnt_ths"  # 同花顺概念板块资金流

    # 其他数据类型
    NEWS = "news"  # 新闻数据
    POLICY = "policy"  # 政策数据
    SHARE_CAPITAL = "share_capital"  # 股本数据
    MACRO = "macro"  # 宏观数据（包含经济指标、政策数据等）

    # AI角色数据增强类型
    DRAGON_TIGER_LIST = "dragon_tiger_list"  # 龙虎榜数据
    INSTITUTIONAL_FLOW = "institutional_flow"  # 机构资金流（大宗交易）

    # 回测增强数据类型
    STK_LIMIT = "stk_limit"  # 涨跌停价（每日）
    SUSPEND = "suspend"  # 停复牌信息（每日）
    ADJ_FACTOR = "adj_factor"  # 复权因子（每日）
    MARGIN = "margin"  # 融资融券（每日）
    # 季报财务指标（Point-in-Time 对齐后用于选股/特征工程）
    FINA_INDICATOR = "fina_indicator"  # 财务指标（季报频率，ROE/毛利率/负债率等）

    @classmethod
    def is_macro_related(cls, data_type: "DataType") -> bool:
        """判断是否为宏观数据相关类型"""
        return data_type in [cls.MACRO]

    @classmethod
    def get_all_types(cls) -> list[str]:
        """获取所有数据类型值列表"""
        return [item.value for item in cls]

    @classmethod
    def is_valid_type(cls, data_type: str) -> bool:
        """检查是否为有效的数据类型"""
        return data_type in cls.get_all_types()

    @classmethod
    def is_stock_related(cls, data_type: "DataType") -> bool:
        """判断是否为股票相关数据类型"""
        return data_type in [
            cls.STOCK,
            cls.STOCK_BASIC,
            cls.STOCK_NAMECHANGE,
            # cls.STOCK_MINUTE,  # 已删除
            cls.STOCK_FUNDAMENTAL,
            cls.STOCK_TECHNICAL,
            cls.CYQ_PERF,
            cls.SHARE_CAPITAL,  # 股本数据也属于股票相关
            cls.STK_LIMIT,
            cls.SUSPEND,
            cls.ADJ_FACTOR,
            cls.MARGIN,
            cls.FINA_INDICATOR,
        ]

    @classmethod
    def is_fund_related(cls, data_type: "DataType") -> bool:
        """判断是否为基金/资金相关数据类型"""
        return data_type in [
            cls.FUND_DATA,
            cls.DRAGON_TIGER_LIST,
            cls.INSTITUTIONAL_FLOW,
            cls.ENHANCED_MONEY_FLOW,
        ]

    @classmethod
    def is_index_related(cls, data_type: "DataType") -> bool:
        """判断是否为指数相关数据类型"""
        return data_type in [cls.INDEX_DAILY, cls.INDEX_MINUTE_30M]

    @classmethod
    def is_sector_related(cls, data_type: "DataType") -> bool:
        """判断是否为板块相关数据类型（同花顺 THS）。"""
        return data_type in [
            cls.THS_INDEX,
            cls.THS_MEMBER,
            cls.THS_DAILY,
            cls.MONEYFLOW_IND_THS,
            cls.MONEYFLOW_CNT_THS,
        ]

    @classmethod
    def from_string(cls, value: str) -> "DataType":
        """从字符串创建DataType实例

        Args:
            value: 数据类型字符串

        Returns:
            DataType: 对应的枚举实例

        Raises:
            ValueError: 当字符串不对应任何数据类型时

        """
        for data_type in cls:
            if data_type.value == value:
                return data_type
        raise ValueError(f"Unknown data type: {value}")

    @classmethod
    def get_metadata_config_keys(cls) -> list[str]:
        """获取所有数据类型值列表（与 unified metadata SSOT 的 DataType 口径一致）"""
        return cls.get_all_types()

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"DataType.{self.name}"


class DataStatus(Enum):
    """数据状态枚举

    定义数据的基本状态:
    - COMPLETE: 数据完整
    - PARTIAL: 数据部分缺失
    - MISSING: 数据大量缺失或完全缺失
    - ERROR: 数据存在错误或损坏
    - UNKNOWN: 状态未知
    """

    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"
    ERROR = "error"
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        return self.value


class OperationType(Enum):
    """操作类型枚举"""

    CREATE = "create"
    READ = "read"
    UPDATE = "update"
    DELETE = "delete"
    VALIDATE = "validate"
    SYNC = "sync"
    # 数据操作特定类型
    FULL_LOAD = "full_load"  # 全量加载
    INCREMENTAL = "incremental"  # 增量更新
    UNIFIED_DOWNLOAD = "unified_download"  # 统一下载（基于缺口分析）
    STATUS_CHECK = "status_check"  # 状态检查

    def __str__(self) -> str:
        return self.value


class CacheLevel(Enum):
    """缓存级别枚举"""

    MEMORY_ONLY = "memory_only"
    DISK_ONLY = "disk_only"
    HYBRID = "hybrid"
    DISTRIBUTED = "distributed"

    def __str__(self) -> str:
        return self.value


class CachePriority(Enum):
    """缓存优先级枚举"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4

    def __str__(self) -> str:
        return str(self.value)


class CacheStrategy(Enum):
    """缓存策略枚举"""

    LRU = "lru"
    LFU = "lfu"
    FIFO = "fifo"
    RANDOM = "random"

    def __str__(self) -> str:
        return self.value


class ValidationSeverity(Enum):
    """数据验证问题严重性级别枚举

    注意：本枚举专门用于标记数据质量框架中的单个验证问题严重程度。
    不要与 share.types.validation_types.ValidationResult (dataclass) 混淆。
    """

    PASSED = "passed"  # 通过
    WARNING = "warning"  # 警告
    ERROR = "error"  # 错误

    def __str__(self) -> str:
        return self.value


class ValidationLevel(Enum):
    """验证级别

    定义数据验证的严格程度
    """

    BASIC = "basic"  # 基础验证:基本格式和结构检查
    COMPREHENSIVE = "comprehensive"  # 全面验证:包含数据质量和连续性检查
    STRICT = "strict"  # 严格模式:任何问题都报错
    NORMAL = "normal"  # 正常模式:重要问题报错, 轻微问题警告
    LOOSE = "loose"  # 宽松模式:只对严重问题报错


class ValidationResultEnum(Enum):
    """验证结果枚举

    注意:重命名为ValidationResultEnum以避免与share.contracts.py中的ValidationResult冲突
    """

    PASS = "pass"  # 通过
    WARNING = "warning"  # 警告
    ERROR = "error"  # 错误


@dataclass(frozen=True)
class ValidationIssue:
    """验证问题

    用于描述数据验证过程中发现的问题
    """

    # 统一口径（SSOT）：
    # - 生产链路大量使用 severity/message/file_path/details（zinfra/zservices）
    # - 部分 handler 期望 issue.level.value 与 issue.category（迁移期兼容）
    severity: ValidationSeverity
    message: str
    file_path: str | None = None
    details: dict[str, object] | None = None
    category: str = "validation"

    @property
    def level(self) -> ValidationSeverity:
        """兼容属性：旧 handler 使用 issue.level.value。"""
        return self.severity


@dataclass
class ValidationReport:
    """验证报告

    用于汇总数据验证的结果和统计信息
    """

    # 统一口径（SSOT）：先满足核心链路的计数与 issues，再提供可选 summary/is_valid
    total_files: int = 0
    passed_files: int = 0
    warning_files: int = 0
    error_files: int = 0
    issues: list[ValidationIssue] = field(default_factory=list)
    # 兼容：历史/迁移期代码存在 6 参位置调用（最后一个是 success_rate）
    success_rate: float = 0.0
    # 兼容：一些实现会在 report 中带上结构化摘要（例如耗时、hash、shape 等）
    summary: dict[str, object] = field(default_factory=dict)
    # 兼容：部分实现直接给 is_valid（否则按计数推导）
    is_valid: bool | None = None
    # 兼容：部分实现显式传 quality_score（否则按 success_rate 推导）
    quality_score: float | None = None

    def __post_init__(self) -> None:
        """初始化后处理"""
        if self.total_files > 0:
            self.success_rate = self.passed_files / self.total_files
        else:
            self.success_rate = 0.0

        if self.quality_score is None:
            self.quality_score = self.success_rate * 100.0

        if self.is_valid is None:
            self.is_valid = self.error_files == 0 and self.total_files > 0

    @property
    def has_errors(self) -> bool:
        """是否有错误"""
        return self.error_files > 0

    @property
    def has_warnings(self) -> bool:
        """是否有警告"""
        return self.warning_files > 0

    @property
    def summary_text(self) -> str:
        """兼容属性：返回文本摘要（避免与 summary dict 同名冲突）。"""
        return (
            f"total={self.total_files}, passed={self.passed_files}, "
            f"warnings={self.warning_files}, errors={self.error_files}"
        )


# 数据下载状态枚举
class DownloadStatus(Enum):
    """下载状态枚举

    定义数据下载任务的状态。
    """

    PENDING = "pending"  # 等待中
    RUNNING = "running"  # 运行中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"  # 失败
    CANCELLED = "cancelled"  # 已取消


# 数据频率枚举
class DataFrequency(Enum):
    """数据频率枚举

    定义数据的时间频率类型。
    """

    TICK = "tick"  # 逐笔数据
    MINUTE_1 = "1min"  # 1分钟
    MINUTE_5 = "5min"  # 5分钟
    MINUTE_15 = "15min"  # 15分钟
    MINUTE_30 = "30min"  # 30分钟
    HOUR_1 = "1h"  # 1小时
    DAILY = "daily"  # 日线
    WEEKLY = "weekly"  # 周线
    MONTHLY = "monthly"  # 月线
    REAL_TIME = "real_time"  # 实时数据


# 市场类型枚举
class MarketType(Enum):
    """市场类型枚举

    定义不同的金融市场类型。
    """

    STOCK = "stock"  # 股票
    INDEX = "index"  # 指数
    FUTURE = "future"  # 期货
    OPTION = "option"  # 期权
    BOND = "bond"  # 债券
    FUND = "fund"  # 基金
    CRYPTO = "crypto"  # 加密货币


# 完整性检查级别枚举
class IntegrityLevel(Enum):
    """完整性检查级别

    定义数据完整性检查的严格程度。
    """

    BASIC = "basic"  # 基础检查
    STANDARD = "standard"  # 标准检查
    COMPREHENSIVE = "comprehensive"  # 全面检查
    STRICT = "strict"  # 严格检查


# 完整性状态枚举
class IntegrityStatus(Enum):
    """完整性状态

    定义数据完整性检查的结果状态。
    """

    VALID = "valid"  # 有效
    WARNING = "warning"  # 警告
    ERROR = "error"  # 错误
    CORRUPTED = "corrupted"  # 损坏


# 数据更新任务类型枚举
class DataUpdateTaskType(Enum):
    """数据更新任务类型枚举

    定义数据更新任务的类型。
    """

    # 数据采集任务
    STOCK_BASIC = "stock_basic"  # 股票基本信息（上市/退市/暂停/更名等全量快照）
    SHARE_CAPITAL = "share_capital"  # 股本数据
    DAILY_BASIC = "daily_basic"  # 日线基础数据
    STOCK_PRICE = "stock_price"  # 股价数据
    NEWS_DATA = "news_data"  # 新闻数据
    POLICY_DATA = "policy_data"  # 政策数据
    FUNDAMENTAL_DATA = "fundamental_data"  # 基本面数据
    INDEX_DATA = "index_data"  # 指数数据
    FINANCIAL_DATA = "financial_data"  # 财务数据

    # ✅ 调度器/治理类任务（被 DataUpdateScheduler/Preflight 等模块消费）
    TRADING_CALENDAR = "trading_calendar"  # 刷新交易日历
    TRADER_PLAN_EXPORT = "trader_plan_export"  # 导出 Trader 交易计划
    D1D2_EVIDENCE_CHECK = "d1d2_evidence_check"  # D1/D2 证据链护栏（facts-only，fail-fast）
    RL_TRAINING = "rl_training"  # 触发 Trader/RL 训练任务
    MARKET_ENV_TRAINING = "market_env_training"  # 触发 MarketEnv 模型训练
    STOCK_BEHAVIOR_WEEKLY_PREPARE = "stock_behavior_weekly_prepare"  # 周训前股性补缺/就绪检查
    LGBM_WEEKLY_TRAINING = "lgbm_weekly_training"  # 周度正式 LGBM 选股训练
    TRAINING_SCHEDULE_RUNNER = "training_schedule_runner"  # 触发 training_schedule.json 周训练任务编排
    CANDIDATE_GENERATION_GOVERNANCE = "candidate_generation_governance"  # 候选集治理评估/晋升
    TRADE_GATE_OFFLINE_COMPARE = "trade_gate_offline_compare"  # TradeGate 离线对照证据生成
    TEAM_GATE_LONG_WINDOW_COMPARE = "team_gate_long_window_compare"  # Team Gate 长窗 apply/off 对照证据生成
    POSITION_SIZING_MODE_OFFLINE_COMPARE = "position_sizing_mode_offline_compare"  # PositionSizing 模式离线对照证据生成
    MAX_POSITION_SIZE_OFFLINE_COMPARE = "max_position_size_offline_compare"  # 单票仓位上限多档离线对照证据生成
    EXIT_POLICY_OFFLINE_COMPARE = "exit_policy_offline_compare"  # ExitPolicy 离线对照证据生成
    PHASE0_OFFLINE_COMPARE = "phase0_offline_compare"  # Phase0 离线对照证据生成
    TRADING_POLICY_TUNING_BATCH = "trading_policy_tuning_batch"  # TradingPolicy 调参批量证据生成
    TRADING_PLAN_OFFLINE_EVAL = "trading_plan_offline_eval"  # TradingPlan 离线评估证据生成
    WEEKLY_GOVERNANCE_REVIEW = "weekly_governance_review"  # 周评审一键治理产物（facts-only, monitoring-only）
    MARKET_ENV_REGIME_SIMILARITY = "market_env_regime_similarity"  # 认知层：历史相似环境检索（facts-only）
    TRADING_PLAN_BRIEFING = "trading_plan_briefing"  # 认知层：每日结构化简报（facts-only）
    REVIEW_CASE_PACK = "review_case_pack"  # 认知层：统一复盘案卷（facts-only）
    TRADING_ACCOUNT_RESET = "trading_account_reset"  # 高危维护：纸面账户完整重置
    TRADING_ACCOUNT_CASH_EVENT = "trading_account_cash_event"  # 人工出入金：由 scheduler 单写账户事件账本

    # ✅ 每日工作流业务任务（2025-10-20新增）
    STOCK_POOL_UPDATE = "stock_pool_update"  # 股票池更新
    FUNDAMENTAL_ANALYSIS = "fundamental_analysis"  # 基本面分析
    STOCK_SELECTION = "stock_selection"  # 智能选股
    SIGNAL_GENERATION = "signal_generation"  # 交易信号生成


# 数据状态级别枚举
class DataStatusLevel(Enum):
    """数据状态级别枚举

    定义数据状态的级别。
    """

    COMPLETE = "complete"  # 完整
    PARTIAL = "partial"  # 部分
    MISSING = "missing"  # 缺失
    UNKNOWN = "unknown"  # 未知/无法判定
    ERROR = "error"  # 错误


# 数据格式枚举
class DataFormat(Enum):
    """数据格式枚举

    定义数据的存储格式。
    """

    JSON = "json"  # JSON格式
    CSV = "csv"  # CSV格式
    PARQUET = "parquet"  # Parquet格式
    PICKLE = "pickle"  # Pickle格式
    XML = "xml"  # XML格式


# 数据源枚举
class DataSource(Enum):
    """数据源枚举

    定义数据的来源。
    """

    SESSION_STATE = "session_state"  # 会话状态
    CACHE_MANAGER = "cache_manager"  # 缓存管理器
    DATA_ADAPTER = "data_adapter"  # 数据适配器
    SERVICE_REGISTRY = "service_registry"  # 服务注册表
    EXTERNAL_API = "external_api"  # 外部API


# 类型别名定义
StatusLevel = Literal["info", "warning", "error", "critical"]
Priority = Literal["low", "medium", "high", "critical"]
Environment = Literal["development", "testing", "staging", "production"]

# 兼容层：DataType 标准化（用于迁移旧接口/旧枚举，避免各层重复实现映射逻辑）
#
# 约束：
# - 仅做“类型输入 -> share.types.DataType”的规范化；不引入任何业务规则。
# - 允许兼容旧 DataTypeEnum（通过 class-name / .name / .value 识别），用于平滑迁移。
DataTypeLike = object

# 导出列表
__all__ = [
    "DataType",
    "normalize_data_type",
    "DataStatus",
    "HealthStatus",
    "TaskStatus",
    "OperationType",
    "ValidationSeverity",
    "ValidationLevel",
    "ValidationResultEnum",
    "ValidationIssue",
    "ValidationReport",
    "StatusLevel",
    "Priority",
    "Environment",
    "CacheLevel",
    "CachePriority",
    "CacheStrategy",
    "DownloadStatus",
    "DataFrequency",
    "MarketType",
    "IntegrityLevel",
    "IntegrityStatus",
    "DataUpdateTaskType",
    "DataStatusLevel",
    "DataFormat",
    "DataSource",
    # 新增字段类
    "DataEntityFields",
    "DataProcessingFields",
]


@dataclass
class DataEntityFields(BaseEntity):
    """数据实体字段"""

    data_type: DataType | None = field(default=None)
    source: DataSource = DataSource.SESSION_STATE
    format: DataFormat = DataFormat.JSON
    status: DataStatus = DataStatus.UNKNOWN
    validation_level: ValidationLevel = ValidationLevel.BASIC
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass
class DataProcessingFields:
    """数据处理字段"""

    processing_status: TaskStatus = TaskStatus.PENDING
    processing_metadata: dict[str, object] = field(default_factory=dict)
    error_details: str | None = None
    retry_count: int = 0


def normalize_data_type(value: object, *, default: DataType | None = None) -> DataType:
    """将多种输入（DataType / 旧 DataTypeEnum / str）标准化为 share.types.DataType。

    设计意图：
    - share.types.DataType 是系统的唯一权威数据类型枚举；
    - 历史上存在 DataTypeEnum（zcore/zinfra）等旧枚举与字符串输入，为避免口径漂移，
      在 share 层提供统一的兼容规范化函数，供上层/下层调用。

    语义：
    - 若 value 为 None 且提供 default，则返回 default；否则抛 ValueError。
    - 若无法识别 value，抛 ValueError（fail-fast，避免“静默成功”的假能力）。
    """

    if value is None:
        if default is not None:
            return default
        raise ValueError("data_type is required")

    if isinstance(value, DataType):
        return value

    # 兼容字符串输入（包含历史别名）
    if isinstance(value, str):
        s = value.strip()
        if not s:
            if default is not None:
                return default
            raise ValueError("data_type is empty")
        s_low = s.lower()
        legacy_aliases: dict[str, DataType] = {
            "stock": DataType.STOCK,
            "fund": DataType.FUND_DATA,  # 旧枚举里 FUND -> fund_data
            "fund_data": DataType.FUND_DATA,
            "index": DataType.INDEX_DAILY,
            "index_daily": DataType.INDEX_DAILY,
            "index_minute_30m": DataType.INDEX_MINUTE_30M,
            "news": DataType.NEWS,
            "policy": DataType.POLICY,
            "financial": DataType.STOCK_FUNDAMENTAL,  # 旧枚举里 FINANCIAL -> stock_fundamental
        }
        if s_low in legacy_aliases:
            return legacy_aliases[s_low]
        # 支持用枚举名（例如 "STOCK_FUNDAMENTAL"）
        try:
            return DataType[s.strip().upper()]
        except KeyError as e:
            raise ValueError(f"Unknown data type: {value!r}") from e

    # 兼容旧 DataTypeEnum：通过 class-name 与 .name/.value 识别（不引入 zcore/zinfra 依赖）
    class_name = getattr(getattr(value, "__class__", None), "__name__", None)
    if class_name == "DataTypeEnum":
        enum_name = getattr(value, "name", None)
        if isinstance(enum_name, str) and enum_name:
            return normalize_data_type(enum_name, default=default)
        enum_val = getattr(value, "value", None)
        if isinstance(enum_val, str) and enum_val:
            return normalize_data_type(enum_val, default=default)

    raise ValueError(f"Unknown data type: {value!r}")
