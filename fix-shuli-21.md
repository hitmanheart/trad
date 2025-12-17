# fix-shuli-21 —— 训练层契约重构与环境配置治理实施说明

创建日期：2025-12-15
适用范围：指导后续 AI 助手在**无需重新调研**的情况下，安全完成以下改进：
- 改进点 1：环境配置治理（先落地**方案 A：关键硬编码治理**，再推进方案 B）；
- 改进点 2：训练层契约重构（`strategies.ai_traders`，长期方案，放在 A 完成后推进）。

> 所有信息基于当前代码与可复现的 lint-imports 输出 + 现有报告文件：
> - 架构报告（历史参考）：`reports/architecture/architecture_report_20251215_221213.json`
> - 技术债报告：`reports/technical_debt/technical_debt_report_20251215_221815.json`
> - 改进计划：`reports/improvement/improvement_plan_20251215_221823.json`

---

## 状态（持续更新）

> 说明：本文件分两类内容：
> - **已落地（DONE）**：可以直接按命令复现；
> - **未落地（TODO）**：只作为后续分阶段任务清单，不可直接视为已完成。

- DONE：A1 工具链可复现（`lint-imports` / `scripts/architecture_report.py --quick`）。
  - 最新 A1 架构报告：`reports/architecture/architecture_report_20251217_143034.json`
- DONE：5.1 方案 A（关键硬编码治理）已落地：Web 绑定地址/端口、Mongo URI/DB 统一入口（含 fail-fast）。
- DONE：B5 门禁收敛：`lint-imports --config pyproject.toml` 已全绿（5/5 KEPT），稳定 pytest 子集通过（25 passed，容器内挂载工作区复现）。
- TODO：5.2 统一环境配置中心（方案 B）尚未实施（需按渐进方案分批推进）。
- TODO：废弃下载器清理（`zservices/data/unified_data_downloader.py` 等）仍在“有消费者”状态，暂不允许删除（见 4.x 风险与清理策略）。
- DONE（B4 局部推进）：已切断 `strategies.ai_traders.unified_training_coordinator -> zservices` 直接导入；`trader_stable` 已改为通过 `share.interfaces` 注入新闻特征与缓存；`ai_base_trader` 已去除 `zinfra` 直连并改为注入 `IModelArtifactStore`。

## 0. A1（充分准备）现状校准与可复现命令

本阶段只做“准备工作”，不实施代码改造。准备工作必须满足两点：
1) 在容器内可复现运行 `lint-imports`；2) 能生成最新架构报告 JSON（用于评审与拆分工作项）。

### 0.1 容器内命令（推荐：docker run，避免 compose 的资源约束）

本仓库的 `docker-compose.yml` 可能包含 CPU/GPU 资源约束（例如 12 CPU、`runtime: nvidia`），在资源不足的环境会导致 `docker compose run/exec` 失败。

推荐用已存在镜像 `trad-app:latest` 直接跑工具命令（可复现、低耦合）：
- `docker run --rm -v "<repo>:/app" -w /app trad-app:latest sh -lc "lint-imports --config pyproject.toml"`
- `docker run --rm -v "<repo>:/app" -w /app trad-app:latest sh -lc "python scripts/architecture_report.py --quick --fail-on-import-violations --fail-threshold 0"`

如果你的环境能跑 `docker compose`（CPU/GPU 约束满足），也可以用：
- `docker compose exec -T app sh -lc "lint-imports --config pyproject.toml"`
- `docker compose exec -T app sh -lc "python scripts/architecture_report.py --quick --fail-on-import-violations --fail-threshold 0"`

### 0.2 当前真实架构现状（以 lint-imports 为准）

当前 `lint-imports` 结果（2025-12-17，容器内挂载工作区复现）：
- `Layered Architecture`：KEPT
- `Training Layer Boundaries`：KEPT
- 其他合约：均为 KEPT（5/5 kept, 0 broken）

最近一次 A1 生成的架构报告文件示例（历史参考）：
- `reports/architecture/architecture_report_20251217_143034.json`

0.2.1 若回归出现 BROKEN（处理准则）：
- 严格以 `lint-imports` 输出的依赖链为事实源，记录“链路 + 触发提交”，并按“单次任务只作用于一层”拆分修复。

## 1. 背景与目标

### 1.1 背景

1. Import Linter 曾显示分层架构存在破损契约（以 `lint-imports` 输出为准），当前已修复为全绿（截至 2025-12-17：5/5 KEPT）。
2. 技术债报告显示硬编码配置严重：
   - `total_hardcoded: 362`；
   - `ip_address: 5`、`port: 112`、`file_path: 236`、`url: 9`。
3. 改进目标是用**小代价**解决**结构性问题**：
   - 清晰化训练域边界，降低未来训练系统演化成本；
   - 收敛环境配置入口，避免散落硬编码导致线上环境问题。

