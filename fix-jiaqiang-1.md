文件路径：fix-jiaqiang-1.md
文件名：fix-jiaqiang-1.md
文件职责：在不破坏当前正式主链的前提下，固化“现有机制去重与根因前置复核 + Bayes/Kelly 扩展 + 监督学习增强 + Team Gate 证据化 + 自动调参研究辅助 + RL 减负迁移动线 + RL 职责收口评估”的统一实施方案，并把 `123RL.txt`、`123炒股思路.docx` 第 3–6 章、`112233.txt` 的有效结论收口到一份防脑裂主方案中。
创建日期：2026-04-15
最近修订：2026-04-15
状态：🟡 活跃方案（修订版，规划已落盘，实施未开始）

# fix-jiaqiang-1：交易能力增强与职责收口统一方案

## 状态说明（当前有效）

- 本轮修订结论
  - `123RL.txt` 继续作为**总方向 / 总纲**使用。
  - `123炒股思路.docx` 第 3–6 章继续作为**机制候选库 / 子方案库**使用。
  - `112233.txt` 继续作为**防重复建设 / 防职责打架提醒**使用。
  - 本轮不走“双主线并行”，也不把 `docx` 的 `P1/P2/P3` 原封不动当成直接实施脚本。

- 当前主判断
  - 先做“现有机制去重 + 根因前置复核”，再吸收高价值增强项。
  - 先把已有层做对，再决定要不要继续加新层。
  - 若 `fix-rl-3` 当前这轮选股因子测试仍在进行，本方案不等待它“全部实施完成”，但阶段 1 的最终根因结论要先吸收该轮测试结果，再正式锁定。
  - 当前最需要防的是：
    - 新增 `replacement gate` 与现有 `reentry governance / seat budget` 重叠；
    - 新增 `trader posterior` 与现有 `profitability_gate` 打架；
    - 在 `crowding` 信号未证实有用前，把 `scarcity_value_score` 直接推进正式排序；
    - 上游选股质量和 trader 同质化还没改善，就急着改下游复杂治理。
    - 把历史遗留数据目录误当成当前正式 SSOT 路径，导致错误补数据或误删正式数据。

- 当前边界
  - 本文档只定义实施顺序、职责边界、映射结论、测试回归与清理纪律。
  - 本文档不授权新增第二套正式训练主链、第二套正式交易主脑、第二套正式评估中心。
  - 本文档不直接替代 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/RL_MAINLINE_GUIDE.md` 的正式契约。

## 本轮实施者阅读顺序（开工前先看）

- 适用范围
  - 这段只服务本轮 `fix-jiaqiang-1` 实施，不是长期 README 入口替代。
  - 若你是新窗口 AI 或新的实施者，先按下面顺序读，不要直接跳某个阶段开做。

- 推荐阅读顺序
  - 第一步：先看 `0）结论小结`
    - 先理解这轮到底想解决什么、为什么和赚钱有关、验收看哪些指标。
  - 第二步：再看 `6.3 实施顺序`
    - 先确认本轮阶段顺序，避免把后置阶段当前置阶段做。
  - 第三步：再看 `6.3.1 实施前 6 个易踩坑检查表`
    - 先确认这次任务会不会踩到影子/正式混线、回灌边界、同质化、测试缺口这些高风险点。
  - 第四步：若涉及 RL 职责迁移、`style_fit / held_action_score / posterior / Team Gate / held`
    - 必须再看 `8.7.1 RL 职责迁移矩阵（草案）`；
    - 先核对这一层当前状态、是否允许正式直用、是否允许 RL 只读参考、是否禁止回灌。
  - 第五步：最后才进入自己负责的阶段章节
    - `8.4` 监督学习增强
    - `8.5` Team Gate 继续证据化
    - `8.6` 自动调参研究辅助
    - `8.7` RL 减负迁移动线固化
    - `8.8` RL 职责收口影子评估

- 开工前最小自检
  - 若你还答不清“这次改动属于哪一层、谁消费、是不是影子、能不能回灌 RL、Docker 怎么验收”，先不要写代码；
  - 先回到 `6.3 / 6.3.1 / 8.7.1` 把口径看清，再进入实施。

## 0）结论小结

- 我们想做什么（目标）
  - 把当前项目收口成一条更清晰的赚钱主线：上游先把选股质量和 trader 差异化做实，中游用 Bayes/Kelly 做证据治理和仓位缩放，下游继续用 Team Gate 做团队调度，RL 只在自己有优势的局部决策里发力。

- 为什么要做（贴近炒股赚钱）
  - 如果现在同时按三份文档各起一套机制，最直接的后果不是“能力更多”，而是“同一件事被多层重复裁决”，最后会出现换仓多、解释多、回测层层加分，但费后收益和晋级证据没有同步变好。

- 做完如何判断有没有用（验收）
  - 至少同时满足：
    - `profitability_after_fee`（费后收益）与正式晋级通过率改善；
    - `stock_selection_quality`（选股质量）和按 trader 切片的质量报表改善；
    - 4 个 trader 的同质化指标不再长期高位卡死；
    - `Team Gate / Bayes / PositionSizing / Promotion Evidence` 的判断理由都能从同一套 SSOT（单一事实源，人话：全项目只认这一份正式口径）追溯；
    - 新能力都能通过 Docker 内正式命令验证，旧重复脚本能按删除纪律安全清理。

## 1）Step 1：需求理解

- 业务目标
  - 目标 1：先提高“找到更合适股票和更合适 trader”的确定性，减少把所有复杂度都压给 RL。
  - 目标 2：提高“该信哪个 trader、该不该换仓、该不该放大仓位”的证据化程度，减少拍脑袋调权。
  - 目标 3：避免后续多人或新 AI 各自照着不同文档开工，做出重复机制和第二主链。

- 影响模块
  - 上游选股与质量：
    - `zservices/training/lgbm_training_runtime.py`
    - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
    - `zservices/training/stock_selection_quality_service.py`
    - `zservices/training/stock_selection_quality_weekly_rollup_service.py`
    - `zservices/trading/trader_universe_policy.py`
  - RL 训练与 serving 主线：
    - `tools/run_rl_training_from_schedule.py`
    - `tools/run_rl_high_budget_training.py`
    - `zservices/training/rl_training_runtime.py`
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
  - Team Gate / 调权 / 仓位治理：
    - `zservices/trading/trading_plan_generation_service.py`
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py`
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`
    - `zservices/trading/market_env_trader_weight_calibration_service.py`
    - `zservices/trading/score_return_calibration_service.py`
    - `zservices/trading/position_sizing_posterior_service.py`
    - `zservices/trading/position_sizing_mode_policy_service.py`
    - `zservices/trading/promotion_evidence_service.py`
  - 云端只读复盘与解释：
    - `runtime_data/review/cloud_review_last.json`
    - `training_post_eval`
    - `paper_trading_window`
    - `zservices/preflight/cloud_review_payload_service.py`
    - `zservices/review/cloud_review_auto_service.py`
    - `zservices/review/cloud_review_reasoning_service.py`
    - `config/prompts/cloud_review_reasoning_v1.json`
  - 日积月累 / 长期记忆（人话：把每天复盘慢慢沉淀成“以后少犯同样错误”的提醒链）：
    - `zservices/preflight/review_case_pack_service.py`
    - `zservices/preflight/review_memory_service.py`
    - `zservices/preflight/strategy_quality_service.py`
    - `zservices/preflight/trading_plan_briefing_service.py`
  - 统一读板 / 新窗口 AI 入口：
    - `zservices/preflight/evaluation_asset_manifest_service.py`
    - `zservices/preflight/context_hub_manifest_service.py`
    - `zservices/preflight/cognitive_asset_manifest_service.py`
    - `zservices/preflight/profit_path_diagnostics_service.py`
  - 必须同步的正式文档 / 契约入口：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - `docs/architecture/RL_MAINLINE_GUIDE.md`

- 输入输出
  - 输入：`123RL.txt`、`123炒股思路.docx` 第 3–6 章、`112233.txt`、当前正式代码主链、当前 SSOT 文档、现有测试保护网。
  - 输出：一份分阶段、可验证、可回滚、可清理的统一实施方案；后续任何人只看本文件，也知道“为什么做、先做什么、做到什么算有效、哪些暂缓、哪些不做”。

- 与系统长期演化的关系
  - 本期优先“最小可验证闭环”，先做高确定、低歧义、已有地基的部分。
  - 本期不做跨层大重构，不推翻当前 `LGBM / RL / Team Gate / PositionSizing / OfflineEval / PromotionEvidence` 正式主链。

## 2）Step 2：方案对比

### 2.1 推荐方案（最省心，当前执行）

- 核心思路
  - 保持当前正式主链不变：
    - `候选/排序 -> per-trader signals -> team fusion -> position sizing -> order builder`
  - 先做“机制去重 + 根因复核”，再按阶段吸收高价值增强项。
  - `123RL.txt` 管总纲，`docx` 管候选机制，`112233.txt` 负责提醒哪些地方不能直接照搬。

- 主要动作
  - 先确认上游选股质量、trader 同质化、`profitability_gate`、`seat_budget`、`reentry governance` 的现状边界；
  - 再扩展已有 Bayes/Kelly 与调权治理；
  - 再增强监督学习在风格适配与动作评分上的作用；
  - Team Gate 先做证据增强与 shadow（影子模式，人话：先观察，不直接改真钱行为）；
  - 自动调参与 RL reward 改造只放研究或影子验证；
  - 模仿学习继续放在准入观察，不进入本轮主线。

- 优点
  - 最不容易脑裂；
  - 复用现有正式入口与测试资产最多；
  - 每一阶段都可以单独验收、单独回退，不会拖垮整条正式主链。

- 缺点
  - 不是“立刻换一套全新架构”；
  - 需要接受“有些建议对，但当前只能先改成证据和诊断，不直接放进正式交易裁决”。

### 2.2 备选方案（更激进，但更容易做乱）

- 核心思路
  - 按 `docx` 的 `P1/P2/P3 + RL 减负` 直接分批上新模块和新 gate；
  - 同时改候选竞争、换仓门槛、trader posterior、RL reward、周期任务。

- 优点
  - 理论上改造速度快，看起来“架构更先进”。

- 缺点
  - 极易和现有 `reentry governance / seat budget / profitability_gate / promotion_evidence` 重叠；
  - 收益如果变化，很难知道到底是哪一层起作用；
  - 更容易造出第二正式裁决层，影响实盘赚钱证据链。

### 2.3 当前结论

- 当前推荐
  - 执行推荐方案，不执行整包照搬方案。

- 当前不推荐
  - 不推荐现在直接按 `P1 -> P2 -> P3` 原样开工；
  - 不推荐现在立即削弱 RL 正式主脑；
  - 不推荐现在同时上 Bandit、模仿学习、全自动调参、完整 reward 重写。

## 3）Step 3：关键确认点

- 当前已确认
  - 用户已同意推荐方案，可以据此修订 `fix-jiaqiang-1.md`。
  - 用户已同意：对已确认无人使用的历史数据目录先清理，不补旧路径数据。
  - 本轮以 `DESIGN.md > 用户指令 > Agents.md` 为最高顺序。
  - 当前正式 RL 主脑已落地，不能被文档口头改判为“只是候选能力”。
  - 当前监督学习、Bayes/Kelly、Team Gate、Promotion Evidence、Cloud Review 都有正式地基，属于“扩展与收口”，不是“从零发明”。

- 本文写死的期内原则
  - 不允许新增第二套正式训练主链；
  - 不允许新增第二套正式交易主脑；
  - 不允许新增第二套 promote/pause 裁决中心；
  - `Team Gate` 只负责权重/启停建议，不直接下单；
  - `PositionSizing` 只负责仓位与缩放，不改选股或 trader 信号语义；
  - `Cloud Review` 继续只做只读解释，不覆盖本地正式赚钱裁决。

- 后续实施时必须再次确认
  - `style_fit`（风格适配）和 `held_action_score`（持仓动作评分）先落在 trader 内部证据层，还是 Team Gate 诊断层；
  - trader 可信度后验到底并入哪条现有证据链，避免另起第二 posterior 主线；
  - 哪些旧脚本在某阶段替代完成后可安全删除。

## 4）Step 4：反脑裂调研

### 4.1 使用的检索关键词

- `123RL`
- `LGBMRanker`
- `raw_return_v1`
- `stock_selection_quality`
- `profitability_gate`
- `reentry_governance`
- `seat_budget`
- `position_sizing_posterior`
- `market_env_weight_policy_mode`
- `signal_homogeneity`

### 4.2 关键命中摘要

- `docs/architecture/RL_MAINLINE_GUIDE.md`
  - 当前正式已明确：4 个 trader 的正式主脑默认切到 `RL incumbent basket serving`。

- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`
  - 当前已有 `seat budget` 与 `capped_reentry` 保护，说明“替换门槛 / 占坑机制”已经部分存在正式治理，不适合无视现状再起第二 gate。

