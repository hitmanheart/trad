# fix-huancun-1：回测/训练“缓存/预计算”最小落地方案（不改语义）

> 历史说明（2026-03-26）：本文档包含一批面向旧 AutoGen 研究链的脚本名与命令示例；这些示例不再代表当前正式训练/恢复入口。若文中出现已不存在的 `tools/run_autogen_*`、`tools/show_autogen_progress.py`、`tools/diagnostics/autogen_precompute_smoke.py` 等路径，应一律视为历史留痕，不作为当前 Git 恢复基线或正式执行口径。

> 目标：在不改变任何业务语义（交易信号、成交口径、评估口径、门禁逻辑）的前提下，显著降低回测/训练的“重复计算 + 重复读盘”成本，提升迭代效率，从而更快验证“是否能赚钱/是否能自进化”。
>
> 约束：复用现有缓存模式；不新增新的 SSOT；缓存产物可删可重建；必须有 DoD（可执行验收条款）。

---

## 0. 结论小结（给实施者的北极星）

- P0（必须做，最小侵入）：把 **AutoGen GeneratedStrategy** 的指标计算从“逐步回测中每步全量重算”改为“单次评估内预计算/缓存复用”，优先用 **内存缓存**，不引入新持久化索引/SSOT。
- P1（可选，低风险增益）：复用现有的文件缓存能力（如 `CachedIndicatorCalculator` 的 `cache/indicators/*.pkl`）做“跨进程/跨任务的热缓存”，但必须带 **缓存键+一致性校验**，且默认为 shadow lane 启用。
- DoD：同一组输入（同一 end_date、同一数据范围、同一策略、同一成本模型）下，缓存版与原版输出在关键指标上 **一致**（允许浮点容差），并且 wall time 至少提升一个量级（建议目标：`>3x`）。
- 可信度补强（P0）：当前证据链主要回答“搜索方法 A vs B 哪个更容易在窗口内找到更好的策略”，但存在 in-sample 风险；建议在不改语义前提下补一个 **轻量 holdout** 指标输出，提升结论可解释性。

---

## 0.0 进度状态（本机本地；不入 git）

- [x] P0a：移除 AutoGen 热路径 `data.copy()`，减少 DataFrame copy 开销（GeneratedStrategy）
- [x] P0b：尽量在 init 阶段固化 `output_column`（避免每个 bar 推断列名）
- [x] P0c：indicator 热路径日志降噪（ATR/CCI：INFO → DEBUG + guard；避免 I/O 放大）
- [x] P0-1（主线 A）：回测前置预计算（让 `df.loc[:dt]` 直接复用已算好的指标列；不改语义）
- [x] P0-2（主线 A）：一致性 DoD（抽样对齐：prefix 计算 vs full 预计算；失败则显式回退并落盘诊断）
- [x] P1-1（主线 B）：A/B 工具复用既有产物（避免重复重跑 shadow；并增加中途落盘进度，防白跑）
- [x] Backlog-1a（低风险提速）：交易日快照 loader 进程内缓存（`share/utils/tradability_snapshot_loaders.py`，避免重复读 CSV）
- [x] Backlog-1b（低风险提速）：UnifiedTrainingEvaluator 内 backtest engine 复用（`strategies/ai_traders/unified_training_evaluator.py`，避免热路径反复 new）
- [x] Backlog-1 验收（小样本 + 单测）
  - 单测：`tests/unit/test_tradability_snapshot_loaders_cache.py`
  - smoke：`tools/run_autogen_champions_refresh_shadow.py --smoke`（输出写入 `runtime_data/tmp/`）

---

## 1. Step 1 需求理解（业务目标 / 影响模块 / I/O）

- 业务目标
  - 更快产出“证据链”结果（shadow refresh、A/B 模拟、离线对比），尽快做出策略搜索方式/重跑频率/是否 apply 的决策。
  - 速度是手段：最终服务于“炒股赚钱能力更强”和“自进化闭环更快迭代”。
- 当前痛点（事实线）
  - AutoGen shadow refresh 运行耗时小时级，且产物通常在末尾一次性落盘，无法中途判断进度。
  - 性能热点高度疑似集中在 `GeneratedStrategy._core_decision_logic()` 内部对 `indicator.calculate(data.copy())` 的重复全量计算。