### 1.2 目标

1. 训练层：
   - 让 `strategies.ai_traders` 只依赖 `share.types` / `share.contracts` 契约；
   - 训练与服务层之间统一通过契约（TrainingRuntime / TrainingScheduler 等）交互；
   - Import Linter 中 `Training Layer Boundaries` 合约恢复为 **KEPT**。
2. 环境配置：
   - 先将关键 IP/Host 硬编码改为配置驱动（保持完全向后兼容）；
   - 再利用已有配置系统（`config.unified_config_v2`、`zinfra.config.config_manager` 等）收敛 360+ 硬编码，形成统一“环境配置中心”。

---

## 2. 关键发现与影响范围

### 2.1 训练层契约问题

1. 当前合约以 `pyproject.toml` 的 import-linter 配置为准，核心关注点为：
   - `Training Layer Boundaries`（forbidden）：限制 `strategies.ai_traders` 不能依赖 `zinfra/zcore/zservices/config/trad_data/news/zui`；
   - `Layered Architecture`（layers）：限制 `zinfra` 不得反向依赖 `zcore/zservices`，`zcore` 不得依赖 `zservices`。
2. 典型违规点（基于报告与代码）：
   - `strategies/ai_traders/unified_training_coordinator.py:16`
     - 直接依赖：`from zservices.jobs.data_update_scheduler import TaskPriority`
     - 传递依赖（示例）：`zservices.jobs.data_update_scheduler.scheduler -> config`（以 `lint-imports` 依赖链为准）
   - `strategies/ai_traders/trader_stable.py:13`
     - 直接依赖：`from config import get_config`
     - 直接依赖：`from news...`、`from trad_data...`、`from zinfra...`（见同文件顶部 import）
   - `strategies/ai_traders/role_training_engines.py:29-31`
     - 直接依赖：`zcore.rules.governance.service_base`、`zinfra.base.audit`、`zinfra.persistence.*`
3. 训练域关键文件：
   - 抽象与基类：
     - `strategies/ai_traders/unified_training_engine.py:1-904`
     - `strategies/ai_traders/ai_base_trader.py:28-412`（`TrainingConfig`、`TrainingResult` 等）
   - 角色引擎与门面：
     - `strategies/ai_traders/role_training_engines.py:1-25`
     - `strategies/ai_traders/role_training_engines_modules/*.py`
   - 协调与运行时：
     - `strategies/ai_traders/unified_training_coordinator.py:1-26`
     - `zservices/training/training_service.py:1-260`
     - `zservices/training/__init__.py:1-38`（注意：当前可能存在导入缺失模块的问题，需先修复）
   - 评估与进化：
     - `strategies/training_evaluator_selector.py:1-23`
     - `strategies/ai_traders/unified_training_evaluator.py:96-109`

### 2.2 环境配置与硬编码问题

1. 技术债报告中硬编码配置统计：
   - `total_hardcoded: 362`；
   - `ip_address: 5`、`port: 112`、`file_path: 236`、`url: 9`。
2. 与本次改造强相关的 IP/Host 硬编码：
   - Web 服务地址：
     - `app.py:30` —— `"--server.address=0.0.0.0",`
   - Mongo 连接默认值：
     - `zservices/jobs/task_queue_manager.py:1-52`：
       - 构造函数默认：`mongo_uri: str = "mongodb://mongo:27017"`；
       - 现已支持通过环境变量/统一配置覆盖（见 5.1.3）。
3. 现有配置基础设施：
   - 统一配置 v2：`config/unified_config_v2.py:789-897`（包含 `get_unified_config`、`get_mongodb_config` 等）；
   - 配置接口：`zinfra/config/config_manager.py:1-85`（`IConfigManager`）；
   - 全局应用配置：`zinfra/config/app_config_manager.py:1-297`、`zinfra/config/application_config.py:534-565`（`api.host` / `api.port` 等）。

---

## 3. 通用实施约束（所有步骤必须遵守）

1. 所有命令必须在容器内执行：
   - 推荐：`docker run --rm -v "<repo>:/app" -w /app trad-app:latest sh -lc "<cmd>"`；
   - 或：`docker compose exec -T app sh -lc "<cmd>"`（前提：compose 资源约束满足）。
2. 禁止脑裂开发：
   - 不得在未查找现有实现的前提下新建“平行能力”；
   - 任何新契约 / 新接口必须先确认项目中不存在等价功能。
3. 禁止脚本全量自动修复：
   - 不使用自行编写的批量替换脚本；
   - 允许在必要时使用 `ruff --fix`，但禁止 `--unsafe-fixes`。
4. 禁止通过新增长期适配器掩盖重构：
   - 可在迁移期使用临时适配器，但需在文档中标记，并计划清理；
   - 优先直接改造到目标结构。
