# RFC: 删除 fix-1 文档系列（fix-1.md / fix-1-1.md / fix-1-2.md）

## 背景与动因
- 现状：fix-1.md 已作为统一记录与任务栏载体；fix-1-1.md、fix-1-2.md 内容多处已并入或被 fix-1.md 取代。
- 目标：在不破坏审计与链接完整性的前提下，按阶段E执行删除，降低文档冗余与维护成本。

## 四问（提交前必答）
1) 契约/字段变更？
   - 无代码契约或字段变更；仅文档清理。I/O 与审计字段不变。
2) 新增测试覆盖？
   - 不涉及测试；删除前后不影响CI（ruff/mypy/pytest）。
3) 回滚路径与配置？
   - 备份归档：生成 /app/tools/backups/fix_1_docs_backup_YYYYMMDD_HHMM.tgz，含三文档原始内容与 trace_id。
   - 回滚步骤：如出现断链或流程异常，从备份恢复到原路径；保留 before/after 与 trace_id；复验文档索引脚本。
4) 影响其他链路或审计字段？
   - 可能影响 docs/* 内部链接、README 快照、RFC 文档引用；删除前需清理与迁移，确保无断链。

## 引用清理清单（调研结果）
- docs/readme_snapshots/README_20251111_1344.md：第22、25行引用 fix-1-1.md。
- docs/temp/README_20251111_1200.md：第22、25行引用 fix-1-1.md。
- （已删除，避免误导）原 docs/rfc/0002-ci-coverage-gate-scope-adjustment.md 曾引用 fix-1-1.md
- （已删除，避免误导）原 docs/rfc/0003-mutmut-config-alignment.md 曾引用 fix-1-1.md
- my/daiban-0.md：第69行引用 fix-1-1.md。
- my-1.md：多处引用 fix-1.md / fix-1-1.md（第36、46、55、74、81、124、147、220、266、369行）。
- docs/fixes/fix-1.md：多处自引用与对 fix-1-1.md 的工作计划（第198、890、996、1034行）。
- fix-1-1.md：第220行提及 fix-1-2.md；多段与 fix-1.md 双向引用。

## 迁移与合并策略
- 保留 fix-1.md 为唯一记录入口；fix-1-1.md 与 fix-1-2.md 的独有有效信息在删除前合并至 fix-1.md 指定章节（精确旧块→新块），并标注来源。
- 对上述引用文件：统一改为指向 fix-1.md 相关章节；保留上下文不变。

## 备份与审计
- 备份路径：/app/tools/backups/fix_1_docs_backup_YYYYMMDD_HHMM.tgz。
- 审计字段：stage=rebalance_signals；记录 before/after + 参数 + trace_id；在 docs/summary/ 或 docs/archive/ 中补充“已弃用文件索引”。

## 执行步骤与时间窗口
1) 提交并批准本RFC。
2) 完成引用清理与内容迁移；生成备份包（含 trace_id）。
3) 观察两个发布周期，确认无新增引用与无流程异常。
4) 执行删除：移除 fix-1-1.md / fix-1-2.md，保留 docs/fixes/fix-1.md 为唯一记录入口。
5) 验证与收尾：
   - 链接检查：docs/* 与 README 快照；不存在断链。
   - 审计留痕：备份在册，回滚路径可用。

## 风险评估与回滚
- 风险：断链与审计追溯困难（若未备份或未迁移）。
- 缓解：严格执行“引用清理→备份→窗口→删除”；删除后如发现问题，按备份回滚并复验。

## 完成判据
- 引用清理完成且CI文档流程不受影响；备份与审计记录在册；删除后无断链；任务栏更新为“已完成”。

## 批准与记录
- 提交人：TraeAI
- 审批人：<待确认>
- trace_id：fix_1_docs_backup_20251111_2227
- 执行时间：2025-11-11T22:27Z（详见 /app/tools/backups/fix_1_docs_backup_20251111_2227.summary.txt）