- 影响模块（不新增模块，只在既有层内改）
  - AutoGen：`zservices/autogen/*`
  - 指标：`zcore/indicators/*`
  - 回测/评估：`backtest/*`、`share/*`、`zservices/*evaluator*`（以现状为准）
  - 数据读侧缓存/元数据：`zinfra/persistence/*`（仅复用，不扩张）

---

## 2. Step 2 方案对比（两套可行方案）

### 方案 A（最小入侵，推荐）：单次评估内“预计算指标矩阵/值缓存”

- 核心思路
  - 在一次策略评估（一次 backtest/一次 window）内：
    - 把策略需要的指标 **一次性** 对全历史 DataFrame 计算出来（得到带指标列的 DataFrame 或“日期→指标值”数组）。
    - 回测逐步推进时只做 O(1) 取值，不再反复 `calculate(data.copy())`。
- 目标命中
  - 避免“每个 bar 都对全历史重算指标”的超线性复杂度。
  - 不引入新的持久化文件结构（满足“不新增 SSOT”）。
- 复用点（避免脑裂）
  - 复用 `zcore/indicators/cached_indicator_calculator.py` 的“缓存键/命中率统计”思想，但缓存载体优先为 **in-memory**（一次评估的上下文对象）。
  - 复用 `zcore/market_env/feature_engineering.py` 已存在的 `_feature_cache`（同类模式：cache_key -> features）。
- 代价/风险
  - 需要明确“指标输出列推断”的稳定性：预计算时要锁定每个 indicator 的 `out_col`，否则仍会有推断开销与不确定性。
  - 需要小心确保：预计算的输入数据范围与回测逐步推进的切片范围一致（不允许提前看到未来）。
  - 可信度风险：champions 选择与评估使用同一窗口（in-sample）。性能提速不改变此事实，但建议在证据工具里补充 holdout 指标，避免“跑很久但结论不可用”。

### 方案 B（长期最优，但更重）：跨任务复用“可删缓存”（非 SSOT）的指标结果

- 核心思路
  - 在 `runtime_data/tmp/cache/*` 或现有 `cache/indicators/*` 下落盘 **可删缓存**：
    - 缓存键包含：symbol、data_type、起止日期、指标参数、数据版本指纹（如文件 mtime 或数据最后日期）。
  - shadow refresh / A/B / offline eval 可复用相同缓存，显著减少重复计算。
- 必须约束（防止变成隐性 SSOT）
  - 缓存必须可随时删除且自动重建。
  - 缓存命中必须可观测（日志/报告写明命中率），禁止静默依赖缓存。
  - 缓存一致性必须可校验：缓存键里必须包含“数据末端日期/行数”或 hash。
- 代价/风险
  - 键设计错误会导致“错用旧缓存”→ 语义污染（P0 风险）。
  - 对磁盘空间/文件数可能有压力（需要 TTL 与清理策略）。

---

## 3. Step 3 关键确认点（必须冻结，避免实施者临场拍脑袋）

- 业务不变性
  - 回测执行口径：T+1 开盘执行不变；成本模型不变；门禁逻辑不变。
  - 缓存只改变“如何算得更快”，不改变“算什么”。
- 可观测性
  - 必须输出（facts-only）：本次评估的 cache hit/miss、预计算耗时、回测耗时。
- 默认启用范围
  - 推荐：先只在 **shadow lane** 启用（不影响生产 apply），待一致性验证通过再扩到非 shadow。
  - 证据链解释边界：现有评估是“多标的逐个回测后取均值”的规则泛化评估，不等同于“真实多资产组合资金曲线”。报告必须写清口径，避免误读为组合策略收益。

---

## 4. Step 4 反脑裂调研（SSOT 与复用点清单）

- 必须复用的既有能力（示例，最终以代码为准）
  - 指标缓存：`zcore/indicators/cached_indicator_calculator.py`
  - market_env 特征缓存：`zcore/market_env/feature_engineering.py`（`_feature_cache`）
  - 数据读侧缓存：`zinfra/persistence/unified_data_manager_cache_mixin.py`
- 禁止另起炉灶
  - 不新增“第二套指标缓存框架”
  - 不新增新的元数据 SSOT

---

## 5. Step 5 契约优先（Contract First）