5. 测试失败时不得“迎合测试”修改生产代码：
   - 需先对业务语义 / 契约进行比对，再决定改测试还是改生产逻辑。

---

## 4. 改进点 1 —— 训练层契约重构（方案 B）

> 业务目标（不可偏离）：让 Import Linter 合约 `Training Layer Boundaries` 从 **BROKEN -> KEPT**，并形成长期可演进的“训练域契约”。
>
> 长期形态（End State）：
> - `strategies.ai_traders` 只依赖：stdlib + `share.types/share.contracts/share.interfaces` + `strategies.ai_traders` 自身子模块；
> - `strategies.ai_traders` **不再**通过任何直接/间接链路依赖：`zui/zservices/zcore/zinfra/config/trad_data/news`（以 `lint-imports` 依赖图为准）；
> - 一切外部依赖（数据、缓存、配置、审计、评估、持久化、新闻特征等）通过 `share` 契约注入，训练域自身无 I/O（尤其禁止 import 顶层 I/O）。

### 4.0 分阶段执行策略（必须）

> 约束：遵守 `DESIGN.md` 的“系统必须分层；任何任务只作用于一层”。因此本章必须拆分为多次小变更，每次只改一个根包（或只改 tests）。
>
> 关键现实校准（本方案以此为准，避免“按文档找不到文件/引入平行能力”）：
> 1. 当前仓库中 **不存在** `zservices/training/trader_training_runtime.py`；`zservices/training/` 目录仅包含 `training_service.py` 与 `__init__.py`。
> 2. `zservices/training/__init__.py` 当前导出了多个不存在的模块（例如 `training_orchestrator`），这会导致 `import zservices.training` 直接失败，必须作为 B2 的前置修复项。
> 3. `share/contracts/training_contracts.py` 当前仍依赖 `zinfra.base.audit.generate_trace_id`（这会让训练域“依赖 share”时通过传递依赖触发 `zinfra` 违规），必须在 B1 先纯净化。
> 4. 训练域中存在多套 “TrainingConfig/TrainingResult/TrainingMode” 定义（`share`、`strategies.ai_traders.ai_base_trader`、`strategies.ai_traders.unified_training_engine` 等），若不先做“统一口径”，后续很容易引入新的平行契约。
> 5. `mypy --strict .` 并非当前项目既定门禁（`pyproject.toml` 未启用 strict），本方案不把“全仓 strict”当作验收条件，避免目标漂移。

### 4.0.0 实施者须知（省 token / 可直接照做）

1. **单次变更只改一个根包**：`share/` 或 `zinfra/` 或 `zservices/` 或 `strategies/` 或 `tests/`（严格遵守 `DESIGN.md`）。
2. **以 `lint-imports` 依赖图为唯一事实源**：不要只改“看起来违规的 import 行”，必须断开报告中的依赖链。
3. **禁止引入平行契约/平行训练配置**：新增任何接口/类型前先 `rg` 全仓确认无等价能力；如需新增，必须先按 `DESIGN.md` 更新设计约束，再写代码。
4. **每个阶段结束必须验收（容器内）**：
   - `docker run --rm -v "<repo>:/app" -w /app trad-app:latest sh -lc "lint-imports --config pyproject.toml"`
   - `docker run --rm -v "<repo>:/app" -w /app trad-app:latest sh -lc "pytest --no-cov -q"`
5. **最终验收标准**：`Training Layer Boundaries KEPT`，且违规数不反弹（禁止“局部修复引入新的传递依赖”）。

- B0（基线与证据）：只生成报告/清单，不改代码。
- B1（Share 契约与类型统一）：只改 `share.types/share.contracts/share.interfaces`，不改训练域与服务实现。
- B2（服务实现与装配）：只改 `zservices`/`zinfra`（实现/注册 share 契约），不改训练域代码。
- B3（消费者先行）：只改调用方（如 `traders/`、CLI/UI），先把依赖注入链路打通，保持运行行为不变。
- B4（Training Domain 改造）：只改 `strategies.ai_traders`，把跨层依赖替换为契约/注入，彻底清除 forbidden 依赖图。
- B5（门禁收敛）：只做“lint-imports + tests”收敛，确保 `Training Layer Boundaries` 由 BROKEN -> KEPT，并且违规数不反弹。

### 4.0.1 风险与止损线（重点关注）

- 风险 1（跨层耦合反弹）：训练域通过“多跳依赖”重新进入 `zservices/zinfra/config/trad_data/news`。
  - 止损线：每完成一阶段都必须跑 `lint-imports`，违规数不得回升。
- 风险 2（导入副作用/启动路径变化）：为修复依赖而引入新的 import 时序，导致运行时提前连接外部服务或启动失败。
  - 止损线：禁止在模块 import 顶层做 I/O；只允许在显式初始化/调用时连接外部依赖。
