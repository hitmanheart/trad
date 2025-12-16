# 下载器重构方案 - 分层架构设计

**方案**: 方案C - 分层架构 (Core + Extensions)
**目标**: 整洁、干净、可扩展
**实施日期**: 2025-10-18

---

## 架构设计

### 整体架构图

```
┌─────────────────────────────────────────────────────────────┐
│                    DataDownloadFacade                       │
│              (用户唯一接口,向后兼容)                          │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│              UnifiedDataDownloadService                     │
│          (Core + 可选 Extensions 组合)                       │
└─────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
┌────────────────┐  ┌────────────────┐  ┌────────────────┐
│ Core (必需)     │  │ Extensions     │  │ Adapters       │
│                │  │ (可选)         │  │ (兼容层)        │
└────────────────┘  └────────────────┘  └────────────────┘
        │                     │                     │
        │              ┌──────┴──────┐             │
        ▼              ▼             ▼             ▼
┌────────────┐  ┌──────────┐ ┌──────────┐  ┌──────────┐
│ 缺口分析   │  │ 任务管理 │ │ 断点续传 │  │ Legacy   │
│ 数据验证   │  │ 进度跟踪 │ │ 异步下载 │  │ UI Compat│
│ 错误处理   │  │ 监控统计 │ │ 批量处理 │  │          │
└────────────┘  └──────────┘ └──────────┘  └──────────┘
```

---

## 分层详细设计

### Layer 1: Core (核心层) - 必需功能

**文件**: `zservices/data/core/unified_download_core.py`

**职责**:
1. 数据下载核心逻辑
2. 缺口分析集成
3. 数据验证集成
4. 基础错误处理
5. 配置管理

**接口**:
```python
class UnifiedDataDownloadCore(UnifiedBaseManager):
    """统一数据下载核心

    提供最基础的数据下载功能:
    - 缺口分析
    - 数据下载
    - 数据验证
    - 错误处理

    不包含:
    - 任务管理
    - 断点续传
    - 异步下载
    - 进度跟踪
    """

    def __init__(self, config_manager=None):
        """初始化核心下载器"""
        super().__init__(config_manager)

    def analyze_gaps(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        use_full_market: bool = True
    ) -> GapAnalysisResult:
        """分析数据缺口 (核心功能)"""

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None = None,
        **kwargs
    ) -> DownloadResult:
        """下载数据 (核心功能)"""

    def validate_data(
        self,
        data_type: DataType,
        validation_level: ValidationLevel = ValidationLevel.NORMAL
    ) -> ValidationReport:
        """验证数据 (核心功能)"""
```

**核心依赖**:
- `GapAnalysisService` - 缺口分析
- `DataValidationFramework` - 数据验证
- `StockPoolManager` - 股票池管理
- `UnifiedDataManager` - 数据管理器

---

### Layer 2: Extensions (扩展层) - 可选功能

#### Extension 1: TaskManagementExtension

**文件**: `zservices/data/extensions/task_management.py`

**职责**:
- 任务生命周期管理
- 任务状态持久化
- 任务查询和监控

**接口**:
```python
class TaskManagementExtension:
    """任务管理扩展

    添加任务管理能力:
    - 创建任务
    - 启动/暂停/取消任务
    - 查询任务状态
    - 任务历史记录
    """

    def create_task(
        self,
        task_type: str,
        data_type: DataType,
        symbols: list[str],
        **params
    ) -> str:
        """创建下载任务,返回task_id"""

    def start_task(self, task_id: str) -> TaskStatus:
        """启动任务"""

    def pause_task(self, task_id: str) -> bool:
        """暂停任务"""

    def get_task_status(self, task_id: str) -> TaskInfo:
        """查询任务状态"""
```

---

#### Extension 2: BreakpointResumeExtension

**文件**: `zservices/data/extensions/breakpoint_resume.py`

**职责**:
- 检查点保存
- 断点恢复
- 进度持久化

**接口**:
```python
class BreakpointResumeExtension:
    """断点续传扩展

    添加断点续传能力:
    - 检查点保存 (可选: 文件/MongoDB)
    - 断点恢复
    - 进度持久化
    """

    def __init__(self, backend: str = "file"):
        """
        Args:
            backend: 持久化后端 ("file" | "mongodb")
        """
        if backend == "file":
            self.storage = FileCheckpointStorage()
        elif backend == "mongodb":
            self.storage = MongoCheckpointStorage()

    def save_checkpoint(
        self,
        task_id: str,
        checkpoint_data: dict
    ) -> bool:
        """保存检查点"""

    def load_checkpoint(self, task_id: str) -> dict | None:
        """加载检查点"""

    def resume_from_checkpoint(self, task_id: str) -> bool:
        """从检查点恢复"""
```

