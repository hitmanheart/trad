# 文件路径：fix-rl-6.md
# 文件名：fix-rl-6.md
# 文件职责：记录“market_env 12 维高价值因子筛选与 RL / 选股 probe（探针实验）”的业务目标、关键事实、阶段计划、工作项状态、测试与清理要求，避免后续围绕 market12 / market6 / RL / 选股上下文再次脑裂推进。

创建日期：2026-03-30
状态：🟨 Phase 1 已完成；Phase 2 已进入隔离实施并完成最小闭环验证

约束（最高优先级：`DESIGN.md`）：
- 本文档只收口“market_env 12 维高价值因子如何安全用于 RL / 选股 / 解释层”的主线，不扩张到新模型家族、新云端决策大脑或新的正式评估体系。
- 本文档必须坚持“扩展，不推翻重做”：
  - 正式 RL 主链仍是 `tools/run_rl_training_from_schedule.py`
  - 正式 observation 主线当前仍是 `d1_observation_v4`
  - 正式赚钱验收仍只认 `offline_eval -> promotion_evidence -> phase25`
- 本文档必须严格区分三层语义，禁止混写：
  - `market_env 模型内部 12 维特征`（人话：市场环境模型自己看的连续结构信号）
  - `RL 当前正式 market6 observation`（人话：真正送进 RL 训练状态里的 6 个市场环境摘要字段）
  - `regime_similarity / briefing / review` 对 12 维的解释用途（人话：给人和 AI 看懂盘面的辅助说明）
- 任何 probe 实施都必须先保证：
  - 不自动更新正式冠军 registry
  - 不覆盖默认 `config/training_schedule.json`
  - 不把实验结论冒充正式赚钱结论
- 本文档要求后续所有实现同步修订测试，避免测试把生产代码意外拉回旧设计；并持续检查临时脚本、临时 schedule、旧兼容逻辑是否应删除。

---

## 0）结论小结（先给可决策版本）

- 我们想做什么（目标）
  - 不把 `market_env` 新增的 `12` 维连续特征整包塞给 RL，而是先筛出真正高价值、和现有输入不重复、最可能提升赚钱能力的少量因子。
  - 这些因子后续按优先级分层使用：
    - 第一优先：RL probe（只做隔离实验，不污染正式主链）
    - 第二优先：选股上下文 probe
    - 第三优先：交易计划 / 复盘 / AI 解释增强

- 为什么要做（贴近炒股赚钱）
  - 当前 RL 正式只看到 `market6` 摘要字段，信息更像“结论标签”；而 `market12` 是带有近期趋势、波动、量价结构的连续向量，更可能帮助模型判断“现在适不适合猛干、该不该收手”。
  - 但如果不筛选就整包喂进去，最常见后果不是更赚钱，而是训练更慢、归因更乱、结果更难复现。

- 做完如何判断有没有用（验收）
  - Probe 期至少能回答 3 件事：
    - 哪些 `market12` 因子对 RL / 选股是真增量，不是重复信息
    - RL probe 是否在不恶化回撤的前提下改善 `profitability_after_fee / risk_adjusted_return_mean`
    - 选股或解释层是否更能稳定回答“今天为什么该偏进攻/防守”

---

## 1）业务目标

- 目标 1：从 `market_env` 正式落盘的 `12` 维特征里，筛出少量高价值代表因子。
- 目标 2：先用隔离 probe 验证这些因子是否值得进入 RL 或选股主链，而不是直接改正式默认输入。
- 目标 3：把 probe 的边界、入口、测试、清理要求写成单一文档，确保任何人只看这一份文档也能有序实施，不会脑裂开发。

---

## 2）当前关键事实（防脑裂，先讲清现状）

### 2.1 已确认的正式事实

- `market_env` 新增连续特征已正式落盘：
  - 指针：`runtime_data/market_env_daily_facts_last.json`
  - 当前真实口径：
    - `schema_version = market_env_daily_facts_v1`
    - `model_feature_profile = index_core_v2`
    - `model_feature_count = 12`
- 这些 `12` 维特征当前已经被正式复用于：
  - `zservices/market_env/regime_similarity_service.py`
  - `runtime_data/market_env_regime_similarity_last.json`
- 当前 RL 正式主线还没有直接吃这 `12` 维。

### 2.2 当前 `market12` 的真实字段