- 风险 3（“废弃模块”仍有消费者）：直接删除会导致生产/测试链路崩溃。
  - 止损线：删除前必须满足“全仓无引用 + 关键测试通过”，否则只允许继续保留并标记为 TODO。

### 4.1 阶段 1：Anti-Split 调研

**步骤 4.1.0：从基线报告提取现状（必须作为起点）**

已生成的基线报告（历史参考）：
- `reports/architecture/architecture_report_20251217_143034.json`

当前 `Training Layer Boundaries` 相关状态：
- 目前无违规（KEPT）；若后续回归出现 BROKEN，以最新 `lint-imports` 输出为准记录链路。

重要说明：Import Linter 统计的是 **依赖图**（含多跳/传递依赖），因此后续每个工作项必须以“断开依赖图中的某一条边/某一条高扇出链路”为验收点，而不是只改“直接 import 行”。

**步骤 4.1.1：更新并检查架构报告**

1. 在容器内执行：
   - `python scripts/architecture_report.py --quick --fail-on-import-violations --fail-threshold 0`；
2. 打开最新的 `reports/architecture/architecture_report_*.json`，确认：
   - 合约状态与预期一致（当前预期：`Training Layer Boundaries` 与 `Layered Architecture` 均为 KEPT）；
   - 若出现 broken，记录所有违反合约的依赖链（文件路径 + 行号 + 传递链路）。

**步骤 4.1.2：梳理训练域入口与边界**

1. 重点阅读以下文件，记录职责：
   - `strategies/ai_traders/unified_training_engine.py` —— 统一训练引擎抽象；
   - `strategies/ai_traders/ai_base_trader.py` —— 统一训练配置/结果封装；
   - `strategies/ai_traders/unified_training_coordinator.py` —— 训练任务协调与调度；
   - `zservices/training/training_service.py` —— 训练服务（当前仅存的 zservices.training 实现文件）；
   - `strategies/training_evaluator_selector.py`、`strategies/ai_traders/unified_training_evaluator.py` —— 评估路径。
2. 输出一份简单表格（本地记录即可）：
   - 列：模块、角色（发起/协调/执行/评估）、向外依赖的模块列表。

**步骤 4.1.3：列出所有跨层依赖**

1. 在 `strategies/ai_traders` 目录中搜索以下关键词：`config`, `zservices`, `zcore`, `zinfra`；
2. 对每条 import 记录：
   - 调用方文件与行号（例如 `strategies/ai_traders/unified_training_coordinator.py:1-26`）；
   - 被依赖方模块（例如 `zservices.jobs.data_update_scheduler.TaskPriority`）；
   - 使用场景（简要说明：调度优先级、路径计算、日志等）。
3. 将依赖按类型归类：
   - 类型/契约依赖（适合下沉到 `share.types` / `share.contracts`）；
   - 服务实现依赖（应由 `zservices` 实现契约）；
   - 配置/路径依赖（应通过统一配置系统处理）。

### 4.2 阶段 2：训练域契约设计（Contract-First）

> 本阶段的核心不是“发明新类型”，而是 **统一口径 + 去平行能力**：
> - 优先复用已有：`share/types/training_types.py`、`share/contracts/training_contracts.py`、`share/contracts/training_orchestrator_schema.py`；
> - 只有在确认“仓库不存在等价契约”时，才允许新增（并先更新 `DESIGN.md` 的约束条款）。

**步骤 4.2.1：确定并固化“唯一契约口径”（必须写死，不留决策项）**

1. 唯一枚举/类型来源：
   - 训练枚举：`share/types/training_types.py`（`TrainingMode/TrainingStatus/ModelType/TrainingTask*`）
2. 唯一训练 I/O 契约来源：
   - 训练参数与结果：`share/contracts/training_contracts.py`（`TrainingConfig/TrainingResult`）
   - 编排与调度：`share/contracts/training_orchestrator_schema.py`（`TrainingTaskConfig/TrainingTaskResult/TrainingOrchestratorInterface`）
3. 唯一 trace_id 来源：
   - `share/utils/trace_utils.generate_trace_id`（禁止 `share.*` 与 `strategies.ai_traders.*` 依赖 `zinfra.base.audit`）

**步骤 4.2.2：补齐训练域“外部依赖接口”（Share-only）**

> 目标：把训练域对 `config/news/trad_data/zinfra/zcore/zservices` 的“需要”改为对 `share.interfaces` 的“依赖”，并确保这些接口不导入任何下游实现。

