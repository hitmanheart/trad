"""共享内核 - 系统常量定义

定义系统中的核心常量, 提供统一的配置标准.
所有业务模块都可以安全依赖这些常量定义.

设计原则:
1. 集中管理: 所有系统常量统一定义
2. 类型安全: 使用类型注解确保类型安全
3. 文档完整: 提供清晰的常量说明
4. 分类组织: 按功能模块组织常量
"""

from typing import Final

# ============================================================================
# 系统版本信息
# ============================================================================

SYSTEM_VERSION: Final[str] = "2.0.0"
KERNEL_VERSION: Final[str] = "1.0.0"
API_VERSION: Final[str] = "v2"

# ============================================================================
# 缓存相关常量
# ============================================================================

# 默认缓存TTL（秒）
DEFAULT_CACHE_TTL: Final[int] = 300  # 5分钟
SHORT_CACHE_TTL: Final[int] = 60  # 1分钟
LONG_CACHE_TTL: Final[int] = 3600  # 1小时
PERMANENT_CACHE_TTL: Final[int] = -1  # 永不过期

# 缓存键前缀
CACHE_KEY_PREFIX: Final[str] = "trad:"
DATA_CACHE_PREFIX: Final[str] = f"{CACHE_KEY_PREFIX}data:"
CONFIG_CACHE_PREFIX: Final[str] = f"{CACHE_KEY_PREFIX}config:"
SERVICE_CACHE_PREFIX: Final[str] = f"{CACHE_KEY_PREFIX}service:"

# 缓存大小限制
MAX_MEMORY_CACHE_SIZE: Final[int] = 1000  # 最大内存缓存条目数
MAX_CACHE_KEY_LENGTH: Final[int] = 250  # 最大缓存键长度

# ============================================================================
# 超时相关常量
# ============================================================================

# 默认超时时间（秒）
DEFAULT_TIMEOUT: Final[int] = 30
SHORT_TIMEOUT: Final[int] = 5
LONG_TIMEOUT: Final[int] = 120
DATABASE_TIMEOUT: Final[int] = 60
NETWORK_TIMEOUT: Final[int] = 30

# ============================================================================
# 重试相关常量
# ============================================================================

# 默认重试次数
MAX_RETRY_COUNT: Final[int] = 3
DEFAULT_RETRY_DELAY: Final[float] = 1.0  # 秒
MAX_RETRY_DELAY: Final[float] = 60.0  # 秒

# 重试策略
RETRY_BACKOFF_FACTOR: Final[float] = 2.0
RETRY_JITTER_RANGE: Final[float] = 0.1

# ============================================================================
# 数据处理相关常量
# ============================================================================

# 批处理大小
DEFAULT_BATCH_SIZE: Final[int] = 100
MAX_BATCH_SIZE: Final[int] = 1000
MIN_BATCH_SIZE: Final[int] = 1

# 数据验证
MAX_STRING_LENGTH: Final[int] = 10000
MAX_LIST_SIZE: Final[int] = 10000
MAX_DICT_SIZE: Final[int] = 1000

# ============================================================================
# 日志相关常量
# ============================================================================

# 日志级别
LOG_LEVEL_DEBUG: Final[str] = "DEBUG"
LOG_LEVEL_INFO: Final[str] = "INFO"
LOG_LEVEL_WARNING: Final[str] = "WARNING"
LOG_LEVEL_ERROR: Final[str] = "ERROR"
LOG_LEVEL_CRITICAL: Final[str] = "CRITICAL"

# 日志格式
DEFAULT_LOG_FORMAT: Final[str] = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
DETAILED_LOG_FORMAT: Final[str] = (
    "%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
)

# ============================================================================
# 文件系统相关常量
# ============================================================================

# 文件大小限制（字节）
MAX_FILE_SIZE: Final[int] = 100 * 1024 * 1024  # 100MB
MAX_LOG_FILE_SIZE: Final[int] = 50 * 1024 * 1024  # 50MB

