# 文件路径：fix-wenjian-1.md
# 文件名：fix-wenjian-1.md
# 文件职责：记录 tools 大脚本和大 helper 的 no-write 存活性分析、可退役复核流程、低风险拆分方案与验证纪律，确保后续治理可按文档稳定执行且不影响业务。

# tools 大文件治理执行方案

## 结论小结（北京时间 2026-06-22 16:35）

- 本轮先做 no-write 治理分析，不修改业务代码，不删除脚本，不改变训练、诊断、selector、调度、模型产物、latest/history/manifest。
- 当前纳入治理的 7 个对象均有文档、测试或防回流护栏引用；不能仅因行数大直接退役。
- 真正可退役的对象更可能是文件内部的旧子能力、旧 wrapper、旧 monkeypatch 面或已无消费者的辅助函数；必须先做函数级消费者盘点。
- 保留入口的治理方向是先拆薄 CLI、参数、payload、report、只读路径解析、progress/context 组装等低风险壳层；不得碰正式训练语义、selector adopt/retrain、registry、manifest、订单、仓位、资金、正式调度入口。

## 1. 目标和非目标

### 1.1 目标

1. 先判断脚本和脚本内业务能力是否仍在发挥作用，避免治理本应退役的代码。
2. 对仍发挥作用的大脚本做低风险拆分，让主入口变薄、职责更清楚、测试更容易定位。
3. 对无消费者、无当前业务价值、已有替代入口的旧代码安排安全退役流程。
4. 每一批治理都必须可验证、可回滚、可解释，不靠人工感觉判断是否安全。

### 1.2 非目标

- 不追求机械降行数。
- 不一次性跨层重构。
- 不把 research / diagnostics 接入正式交易、训练、资金、订单、仓位或调度主链。
- 不修改正式训练参数、reward、observation、action、selector registry、模型产物、latest/history/manifest。
- 不用删除脚本来制造“瘦身效果”。

## 2. no-write 盘点结果

本文件覆盖上一轮“第一到第四”优先级中已明确的大脚本和大 helper 治理对象，共 7 个文件。

| 对象 | 行数 | 入口形态 | 当前判断 | 不能直接退役的证据 | 治理方向 |
| --- | ---: | --- | --- | --- | --- |
| `tools/run_raw_intent_vs_formal_long_window_compare.py` | 2577 | CLI, 有 `main` | 保留，但需拆薄 | README、测试、zservices direct consumer guard、replay canonical guard 均引用；横跨 raw-intent 长窗研究回放、calendar、replay、offline eval | 先拆参数、runtime status、segment report、只读 summary |
| `tools/diagnostics/build_selection_score_saturation_diagnostics.py` | 2967 | 只读诊断 CLI | 保留，但需拆薄 | README 明确登记为 selector 分数饱和与 score-return 标定只读诊断；direct consumer guard 说明其依赖交易计划候选输入口径 | 先拆 score-return 只读统计、CSV/JSON report、summary 打印 |
| `tools/run_optuna_research_once.py` | 1878 | research CLI, 有 `_OptunaTrialLike` | 保留，不能接正式默认入口 | RL_TRAINING_GOVERNANCE 登记为 Optuna research 单次入口；training direct guard 允许其消费 `rl_training_runtime` | 先拆 objective snapshot、acceptance proxy、arg parser 和 report |
| `tools/run_rl_training_from_schedule.py` | 1558 | 正式训练 schedule CLI | 必须保留，禁止机械退役 | README 指定周期训练入口；PROJECT_CONTRACTS、MODEL_VERSION_REGISTRY、RL 文档和大量测试引用 | 只允许治理 args、payload、receipt、report 壳层 |
| `tools/stock_selector_quality_repair_flow_helpers.py` | 4672 | helper, 无 `main` | 保留，但需函数级瘦身 | selector repair flow 测试大量直接引用；training direct guard 允许其消费 LGBM runtime 和 selector quality service | 先拆 parser/kwargs、report builder、request context、只读 acceptance summary |
| `tools/rl_manual_compat_runtime_helpers.py` | 3648 | helper, 无 `main` | 保留，但需函数级瘦身 | 手工正式训练兼容入口相关；training direct guard 允许其消费 schedule 和 activity runtime；高预算训练测试大量引用 | 先拆 progress/context、terminal summary、report profile、兼容 wrapper 存活性 |
| `tools/rl_training_schedule_audit_helpers.py` | 2222 | helper, 无 `main` | 保留，但需继续收口 | local import 治理和 zservices governance 已记录；部分 replay backfill 已收口，plan generation/offline eval 直连仍有 allowlist | 先拆只读 audit summary、prewarm summary、style divergence report |