- `zservices/trading/promotion_evidence_service.py`
  - 当前已有 `profitability_gate`，而且是用离线评估和 `equal_weight`（等权基准，人话：最基础的对照组）做保守门禁，说明“trader 值不值得继续信”并非空白地带。

- `zservices/trading/trading_plan_generation_service.py`
  - 当前已有 `market_env_weight_policy_mode=off|shadow|apply`，说明 Team Gate 的学习化 / 证据化已有正式地基。

- `zservices/trading/market_env_trader_weight_calibration_service.py`
  - 当前 MarketEnv→Trader 权重链已经是只读 / 证据优先风格，适合继续增强，不适合再起并行权重中心。

- `zservices/trading/score_return_calibration_service.py`
  - 当前已有 `score -> return` 校准主线，适合承接 trader 可信度和调仓阈值证据，不适合完全另起一条口径。

- `zservices/trading/position_sizing_posterior_service.py` 与 `position_sizing_mode_policy_service.py`
  - 当前已有 Bayes/Kelly 正式闭环，Bayes 扩展更应该是“并入现有链”，不是新发明一个完全平行的 posterior 系统。

- `zservices/training/stock_selection_quality_service.py` 与相关测试
  - 当前仓库已正式跟踪选股质量，说明“先修上游选股质量”有现成事实源和验收口径。

- `zservices/trading/trading_plan_generation_service.py`
  - 当前已经有 `signal homogeneity`（信号同质化，人话：4 个 trader 越来越像）诊断能力，这也是“先解决 trader 同质化”的事实基础。

- `trad_data/unified/raw/index/daily/`
  - 当前指数数据正式目录已经收口到 `index/daily/`。
  - 该目录内同时存在：
    - `index/daily/{SYMBOL}_daily.csv`（正式消费者直接读取的按指数单文件）；
    - `index/daily/{YYYYMMDD}_index_daily.csv`（用于回放 / 自愈 / 聚合的按交易日日快照）。
  - `index/symbol/` 不是当前正式消费者路径，属于历史遗留目录。

- `trad_data/unified/raw/stock/fundamental/`
  - 当前正式路径已经收口为：
    - `stock/fundamental/{SYMBOL}_fundamental.csv`
    - `stock/fundamental/daily/{YYYYMMDD}_fundamental.csv`
  - `stock/fundamental/symbol/` 不是当前正式消费者路径，属于历史遗留目录。

### 4.3 调研结论

- 当前判断
  - 这是**复用 + 扩展 + 少量替换旧证据字段**，不是推翻重建。

- 具体选择
  - 复用：正式 RL serving、Promotion Evidence、Team Gate、Bayes/Kelly 主链。
  - 扩展：选股质量诊断、trader 可信度证据、风格适配评分、持仓动作评分、Team Gate 解释字段。
  - 暂不替换：RL 主脑默认口径、Order Builder 内的正式座位 / reentry 保护。

### 4.4 `112233.txt` 复核意见吸收结论

- 采纳
  - 两份文档方向一致，不必二选一。
  - 不能照搬 `docx` 的 `P1/P2/P3`。
  - `scarcity_value_score` 必须先验证 `crowding` 信号是否真有信息量。
  - `replacement gate` 不能与现有 `reentry governance / seat budget` 重复建设。
  - `trader posterior` 不能与现有 `profitability_gate` 打架。
  - 当前最紧迫根因仍是：上游选股质量、trader 同质化。

- 不直接照搬
  - 不把“先做 P1”原样作为当前实施顺序；
  - 不把 `docx` 里建议的新模块名直接视为最终模块边界。

## 5）Step 5：契约优先（Contract First）

### 5.1 当前正式 SSOT（单一事实源）

- 正式 trader 主脑口径
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `runtime_data/trader_rl_incumbent_registry.json`