- 评估输入输出契约不变
  - AutoGen 评估仍产出既有 `runtime_data/*` 事实文件（shadow 不覆盖 production）。
- 预计算缓存上下文（建议新增的“内部契约”，不对外）
  - `EvaluationIndicatorCacheContext`
    - 输入：`(symbol, df, indicator_configs)`
    - 输出：`dict[instance_id, pd.Series|np.ndarray]` 或 `pd.DataFrame`（含固定 out_col）
    - 约束：只读；可丢弃；不持久化为 SSOT

---

## 6. Step 6 集成设计（改哪些文件 / 依赖方向 / 不跨层）

- 预期改动点（以实施时现状为准）
  - `zservices/autogen/generated_strategy.py`
    - 原职责：策略决策逻辑（逐 slice）
    - 改动理由：避免每步对全量历史 `calculate(data.copy())`
  - `zservices/autogen/evaluator.py`（或其实际评估入口）
    - 原职责：组织评估/回测调用
    - 改动理由：注入一次评估内的 cache context（依赖注入/参数传递，不在策略内 new）
  - （可选）`zcore/indicators/cached_indicator_calculator.py`
    - 原职责：指标计算缓存（带文件缓存）
    - 改动理由：如果需要提供“纯内存 cache manager”实现，优先加在既有位置而不是新建平行实现

---

## 6.1 实施顺序（冻结）：先做 A（前置预计算），再做 B（A/B 复用）

### A：回测前置预计算（P0 主线；最大提速）

- 业务目标（不改语义）
  - 在 backtest 开始前，对策略所需指标在“全量 df（已复权/已截窗）”上计算并写入指标列；
  - 让回测逐日推进时的 `df.loc[:dt]` slice 天然包含指标列；
  - GeneratedStrategy 走 fast-path：`out_col in data.columns → 直接取最后值`，彻底消除逐 bar 重算。

- 设计约束（防脑裂）
  - 不新增 SSOT；仅在当前回测内对 in-memory 的 `df` 增加列（可重建）。
  - 必须在 **复权（adj_factor）之后**做预计算（否则会出现“信号计算口径与成交口径不一致”）。
  - 先只对 **单标的回测** 启用（覆盖 AutoGen 证据链主痛点；多标的后续再评估）。

- 建议实现切面（最小入侵）
  - 新增 hook：`GeneratedStrategy.prepare_market_data(df) -> df`
    - 由策略自己决定如何把 indicator 输出列“合并回”原始 OHLCV df（兼容 KDJ/OBV 这类返回“仅指标列”的实现）。
  - Backtest 引擎在进入逐日循环前 best-effort 调用：
    - `RealDailyBacktestEngine.run_backtest()`：单标的分支，`_apply_adj_factor()` 之后、`_resolve_trading_dates()` 之前
    - 若策略未实现该 hook，则完全不影响其他策略（保持兼容）。

- 一致性 DoD（必须执行；facts-only）
  - 抽样校验（建议 N=3~5；不追求全量严苛）
    - 随机抽 N 个 dt，对每个 indicator 的 out_col 比较：
      - `indicator.calculate(full_df.loc[:dt])` 的最后值
      - `precomputed_full_df.loc[dt, out_col]`
    - 不一致则：
      - 对该 indicator 禁用预计算（回退旧路径）；
      - 记录到 `runtime_data/tmp/autogen_indicator_precompute_diag.json`（facts-only；不作为生产 SSOT）。

- 重要更正（避免误导；以现实现为准）
  - `runtime_data/tmp/autogen_indicator_precompute_diag.json` 的含义是：
    - “本进程/本轮在抽样一致性校验中发现的最新一次不一致”，会被覆盖更新；
    - 它不是“全局失败标志”，也不保证一定来自你当前正在跑的那一轮。
  - 为避免单测/其他工具污染该文件，当前实现支持用环境变量隔离诊断输出：
    - `AUTOGEN_INDICATOR_PRECOMPUTE_DIAG_PATH`：指定诊断文件完整路径（推荐测试用）
    - `AUTOGEN_INDICATOR_PRECOMPUTE_DIAG_DIR`：指定诊断目录（会写入 `autogen_indicator_precompute_diag.json`）