## 3. 当前是否还在发挥作用

### 3.1 仍在发挥作用的脚本

- `run_rl_training_from_schedule.py`：正式周期训练入口，仍是训练主链外壳。只能瘦身，不能退役。
- `run_raw_intent_vs_formal_long_window_compare.py`：raw-intent 与 formal 长窗研究对照入口，仍被测试和 replay 约束登记。可拆薄，但不能删除。
- `build_selection_score_saturation_diagnostics.py`：selector 分数饱和只读诊断入口，README 明确列为当前诊断工具。可拆薄，但不能删除。
- `run_optuna_research_once.py`：Optuna research-only 单次入口，仍用于研究参数搜索。可限制边界和瘦身，但不能接入正式默认训练，也不能直接退役。

### 3.2 仍在发挥作用的 helper

- `stock_selector_quality_repair_flow_helpers.py`：承载 selector repair flow 的大量可测 helper。当前不是废弃文件，但内部可能有旧兼容 wrapper 可退役。
- `rl_manual_compat_runtime_helpers.py`：承载手工正式训练兼容入口的 runtime helper。当前不是废弃文件，但内部“compat/private wrapper”需逐个盘点。
- `rl_training_schedule_audit_helpers.py`：承载训练 schedule 审计、输入一致性、prewarm 和 style divergence 等 helper。当前不是废弃文件。

### 3.3 初步可疑退役范围

以下不是立即删除清单，只是后续函数级盘点的优先方向：

- 名称含 `legacy`、`compat`、`deprecated`、`old`、`tmp`、`probe` 的函数或常量。
- 仅服务旧测试 monkeypatch 面、生产无消费者的 `_xxx` 私有 wrapper。
- 已被新 helper 完全替代，但旧入口仍留在同文件的单调用转发函数。
- 只负责打印过时文案、生成不再被文档引用报告字段的 report fragment。
- 只服务已退役 lane、已退役 D/R/S 轨、已删除 tmp 探针的残留函数。

### 3.4 文件内部能力粗分

这一步只做 no-write 粗分，不代表可以立即删除。后续真正删除前仍要按第 4 节逐项复核消费者。

| 对象 | 仍在发挥作用的能力 | 优先复核是否可退役的内部能力 |
| --- | --- | --- |
| `run_raw_intent_vs_formal_long_window_compare.py` | raw/formal 长窗 compare、frozen incumbents bootstrap、segment replay、snapshot aligned metrics、runtime state | 已有 reusable prepare segment report 是否存在旧格式残留；旧 stage resume 分支是否仍有测试/文档消费者；仅服务旧 stdout/stderr 布局的 helper |
| `build_selection_score_saturation_diagnostics.py` | effective/open interval/zscore scores、score-return 分层、calibration stability、plan stats、readiness、micro-turnover 只读评估 | 旧 score 预览字段、旧候选 lane preview、只用于打印但无测试断言的 summary fragment |
| `run_optuna_research_once.py` | Optuna research-only 调用、objective snapshot、formal quality guard、secondary acceptance proxy、hard prune | 旧 proxy score 字段、旧 acceptance report 字段、只为历史 JSON 兼容保留的解析分支 |
| `run_rl_training_from_schedule.py` | schedule 读取、trader lock、preflight、batch 执行、receipt、active training task、regression/smoke/formal 分支 | 纯 parser builder、纯 payload builder、可被 report helper 替代的重复 dict 组装；不得碰训练语义 |
| `stock_selector_quality_repair_flow_helpers.py` | selector repair 编排、paired control、factor matrix、quality report、acceptance/adopt report、shared dataset cache | 旧 report fragment、旧 CLI kwargs wrapper、仅服务旧 monkeypatch 面的 `_xxx` 转发函数 |
| `rl_manual_compat_runtime_helpers.py` | high budget progress、manual report、screening stage、paired diagnostic、active task runtime、preflight/pass failure 退出 | compat/private wrapper、重复 runtime patch dict builder、旧 terminal summary fragment、已迁消费者后的单调用转发 |
| `rl_training_schedule_audit_helpers.py` | training preflight、plan input consistency、OHLCV prewarm、role observation audit、style divergence、post eval review | 已有 canonical 替代的 replay/backfill 残留、旧 style divergence 字段、仅文档历史引用的 audit fragment |

