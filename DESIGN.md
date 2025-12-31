DESIGN.md 是当前任务的最高约束，请在其范围内进行 HIGH 模式分析



1\. 系统定位（不可推翻）



本系统是一个可回测、可评估、可进化的软件系统。

目标不是预测，而是通过 反馈与约束 获得长期有效性。



2\. AI 的职责边界



AI 负责：需求澄清、设计推理、冲突识别、任务拆解。

AI 不负责：自行补目标、引入新概念、结构性扩张。



3\. 架构总约束（省 token 核心）



系统必须分层；任何任务只作用于一层。

禁止一次任务跨层重构或新增多模块。



4\. 不确定性处理规则



信息不足时，只列待确认项；禁止假设。

冲突只指出，不自行修正。



5\. 进化与学习边界



进化必须基于历史结果；禁止凭“合理性”调整。

进化是渐进的，不是结构突变。



6\. 输出规则（强约束）



不写完整代码文件



不给背景科普



结论优先于解释



总输出 ≤ 300 行



7\. 设计变更纪律



任何新模块/规则，先改 DESIGN.md，再写代码。

未写入 DESIGN.md 的内容视为禁止。

Exception (migration shim modules)

- Allowed only to restore legacy import surfaces (e.g., old test patch paths) that block the minimal verification loop.
- Content must be thin: re-export, aliases, simple delegation; no new business rules, no silent exception swallowing.
- Must not violate Import Linter layering contracts; record each shim in the active fix document with a removal window and verification command.



8\. 决策优先级



DESIGN.md ＞ 用户当前指令 ＞ AI 默认判断。

发现冲突，必须暂停并标注。
执行规程参考：`Agents.md`（工作流/反脑裂/容器命令等细则）。



9\. 当前阶段默认目标



优先跑通最小可验证闭环，而非最优解。



10\. 使用声明（隐含 system prompt）



本文件用于固化高成本推理前提，

减少重复思考，不降低分析深度


11\. TradeGate（门禁）边界（文档约束）

TradeGate 的目标不是“预测”，而是把“是否允许交易/为何允许/证据是什么”变为可回放事实，并可被离线对照验证。

- Gate 的职责（允许）
  - 输出稳定契约的“门禁决策事实”：`trade_enabled/decision/reason/evidence/gate_version_id`；
  - 写入落盘事实（SSOT），供回放、对照、审计与后续进化使用；
  - 默认不改变生产交易行为（例如默认 PASS），直到离线对照（W10）证据充分。
- 进化路径（强约束）
  - 允许按 `gate_version_id` 演进版本：`gate_v0`（facts-only）→ `gate_v1_preview`（输出更强 evidence，但不改变行为）→ `gate_v1_governed_artifacts`（输出治理版并行产物，不破坏默认消费者）→ `gate_v1_enforce`（真正影响交易行为）。
  - 禁止“开关级回滚/开关级回灌”作为方案前提：门禁启用与回滚只能通过
    - `gate_version_id` 的版本推进/回退（代码发布级），以及
    - Git 提交回滚（默认 `git revert`）。
  - 任何会影响交易行为的 `gate_v*_enforce`，必须以“离线对照证据充分”为前置条件；否则视为违反进化边界。
  - 离线对照证据的最小交付物（强约束）：
    - 必须生成可回放的“离线对照报告”并落盘为 SSOT（例如 `runtime_data/trade_gate_offline_compare_last.json` + history）；
    - 报告只用于“人工审核与发布级决策”，禁止自动切换/自动晋升/自动启用 enforce；
    - Web/UI 只能做“提示与跳转 + 记录审核确认（ack）”，不得在 UI 内发明门禁规则或绕过发布级流程。
- 实现边界（强约束）
  - canonical 实现必须位于 `zservices`（或更下层）且遵守分层合约；`scripts/*` 只允许作为 CLI / migration shim。
  - 禁止 `zservices/*` 反向依赖 `scripts/*`（否则会引入不可控的导入面与分层污染）。
- Trader/Planner 的职责（禁止越界）
  - Trader 不得依赖“隐式门禁/口头约定”；必须以落盘事实与契约为唯一依据；
  - Planner 不得在 UI/脚本层发明新门禁规则绕开 Gate 契约。
 - 失效策略（强约束）
  - 禁止静默降级：门禁依赖缺失/导入失败必须被健康检查与测试捕获；
  - 对生产链路的影响必须可被回归验证（单测/集成/容器健康检查至少其一）。

11.2 日常闭环的“信号/计划”统一入口（强约束）

目标：把每日工作流的关键产物（signals / trading_plan）收敛到稳定契约与唯一入口，避免调度器
硬依赖某个 `strategies/*` 或 `scripts/*` 的“临时实现文件”而导致闭环不可验证、不可演进。