最小接口集合（本方案固定，不新增决策项）：
1. 配置：复用 `share/interfaces/i_config_manager.py:IConfigManager`
2. 缓存：复用 `share/interfaces/i_cache_manager.py:ICacheManager`
3. 数据：复用 `share/interfaces/i_data_access_facade.py:IDataAccessFacade`（训练域统一通过门面获取股票/指标/财务等）
4. 新闻特征：新增 `share/interfaces/i_news_feature_provider.py:INewsFeatureProvider`（仅定义协议，不引入 `news` 具体实现）
   - `get_news_policy_impact(symbol: str, start_date: str, end_date: str) -> dict[str, dict[str, float]]`
     - 返回示例：`{"YYYY-MM-DD": {"news_impact": 0.1, "policy_impact": -0.2}}`
5. 模型持久化：新增 `share/interfaces/i_model_artifact_store.py:IModelArtifactStore`（避免训练域依赖 `zinfra.persistence.*`）
   - `save_model(*, model_key: str, model_obj: object, metadata: dict[str, object] | None = None) -> str`
   - `load_model(*, artifact_id: str) -> object`
   - `list_models(*, prefix: str | None = None) -> list[dict[str, object]]`
6. 评估：新增 `share/interfaces/i_model_evaluator.py:IModelEvaluator`（输入输出使用 `share/contracts/evaluation_contracts.py`）
   - `evaluate(*, config: EvaluationConfig, model_obj: object, trace_id: str | None = None) -> EvaluationResult`

**步骤 4.2.3：I/O 矩阵对齐（文档输出，必须产出）**

1. 固化 3 张表（建议写入 `reports/improvement/`，或作为本文件附录）：
   - 训练输入：`TrainingConfig` 字段与默认值策略（向后兼容：新增字段 + 默认值）
   - 训练输出：`TrainingResult` 字段与错误语义（fail-fast vs recoverable）
   - 外部依赖：每个 `share.interfaces.*` 的调用点清单（文件+行号+用途）
2. 对照现有实现时，**以现存文件为准**：
   - `zservices/training/training_service.py`（当前 zservices.training 的唯一实现文件）
   - `strategies/ai_traders/*`（训练域当前实现）

### 4.3 阶段 3：服务 / 核心层实现契约

**步骤 4.3.1：修复 zservices.training 包级门面（必须先做）**

1. 打开 `zservices/training/__init__.py`，删除/改写对不存在模块的导入（例如 `training_orchestrator`）。
2. 保留并明确当前真实导出（至少包含 `TrainingService/TrainingRequest/TrainingResponse`，以文件 `zservices/training/training_service.py` 为准）。
3. 验收：`python -c "import zservices.training"` 通过（不触发外部连接/副作用）。

**步骤 4.3.2：通过 DI 暴露训练能力**

1. 打开 `zinfra/app_config.py`（或当前 DI 容器配置入口）：
   - 找到其他服务的注册模式，遵循相同风格；
2. 注册 `TrainingRuntime` 的实现：
    - 例如使用字符串接口名（遵守项目“通过字符串避免直接导入实现”的约定）；
    - 注入方式与其他服务保持一致，避免引入新的 DI 反模式。

### 4.4 阶段 4：消费者先行（先打通注入链路）

> 原则：先让调用方（CLI/UI/TraderManager 等）能注入依赖，再改训练域删依赖，避免“训练域删 import -> 运行立刻炸”。

**步骤 4.4.1：为现有调用方补齐依赖注入参数（不改训练域实现）**

1. 以 `traders/trader_manager.py` 为样板，逐步改造调用路径：
   - 通过 `zinfra.app_config.initialize_app(...)` 初始化容器，并从容器 resolve：
     - `IConfigManager/ICacheManager/IDataAccessFacade/INewsFeatureProvider/IModelArtifactStore/IModelEvaluator`
   - 构造 Trader/TrainingEngine 时显式传入（保持现有行为不变：默认实现由服务层提供）
2. 验收：原有启动/关键 smoke 流程可运行（至少不在 import 阶段失败）。

### 4.5 阶段 5：训练域改造（只改 strategies.ai_traders）

> 本阶段目标：把训练域中所有 forbidden 依赖图切断，达到 `Training Layer Boundaries` **KEPT**。

**步骤 4.5.1：优先处理“高扇出、低风险”的依赖（建议顺序固定）**

1. 打开 `strategies/ai_traders/unified_training_coordinator.py:1-26`：
   - 清除 `from zservices.jobs.data_update_scheduler import TaskPriority`；
   - 将优先级统一改为 `share.types.training_types.TrainingTaskPriority`（必要时做映射，不再依赖 zservices 的 TaskPriority）。
2. 清除训练域对审计/日志的跨层依赖：
   - 禁止 `from zinfra.base.audit import generate_trace_id`，统一改为 `from share.utils import generate_trace_id`；
   - 禁止 `from zinfra.logging.log_config import get_logger`，统一改为 stdlib `logging.getLogger`。