## 4. 安全退役流程

每个疑似可退役脚本、函数或代码块必须按以下顺序执行。任何一步不清楚，停止删除，只做记录。

### 4.1 退役前 no-write 复核

1. 确认 Git 跟踪状态：
   - `git ls-files -- <path>`
   - `git status --short -- <path>`
2. 确认消费者：
   - `rg -n "<函数名|文件名|模块名>" README.md docs tests tools zservices zui config .github pyproject.toml`
   - 对 Python import 使用 AST 扫描，不只靠文本搜索。
3. 确认替代入口：
   - 替代入口必须已经存在，且在 README/docs/测试中能找到当前口径。
   - 如果替代入口只是计划中存在，不能删除。
4. 确认业务影响：
   - 是否影响正式训练、selector adopt/retrain、registry、manifest/latest/history、正式调度、订单、仓位、资金。
   - 任一命中即停止低风险退役，升级为高风险单独任务。
5. 确认测试覆盖：
   - 删除前必须有直接测试或 AST 防回流测试能证明旧入口不会被生产再引用。

### 4.2 退役执行规则

- 零消费者且有替代入口：可以删除，并补防回流测试。
- 只有测试消费者：优先迁测试到公开/canonical 入口；测试迁完再删除旧 wrapper。
- 有生产消费者：不得直接删除，先迁消费者。
- 承载真实 implementation：不得直接删除，先迁实现或迁消费者，再缩成 thin re-export，最后再退役。

### 4.3 回滚方式

- 未提交状态下：用本次补丁反向恢复被删除文件或函数，不使用 `git reset/checkout/clean/stash`。
- 若误删影响测试：立即恢复旧入口，并在治理记录中标记“不可低风险退役”。
- 若触碰业务语义：停止本批，回退代码组织改动，只保留 no-write 结论。

## 5. 推荐拆分结构

### 5.1 拆分原则

- 主 CLI 文件只保留：参数入口、主流程编排、退出码、少量顶层常量。
- 新 helper 只收纯函数、只读 report builder、payload builder、path resolver、context builder。
- 不把训练、selector、replay 的核心业务决策移到 tools 新模块里制造第二套主链。
- 外提后旧 import surface 如被测试依赖，短期可保留 thin wrapper，但必须登记删除窗口。

### 5.2 推荐模块命名

仅在确认需要新文件时使用，且新建代码文件必须带文件头：

- `tools/raw_intent_formal_compare_args.py`
- `tools/raw_intent_formal_compare_reports.py`
- `tools/diagnostics/selection_score_saturation_metrics.py`
- `tools/diagnostics/selection_score_saturation_reports.py`
- `tools/optuna_research_objective_helpers.py`
- `tools/rl_training_schedule_args.py`
- `tools/rl_training_schedule_reports.py`
- `tools/stock_selector_quality_repair_report_helpers.py`
- `tools/rl_manual_compat_progress_helpers.py`
- `tools/rl_training_schedule_audit_report_helpers.py`

这些是候选名，不是强制新增清单。若已有同类 helper，必须优先复用。

## 6. 分批治理顺序

### 第 0 批：函数级存活性 inventory

目标：找出“该退役的内部能力”，避免先拆本该删的代码。

执行：