- 正式 Team Gate / 调权口径
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/market_env_trader_weight_policy_last.json`
  - `runtime_data/trading_plan_arbitration_weights_last.json`

- 正式 Bayes/Kelly 口径
  - `runtime_data/score_return_calibration_last.json`
  - `runtime_data/position_sizing_posterior_last.json`
  - `runtime_data/position_sizing_mode_policy_last.json`

- 正式选股质量 / trader 差异化口径
  - `runtime_data/stock_selection_quality_last.json`
  - `runtime_data/stock_selection_quality_weekly_rollup_last.json`
  - `runtime_data/stock_selection_by_trader.json`
  - Team diagnostics 正式 `last.json` 路径当前未确认，后续如要纳入 SSOT，必须先以代码实际落盘路径为准补文档，不允许先写死占位路径。

- 正式 promote / pause 口径
  - `runtime_data/promotion_evidence_last.json`
  - `zservices/trading/promotion_evidence_service.py` 生成的正式产物

### 5.2 本方案允许扩展的契约

- 允许新增
  - trader 可信度诊断字段；
  - regime 条件可信度字段；
  - `style_fit` 评分字段；
  - `held_action_score` 评分字段；
  - Team Gate shadow 解释字段；
  - 自动调参研究报告字段；
  - `scarcity / replacement` 的诊断字段与只读研究字段。

- 不允许新增
  - 第二套正式 trader 主脑入口；
  - 第二套正式 promote/pause 裁决口径；
  - 第二套正式 Bayes posterior 最新口径；
  - 绕过 `README / PROJECT_CONTRACTS / latest.json` 的私有证据链。

### 5.3 本轮必须同步的正式入口（防后续新 AI 再调研）

- `README.md`
  - 负责告诉新人：当前长期主线不只是“RL 已经正式上岗”，还包括“下一阶段怎么逐步给 RL 减负、哪些模块会接手职责”。
  - 必须明确：
    - `fix-jiaqiang-1.md` 是当前增强主线施工图；
    - `RL_MAINLINE_GUIDE.md` 讲“当前 RL 正式是什么”；
    - `PROJECT_CONTRACTS.md` 讲“后续正式契约怎么收口”。

- `docs/architecture/PROJECT_CONTRACTS.md`
  - 负责写死：
    - 目标结构；
    - 数据交互边界；
    - 云端复盘、长期记忆、赚钱诊断的同步要求；
    - 哪些字段是项目直接用、哪些可给 RL 只读参考、哪些禁止回灌。

- `docs/architecture/RL_MAINLINE_GUIDE.md`
  - 负责提醒：
    - 当前正式默认仍是 `RL incumbent basket serving`；
    - 但长期方向不是“让 RL 永远继续背所有职责”，而是按本方案逐步把上游、中游、团队层职责迁出。

- 当前不单独再建新总文档
  - 原因：如果再起第 4 份主说明书，最容易让新人不知道到底先看哪份。
  - 结论：`方案看 fix-jiaqiang-1`，`正式入口看 README`，`正式契约看 PROJECT_CONTRACTS`，`当前 RL 主线看 RL_MAINLINE_GUIDE`。

## 6）Step 6：集成设计

### 6.1 当前结构 → 目标结构

- 当前结构
  - 监督学习、RL、Team Gate、Bayes/Kelly、Promotion Evidence、Cloud Review 都已存在；
  - 但“谁负责找机会、谁负责给证据、谁负责换仓保护、谁负责真钱门禁”还需要继续收口。

- 目标结构
  - 上游监督学习：更负责“找哪些票、哪些 trader 更适合、哪些动作更值得做”；
  - Bayes/Kelly：更负责“值不值得信、值不值得换、该不该放大”；
  - Team Gate：更负责“在当前市场该多信谁、钱怎么在 trader 之间分”；
  - Order Builder：继续负责正式执行约束，如 `seat budget`、`reentry governance`；
  - Promotion Evidence：继续负责项目级真钱门禁；
  - RL：更聚焦 trader 内局部动态决策；
  - Cloud Review：继续做只读复盘，不直接改生产。

### 6.2 当前实施优先级（第一到第七）

- 优先级 1：现有机制去重与根因前置复核
  - 目标：先确认上游选股质量、trader 同质化、`profitability_gate`、`seat_budget`、`reentry governance` 的边界，不让后续增强重复建设。

- 优先级 2：阶段 2 判定的第一优先增强项（Bayes/Kelly 或 监督学习）
  - 目标：若主根因偏“该信谁 / 该不该换 / 该不该放大”的证据治理，就先做 Bayes/Kelly；若主根因偏“票池质量 / trader 风格适配 / 动作评分”，就先做监督学习。

- 优先级 3：阶段 2 判定的第二优先增强项（另一侧）
  - 目标：在第一优先增强项落稳后，再补齐另一侧，避免上下游同时混改导致收益归因混乱。

- 优先级 4：Team Gate 继续证据化
  - 目标：在已有 `off|shadow|apply` 地基上增强权重证据与解释，不新增第二权重中心。

- 优先级 5：自动调参只做研究辅助
  - 目标：缩小搜索空间，产出候选方案，不直接改正式配置与真钱入口。

- 优先级 6：RL 减负迁移动线与回灌规则固化
  - 目标：先写清 RL 哪些职责迁出、谁接手、项目怎么用、哪些输出能作为 RL 只读参考，避免边做边猜。

- 优先级 7：RL 职责收口影子评估与专项参数适配
  - 目标：先判断 RL 是否值得进一步缩回“trader 内局部动态决策”，再让 reward（奖惩，人话：训练里什么行为加分、什么行为扣分）与训练超参只服务于收口后的新职责。

### 6.3 实施顺序（按“最容易 + 最确定 + 前置项”执行）

- 第 0 阶段：文档、契约、测试基线先固化
- 第 1 阶段：现有机制去重与根因前置复核
- 第 2 阶段：根因分流决策
- 第 3 阶段：Bayes/Kelly 扩展 或 监督学习增强（由阶段 2 决定先后）
- 第 4 阶段：Team Gate 证据增强
- 第 5 阶段：自动调参研究辅助
- 第 6 阶段：RL 减负迁移动线与回灌规则固化
- 第 7 阶段：RL 职责收口影子评估与专项参数适配
- 第 8 阶段：延后候选池复核（含模仿学习、Bandit 等）

- 阶段 2 的分流规则
  - 若阶段 1 结论显示：上游 `stock_selection_quality` 与 trader 同质化仍是主根因；
    - 先做监督学习增强，再做 Bayes/Kelly 扩展。
  - 若阶段 1 结论显示：上游质量已基本可用，但“该信谁 / 该不该换 / 该不该放大”的证据治理更薄弱；
    - 先做 Bayes/Kelly 扩展，再做监督学习增强。
  - 这样做的目的不是拖慢开发，而是避免“先把证据层做漂亮，但上游票池问题还没解决”。

- RL 减负的总顺序
  - 先把监督学习、Bayes/Kelly、Team Gate 的输出做成稳定影子证据；
  - 再决定哪些输出由项目正式直接使用；
  - 再决定哪些输出允许作为 RL 的只读参考输入；
  - 最后才允许取消 RL 对应旧职责，并进入 reward / 训练参数专项适配。

- 实施入口强提醒
  - 凡是进入第 3–7 阶段的实施者，开工前必须先看 `6.3.1 实施前 6 个易踩坑检查表`；
  - 若本次改动涉及 RL 职责迁移、`style_fit / held_action_score / posterior / Team Gate / held` 语义，还必须同时看 `8.7.1 RL 职责迁移矩阵（草案）`；
  - 未完成这两步核对，不应直接进入代码实现。

### 6.3.1 实施前 6 个易踩坑检查表（实施者开工前必看）

- 使用方式
  - 这不是“文档最后的复盘总结”，而是实施前的开工检查单；
  - 人话：
    - 先看这张表，是为了防止“这一章看起来能做，我就直接做”；
    - 只有先把坑绕开，后面的增强才更可能真的改善赚钱链路，而不是只把解释做复杂。

- 坑 1：字段有人产出，但正式消费者不清楚
  - 具体会造成什么后果：
    - 报告里出现很多新字段，但正式候选、持仓、调权、复盘并没有稳定消费；
    - 结果是“看起来做了增强”，实际真钱行为没变，或者每个窗口都按自己理解乱接线。
  - 开工前必须自问：
    - 这次新增字段谁生成、谁消费、写到哪里、是正式直用还是只进诊断层？
    - 若不进正式链，为什么还值得做？
  - 禁止误做：
    - 只补产出，不补消费链说明；
    - 只改代码，不回写 `README / PROJECT_CONTRACTS / RL_MAINLINE_GUIDE / 本方案` 对应入口。
  - 通过标准：
    - 能在文档里一句话说清“生成者 / 消费者 / SSOT / Docker 验收口径”。

- 坑 2：影子链偷偷混成正式链
  - 具体会造成什么后果：
    - 本来只是观察用的评分或解释，被静默写进正式排序或正式执行；
    - 结果会让收益变化无法归因，后面很难判断到底是新能力真有用，还是误改了主链。
  - 开工前必须自问：
    - 这次是 shadow（影子模式，人话：先观察，不直接改真钱行为）字段，还是正式裁决字段？
    - 若要进正式链，前面是否已经有影子验证和 Docker 验收？
  - 禁止误做：
    - 把 `style_fit / held_action_score / Team Gate` 解释字段直接并进正式主排序；
    - 让研究脚本、诊断脚本静默改正式配置。
  - 通过标准：
    - 代码、文档、测试三处都能看出“它到底是影子还是正式”。

- 坑 3：4 个 trader 名义分工，实际做成同一套脑子
  - 具体会造成什么后果：
    - 看起来系统有 4 个 trader，实际上候选、持仓阈值、调权解释越来越像；
    - 一旦行情切换，容易一起失效，分散风险的作用会变弱。
  - 开工前必须自问：
    - 这次改动是否真的保留了 per-trader 差异，而不是只换了字段名？
    - 对 `stable / trend / opportunistic / explorer` 的区别，落在候选层、动作层、posterior、Team Gate 的哪一层？
  - 禁止误做：
    - 4 个 trader 共用同一套候选规则、同一套 held 阈值、同一套 Team Gate 解释却宣称“风格已迁移”。
  - 通过标准：
    - 能说明这次改动如何影响 trader 差异，并能对应到 `homogeneity / stock_selection_quality / role_identity` 相关读板或测试。

- 坑 4：回灌边界被悄悄破坏
  - 具体会造成什么后果：
    - 表面上说 RL 减负，实际上又把上游候选、最终调权、最终门禁结果换个名字喂回 RL；
    - 结果是 RL 又重新变成“什么都学、什么都背”的主脑，训练更难、归因更乱。
  - 开工前必须自问：
    - 这次字段属于“项目直用 / RL 只读参考 / 禁止回灌”哪一类？
    - 是否和 `8.7.1` 对应层的定义一致？
  - 禁止误做：
    - 把最终 `Team Gate`、最终 `capital_scale_hint`、最终门禁结论伪装成 RL observation。
  - 通过标准：
    - 能逐项对照 `8.7.1` 说明“为什么能回灌”或“为什么不能回灌”。

- 坑 5：报告更丰富，但归因更混乱
  - 具体会造成什么后果：
    - 每一层都能输出解释，但一旦收益变差，没人知道是上游选股、Bayes、Team Gate 还是 RL 局部动作出了问题；
    - 结果是复盘越来越花，赚钱根因越来越难修。
  - 开工前必须自问：
    - 这次改动上线后，读板顺序是更清楚，还是又多了一层“看起来都有关”的解释？
    - 是否已经同步到 `cloud_review / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 的分层归因入口？
  - 禁止误做：
    - 只新增解释字段，不同步读板顺序；
    - 让云端反馈或长期记忆继续按“先看 RL”老路径归因。
  - 通过标准：
    - 新字段能明确归到“候选 / 风格适配 / posterior / Team Gate / RL 保留层”中的一层。

- 坑 6：测试和契约没跟上，最后靠印象施工
  - 具体会造成什么后果：
    - 当前窗口觉得自己改对了，下一窗口因为没看到契约和测试，就按另一套理解继续改；
    - 结果是同一能力反复返工，甚至把正式主链改坏。
  - 开工前必须自问：
    - 这次改动的最小文档入口、最小 Docker 测试集合、回滚点是什么？
    - 如果今天停在一半，下一位接手的人能不能看懂？
  - 禁止误做：
    - 只改代码不补文档；
    - 只在宿主机验证，不给 Docker 正式口径；
    - 没有回滚口径就直接宣称“已落地”。
  - 通过标准：
    - 本轮改动能落到“文档入口 + Docker 验收 + 回滚条件”三件套。

- 进入实施前的最小停止条件
  - 若上面 6 条中任一条答不清，必须先补文档或先缩小任务，不允许直接开工；
  - 若本次改动跨到多个坑，必须优先处理“影子/正式边界”和“回灌边界”，因为这两项最容易直接伤到正式赚钱链路。