3. 清除训练域对治理/服务基类的跨层依赖：
   - 禁止 `from zcore.rules.governance.service_base import ServiceGovernanceBase`；
   - 训练域如需生命周期/健康检查，只允许使用 stdlib + `share.types` 的数据结构表达“状态”，具体治理逻辑放到 `zservices` 实现。

**步骤 4.5.2：逐文件清除 forbidden 依赖（以架构报告清单为准）**

对每个被 import-linter 点名的模块（例如 `strategies/ai_traders/trader_stable.py`、`strategies/ai_traders/ai_base_trader.py`、`strategies/ai_traders/unified_training_engine.py`、`strategies/ai_traders/unified_training_evaluator.py`、`strategies/ai_traders/role_training_engines.py` 等），逐条执行以下固定动作：
1. 识别 forbidden 依赖的“真正需求”（配置/缓存/数据/评估/审计/持久化/调度）。
2. 将需求替换为 `share.interfaces` 依赖（参数注入），并删除对 forbidden 根包的 import。
   - 特别禁止：`zcore.evaluation.*`（训练域只持有 `IModelEvaluator`，由服务层实现评估）。
3. 若发现“传递依赖”来自 `strategies.*` 其他模块（例如 `strategies.fundamental_analyzer -> trad_data -> config`），则：
   - 禁止在训练域继续 import 该模块；
   - 将其抽象为 share 契约，并由服务层实现后注入（不要把实现留在训练域）。

### 4.6 阶段 6：验证与 Import Linter 收敛（门禁）

**步骤 4.6.1：基础验证（与当前项目约束对齐）**

1. 语法检查：`python -m compileall .`
2. 质量闸门（与项目配置一致）：`ruff check --select E,F,B,I,UP`
3. 类型检查（不引入 strict 新门槛）：`mypy .`
4. 测试：
   - 快速回归（避免默认 coverage 成本）：`pytest --no-cov -q`
   - 如 CI 要求覆盖率，再跑：`pytest -q --cov=. --cov-branch`

**步骤 4.6.2：Import Linter 验证训练合约（必须 fail-fast）**

1. 再次执行架构报告生成脚本：
   - `python scripts/architecture_report.py --quick --fail-on-import-violations --fail-threshold 0`；
2. 打开最新架构报告，确认：
   - 合约 `Training Layer Boundaries` 状态为 **KEPT**；
   - 不再有新的反向依赖或循环依赖产生。

### 4.7 废弃模块清理（安全删除 + 同步测试）

当前仓库存在“已标记废弃但仍有消费者/测试覆盖”的模块，**暂不允许直接删除**：
- `zservices/data/unified_data_downloader.py`（已标记 DEPRECATED，仍被多处测试与治理适配器引用）
- `zservices/data/data_download_service_impl.py`（已标记 DEPRECATED，仍可能被旧路径使用）

清理工作项（必须满足前置条件才可执行）：
- CLEANUP-1（消灭消费者）：将所有调用方迁移到 `zservices.data.download_facade` 或 `zservices.data.unified_download_service`（以现状为准，不新增平行实现）。
- CLEANUP-2（全仓无引用验证）：`git grep -n "unified_data_downloader" -- .` 必须无代码引用（docs/历史记录可保留）。
- CLEANUP-3（同步测试）：删除/迁移对应 contract/unit/integration tests，确保核心回归通过。
- CLEANUP-4（安全删除）：`git rm zservices/data/unified_data_downloader.py` 等，并在同一变更中更新 README/治理配置（仅删除“已无消费者”的条目）。

---

## 5. 改进点 2 —— 环境配置治理（先 A 后 B）

### 5.1 方案 A：关键硬编码治理（小步快跑）

> 目标：在保持行为完全不变的前提下，将关键 IP/Host 硬编码改为配置驱动，为后续统一配置中心打样。

#### 5.1.1 调研与确认

1. 打开技术债报告 `technical_debt_report_20251215_221815.json`：
   - 记录所有 `ip_address`、`port` 类型的样例；
2. 针对本次重点对象：
   - Web 服务地址：`app.py:30`；
   - Mongo 回退地址：`zservices/jobs/task_queue_manager.py:1-52`；
   - 确认这些硬编码的真实业务目的（如：便于本地开发、兼容旧环境等）。

#### 5.1.2 app.py：Web 服务地址配置化

1. 打开 `app.py`，找到包含 `"--server.address=0.0.0.0"` 的位置（约在第 30 行）：
   - 确认这是 Streamlit 或 Web 服务绑定地址参数。
2. 设计配置来源：
   - 本阶段采用环境变量（最小入侵、可复现、无需引入新配置中心）：
     - `TRAD_WEB_ADDRESS`（默认 `0.0.0.0`）
     - `TRAD_WEB_PORT`（默认 `8501`）
3. 修改逻辑（保持向后兼容）：
   - 读取环境变量：若不存在，则使用默认值；
   - 如环境变量存在但非法（空串/非数字端口），必须 fail-fast（直接报错退出）。
