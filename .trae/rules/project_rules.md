环境与运行

仅容器内执行：docker compose exec app sh -lc "<cmd>"

服务：app/mongo/redis；端口 8501（Streamlit）；内网连接 mongo:27017、redis:6379。

依赖变更：先改 requirements.txt → docker compose build → docker compose up -d --no-deps app。

提供一键检查：

Lint：docker compose exec app sh -lc "ruff check --select E,F,B,I,UP"

Test：docker compose exec app sh -lc "pytest -q"

代码与提交

CI 必须为绿：Ruff（E/F/B/I/UP）、单测+三态集成测通过。

审计字段：stage=rebalance_signals，记录 before/after 与 trace_id 串联 gate_decision。

RFC 机制：涉及重命名/移动/删除文件/旧方法，或破坏向后兼容时，必须提交 RFC（变更清单/影响面/迁移与回滚/灰度计划），获批后执行。

禁止循环依赖；若存在风险，需给出替代设计并在 PR 描述说明。

信号生成与仲裁

「信号生成必须遵循固定流程（入口校验 → 再平衡 → Gate → 出口校验），不得随意变更」

「信号逻辑中仅可调整 target_position，不得修改或新增其他字段集合」

「新增依赖必须走 RFC 流程」

文档与快照

README 采用“精确旧块→新块”的最小替换（锚点=小节标题+上下特征行）；不允许“快速编辑”整段大改。