### 6.4 对现有机制的影响评估（防脑裂重点）

- 对 RL 正式主脑的影响
  - 不改当前 `RL incumbent basket serving` 正式默认口径。
  - 新方案只允许新增 shadow 证据、职责边界说明、影子回放比较。
  - 风险：如果过早动 RL 正式入口，会让收益变化无法归因。
  - 结论：当前阶段**只评估，不替换**。

- 对 Team Gate / arbitration / seat budget / reentry governance 的影响
  - `replacement_advantage_score`、`scarcity_value_score` 这类想法，只能先做诊断和研究字段。
  - 正式的座位预算、回补保护仍由 `trading_plan_generation_service_order_builder.py` 负责。
  - 风险：如果把新 gate 直接做成第二道正式门，可能出现“前面说能换，后面又挡住”或“前后口径不一致”。
  - 结论：当前阶段**只允许增强解释，不允许复制执行门禁**。

- 对 `profitability_gate / promotion_evidence` 的影响
  - trader posterior 只能作为“更细的证据补充”，不能另起一套 promote/pause 裁决。
  - 风险：如果另起第二判断中心，会出现“Bayes 说该放大，Promotion Evidence 说先暂停”的冲突。
  - 结论：当前阶段**只允许并入现有证据链，不允许新建第二门禁中心**。

- 对 Bayes/Kelly 正式链路的影响
  - 继续复用 `score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy`。
  - 若未来需要 trader posterior，也优先并入这条证据链或其邻接诊断层。
  - 风险：若单独建平行 posterior service，会把“证据更新”和“真钱门禁”拆成两套口径。
  - 结论：当前阶段**扩展现有链，不新增平行主链**。

- 对上游选股质量与 trader 同质化的影响
  - 新方案明确把这两项列为前置核查项。
  - 风险：若上游不改善，下游证据层只会更会解释亏损，不会更会赚钱。
  - 结论：当前阶段**先查根因，再叠能力**。

- 对 Cloud Review 的影响
  - 仍保持只读复盘与研发辅助定位。
  - 风险：若让 Cloud Review 直接改正式口径，会破坏当前“只读解释层”边界。
  - 结论：当前阶段**不改变只读定位**。

### 6.5 `123炒股思路.docx` 第 3–6 章逐条映射清单

#### A. 保留并融入当前主方案

- 分层职责定版
  - 保留内容：监督学习找机会，Bayes 校准可信度，Kelly 决定押多大，RL 做 trader 内局部动态决策，Team Fusion 做团队资本分配，Cloud Review 做只读复盘。
  - 融入方式：作为本方案的总架构分工，写入 `6.1` 目标结构。
  - 价值：能减少“多层都在重复打分”的浪费。

- 分层验收 / 最小闭环 / 逐层放权
  - 保留内容：每层只回答一个核心问题，逐层验证，不一次性全自动。
  - 融入方式：写入阶段顺序与各阶段验收标准。
  - 价值：能知道“是选股问题、调权问题，还是仓位问题”，便于直接定位影响赚钱的根因。

- 周期任务分频
  - 保留内容：日频推理、周频证据更新、月频监督学习训练、按需 RL 高预算重训。
  - 融入方式：写入各阶段验收与后续实施节奏。
  - 价值：避免高频过拟合和无效重训。

- Bayes 扩展到 trader / regime / 调仓阈值
  - 保留内容：Bayes 不只做单票仓位，也做 trader 可信度、regime 条件可信度、调仓证据。
  - 融入方式：进入优先级 2 或优先级 3，具体先后由阶段 2 决定；但必须并入现有 `score_return_calibration / position_sizing_posterior / position_sizing_mode_policy` 证据链。
  - 价值：能让“该信谁、该不该换、该不该放大”更有证据。

- 监督学习扩展到风格适配与持仓动作评分
  - 保留内容：`style_fit`、`held_action_score`。
  - 融入方式：进入优先级 2 或优先级 3，具体先后由阶段 2 决定；先做契约和诊断，不直接变成第二交易主脑。
  - 价值：能减轻 RL 的动作学习负担，更容易把“继续拿 / 减仓 / 退出”做成可解释问题。

- `scarcity / replacement` 的思路本身
  - 保留内容：相对优势、机会稀缺、替换成本这些“资本分配视角”。
  - 融入方式：先作为研究字段和诊断字段，不能直接越级变成正式 gate。
  - 价值：后续若验证有效，可以减少无效调仓和席位浪费。

- RL 减负方向（D1-D4）的原则
  - 保留内容：收紧 RL 输出契约、缩小候选范围、别让 reward 承担全系统最优、让目标仓位更像意图而非最终资本答案。
  - 融入方式：进入优先级 6–7，先固化迁移动线与回灌规则，再做影子评估，最后视证据决定是否进入参数专项。
  - 价值：若未来成立，可降低 RL 训练难度，提高稳定性。

#### B. 建议延后（主方案全部完成后再看）

- `scarcity_value_score` 直接进正式排序 / gate
  - 延后理由：`crowding` 信号当前还没证明有真实 alpha（有效赚钱信息，人话：它是否真能帮你更会赚钱还没证实）。
  - 延后条件：先做只读字段、诊断报表、分窗口有效性验证，再决定要不要进入正式排序。

- `replacement_advantage_score` 直接进正式 Team Gate
  - 延后理由：当前项目已有 `reentry governance / seat budget`，先要做机制去重，否则容易重复裁决。
  - 延后条件：先完成第 1 阶段边界梳理，再决定是否只做解释字段，还是做单点增强。

- 单独的 Bandit 方案
  - 延后理由：当前 Team Gate 已有 `off|shadow|apply` 地基，先把现有证据化做厚更划算。
  - 延后条件：先证明当前权重治理解释字段仍不足，再考虑 shadow Bandit。

- 模仿学习
  - 延后理由：当前更急的是把老师数据、收益证据、职责边界先稳定下来。
  - 延后条件：必须先有稳定“老师动作”样本，且老师动作已被正式赚钱证据验证。

- execution intelligence（更复杂执行智能）
  - 延后理由：当前根因主要还在上游选股质量和 trader 同质化，不在执行层。
  - 延后条件：先证明上游与中游已稳定盈利，但执行损耗仍明显拖累收益。

- “资本市场化”的 trader 预算竞争机制
  - 延后理由：当前已有 Team Gate、Promotion Evidence、seat budget，继续加市场化预算机制容易让项目职责更复杂。
  - 延后条件：先证明当前治理层已稳定，但 trader 资本分配仍明显低效。

- RL reward 四段式完整重写
  - 延后理由：当前尚未证明上游和中游增强已稳定输入；现在重写 reward，容易把原因混在一起。
  - 延后条件：先完成阶段 1–4，再决定是否需要专项 reward 实验。

#### C. 建议放弃（不进入当前路线）

- 把 `docx` 的 `P1/P2/P3` 原封不动当实施脚本
  - 放弃理由：它是机制候选库，不是结合当前代码现状后的正式施工图；直接照搬会与现有主链重叠。

- 单独新建一条正式 `trader_posterior_service.py` 主链
  - 放弃理由：当前项目已有 `profitability_gate`、`score_return_calibration`、`position_sizing_posterior` 等正式证据链；再起独立主链很容易形成第二裁决中心。

- 在 `crowding` 信号未验证前，直接把 `scarcity_value_score` 当正式硬门槛
  - 放弃理由：这会把“概念上合理”误当成“正式可赚钱”，风险是增加复杂度但不增加收益。

- 在没理清 `reentry governance / seat budget` 前，再加一套正式 `replacement gate`
  - 放弃理由：极易造成职责重叠和前后口径冲突。

- 当前阶段直接削弱 RL 正式主脑
  - 放弃理由：当前证据还不足以支持立即反转正式主线，先做影子评估更稳。

### 6.6 RL 减负迁移动线与回灌规则（必须先写清）

- 设计目标
  - 让 RL 从“什么都负责”逐步收口到“trader 内局部动态决策”。
  - 让接手模块的输出先变成项目正式能力，再决定是否给 RL 只读参考。
  - 禁止出现“表面上给 RL 减负，实际又把同样职责换个字段喂回 RL”的假减负。

- 总原则
  - 先定职责，再定 reward / 训练超参；
  - 先影子验证，再正式接管；
  - 先项目直接用，再评估是否回灌 RL；
  - 任何回灌 RL 的字段都必须是只读输入，不得反向改写正式裁决；
  - 任何最终门禁 / 最终资本答案，都不允许作为 RL 当前阶段的直接学习目标。

- 三类输出使用规则
  - 第一类：项目直接使用，当前不回灌 RL
    - `capital_scale_hint`
    - 最终 `trader weight`
    - 最终 `Team Gate` 结论
    - `seat_budget / reentry governance` 的正式执行门禁
    - 原因：这些属于项目最终裁决层，若直接回灌 RL，容易把已经移走的职责重新学回去。
  - 第二类：项目先用，允许作为 RL 的只读参考输入
    - `style_fit`
    - `held_action_score`
    - 稳定版 `trader posterior`
    - 稳定版 `regime posterior`
    - 已验证有效的 `crowding / scarcity` 诊断字段
    - 原因：这些更像上下文证据，能帮助 RL 在更清楚的语境里做局部动作。
  - 第三类：当前阶段禁止回灌 RL
    - `promotion_evidence` 最终建议
    - `profitability_gate` 最终通过 / 失败结论
    - 最终 replacement / execution enforce 结果
    - 原因：这些属于后验裁决结果，容易造成循环依赖和“学会系统怎么判我”而不是“学会怎么做更好的局部交易动作”。