---

#### Extension 3: AsyncDownloadExtension

**文件**: `zservices/data/extensions/async_download.py`

**职责**:
- 异步下载支持
- 并发控制
- 批量处理

**接口**:
```python
class AsyncDownloadExtension:
    """异步下载扩展

    添加异步下载能力:
    - async/await 支持
    - 并发控制
    - 批量下载
    """

    async def async_download(
        self,
        data_type: DataType,
        symbols: list[str],
        max_concurrent: int = 10,
        **kwargs
    ) -> AsyncDownloadResult:
        """异步下载数据"""

    async def batch_download(
        self,
        download_requests: list[DownloadRequest]
    ) -> list[DownloadResult]:
        """批量下载"""
```

---

#### Extension 4: ProgressTrackingExtension

**文件**: `zservices/data/extensions/progress_tracking.py`

**职责**:
- 实时进度更新
- 进度回调
- 统计信息

**接口**:
```python
class ProgressTrackingExtension:
    """进度跟踪扩展

    添加进度跟踪能力:
    - 实时进度更新
    - 进度回调
    - 下载统计
    """

    def track_progress(
        self,
        task_id: str,
        progress_callback: Callable[[float, str], None] | None = None
    ) -> ProgressTracker:
        """跟踪任务进度"""

    def get_progress(self, task_id: str) -> ProgressInfo:
        """获取当前进度"""

    def get_statistics(self, task_id: str) -> DownloadStatistics:
        """获取下载统计"""
```

---

### Layer 3: UnifiedDataDownloadService (组合层)

**文件**: `zservices/data/unified_download_service.py`

**职责**:
- 组合 Core + Extensions
- 提供统一接口
- 管理扩展生命周期

**实现**:
```python
class UnifiedDataDownloadService:
    """统一数据下载服务

    = Core + 可选 Extensions

    使用示例:
        # 最小配置 (仅Core)
        service = UnifiedDataDownloadService()

        # 启用任务管理
        service = UnifiedDataDownloadService(
            enable_task_management=True
        )

        # 启用全部功能
        service = UnifiedDataDownloadService(
            enable_task_management=True,
            enable_breakpoint_resume=True,
            enable_async=True,
            enable_progress_tracking=True
        )
    """

    def __init__(
        self,
        config_manager=None,
        enable_task_management: bool = False,
        enable_breakpoint_resume: bool = False,
        enable_async: bool = False,
        enable_progress_tracking: bool = False,
        breakpoint_backend: str = "file",  # "file" | "mongodb"
    ):
        # 1. 初始化核心
        self.core = UnifiedDataDownloadCore(config_manager)

        # 2. 初始化扩展 (可选)
        self.extensions: dict[str, Any] = {}

        if enable_task_management:
            self.extensions["task_management"] = TaskManagementExtension()

        if enable_breakpoint_resume:
            self.extensions["breakpoint_resume"] = BreakpointResumeExtension(
                backend=breakpoint_backend
            )

        if enable_async:
            self.extensions["async_download"] = AsyncDownloadExtension()

        if enable_progress_tracking:
            self.extensions["progress_tracking"] = ProgressTrackingExtension()

    # ==================== Core 接口 (始终可用) ====================

    def analyze_gaps(self, data_type: DataType, **kwargs) -> GapAnalysisResult:
        """委托给 Core"""
        return self.core.analyze_gaps(data_type, **kwargs)

    def download_data(self, data_type: DataType, **kwargs) -> DownloadResult:
        """委托给 Core"""
        return self.core.download_data(data_type, **kwargs)

    def validate_data(self, data_type: DataType, **kwargs) -> ValidationReport:
        """委托给 Core"""
        return self.core.validate_data(data_type, **kwargs)

    # ==================== Extension 接口 (条件可用) ====================

    def create_task(self, **kwargs) -> str:
        """需要 TaskManagementExtension"""
        self._require_extension("task_management")
        return self.extensions["task_management"].create_task(**kwargs)

    async def async_download(self, **kwargs) -> AsyncDownloadResult:
        """需要 AsyncDownloadExtension"""
        self._require_extension("async_download")
        return await self.extensions["async_download"].async_download(**kwargs)

    def save_checkpoint(self, **kwargs) -> bool:
        """需要 BreakpointResumeExtension"""
        self._require_extension("breakpoint_resume")
        return self.extensions["breakpoint_resume"].save_checkpoint(**kwargs)

    def track_progress(self, **kwargs) -> ProgressTracker:
        """需要 ProgressTrackingExtension"""
        self._require_extension("progress_tracking")
        return self.extensions["progress_tracking"].track_progress(**kwargs)

    # ==================== Helper ====================

    def _require_extension(self, extension_name: str):
        """检查扩展是否已启用"""
        if extension_name not in self.extensions:
            raise RuntimeError(
                f"Extension '{extension_name}' not enabled. "
                f"Initialize with enable_{extension_name}=True"
            )

    def has_extension(self, extension_name: str) -> bool:
        """检查是否有某扩展"""
        return extension_name in self.extensions
```