- 信号生成（Signals）
  - canonical：`zservices/trading/signal_generation_service.py`
  - 允许的迁移 shim：`strategies/opponent_signal_generator.py`
    - 仅允许：re-export / alias / 纯委托（不得新增业务规则、不得静默吞错）
    - 移除窗口：必须记录在当前 active fix 文档（例如 `fix-gate.md`）并给出验证命令
  - 输出契约（最小稳定口径）：CSV/DF 至少包含 `symbol` 与 `position_size`（供治理与下游
    兼容使用），其余字段可扩展但不得破坏既有字段含义。

- 交易计划生成（Trading Plan）
  - canonical：`zservices/trading/trading_plan_generation_service.py`
  - 允许的迁移 shim：`scripts/ai/generate_trading_plan_from_trader.py`
  - 禁止：`zservices/*` 反向依赖 `scripts/*`（若存在，必须迁移为 canonical 入口）
  - 输出契约（最小稳定口径）：在 `output_dir` 内生成 `trading_plan_{trader_type}.json`
    或 `trading_plan_default.json`，并保证 `trading_plan.status` 取值受控（例如 `ok` /
    `no_signals` / `risk_blocked` / `error`）。


12\. 架构契约（Import Linter）

分层与训练域边界以 Import Linter 合约为准（配置位置：`pyproject.toml` 的 `[tool.importlinter]`）。

- 必须维持的核心契约（示例）
  - `Layered Architecture`：`zui -> zservices -> zcore -> zinfra` 的依赖方向不得反向；
  - `Training Layer Boundaries`：`strategies.ai_traders` 不得依赖 `zinfra/zcore/zservices/config/trad_data/news/zui`（训练域必须通过契约/类型层协作）。
- 失效策略（强约束）
  - 禁止静默降级：`lint-imports` 返回非 0 必须被健康检查或测试捕获（fail-fast）。


13. 配置治理（运行时 SSOT，强约束）

目标：把环境差异相关的关键配置（Mongo/Redis/路径）收敛为“单一事实源”，避免硬编码散落与静默回退。

- 允许的事实源（SSOT）
  - Mongo：`zinfra.config.mongo_settings`
  - Redis：`zinfra.config.redis_settings`
  - 路径（data_dir 等）：`zinfra.config.path_settings`
- 默认策略（强约束）
  - 默认行为必须保持不变（未提供 env 时按既定默认值运行）。
  - 仅当 env 显式提供且为空串时 fail-fast（禁止“空串当未设置”的静默降级）。
  - 生产链路如依赖缺失/导入失败必须被健康检查或测试捕获（fail-fast）。
 - 治理检测（强约束）
   - 必须检测 SSOT 漂移：除上述 SSOT 模块外，不得直接读取这些关键 env（`os.getenv` / `os.environ.get`）。
   - 必须有最小金丝雀：对“SSOT fail-fast”与关键指标计算做无外部依赖自检，捕获“算错但不崩/静默降级”。


14. 组合根（Composition Root）与跨层装配（强约束）

目标：在不破坏 Import Linter 分层合约的前提下，允许“跨层依赖”的唯一合法位置，用于
DI 注册/服务装配，避免把装配逻辑散落在 zinfra/zcore/zservices 等层内导致反向依赖。

- 唯一允许位置
  - 仓库根部组合根模块：`bootstrap_app_services.py`

- 允许做的事（必须保持薄）
  - 仅做“注册/装配/委托”：
    - 向 `zinfra.di.Container` 注册实现（例如 `zoned_evolution_runner` 等）；
    - 向 `share.di.get_global_registry()` 注册服务（例如 `technical_indicators_service`）。
  - 允许 import `zservices` / `zcore` / `zinfra`，但只允许用于装配。

- 禁止做的事（硬约束）
  - 禁止在组合根里新增业务规则/策略逻辑/静默吞错；
  - 禁止在各层内部（尤其 zinfra）通过动态导入/字符串导入绕过 Import Linter，形成
    “门禁通过但代码仍可跨层”的暗门。

- 验收（必须）
  - `docker compose exec app sh -lc "cd /app && lint-imports --config pyproject.toml --debug"`


15. 文件规模治理口径（强约束）

目标：用简单且有效的方式控制超大文件带来的长期维护成本。

- 口径
  - 超大文件：文件行数 > 800 行（必须纳入治理计划）

- 治理策略（最小集合）
  - 每批次只治理 TOP5（按行数降序）；
  - 仅允许同层内拆分（不跨层迁移），保持对外行为与契约不变；
  - 任何拆分必须附带最小回归验证（至少跑一次 lint-imports + 关键路径 pytest 子集）。