- 分步迁移动线（推荐顺序）
  - 第一步：先从 RL 身上移走“候选质量责任”
    - 由监督学习优先接手：
      - 哪只票更值得进入候选；
      - 哪只票更适合哪个 trader；
      - 哪些持仓动作更值得做。
    - RL 暂时保留局部动作选择，但不再承担“候选池本身强不强”的核心责任。
  - 第二步：再从 RL 身上移走“全局可信度责任”
    - 由 Bayes/Kelly 接手：
      - trader 可信度；
      - regime 条件可信度；
      - 是否值得调仓的证据阈值；
      - 是否值得放大仓位。
    - RL 不再承担“我最近是否全局值得信”的学习任务。
  - 第三步：最后从 RL 身上移走“团队资本分配责任”
    - 由 Team Gate / PositionSizing 接手：
      - trader 权重分配；
      - 团队层风险预算；
      - 最终仓位放大 / 缩小。
    - RL 只保留 trader 内局部动作意图。

- 每一步迁移的准入条件
  - 新接手模块必须先有影子输出与可回放证据；
  - 至少 1 轮 Docker 正式回放 / 定向测试通过；
  - 不能与现有 `profitability_gate / promotion_evidence / seat_budget / reentry` 冲突；
  - 必须能明确说清：
    - 该字段谁生成；
    - 谁消费；
    - 是否回灌 RL；
    - 如果效果变差，如何回滚。

- RL reward / 训练参数专项适配触发条件
  - 只有当以下条件同时满足，才允许正式立项：
    - 至少一批 RL 职责已经明确迁出并由其他模块稳定接手；
    - 新职责的 observation / action / output 契约已经固定；
    - 阶段 7 的影子验证表明“职责收口方向成立”；
    - 当前收益变化能区分“结构变化”与“参数变化”。
  - 触发后优先检查的参数
    - reward 结构
    - `ent_coef`
    - `turnover_penalty_coef`
    - 动作步长 / 目标仓位意图边界
    - 与新 observation 契约绑定的辅助奖励项
  - 当前不允许的做法
    - 在职责还没收口前，先大改 reward；
    - 与上游因子大改、Team Gate 大改、Bayes 证据大改同时混改 reward；
    - 把最终项目裁决结果直接当 RL 当前阶段的主要学习目标。

### 6.7 RL 变化后的配套影响面（实施时必须同步）

- 云端 AI 反馈链
  - 影响模块：
    - `zservices/preflight/cloud_review_payload_service.py`
    - `zservices/review/cloud_review_auto_service.py`
    - `zservices/review/cloud_review_reasoning_service.py`
    - `config/prompts/cloud_review_reasoning_v1.json`
  - 必须同步的变化：
    - `training_post_eval` 不再只盯 RL 训练本身；
    - 必须先按“上游选股质量 -> trader 同质化 -> Bayes/Kelly 可信度 -> Team Gate / 仓位治理 -> RL 局部动作”顺序排查；
    - 发给云端的事实要继续是综合信息，而不是退回成“只发 RL 训练报告”。
  - 不这样做的后果
    - 云端 AI 容易把本来属于上游或中游的问题，误判成 RL 单点问题，直接误导后续调优。

- 日积月累 / 长期记忆链
  - 影响模块：
    - `zservices/preflight/review_case_pack_service.py`
    - `zservices/preflight/review_memory_service.py`
    - `zservices/preflight/strategy_quality_service.py`
    - `zservices/preflight/trading_plan_briefing_service.py`
  - 必须同步的变化：
    - 案卷里要能标出“本次主因属于哪一层”；
    - 长期记忆里要能累计“重复犯错的层级”；
    - 次日简报只继续做提醒，不直接变成第二裁决中心。
  - 不这样做的后果
    - 项目会记住“经常出错”，但记不住“到底是选股错、Bayes 错、Team Gate 错，还是 RL 错”，后面很难真正修到赚钱根因。

- 统一读板 / 新窗口 AI 入口
  - 影响模块：
    - `zservices/preflight/evaluation_asset_manifest_service.py`
    - `zservices/preflight/context_hub_manifest_service.py`
    - `zservices/preflight/cognitive_asset_manifest_service.py`
    - `zservices/preflight/profit_path_diagnostics_service.py`
  - 必须同步的变化：
    - 问题卡和固定阅读顺序要从“先看 RL”改成“先分层，再归因”；
    - 赚钱诊断要逐步具备“上游损耗 / posterior 损耗 / Team Gate 损耗 / 执行与 seat 损耗”的分层解释。
  - 不这样做的后果
    - 新窗口 AI 仍然会按旧世界观排查，等于每次都要重新 grep 代码和猜职责。

- 正式文档 / 契约入口
  - 影响文档：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - 必须同步的变化：
    - README 负责“新窗口先看什么”；
    - PROJECT_CONTRACTS 负责“正式字段和交互红线是什么”；
    - RL_MAINLINE_GUIDE 负责“当前 RL 正式口径不变，但长期收口方向已明确”。
  - 不这样做的后果
    - 后续实现者最容易只改代码不改入口文档，新 AI 接手时还会沿着旧说明书继续做。

### 6.7.1 配套影响面同步清单（完成状态，防遗漏）

- `[已完成]` 正式入口文档同步
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/RL_MAINLINE_GUIDE.md`

- `[已完成]` 关键 howto 同步
  - `docs/howto/evaluation_entrypoints.md`
  - `docs/howto/rl_role_contracts_and_style_divergence.md`
  - `docs/howto/rl_training_workspace.md`

- `[待开始]` 云端 AI 反馈链字段同步
  - `cloud_review_payload_service`
  - `cloud_review_auto_service`
  - `cloud_review_reasoning_service`
  - `cloud_review_reasoning_v1.json`

- `[待开始]` 案卷 / 长期记忆链字段同步
  - `review_case_pack_service`
  - `review_memory_service`
  - `strategy_quality_service`
  - `trading_plan_briefing_service`

- `[待开始]` 统一读板 / 新窗口 AI 入口同步
  - `evaluation_asset_manifest_service`
  - `context_hub_manifest_service`
  - `cognitive_asset_manifest_service`
  - `profit_path_diagnostics_service`

- `[待开始]` 对应测试与 smoke 入口同步
  - 认知层最小单测清单
  - `cognitive_review_smoke`
  - `build_evaluation_asset_manifest`
  - `build_profit_path_diagnostics`

- 使用纪律
  - 以后凡是改 `6.7` 里任何一条影响链，都必须同步勾选这个清单。
  - 若只改生产服务、没改这里的状态，视为文档未完成，不允许宣称该阶段已收口。

### 6.7.2 最小字段命名与消费者对齐清单（实施前先按这个补）

- 云端 AI 反馈链
  - 推荐最小字段
    - `review_request.rootcause_order`
    - `review_request.responsibility_split_hint`
    - `formal_evidence_summary.stock_selection_quality`
    - `formal_evidence_summary.position_sizing_posterior`
    - `formal_evidence_summary.team_gate_context`
    - `formal_evidence_summary.profit_path`
  - 主要消费者
    - `cloud_review_reasoning_service`
    - 外部云端 AI / 桥接层
    - `training_post_eval` 场景读板
  - RL 可见性 / 边界
    - 当前属于项目解释层，不是 RL 训练目标
    - 允许作为人工 / AI 复盘输入，不允许直接回灌 RL

- 案卷 / 长期记忆链
  - 推荐最小字段
    - `review_case_pack.governance_summary.responsibility_split_summary`
    - `review_case_pack.governance_summary.cloud_review_focus_order`
    - `review_case_pack.governance_summary.analysis_appendix_references[*].owner_layer`
    - `review_case_pack.governance_summary.analysis_appendix_references[*].owner_module`
    - `review_case_pack.governance_summary.analysis_appendix_references[*].rl_feedback_policy`
    - `review_memory.pattern_memory[*].responsibility_layer`
    - `review_memory.pattern_memory[*].owner_module`
    - `review_memory.pattern_memory[*].evidence_mode`
    - `strategy_quality.top_issue_codes[*].responsibility_layer`
    - `strategy_quality.top_issue_codes[*].owner_module`
    - `strategy_quality.top_issue_codes[*].evidence_mode`
    - `trading_plan_brief.active_experience_warnings[*].responsibility_layer`
  - 主要消费者
    - `cloud_review_payload_service`
    - `review_memory_service`
    - `strategy_quality_service`
    - `trading_plan_briefing_service`
    - 人工复盘 / 新窗口 AI
  - RL 可见性 / 边界
    - 默认只用于项目复盘与提醒
    - 不得直接变成 RL 训练标签

- 统一读板 / 新窗口 AI 入口
  - 推荐最小字段
    - `evaluation_asset_manifest.question_cards[*].rootcause_layers`
    - `evaluation_asset_manifest.question_cards[*].recommended_read_order`
    - `profit_path_diagnostics.aggregate.upstream_selection_loss`
    - `profit_path_diagnostics.aggregate.posterior_sizing_loss`
    - `profit_path_diagnostics.aggregate.team_gate_loss`
    - `profit_path_diagnostics.aggregate.execution_constraint_loss`
  - 主要消费者
    - `evaluation_asset_manifest_service`
    - `context_hub_manifest_service`
    - `cognitive_asset_manifest_service`
    - `profit_path_diagnostics_service`
    - Web `诊断` 页与新窗口 AI
  - RL 可见性 / 边界
    - 这是项目级读板资产，不是 RL 训练输入
    - 若未来要给 RL 看，只能先走 `6.6` 的“只读参考”审批口径

- 统一验收要求
  - 每补一组字段，都必须同时说明：
    - 谁生成；
    - 谁消费；
    - 是否允许 RL 只读参考；
    - 若不生效，是否影响正式交易；
    - Docker 里用哪条命令或哪组测试证明“没有把主链改坏”。

### 6.7.3 配套影响面的最小测试与 smoke 清单（实施时照这个补）

- 云端 AI 反馈链
  - 重点验证什么
    - `training_post_eval` 的固定阅读顺序已切到“先分层、后归因”
    - payload 新字段不会破坏既有场景
    - 自动补触发只做只读归因，不改正式交易语义
  - 优先测试 / 脚本
    - `tests/unit/zservices/test_scheduler_trader_plan_export_cloud_review.py`
    - `tests/unit/zui/test_cloud_review_settings_page.py`
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cloud_review_payload.py"`
  - 完成标准
    - 生成的 payload 能带上新字段
    - `training_post_eval` 仍能正常落盘或被安全验收

