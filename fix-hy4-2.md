# G:/gp/trad 项目评审 v4（2026-11-18）

- 锚点：`HEAD = 39da9dee7`（2026-11-18 18:44:21，`feat: switch trend formal observation to v14 execution quantity with v11 rollback`），父提交 `5c855f5cc`，工作区干净。
- 本次变化：39 个文件，**+1145 / -3089 行**（净减约 1944 行），是自 v1 以来第一次"减法大于加法"的提交。
- 方法：只读静态审查；逐条验证 v3 问题、重跑基线、分析 commit diff 与关键调用链。未运行 pytest / 训练 / 回测 / Docker 构建。

## 一、结论先行

| 维度   | v3 | v4    | 说明                             |
| ---- | -- | ----- | ------------------------------ |
| 设计思路 | 8  | **8** | 治理纪律仍在，本次按"先契约后代码"执行           |
| 设计水平 | 7  | **7** | CI/仓库卫生改善；schema 双语义未消除        |
| 代码实现 | 6  | **6** | 死代码与巨型文件未清理；E2E 从"假通过"改为"诚实跳过" |
| 业务能力 | 6  | **6** | trend v14 已声明切换但尚未发布，生产仍 v11   |

面向用户诉求的专项评价：

| 目标    | 当前分      | 判断                                                                                             |
| ----- | -------- | ---------------------------------------------------------------------------------------------- |
| 长期可持续 | 7/10     | 契约、回滚、归档意识强；但"声明"与"发布态"混在一起                                                                    |
| 简洁    | **5/10** | 2181 个 py / 82.3 万行、41 份架构文档、多套并行加载器/评估器；本次虽净减 1944 行，但主要来自删一份大文档                              |
| 可维护   | 6/10     | 有 SSOT 与门禁，但组合根 57 处延迟 import、死代码占位、巨型文件让改动成本高                                                 |
| 逻辑清晰  | 6/10     | 同一 schema 在 per-trader 表是 formal、全局 lifecycle 表是 candidate；同一函数靠 `allow_formal_rollback` 给两个答案 |

**一句话**：这次提交把"仓库卫生"和"门禁诚实度"明显往前推了一步，但**简洁性与语义单一性**仍是最值得投入的方向。下一步不应再新增治理文档或字段，而应**删掉 4 处死代码、合并 2 套双语义、把 E2E 缺口补齐或明确关掉**。

## 二、v3 问题修复核验

| v3 问题                                              | v4 状态          | 证据与剩余风险                                                                                                                                                                                          |
| -------------------------------------------------- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 三个 CI 工作流用默认 compose、缺 `.env`、无 scheduler 镜像来源     | **已修复**        | 四个工作流全部切 `docker-compose.test.yml`（`encoding-check.yml:13` 等），test compose 无 `env_file`、app-test 本地 build；触发分支已含 `master`（`ci.yml:5,8` 等）。剩余：mutation 自述未在容器实测（`fix-update-1.txt:57/63`）         |
| `jiagou.md` 死链                                     | **已修复**        | `import-rules-check.yml:32` 改为指向 `pyproject.toml` 的 `[tool.importlinter]`；全仓无 `jiagou.md`                                                                                                        |
| `.dockerignore` / `fix-update-1.txt` 未入库           | **已修复**        | 两者均已 `git tracked`；`.gitignore:317,334` 放行                                                                                                                                                       |
| `fix_111_review` 2966 行文档                          | **已修复**        | md 删除，内容进 `docs/archive/retired_fix111_review_20261117.zip`（含 md + manifest）                                                                                                                     |
| E2E 空跑、noop `win_rate=1.0`                         | **部分修复**       | `test_minimal_pipeline.py:65` 无入口即 `pytest.skip`，CI `if: env.E2E_PIPELINE_ENTRY != ''` 否则 notice；假成功已消除。但全仓无真实 pipeline entry，E2E 现在**默认永远跳过**，验证缺口从"假的通过"变成"诚实的空缺"                              |
| quantity 签名绕过                                      | **部分修复 + 新状态** | `rl_serving_runtime.py:73` 把 `buy_quantity_contract_version` 纳入 strict keys，`:868-890` fail-closed，单开 quantity 的绕过被堵；lot 开关包裹的旧校验仍在（`:842-847`）                                                  |
| trend v14 发布                                       | **新引入风险**      | 契约 `model_version_contracts.py:139` 已把 trend formal 写为 v14，但 `config/training_schedule.json:80` 仍是 v11 且 trend `enabled:false`；commit 自述发布镜像未更新、v14 产物会被新 runtime 拒绝。这是"声明已切、尚未发布"的中间态，必须机器可读地标注 |
| PIT source_identity / runtime_code_identity 只记录不拦截 | **未修复**        | `fina_indicator_pit.py:133,225-232` 仍只写状态；`rl_training_runtime.py:1706` 仍无消费者；`fix-update-1.txt:7,57` 明确拒绝接入全局 gate                                                                              |
| backups 不可删                                        | **未修复（风险增大）**  | 2144 组同名 `.py` 中差异由 131 增至 **147**；仍 gitignored / 0 跟踪。差异还在扩大，说明快照与现网正在分叉                                                                                                                        |
| 巨型文件 / DI / 无 Python lock                          | **未修复**        | 最大生产文件 5449 行、回放服务 5064 行不变；组合根 544 行 / 57 处延迟 import；requirements `==`3 / `>=`70，无 Python lock                                                                                                  |