- 当前 active `12` 维字段是：
  - `rsi`
  - `macd`
  - `bollinger_position`
  - `historical_volatility`
  - `parkinson_volatility`
  - `realized_volatility`
  - `volume_ratio`
  - `volume_trend`
  - `volatility_ratio`
  - `volatility_trend`
  - `volatility_percentile`
  - `price_volume_correlation`

- 人话
  - 这不是单日标签，而是把近期趋势、波动、量价关系压缩成连续向量。
  - 它比“当前是牛/熊/震荡”这种摘要更细，也更有可能给 RL 和选股提供真正的增量线索。

### 2.3 当前 RL 到底看到什么

- RL 当前正式 `market_env` 输入只有 `6` 维：
  - `market_environment_code`
  - `market_env_confidence`
  - `market_risk_level_code`
  - `market_trend_direction_code`
  - `market_trend_strength`
  - `market_volatility_state_code`

- 人话
  - `market6` 更像“压缩后的结论”
  - `market12` 更像“结论背后的结构证据”

### 2.4 当前选股侧到底看到什么

- 当前选股/LGBM 数据集构造也主要复用 `market6`，不是 `market12` 全量。
- 证据：
  - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py::_resolve_market_env_feature_row()`
  - 当前优先读取 `D1_MARKET_ENV_FEATURE_NAMES`

### 2.5 当前最容易脑裂的边界（必须写死）

- `market12` 已落盘
  - 不等于 RL 已经用了 `market12`
- `regime_similarity` 已经复用 `market12`
  - 不等于选股和 RL 也已经都复用
- `market12` 看起来更丰富
  - 不等于应该全部送进 RL
- probe 想评估新输入
  - 不等于允许直接污染正式冠军 / 默认训练主链

---

## 3）高价值因子初步筛选结论（当前推荐）

### 3.1 第一优先推荐（高价值、低重复）

- 最新事实依据
  - 已于北京时间 `2026-03-30` 跑出首轮正式 `market12` 因子研究报告：
    - `runtime_data/market12_probe/market12_factor_probe_last.json`
    - `docs/research/market12_probe/market12_factor_probe_last.md`
  - 该轮报告覆盖区间：
    - `2022-11-16 -> 2026-03-27`
  - 当前实际排名前 4：
    - `volume_ratio`
    - `volatility_percentile`
    - `volatility_trend`
    - `volume_trend`

- 推荐优先因子 1：`volume_ratio`
  - 人话：当前成交量相对常态是放大还是缩小
  - 价值：
    - 当前首轮研究报告里综合得分最高
    - 对判断“有肉但有没有人参与、是不是只有价格空转”更直接

- 推荐优先因子 2：`volatility_percentile`
  - 人话：当前波动处在历史高位还是低位
  - 价值：
    - 当前 `market6` 只有 `volatility_state_code` 的粗分档，没有历史分位
    - 更适合帮助 RL / 选股判断“这是普通波动，还是异常高波动”

- 推荐优先因子 3：`volatility_trend`
  - 人话：波动是在升温还是降温
  - 价值：
    - 更适合帮助 RL 学“什么时候应该提前保守”
    - 对回撤控制潜在帮助较大

- 推荐优先因子 4：`volume_trend`
  - 人话：市场参与度在增强还是衰减
  - 价值：
    - 对机会型/探索型 trader 更可能有帮助
    - 对“吃大肉窗口是否在扩张”有潜在解释价值

### 3.2 第二优先备选

- 备选因子：`price_volume_correlation`
  - 当前仍保留为解释层与后续选股侧候选，不进入第一批 `market4_probe`

### 3.3 当前不推荐优先纳入 RL 的

- `rsi / macd / bollinger_position`
  - 原因：
    - 和当前 `market_trend_direction / market_trend_strength / market_environment_code` 存在更高重叠
    - 容易造成“看起来加了新东西，实际只是换个连续版本重复描述趋势”

- `historical_volatility / parkinson_volatility / realized_volatility` 三者一起全上
  - 原因：
    - 三者内部重叠偏高
    - 先上 `volatility_percentile + volatility_trend` 更省心

---

## 4）对“除了 RL 训练，选股或其他模块能不能用”的结论

### 4.1 选股（高价值，且可能比 RL 更低风险）

- 支持把同一组高价值因子评估为选股上下文特征候选：
  - `volatility_percentile`
  - `volatility_trend`
  - `price_volume_correlation`
  - `volume_trend`

- 为什么有价值
  - 选股模型需要知道“当前市场更奖励哪类风格”
  - 这些因子能提供：
    - 风险环境
    - 趋势质量
    - 市场参与度
  - 这对 ranker（排序模型，人话：给股票排优先级）通常是高价值上下文

- 风险边界
  - 不能偷看未来
  - 必须继续只用 `latest_complete_trade_date`
  - 必须明确这是“全市场上下文特征”，不是个股独立 alpha

### 4.2 交易计划 / UI / 复盘 / AI 解释（中高价值）

- 支持用于解释层
  - 当前波动分位高不高
  - 波动在升温还是降温
  - 量价是否共振
  - 参与度是否增强

- 为什么有价值
  - 人和 AI 更容易回答：
    - 今天为什么偏防守
    - 为什么今天不该重仓追
    - 为什么这类环境里机会型 trader 更容易失真

### 4.3 正式门禁 / 正式自动决策（当前不建议）

- 当前不建议直接进入：
  - 正式晋升门禁
  - 自动改参数
  - 自动改交易计划

- 原因
  - 现在还处在“判断这几个因子到底值不值钱”的阶段
  - 还远没到能作为正式硬门槛的成熟度

---

## 5）RL probe 是否会污染或影响主链（关键问题，必须先说清）

- 结论
  - **按本方案实施，不会污染正式主链。**

- 但要满足 5 个硬约束：
  - 约束 1：必须使用新的 `observation_schema_version`
    - 人话：新输入配方必须有新名字，不能冒充 `d1_observation_v4`
  - 约束 2：必须使用独立 probe schedule
    - 不允许直接改默认 `config/training_schedule.json`
  - 约束 3：必须写死 `registry_write_enabled = false`
    - 已核实当前 runtime 支持该护栏；测试也已覆盖
    - 人话：就算实验结果很好，也不能自动顶掉正式冠军
  - 约束 4：probe 阶段先走 `regression` 或隔离 `formal`，禁止 `--update-baseline`
    - 人话：先做事实对照，不把实验结果自动扶正
  - 约束 5：任何 probe 结果都不能绕过正式主链
    - 仍必须回到 `offline_eval -> promotion_evidence -> phase25`

- 当前已核实的安全依据
  - `zservices/training/rl_training_runtime.py`
    - 已支持 `meta["registry_write_enabled"] = False`
    - 当 `registry_write_enabled=false` 时，即使 challenger 表现更好，也不会更新正式冠军 registry
  - 现有测试已覆盖：
    - `tests/zservices/training/test_rl_training_runtime.py`
    - `tests/unit/test_run_rl_shadow_reset_diagnostic.py`

- 人话结论
  - probe 会生成实验 artifact / manifest / 报告
  - 但只要按本方案写死隔离边界，它不会改默认冠军、不会改正式训练口径、不会自动影响你平时看的正式主链

---

## 6）推荐目标结构

### 6.1 当前结构 → 目标结构

- 当前结构
  - `market12` 已正式存在
  - `regime_similarity` 已正式复用
  - RL/选股仍主要用 `market6`

- 目标结构
  - 一套统一 `market12` SSOT（单一事实源，人话：唯一真实来源）
  - 少量高价值因子按模块复用：
    - RL：`market6 + market4_probe`
    - 选股：`market4_context_probe`
    - 解释层：固定展示和分析

### 6.2 迁移动线

- 先做文档与边界锁定
- 再做“因子价值研究报告”
- 再做 RL 隔离 probe
- 再做选股上下文 probe
- 最后若结果确有价值，再讨论是否进入正式主线

---

## 7）工作阶段

### Phase 0：方案文档与边界收口

- 状态：已完成
- 目标
  - 把 `market12`、`market6`、RL probe、选股 probe、解释层用途的边界统一写清楚
- 工作项
  - P0-1：确认 `market12` 当前真实落盘与复用现状（状态：已完成）
  - P0-2：确认 RL 当前正式仍只吃 `market6`（状态：已完成）
  - P0-3：确认选股当前仍主要复用 `market6`（状态：已完成）
  - P0-4：确认 probe 不污染主链的 runtime 安全护栏（状态：已完成）
  - P0-5：形成 `fix-rl-6.md` 单文档主方案（状态：已完成）

### Phase 1：高价值因子研究与排序

- 状态：已完成
- 目标
  - 先用事实判断哪些因子最可能值钱，避免一上来就改训练主线
- 工作项
  - P1-1：新增 `market12` 因子研究脚本，输出因子相关性/分层表现（状态：已完成）
  - P1-2：确认 `market4_probe` 最终候选集合（状态：已完成）
  - P1-3：把研究结论沉淀为可复查 JSON / Markdown 报告（状态：已完成）
- 阶段产物目录约定
  - 机器可读结果统一落在：`runtime_data/market12_probe/`
  - 面向人和 AI 的研究报告统一落在：`docs/research/market12_probe/`
  - 命名要求统一带：
    - `feature_profile`
    - `probe_scope`
    - `trade_date_range`
    - `generated_at_bjt`
  - 人话
    - 这样后面新开 AI 窗口也知道去哪里找，不会一会儿在 `runtime_data`，一会儿在根目录乱放。

### Phase 2：RL 隔离 probe

- 状态：进行中
- 目标
  - 验证 `market4_probe` 是否对 RL 真有增量价值
- 工作项
  - P2-1：新增实验 `observation_schema_version`（状态：已完成）
  - P2-2：新增实验 `feature_set_id` 留痕（状态：已完成）
  - P2-3：新增独立 probe schedule（状态：已完成）
  - P2-4：写死 `registry_write_enabled=false`、禁止自动更新正式冠军（状态：已完成）
  - P2-5：优先只在 `opportunistic / explorer` 上做 probe（状态：已完成）
  - P2-6：补容器内 regression / smoke / formal-isolated 验证（状态：部分完成）

### Phase 3：选股上下文 probe

- 状态：未开始
- 目标
  - 验证同一组高价值因子是否对 LGBM / 选股上下文有帮助
- 工作项
  - P3-1：在不偷看未来的前提下把 `market4_probe` 作为全市场上下文候选（状态：未开始）
  - P3-2：补 OOS 对照脚本与报告（状态：未开始）
  - P3-3：判断是否值得进入正式 ranker 候选路线（状态：未开始）

### Phase 4：解释层与清理收口

- 状态：未开始
- 目标
  - 让人和 AI 能真正用起来，并清理无价值临时脚本/入口
- 工作项
  - P4-1：在 briefing / review / AI payload 中补 `market4_probe` 的可解释摘要（状态：未开始）
  - P4-2：同步 README / docs 契约（状态：部分完成）
  - P4-3：删除无价值临时脚本、临时 schedule、重复文档（状态：未开始）

---

## 8）推荐实施方案（最省心）

- 推荐方案
  - 先不碰正式主链
  - 先做 `market4_probe`
  - 顺序固定为：
    - 研究排序
    - RL 隔离 probe
    - 选股上下文 probe
    - 解释层接入

- 当前推荐 `market4_probe`
  - `volatility_percentile`
  - `volatility_trend`
  - `price_volume_correlation`
  - `volume_trend`

- 为什么推荐
  - 和当前 `market6` 重叠相对更低
  - 更像“结构信息”，而不是“再描述一遍趋势标签”
  - 更贴近“什么时候该进攻 / 什么时候该保命”

### 8.1 与 `112233.md` 的关系（本轮复核结论）

- `112233.md` 里有参考价值，但不应并入 `fix-rl-6` 第一阶段一起做
- 当前关系判断
  - `fix-rl-6`
    - 核心问题：`market12` 里哪些新增因子真的值钱，是否值得给 RL / 选股增加新输入
  - `112233.md`
    - 核心问题：RL 训练速度、奖励函数、采样效率、PPO 参数是否该优化
- 为什么先分开
  - 如果把“新输入价值验证”和“奖励/采样/超参优化”同时开工，最终即使结果变好，也很难知道到底是谁起了作用。
  - 这会直接影响后续炒股赚钱判断：你无法确认是“市场结构信息更有用”，还是“训练配方凑巧更猛”。
- 当前建议
  - `fix-rl-6` 先完成：
    - `Phase 1` 高价值因子研究
    - `Phase 2` RL 隔离 probe
  - `112233.md` 对应事项转为后续独立优化线：
    - 奖励函数优化
    - 环境向量化/采样提速评估
    - PPO 超参数调优
- 特别说明
  - `112233.md` 关于“SubprocVecEnv 改动很小、可直接 4-8 倍提速”的说法，当前项目里**不能直接当成既定事实**。
  - 本轮检索未看到正式 RL 主链已接入 `DummyVecEnv / SubprocVecEnv` 的明确实现证据，因此这条最多算“值得后续评估”，不是“现在顺手一起改”。

---

## 9）备选方案（更强但更复杂）

- 备选方案 A
  - RL 和选股同时双线实验

- 备选方案 B
  - 直接把 `market12` 全量并进新 observation schema

- 为什么当前不推荐
  - 变量太多
  - 很难归因
  - 容易拖慢训练
  - 更容易脑裂

---

## 10）关键接口 / 契约建议

- RL probe 新 schema 建议（暂定名，后续实现时确认）
  - `d1_observation_v5_market4_probe`

- RL probe 契约要求
  - 必须在 manifest 中落盘：
    - `observation_schema_version`
    - `feature_set_id`
    - `market_env_feature_profile`
    - `market_env_feature_count`
    - `market_env_probe_features`
    - `registry_write_enabled`
    - `request_purpose`

- 选股 probe 契约要求
  - 必须明确：
    - 来源是 `market_env_daily_facts`
    - 使用的是哪个 `feature_profile`
    - 使用的是哪几个 `market4_probe` 字段
    - 只能使用 `latest_complete_trade_date` 对齐后的信息

---

## 11）测试策略（必须同步修订）

### 11.1 RL probe 必须补的测试

- `tests/zservices/training/test_rl_training_runtime.py`
  - 补：
    - 新 schema 的 `feature_set_id` / `observation_contract` 留痕
    - `registry_write_enabled=false` 时不更新正式冠军

- `tests/unit/test_run_rl_training_from_schedule.py`
  - 补：
    - probe schedule 下命令构造正确
    - `observation_schema_version` 正确透传
    - probe 不误写正式 active task/promotion 语义

- 新增建议测试（后续实现时）
  - `tests/unit/test_market_env_factor_probe_schedule.py`
    - 保护 probe schedule 的隔离边界
  - `tests/unit/test_market_env_probe_observation_contract.py`
    - 保护 `market4_probe` 的 observation 合同不回退

### 11.2 选股 probe 必须补的测试

- `tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py`
  - 补：
    - `market4_probe` 上下文特征的对齐与缺失保护
    - 不偷看未来

### 11.3 解释层必须补的测试

- 若后续接入 briefing / review / cloud payload
  - 必须补对应 unit test
  - 明确只能读现有 SSOT，不得重算第二套环境特征

### 11.4 容器内正式验证口径

- RL probe
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_rl_training_from_schedule.py ..."`