- 案卷 / 长期记忆链
  - 重点验证什么
    - `review_case_pack -> review_memory / strategy_quality -> trading_plan_brief` 的字段贯通
    - 新增的 `responsibility_layer / owner_module / evidence_mode` 不会破坏旧页面和旧读板
  - 优先测试 / 脚本
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/cognitive_review_smoke.py"`
    - 页面认知层最小样例：
      - `docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' tests/unit/test_conftest_coverage_fragment_guard.py tests/unit/test_trading_plan_page_cognitive_readout.py tests/unit/test_system_overview_cognitive_readout.py tests/unit/test_promotion_review_cognitive_readout.py"`
  - 完成标准
    - `review_case_pack / review_memory / strategy_quality / trading_plan_brief` 都能在 `runtime_data/test/*` 下安全生成
    - 新字段只做解释和提醒，不反向改交易结论

- 统一读板 / 新窗口 AI 入口
  - 重点验证什么
    - `evaluation_asset_manifest` 问题卡顺序切到“先分层、后归因”
    - `profit_path_diagnostics` 能保留原 5 类问题，同时新增分层损耗观察位
  - 优先测试 / 脚本
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_evaluation_asset_manifest.py"`
    - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_profit_path_diagnostics.py"`
    - `tests/unit/zui/test_icir_tools_and_quality_pages.py`
    - `tests/unit/zui/test_rl_training_data_service.py`
  - 完成标准
    - 新窗口 AI 看到的入口顺序和文档一致
    - 读板仍只读正式事实，不重算第二套收益

- 与 Bayes/Kelly / 监督学习 / Team Gate 的联动补充
  - posterior 接入后优先补：
    - `tests/services/test_position_sizing_mode_policy_service.py`
    - `tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py`
  - `style_fit / held_action_score` 接入后优先补：
    - `tests/unit/zservices/training/test_stock_selection_quality_service.py`
    - `tests/unit/zservices/training/test_stock_selection_quality_weekly_rollup_service.py`
    - `tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py`
  - Team Gate 解释接入后优先补：
    - `tests/unit/zservices/test_market_env_trader_weight_policy_report.py`
    - `tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py`
    - `tests/unit/zservices/test_team_gate_long_window_compare_service.py`

- 实施纪律
  - 只要改了 `6.7.2` 里任何字段链，至少要补 1 条单测或 1 条 smoke 验收入口。
  - 若只改文档不改代码，可先不跑；但一旦开始改服务实现，必须把对应测试清单同步改成已覆盖状态。

## 7）Step 7：验证与提交

- Docker 正式验证口径
  - 单测：`docker compose exec -T app sh -lc "pytest -q <目标测试文件>"`
  - 长链路 / 重 I/O：`docker compose exec -T scheduler_iofast sh -lc "<cmd>"`
  - 任何“正式可用”的结论，必须来自 Docker 内正式命令，不接受宿主机直跑替代。

- 单元测试保护网（后续实施必须按阶段补齐）
  - 机制去重 / 根因复核：
    - `tests/unit/zservices/training/test_stock_selection_quality_service.py`
    - `tests/unit/zservices/training/test_stock_selection_quality_weekly_rollup_service.py`
    - `tests/unit/zservices/test_trading_plan_generation_reentry_governance.py`
    - `tests/unit/zservices/test_phaseB_team_seat_budget.py`
    - `tests/unit/zservices/test_promotion_evidence_service.py`
  - Bayes/Kelly：
    - `tests/services/test_position_sizing_mode_policy_service.py`
    - `tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py`
    - 若阶段 2 引入新的 trader 可信度证据字段，必须补一份最小契约测试
  - Team Gate：
    - `tests/unit/zservices/test_market_env_trader_weight_policy_report.py`
    - `tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py`
    - `tests/unit/zservices/test_team_gate_long_window_compare_service.py`
  - RL 主链保护：
    - `tests/unit/zservices/test_rl_serving_runtime.py`
    - `tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`
    - `tests/unit/zservices/test_scheduler_rl_training_repeat.py`
  - 监督学习增强：
    - `tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py`
    - `tests/unit/zservices/training/test_stock_selection_quality_service.py`
    - `tests/unit/zservices/training/test_stock_selection_quality_weekly_rollup_service.py`
  - 认知层 / 云端 / 新窗口 AI 入口：
    - `tests/unit/zservices/test_scheduler_trader_plan_export_cloud_review.py`
    - `tests/unit/zui/test_cloud_review_settings_page.py`
    - `tests/unit/zui/test_icir_tools_and_quality_pages.py`
    - `tests/unit/zui/test_rl_training_data_service.py`
    - 页面认知层最小样例：
      - `tests/unit/test_trading_plan_page_cognitive_readout.py`
      - `tests/unit/test_system_overview_cognitive_readout.py`
      - `tests/unit/test_promotion_review_cognitive_readout.py`

- 清理与删除纪律
  - 任何废弃脚本或旧 helper 删除前，必须同时满足：
    - 代码搜索无消费者；
    - `README / PROJECT_CONTRACTS / howto / 测试` 不再引用；
    - 新 canonical（唯一正式入口，人话：之后全项目只认这一条）入口已经被测试护住；
    - Docker 内目标测试通过。
  - 不允许为了“看起来整洁”提前删除仍有消费者的旧入口。

## 8）工作阶段与工作项（完成状态）

### 8.0 阶段 0：方案落盘与前置护栏

- 业务目标
  - 先把主线、边界、测试、删除纪律写死，避免不同人照不同文档开工。

- 为什么先做
  - 这是后续所有实现的防脑裂前置项。

- 验收方式
  - `fix-jiaqiang-1.md` 已明确主线、映射、延后、放弃、测试、清理纪律。

- 工作项
  - `[已完成]` 新建并修订根目录方案文档 `fix-jiaqiang-1.md`
  - `[已完成]` 把本方案涉及的正式入口同步到 `README.md / docs/architecture/PROJECT_CONTRACTS.md / docs/architecture/RL_MAINLINE_GUIDE.md`
  - `[已完成]` 在真正编码前，为 `cloud_review / review_case_pack / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 写出最小字段命名与消费者对齐清单
  - `[待开始]` 如后续某阶段开始真正改动对应服务，再补对应 howto，禁止 howto 先于正式契约乱命名
  - `[待开始]` 建立“阶段完成即清理旧入口”的 checklist

### 8.1 阶段 1：现有机制去重与根因前置复核

- 业务目标
  - 先查清“为什么现在赚钱证据没完全起来”，不是急着往下游继续加花活。

- 为什么要做
  - 上游选股质量和 trader 同质化如果没改善，下游再精致也更像“解释亏损”，不一定真能改善赚钱。

- 验收方式
  - 至少输出 1 份“现有机制边界清单”和 1 份“根因复核结论”，能明确回答：
    - `stock_selection_quality` 当前差在哪；
    - 4 个 trader 是否仍长期同质；
    - `profitability_gate` 和未来 trader posterior 怎么分工；
    - `replacement` 想法与 `reentry / seat_budget` 如何避重叠。

- 工作项
  - `[待依赖]` 吸收当前 `fix-rl-3` 这轮选股因子测试结果后，再锁定阶段 1 的最终根因结论与阶段 3A / 3B 顺序
  - `[待开始]` 复核 `stock_selection_quality` 与分 trader 切片质量
  - `[待开始]` 复核 `signal_homogeneity` 与 trader 风格差异
  - `[待开始]` 梳理 `profitability_gate` 的消费者与边界
  - `[待开始]` 梳理 `seat_budget / reentry governance` 的正式执行边界
  - `[已完成]` 审计并确认以下路径属于历史遗留或测试残留，不是当前正式消费者路径：`trad_data/unified/raw/index/symbol/`、`trad_data/unified/raw/stock/fundamental/symbol/`、`trad_data/unified/raw/fund/institutional_flow/` 顶层 stray file、`trad_data/unified/raw/index/daily/000001.SH_daily_test.csv`
  - `[已完成]` 清理已确认无人使用的遗留目录与 stray file（孤立旧文件，人话：不再属于正式数据结构但还躺在磁盘上的旧文件）
  - `[待开始]` 若后续再发现新的历史路径，继续按“代码消费者 + 文档引用 + Docker 测试”三步复核后再清理
  - `[待开始]` 形成“复用 / 扩展 / 不做”清单，作为阶段 2–6 前置输入

### 8.2 阶段 2：根因分流决策（先判断谁先做）

- 业务目标
  - 用阶段 1 的事实结论，决定“先做监督学习增强”还是“先做 Bayes/Kelly 扩展”。

- 为什么要单列
  - 当前项目的真实风险不是“阶段少一层”，而是“明明主根因还在上游，却先去美化下游证据层”。

- 验收方式
  - 形成一份只基于事实的先后顺序结论，明确：
    - 当前主根因更偏上游还是中游；
    - 为什么不选另一条顺序；
    - 需要用哪些 Docker 验证来支持结论。

- 工作项
  - `[待开始]` 基于阶段 1 结果判断“Bayes/Kelly 先做”还是“监督学习先做”
  - `[待开始]` 把结论同步回 README/docs 对应实施入口

### 8.3 阶段 3A：Bayes/Kelly 扩展（若阶段 2 判断应先做）

- 业务目标
  - 让系统更会回答“该信哪个 trader、证据够不够强、该不该换仓、该不该放大”。

- 为什么现在做
  - 当前已有 `score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy` 地基，改动集中、确定性高。

- 验收方式
  - 新增证据字段可以落盘到现有正式证据链；
  - 不新增第二 posterior 主链；
  - Docker 内相关单测通过。

- 工作项
  - `[待开始]` 扩展 trader 可信度后验口径
  - `[待开始]` 扩展 regime 条件可信度口径
  - `[待开始]` 扩展“是否值得调仓”的证据阈值
  - `[待开始]` 把新增证据字段接到 Team Gate / Trading Plan 诊断层，但不改正式执行语义
  - `[待开始]` 把 posterior 证据同步到 `cloud_review / review_case_pack / evaluation_asset_manifest / profit_path_diagnostics` 的只读解释层
  - `[待开始]` 补强 Bayes/Kelly 单测与 stale guard（过期保护，人话：证据太旧就保守回退）

### 8.4 阶段 3B：监督学习增强（若阶段 2 判断应先做）

- 业务目标
  - 让监督学习不只做“谁更像好股票”，还开始做“谁更适合哪个 trader、哪些持仓动作更值得做”。

- 实施前先看
  - 先看 `6.3.1` 的坑 1 / 坑 2 / 坑 3；
  - 若涉及 RL 只读参考边界，再同步看 `8.7.1` 第 2 层。

- 为什么要做
  - 这一步最接近“直接改善选股和动作质量”，但必须建立在阶段 1–2 已厘清边界的前提上。

- 验收方式
  - `style_fit` 与 `held_action_score` 有明确输入输出契约；
  - 不把评分增强误做成第二交易主脑；
  - 选股质量和相关计划链路测试通过。

- 工作项
  - `[待开始]` 设计最小 `style_fit` 评分契约
  - `[待开始]` 设计最小 `held_action_score` 评分契约
  - `[待开始]` 明确消费者、落盘路径、是否只读或是否进入诊断层
  - `[待开始]` 把 `style_fit / held_action_score` 同步到 `cloud_review / review_case_pack / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 的解释层
  - `[待开始]` 评估 `scarcity / crowding` 先做诊断字段还是继续延后
  - `[待开始]` 补训练 / 质量 / 计划链路测试