## 三、当前基线（与 v3 对照）

- 代码：2181 个 py / 822,587 行（v3 为 2181 / 822,006，+581 行）。测试：950 个 `test_*.py`、7810 个 `test_` 函数、35,052 个 assert、915 个严格无 assert（11.72%，基本不变）。
- 文档：docs 92 个文件 / 88 份 md（删 1 份）；`docs/architecture` 41 份；README 71,059 B 不变。
- 跟踪状态改善：`.dockerignore`、`fix-update-1.txt`、归档 zip 现已入库；`.env` 仍未跟踪且被忽略；`package-lock.json` 为空壳。
- 生产代码里 `print(`、`except Exception`、`noqa` 仍按口径在数百至千余量级，非本轮重点。

## 四、最值得做的简化（按收益/风险比）

### 第一梯队：直接删，零迁移风险

1. **`zservices/data/market_data_loader.py`** —— 注释称供 scheduler 使用，但生产引用为 0；唯一消费者是 `tests/unit/zservices/data/test_market_data_loader_type_boundaries.py:12`。scheduler 实际用自己的 `load_equity_market_data`。**删文件 + 对应测试**，去掉一条并行未接线的数据加载路径。
2. **`zservices/services/unified_data_downloader.py`（356 行）** —— `UnifiedDataDownloader` / `create_unified_data_downloader` 无 import；只有 `download_facade.py:100,265,294` 的"向后兼容"注释提到它。真主链是 `unified_download_service.py` + facade。**删老实现，保留 facade 兼容方法**。
3. **`zservices/training/model_evaluator_impl.py`（69 行）** —— 全仓唯一出现是 `tools/checks/quality_governance_gate.py:555` 的白名单和测试断言，没有任何 import；主链评估在 `strategies/ai_traders/unified_training_evaluator.py`。**删文件 + 同步移除白名单/断言**，顺手消除"测试锁死死代码"。
4. **`zservices/bootstrap/service_registration.py`** —— 自述旧注册入口 compatibility shim，仅转发；生产无消费者，且未登记在 `docs/tech_debt/shim_governance.md` 的清单里。**删 shim，更新清单**。

> 这四处合计约 500+ 行源码和若干测试，且都是"无人调用的备用路径"。删除前只需一次全仓 import 扫描确认无外部插件沿用旧路径。

### 第二梯队：消除双语义，让逻辑一眼可读

