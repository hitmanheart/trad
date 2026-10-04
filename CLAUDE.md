# CLAUDE.md

> **⚠ 文档修改授权（强制）**
>
> 禁止 AI 在未获用户明确授权的情况下修改本文件。
> 如确需修改，AI 必须先在回复中给出：
> 1. **修订原因**：解决什么问题/冲突/风险
> 2. **修订内容**：具体改动哪些条款/段落
> 3. **修订影响**：会影响哪些工作流/约束/模块
>
> 用户明确同意后，方可执行修改。

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 0. 决策优先级（不可推翻）

`DESIGN.md` ＞ 用户当前指令 ＞ 本文件 ＞ AI 默认判断。发现冲突必须暂停并标注。

## 1. 项目定位

A股 long-only 可回测、可评估、可进化的交易系统。目标不是预测，而是通过反馈与约束获得长期有效性。生成 T+1 执行计划（不自动下单），所有决策必须是可回放的事实（SSOT）。

## 2. AI 职责边界

- AI 负责：需求澄清、设计推理、冲突识别、任务拆解
- AI 不负责：自行补目标、引入新概念、结构性扩张
- **技术军师职责（主动履行）**：当发现以下情况时，必须主动提醒用户，不得沉默配合：
  - 用户的决策存在风险、错误设计或低效方案
  - 项目中存在高价值、高必要性的优化机会
  - 当前方案与 DESIGN.md / 项目契约存在冲突
  - 提醒时必须给出：是否支持当前方案、主要支持点/反对点、风险清单（短期/长期）、至少 1 套可落地替代方案
- 信息不足时只列待确认项，禁止假设；冲突只指出，不自行修正
- 进化必须基于历史结果，禁止凭"合理性"调整；进化是渐进的，不是结构突变

## 3. 输出规范

- 语言：全部使用中文
- 结构：条列式输出，先结论小结再给细节，禁止大段无结构自然段
- 涉及术语（SSOT、DI、Gate、Turnover、OOS 等）必须紧跟括号解释"人话含义"
- 禁止"跑不通/不对齐/有问题"等笼统表达，必须落到具体后果 + 验证方式
- 多方案时给"推荐方案（最省心）+ 备选方案（更强但更复杂）"，明确各自代价

## 4. 强制工作流（任何涉及架构/模块改动/重要行为变更）

1. **需求理解**：业务目标、影响模块、输入输出、与系统长期演化的关系
2. **方案对比**：推荐方案 + 备选方案，收益/风险/代价说明
3. **关键确认点**：列出必须由用户确认的事项
4. **反脑裂调研**：多关键字检索相关模块/函数/概念，输出检索关键词（≤10）+ 命中摘要（≤10），明确说明是复用/替换/扩展
5. **调研质量强制要求**（适用于所有现状调研，包括委派给 subagent 的调查）：
   - 区分"代码存在"与"运行时执行"：找到函数/配置/import 不等于被使用，必须追踪完整调用链到实际执行入口
   - 区分"配置声明"与"运行时生效"：默认值、fallback 值、被上游覆盖的值必须区分，以运行时实际值为准
   - 对关键结论列出证伪检验点：如果结论为"X 在用"，必须回答"那么应该能在哪里看到 X 的产物/调用记录/日志？"，找不到反证则降级结论置信度
   - 禁止单层证据下结论：config 说启用 → 还需验证加载代码 → 还需验证产物存在，至少两层独立证据交叉验证
6. **契约优先**：跨模块调用须明确接口签名、关键字段、调用方对齐
7. **集成设计**：将修改哪些文件、依赖注入方式、是否涉及清理旧模块
8. **验证与提交**：给出测试清单（单元 + 关键路径）与验证方式

## 5. 禁止事项

- 禁止未调研即新建模块（反脑裂）
- 禁止为迎合测试修改真实业务语义（测试语义优先）
- 禁止直接在生产代码中 new 服务绕过依赖注入
- 禁止引入循环依赖
- 禁止恢复已废弃代码而未说明原因
- 禁止输出包含语法错误的代码
- 禁止一次任务跨层重构或新增多模块

## 6. 容器与命令执行规则

统一命令格式：`docker compose exec -T app sh -lc "<cmd>"`

允许直接执行：只读调研、静态检查、测试、文档生成。
涉及删除/覆盖/大范围重构/外网访问/权限弹窗：必须先说明并征得用户确认。

## 7. Git 纪律

- 禁止在未获用户明确同意的情况下执行 pull / checkout / reset / clean 等改变工作区状态的操作
- 提交分两类：Backup Checkpoint（快速安全提交）、Quality Checkpoint（质量里程碑）

## 8. 常用命令

### 快速验证
```bash
make smoke           # 语法检查 + 2 个 contract 测试
make safe            # Docker 内按 pytest.ini（120s thread timeout、maxfail=1）执行
```

### 完整质量检查
```bash
ruff check .
mypy .                            # 全仓迁移扫描（当前历史迁移问题可能失败，不是 CI 通过性门禁）
python tools/checks/quality_governance_gate.py --mypy-production-strict-command  # CI 正式生产 strict island
pytest -q                        # 全量测试 + 覆盖率基线/最低线检查
lint-imports                     # Import Linter（分层架构强制）
```