### 8.5 阶段 4：Team Gate 继续证据化

- 业务目标
  - 让系统更会根据市场状态决定“今天该多信谁”，但仍然是证据优先，不急着直接改真钱行为。

- 实施前先看
  - 先看 `6.3.1` 的坑 2 / 坑 3 / 坑 5；
  - 再看 `8.7.1` 第 4 层，避免把 Team Gate 扩成第二下单中心。

- 为什么要做
  - 当前已有 `off|shadow|apply` 地基，最适合做解释增强而不是另起权重中心。

- 验收方式
  - Team Gate 报告能说明权重来源、市场状态、证据来源；
  - 不复制 `seat_budget / reentry` 的正式执行门禁。

- 工作项
  - `[待开始]` 强化 `market_env_weight_policy_mode=shadow|apply` 的诊断字段
  - `[待开始]` 给 Team Gate 增加更清楚的 trader 权重来源说明
  - `[待开始]` 把 Team Gate 权重解释同步到 `cloud_review / review_case_pack / evaluation_asset_manifest / profit_path_diagnostics`
  - `[待开始]` 若评估 Bandit，只允许 shadow，不直接进 apply
  - `[待开始]` 用现有 Team Gate 测试保护新字段与旧语义

### 8.6 阶段 5：自动调参研究辅助

- 业务目标
  - 把自动调参当研究助手，不让它直接决定真钱怎么跑。

- 实施前先看
  - 先看 `6.3.1` 的坑 2 / 坑 6；
  - 本阶段任何结果若要碰正式配置，必须先回到 `6.3` 总顺序重新确认。

- 为什么要做
  - 它可以帮你缩小搜索空间，但不能替代正式赚钱证据。

- 验收方式
  - 所有自动调参结果只进入研究报告和候选列表；
  - 不改正式配置、冠军表、真钱入口。

- 工作项
  - `[待开始]` 明确可调范围只限研究参数，不包含正式主脑切换
  - `[待开始]` 所有结果只写研究报告或诊断产物，不直写生产 SSOT
  - `[待开始]` 建立“候选参数 -> offline_eval / promotion_evidence / 人工复核”固定链路
  - `[待开始]` 补最小测试，确保研究脚本不会静默改正式配置

### 8.7 阶段 6：RL 减负迁移动线与回灌规则固化

- 业务目标
  - 先把“RL 哪些职责逐步迁出、谁接手、项目怎么用、哪些能回灌 RL”写成正式施工图，防止后续边做边猜。

- 实施前先看
  - 先完整看 `6.3.1` 的 6 个坑，再进入本章；
  - 本章不是“看完就可以直接迁出 RL”，还必须对照 `8.7.1` 的对应层状态与准入边界。

- 为什么放到后面
  - 只有当前 1–5 阶段把上游、中游和 Team Gate 的证据地基做稳后，才知道 RL 真该卸什么职责，而不是瞎减负。

- 验收方式
  - 形成一份 `RL 职责迁移矩阵`，至少写清：
    - 当前职责；
    - 接手模块；
    - 项目是否直接使用；
    - RL 是否只读参考；
    - 禁止回灌原因；
    - 回滚条件。

- 工作项
  - `[已完成]` 建立 `RL 职责 -> 接手模块 -> 使用规则` 迁移矩阵（文档草案）
    - 当前状态（2026-04-15，北京时间）：本文件已补 `8.7.1 RL 职责迁移矩阵（草案）`，把“谁接手、项目是否直用、RL 是否只读参考、哪些禁止回灌、当前是否已落地”写成统一表述；本轮只做方案落盘，不宣称对应代码已全部接线完成。
  - `[已完成]` 为 `style_fit / held_action_score / posterior / Team Gate` 输出定义“项目直用 / RL 只读参考 / 禁止回灌”分类（文档草案）
    - 当前状态（2026-04-15，北京时间）：已把你最关心的 5 层风格承载能力并入同一张迁移矩阵，后续多 AI 可直接按这张表排“先做哪层、哪些字段先只读、哪些结果不能再喂回 RL”。
  - `[待开始]` 明确第一批、第二批、第三批迁移职责的准入条件
  - `[待开始]` 把迁移动线同步到 README/docs 对应契约入口
  - `[待开始]` 让 `cloud_review / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 的固定读板顺序切到“先分层、后归因”

### 8.7.1 RL 职责迁移矩阵（草案，供后续实现直接复用）

- 使用说明
  - 这张表回答 5 件事：
    - 这一层当前主要负责什么；
    - 未来由谁接手或继续保留；
    - 项目会不会直接用；
    - RL 能不能只读参考；
    - 目前是已落地、部分落地，还是待实施。
  - 人话：
    - 以后判断“不同 trader 的风格还在不在”，不要只盯 RL reward；
    - 要按这 5 层一起看，避免把本来已迁出的职责又写回 RL。
  - 实施纪律：
    - 后续凡是涉及这 5 层职责迁移、解释字段落地、RL 输入调整、Team Gate / posterior / held 语义变更的任务，立项前必须先对照本矩阵对应层的“工作状态 / 实施前核对 / 验收锚点”；
    - 若实施方案与本矩阵不一致，必须先回写本节或上层契约文档，再进入代码改动；
    - 未引用本矩阵就直接改代码，视为高风险乱作，不应进入正式实现。

- 第 1 层：上游候选池 / 角色题库
  - 当前职责：
    - 决定“哪些股票更值得进入各 trader 候选池”；
    - 决定“哪些股票更像 `stable / trend / opportunistic / explorer` 各自该赚的钱”。
  - 接手模块：
    - `zservices/trading/trader_universe_policy.py`
    - `zservices/trading/candidate_generation_service.py`
    - 后续与 `feature_scope_by_trader` 联动。
  - 项目是否直接使用：
    - 是；这是项目正式候选入口，不是研究附属品。
  - RL 是否只读参考：
    - 允许，但只限稳定版候选上下文、角色身份摘要、题库范围摘要；
    - 不允许 RL 反向改写正式候选准入结果。
  - 禁止回灌原因：
    - 若把最终候选裁决再喂回 RL，容易形成“表面减负、实际把上游职责又学回去”的假减负。
  - 当前状态：
    - 部分落地；
    - 已有正式模块、角色契约文档、Docker 验收口径；
    - 后续仍需继续强化 per-trader 倾向与 `feature_scope_by_trader` 正式实验。
  - 工作状态：
    - 当前归类：`部分落地，可继续增强`
    - 实施前核对：
      - 先核对 `role_contract_version / role_identity` 是否仍与角色文档一致；
      - 先核对 `trader_universe_policy / candidate_generation` 是否已有同一层诊断留痕；
      - 未核对前，不允许直接宣称“候选池已完成风格迁移”。
    - 验收锚点：
      - `stock_selection_quality`
      - `tests/unit/zservices/test_trader_universe_policy_thresholds.py`
      - `tests/unit/zservices/test_candidate_generation_config_per_trader.py`
  - 回滚条件：
    - 若新候选规则导致 `stock_selection_quality`、`homogeneity`、`offline_eval` 同时恶化，可先回退到当前正式 per-trader 合并链。

- 第 2 层：监督学习风格适配 / `style_fit / held_action_score`
  - 当前职责：
    - 回答“这只票像不像该 trader 该赚的钱”；
    - 回答“这只已持仓现在更像继续拿、减一点，还是不该再拿”。
  - 接手模块：
    - `style_fit`
    - `held_action_score`
    - 后续进入 `cloud_review / review_case_pack / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 的解释层。
  - 项目是否直接使用：
    - 当前先以诊断 / 影子方式使用；
    - 后续若证据稳定，再决定是否进入更正式的候选或持仓评分链。
  - RL 是否只读参考：
    - 允许；这是当前最典型的“项目先用、RL 可只读参考”的第二类字段。
  - 禁止回灌原因：
    - 当前仍属中间证据，不应让 RL 直接学习最终业务裁决；
    - 更不能把 `style_fit` 影子混分结果静默写成正式主排序。
  - 当前状态：
    - 部分落地；
    - `style_fit` 已有最小影子实验设计稿并有诊断留痕；
    - `held_action_score` 方向已写入方案，但最小正式契约仍待实施。
  - 工作状态：
    - 当前归类：`影子优先，禁止直接当正式主裁决`
    - 实施前核对：
      - 先核对这次改动是“影子评分/解释字段”，还是“正式主排序/正式执行字段”；
      - 若涉及正式排序或正式持仓裁决，必须先补最小契约与 Docker 回归；
      - 未核对前，不允许把 `style_fit / held_action_score` 写成“已正式接管 RL 职责”。
    - 验收锚点：
      - `fix-rl-3.md` 的 `style_fit` 影子实验段
      - `cloud_review / review_case_pack / review_memory / evaluation_asset_manifest / profit_path_diagnostics`
      - 后续最小契约测试
  - 回滚条件：
    - 若影子评分加入后不能改善 `offline_eval / promotion_evidence / homogeneity`，则退回“只留诊断、不进执行”状态。