1. **schema 生命周期做成单一 SSOT**。当前 `model_version_contracts.py:137-148` 的 per-trader 表把 trend formal 指向 v14，而 `:233-237` 的全局 lifecycle 表把 v14 标成 `candidate`；`get_..._lifecycle` 与 `..._for_trader(...,"trend")` 对同一字符串给两个答案。建议：以 per-trader 表为唯一事实来源，全局表只描述"版本血缘"不描述"当前用途"，并新增机读 `deployment_state`（declared / released / rollback_only）替代 `:550-553` 的散文注释。
2. **把 `allow_formal_rollback` 的 dual scope 显式化**（`model_version_contracts.py:294,313`）：训练侧默认 False、serving 侧 True，同一版本一个答案 "非 formal"、一个答案 "可回滚 formal"。建议拆成两个具名字段或至少在 getter 名上体现 scope，避免后来者踩坑。
3. **配置与契约做机读一致性检查**：`config/training_schedule.json:80` 仍是 v11 且 trend disabled，契约已是 v14。建议加一条测试：要么允许"declared 未 released"并显式标注，要么要求两者一致；不要让"未发布"只存在于 commit message 里。

### 第三梯队：控制长期维护成本

1. **组合根显式注入试点**：只改 `register_zservices_adapters` 一段（`bootstrap_app_services.py:452-511`），用构造参数替代函数内延迟 import，保留 `LifecycleScope`。先验证一个切口，不做大爆炸重构。当前 544 行 / 57 处延迟 import 让静态依赖检查几乎失效。
2. **拆巨型文件**：`rl_training_runtime_eval_flow_helpers.py` 5449 行、`production_aligned_replay_service.py` 5064 行、`test_rl_training_runtime_runs.py` 7221 行。按职责边界拆，优先拆"helpers"里被独立测试的纯函数模块，不动主流程。
3. **测试护栏瘦身**：44 个 `*_type_boundaries.py`、164 个 guard/ssot/contract 测试里，有不少只锁注解/迁移状态而非行为（如 `tests/unit/test_share_types_trader_type_ssot.py`）。按模块合并 boundaries + ssot 测试，删除第 1-3 条死代码对应测试，保留等价防回流断言。
4. **`docs/architecture` 分类**：41 份里约 16 份是 ARCHIVE/PLAN/LEDGER/PLAYBOOK/HISTORY，14 份 GOVERNANCE，与真契约 `PROJECT_CONTRACTS.md` 同级。建议按「契约 / 操作手册 / 历史归档」三分目录并建唯一索引；风险是批量修链接，可在下个低峰期做。

## 五、明确不要做的事

- **不要删 `backups/`**：2144 组同名 py 中 147 组已与现网不同，且未被 git 跟踪；它是唯一留存。下一步应该是 diff 这 147 个文件、确认无独有内容后再谈归档，而不是继续放着不管或直接删除。
- **不要为了"好看"补一份假 E2E**：现在显式 skip 是诚实且正确的。要么提供一个真实 pipeline entry 并接进 CI，要么在 README 里明确"端到端验证暂缺"，不要用 mock 指标把门禁填绿。
- **不要给 PIT 再加一个只写不读的证据字段**：`source_identity` / `runtime_code_identity` 已有两个无消费者字段。要么明确宣布"仅证据、不拦截"（并在文档和字段名上写清），要么接入 gate；不要第三种。

## 六、建议执行顺序

1. **本周**：删第 1-4 条死代码与对应测试；更新 shim 清单和 mypy 白名单；确认 E2E 是"接真实入口"还是"长期显式跳过"。
2. **下周**：schema lifecycle 单一化 + `deployment_state`；配置/契约一致性测试；回滚步骤写成可执行命令并加演练测试。
3. **之后**：组合根单切口试点；拆 5000 行级文件；docs/architecture 三分目录；backups 147 个差异逐一核对后归档。

## 七、边界

未运行 pytest、训练、回测或 Docker 构建；CI 是否真的全绿、mutation 容器是否可用、v14 在发布镜像里的实际表现均**未被运行时验证**。项目仍在活跃提交，本文锚定 `39da9dee7`；后续提交需重新核对。
