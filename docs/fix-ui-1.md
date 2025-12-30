# fix-ui-1.md

## 结论小结

- 目标：Web UI 禁止任何演示/模拟/硬编码“看起来像真的”系统/业务数据；数据不可用时必须显式空态/只读。
- 决策：按方案 B（最小入侵）优先把 `system_overview/background_service/system_introspection` 三类系统工具页改为“真实数据源 + 空态”，不再展示任何伪造指标。
- 状态：P0–P2（本轮范围内）已完成；Readiness Gate 不做（已显式放弃），改用轻量空态+只读提示。

## 1. 背景

- 你明确不需要任何“看起来像真的系统状态/业务指标”的页面或数据，这类内容会误导交易决策。
- 现状中存在多处演示/模拟/硬编码数据与“伪成功提示”（例如：假服务列表、假日志、假数据源连接状态、伪保存等），需要彻底清理。

## 2. 关键信息（事实）

- Web UI 启动方式：`docker-compose.yml` 通过 `streamlit run dashboard.py` 启动 UI（`dashboard.py` 是 Web UI 入口）。
- 系统工具页数据来源：
  - 系统资源：优先通过 `psutil` 采集 CPU/内存/磁盘/LoadAvg（不可用则显示 `N/A`，不做模拟兜底）。
  - 后台服务：通过 `zservices.services.background_service_manager` 的真实状态接口展示（不可用则空态）。
  - 定时任务：展示 cron 配置（配置事实）+ `data_cache/data_update_history/*.json` 落盘历史（落盘事实）。

## 3. 修订目标（P0–P2）

### P0（必须）

- 禁止：页面/组件生成或展示演示/模拟/硬编码的系统/业务指标。
- 允许：依赖缺失时显示空态（不可用原因 + 下一步指引）。
- 操作按钮：仅在真实后端能力存在时可用；否则不出现“已保存/已成功”等伪提示。

### P1（取消）

- Readiness Gate：**不做**。
  - 原因：对当前“自用炒股系统、展示够用”的目标而言复杂度偏高；且更重要的是“禁止假数据误导”。
  - 替代：统一空态/只读提示 + 明确数据来源（配置事实/落盘事实/实时采集）。

### P2（体验与结构优化）

- 导航分区中文化：按“交易/数据/训练/系统工具”分组。
- 术语弱化：不强化“仪表盘/Dashboard”概念，统一称呼为 Web UI 入口（Streamlit）与各业务页。

## 4. 工作项清单（完成状态）

### P0（必须）

- [x] `zui/pages/system_overview_page.py`：系统概览改为真实资源快照 + 服务状态 + cron 配置/任务落盘历史；缺失则空态。
- [x] `zui/pages/background_service_page.py`：后台服务页删除假服务列表/假性能曲线/假日志，改为真实状态表 + 真实操作 + 真实日志文件尾部展示。
- [x] `zui/pages/system_introspection_page.py`：系统内省页删除 AI 角色/进化能力等可能回退到硬编码的展示，改为真实运行时/服务/任务/配置事实。
- [x] `zui/pages/data_management_page_modules/config_tab_renderer.py`：删除硬编码数据源连接状态/伪保存，改为只读 SSOT 配置展示。
- [x] `zui/services/system_tools_data_service.py`：新增系统工具页数据适配器（只读、真实、无模拟兜底）。

### P2（导航与一致性）

- [x] `zui/page_factory.py`：导航分区中文化（交易/数据/训练/系统工具）。
- [x] `dashboard.py`：主入口标题统一为 “量化交易 Web UI（Streamlit）”。

## 5. 最小验证建议

- 语法闸门（无产物）：全仓 `.py` 语法检查通过。
- 质量闸门：`ruff check --select E,F,B,I,UP` + `mypy --strict .` 全绿。
- 手工验收（关键）：
  - 系统工具页不出现任何随机/固定“看起来像真的”指标。
  - 未接入真实实现的操作不出现“已保存/已成功”的伪提示。
  - 定时任务页明确区分：cron 配置（配置事实） vs 历史记录（落盘事实）。