- 第 3 层：Bayes / Kelly / posterior / 仓位可信度
  - 当前职责：
    - 回答“这个 trader 最近是否值得信”；
    - 回答“当前 regime 下是否值得调仓、是否值得放大仓位”。
  - 接手模块：
    - `score_return_calibration`
    - `zservices/trading/position_sizing_posterior_service.py`
    - `zservices/trading/position_sizing_mode_policy_service.py`
  - 项目是否直接使用：
    - 是；posterior / mode policy 已属于项目正式证据链的一部分。
  - RL 是否只读参考：
    - 稳定版 `trader_posterior / regime_posterior` 允许只读参考；
    - 最终 `capital_scale_hint`、最终仓位放缩结论当前不回灌 RL。
  - 禁止回灌原因：
    - 这层已经接近真钱仓位答案；
    - 若把最终后验结论直接喂回 RL，容易把项目裁决中心重新学回 RL。
  - 当前状态：
    - 部分落地偏成熟；
    - 地基、报告路径、契约入口已存在；
    - 后续重点是 trader 风格差异如何更稳定进入 posterior，而不是另起第二 posterior 主链。
  - 工作状态：
    - 当前归类：`成熟地基上渐进增强`
    - 实施前核对：
      - 先核对新增字段是否并入现有 `score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy` 链；
      - 先核对是否会改变正式仓位缩放语义；
      - 未核对前，不允许另起第二 posterior / sizing 主链。
    - 验收锚点：
      - `runtime_data/position_sizing_posterior_last.json`
      - `tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py`
      - posterior 读板与 explain 字段
  - 回滚条件：
    - 若 posterior 扩展后导致正式仓位缩放解释失真，先退回当前正式 `position_sizing_posterior` 口径。

- 第 4 层：Team Gate / 团队调权 / 市场状态下更该信谁
  - 当前职责：
    - 决定“当前市场更该重谁、轻谁、暂停谁”；
    - 决定团队层风险预算和 trader 权重来源解释。
  - 接手模块：
    - `market_env_weight_policy_mode=off|shadow|apply`
    - Team Gate 相关服务、compare 任务、解释链字段。
  - 项目是否直接使用：
    - 是；但必须继续遵守“只负责权重/启停建议，不直接下单”。
  - RL 是否只读参考：
    - 当前不允许把最终 `Team Gate` 结论回灌 RL；
    - 未来若有需要，也只能单独审批稳定版中间证据字段，不能回灌最终调权答案。
  - 禁止回灌原因：
    - 最终 Team Gate 已属于项目裁决层；
    - 直接回灌 RL 容易形成“学会系统怎么判我”而不是“学会更好的局部动作”。
  - 当前状态：
    - 部分落地偏成熟；
    - 正式地基、任务入口、契约边界都已存在；
    - 后续主要补 trader 权重来源解释、影子证据和认知链同步。
  - 工作状态：
    - 当前归类：`可继续证据化，但不得越权下单`
    - 实施前核对：
      - 先核对本次改动属于权重解释/影子 compare，还是正式执行裁决；
      - 先核对是否碰到 `seat_budget / reentry / profitability_gate / promotion_evidence` 的边界；
      - 未核对前，不允许把 Team Gate 扩成第二下单中心。
    - 验收锚点：
      - `market_env_weight_policy_mode=off|shadow|apply`
      - Team Gate compare / explain 输出
      - 既有 Team Gate 测试集合
  - 回滚条件：
    - 若 Team Gate 新证据字段影响既有 `off|shadow|apply` 语义，先退回当前正式权重解释口径。

- 第 5 层：RL 保留层 / trader 内局部动作与已持仓微调
  - 当前职责：
    - 保留 `trader_intended_target_position / urgency / trader 内局部动作`；
    - 负责已持仓票的最小 `held_keep / held_reduce / held_exit / held_add` 意图表达。
  - 接手模块：
    - 这一层短中期仍由 RL incumbent + `trader_runtime_base / trader_rl_serving / trader_signals_snapshot` 保留，不在第一批迁出。
  - 项目是否直接使用：
    - 是；这是 RL 减负后仍保留给 RL 的核心局部职责。
  - RL 是否只读参考：
    - 不适用；这一层本来就是 RL 仍需直接承担的局部动作层。
  - 禁止回灌原因：
    - 禁止把上游最终候选裁决、最终 Team Gate 结论、最终 `profitability_gate / promotion_evidence` 结果，伪装成这层的直接学习目标。
  - 当前状态：
    - 部分落地偏成熟；
    - `held` 契约、`held_reasoning_snapshot`、统一 held 输出骨架已有正式契约；
    - 未来阶段 7 再评估是否继续维持、进一步局部收口，还是明确不再扩职责。
  - 工作状态：
    - 当前归类：`正式保留层，短中期不外迁`
    - 实施前核对：
      - 先核对改动是否仍属于 `trader_intended_target_position / urgency / held_keep/reduce/exit/add` 这类局部动作；
      - 先核对是否把上游最终候选、最终 Team Gate、最终门禁结果伪装成这层输入；
      - 未核对前，不允许宣称“RL 现在只做评估”。
    - 验收锚点：
      - `held_reasoning_snapshot`
      - `trader_runtime_base / trader_rl_serving / trader_signals_snapshot`
      - held 相关正式契约与回归测试
  - 回滚条件：
    - 若局部动作接管后破坏当前正式 held 语义，可先回退到当前正式 RL incumbent held 契约。

- 当前阶段的最小业务结论
  - 不同 trader 的风格不会因为 RL 减负自动消失；
  - 真正要防的是：迁移后把 4 个 trader 做成同一套候选、同一套持仓阈值、同一套 Team Gate 解释；
  - 当前最省心的推进顺序仍是：
    - 先把上游候选与角色身份做实；
    - 再做 `style_fit / held_action_score` 影子证据；
    - 再补 posterior / Team Gate 的 trader 级解释；
    - 最后再裁定 RL 还剩多少局部职责。

### 8.8 阶段 7：RL 职责收口影子评估与专项参数适配

- 业务目标
  - 判断 RL 未来是否值得缩回“局部目标仓位意图 / 已持仓微调 / trader 内局部动作”定位，并在必要时再进入 reward / 超参专项调整。

- 实施前先看
  - 先看 `6.3.1` 的坑 2 / 坑 4 / 坑 6；
  - 再看 `8.7.1` 第 5 层，防止把“RL 还保留的局部职责”误删成“RL 只做评估”。

- 为什么放到阶段 6 后面
  - 没有迁移动线和回灌规则，直接做影子验证或调参数，容易把职责又混回去。

- 验收方式
  - 形成“继续维持 / 局部收口 / 明确不收口”的证据结论；
  - 若进入 reward / 超参专项，必须能单独归因；
  - 不误切正式主链。

- 工作项
  - `[待开始]` 定义 RL 收口准入门槛
  - `[待开始]` 先做影子读板与回放，不改正式主脑
  - `[待开始]` 仅在阶段 6 迁移动线稳定后，再评估 reward / 超参是否要专项立项
  - `[待开始]` 若专项立项，优先评估 reward 结构、`ent_coef`、`turnover_penalty_coef`、动作边界
  - `[待开始]` 用 RL 主链测试保护“不误切正式主链”

### 8.9 阶段 8：延后候选池复核（主方案完成后再决定）

- 业务目标
  - 把高价值但当前不宜直接开工的想法集中管理，避免后续谁想到概念就单独开坑。

- 为什么要单列
  - 这些方向不是没价值，而是当前缺前置条件或容易与现有主链冲突。

- 验收方式
  - 每个延后项都明确“进入条件 / 不进入原因 / 下一次复核时间点”。

- 工作项
  - `[待开始]` 复核 `scarcity_value_score` 是否有真实 alpha
  - `[待开始]` 复核 `replacement_advantage_score` 与现有执行门禁的关系
  - `[待开始]` 复核 Bandit shadow 是否仍有必要
  - `[待开始]` 复核模仿学习准入条件是否满足
  - `[待开始]` 复核更复杂 execution intelligence 是否值得立项

## 9）停止条件

- 若以下任一项不清晰，必须暂停，不允许边改边猜
  - 新能力到底属于哪一层；
  - 它的正式 SSOT 写到哪里；
  - 它与现有 `profitability_gate / reentry / seat_budget / promotion_evidence` 是否冲突；
  - Docker 内正式测试怎么证明“这次增强没有把主链改坏”。

- 若本方案后续完成以下条件，可视为阶段性成功
  - 现有机制边界已梳理清楚，并写入 README/docs；
  - 至少 1 个 Bayes/Kelly 扩展进入正式证据链；
  - 至少 1 个监督学习增强进入正式诊断链或正式候选链；
  - 所有新增入口都被测试护住；
  - 至少清理掉一批无消费者旧脚本或重复入口，且未破坏正式主链。