---

### Layer 4: Facade (门面层)

**文件**: `zservices/data/download_facade.py`

**职责**:
- 提供向后兼容接口
- 简化常用操作
- 默认配置管理

**实现**:
```python
class DataDownloadFacade:
    """数据下载门面

    为用户提供最简单的接口,隐藏复杂性.
    向后兼容现有代码.
    """

    def __init__(self):
        """使用默认配置初始化"""
        # 默认启用任务管理和进度跟踪
        self.service = UnifiedDataDownloadService(
            enable_task_management=True,
            enable_progress_tracking=True,
            enable_breakpoint_resume=False,  # 默认不启用 (避免MongoDB依赖)
            enable_async=False,
        )

    # ==================== 简化接口 ====================

    def download_stock_data(
        self,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        dry_run: bool = False
    ) -> dict:
        """
        下载股票数据 (简化接口)

        向后兼容 UnifiedDataDownloader.analyze_data_gaps()
        """
        # 1. 分析缺口
        gaps = self.service.analyze_gaps(
            data_type=DataType.STOCK,
            symbols=symbols,
            use_full_market=use_full_market
        )

        if dry_run:
            return self._format_dry_run_result(gaps)

        # 2. 下载数据
        result = self.service.download_data(
            data_type=DataType.STOCK,
            symbols=gaps.symbols,
            gaps=gaps.gaps
        )

        return self._format_download_result(result)

    def download_fund_data(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False
    ) -> dict:
        """下载资金数据 (简化接口)"""
        # 类似实现

    def download_index_data(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False
    ) -> dict:
        """下载指数数据 (简化接口)"""
        # 类似实现

    # ==================== 向后兼容方法 ====================

    def analyze_data_gaps(self, **kwargs) -> dict:
        """向后兼容 UnifiedDataDownloader.analyze_data_gaps()"""
        return self.service.analyze_gaps(**kwargs)

    def dry_run_analysis(self, **kwargs) -> dict:
        """向后兼容 UnifiedDataDownloader.dry_run_analysis()"""
        gaps = self.service.analyze_gaps(**kwargs)
        return self._format_dry_run_result(gaps)
```

---

## 迁移计划

### 阶段1: 实现Core层 (第1天)

**任务**:
1. 创建 `zservices/data/core/` 目录
2. 实现 `UnifiedDataDownloadCore`
3. 从 `UnifiedDataDownloader` 提取核心逻辑
4. 单元测试

**文件**:
- `zservices/data/core/__init__.py`
- `zservices/data/core/unified_download_core.py`
- `zservices/data/core/download_types.py` (数据类型定义)

---

### 阶段2: 实现Extensions层 (第2-3天)

**任务**:
1. 创建 `zservices/data/extensions/` 目录
2. 实现4个扩展:
   - `TaskManagementExtension`
   - `BreakpointResumeExtension`
   - `AsyncDownloadExtension`
   - `ProgressTrackingExtension`
3. 从 `UnifiedDataDownloadService` (impl) 提取任务管理逻辑
4. 单元测试

**文件**:
- `zservices/data/extensions/__init__.py`
- `zservices/data/extensions/task_management.py`
- `zservices/data/extensions/breakpoint_resume.py`
- `zservices/data/extensions/async_download.py`
- `zservices/data/extensions/progress_tracking.py`

---

### 阶段3: 实现组合层和门面层 (第4天)

**任务**:
1. 实现 `UnifiedDataDownloadService` (组合层)
2. 实现 `DataDownloadFacade` (门面层)
3. 集成测试

**文件**:
- `zservices/data/unified_download_service.py`
- `zservices/data/download_facade.py`

