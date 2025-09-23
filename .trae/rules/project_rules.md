环境与运行

所有命令必须在容器内执行：
docker compose exec app sh -lc "<cmd>"

服务：app / mongo / redis；Web 端口 8501。

内网连接：mongo:27017、redis:6379。

会话开始默认流程

检查 Docker Desktop 运行状态；未启动则提示用户启动。

在 g:\gp\trad 执行：

docker compose pull（可选）

docker compose build（若 requirements.txt 或 Dockerfile 更新）

docker compose up -d

依赖变更

必须修改 requirements.txt → docker compose build → docker compose up -d --no-deps app。

禁止在容器内直接 pip install 覆盖运行态。

调试与排错

必须先全局分析，后修改。

修改必须系统性完成，保持核心代码与依赖一致。

临时开关/参数不得污染生产环境。

保证所有改动向后兼容；如无法兼容 → 明确风险 + 迁移计划，经确认后执行。

语法与编码强制规则

所有源文件必须保存为 UTF-8 (无 BOM) 编码，禁止提交非 UTF-8 文件。

生成代码时禁止夹带说明文字、Markdown 符号或无关内容。

生成的代码必须在容器内执行 python -m compileall . 通过，禁止提交任何 invalid-syntax。

在提交前必须执行 ruff check --select E,F,B,I,UP 并确保无语法类错误。

若生成代码导致语法错误，必须回到 Step 4: Anti-Split 调研 和 Step 5: Contract-First，补全接口与上下文后再生成，而不是用脚本一次性修复。

invalid-syntax 修复策略

对于问题数量 少于 50 的错误类型，必须逐一手工修复，禁止使用脚本批量修复。

对于需要脚本批量修复的情况，必须遵循分批策略：

第一阶段：每批 3 个文件；若连续 3 批无新问题，则提升到第二阶段。

第二阶段：每批 8 个文件；若连续 3 批无新问题，则允许进入全量批处理。

在分批修复过程中，若发现 新问题数 > 原始问题数，必须立即停止并回退。

在进入 全量批处理前，必须生成 ZIP 备份，命名规则：
backups/fix_syntax_YYYYMMDD_HHMM_RUFF.zip

接口与跨模块一致性

所有接口、类、方法的变更，必须保证 调用方与实现方同步更新。

禁止出现“跨模块接口不一致”导致的语法错误或运行时错误。

必须先输出 I/O 对齐矩阵（输入、输出字段与类型对齐），再进入编码。

任何接口变更必须经过 Anti-Split 调研，列出所有调用点，并逐一确认修改。

检查与测试

Lint：docker compose exec app sh -lc "ruff check --select E,F,B,I,UP"

Test：docker compose exec app sh -lc "pytest -q"

CI 必须为绿。

持续集成 (CI)
- CI 文件统一为 .github/workflows/ci.yml。
- CI 定义的质量闸门（lint、mypy、pytest+coverage、契约测、E2E、变异测试、import-linter）必须全部通过，否则禁止合并。
- CI 报告 (coverage.xml、变异测试结果、E2E 日志) 必须存档到构建工件中。
- 所有提示词 (智能体、个人 ruler、项目 ruler) 必须与 CI 要求保持一致，发现偏差必须先调整 ruler 再开发。


CI 必须使用容器内执行模式 (.github/workflows/ci.yml)，所有检查均在 docker compose exec app 内运行。

代码与提交

禁止重命名/移动/删除现有文件/方法，若确需 → 提交 RFC（说明影响面、迁移与回滚计划）。

信号生成逻辑必须遵循：入口校验 → 再平衡 → Gate（PASS/WARN/BLOCK）→ 出口校验。

仅允许修改 target_position 字段，不得修改或新增其他字段集合。


测试失败处理规则
- 当测试未通过时，AI **不得直接修改生产代码**。
- 必须先执行以下判断流程：
  1. **业务语义对照**：调研相关生产文件，确认业务逻辑和功能意图；
  2. **测试期望检查**：比对测试代码是否与真实业务需求一致，判断测试是否写错或期望不合理；
  3. **差异归因**：明确是测试代码错误（期望与真实业务不符），还是生产文件实现错误（逻辑与设计不符）。
- **修复优先级**：
  - 若测试代码期望错误 → 优先修改测试文件；
  - 若生产文件逻辑确实与业务需求不符 → 才修改生产文件；
  - 不允许在未确认业务需求前直接改生产文件以“迎合测试”。
- 修改后必须重新运行测试，确认与业务需求和测试期望均一致。



审计与提交说明

审计字段：stage=rebalance_signals，记录 before/after、参数，并与 trace_id 串联 gate_decision。

提交说明必须回答“四问”：
① 是否触及契约/字段？
② 新增测试覆盖哪些？
③ 回滚路径与配置？
④ 是否影响其他链路或审计字段？

文档与任务栏

README 必须使用“精确旧块→新块”的最小替换，锚点 = 小节标题 + 上下特征行。

替换后必须全文校验：行数、目录结构、标题完整性。

每 3 小时生成一次 README 快照（分钟级文件名），保存到 docs/ 目录。

任务栏禁止重置，所有新任务必须合并进现有任务栏，并可按需求调整顺序


持续集成（CI）标准

触发：所有 push 与 pull_request。

失败即阻断合并（Blocking）：任一质量闸门失败（含阈值不足/契约测失败/循环依赖/语法类错误）禁止合并。

基本检查：

语法/规范：ruff check --select E,F,B,I,UP 0 错误；

类型：mypy --strict 0 错误；

单测：pytest -q --cov=. --cov-branch；

覆盖阈值：行≥85%；核心子包分支≥70%；

变异测试（烟斗级）：mutmut 运行并输出击杀率；若低于 60%，标红（可在早期以“警告模式”运行，2 周后转“阻断模式”）；

依赖/架构：import-linter 合同 0 违规；

契约/产物：契约测试 & E2E 通过，产物（模型/报告/指标）成功落盘或落库。

环境：CI 执行方式：
固定为容器内执行（docker compose exec app sh -lc "<cmd>"），与本地一致。
示例：docker compose up -d && docker compose exec app sh -lc "<CI cmd>"。

报告归档：覆盖率（XML/HTML）、变异测试报告、E2E 日志、契约测日志，归档到 CI 工件（Artifacts）。

测试目录与产物约定

目录：

契约测：tests/contracts/

单元/组件：tests/unit/, tests/component/

端到端：tests/e2e/test_minimal_pipeline.py（至少一条“最小闭环”金路径；可按模块增设）

契约定义：/contracts/（schema、I/O 矩阵、DTO 类型）

产物：模型/报表/指标统一落在 /artifacts/<模块>/<日期>/ 或 DB（需有审计字段与 trace_id）