4. 手工验证：
   - 本地/容器内启动 Web，确认访问行为与之前一致；
   - 修改配置为 `127.0.0.1`，确认绑定地址变化正确。

#### 5.1.3 task_queue_manager：Mongo 连接配置化（保持默认不变）

1. 打开 `zservices/jobs/task_queue_manager.py`：
   - 确认历史默认值为 `mongodb://mongo:27017`（本阶段保持该默认行为不变）。
2. 新增配置来源（优先级高 -> 低）：
    - 显式参数：`TaskQueueManager(mongo_uri=..., db_name=...)`
    - 环境变量：
      - `TRAD_MONGO_URI`（或 `MONGODB_URI`/`MONGO_URI`）
      - `TRAD_MONGO_DB_NAME`（或 `MONGODB_DATABASE`/`MONGO_DB_NAME`）
    - 统一配置（如可用）：`config.unified_config_v2.get_mongodb_config()`
    - 默认值：`mongodb://mongo:27017` + `trad_test`
3. fail-fast 规则：
   - 若 Mongo 环境变量被设置但为空串，必须直接抛错（避免“静默回退”导致问题被隐藏）。
4. 验证：
   - 跑单测：`pytest -q tests/zservices/jobs/test_task_queue_manager_config.py`
   - 容器内 smoke：导入 `zservices.jobs.task_queue_manager` 不应触发真实连接（只在实例化时才连接）。

#### 5.1.4 核心链路 Mongo 连接收敛（运行时优先）

> 目标：把运行时核心链路中散落的 `mongodb://mongo:27017` 收敛到同一套 env/config 入口，默认行为不变；但当 env 被显式设置且为空串时必须 fail-fast。

统一入口（推荐优先级高 -> 低）：
- 环境变量：
  - `TRAD_MONGO_URI`（或 `MONGODB_URI`/`MONGO_URI`）
  - `TRAD_MONGO_DB_NAME`（或 `MONGODB_DATABASE`/`MONGO_DB_NAME`）
- 统一配置（如模块已接入）：`config.unified_config_v2.get_mongodb_config()`
- 旧默认值：`mongodb://mongo:27017`

实现位置（统一 env 解析工具）：
- `zinfra/config/mongo_settings.py`

本阶段已覆盖的核心模块（示例）：
- `zapi/adapters/mongo_persistence.py`：API 持久化适配器连接串不再写死；
- `zinfra/persistence/model_persistence_factory.py` / `zinfra/persistence/mongodb_model_persistence.py`：模型持久化链路支持 `TRAD_MONGO_URI/TRAD_MONGO_DB_NAME`；
- `zservices/data/data_operation_service.py`：操作审计日志读取改为 env 可控（空串 fail-fast）；
- `trad_data/data_cache.py`：MongoCache 默认 URI/DB 支持 env 覆盖（空串 fail-fast）；
- `zservices/data/data_download_service_impl.py`（legacy）：Mongo URI 支持 env 覆盖（空串 fail-fast）。
- `zui/pages/opponent_analyzer_dashboard.py`：运行时 UI 面板连接串/DB 改为 env 可控（空串 fail-fast）。
- `tests/test_container_manager.py`：测试容器管理器读取 `TRAD_MONGO_URI` 覆盖默认连接，便于在不同环境复用测试。

### 5.2 方案 B：统一环境配置中心（渐进演进）

> 目标：将 360+ 处硬编码配置分批迁移到统一配置体系中，建立可演化的“环境配置中心”。

#### 5.2.1 硬编码全量调研（Anti-Split）

1. 重新生成技术债报告：
   - 当前仓库未发现 `scripts/technical_debt_analyzer.py`，因此“重新生成”这一步暂不可复现；
   - 现阶段以 `reports/technical_debt/technical_debt_report_*.json` 为准继续推进方案 A；
   - 如后续必须补齐“技术债报告生成脚本”，建议单独建任务（避免在本次 A 中引入新工具链/新规则扩张）。
2. 打开最新 `technical_debt_report_*.json`，导出 `hardcoded_configs.samples` 中所有样本：
   - 注意：`samples` 是“代表性样本”，不是 360+ 的全量明细；
   - 用 `by_type`（ip_address/file_path/port/url）把样本分组；
   - 对同一模块内多处类似硬编码进行聚合（避免逐点零散处理）；
   - 若需要做某一类的“全量点位”治理：用 `rg` 在目标目录内按关键词搜索（作为实施阶段的输入）。
3. 在本地建立一个“硬编码治理清单”（不必提交）：
   - 列：模块、类型、样例、建议配置键、优先级（高/中/低）。

#### 5.2.0 渐进实施策略（必须）