- “预计算是否真的生效”的硬证据（推荐用这个，不要靠猜）
  - 跑完 refresh 后，在 champions 输出里查看（facts-only）：
    - `champions_by_trader_type.<type>.metrics_summary.engine_precompute`
      - `fastpath_hit_ratio` 越接近 1 → 越多指标值来自“预计算列复用快路”（更快）
      - `indicators_disabled_count_max` 越大 → 一致性门禁禁用越多指标的快路（会变慢）
  - 独立冒烟（不依赖是否产出冠军，只验证“快路是否工作”）：
    - `docker compose exec -T app sh -lc "python tools/diagnostics/autogen_precompute_smoke.py --symbol 000001.SZ --lookback-days 120 --rsi-period 14"`
    - 期望输出满足：
      - `status=success`
      - `engine_facts_precompute.prepare_market_data_called >= 1`
      - `engine_facts_precompute.fastpath_column_hits > 0`
      - `engine_facts_precompute.indicator_calculate_calls == 0`（或极低）

- 进度跟踪（避免 shadow 长跑“看不到进展/误判卡住”）
  - refresh 运行时会写 runtime-only 进度文件（facts-only）：
    - 推荐：`runtime_data/tmp/autogen_champions_progress/<run_id>.json`（每次 refresh 独立文件，避免与其它任务串台）
    - 兼容旧实现：`runtime_data/tmp/autogen_champions_progress_last.json`（共享文件，可能串台）
    - 说明：这是“估算进度”，planned_total 是估算值；结束后会被钉死为 done_total（避免 20/24 但 100% 的困惑）
  - 推荐查看方式（人话输出一行摘要）：
    - 单次：`docker compose exec -T scheduler sh -lc "python tools/show_autogen_progress.py"`
    - 持续刷新（每 30 秒）：`docker compose exec -T scheduler sh -lc "python tools/show_autogen_progress.py --watch 30"`
  - 配套证据（开跑回执/结束回执；runtime-only）：
    - `runtime_data/tmp/run_receipts/`

### B：A/B 对比提速与防白跑（P1 主线；降低重复长跑）

- 业务目标
  - A/B 回溯模拟工具优先复用既有 `out_dir` 中的 refresh 产物（random/shadow），避免重复重跑；
  - 每完成一个 end_date 的 A/B，就把 report 以“增量写入”的方式落盘，避免中途失败导致全损。

- 最小实现点
  - `tools/run_autogen_champions_ab_simulation.py`
    - 默认 `--reuse-existing true`
      - 若 `runtime_data/autogen_ab_simulation/<YYYYMMDD>/autogen_champions_random.json` 存在且成功 → 直接复用
      - 若 `.../autogen_champions_shadow.json` 存在且成功 → 直接复用
    - 每完成一轮 `end_i` 写一次 report.tmp → replace（原子写）。

---

## 7. Step 7 验证与提交（DoD / 测试清单 / 停止条件）

### DoD（可执行验收条款）

- 速度
  - 同一输入下（同 end_date、同窗口、同策略集合、同 trader_types），shadow refresh wall time 提升：`>= 3x`（建议目标；可根据机器实测调整）。
- 一致性
  - 关键输出一致（允许浮点误差）
    - champion 的 strategy_id / 参数一致（若搜索过程随机性可控，则应一致；否则至少 fitness 分布一致）
    - gate_report 的关键字段一致（或差异可解释且已在文档记录）
    - A/B compare 的推荐结论一致（或差异有证据）
- 可信度补强（不改语义）
  - A/B 报告除 in-sample 关键指标外，至少补充一个轻量 holdout 指标：
    - 示例：窗口末端留出 ~20 个交易日作为 holdout（或等价的“后验短窗”），输出 holdout 的 total_return / max_drawdown / total_trades（facts-only）。
    - 用途：避免 mutation local search 仅“拟合窗口噪声”而在窗外失效。
- 可观测
  - 报告/日志必须包含：cache hit/miss、预计算耗时、回测耗时、数据末端日期
  - 必须能随时查看进度（防白跑）：
    - 推荐：`runtime_data/tmp/autogen_champions_progress/<run_id>.json`
    - 兼容旧实现：`runtime_data/tmp/autogen_champions_progress_last.json`
  - 必须有开跑回执（防“中断自动重跑但没人知道”）：`runtime_data/tmp/run_receipts/`