1. 对 7 个文件输出顶层函数、类、常量清单。
2. 对每个函数做消费者扫描，分为：
   - 生产消费者；
   - 测试消费者；
   - 文档引用；
   - 仅文件内调用；
   - 零消费者。
3. 对零消费者函数标记：
   - 可删除；
   - 仅死代码但同文件风险高，暂缓；
   - 误判，动态调用或 monkeypatch 仍需要。
4. 产物只写本文件或专题文档的“已执行批次”段，不写长期 schema。

验收：

- 有函数级清单。
- 可删除候选都有替代入口或删除理由。
- 没有实际业务代码改动。

### 第 1 批：退役零消费者旧子能力

优先范围：

- 已无任何消费者的旧 wrapper。
- 旧测试 monkeypatch 面迁移后留下的空壳。
- 已被防回流测试覆盖的 tmp/probe 残留引用。

禁止范围：

- `run_rl_training_from_schedule.py::main`
- `run_scheduled_trader_rl_training_job` 调用参数语义
- selector retrain/adopt/registry/manifest 相关函数
- 任何 latest/history/manifest 写入

验收：

- 删除清单明确。
- 防回流测试明确。
- 相关单测通过。

### 第 2 批：CLI 参数和 kwargs 拆薄

优先对象：

- `run_rl_training_from_schedule.py` 的 `_add_training_schedule_*` 和 `_build_parser`
- `run_raw_intent_vs_formal_long_window_compare.py` 的 `_build_arg_parser`
- `build_selection_score_saturation_diagnostics.py` 的 `_parse_args`
- `run_optuna_research_once.py` 的 `main` 里 parser 片段
- `stock_selector_quality_repair_flow_helpers.py` 的 `_build_parser`、`_build_selector_repair_cli_kwargs`

要求：

- 参数名、默认值、help、返回码不变。
- 新 helper 只做 parser 构造或 kwargs 构造。
- 旧入口保留调用，减少 monkeypatch 破坏。

### 第 3 批：report/payload/summary 拆薄

优先对象：

- `run_raw_intent_vs_formal_long_window_compare.py` 的 runtime status、segment report、snapshot summary。
- `build_selection_score_saturation_diagnostics.py` 的 plan stats、readiness、score-return summary、print summary。
- `run_optuna_research_once.py` 的 objective snapshot、formal quality guard、secondary acceptance proxy。
- `run_rl_training_from_schedule.py` 的 receipt、batch record、style divergence/regression report。
- `stock_selector_quality_repair_flow_helpers.py` 的 acceptance summary、delivery fields、report payload。
- `rl_manual_compat_runtime_helpers.py` 的 terminal summary、progress payload、failure report。
- `rl_training_schedule_audit_helpers.py` 的 preflight summary、prewarm summary、style divergence report。

要求：

- 输出字段、排序、路径、默认值不变。
- 只拆纯计算和纯组装，不改变是否写盘。
- 写盘函数如要移动，必须单独高风险评估。

### 第 4 批：只读路径解析和 context 拆薄

优先对象：

- 只读 path resolver。
- lock/status path builder。
- report root resolver。
- progress/context dataclass 或 dict builder。

要求：

- 不改变落盘路径。
- 不改变 runtime_data、reports、config、模型产物目录。
- 不提前 import heavy training service。

### 第 5 批：direct consumer 收口

优先对象：

- readout / diagnostics / research sandbox 消费者。
- 已有 canonical 入口的 replay/readout 边界。

要求：

- 只迁低风险导入面。
- 不碰交易主链、训练主链、正式调度、资金、订单、仓位。
- 同步 AST guard allowlist，确保新消费者不再扩散底层 service 直连。

### 第 6 批：保留 wrapper 的退役窗口

执行：

1. 对本轮保留的 thin wrapper 建清单。
2. 标记保留原因：
   - 测试 monkeypatch 面；
   - 外部 CLI import surface；
   - 文档仍引用；
   - 暂无 canonical 替代。
3. 下一批优先迁消费者，迁完再删除 wrapper。

验收：