> 原则：只做“同类项收敛”，不要一次性全量替换。每批次必须有可复现验收（单测/脚本/容器内命令至少其一）。

- C0（已完成）：Mongo 配置入口收敛（运行时 + UI + tests）
  - 统一 env 解析工具：`zinfra/config/mongo_settings.py`
- C1（下一批：网络/端口类）：把运行时核心链路的 host/port/url 类硬编码收敛到 env/统一配置（先挑 3–5 个点，跑通回归再扩）
- C2（路径类）：把部署相关路径（data_dir/model_dir/runtime_dir 等）收敛到统一入口，避免散落 `./data`/绝对路径
- C3（低风险散点）：再处理 scripts/工具类（本任务默认不做，避免扩散）

#### 5.2.2 统一配置 Schema 设计

1. 以现有统一配置 v2 为中心：
   - 打开 `config/unified_config_v2.py:789-897`；
   - 确认已有的数据库 / 数据源 / API / 监控等配置结构。
2. 基于硬编码清单，为每类配置定义统一键空间，例如：
   - `network.web_server.host` / `network.web_server.port`；
   - `network.mongodb.host` / `network.mongodb.port` / `network.mongodb.database`；
   - `monitoring.metrics.port` 等。
3. 在不破坏现有配置读取方式的前提下：
   - 为这些键提供默认值（向后兼容）；
   - 在统一配置管理器中增加便捷访问函数（如有需要）。

#### 5.2.3 分批迁移策略

1. 按优先级分批：
   - 第一批：网络相关（IP/port/URL），优先与环境差异有关的配置；
   - 第二批：文件路径（file_path），先处理与部署/数据目录强相关的路径；
   - 第三批：低风险脚本和工具类硬编码。
2. 每一批次的具体步骤：
   - 在对应模块中：
     - 将硬编码替换为通过统一配置获取的值；
     - 保留默认配置以保证行为不变；
   - 运行 `python -m compileall .` 与基础测试，确保无语法/基本逻辑错误；
   - 执行必要的集成测试（如相关模块已有 tests）。
3. 严格禁止一次性“全量替换所有 360+ 硬编码”：
   - 每次只治理一小批次，并在 CI 通过后再继续下一批；
   - 发现问题时，优先回滚到上一稳定批次。

#### 5.2.4 验证与文档

1. 每轮批次结束后：
   - 更新技术债报告，确认 `hardcoded_configs.total_hardcoded` 数量下降；
   - 记录本批次治理的模块与配置键，对后续调试提供依据。
2. 在 README 或内部设计文档中补充“环境配置中心使用规范”（仅在用户明确允许修改文档时进行）。

---

## 6. 验证与验收清单

任何 AI 助手在完成上述改动后，必须按以下顺序完成验证：

> 统一执行器（两种选一）：
> - 推荐：`docker run --rm -v "<repo>:/app" -w /app trad-app:latest sh -lc "<cmd>"`
> - 或：`docker compose exec -T app sh -lc "<cmd>"`（前提：compose 资源约束满足）

1. **语法与静态检查**：
   - `python -m compileall .`；
   - `ruff check --select E,F,B,I,UP`；
   - `mypy --strict .`（可选：非既定门禁时不作为验收条件）。
2. **测试与覆盖率**：
   - 快速回归（推荐，避免默认 `pytest.ini` 的 `--cov` 大量写入/耗时）：`pytest --no-cov -q`；
   - 稳定子集（已验证）：`pytest --no-cov -q -p no:cacheprovider tests/zinfra/config/test_mongo_settings.py tests/zservices/jobs/test_task_queue_manager_config.py tests/contracts/test_training_contracts.py`；
   - 全量覆盖率（可选，成本高）：`pytest -q --cov=. --cov-branch`；
   - 覆盖率阈值按项目约束执行（如有门槛）。
3. **架构与技术债回归**：
   - 架构（必须 fail-fast）：
     - `lint-imports`（要求退出码为 0）；
     - `python scripts/architecture_report.py --quick --fail-on-import-violations --fail-threshold 0`（会产出 `reports/architecture/architecture_report_*.json`）；
   - 技术债：
     - 使用 `reports/technical_debt/technical_debt_report_*.json` 做回归对比（当前缺少可复现生成脚本）；
   - 确认：
     - `Training Layer Boundaries` 合约为 **KEPT**；
     - `hardcoded_configs.total_hardcoded` 数量合理下降（不追求一次清零）。
4. **回滚路径检查**：
   - 所有关键改动点需保留“将配置改回默认值”即可回到旧行为的能力；
   - 如引入新的契约/接口，需确保删除新代码或恢复旧 import 即可回滚。

只要严格按照本文件步骤执行，并在每个阶段完成对应验证，就可以在不重新全局调研的前提下，安全完成 fix-shuli-21 的全部工作内容，同时有效避免脑裂开发。