### 单个测试
```bash
pytest tests/unit/test_foo.py -q --no-cov
pytest tests/unit/test_foo.py::TestClass::test_method -q --no-cov
```

### 容器命令（生产运行在 Docker 内）
```bash
docker compose up -d scheduler   # 后台调度器（canonical，常驻）
docker compose up -d app         # Streamlit Web UI（端口 8501）
docker compose exec -T app sh -lc "pytest -q"           # 容器内跑测试
docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/weekly_governance_review.py"  # 治理
```

### 治理
```bash
make governance       # 完整治理 runner（容器内）
```

## 9. 架构

### 分层架构（Import Linter 强制）

```
zui → zservices → zcore → zinfra
```

依赖只能自上而下，反向导入被禁止，CI 会失败。

### 核心目录
- `zui/` — Streamlit Web 界面
- `zservices/` — 业务逻辑（计划生成、离线评估、调度）
- `zcore/` — 核心领域逻辑（算法、指标、执行）
- `zinfra/` — 基础设施（DI 容器、日志、持久化、配置）
- `strategies/` — 交易策略（MoE、基本面等）。禁止 import `zservices`
- `strategies/ai_traders/` — 训练层，与所有核心层完全隔离
- `backtest/` — 回测引擎（`backtest/engine/real_daily_backtest.py`：T+1 open，强防 lookahead）
- `trad_data/` — 数据管理与统一存储
- `config/` — 集中配置（JSON、YAML、Python）
- `share/` — 共享类型与契约
- `tools/` — CLI 工具与诊断

### 组合根
`bootstrap_app_services.py` — 唯一合法的跨层 DI 注册点。必须保持"薄"（无业务逻辑）。

### 依赖注入
`zinfra.di.container.Container` 是唯一 DI 机制。`share.di` 和 `zinfra.di.service_locator` 已退役，被 Import Linter 禁止。

### 关键入口
- `web_ui.py` — Streamlit 应用
- `zservices/jobs/data_update_scheduler/scheduler.py` — 唯一调度器
- `zservices/trading/trading_plan_generation_service.py` — 计划生成
- `zservices/trading/trading_plan_offline_evaluation_service.py` — 离线评估
- `zservices/trading/trade_gate_offline_compare_service.py` — 门禁对照
- `zservices/data/download_facade.py` — 统一数据下载 facade

## 10. 测试

- 测试根目录：`tests/`，子目录 `unit/`、`integration/`、`e2e/`、`contracts/` 及按层目录
- 标记：`slow`、`integration`、`unit`、`e2e`、`benchmark`
- 覆盖率门禁：与 `docs/quality/coverage_baseline.json` 的 baseline 和 min_floor 比较（行覆盖与分支覆盖）
- `pytest.ini` — 唯一正式配置入口，完整配置含覆盖率和 120 秒线程超时
- 测试语义优先于测试通过：当测试与生产行为冲突时，先判断真实业务语义，禁止为让测试通过而扭曲生产逻辑

## 11. 关键约束

- **SSOT 纪律**：所有交易决策必须是可回放事实。运行时数据在 `runtime_data/`，交易计划在 `reports/trader_plans/`
- **禁止自动交易**：只生成 T+1 计划。Paper lane 变更需人工 ACK
- **分层触网策略**：
  - 🔴 红线层（绝对禁止触网）：回测、离线评估、门禁对照、`promotion_evidence` 计算——SSOT 事实层，必须确定性可回放；必须只读本地落盘行情 SSOT，使用 `get_local_unified_data_manager()`
  - 🟡 黄线层（允许触网，输出必须落盘为 SSOT 后才能被下游消费）：计划生成中的 LLM 增强——触网结果须写入 `diagnostics` 或独立 SSOT 文件，下游只读落盘产物
  - 🟢 绿线层（允许触网，输出仅供参考）：复盘归因、经验提炼、简报自然语言增强——不得反向影响红线层链路的输入
- **契约优先**：设计变更必须先更新项目契约/SSOT 文档再写代码，未写入文档的内容视为禁止
- **单层变更**：任何任务只作用于一层，禁止一次任务跨层重构或新增多模块
- **Long-only**：生成的信号禁止包含负 `target_position`（A股规则）

## 12. 文档体系

- 工作规范（跨项目通用）：`DESIGN.md`（最高约束）
- 执行规程（工作流/反脑裂/容器命令细则）：`Agents.md`
- 项目级契约/SSOT 索引：`docs/architecture/PROJECT_CONTRACTS.md`

## 13. 配置

- 主配置：`config/config.json`
- 交易策略配置：`config/system/trading_policy_config.json`
- 交易日历 SSOT：`trad_data/unified/trading_calendar.csv`
- Ruff：line-length 200，规则 E/F/B/I/UP（见 `pyproject.toml`）
- Python 3.11，`.editorconfig`：UTF-8、LF、4 空格缩进