# 文件编码
DEFAULT_ENCODING: Final[str] = "utf-8"
FALLBACK_ENCODING: Final[str] = "latin-1"

# ============================================================================
# 网络相关常量
# ============================================================================

# HTTP状态码
HTTP_OK: Final[int] = 200
HTTP_CREATED: Final[int] = 201
HTTP_BAD_REQUEST: Final[int] = 400
HTTP_UNAUTHORIZED: Final[int] = 401
HTTP_FORBIDDEN: Final[int] = 403
HTTP_NOT_FOUND: Final[int] = 404
HTTP_INTERNAL_ERROR: Final[int] = 500

# 网络配置
DEFAULT_PORT: Final[int] = 8501
MAX_CONNECTIONS: Final[int] = 1000
CONNECTION_POOL_SIZE: Final[int] = 20

# ============================================================================
# 业务相关常量
# ============================================================================

# 数据类型
DATA_TYPE_STOCK: Final[str] = "stock"
DATA_TYPE_FUND: Final[str] = "fund"
DATA_TYPE_BOND: Final[str] = "bond"
DATA_TYPE_INDEX: Final[str] = "index"

# 交易状态
TRADE_STATUS_PENDING: Final[str] = "pending"
TRADE_STATUS_EXECUTED: Final[str] = "executed"
TRADE_STATUS_CANCELLED: Final[str] = "cancelled"
TRADE_STATUS_FAILED: Final[str] = "failed"

# 信号类型
SIGNAL_TYPE_BUY: Final[str] = "buy"
SIGNAL_TYPE_SELL: Final[str] = "sell"
SIGNAL_TYPE_HOLD: Final[str] = "hold"

# ============================================================================
# 环境相关常量
# ============================================================================

# 环境类型
ENV_DEVELOPMENT: Final[str] = "development"
ENV_TESTING: Final[str] = "testing"
ENV_STAGING: Final[str] = "staging"
ENV_PRODUCTION: Final[str] = "production"

# 配置文件路径
CONFIG_DIR: Final[str] = "config"
LOG_DIR: Final[str] = "logs"
DATA_DIR: Final[str] = "data"
CACHE_DIR: Final[str] = "cache"

# ============================================================================
# 性能相关常量
# ============================================================================

# 线程池大小
DEFAULT_THREAD_POOL_SIZE: Final[int] = 10
MAX_THREAD_POOL_SIZE: Final[int] = 50

# 内存使用限制
MAX_MEMORY_USAGE_MB: Final[int] = 1024  # 1GB
WARNING_MEMORY_USAGE_MB: Final[int] = 768  # 768MB

# CPU使用限制
MAX_CPU_USAGE_PERCENT: Final[float] = 80.0
WARNING_CPU_USAGE_PERCENT: Final[float] = 60.0

# ============================================================================
# 安全相关常量
# ============================================================================

# 密码策略
MIN_PASSWORD_LENGTH: Final[int] = 8
MAX_PASSWORD_LENGTH: Final[int] = 128

# 会话管理
SESSION_TIMEOUT: Final[int] = 3600  # 1小时
MAX_SESSION_COUNT: Final[int] = 100

# API限制
API_RATE_LIMIT: Final[int] = 1000  # 每小时请求数
API_BURST_LIMIT: Final[int] = 100  # 突发请求数

# ============================================================================
# 监控相关常量
# ============================================================================

# 健康检查
HEALTH_CHECK_INTERVAL: Final[int] = 30  # 秒
HEALTH_CHECK_TIMEOUT: Final[int] = 5  # 秒

# 指标收集
METRICS_COLLECTION_INTERVAL: Final[int] = 60  # 秒
METRICS_RETENTION_DAYS: Final[int] = 30  # 天

# 告警阈值
ALERT_ERROR_RATE_THRESHOLD: Final[float] = 0.05  # 5%
ALERT_RESPONSE_TIME_THRESHOLD: Final[float] = 2.0  # 2秒