---

### 阶段4: 迁移现有代码 (第5天)

**任务**:
1. 更新UI层使用 `DataDownloadFacade`
2. 向后兼容性测试
3. 性能测试

**修改文件**:
- `zui/pages/data_management_page.py`
- 其他使用 `UnifiedDataDownloader` 的文件

---

### 阶段5: 标记废弃 (第6天)

**任务**:
1. 在旧实现文件添加 `@deprecated` 注释
2. 创建迁移指南
3. 更新文档

**废弃文件**:
- `unified_data_downloader.py` → 标记为 deprecated
- `data_download_service_impl.py` → 标记为 deprecated
- `data_download_adapter.py` → 保留 (作为兼容层)

---

### 阶段6: 清理 (后续可选)

**任务**:
1. 3个月后删除废弃文件
2. 清理未使用的导入
3. 优化代码结构

---

## 文件结构

```
zservices/data/
├── core/                          # 核心层 (必需)
│   ├── __init__.py
│   ├── unified_download_core.py   # 核心下载器
│   └── download_types.py          # 数据类型定义
│
├── extensions/                    # 扩展层 (可选)
│   ├── __init__.py
│   ├── task_management.py         # 任务管理扩展
│   ├── breakpoint_resume.py       # 断点续传扩展
│   ├── async_download.py          # 异步下载扩展
│   └── progress_tracking.py       # 进度跟踪扩展
│
├── unified_download_service.py    # 组合层 (Core + Extensions)
├── download_facade.py             # 门面层 (用户接口)
│
├── unified_data_downloader.py     # ⚠️ DEPRECATED (保留6个月)
├── data_download_service_impl.py  # ⚠️ DEPRECATED (保留6个月)
└── data_download_adapter.py       # ✅ 保留 (兼容层)
```

---

## 优势总结

### 1. 整洁干净
- ✅ 职责清晰: Core只做核心功能
- ✅ 模块独立: 每个Extension独立可测试
- ✅ 代码精简: 去除重复,按层组织

### 2. 灵活可扩展
- ✅ 按需启用: 用户只启用需要的功能
- ✅ 插件化: 新扩展易于添加
- ✅ 无强依赖: MongoDB可选

### 3. 向后兼容
- ✅ Facade层: 保持现有API不变
- ✅ 渐进式: 可逐步迁移
- ✅ 零风险: 旧代码继续工作

### 4. 易于维护
- ✅ 分层清晰: 修改影响范围小
- ✅ 测试友好: 每层可独立测试
- ✅ 文档完整: 每层职责明确

---

## 使用示例

### 示例1: 最简单使用 (仅Core功能)

```python
from zservices.data.download_facade import DataDownloadFacade

# 使用门面 (最简单)
facade = DataDownloadFacade()
result = facade.download_stock_data(use_full_market=True)
```

### 示例2: 启用任务管理

```python
from zservices.data.unified_download_service import UnifiedDataDownloadService
from share.types.data_types import DataType

service = UnifiedDataDownloadService(
    enable_task_management=True,
    enable_progress_tracking=True
)

# 创建任务
task_id = service.create_task(
    task_type="download",
    data_type=DataType.STOCK,
    symbols=["000001.SH", "000002.SZ"]
)

# 跟踪进度
progress = service.track_progress(task_id)
print(f"进度: {progress.percentage}%")
```

### 示例3: 启用断点续传 (MongoDB)

```python
service = UnifiedDataDownloadService(
    enable_task_management=True,
    enable_breakpoint_resume=True,
    breakpoint_backend="mongodb"  # 需要MongoDB
)

# 下载大量数据
task_id = service.create_task(...)

# 如果中断,可以恢复
service.resume_from_checkpoint(task_id)
```

### 示例4: 异步下载

```python
import asyncio

service = UnifiedDataDownloadService(
    enable_async=True
)

async def download():
    result = await service.async_download(
        data_type=DataType.STOCK,
        symbols=["000001.SH", ...],
        max_concurrent=10
    )

asyncio.run(download())
```

---

## 总结

**方案优势**:
- 🎯 整洁干净的分层架构
- 🔧 灵活的扩展机制
- 🛡️ 完全向后兼容
- 📦 最小依赖 (Core无MongoDB依赖)
- 🧪 易于测试

**实施周期**: 6天
**风险等级**: 低
**影响范围**: 小 (向后兼容)

---

**文档生成时间**: 2025-10-18
**状态**: 设计完成,准备实施
