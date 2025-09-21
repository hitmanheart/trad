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

代码与提交

禁止重命名/移动/删除现有文件/方法，若确需 → 提交 RFC（说明影响面、迁移与回滚计划）。

信号生成逻辑必须遵循：入口校验 → 再平衡 → Gate（PASS/WARN/BLOCK）→ 出口校验。

仅允许修改 target_position 字段，不得修改或新增其他字段集合。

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