### 测试清单（不改业务语义的护栏）

- 单元测试
  - 指标缓存键稳定性（同输入→同 key；不同输入→不同 key）
  - 预计算输出列 out_col 的确定性（不依赖列推断的偶然顺序）
- 关键路径测试
  - shadow refresh 能产出预期文件
  - A/B simulation 能读取 shadow 输出并完成对比
  - A/B simulation 的 end_date 步进必须写明“对齐后的有效交易日 end_date 序列”（避免春节长假导致的解释歧义）

### 停止条件（防止过度设计）

- 如果方案 A 无法在不跨层改造的前提下落地（例如需要重写 backtest loop），则停止推进方案 A，改走方案 B 的“轻量跨任务缓存”，但必须先补一致性门禁。
- 如果任一阶段出现“业务语义不一致”且无法解释，则立即回退到原实现，并记录到 `runtime_data/*` 证据与本文件的风险清单中。

---

## 8. Backlog（不阻塞主线）

- [x] Backlog-1（已落地；不并行）：回测 I/O 降本（对 shadow refresh + A/B 都有效）
  - 我们想做什么（目标）
    - 在不并行、不改交易语义的前提下，进一步缩短每次 backtest 的耗时，降低 shadow / A/B 的总墙钟时间。
  - 为什么要做（直接收益/风险，贴近“炒股赚钱”）
    - 回测越快，越快能做完 shadow + A/B 对比，越快知道“这次改动是否更能赚钱/更稳”，减少机器白烧与重复长跑的机会成本。
  - 做完如何判断有没有用（可执行验收）
    - 同一组输入（同 end_date/窗口/策略集合/成本模型）下：wall time 明显下降，且 champions / gate_report 的关键结论一致（或差异可解释并记录）。
  - 推荐方案（最省心）
    - [x] 方案 1：按交易日快照 loader 加进程内缓存（避免重复读 CSV）
      - 目标点：`share/utils/tradability_snapshot_loaders.py`
      - 内容：对 `load_stk_limit_snapshot(yyyymmdd)` / `load_suspend_snapshot(yyyymmdd)` 做“按日期缓存”（例如 LRU/字典），同一天只读盘 1 次。
      - 适用：所有用到 `RealDailyBacktestEngine` 的链路（AutoGen shadow、A/B、多 symbol 回测）都会受益。
    - [x] 方案 2：复用 BacktestEngine/RealDailyBacktestEngine 实例（减少热路径反复初始化）
      - 目标点：`strategies/ai_traders/unified_training_evaluator.py` 的 `_evaluate_with_backtest`
      - 内容：同一 autogen 进程内复用同一 backtest engine 对象（DI：依赖注入，不在热路径反复 new）。
    - 方案 3（可选）：tight loop 日志降噪（减少 Docker 日志 I/O 放大）
      - 说明：本方案已在指标热路径做过一轮（P0c），如仍慢再评估是否需要对 backtest 相关 logger 进一步降噪（不改业务语义）。
  - 风险清单（说人话）
    - 缓存污染风险：若上游把 loader 返回的 dict/set 当成可变对象修改，可能影响同一进程后续使用；护栏是“在 venue/update_* 内部入库时拷贝”或 loader 返回只读拷贝。
    - 数据并发更新风险：回测期间若有任务更新 SSOT 文件，缓存会让本次 run 固定使用首次读到的版本；建议运行 shadow/A/B 时避免并发更新数据。
  - 验收证据（可复现）
    - 单测：`tests/unit/test_tradability_snapshot_loaders_cache.py`
    - 冒烟：`docker compose exec -T app sh -lc "python tools/diagnostics/autogen_precompute_smoke.py --symbol 000001.SZ --lookback-days 120 --rsi-period 14"`

- [ ] Backlog-2：Cache 清理策略（TTL + max_size）统一入口
- [ ] Backlog-3：指标依赖图（多策略共享指标时的去重预计算）
- [ ] Backlog-4：以 market_env 的 cache_key 规范统一 indicator cache_key（避免未来脑裂）
- [ ] Backlog-5（可选增强）：A/B 对比增强（将 calendar-days step 升级为“交易日步进”，或在报告内明确对齐后的 effective_end_date 序列；不改变现有业务语义，仅增强可解释性）。