- wrapper 只能 docstring、import、re-export、简单委托。
- 不允许 wrapper 内继续新增业务逻辑。

## 7. 每个对象的具体治理建议

### 7.1 `run_raw_intent_vs_formal_long_window_compare.py`

- 当前作用：raw-intent 与 formal 长窗只读研究对照。
- 不可退役原因：replay、calendar、offline eval 依赖明确，测试覆盖较多。
- 先拆：
  - parser；
  - runtime status；
  - segment payload/stdout/stderr path；
  - snapshot aligned summary；
  - reusable prepare segment report。
- 暂不拆：
  - replay 调用；
  - current incumbents 冻结口径；
  - compare 主流程；
  - 任何正式写盘语义。

### 7.2 `build_selection_score_saturation_diagnostics.py`

- 当前作用：selector 分数饱和、score-return 标定、候选计划差异只读诊断。
- 不可退役原因：README 当前入口明确，且只读边界清楚。
- 先拆：
  - score-return 统计纯函数；
  - calibration stability summary；
  - plan stats/readiness；
  - print summary。
- 暂不拆：
  - trading plan candidate 输入口径；
  - 任何正式 selector 分数修改；
  - registry 或模型产物写入。

### 7.3 `run_optuna_research_once.py`

- 当前作用：Optuna research-only 单次参数搜索入口。
- 不可退役原因：RL governance 文档登记为 research sandbox，测试和 guard 仍识别。
- 先拆：
  - `_extract_objective_snapshot`；
  - formal quality guard 计算；
  - secondary acceptance proxy；
  - parser 和 JSON 输出。
- 暂不拆：
  - `run_rl_optuna_research` 调用语义；
  - hard prune 业务阈值；
  - research-only 边界。

### 7.4 `run_rl_training_from_schedule.py`

- 当前作用：正式周期训练 schedule CLI。
- 不可退役原因：README、PROJECT_CONTRACTS、MODEL_VERSION_REGISTRY 和测试均把它作为正式训练入口。
- 先拆：
  - `_add_training_schedule_*`；
  - receipt/batch payload；
  - style divergence/report builder；
  - regression report 只读组装。
- 暂不拆：
  - formal/smoke/regression 行为差异；
  - preflight block；
  - parallel/serial batch 执行顺序；
  - `run_scheduled_trader_rl_training_job` 参数语义；
  - manifest/latest/history。

### 7.5 `stock_selector_quality_repair_flow_helpers.py`

- 当前作用：selector quality repair flow helper。
- 不可退役原因：大量 selector repair 测试直接引用，仍消费 LGBM runtime 和 stock selection quality service。
- 先拆：
  - parser/CLI kwargs；
  - experiment accounting 文案；
  - acceptance summary；
  - report payload；
  - request context。
- 暂不拆：
  - retrain；
  - adopt；
  - factor matrix current production；
  - registry/manifest；
  - shared dataset cache 的写入和清理语义。

### 7.6 `rl_manual_compat_runtime_helpers.py`

- 当前作用：手工正式训练兼容 runtime helper。
- 不可退役原因：高预算训练、progress、activity runtime、manual compat 仍有大量测试和 guard。
- 先拆：
  - progress context；
  - terminal summary；
  - report profile；
  - preflight block report kwargs；
  - signal message 和进程清理样板。
- 暂不拆：
  - 训练命令参数；
  - registry；
  - manifest/latest/history；
  - activity task 真实写入语义。

### 7.7 `rl_training_schedule_audit_helpers.py`

- 当前作用：训练 schedule 审计、输入一致性、prewarm、style divergence helper。
- 不可退役原因：部分 direct consumer allowlist 明确保留；已有 replay backfill 收口但 plan generation/offline eval 仍需领域复核。
- 先拆：
  - index daily preflight summary；
  - plan input consistency summary；
  - OHLVC prewarm summary；
  - style divergence report。
- 暂不拆：
  - training plan refresh；
  - offline eval 直连；
  - post-eval cloud review；
  - 正式训练调度相邻语义。

## 8. 允许顺手优化的范围

仅限以下低风险改动：

