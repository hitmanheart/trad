# fix-ui-1.md
#
# 目的：记录 Web UI 去“假数据/模拟数据/硬编码业务数据”的治理背景、现状、目标与工作项，
# 便于后续按批次持续推进（P0-P2）。

## 1. 背景

- 你明确不需要任何“看起来像真的系统状态/业务指标”的页面或数据；这类内容会误导业务判断。
- 当前 Web UI 中存在多处演示/模拟/硬编码数据（包括指标、图表、任务配置“伪保存”、演示告警等），需要清理为“真实数据优先 + 不可用显式空态”。

## 2. 现状（关键命中点清单）

- 页面/组件层面存在演示/模拟/硬编码数据：
  - `zui/pages/trading_plan_page.py`：市场环境与信号生成存在降级“模拟数据”路径（已处理）。
  - `zui/pages/system_overview_page.py`：资源曲线/调度器状态/服务列表存在模拟数据（已处理）。
  - `zui/pages/background_service_page.py`：模拟服务管理器与示例服务列表（已处理）。
  - `zui/pages/news_policy_training_page.py`：训练历史为模拟数据（已处理）。
  - `zui/pages/backtest_training/btp_main.py`：回测指标基于 mock portfolio（已处理）。
  - `zui/pages/alert_center_page.py`：告警列表为演示数据（已处理为真实数据未接入空态）。
  - `zui/pages/stock_pool_stats_page.py`：大量硬编码统计数据（已整体改为仅真实数据版）。
  - `zui/components/data_management/data_operations.py`：导入/导出/清理/批量操作作为模拟流程（已处理为“未接入真实实现”）。
  - `zui/services/catalog_cache.py` / `zui/services/catalog_ui_data_service.py` / `zui/components/catalog_data_status_display.py`：目录状态与统计存在占位兜底（已处理为仅真实快照/空态）。
- UI 基础设施存在“Mock 依赖兜底”：
  - `zui/base/base_page.py`：基础管理器存在 Mock 兜底（已移除，改为依赖缺失时 fail-fast）。
  - `zui/utils/__init__.py`：刷新管理器存在 mock fallback（已处理为 fail-fast）。
  - `zui/utils/import_fallback.py`、`zui/utils/mock_dependencies.py`：Mock 依赖模块（已删除）。
  - `zui/components/__init__.py`：组件缺失时返回 mock 组件（已处理为 fail-fast）。

## 3. 修订目标（P0-P2）

### P0（必须）

- 任何业务可见页面：禁止展示演示/模拟/硬编码“看起来像真的”指标与曲线。
- 数据不可用时：必须显示空态（N/A/不可用原因/下一步指引），禁止静默降级为“合理数字”。

### P1（强烈建议）

- 建立“数据就绪门槛（Readiness Gate）”：未满足数据/服务/依赖时，页面只显示就绪检查清单。
- 所有关键指标必须带：数据来源、时间戳、口径说明（后续逐页补齐）。

### P2（体验与结构优化）

- 导航与页面分区按“业务闭环”组织：交易计划/数据/训练/系统工具分区。
- 统一页面空态与错误样式（减少重复、提高一致性）。

## 4. 工作项清单（完成状态）

### 已完成（本批次）

- [x] 删除旧的概览页（导航/默认页/代码文件）并防止旧 session 回跳。
- [x] `README.md` 统一口径：把 `dashboard.py` 描述统一为 Web UI 入口（Streamlit），去除“仪表盘”等旧称呼。
- [x] `trad_data/metadata/**/cache.json` 视为运行时缓存：从 Git 跟踪移除并加入 `.gitignore`，备份 zip 不再包含这些缓存。
- [x] Trading Plan：移除市场环境/信号的演示/模拟路径（不可用时返回空态并提示）。
- [x] System Overview：移除资源曲线/调度器/服务列表的模拟数据；改为真实服务状态优先，其余空态。
- [x] Background Service：移除 mock service manager 与示例服务列表；改为真实服务状态优先。
- [x] News/Policy Training：移除训练历史的模拟数据；改为空态提示。
- [x] Backtest Training：移除 mock portfolio 驱动的绩效指标展示；改为“无真实结果不展示”。
- [x] Alert Center：移除演示告警渲染入口；改为“未接入真实告警数据源”空态。
- [x] Stock Pool Stats：重写为仅真实数据展示（不可用时空态）。
- [x] Data Operations：导入/导出/清理/批量操作移除模拟流程；改为“未接入真实实现”的显式提示。
- [x] Catalog/数据统计：移除占位/演示数据兜底（不可用时以空态呈现）。
- [x] 移除 `zui/utils/import_fallback.py` 与 `zui/utils/mock_dependencies.py`。
- [x] UI 组件包 `zui/components/__init__.py`：移除 mock 组件回退，缺失即 fail-fast。

### 待确认/待推进（后续批次）

- [ ] 是否需要把“服务层”的 fallback（例如返回默认符号列表等）也纳入“去假数据”治理范围（这会跨层，需单独任务）。
- [ ] 统一“空态/错误”组件（避免每页各写一套提示文案）。
- [ ] 将“未接入真实实现”的操作按钮改为真实任务提交（例如接入统一下载/更新队列、导出服务）。

## 5. 验证建议（最小闭环）

- Web UI 手工验收：
  - Trading Plan：无核心服务/无市场数据时不再生成“演示信号/演示环境”。
  - Backtest Training：无回测结果时不再展示“收益/胜率”等演示指标。
  - System Overview / Background Service：不再出现伪造 CPU/内存/服务列表。
  - Stock Pool Stats：无真实股票池数据时给出空态提示；有数据时展示真实表格。
- 备份验收：
  - `python tools/create_backup_v2.py --mode code --auto` 生成 zip 后确认不包含 `trad_data/metadata/**/cache.json`。