- 小批量 pytest
  - `docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' <tests>"`

---

## 12）废弃代码 / 脚本清理策略

- 当前阶段明确不建议
  - 新造一条独立的 RL runner
  - 新造一条独立的 market_env factor 导出主链
  - 复制一份 `training_schedule.json` 长期并行维护

- 推荐清理原则
  - probe 若新增临时 schedule / 报告脚本：
    - 命名必须带 `probe` / `diagnostic`
    - 若阶段结束后确认无价值，必须删除
  - 禁止保留“功能已经被正式入口替代”的临时 runner

- 当前可复用而不应新造的入口
  - `tools/run_rl_training_from_schedule.py`
  - `tools/run_rl_high_budget_training.py`
  - `runtime_data/market_env_daily_facts_last.json`
  - `zservices/market_env/regime_similarity_service.py`

---

## 13）停止条件

- 当前阶段的停止条件
  - 文档已锁定边界
  - 研究报告已告诉我们 `market4_probe` 是否真有价值
  - RL probe 已能在不污染主链的前提下跑通
  - 选股 probe 是否值得继续已有初步结论

- 当前明确不做
  - 不直接把 `market12` 全量送进正式 RL 主线
  - 不直接把实验结果自动更新正式冠军
  - 不直接把实验结论写成正式赚钱证据

---

## 14）当前推荐的下一步

- 第一步
  - 按本文档进入 `Phase 1`：先做高价值因子研究与排序

- 第二步
  - 若 `Phase 1` 证据支持，再进入 `Phase 2`：RL 隔离 probe

- 第三步
  - 再决定是否进入 `Phase 3`：选股上下文 probe

- 人话总结
  - 先证明哪些因子真值钱，再决定喂给谁；
  - 先做隔离实验，再讨论是否进正式主链；
  - 这样最稳，也最不容易把项目带偏。