- 去除重复的纯字符串拼接 helper。
- 合并重复 JSON safe read/write helper，但必须保持异常处理和返回默认值不变。
- 把重复的 report dict 组装改为纯函数。
- 补类型收窄，避免 `.get()` 后直接链式索引。
- 修复明显 unreachable dead branch，但必须有测试证明不影响现有输出。
- 删除零消费者函数或常量，并补防回流测试。

禁止“顺手优化”的范围：

- 改默认参数。
- 改返回码。
- 改输出字段名。
- 改写盘路径。
- 改异常吞吐策略。
- 改训练、selector、调度、资金、订单、仓位语义。

## 9. 验证命令

默认 Docker/app 口径：

```bash
docker compose exec -T app sh -lc "cd /app && ruff check <touched-python-files>"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov <related-tests>"
docker compose exec -T app sh -lc "cd /app && lint-imports --config pyproject.toml"
docker compose exec -T app sh -lc "cd /app && python tools/checks/local_import_inventory.py --summary-only"
docker compose exec -T app sh -lc "cd /app && git diff --check -- <touched-files>"
```

最小相关测试建议：

```bash
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/tools/test_tools_large_file_governance.py"
docker compose exec -T app sh -lc "cd /app && pytest --no-cov tests/unit/zservices/test_trading_direct_consumer_guard.py tests/unit/zservices/test_training_jobs_direct_consumer_guard.py tests/unit/zservices/test_trading_replay_canonical_consumer_guard.py"
```

按对象追加：

- `run_rl_training_from_schedule.py`：`tests/unit/test_run_rl_training_from_schedule.py`、`tests/test_rl_reward_candidate_guard.py`、`tests/unit/test_rl_formal_batch_runner.py`
- `run_raw_intent_vs_formal_long_window_compare.py`：`tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py`
- `build_selection_score_saturation_diagnostics.py`：搜索对应 `selection_score_saturation` 测试，若缺测试先补只读 report/pure function 测试。
- `run_optuna_research_once.py`：搜索对应 `optuna_research_once` 测试，优先覆盖 objective snapshot 和 CLI JSON 输出。
- `stock_selector_quality_repair_flow_helpers.py`：`tests/unit/tools/test_run_stock_selector_quality_repair.py`、`tests/unit/tools/test_run_stock_selector_quality_repair_preset_tail_tests.py`
- `rl_manual_compat_runtime_helpers.py`：`tests/unit/test_run_rl_high_budget_training.py`
- `rl_training_schedule_audit_helpers.py`：训练 schedule audit 相关测试，以及 zservices direct consumer guard。

## 10. 停止条件

出现以下任一情况，停止当前批次，转为只读评估或单独高风险任务：

- 需要改变正式训练、selector adopt/retrain、registry、manifest/latest/history。
- 需要改变 schedule 默认值、正式调度入口、训练模式语义、返回码。
- 需要迁移资金、订单、仓位、risk hard limits、正式交易裁决。
- 无法说清生产者、消费者、替代入口和回滚方式。
- 删除候选存在生产消费者。
- Docker/app 相关测试失败且失败原因无法证明与本批无关。

## 11. 完成标准

本治理真正完成时，应同时满足：

1. 7 个大文件均完成函数级存活性 inventory。
2. 可删除旧子能力已安全退役，并有防回流测试。
3. 保留 wrapper 已登记原因和删除窗口。
4. 至少完成一批 parser/payload/report/context 拆薄。
5. 主入口参数、默认值、返回码、输出字段、写盘路径不变。
6. Docker/app 相关 ruff、pytest、lint-imports、local import inventory、diff check 通过。
7. 文档只记录已完成状态，不继续堆空泛规划。

## 12. 下一步推荐执行

推荐下一轮先做第 0 批函数级 inventory，输出每个文件的函数消费者分类。原因是当前文件本身都不能直接退役，只有函数级证据能判断哪些内部能力该删、哪些值得拆。

如果第 0 批发现一批零消费者旧 wrapper，下一轮优先执行安全退役；如果没有可退役对象，再进入第 2 批 parser/kwargs 拆薄。
