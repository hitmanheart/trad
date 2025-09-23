# 数据管理架构说明

本文档记录最新的数据管理页面与后台服务在数据层面的协作方式，并明确 Catalog 与 GapAnalysis 两条链路的职责划分。

## Catalog 与 GapAnalysis 的分工

- **Catalog（infra/persistence/catalog_service）**：维护覆盖率快照，聚焦历史数据的“已有范围”。UI 层通过 `CatalogUIDataService` 汇总覆盖率、缺口示例和文件量等静态指标。
- **GapAnalysisService（core/services/gap_analysis_service）**：负责在线缺口分析与刷新决策。它结合刷新策略、下载队列与实时健康度，在 DataManagement 页面触发增量刷新或后台任务之前提供“是否需要行动”的判断。
- **协作方式**：`CatalogUIDataService` 仍以 Catalog 为基础事实，同时在共享资源工厂中直接复用 `GapAnalysisService` 的摘要结果，用于标记需要优先处理的数据类型，从而做到“静态范围 + 动态决策”的组合。

## 共享资源工厂

`ui/services/shared_resources.py` 集中提供以下单例资源，供页面与服务层复用：

- 统一配置管理器、统一数据下载器与数据操作适配器；
- Catalog 相关的服务与展示组件；
- 系统状态、数据状态检查器及智能刷新管理器；
- 后台任务调度线程池（`ui/services/task_dispatcher.py`）。

单测 `tests/unit/ui/services/test_shared_resources.py` 针对这些工厂增加了缓存与依赖注入的回归用例，确保延迟初始化后的资源都只构造一次。

## 遗留代码清理

为避免团队在“双版本”实现间徘徊，以下文件已从主干移除：

- `ui/pages/refactored_data_management_page.py`（重构试验版页面）；
- `ui/services/unified_ui_data_service.py` 及其配套迁移脚本（`ui/adapters/data_access_migration_adapter.py`、`ui/migration`、`ui/components/migration_dashboard.py`）；
- `config/ui_migration_config.json`。

现有页面 `ui/pages/data_management_page.py` 采用延迟初始化 + 共享资源的模式，是唯一入口；后台任务统一通过 `task_dispatcher` 与 `smart_refresh_manager` 交互。

## 测试覆盖补充

新增用例覆盖下列核心路径：

- Catalog 覆盖缓存与采样逻辑：`tests/unit/ui/services/test_catalog_cache.py`；
- 共享资源工厂缓存：`tests/unit/ui/services/test_shared_resources.py`；
- 后台任务调度：`tests/unit/ui/services/test_task_dispatcher.py`；
- 后台服务页面的辅助逻辑：`tests/unit/ui/pages/test_background_service_page.py`。

这些测试可作为后续修改的安全网，防止恢复旧逻辑或引入多重初始化。
