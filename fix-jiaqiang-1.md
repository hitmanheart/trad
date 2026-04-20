文件路径：fix-jiaqiang-1.md
文件名：fix-jiaqiang-1.md
文件职责：在不破坏当前正式主链的前提下，固化“现有机制去重与根因前置复核 + Bayes/Kelly 扩展 + 监督学习增强 + Team Gate 证据化 + 自动调参研究辅助 + RL 减负迁移动线 + RL 职责收口评估”的统一实施方案，并把 `123RL.txt`、`123炒股思路.docx` 第 3–6 章、`112233.txt` 的有效结论收口到一份防脑裂主方案中。
创建日期：2026-04-15
最近修订：2026-04-20
状态：🟡 活跃方案（阶段 0–5 已完成；阶段 6 文档/边界/审批卡已完成但正式行为阻断；阶段 7 门槛/契约已完成但正式收口未做）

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
  - 2026-04-16 评估补充：
    - “上游选股质量 / trader 同质化是主根因”当前只能作为高优先级待验证假设，不能在阶段 1 完成前写成已确认事实。
    - `style_fit` 当前代码状态（2026-04-19，北京时间）应按“监督式来源门禁 + 小权重正式排序主分 + diagnostics 留痕”理解；不得写成旧启发式规则仍可回退。
    - `held_action_score` 当前最小影子契约、固定落盘路径、计划落盘后 best-effort 自动刷新和解释层同步已完成；但仍是 shadow，不得接入正式持仓裁决。
    - `profit_path_diagnostics` 分层损耗字段当前属于低风险优先补强项；补字段必须保持只读，不得重算第二套收益事实。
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
  - 阶段 1 完成前，所有“主根因”表述都必须使用“待验证假设”口径，不能把尚未完成的复核结论提前写成事实。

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
  - 当前最优先复核的待验证假设是：上游选股质量、trader 同质化；但不能排除执行约束、seat 挤占、reentry、posterior / Team Gate 证据薄弱也在吃掉收益。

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

### 6.3.2 2026-04-16 方案评估补丁（后续实施必须吸收）

- 本节目的
  - 把 2026-04-16 对本方案的代码现状复核结论直接写入施工图。
  - 人话：后续实施者不用再重复审计一遍“哪些是代码已存在、哪些只是文档草案、哪些不能直接上正式链”。
  - 本节保留为补丁索引；其中可执行限制必须同时下沉到对应阶段和 `Step 7` 验收矩阵。
  - 人话：后续 AI 即使只读自己负责的阶段，也能看到红线，不会因为漏读补丁章节把主链改坏。

- 方案错误或需要修正的点
  - 阶段 1 前不得把“上游选股质量和 trader 同质化”写成已确认主根因。
    - 正确口径：这是优先复核假设。
    - 验证锚点：`stock_selection_quality`、`signal_homogeneity / rl_training_homogeneity`、`profit_path_diagnostics`、`promotion_evidence.execution_sanity`。
  - `style_fit` 当前只能按监督式小权重正式混分理解。
    - 代码事实：正式 LGBMRanker 主分已接入监督式 `style_fit`，并在 `diag.top_candidate_diagnostics` 留下 `score_lgbm_raw / score_lgbm_percentile / score_style_fit / score_final`。
    - 禁止误写：不得宣称旧启发式 `style_fit` 仍可作为正式排序回退，也不得宣称 `style_fit` 已替代 LGBM 收益预测。
  - `held_action_score` 当前已完成最小 shadow 契约和只读落盘，仍禁止当作正式持仓裁决能力。
    - 实施前必须先定义输入、输出、消费者、落盘路径、是否只读、Docker 测试。
    - 未完成前，不得接入正式持仓裁决、Team Gate 或 RL 训练标签。
  - `profit_path_diagnostics` 的分层损耗字段是“契约建议 / 低风险优先项”，不是当前已落地字段。
    - 后续补 `upstream_selection_loss / posterior_sizing_loss / team_gate_loss / execution_constraint_loss` 时，只能做只读汇总。
    - 禁止重算第二套 `offline_eval / promotion_evidence`。

- 遗漏项补充
  - 阶段 1 需要固定“根因复核报告”产物或复用现有只读读板。
    - 推荐优先复用 `profit_path_diagnostics` 或写入一个独立只读 `jiaqiang_stage1_rootcause_last.json`；二选一前必须先补契约。
  - 需要补“禁止回灌 RL 终局裁决字段”的测试。
    - 最小检查：RL observation / serving 输入不得包含最终 `promotion_evidence` 建议、最终 Team Gate 结论、最终 `capital_scale_hint`、最终执行门禁结果。
  - 需要补“方案状态核对表”。
    - 每项能力至少标记为：`已生产使用 / 已诊断 / 文档草案 / 待实现 / 禁止接入`。
    - 特别覆盖：`style_fit`、`held_action_score`、`trader_posterior`、`regime_posterior`、`scarcity / crowding`、`replacement`。

- 低风险低复杂度优先项
  - 优先项 1：先补 `profit_path_diagnostics` 的只读分层损耗字段。
    - 直接收益：更快判断利润死在选股、posterior、Team Gate 还是执行约束。
    - 代价：只改读板 / 解释层，不改交易行为。
  - 优先项 2：把 `style_fit` 当前状态写入后续实施状态表。
    - 直接收益：避免新窗口 AI 把诊断字段误当正式赚钱能力。
    - 代价：文档和最小测试优先，暂不改正式排序。
  - 优先项 3：先为 `held_action_score` 写 Contract First（先定契约，人话：先定字段和谁用它）。
    - 直接收益：避免和 RL held 语义、Order Builder 最终仓位语义冲突。
    - 代价：先不训练模型，先写字段、消费者和验收。
  - 优先项 4：补 RL 回灌边界测试。
    - 直接收益：防止“表面给 RL 减负，实际又把最终裁决喂回 RL”。
    - 代价：轻量单测即可，先不动生产逻辑。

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
  - 延后理由：阶段 1 尚未证明执行层是主损耗来源；在未完成分层归因前，先不要把执行智能作为第一优先级。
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

- 统一评估中心 / 回测事实入口
  - 影响模块：
    - `docs/howto/evaluation_entrypoints.md`
    - `share/contracts/evaluation_contracts.py`
    - `strategies/ai_traders/unified_training_evaluator.py`
    - `zservices/trading/trading_plan_offline_evaluation_service.py`
    - `zservices/trading/trade_gate_offline_compare_service.py`
  - 必须同步的变化：
    - 统一评估中心只保留三类长期职责：统一入口、统一契约、统一回测事实；
    - 对外入口继续收敛到 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)`；
    - 跨分支输出继续回填同一份 `EvaluationResult` / `PerformanceMetrics`；
    - `BACKTEST` 分支必须稳定透传 `EvaluationResult.metadata.engine_facts`，作为 `offline_eval / promotion_evidence / profit_path_diagnostics` 读取事实的上游；
    - RL / supervised / SSOT 分支只允许输出训练或解释证据，不允许直接生成“正式可赚钱 / 可放行”结论。
  - 当前禁止的做法：
    - 不得把统一评估中心扩成覆盖所有报告的大报告中心；
    - 不得在统一评估中心里重算第二套 `offline_eval / promotion_evidence`；
    - 不得让各分支各自定义收益、回撤、换手、胜率口径；
    - 不得为了新字段绕过 `EvaluationRequest / EvaluationResult` 契约，重新 direct 调用 backtest engine。
  - 不这样做的后果
    - 各分支会重新出现多套赚钱判断，最直接后果是同一轮改动在训练报告、离线评估、晋级证据里给出互相冲突的结论，误导真钱放行或仓位放大。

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

- `[已完成]` 云端 AI 反馈链字段同步
  - `cloud_review_payload_service`
  - `cloud_review_auto_service`
  - `cloud_review_reasoning_service`
  - `cloud_review_reasoning_v1.json`
  - 当前状态（2026-04-17，北京时间）：
    - 已在云端本地 payload 中同步 `rootcause_order / responsibility_split_hint / formal_evidence_summary.*`；
    - Docker 验证已覆盖 `build_cloud_review_payload.py --input-root runtime_data/test --output-root runtime_data/test`；
    - 只做只读打包和提示词顺序，不触发云端自动改参，不回灌 RL。

- `[已完成]` 案卷 / 长期记忆链字段同步
  - `review_case_pack_service`
  - `review_memory_service`
  - `strategy_quality_service`
  - `trading_plan_briefing_service`
  - 当前状态（2026-04-17，北京时间）：
    - `review_case_pack.governance_summary` 已补 `responsibility_split_summary / cloud_review_focus_order`；
    - `analysis_appendix_references[*]` 已补 `owner_layer / owner_module / rl_feedback_policy`；
    - `review_memory.pattern_memory[*]` 与 `strategy_quality.top_issue_codes[*]` 已补 `responsibility_layer / owner_module / evidence_mode`；
    - `trading_plan_brief.active_experience_warnings[*]` 已透传 / 补齐 `responsibility_layer / owner_module / evidence_mode`；
    - Docker 验证已覆盖 4 个服务单测、`cognitive_review_smoke.py --skip-regime` 和 `build_cloud_review_payload.py --input-root runtime_data/test`。

- `[已完成]` 统一读板 / 新窗口 AI 入口同步
  - `evaluation_asset_manifest_service`
  - `context_hub_manifest_service`
  - `cognitive_asset_manifest_service`
  - `profit_path_diagnostics_service`
  - 当前状态（2026-04-17，北京时间）：
    - `evaluation_asset_manifest` 已有 `question_guides[*].rootcause_layers`；
    - `profit_path_diagnostics` 已保留原 5 类问题，并补 `aggregate.{upstream_selection_loss,posterior_sizing_loss,team_gate_loss,execution_constraint_loss}` 与 `results.loss_layer_summary`；
    - `context_hub_manifest` 已在资产卡补 `rootcause_layers`，方便新窗口 AI 从资料总目录按层阅读；
    - `cognitive_asset_manifest` 已能生成认知层固定资产清单；
    - Docker 验证已覆盖 `build_evaluation_asset_manifest.py / build_profit_path_diagnostics.py / build_cognitive_asset_manifest.py / build_context_hub_manifest.py`。

- `[已完成]` 统一评估中心 / 回测事实入口同步
  - `docs/howto/evaluation_entrypoints.md`
  - `share/contracts/evaluation_contracts.py`
  - `unified_training_evaluator`
  - `trading_plan_offline_evaluation_service`
  - `trade_gate_offline_compare_service`
  - 边界：只同步入口、契约、回测事实；不新增第二套正式赚钱报告。
  - 当前状态（2026-04-17，北京时间）：
    - 统一入口仍收敛到 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)`；
    - `EvaluationResult.metadata.engine_facts` 作为回测事实透传锚点已由单测保护；
    - direct backtest 防扩散测试已保护新增入口不能绕开统一评估中心；
    - Docker 验证已覆盖 `test_unified_backtest_engine_facts_contract.py / test_unified_backtest_metrics_convergence.py / test_unified_training_evaluator_engine_facts_merge.py / test_no_new_direct_backtest_entrypoints.py`。

- `[已完成]` 对应测试与 smoke 入口同步
  - 认知层最小单测清单
  - `cognitive_review_smoke`
  - `build_evaluation_asset_manifest`
  - `build_profit_path_diagnostics`
  - 当前状态（2026-04-17，北京时间）：
    - 已补 / 已验证单测：`test_review_case_pack_service.py`、`test_review_memory_service.py`、`test_strategy_quality_service.py`、`test_trading_plan_briefing_service.py`、`test_context_hub_manifest_service.py`、`test_cloud_review_payload_service.py`、`test_evaluation_asset_manifest_service.py`、`test_profit_path_diagnostics_service.py`；
    - 已跑 smoke：`cognitive_review_smoke.py --skip-regime`、`build_cloud_review_payload.py --input-root runtime_data/test`、`build_cognitive_asset_manifest.py`、`build_context_hub_manifest.py`；
    - 这些验证只证明“读板字段和只读索引稳定”，不宣称正式交易行为已改变。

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
  - 当前状态补充
    - 以下 `profit_path_diagnostics.aggregate.*` 字段是后续建议补的只读观察位，不代表当前服务已经全部落地。
    - 实施时必须保留现有 5 类问题和现有 `results.team_value_add / trader_style_authenticity / buy_path_dilution / seat_capacity_pressure / behavior_quality_watch` 读板，不得为了新增字段替换原口径。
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

- 统一评估中心 / 回测事实入口
  - 当前状态补充
    - 统一评估中心不是新的报告中心，也不是 `promotion_evidence / profit_path_diagnostics` 的替代品。
    - 它的长期定位只允许是：
      - `unified_entry`：统一入口，人话：外部评估调用只认一条门；
      - `contract_normalizer`：统一契约，人话：不同分支都用同一套字段说话；
      - `backtest_fact_router`：统一回测事实，人话：回测怎么跑、事实怎么透传，不各算各的。
  - 推荐最小字段 / 契约锚点
    - `EvaluationRequest.config.evaluation_mode`
    - `EvaluationRequest.config.evaluator_type`
    - `EvaluationResult.performance_metrics`
    - `EvaluationResult.metadata.engine_facts`
    - `EvaluationResult.metadata.evaluation_mode`
    - `EvaluationResult.metadata.source_refs`
  - 主要消费者
    - `trading_plan_offline_evaluation_service`
    - `trade_gate_offline_compare_service`
    - `promotion_evidence_service`
    - `profit_path_diagnostics_service`
    - `evaluation_asset_manifest_service`
    - 回测收敛测试与 direct backtest 防扩散测试
  - 分支边界
    - `BACKTEST`：必须透传真实 engine facts，供正式证据链读取；不得静默返回全 0 成功结果。
    - `RL_UNIFIED`：只允许训练 / 研究解释，不输出正式放行结论，不读取最终 `promotion_evidence` 建议、最终 Team Gate 结论或最终 `capital_scale_hint`。
    - `SUPERVISED_UNIFIED`：只允许候选质量 / 风格适配解释；若要证明更赚钱，必须回到 `offline_eval / promotion_evidence`。
    - `SSOT / feedback`：只做反馈和因果分析，不得混作回测引擎。
  - 禁止事项
    - 不新增 `unified_evaluation_last.json` 这类第二正式报告；
    - 不在统一评估中心里聚合所有报告后重新给“是否赚钱 / 是否晋级”结论；
    - 不让任何分支绕过统一契约自定义收益、回撤、换手、胜率字段；
    - 不删除统一评估中心前先删除 direct backtest 防扩散门禁。
  - 删除 / 退役准入
    - 只允许按分支或旧兼容入口退役，不允许未迁移消费者就整体删除；
    - 删除前必须证明代码搜索无生产消费者、README/docs/howto/测试无引用、新 canonical 入口已被测试保护；
    - 若保留统一评估中心的成本来自旧兼容分支，优先删旧兼容分支，不删入口契约和回测事实路由。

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

- 统一评估中心 / 回测事实入口
  - 重点验证什么
    - `UnifiedTrainingEvaluator(BACKTEST)` 和底层回测事实仍收敛；
    - `EvaluationResult.metadata.engine_facts` 的最小字段稳定存在；
    - 业务代码没有新增 direct backtest 入口；
    - `offline_eval / promotion_evidence / profit_path_diagnostics` 仍是正式赚钱与归因结论，不被统一评估中心替代。
  - 优先测试 / 脚本
    - `tests/backtest/test_unified_backtest_metrics_convergence.py`
    - `tests/backtest/test_unified_backtest_engine_facts_contract.py`
    - `tests/unit/test_unified_training_evaluator_engine_facts_merge.py`
    - `tests/unit/test_no_new_direct_backtest_entrypoints.py`
    - `tests/unit/test_no_schema_evaluation_config_imports.py`
  - 完成标准
    - 统一评估中心继续只做入口、契约、回测事实；
    - 各分支没有新增独立收益口径；
    - 若发现某旧兼容分支无消费者，先按删除准入退役该分支，不整体删除统一评估中心。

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
  - 本节 smoke 只能证明“解释链可生成、消费者没断”；不能替代 `offline_eval / promotion_evidence` 的正式赚钱结论。
  - 若解释字段后续影响正式排序、仓位、Team Gate apply 或 RL serving，必须回到 `Step 7` 的 E/F/G 类验收，不得只拿本节 smoke 当最终验收。

## 7）Step 7：验证与提交

- Docker 正式验证口径
  - 单测：`docker compose exec -T app sh -lc "pytest -q <目标测试文件>"`
  - 长链路 / 重 I/O：`docker compose exec -T scheduler_iofast sh -lc "<cmd>"`
  - 任何“正式可用”的结论，必须来自 Docker 内正式命令，不接受宿主机直跑替代。

- 验收方式分级矩阵（后续实施必须先按工作类型选验收）
  - A 类：纯文档 / 契约 / 状态核对表
    - 适用：只改方案、howto、字段说明、状态分类，不改代码和运行产物。
    - 必要验收：人工静态复核 + 关键字检索确认入口一致。
    - 推进口径：允许快速推进；若后续证据不足，继续停留在文档 / 契约层，不升级正式接入。
    - 禁止宣称：不能宣称收益改善，不能宣称已进入正式主链。
  - B 类：只读解释字段 / 诊断读板
    - 适用：`profit_path_diagnostics` 分层损耗、`evaluation_asset_manifest` 问题卡、cloud review 解释字段。
    - 必要验收：对应单测或 smoke；确认只读汇总正式事实，不重算第二套 `offline_eval / promotion_evidence`。
    - 推进口径：允许作为证据补强继续推进；若正式证据不足，只能保留只读诊断，不得改变正式交易行为。
    - 看什么：字段能生成、旧读板不被替换、正式交易行为不变。
  - C 类：shadow（影子模式，人话：只观察，不改变真钱行为）能力
    - 适用：`style_fit` 影子混分、Team Gate shadow、Bandit shadow。
    - 必要验收：单测证明 shadow 不改变正式 signals / 权重 / 排序；smoke 证明诊断产物能读；必要时补同窗口 `offline_eval` 对照。
    - 推进口径：正式证据不足时，允许停在 shadow / apply_candidate，不视为失败；但不得改正式 signals、排序、权重或持仓裁决。
    - 看什么：影子结果有解释价值，但正式计划和正式门禁没有被静默改写。
  - D 类：正式证据链增强但不改执行语义
    - 适用：posterior explain、trader 可信度证据、promotion evidence 补摘要字段。
    - 必要验收：契约测试 + 相关服务单测 + `offline_eval / promotion_evidence / profit_path_diagnostics` 读板一致。
    - 推进口径：若读板证据还不支持正式行为变化，只能继续作为正式证据链 explain，不得升级 E 类。
    - 看什么：证据链更清楚，但没有新增第二套 posterior、第二套 promote/pause 裁决。
  - E 类：正式排序 / 持仓裁决 / 仓位缩放 / Team Gate apply
    - 适用：正式候选排序、`held_action_score` 进入持仓裁决、仓位放缩语义、Team Gate 从 shadow 升 apply。
    - 必要验收：单元测试 + 正式 `offline_eval` + `promotion_evidence` + `profit_path_diagnostics`；高影响时必须加生产对齐回放。
    - 推进口径：未达门槛时不删除研究成果，降级为 B/C/D 类继续观察；正式接入门槛不放松。
    - 看什么：费后收益、最大回撤、Turnover（换手率，人话：交易频繁程度，太高会被手续费吃掉利润）、胜率、样本窗口覆盖、与基线同窗口同成本对照。
  - F 类：生产对齐回放 / 长窗 compare / 重研究
    - 适用：改动会影响正式消费者、正式计划生成、正式 latest/history、或要判断是否真的更接近真钱生产表现。
    - 必要验收：执行前先做长跑预告；使用 `scheduler_iofast` 容器；明确 `historical_artifacts_only / rebuild_missing_artifacts / rebuild_all_with_current_incumbents` 模式；结果不得覆盖正式 last。
    - 看什么：回放模式、样本区间、缺件处理、同窗口同成本 baseline、`offline_eval / promotion_evidence` 是否支持结论。
  - G 类：RL observation / reward / 超参 / 训练目标
    - 适用：RL 输入、动作、label、reward、`turnover_penalty`、超参或训练目标变化。
    - 必要验收：模型一致性校验 + RL 主链单测 + 禁止回灌测试；若要宣称更赚钱，必须回到 `offline_eval / promotion_evidence`。
    - 推进口径：若模型一致性或正式赚钱证据不足，只允许保留研究报告 / shadow 读板，不得进入正式训练默认配置。
    - 看什么：训练在鼓励什么、正式考核在奖励什么、业务目标是否一致；禁止把最终 Team Gate、最终仓位缩放、最终晋级结论喂回 RL。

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

- 生产对齐回放使用纪律（只给高影响验收用）
  - 适用场景：
    - 正式候选排序、正式持仓裁决、正式仓位缩放、Team Gate apply、RL serving 输入、计划生成主链发生语义变化。
  - 不适用场景：
    - 纯文档、只读解释字段、状态核对表、不会改变正式计划或正式证据链的小型 smoke。
  - 推荐安全默认：
    - 小窗口先用 `historical_artifacts_only --dry-run` 确认历史工件完整；
    - 缺件导致无法判断时，再选择 `rebuild_missing_artifacts`；
    - 只有要回答“今天这套正式主链放回历史会怎样”时，才用 `rebuild_all_with_current_incumbents`。
  - 通过标准：
    - 明确回放模式、样本区间、缺件处理方式；
    - 结果能和 `offline_eval / promotion_evidence / profit_path_diagnostics` 同窗口对上；
    - 不覆盖正式 `runtime_data/trading_plan_offline_eval_last.json` 或真实历史 `reports/trader_plans/`。

### 7.1 四张实施小卡（总索引，约束已下沉到阶段工作项）

- 使用纪律
  - 本节只作为总索引和统一定义，不作为唯一施工入口。
  - 每张小卡的关键约束必须同步出现在对应阶段工作项里：
    - 小卡 1 下沉到 `8.1 / 8.4 / 8.7 / 9`。
    - 小卡 2 下沉到 `8.2`。
    - 小卡 3 下沉到 `8.4`。
    - 小卡 4 下沉到 `8.5`。
  - 后续改本节时，必须同步检查对应阶段是否仍有直接可执行工作项。
  - 人话：新人只看阶段章节也必须看到该做什么，不能只靠读到本节才知道红线。

- 小卡 1：方案状态核对表
  - 我们想做什么（目标）
    - 给每个增强能力固定一个当前状态，避免新人把“诊断字段 / 文档草案 / 正式能力”混成一件事。
  - 为什么要做（贴近炒股赚钱）
    - 如果把只读诊断当成正式赚钱能力，最直接后果是错误放大仓位或错误放行策略，导致 `offline_eval / promotion_evidence` 的真钱判断被污染。
  - 做完如何判断有没有用（验收）
    - 任一能力开工前，都能在本表找到状态、准入边界、消费者和验收分级；找不到则暂停补表。
  - 状态枚举
    - `已生产使用`：已经影响正式主链，必须用 E/F/G 类验收保护。
    - `已诊断`：已有字段或报告留痕，只能解释，不直接改正式行为。
    - `影子验证`：会计算候选结果，但不得改变正式 signals、排序、权重或持仓裁决。
    - `文档草案`：只有方案，未形成代码契约。
    - `待实现`：方向成立，但还缺契约、消费者或测试。
    - `禁止接入`：当前阶段不得进入正式主链。
  - 当前状态表（2026-04-16）
    - `style_fit`
      - 当前状态：`已诊断 / 影子验证`
      - 复用优先：复用 `strategies/stock_selector_lgbm_ranker.py` 里的 `score_style_fit` 诊断留痕。
      - 禁止事项：不得写成已接管正式风格适配；不得静默改正式主排序。
      - 验收分级：C 类；若申请正式排序，升级 E 类。
    - `held_action_score`
      - 当前状态：`文档草案 / 待实现`
      - 复用优先：优先复用现有 `held_reasoning_snapshot`、trader held 输出骨架、`stock_selection_quality` 和 `style_fit` 证据。
      - 允许局部重设计：若直接塞进现有 held 字段会造成语义混淆，允许新增独立只读契约字段，但必须先补契约和测试。
      - 禁止事项：未完成契约前，不得接入正式持仓裁决、Team Gate 或 RL 训练标签。
      - 验收分级：A 类；进入影子后 C 类；进入正式持仓裁决前必须 E/F 类。
    - `trader_posterior`
      - 当前状态：`待实现 / 只能并入现有 posterior 链`
      - 复用优先：复用 `score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy`。
      - 禁止事项：不得新建第二 posterior 主链；不得和 `profitability_gate` 形成双门禁。
      - 验收分级：D 类；若影响仓位缩放，升级 E 类。
    - `regime_posterior`
      - 当前状态：`成熟地基上渐进增强`
      - 复用优先：复用现有 position sizing posterior / mode policy 的 regime 证据链。
      - 禁止事项：不得把最终 `capital_scale_hint` 回灌 RL。
      - 验收分级：D 类；影响正式仓位时升级 E 类。
    - `profit_path_diagnostics` 分层损耗字段
      - 当前状态：`契约建议 / 低风险优先项`
      - 复用优先：复用现有 `profit_path_diagnostics`，只读汇总正式事实。
      - 禁止事项：不得重算第二套 `offline_eval / promotion_evidence`。
      - 验收分级：B 类。
    - `scarcity / crowding`
      - 当前状态：`研究草案 / 禁止正式接入`
      - 复用优先：先复用现有 seat budget、reentry、Team Gate 诊断。
      - 禁止事项：不得绕过 `seat_budget / reentry / promotion_evidence` 变成正式门禁。
      - 验收分级：A/B 类；申请正式配置前重立项。
    - `replacement`
      - 当前状态：`延后研究 / 禁止正式接入`
      - 复用优先：先和现有 reentry governance、seat budget 对齐。
      - 禁止事项：不得新增第二套 replacement gate。
      - 验收分级：A/B 类；申请正式执行前重立项。
    - `Team Gate apply`
      - 当前状态：`已有地基 / apply 必须重新准入`
      - 复用优先：复用 `market_env_weight_policy_mode=off|shadow|apply`、Team Gate compare 和 `docs/howto/team_gate_replay.md`。
      - 禁止事项：不得扩成第二下单中心；不得复制 `seat_budget / reentry`。
      - 验收分级：E/F 类。
  - 测试与删除纪律
    - 新增状态或状态升级时，必须同步更新本表和对应测试。
    - 若某旧字段 / 旧脚本被判定为废弃，删除前必须先确认无生产消费者、无 README/docs/howto/测试引用，并补“旧入口不再出现”的回归测试。

- 小卡 2：阶段 2 分流卡（Bayes/Kelly 先做，还是监督学习先做）
  - 我们想做什么（目标）
    - 用阶段 1 的事实证据决定先做 3A 还是 3B，而不是按感觉选择。
  - 为什么要做（贴近炒股赚钱）
    - 如果主损耗在选股，却先做仓位证据，系统只是更会解释亏损；如果主损耗在仓位可信度，却继续改选股，可能错过真正能减少回撤和提高费后收益的改动。
  - 做完如何判断有没有用（验收）
    - 阶段 2 必须输出一份分流结论，写清证据来源、推荐顺序、反对另一方案的原因和下一阶段验收分级。
  - 推荐方案（最省心）
    - 若 `stock_selection_quality`、分 trader 切片质量、`signal_homogeneity / rl_training_homogeneity` 显示上游候选弱或 trader 同质化明显，优先 3B。
    - 若上游候选质量不构成主要阻断，但 `position_sizing_posterior / capital_scale_hint / promotion_evidence / profit_path_diagnostics` 指向仓位可信度或调仓证据薄弱，优先 3A。
    - 若两边都弱，先做阶段 1 的只读归因和 3B 契约 / 影子，不直接动正式仓位。
  - 备选方案（更强但更复杂）
    - 同时准备 3A 和 3B 的只读契约，但只允许一个方向进入正式实现。
    - 代价：文档和测试更多；收益：减少后续等待。
  - 必看证据
    - `runtime_data/stock_selection_quality_last.json`
    - `runtime_data/tmp/rl_training_homogeneity_last.json` 或对应同质化报告
    - `runtime_data/trading_plan_offline_eval_last.json`
    - `runtime_data/promotion_evidence_last.json`
    - `runtime_data/profit_path_diagnostics_last.json`
  - 决策输出格式
    - `decision=prefer_3A_bayes_kelly / prefer_3B_supervised / hold_for_more_evidence`
    - `primary_evidence`
    - `rejected_option_reason`
    - `required_validation_class`
    - `stop_condition`
  - 停止条件
    - 若阶段 1 证据不能区分“选股差、同质化、posterior、Team Gate、执行约束”哪层更重，不进入 3A/3B 正式实现。
  - 测试与删除纪律
    - 分流结论若废弃旧入口或旧报告，必须同步删除或改写对应测试；禁止测试继续要求旧字段存在。

- 小卡 3：`style_fit / held_action_score` 契约卡
  - `style_fit` 监督式正式混分契约
    - 我们想做什么（目标）
      - 把“这只票像不像某个 trader 该赚的钱”用监督式模型小权重接入正式 LGBM 排序主分。
    - 为什么要做（贴近炒股赚钱）
      - LGBM 继续负责收益排序，监督式 `style_fit` 只轻微调整“票和 trader 是否匹配”，目标是减少 4 个 trader 股票池同质化，让各自更容易学到适合自己的赚钱方式。
    - 做完如何判断有没有用（验收）
      - 看正式选股 diagnostics 是否同时输出 raw/final 分数、监督式来源、混分计数；后续再看 `selector_money_first_v2 / promotion_evidence / profit_path_diagnostics` 是否没有被带坏。
    - 最小输入契约
      - `as_of_date`
      - `symbol`
      - `trader_type`
      - `role_identity`
      - `candidate_score`
      - `feature_scope_by_trader_ref`
      - `market_env_ref`
      - `stock_selection_quality_ref`
    - 最小输出契约
      - `schema_version=style_fit_shadow_score_v0`
      - `evidence_mode=diagnostic|shadow|formal_candidate`
      - `style_fit_score_0_1`
      - `style_fit_bucket=fit|neutral|mismatch|unknown`
      - `reason_codes`
      - `source_refs`
      - `style_fit_formal_blend_weight=0.10`
      - `score_lgbm_raw / score_lgbm_percentile / score_style_fit / score_final`
    - 明确禁止
      - 不回退旧启发式规则。
      - 不替代 LGBM 收益预测。
      - 不作为 RL 训练 label。
      - 不作为 MarketEnv 真值标签。
      - 不绕过 `feature_scope_by_trader` 的正式实验与 adopt 规则。
    - 当前状态
      - 当前推进路线已走到：`监督式 style_fit 来源校验 -> supervised_bound 风格读板 -> selector_money_first_v2 辅助读板 -> 小权重进生产排序`。
      - 旧启发式 `_style_fit(...)` 不再作为技术选项；缺监督式证据时只能回退纯 LGBM 分位排序。

  - `held_action_score` 最小契约草案
  - 我们想做什么（目标）
    - 把“持仓现在该继续拿、减一点、退出，还是允许加一点”的判断先做成只读评分契约。
  - 为什么要做（贴近炒股赚钱）
    - 持仓动作如果靠 RL 独自背全责，容易高换手或硬扛回撤；但如果评分直接接正式裁决，又可能在证据不足时误卖好票或加仓坏票。
  - 做完如何判断有没有用（验收）
    - 先看到稳定的只读评分、解释原因和消费者读板；未通过 `offline_eval / promotion_evidence` 前，不得进入正式持仓裁决。
  - 复用优先
    - 输入优先复用：
      - `held_reasoning_snapshot`
      - trader 当前 held 输出
      - `stock_selection_quality`
      - `style_fit` 诊断字段
      - 近窗口收益 / 回撤 / 波动 / 成本事实
      - trader role identity
    - 消费优先复用：
      - `cloud_review`
      - `review_case_pack`
      - `review_memory`
      - `evaluation_asset_manifest`
      - `profit_path_diagnostics`
  - 最小输入契约
    - `as_of_date`
    - `symbol`
    - `trader_type`
    - `current_position`
    - `held_days`
    - `unrealized_return`
    - `recent_return_window`
    - `drawdown_from_recent_high`
    - `turnover_cost_hint`
    - `style_fit_score`
    - `stock_selection_quality_ref`
    - `held_reasoning_snapshot_ref`
  - 最小输出契约
    - `schema_version=held_action_score_v0`
    - `evidence_mode=diagnostic|shadow|formal_candidate`
    - `score_0_1`
    - `action_hint=keep|reduce|exit|add_candidate|unknown`
    - `confidence_0_1`
    - `reason_codes`
    - `source_refs`
    - `rl_visibility=not_visible|readonly_candidate|forbidden`
    - `formal_use_allowed=false`（默认必须为 false）
  - 明确禁止
    - 不输出最终目标仓位。
    - 不输出下单指令。
    - 不作为 RL 训练 label。
    - 不进入 Team Gate 正式权重。
    - 不替代 Order Builder 的 seat / reentry / cash 约束。
  - 何时允许局部重设计
    - 如果复用 `held_reasoning_snapshot` 会让“RL 意图”和“监督评分”混成一个字段，必须新增独立只读契约，保持两者可区分。
  - 验收路径
    - A 类：先补契约和状态表。
    - C 类：影子评分必须证明不改正式持仓动作。
    - E/F 类：若申请进入正式裁决，必须补同窗口 `offline_eval / promotion_evidence / profit_path_diagnostics` 和必要的生产对齐回放。
  - 测试与删除纪律
    - 先补文档回归测试，防止 `formal_use_allowed=false`、`禁止 RL label`、`禁止下单指令` 被删。
    - 若未来删除旧 held helper，必须先证明所有正式 trader 已走统一 held 契约，且测试不再引用旧 helper。

- 小卡 4：Team Gate apply 准入卡
  - 我们想做什么（目标）
    - 把 Team Gate 从 shadow 升 apply 的条件写成准入卡，避免“看起来有解释”就直接改变团队权重。
  - 为什么要做（贴近炒股赚钱）
    - Team Gate 会影响钱在不同 trader 之间怎么分；如果证据不够就 apply，可能把钱从真正赚钱的 trader 挪走。
  - 做完如何判断有没有用（验收）
    - apply 前必须证明 shadow 不改正式行为、compare 有正向证据、`offline_eval / promotion_evidence / profit_path_diagnostics` 结论一致，并且有回退方案。
  - 复用优先
    - 复用 `market_env_weight_policy_mode=off|shadow|apply`。
    - 复用 `docs/howto/team_gate_replay.md` 的 Team Gate 回放入口。
    - 复用 `team_gate_long_window_compare`，不新建第二套 Team Gate 回测工具。
  - apply 前置条件
    - shadow 模式至少通过测试证明不改变正式 signals / 权重 / 排序。
    - compare 必须同窗口、同成本、同计划根目录对照。
    - `profit_path_diagnostics` 没有指出主要损耗其实来自上游选股、posterior、seat 或 reentry。
    - `promotion_evidence` 没有给出相反的暂停 / 延后理由。
    - 有明确 `off` 回退路径。
  - 默认最小证据门槛
    - `project_compare_ready_windows >= 3`
    - `project_compare_positive_delta_windows >= 2`
    - 费后收益不劣于 baseline。
    - 最大回撤不明显恶化。
    - Turnover（换手率，人话：交易频繁程度，太高会被手续费吃掉利润）不明显恶化。
    - 不允许靠明显更高的换手或“隔天频繁替换持仓”换取表面收益；若 `trade_count / turnover / fees_total / avg_holding_stability`（平均持有稳定性，人话：买到票后有没有拿住，而不是刚买就换）明显变差，视为不满足 apply 准入。
    - 若已有服务或专项文档定义更严格阈值，以更严格者为准。
  - 升级路径
    - `off`：正式权重不受市场环境偏置影响。
    - `shadow`：只写 diagnostics，不改正式权重。
    - `apply_candidate`：报告建议可尝试，但仍不自动正式采用。
    - `apply`：只在准入证据齐全、测试通过、回退路径明确后启用。
  - 停止条件
    - 若 compare 结果和 `promotion_evidence` 或 `profit_path_diagnostics` 冲突，停止升级，先做跨层归因。
    - 若 apply 需要复制 `seat_budget / reentry` 逻辑，停止设计，回到职责边界复核。
  - 测试与删除纪律
    - 必须保留 shadow 不改正式行为的测试。
    - 若旧 Team Gate compare 脚本被新入口替代，必须先确认 README/howto/tests 不再引用旧入口，再删除旧脚本。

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

- 当前阶段状态总览（防漏报，后续汇报先看这里）
  - 我们想做什么（目标）
    - 把整份方案当前哪些已经完成、哪些只是文档/契约完成、哪些正式行为还没做完，先在这里一次说明白。
  - 为什么要做（贴近炒股赚钱）
    - 如果阶段状态写得不清楚，后续很容易误把“只是文档写清楚了”当成“正式交易能力已经落地了”，这会直接影响开发顺序，也会让赚钱主线判断失真。
  - 做完如何判断有没有用（验收）
    - 任何新人或新 AI 只看这一小节，就能先知道哪些阶段还能继续推进、哪些阶段只是观察项、哪些阶段绝不能误报为已完成。
  - 当前总览（2026-04-20，北京时间）
    - 阶段 0：`已完成`
      - 人话：方案入口、契约入口、前置护栏和清理 checklist 已落盘。
    - 阶段 1：`已完成 + 1 个观察项`
      - 已完成：根因复核、预算/席位/账本一致性修复、遗留清理、状态核对表。
      - 观察项：`signal_homogeneity` 的 official full-trader 样本，只保留弱跟进，不再卡主线。
    - 阶段 2：`已完成`
      - 人话：先做 Bayes/Kelly 还是监督学习增强，分流结论已经定稿。
    - 阶段 3A：`已完成`
      - 人话：posterior / Bayes/Kelly 的扩展地基、解释链和测试已落地。
    - 阶段 3B：`已完成`
      - 人话：监督式 `style_fit` 已接入正式排序主分；`held_action_score` 仍是 shadow，但这不构成阶段未完成，因为它本来就被设计成“本阶段只做到影子解释”。
    - 阶段 4：`已完成`
      - 人话：Team Gate 当前完成的是证据化和解释增强，不代表已经开更多激进 apply 方案。
    - 阶段 5：`已完成`
      - 人话：自动调参研究辅助已经有固定链路，但只做研究，不直改正式配置。
    - 阶段 6：`文档/边界/审批卡已完成，正式行为未完成`
      - 人话：RL 减负的施工图、红线、迁移矩阵、Step C 三张正式删除前审批卡已经有了；但 `RL observation / serving` 还没有按这套方案真正删字段或改默认输入，不能误报成“RL 已经减负完成”。
    - 阶段 7：`门槛/契约已完成，正式收口未完成`
      - 人话：已经有“什么时候才允许讨论 RL 进一步缩责”的门槛，但还没有正式影子结论，更没有改默认 reward / observation / serving。
    - 阶段 8：`已完成（延后复核结论）`
      - 人话：这是延后候选池，不是当前必须继续施工的主线。
  - 当前仍应视为“未完成主线”的只有 2 类
    - `阶段 6`：RL 减负正式输入可见性收口。
      - 当前最新收口（2026-04-20，北京时间）：`selection_scores_raw / effective_scores / ranked_symbols` 三张 Step C 系统级复核模板均已补齐，且都固定为 `system_review_status=blocked / ready_for_formal_deletion=no`；下一步只能等正式赚钱证据变健康后逐项重跑审批卡，不允许直接删字段。
    - `阶段 7`：RL 正式缩责是否成立的影子评估与后续专项参数适配。
      - 当前最新复核（2026-04-20，北京时间）：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::rl_closure_readiness.status=not_ready`，`formal_mainline_change_allowed=false`，`reason=upstream_or_posterior_or_behavior_evidence_not_ready`，`rl_feedback_policy=readonly_shadow_only`；因此阶段 7 只能保留门槛/读板/只读影子准备，不允许改默认 reward / observation / serving。
  - 当前仍保留但不应卡主线的观察项
    - `阶段 1 / signal_homogeneity official full-trader 样本`
      - 人话：这项更多是认知补强，不是当前赚钱主线必须先做完的阻塞项。
  - 当前仍保留但不应并入主线的挂起待办
    - `阶段 1 / opportunistic 恢复期高价票可成交性缺口`
      - 人话：这是恢复期资金上限和 A 股一手规则叠加后，导致强票可能完全买不进的真实问题；当前已明确先挂起，不为了这一个 trader 的恢复期场景打乱主线设计。

- 工作项
  - `[已完成]` 新建并修订根目录方案文档 `fix-jiaqiang-1.md`
  - `[已完成]` 把本方案涉及的正式入口同步到 `README.md / docs/architecture/PROJECT_CONTRACTS.md / docs/architecture/RL_MAINLINE_GUIDE.md`
  - `[已完成]` 在真正编码前，为 `cloud_review / review_case_pack / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 写出最小字段命名与消费者对齐清单
  - `[已完成]` 把统一评估中心工作设计压回“统一入口 / 统一契约 / 统一回测事实”，明确它不是第二报告中心，也不是正式赚钱裁决中心
  - `[持续纪律]` 如后续某阶段开始真正改动对应服务，再补对应 howto，禁止 howto 先于正式契约乱命名
  - `[持续纪律]` 若后续改 `UnifiedTrainingEvaluator / EvaluationResult / offline_eval` 调用链，必须同步检查 `docs/howto/evaluation_entrypoints.md` 与统一评估中心测试清单
  - `[已完成]` 建立“阶段完成即清理旧入口”的 checklist
    - 当前落地：`docs/architecture/FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md`
    - 当前边界：它只定义“何时允许清理”，不授权本轮直接删除未知旧入口。

### 8.1 阶段 1：现有机制去重与根因前置复核

- 业务目标
  - 先查清“为什么现在赚钱证据没完全起来”，不是急着往下游继续加花活。

- 为什么要做
  - 上游选股质量和 trader 同质化如果没改善，下游再精致也更像“解释亏损”，不一定真能改善赚钱。

- 验收方式
  - 验收分级：A 类文档 / 契约 + B 类只读诊断；若补 `profit_path_diagnostics` 字段，则按 B 类执行。
  - 至少输出 1 份“现有机制边界清单”和 1 份“根因复核结论”，能明确回答：
    - `stock_selection_quality` 当前差在哪；
    - 4 个 trader 是否仍长期同质；
    - `profitability_gate` 和未来 trader posterior 怎么分工；
    - `replacement` 想法与 `reentry / seat_budget` 如何避重叠。
    - 是否存在执行约束、seat 挤占、reentry、posterior / Team Gate 证据薄弱导致的利润损耗。
  - 根因复核结论必须区分：
    - 已确认事实；
    - 高优先级待验证假设；
    - 当前证据不足、不能下结论的项。
  - 若只补只读分层损耗字段，必须跑对应 smoke / 单测，确认不重算第二套 `offline_eval / promotion_evidence`。
  - 若阶段 1 只是复核和报告，不得宣称“已经提升收益”；收益判断必须等后续 `offline_eval / promotion_evidence` 证据。

- 推荐施工顺序（阶段 1 内部必须按这个排）
  - 第 1 步：先建“方案状态核对表”。
    - 目的：先把每个能力标成诊断、影子、正式、待实现或禁止接入，避免后续把只读字段误当真钱能力。
    - 验收：状态表至少覆盖 `style_fit / held_action_score / trader_posterior / regime_posterior / profit_path_diagnostics / scarcity / replacement / Team Gate apply`。
  - 第 2 步：再补或复核 `profit_path_diagnostics` 的只读分层归因。
    - 目的：先知道利润主要死在选股、posterior、Team Gate、seat / reentry，还是执行约束。
    - 验收：只读字段不得重算第二套 `offline_eval / promotion_evidence`，并保留原 5 类赚钱诊断读板。
  - 第 3 步：同步复核统一评估中心边界。
    - 目的：确认统一评估中心仍只做统一入口、统一契约、统一回测事实，不变成第二报告中心。
    - 验收：`EvaluationResult.metadata.engine_facts`、direct backtest 防扩散、schema EvaluationConfig 防误用测试仍是边界锚点。
  - 第 4 步：吸收 `fix-rl-3` 当前选股因子测试结果，形成阶段 1 根因复核结论。
    - 目的：把“上游选股 / trader 同质化”从待验证假设变成有证据支持或被否定的结论。
    - 验收：结论必须区分已确认事实、高优先级待验证假设、证据不足项。
  - 第 5 步：再输出“复用 / 扩展 / 不做”清单，作为阶段 2 分流输入。
    - 目的：让阶段 2 用事实决定先 3A 还是先 3B，而不是按感觉开工。
    - 验收：清单必须写清每项能力的消费者、是否影响正式交易、对应验收分级。
  - 人话：
    - 先把地图画准，再决定先修哪条路。
    - 这样做不会直接提高收益，但能避免把开发时间花在不影响真钱结果的地方。

- 工作项
  - `[已完成]` 按 `7.1 小卡 1` 建立并维护“方案状态核对表”，至少覆盖 `style_fit / held_action_score / trader_posterior / regime_posterior / profit_path_diagnostics / scarcity / replacement / Team Gate apply`
    - 当前落地：`docs/architecture/FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md`
  - `[已完成]` 每个状态项必须写清 `当前状态 / 复用优先 / 禁止事项 / 验收分级 / 是否允许正式接入`
    - 当前纪律：后续任何状态升级或正式接入申请，必须先更新该表，再改代码。
  - `[已完成]` 吸收截至 `2026-04-17` 当前 `fix-rl-3` 已落地选股因子与 factor matrix 结果，锁定阶段 1 当前根因结论与阶段 3A / 3B 顺序
    - 当前锁定：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json` 给出 `stage2_split_decision=prefer_3B_supervised`；这里只表示当前优先级，不宣称 3B 已证明更赚钱。
  - `[已完成]` 复核 `stock_selection_quality` 与分 trader 切片质量
    - 当前入口：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::quality_section`
    - 当前补强：已把 `stock_selection_quality_weekly_rollup_last.json` 与 `stock_selection_quality_regime_slice_last.json` 摘要并入 rootcause 读板；现在不只看单张 ICIR 快照，也能看真实/回放周度覆盖和各 trader 的 regime 最强/最弱切片。
  - `[观察项 / 弱跟进]` 复核 `signal_homogeneity` 与 trader 风格差异
    - 当前入口：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::homogeneity_section.signal_homogeneity_history_summary`
    - 当前口径改成“双层判断”，防止“上游已分化、正式计划当天没票”时把整个判断卡死：
      - `selector` 层（上游候选层）：
        - 回答的问题：`LGBM / selector` 训练或日常选股后，4 个 trader 收到的股票池是否已经分化。
        - 当前事实源：`runtime_data/stock_selection_history/<YYYY-MM-DD>_stock_selection_by_trader.json`、`runtime_data/stock_selection_quality_last.json`、`runtime_data/stock_selection_quality_weekly_rollup_last.json`。
        - 允许用途：用于上游选股质量、per-trader 因子差异、角色风格是否开始分开的“初判”。
        - 禁止误用：不得把 selector 层初判直接写成“真实正式计划已分化”或“真钱执行层已验证更赚钱”。
      - `official` 层（正式计划层）：
        - 回答的问题：在真实日常链路里，加上账户、仓位、门禁、Team Gate、执行约束后，4 个 trader 最终计划是否仍然分化。
        - 当前事实源：`reports/trader_plans/<YYYY-MM-DD>/trading_plan_*.json` 与 `trading_plan_default.json::diagnostics`。
        - 正式结论边界：只有 official 层样本，才能回答“真实日常链路里 4 个 trader 是否分化”。
    - 当前结论：已补历史聚合读板；本轮继续补“latest default 缺失或样本过薄时，从同日 `stable / trend / opportunistic / explorer` plan 重建 fresh full-trader 样本”的只读能力。验收通过后，再据最新样本判断 4 trader 是真分化还是表面分化。
    - 当前推进顺序：
      - 第 1 步：先看 selector 层是否已经出现 per-trader 股票池差异，用于判断上游选股是否值得继续细化。
      - 第 2 步：再看 official 层是否把这些差异保留下来，用于判断真实计划链有没有把差异吃掉。
      - 第 3 步：若 selector 层已分化、official 层却长期不分化或长期无票，优先排查计划生成 / seat / reentry / Team Gate / 执行约束，而不是回头误判“LGBM 一定没用”。
    - 注意：fresh full-trader official 样本还必须有 `latest_signal_homogeneity_symbol_count_total > 0`，否则只能说明 4 个 trader 计划文件齐了，不能说明当天有选票可比较。
    - 当前触发方式：
      - selector 层样本：由正式 `stock_selection` 日常链自动落盘，必要时可直接读取对应交易日 snapshot 做上游初判。
      - official 层样本：正式 `signal_homogeneity` 由计划生成链自动写入 `trading_plan_default.json::diagnostics`。
      - 阶段 1 rootcause 汇总读板：自 `2026-04-18` 晚间起，周度 `trading_plan_offline_eval` 成功或“同 window_end 跳过但仍刷新证据”时，会 best-effort 自动刷新 `runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json`；`tools/diagnostics/build_fix_jiaqiang_stage1_rootcause_review.py` 继续保留为手动补刷入口。人话：正式计划仍负责每天产生日常原始样本，而阶段 1 这份汇总读板现在也会随周度证据链自动变新，不再只靠人手动跑。
    - 当前推进口径：优先继续积累并读取 `official` 样本（`reports/trader_plans/<YYYY-MM-DD>/...`）；后续若要接入 `production_aligned_replay` 样本，必须单独标注 `scene_type / effective_plan_root`，禁止和 official 样本混在同一条 latest 结论里。
    - 场景边界：
      - selector 样本回答“上游候选层里 4 个 trader 是否开始分化”；
      - official 样本回答“真实日常链路里 4 个 trader 是否分化”；
      - replay 样本回答“固定历史窗口里 4 个 trader 是否稳定分化”。
      - 三者都能帮助赚钱分析，但不能互相替代。
    - 后续扩展纪律：若未来把 replay 样本正式并入 rootcause，同步补 `scene_type / effective_plan_root / producer_trace_id(追踪 ID，人话：这份样本是由哪次回放或哪次任务生成的身份标识)`，并补 Docker 测试锁住“不混 official / replay”的消费者口径。
    - 当前停止条件：
      - 在 selector 层，可以先写“上游候选是否已分化”的阶段性判断；
      - 在 official 层，拿到“新鲜且有票”的 latest informative full-trader 样本前，不提前写成“4 trader 已确认同质”或“4 trader 已确认分化”；最多只能写成“结构已补齐，但今日样本不具备比较价值”。
    - 当前读板补强：`homogeneity_section.latest_informative_signal_homogeneity_summary` 会单独给出“最近一次真正有票可比较”的 4-trader official 样本摘要，避免 latest 当天没票时还要人工翻 history。
    - 当前读板补强：`homogeneity_section.trader_style_divergence_facts` 会把 official 选票 latest、最近一次 informative 样本，以及 `rl_training_homogeneity` 当前行为分化读板并排放在一起，方便判断“问题主要卡在选票层，还是动作层”。
    - 当前读板补强：`homogeneity_section.trader_style_divergence_review_readiness` 会明确写出“当前够不够正式复核 trader 风格差异、卡在哪、下一步等什么”，避免不同人对同一份样本得出不同结论。
    - 当前收口状态：主动开发已完成；`official` 层买票差异只保留为弱信息跟进，不再作为 `fix-jiaqiang-1` 的重要阻塞项。原因是正式买票会被资金、风险再入场、仓位、Team Gate、执行约束、RL 动作等多层因素干扰，一次或少数几次买票不能稳定证明 trader 风格是否分化。主判断继续以前置的 `selector` 层股票池差异、风格化评分、分 trader 赚钱证据为准；`official` 层只用于观察真实计划链是否把上游差异完全吃掉。
    - 当前阶段结论：这条现在属于“有新鲜 informative 样本就顺手更新，没有也不阻塞主线”的观察项；后续新人或新 AI 不要再把它当成本阶段的关键卡点。
    - 当前快速收口口径（2026-04-18 夜间，北京时间）：可以用历史 `reports/trader_plans/*` 里的 official informative 样本先做阶段性收口，但不能写成“最新正式日已确认”。当前 rootcause 已读到最近一次有票可比样本为 `2026-04-03`，`avg_pairwise_jaccard=0.0`；这说明历史 official 样本里 4 个 trader 选票有明显分化，但 latest `2026-04-17` 仍是 `latest_signal_homogeneity_symbol_count_total=0`，所以最新日只能写“当天无票，不具备比较价值”。人话：历史能先说明系统不是完全同质，最新日还要等有票的正式样本。
    - 当前手动补样本复核（2026-04-18 夜间，北京时间）：已用正式入口 `tools/run_trader_plan_export_once.py --as-of-date 2026-04-17 --plan-mode force_regenerate` 重导近最新 official 样本；`runtime_data/stock_selection_history/2026-04-17_stock_selection_by_trader.json` 中 4 个 trader 各有 20 只上游候选，但重导后的 `reports/trader_plans/2026-04-17/trading_plan_default.json / trading_plan_stable.json / trading_plan_trend.json / trading_plan_opportunistic.json / trading_plan_explorer.json` 均为 `orders=0 / signals=0`。因此这一天不是“没跑导出”，而是正式计划层无新买票，仍不能作为 official 分化判断样本；后续不要重复用同一天补样本，应等待或生成真正有新买票的 official 样本。
    - 当前反复杂化结论（2026-04-18 夜间，北京时间）：不新增“压制资金/仓位来强行诱导 4 trader 买票”的实验路径。若未来确需复核真实计划层差异，只复用已有正式计划导出、生产对齐回放或 selector 层评分链路，不新增第二套报告中心或专用口径。
  - `[已完成]` 复核 `profit_path_diagnostics` 是否已能解释上游损耗、posterior 损耗、Team Gate 损耗、执行约束损耗；若不能，优先补只读分层字段
    - 当前落地：`runtime_data/profit_path_diagnostics_last.json::aggregate.{upstream_selection_loss,posterior_sizing_loss,team_gate_loss,execution_constraint_loss}` 与 `results.loss_layer_summary`
  - `[已完成]` 复核统一评估中心是否仍只承担“入口 / 契约 / 回测事实”三类职责；若发现旧兼容分支在生成第二套赚钱结论，先按消费者搜索和测试准入退役该分支
    - 当前入口：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::boundary_section.unified_evaluation_center_boundary`
  - `[已完成]` 梳理 `profitability_gate` 的消费者与边界
    - 当前入口：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::boundary_section.profitability_gate_boundary`
  - `[已完成]` 梳理 `seat_budget / reentry governance` 的正式执行边界
    - 当前入口：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::boundary_section.seat_reentry_boundary`
    - 当前根因复核（2026-04-18 深夜，北京时间）：`2026-04-17` 不是“没钱/满仓”导致不下单，而是再入场治理把 `base_effective_position_limit=0.05` 进一步压成了 `adjusted_effective_position_limit=0.0`。关键事实：账户当日 `positions_symbol_count=0`、现金约 `9.17w`，但 `peak_drawdown≈20.99%` 超过 `10%` 阈值后进入 `risk_capped`；随后 `market_env=trend_down` 且 `account_recovery.reason=peak_drawdown_still_too_deep`，最终落到 `stage=wait / sell_only`。人话：这是“规则把恢复卡死了”，不是“没钱买”。
    - 当前修订方向（已确认，优先级高）：
      - `[已完成]` 第 1 步：空仓恢复特判。账户若已连续数日空仓，不再要求只能靠净值继续反弹来证明恢复；满足“市场未明显继续恶化 + 上游证据可用”时，允许进入 `l1` 微仓试探。
      - `[已完成]` 第 2 步：低置信度 `trend_down` 软化。`market_env` 只有在 `confidence / trend_strength` 都足够高时，才允许作为 `risk-off` 硬阻断；低把握度下降标签只保留为谨慎信号。
      - `[已完成]` 第 3 步：深回撤阈值渐进化。`peak_drawdown > 2x max_peak_drawdown` 不再一刀切继续 `weak`；改为更深回撤才硬压，边界区结合空仓与近几日修复事实决定是否放行 `l1`。
    - 当前停止条件：`reentry_governance` 在“空仓 + 现金充足 + 市场未继续恶化”的场景下，不再长期锁死为 `wait/sell_only`；同时仍保留大回撤后的谨慎恢复，不允许直接回到满仓。
    - 当前真环境验收（2026-04-18 深夜，北京时间）：重导 `2026-04-17` 后，`risk_reentry_governance` 已从旧结论 `stage=wait / adjusted_effective_position_limit=0.0 / sell_only` 变为 `stage=l1 / adjusted_effective_position_limit=0.025 / partial_recovery_confirmed`；`market_recovery.reason=risk_off_signal_low_confidence`，`account_recovery.reason=account_flat_after_derisking_ready_for_probe`。当天仍无订单的直接原因已变成 `no_trader_signals`，不再是风控把仓位压成 0。人话：风控死锁已解开，剩下是 RL/信号层当天没决定出手。
    - 当前二次根因复核（2026-04-19 清晨，北京时间）：`no_trader_signals` 的直接根因不是“RL 模型没学会”，而是 `default/team` 计划在进入 `TeamDecisionCoordinator / per-trader RL serving` 前，没有先给 4 个 trader 预置命名 `seat_state_snapshot`；同时账户快照里只有 `legacy_unassigned`，没有 `stable/trend/opportunistic/explorer` 的命名席位。结果是 RL serving 先看到 `approved_buying_power=0`，4 个 trader 一起退成 `hold`。人话：这是“席位资金视图缺位”，不是“模型不会买”。
    - 当前二次修法（2026-04-19 清晨，北京时间，已完成）：
      - `[已完成]` 在 `default/team` 计划进入 `TeamDecisionCoordinator` 前，若 `plan_inputs.default.portfolio_context.seat_state_snapshot` 还缺失，先按 `account_config + preview team_seat_budget` 预置 4 个命名席位快照。
      - `[已完成]` 当账本只有 `legacy_unassigned`、named seat 在 ledger 缺位时，允许 `seat_state_snapshot` 用 `team_seat_budget.deployable_cash_limit_value` 回退生成 `approved_buying_power`，避免“明明有现金，席位却看见 0 元预算”。
      - `[已完成]` 为上述两步补 Docker 单测：保护“默认计划预置命名席位快照”和“named seat 缺位时预算上限回退”两条主链，防止以后回归。
    - 当前三次根因复核（2026-04-19 早晨，北京时间）：预置席位后，`rl_serving_no_actionable_signals` 已消失，但正式链路一度仍落到 `no_executable_orders`。继续下钻发现不是“又没钱了”，而是 `team_seat_budget.max_new_risk_this_cycle` 在正式消费者里被当成现金金额使用，但它实际是治理比例/预算提示；例如 `0.19125` 被误当成 `0.19125 元`，把 stable/opportunistic/explorer 的可买预算压成了几毛钱。人话：字段单位混了，真钱预算被误缩小了。
    - 当前三次修法（2026-04-19 早晨，北京时间，已完成）：
      - `[已完成]` 明确 `max_new_risk_this_cycle` 只当治理读板字段，不再让 `seat_state_snapshot / order_builder` 直接把它当现金金额。
      - `[已完成]` 当 `deployable_cash_limit_value` 与 `max_new_risk_this_cycle` 同时存在、且后者明显是比例（`<=1.0`）时，正式可买金额优先按 `deployable_cash_limit_value` 解释。
      - `[已完成]` 补 Docker 单测，保护“比例字段不能被误当现金金额”这条规则。
    - 当前最新真环境验收（2026-04-19 早晨，北京时间）：再次重导 `2026-04-17` 后，4 个 trader 的 `rl_serving_summary` 已恢复为 `reason=ok`，且都有 `selected_new_buy_count > 0`；正式导出已从“全部无信号/无订单”推进到“成功生成 3 笔订单、总额约 5731 元”。其中 `stable` 成功下 1 笔、`explorer` 成功下 2 笔；`trend / opportunistic` 仍无单，但当时原因已缩小为“单票价格较高 + `effective_position_limit=0.025` + A 股一手 100 股规则”共同作用，导致目标仓位折算后还买不到一手。人话：系统死锁已经拆开，剩余是更细的仓位/标的价格匹配问题。
    - 当前四次修法（2026-04-19 上午，北京时间，已完成）：按最新业务决策，不再新增“可买性检查”这类复杂第二规则，改为把 `risk_reentry_governance.stage=l1` 的正式单票试探上限统一提升到“总资产 5% 且不高于 base effective_position_limit”。人话：先让系统在微仓恢复期真正买得进去，再看赚钱效果，而不是继续叠加复杂判断。
    - 当前四次真环境验收（2026-04-19 上午，北京时间）：重导 `2026-04-17` 后，`risk_reentry_governance.adjusted_effective_position_limit=0.05`、`l1_probe_position_limit=0.05`；正式订单仍为 3 笔，但总金额从约 `5731` 元提升到 `12841` 元，其中 `stable` 1 笔约 `4137` 元，`explorer` 2 笔约 `8704` 元。`trend` 仍无单的最新直接约束已变成 `team_seat_budget.status=limited / constraints_applied=no_owned_signals_today`，`opportunistic` 仍主要受高价候选与一手规则影响；二者不在本次“5% 微仓试探上限”修法里继续扩张。
    - 当前五次根因复核（2026-04-19 上午，北京时间）：`trend` 继续无单并不是“5% 还不够”，而是 `seat_state_snapshot` 复用了 team/default 预览预算快照；当 team/default 最终没选中 `trend` 的 owned signal 时，快照把 `trend` 标成了 `limited + no_owned_signals_today`，订单层又把它直接解释成 0 预算。与此同时，`trend` 自己的 trader 信号里其实已经带着正的 `approved_buying_power / deployable_cash`，并且 `601698.SH` 的一手成本约 `3398` 元，本来在 5% 口径下可以买。人话：这是旧快照把真预算盖掉了，不是 `trend` 真没钱。
    - 当前五次修法（2026-04-19 上午，北京时间，已完成）：
      - `[已完成]` 在 `order_builder` 增加最小 `signal_meta_budget_fallback`：仅当 seat 快照是 `limited + no_owned_signals_today`，但当前信号自己已给出正的 `approved_buying_power / deployable_cash` 时，允许用这条信号的预算恢复买单。
      - `[已完成]` 严格限制该回退边界：不对 `frozen / sell_only / global_risk_blocked` 生效，避免绕开正式风控。
      - `[已完成]` 补 Docker 单测，保护“stale seat snapshot 误杀时允许恢复”这条链路。
    - 当前五次真环境验收（2026-04-19 上午，北京时间）：再次重导 `2026-04-17` 后，正式订单从 `3` 笔增至 `6` 笔，总金额从约 `12841` 元进一步提升到 `18415` 元；其中 `trend` 已恢复 1 笔 `601698.SH`、100 股、约 `3398` 元。`opportunistic` 仍为 0 单，但当前原因已经收敛为“高价票在 5% 单票试探上限下依然买不起 1 手”，不是 seat budget 快照误杀。
    - 当前六次根因复核（2026-04-19 上午，北京时间）：`default/team` 这条线也曾触发 `signal_meta_budget_fallback`，说明仅靠订单层回退并没有完全解决根因。继续下钻后确认，真正的上游根因是：default/team 订单层在构建可执行订单时，使用的是更早为 `TeamDecisionCoordinator / RL serving` 预置的 preview `seat_state_snapshot`；而真正基于最终团队信号生成的 `team_account_exposure / team_seat_budget` 要到订单层之后才生成并回写到 diagnostics。人话：系统先拿“预览预算”下单，真正的“最终预算”却晚了一步。
    - 当前六次修法（2026-04-19 上午，北京时间，已完成）：
      - `[已完成]` `default/team` 在进入订单层前，先基于“当前最终团队信号”现算 live `team_account_exposure + team_seat_budget`，再生成这一步专用的 `seat_state_snapshot`。
      - `[已完成]` 保留第五次的 `signal_meta_budget_fallback` 作为安全护栏，但它不再承担 `default/team` 的主修法职责。
      - `[已完成]` 补 Docker 生成链路单测，保护“default/team order builder 必须吃 live team budget snapshot”这条正式语义。
    - 当前六次真环境验收（2026-04-19 上午，北京时间）：再次重导 `2026-04-17` 后，`default/team diagnostics.executable_orders.seat_budget_signal_fallback_count=0`，说明正式团队订单层已不再依赖回退兜底；正式总结果继续保持 `6` 笔订单、总额约 `18415` 元。当前剩余真实约束继续收敛为：`opportunistic` 候选票一手太贵、在 `5%` 微仓试探上限下仍不可执行。
    - 当前挂起待办（2026-04-19 上午，北京时间）：`opportunistic` 在恢复期 `l1` 仍存在“RL 最终挑中的高价强票，本身看起来不错，但在 `5%` 单票上限 + A 股一手规则下完全买不进”的真实缺口。
      - 当前事实：这不是 seat snapshot、team budget、字段单位误用或 preview/live 预算错位造成的假问题；这些根因已修完后，`opportunistic` 仍因高价票不可执行而 0 单。
      - 当前业务判断：这条更像“恢复期风险边界下的待评估项”，不是当前必须立刻修掉的正式 bug。原因是 `opportunistic` 本来就偏高弹性，账户刚经历较大回撤时，不应为了“让它买得进去”就在执行层或再入场层继续放宽风险。
      - 当前边界：先不在 `order_builder / reentry governance` 再新增“高置信度特批一手”之类第二规则，避免把执行层做成第二选股/第二风控中心。
      - 后续推荐动作：若后面仍要优化，优先作为 `selector / RL` 上游待评估项处理，复核“账户规模适配 / 一手可执行性 / 高价票暴露”是否应进入机会型 trader 的候选排序、训练特征、观察输入或奖励约束；不优先走执行层放宽。
      - 当前验收口径：只有当历史同窗评估能证明“这类高价强票调整后，机会型 trader 的赚钱得分改善、最大回撤没有明显变差、且没有把恢复期风险重新放大”，才允许再讨论是否进入正式生产；在此之前，这条只保留为主方案待评估项，不得被新人或新 AI 误读为“必须马上修复”或“已解决”。
    - 当前七次根因复核（2026-04-19 上午，北京时间，已完成）：账户从 `11 万+` 到 `9 万+` 的回撤分析里，又确认了一条“证据链脏数据”根因：`paper_trading_last -> account_events -> account_snapshot` 这条官方纸面账本链，历史上没有把“正式 default/team 计划”和“per-trader / replay / compare 证据计划”彻底隔离，且 `fill.event_id` 身份只带 `epoch_id + trader_type + trade_signature`，不足以防止不同来源或重复回放混写。人话：有些亏损记录里混进了“不是这条正式计划该写的钱包流水”。
    - 当前七次修法（2026-04-19 上午，北京时间，已完成）：
      - `[已完成]` 在项目契约里写死：官方 `account_events.jsonl` 只允许由正式 `reports/trader_plans/<date>/trading_plan_default.json` 驱动；per-trader/replay/compare 只保留证据角色。
      - `[已完成]` 纸面回放 `fill` 增加 `source_scope / source_plan_root / source_plan_identity / source_epoch_id` 身份字段，并把它纳入稳定 `event_id` 计算边界。
      - `[已完成]` `generate_paper_trading_last_report(...)` 增加“官方账本写入护栏”：非官方 plan root 或非 `default` trader 只生成报告，不再写官方账本。
      - `[已完成]` 补 Docker 单测，保护“官方计划重复回放不重复入账、非官方计划不污染官方账本”两条主链。
    - 备选方案评估（暂不推进）：若继续做“恢复评分模型”（把历史回撤、市场环境、selector 质量、近期命中率、账户修复合成一个分数），潜在收益是更平滑、更像专业风控；但风险是会新增一层模型治理、训练/验证/版本追踪、UI 解释和回放验收，容易和现有 `risk_hard_limits / reentry_governance / market_env` 职责重叠。当前最省心方案已解除死锁且保留解释性，备选方案先作为后续研究项，不进入本阶段实施。
  - `[已完成]` 审计并确认以下路径属于历史遗留或测试残留，不是当前正式消费者路径：`trad_data/unified/raw/index/symbol/`、`trad_data/unified/raw/stock/fundamental/symbol/`、`trad_data/unified/raw/fund/institutional_flow/` 顶层 stray file、`trad_data/unified/raw/index/daily/000001.SH_daily_test.csv`
  - `[已完成]` 清理已确认无人使用的遗留目录与 stray file（孤立旧文件，人话：不再属于正式数据结构但还躺在磁盘上的旧文件）
  - `[持续纪律]` 若后续再发现新的历史路径，继续按“代码消费者 + 文档引用 + Docker 测试”三步复核后再清理
  - `[已完成]` 形成“复用 / 扩展 / 不做”清单，作为阶段 2–6 前置输入
    - 当前入口：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::reuse_extend_not_do`

### 8.2 阶段 2：根因分流决策（先判断谁先做）

- 业务目标
  - 用阶段 1 的事实结论，决定“先做监督学习增强”还是“先做 Bayes/Kelly 扩展”。

- 为什么要单列
  - 当前项目的真实风险不是“阶段少一层”，而是“明明主根因还在上游，却先去美化下游证据层”。

- 验收方式
  - 验收分级：A 类文档 / 契约 + D 类正式证据链读板，不因本阶段结论直接改生产配置。
  - 阶段 2 开始前必须已经拿到阶段 1 的 5 个输入：
    - 方案状态核对表；
    - `profit_path_diagnostics` 分层归因复核；
    - 统一评估中心边界复核；
    - 吸收 `fix-rl-3` 后的根因复核结论；
    - “复用 / 扩展 / 不做”清单。
  - 形成一份只基于事实的先后顺序结论，明确：
    - 当前主根因更偏上游还是中游；
    - 为什么不选另一条顺序；
    - 需要用哪些 Docker 验证来支持结论。
  - 必须引用阶段 1 的事实证据，并说明这些证据来自只读诊断、正式 `offline_eval / promotion_evidence`，还是生产对齐回放。
  - 若证据只到 B/C 类，不得把阶段 3A 或 3B 写成“已证明更赚钱”，只能写成下一步优先级。
  - 若证据暂时不足，不暂停全部推进；允许降级做 A/B/C 类工作，如契约、状态表、只读诊断和 shadow，但不得进入正式接入。

- 工作项
  - `[已完成]` 按 `7.1 小卡 2` 输出阶段 2 分流结论，格式固定为 `decision / primary_evidence / rejected_option_reason / required_validation_class / stop_condition`
    - 当前入口：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::stage2_split`
  - `[已完成]` 若分流结论为 `hold_for_more_evidence`，只能补只读诊断或契约，不进入 3A/3B 正式实现
    - 当前说明：本轮分流不是 `hold_for_more_evidence`，因此该降级分支不触发，但保留规则本身继续有效。
  - `[已完成]` 若阶段 2 无法直接推荐正式实现，必须给出可推进的降级任务清单，如 A 类契约、B 类只读读板或 C 类 shadow
    - 当前说明：本轮已能给出“先 3B、后 3A”的优先级，不触发额外降级清单；仍保留 `reuse_extend_not_do` 作为后续约束输入。
  - `[已完成]` 基于阶段 1 结果判断“Bayes/Kelly 先做”还是“监督学习先做”
    - 当前结论：先 `3B 监督学习增强 / 上游题库修复`，再继续补只读归因与 posterior 证据，不宜先把 `3A` 当第一主修线。
  - `[已完成]` 把结论同步回 README/docs 对应实施入口
    - 当前同步：`README.md`、`docs/howto/evaluation_entrypoints.md`、`docs/architecture/PROJECT_CONTRACTS.md`

### 8.3 阶段 3A：Bayes/Kelly 扩展（若阶段 2 判断应先做）

- 业务目标
  - 让系统更会回答“该信哪个 trader、证据够不够强、该不该换仓、该不该放大”。

- 为什么现在做
  - 当前已有 `score_return_calibration -> position_sizing_posterior -> position_sizing_mode_policy` 地基，改动集中、确定性高。

- 验收方式
  - 验收分级：D 类正式证据链增强；若改变正式仓位缩放语义，则升级为 E 类。
  - 新增证据字段可以落盘到现有正式证据链；
  - 不新增第二 posterior 主链；
  - Docker 内相关单测通过。
  - 只做 explain / stale guard 时，至少跑 posterior / mode policy 单测，并确认 `cloud_review / evaluation_asset_manifest / profit_path_diagnostics` 只读消费。
  - 若新增字段会影响正式 `capital_scale_hint` 或仓位放缩，必须补 `offline_eval / promotion_evidence / profit_path_diagnostics` 对照；高影响时再补生产对齐回放小窗口。

- 工作项
  - `[已完成]` 扩展 trader 可信度后验口径
    - 当前落地：`position_sizing_posterior_last.json::governed.trader_credibility_summary`，只读说明每个 trader 的后验样本数、可信桶和 horizon 证据，不新建第二 posterior 主链。
  - `[已完成]` 扩展 regime 条件可信度口径
    - 当前落地：`position_sizing_posterior_last.json::governed.regime_conditional_credibility`，从 offline_eval history 的 market_env 标签聚合，只做诊断，不改仓位缩放。
  - `[已完成]` 扩展“是否值得调仓”的证据阈值
    - 当前落地：`position_sizing_posterior_last.json::governed.rebalance_evidence_thresholds`，规则为 `edge_lcb_positive_v0` 的只读候选提示，不直接触发换仓，不替代 reentry / seat_budget / promotion_evidence。
  - `[已完成]` 把新增证据字段接到 Team Gate / Trading Plan 诊断层，但不改正式执行语义
    - 当前落地：`formal_evidence_summary.position_sizing_posterior` 与 `trading_plan_brief.posterior_evidence` 透传新增摘要；正式 Team Gate apply、仓位放缩、候选排序均未改变。
  - `[已完成]` 把 posterior 证据同步到 `cloud_review / review_case_pack / evaluation_asset_manifest / profit_path_diagnostics` 的只读解释层
    - 当前落地：`formal_evidence_summary.position_sizing_posterior`、`review_case_pack.governance_summary.analysis_appendix_references[*].owner_layer=posterior_sizing`、`evaluation_asset_manifest` 的 posterior 读板入口、`profit_path_diagnostics.aggregate.posterior_sizing_loss`。
  - `[已完成]` 补强 Bayes/Kelly 单测与 stale guard（过期保护，人话：证据太旧就保守回退）
    - 当前验证：`tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py`、`tests/unit/test_trading_plan_briefing_service.py`、`tests/unit/test_cloud_review_payload_service.py`、`tests/unit/test_evaluation_asset_manifest_service.py`、`tests/unit/test_profit_path_diagnostics_service.py` 已在 Docker 内通过。

### 8.4 阶段 3B：监督学习增强（若阶段 2 判断应先做）

- 业务目标
  - 让监督学习不只做“谁更像好股票”，还开始做“谁更适合哪个 trader、哪些持仓动作更值得做”。

- 实施前先看
  - 先看 `6.3.1` 的坑 1 / 坑 2 / 坑 3；
  - 若涉及 RL 只读参考边界，再同步看 `8.7.1` 第 2 层。

- 为什么要做
  - 这一步最接近“直接改善选股和动作质量”，但必须建立在阶段 1–2 已厘清边界的前提上。

- 验收方式
  - 验收分级：`style_fit` 已进入正式排序主分，按 E 类管理；`held_action_score` 契约按 A 类，若进入正式持仓裁决再升级为 E 类。
  - `style_fit` 与 `held_action_score` 有明确输入输出契约；
  - 不把评分增强误做成第二交易主脑；
  - 选股质量和相关计划链路测试通过。
  - `style_fit` 报告必须明确写出监督式来源、混分权重、raw/final 分数和缺失回退策略。
  - `held_action_score` 在最小契约和测试完成前，只能写入文档草案或诊断方案，不能进入正式持仓裁决。
  - 影子阶段必须证明不会静默改变正式候选排序、正式持仓动作、Team Gate 或 RL 训练标签。
  - 若未来申请进入正式候选链或持仓裁决，必须补同窗口 `offline_eval / promotion_evidence`，并视影响面补生产对齐回放。
  - 若正式证据不足，`held_action_score` 不算失败；降级保留为契约 / 只读诊断 / shadow 评分，继续积累证据。

- 工作项
  - `[已完成]` 开工前必须回看 `7.1 小卡 1`，确认 `style_fit / held_action_score` 的当前状态没有被误写成正式能力
  - `[已完成]` 按 `7.1 小卡 3` 为 `held_action_score` 落一份最小契约草案，包含输入契约、输出契约、消费者、禁止事项和验收路径
  - `[已完成]` 为 `held_action_score` 补文档回归测试，锁住 `formal_use_allowed=false`、不输出下单指令、不作为 RL 训练 label、不进入 Team Gate 正式权重
  - `[已完成]` 若 `held_action_score` 暂不满足正式裁决门槛，必须明确降级状态为 `文档草案 / 已诊断 / 影子验证` 之一，并写入状态核对表
  - `[已完成]` 建立 `style_fit / held_action_score` 状态核对表，明确 `已诊断 / 影子 / 正式` 三种状态。
  - `[已完成]` 设计最小 `style_fit` 评分契约
  - `[已完成]` 设计最小 `held_action_score` 评分契约
  - `[已完成]` 明确消费者、落盘路径、是否只读或是否进入诊断层
  - `[已完成]` 为 `style_fit` 落一份只读 shadow 读板产物，并先同步到 `review_case_pack / evaluation_asset_manifest / context_hub_manifest` 的解释层
    - 当前状态（2026-04-18，北京时间）：`runtime_data/tmp/style_fit_shadow_report_last.json` 已优先消费监督式 shadow 模型推理结果；候选项通过 `style_fit_score_source=supervised_shadow_model` 标明来源，且 `formal_use_allowed=false` 保持不变。
  - `[已完成]` 为正式 selector registry 增加 `style_fit shadow` 元数据自修复
    - 当前状态（2026-04-18，北京时间）：`runtime_data/stock_selector_registry__global.json` 若是历史旧记录、缺少 `style_fit_source_mode / style_fit_shadow_*` 字段，现已在下一次 registry bootstrap / adopt 时自动回填为监督式 shadow 元数据；人话：以后 UI 和 AI 看正式 selector，不需要再猜这份风格证据来源。
  - `[已完成]` 监督式 `style_fit` 当前生成链收口
    - 当前路线：`supervised_source_guard -> style_fit_shadow_report(supervised_bound) -> selector_money_first_v2_aux_read -> apply_candidate -> low_weight production blend`
    - 当前边界（2026-04-19，北京时间）：用户已授权进入正式排序主分；正式 LGBMRanker 只允许消费监督式 `style_fit` 小权重混分，`formal_use_allowed=false` 继续保留为历史读板字段，不再代表排序层不可使用。
    - 当前纪律：旧人工规则 `style_fit` 已从当前主链退役；正式排序不得回退旧启发式规则。缺监督式模型、缺单票特征或来源不是 `supervised_shadow_model` 时，只能回退纯 LGBM 分位排序，并在 diagnostics 留痕。
  - `[已完成]` 监督式 `style_fit` 接入正式排序主分
    - 契约：默认 `style_fit_formal_blend_weight=0.10`；正式返回 `scores` 为最终混分主分；diagnostics 必须保留 `score_lgbm_raw / score_lgbm_percentile / score_style_fit / score_final / style_fit_formal_blend_*`。
    - 人话：LGBM 仍负责判断“哪只票更可能赚钱”，监督式 `style_fit` 只轻微调整“这只票更适合哪个 trader 去赚”。
    - 当前正式验收（2026-04-19，北京时间）：
      - 已走正式 `scheduler` 入口完成一次官方 smoke，结果写入 `runtime_data/tmp/style_fit_formal_smoke_last.json`；有效交易日自动解析到 `2026-04-17`，4 个 trader 全部成功，且 `style_fit_formal_blend_applied_count` 与各自 candidate 数量对齐。
      - 已完成同日、同候选快照、同正式选股链的前后对照，结果写入 `runtime_data/tmp/style_fit_formal_vs_baseline_compare_last.json`；本次只把 `style_fit_formal_blend_weight` 临时设为 `0.0` 重放纯 LGBM 基线，其余条件不变。
      - 当前对照结论：4 个 trader 的 top20 `style_fit` 均值都上升，`stable=+0.188144`、`trend=+0.088289`、`opportunistic=+0.040996`、`explorer=+0.034763`。人话：这次接入不是“只有解释好看”，而是真把股票更往各自 trader 风格上拉了一步。
      - 当前风险提醒：整体 top20 两两平均重合度从 `10.8333%` 小幅升到 `11.6667%`，主要来自 `stable__explorer` 这对从 `15%` 升到 `25%`；`opportunistic__explorer` 仍维持 `25%` 未改善。人话：这次更像是 `stable` 变强了，但 `explorer` 自己独特会赚的题材边界还不够清。
      - 当前根因拆解（基于同窗口正式快照）：
        - `000725.SZ`、`601390.SH` 是被 `stable` 这侧新增拉进 top20 的关键票，而 `explorer` 这侧本来就已在 top20；
        - `601669.SH` 在 `stable` 里也被明显前推，但在 `explorer` 里本来就靠前；
        - `002916.SZ`、`301308.SZ` 更像两边本来都不低、`style_fit` 只做轻微微调。
      - 当前业务判断：暂不回退正式接入；后续优先修 `explorer` 的监督式标签、样本与特征边界，让它更会识别“修复型 / 错杀修复型”票，而不是让 `stable` 把共享强票继续吸走。
  - `[已完成]` 退役 `style_fit` 专用 compare 总分入口
    - 当前状态（2026-04-18，北京时间）：专用 compare 服务、对应 CLI、对应测试、对应文档描述已删除；原因不是 compare 代码跑不动，而是它会形成第二套 selector 评分口径，长期很容易脑裂。
    - 当前纪律：以后评估 `style_fit`，不再保留专用 compare 总分；统一改为“先看来源是否 supervised，再看风格是否分对人，再看正式 `selector_money_first_v2` 有没有把真钱层带坏”。
  - `[已完成]` `style_fit` 正式评估口径固化
    - 来源前置：`runtime_data/stock_selector_registry__global.json.current.metadata.style_fit_source_mode` 与 `runtime_data/tmp/style_fit_shadow_report_last.json.style_fit_source_mode` 必须同时为 `supervised`；任一缺失、非监督式或冲突，只允许记为研究线索，禁止正式晋级。
    - 风格主证据：看 `runtime_data/tmp/style_fit_shadow_report_last.json.per_trader[*].style_fit_bucket` 与 `top_candidates[*].style_fit_bucket`；候选项必须写明 `style_fit_score_source=supervised_shadow_model`，否则只能算监督式证据缺失，不得当正式证据。人话：先判断股票有没有分给更适合赚钱的 trader，并确认这次看的真是监督式模型分数。
    - 训练语义修订（2026-04-18，北京时间）：后续新训练的监督式 `style_fit shadow` 标签升级为 `style_fit_shadow_label_trader_aligned_v1`，不再把 4 个 trader 都按普通 `open_open_return_v1` 教；`opportunistic` 对齐受控进攻，`explorer` 对齐结构修复。
    - 当前状态（2026-04-18，北京时间，已完成最小闭环）：
      - 官方 `style_fit_shadow_report_last.json` 已优先消费监督式 shadow 模型推理结果；最新候选项可读 `style_fit_score_source=supervised_shadow_model`。
      - 最新正式 shadow artifact 已切到 `style_fit_shadow_label_trader_aligned_v1`，并带 `opportunistic / explorer` 的个性化特征列与 `explorer` 的 daily sample cap 降噪信息。
      - 当前结构已经明确为“4 个 trader = 4 个监督式 shadow 模型”，而不是单一共享 style_fit 模型；其中 `stable / trend` 暂时共享基础特征主干，`opportunistic / explorer` 已补个性化特征列。
      - 下一步最省心修法：不新开比较服务、不新开第二套评分口径，只把监督式 `style_fit` 的分数解释从“全局固定 sigmoid”收口为“按 trader 自己训练分布标定”；目标是先避免把本来适合某 trader 的票因为全局绝对尺子而错判成 `mismatch`。
      - 当前最新人工刷新结果（2026-04-18 晚间，北京时间）：在同一正式 selector 版本上重训并刷新了带 trader 分布标定的新 shadow artifact 后，`trend` 已提升到 trader_bucket=`neutral`，`opportunistic` 提升到 trader_bucket=`fit`，`explorer` 仍为 `mismatch` 但 top1 原始分位已接近 `neutral` 边界，`stable` 仍偏弱。人话：以前确实有“尺子不对”的误伤，但 `stable / explorer` 还不能只靠换尺子解决，后面仍要继续补训练语义或特征。
      - 当前追加一轮最小修复决定（2026-04-18 晚间，北京时间）：本轮只继续修 `explorer`，不同时改 `stable`。原因是 `explorer` 当前最像“定义已对、但输入还不够会识别修复票”；最小增量优先补“短线止跌回稳”的解释特征，例如短期反弹、脱离局部低点、量能修复，再看 shadow 是否改善。人话：先让修复探索型真正看懂“开始修复”的票，这样更像在补赚钱能力，而不是继续把 4 个 trader 一起搅乱。
      - 该轮最小修复结果（2026-04-18 夜间，北京时间）：已补 `explorer` 的 3 条短线修复特征（`return_5d / rebound_from_10d_low / volume_recovery_ratio_5d`），并在 `scheduler_iofast` 内完成正式 shadow 重训与读板刷新。结果是：`explorer` 的 trader 均值从约 `0.246` 升到约 `0.309`，top 候选首次出现 `fit`，说明“修复启动”特征有一定帮助；但整体 bucket 仍是 `mismatch`，且 validation_corr 未转正，因此本轮记为“有局部改善、但不足以继续连跑多轮”的阶段性结果。
      - 当前追加二轮最小修复结果（2026-04-19 下午，北京时间）：已在同一条监督式 `style_fit shadow` 训练链上继续补 `explorer` 的“修复区间 + 止跌回稳”非线性特征，不另开新训练框架。新增特征为 `return_10d / repair_zone_score_20d / repair_overheat_excess_20d / repair_falling_knife_excess_20d / volatility_contraction_ratio_5d_20d`，对应候选 artifact 为 `runtime_data/style_fit_shadow_supervised/2026-04-13_style_fit_shadow_manifest__style_fit_explorer_repair_zone_20260419_1408.json`。
      - 当前训练层证据（2026-04-19 下午，北京时间）：在完整 `365d` 样本窗口下，`explorer` 的候选版监督模型 `validation_corr` 已从旧 `45d` artifact 的约 `-0.0536` 提升到约 `+0.0934`，且样本行数从约 `659` 提升到约 `6553`。人话：这次不是只把分数调漂亮，而是模型在更大样本上终于更像学到了“什么叫修复型机会”。
      - 当前同窗口静态重排证据（2026-04-19 下午，北京时间）：在 `2026-04-17` 同一批正式 candidate snapshot 上，只替换 `explorer` 的新旧 `style_fit` 候选模型，`explorer` top20 出现 `3/20` 个换票，`002916.SZ / 600028.SH` 明显前推，说明新特征已经能改变正式 top20 的排序细节；但与 `stable` 的重合仍是 `5` 只，没有下降。人话：新模型开始会挑不同的修复票了，但还没强到把 `stable` 和 `explorer` 真正分开。
      - 当前结论（2026-04-19 下午，北京时间，已按用户口径 adopt）：共享强票不再作为这轮 `explorer` 修法的硬阻断；当前 adopt 依据改为“训练层证据是否继续明显改善、正式候选 top20 是否确实发生有意义重排、且不引入第二套评分系统”。按这条口径，这轮代码修法保留、候选 artifact 保留，并允许进入正式 registry 作为当前 `style_fit shadow` 版本。人话：这次我们接受“有些强票本来就可以同时适合多个 trader”，重点不再是硬追求完全不重合，而是先让修复探索型更会学自己的赚钱题。
      - 当前追加根因审计结论（2026-04-19 下午，北京时间）：已补 `runtime_data/tmp/style_fit_stable_explorer_shared_strong_audit_last.json`。审计结论是：`explorer` 新模型并非“完全没动”，但共享的 `000725.SZ / 002916.SZ / 301308.SZ / 601390.SH / 601669.SH` 这 5 只强票仍全部保留；其中 `002916.SZ` 更像“短线过热强票”，`601390.SH / 601669.SH` 更像“平滑稳健大票”，都不是理想的 `explorer_repair_v1` 专属样本。人话：当前根因已经从“特征太弱”进一步收口到“训练时还没有让 explorer 更重视真正修复型样本、也没有足够压低和 stable 重叠的题”。
      - 当前补做的最小候选修法（2026-04-19 下午，北京时间，已 adopt）：我又试了一轮“只在现有监督式训练链里给 `explorer` 样本加修复型权重”的候选实验，输出为 `runtime_data/tmp/style_fit_explorer_repair_weighted_candidate_last.json`。结果是：训练层 `validation_corr` 进一步升到约 `+0.1245`，较上一轮候选约 `+0.0934` 继续提升，且 `explorer` top20 继续发生 `3/20` 的正式候选重排。人话：这轮不是只把分数做漂亮，而是在现有正式排序链里继续把 explorer 往“修复型”方向推了一步，因此值得进入主链。
      - 当前纪律（2026-04-19 下午，北京时间）：这轮“explorer 样本权重版”正式保留在生产代码实现里，并写入监督式 `style_fit shadow` 契约；后续继续加强时，仍必须沿现有训练链小步改，不得为 explorer 新开第二套 selector 或第二套风格 compare。人话：这次修法正式收下，但以后还得继续按一条主线做，不准越修越分叉。
      - 当前正式绑定结果（2026-04-19 下午，北京时间）：为了避免只绑定 explorer-only artifact 造成其他 3 个 trader 静默降级，正式 registry 已切到 4-trader 混合 artifact `runtime_data/style_fit_shadow_supervised/2026-04-13_style_fit_shadow_manifest__style_fit_explorer_repair_weighted_formal_20260419.json`：`stable / trend / opportunistic` 继续沿用上一版正式 shadow，`explorer` 切到本轮加权版新模型。人话：正式系统已经吃到 explorer 的新修法，但不会顺手把另外 3 个 trader 弄坏。
      - 当前阶段结论（2026-04-18 夜间，北京时间）：`style_fit` 线先阶段性收口，暂不继续连做更多实验；后续若再重启，优先回到“explorer / stable` 的训练语义与样本质量专项复核”，而不是继续小修小补堆更多特征。人话：这条线已经证明有方向感，但还没到值得继续熬更多轮的时候，先收住更省心。
      - 上一轮未做 trader 分布标定时的人工刷新结果：`opportunistic` 已从“全量 mismatch”改善到 trader_bucket=`neutral`、top1=`fit`；`explorer` 仍是 `mismatch`；`stable / trend` 在那一版 trader-aligned shadow 下也未形成正证据，因此才继续推进本轮“按 trader 训练分布标定”的修法。
    - 真钱辅助读板：统一复用正式 `stock_selection_quality_last.json.acceptance_summary` 的 `selector_money_first_v2`，重点看 `final_score_layer.by_trader[*].weighted_total_score` 与 `weighted_money_layer.by_trader[*].weighted_top10_avg_return`，禁止为 `style_fit` 再造第二套总分。
    - 当前结论（2026-04-18，北京时间）：已在正式 runtime 完成一次官方读板刷新；`runtime_data/stock_selector_registry__global.json.current.metadata.style_fit_source_mode`、`runtime_data/tmp/style_fit_shadow_report_last.json.style_fit_source_mode` 与当前正式 selector manifest 已统一切到 `supervised`，正式读板和训练出来的监督式版本已绑定一致。
    - 当前边界收口（2026-04-19，北京时间）：`formal_use_allowed=false` 继续只作为历史影子读板字段保留，不再代表“禁止进入正式排序”；当前正式排序是否可用，统一以 `supervised_source_guard + formal_blend_contract` 为准。人话：现在已经不是“只能看不能用”，而是“只要来源真是监督学习版，就允许小权重进正式排序”；这个旧字段以后只拿来兼容历史读板，不再单独决定业务结论。
    - 当前补充收口（2026-04-19，北京时间）：`promotion_evidence_last.json::stock_selection_adopt_priority` 已同步切到 `selector_money_first_v2` 正式口径；以后正式晋级读板先按 trader 风格权重看 `5d/10d/20d/60d` 真钱层，再把 `profitability_gate` 当整体股票池健康提示，不再保留“先看 `20d/60d` 再看别的”的旧读法。
  - `[已完成]` 把 `style_fit / held_action_score` 继续同步到 `cloud_review / review_memory / profit_path_diagnostics` 的解释层
    - 当前状态（2026-04-18，北京时间）：`held_action_score` 已补 SSOT 契约，并已在 `scheduler_trader_plan_export` 计划落盘后接入 best-effort 自动刷新；固定输出仍为 `runtime_data/tmp/held_action_score_report_last.json`，只允许复用 `held_reasoning_snapshot / seat_state_action_summary / signals[*]` 做影子解释；`review_case_pack` 已能把 held 压力提炼成统一问题码并让 `review_memory` 吸收，`profit_path_diagnostics` 已补 `results.held_action_shadow_watch` 只读观察位；相关 Docker 回归已通过。
    - 当前真环境核对（2026-04-18 夜间，北京时间）：手动 smoke 已能写出 `runtime_data/tmp/held_action_score_report_last.json`；当前状态为 `missing_held_action_score_inputs`，含义是“报告入口可用，但最近正式计划缺少可评分的 held 结构化证据”。这不是代码失败；下一次 `trader_plan_export` 产出带 held 结构化证据的计划后，会 best-effort 自动刷新为可消费摘要。
  - Stage B 当前收口清单（2026-04-20，北京时间）
    - 我们想做什么（目标）
      - 把 Stage B 当前哪些已经接稳、哪些仍只做影子、哪些明确禁止前推，写成一眼能执行的清单。
    - 为什么要做（贴近炒股赚钱）
      - 如果把 `style_fit` 和 `held_action_score` 的状态写混，后续最容易把“解释层”误推进成“正式持仓裁决层”，导致真钱交易被静默改坏。
    - 做完如何判断有没有用（验收）
      - 后续任何人只要看这一小节，就能先知道：Stage B 是否已经全部做完、现在能不能继续推 Stage C 正式删字段、以及 `held_action_score` 到底能不能动真钱行为。
    - `已接稳`
      - `style_fit`：监督式来源门禁 + 小权重正式排序主分 + diagnostics 留痕，当前已经属于“项目正式直用”。
      - `style_fit` 当前正式职责只到“辅助判断这只票更适合哪个 trader 去赚”，不替代 LGBM 收益排序，不回退旧启发式规则。
    - `影子中`
      - `held_action_score`：最小契约、固定落盘、计划落盘后 best-effort 自动刷新、解释层同步都已完成，但当前仍只做 shadow。
      - `held_action_score` 当前代码状态（2026-04-20，北京时间）：4 个 trader 已统一进入最小监督学习 shadow 外壳；其中 `trend / explorer` 已落地最小监督学习训练 + 读板，`stable / opportunistic` 当前会在同一份 artifact / report 中显式写 `insufficient_samples` 与 `fallback_reason`，而不是长期停留在第二套独立实现。
      - 当前运行态状态（2026-04-20，北京时间）：已完成 4-trader 真实 runtime bootstrap，最新 `held_action_shadow_version_id=supervised_shadow::held_shadow_bootstrap_20260420_4traders`；`runtime_data/tmp/held_action_shadow_training_last.json` 已写出 `stable=insufficient_samples / trend=trained / opportunistic=insufficient_samples / explorer=trained` 与对应 `fallback_reason`。
      - 当前读板状态（2026-04-20，北京时间）：最新 official plan 仍缺 held 结构化动作，所以 `runtime_data/tmp/held_action_score_report_last.json` 仍可能显示 `missing_held_action_score_inputs`；这不代表模型加载失败，报告里已能读到 `held_action_source_mode=supervised_shadow`、`held_action_shadow_model_load_status=ok`。
      - 当前 `formal_candidate` 最小证据（2026-04-20，北京时间）：已用归档 official 样本 `runtime_data/reset_archives/trading_reset_20260419_091327/reports__trader_plans/2026-03-06` 生成隔离读板 `runtime_data/test/held_fc_probe_official_archive_2026-03-06_final/tmp/held_action_score_report_last.json`；结果为 `explorer / 300164.SZ / formal_plan_action_hint=exit / model_action_hint=exit / same_direction_with_formal_plan=true / formal_candidate_allowed=true / score_source=supervised_shadow_model / formal_use_allowed=false`。人话：监督式 held 已能在“和正式计划同方向”时给出候选增强证据，但仍不直接改下单。
      - 当前 replay 补样本核对（2026-04-20，北京时间）：已用 `rebuild_all_with_current_incumbents + prepare_only` 在隔离目录 `runtime_data/production_aligned_replay_generated_plans/f956918c2c48c71c` 生成 `2026-03-16` 计划；计划覆盖完整但 signals/held 均为 0，根因是 `runtime_data/accounting/account_snapshot_history` 当前只保留 `2026-04-13` 到 `2026-04-17` 且 holdings=0，缺少 2026-03 历史持仓快照。后续若要让 replay 稳定补 held 样本，必须先补历史账户快照或明确只用 reset archive / official 历史作样本来源。
      - `held_action_score` 当前业务职责只到“解释这只已持仓更像继续拿、减一点、退出还是允许加一点”，不是正式卖买指令。
    - `禁止前推`
      - 不得把 `held_action_score` 接入正式持仓裁决。
      - 不得把 `held_action_score`、最终 `style_fit` 混分结果、最终 Team Gate 权重或最终持仓裁决回灌成 RL 训练 label。
      - 不得把“Stage B 部分完成”误写成“已正式接管 RL 职责”。
      - 不得因为 `style_fit` 已正式化，就跳过 Stage C 的系统级审批卡直接删 RL 输入字段。
    - 当前阶段结论
      - Stage B 不是“没做”，而是“部分正式直用 + 部分影子收口”。
      - 当前最省心的推进顺序仍是：继续增强 `held_action_score` 影子证据与解释消费稳定性，再等待 Stage C 的系统级正式证据门槛满足后，才讨论 RL 输入正式删减。
  - `held_action_score` 监督学习升级预案（2026-04-20，北京时间）
    - 我们想做什么（目标）
      - 把当前规则型 `held_action_score shadow`，未来升级成“共享基础 held 特征 + per-trader 个性化判断”的监督学习 shadow。
    - 为什么要做（贴近炒股赚钱）
      - 当前规则型实现更像“把老仓动作原因整理清楚”，适合解释，不适合直接替代 RL 的老仓微调判断；若未来要真正帮 RL 减负，最好让系统从历史老仓结果里学“什么样的持仓更该继续拿、减一点或退出”。
    - 做完如何判断有没有用（验收）
      - 先看 shadow 样本是否够、标签是否稳定、4 个 trader 是否读出不同 held 风格；再看它有没有把正式 `offline_eval / promotion_evidence / profit_path_diagnostics` 带坏。
    - 当前证据（2026-04-20，北京时间）
      - 归档历史影子汇总：`runtime_data/tmp/held_action_score_archive_summary_last.json`
      - 当前读数：
        - `dates_scanned=297`
        - `dates_with_available_trader=176`
        - `dates_with_held_actions=87`
        - `total_held_action_count=200`
        - `trend=109`、`explorer=68`、`opportunistic=14`、`stable=9`
      - 人话：
        - `trend / explorer` 已经有一批可用旧 held 样本，可先训练出第一版监督式影子模型；
        - `stable / opportunistic` 当前仍偏稀疏，但现在不是被排除在框架外，而是统一纳入同一训练外壳后标记为 `insufficient_samples`，后续继续靠 replay / official / reset archive 补厚。
      - 归档标签可学性盘点：`runtime_data/tmp/held_action_label_learnability_last.json`
      - 当前读数：
        - `3d=191`、`5d=191`、`10d=187`、`20d=183`
        - `stable=9`，动作分布 `reduce=8 / exit=1`，当前 `learnability_readiness=not_ready`
        - `trend=109`，动作分布 `keep=100 / reduce=3 / exit=6`，当前 `learnability_readiness=need_more_samples`
        - `opportunistic=14`，动作分布 `keep=10 / reduce=1 / exit=3`，当前 `learnability_readiness=need_more_samples`
        - `explorer=68`，动作分布 `keep=16 / reduce=14 / exit=38`，当前 `learnability_readiness=ready_for_supervised_shadow`
      - 人话：
        - `explorer` 现在最适合先做第一版监督学习 shadow；
        - `trend` 虽然样本量够大，但动作极度偏向 `keep`，直接硬做三分类会学偏；
        - `stable / opportunistic` 还要靠正式语义回放或后续 official 样本继续补厚，但补样本后仍回到同一份监督式 artifact / manifest，不新开第二套持仓评分体系。
    - 技术判断
      - 当前规则型实现可以继续保留为 `rule_shadow_baseline`：
        - 它适合解释、回放、读板和 AI 归因；
        - 不适合直接升正式持仓裁决。
      - 未来监督学习升级建议保持“输入输出契约基本不变、内部实现升级”：
        - 输入仍优先复用 `held_reasoning_snapshot / seat_state_action_summary / role_identity / stock_selection_quality_ref / style_fit_score`；
        - 输出仍保留 `score_0_1 / action_hint / reason_codes / source_refs / formal_use_allowed` 这套主契约；
        - 允许新增最小来源字段：`score_source=rule_shadow|supervised_shadow`、`label_horizons`；
        - 不建议为了监督学习升级，新开第二套 held 裁决协议。
    - 当前是否已算“完善可用”
        - 结论：`最小实现已可用，但完整生产化仍未完成`
        - 当前 `还没有` 完成的是“全 4 trader 都进入 trained + 正式消费者审批完成”；现在完成的是统一外壳与影子证据，不是正式持仓裁决替代。
        - 已完成的部分：
          - 最小 shadow 契约、落盘路径、history 保留、计划导出后 best-effort 自动刷新、解释层消费边界已经明确；
          - 归档历史样本盘点与标签可学性盘点已经有第一批事实证据。
          - 4 个 trader 的统一监督学习外壳、artifact/summary readiness 留痕、报告服务读模与规则回退、相关 Docker 单测已全部打通；当前真实可训练成熟度仍以 `trend / explorer` 更高。
          - `formal_candidate + same_direction_only` 最小链路已用归档 official 样本跑通，且仍保持 `formal_use_allowed=false`，不会改变正式交易。
        - 仍缺的生产化细节：
          - 固定训练触发频率（多久重训一次，何时跳过不训）
          - 固定训练样本范围（只吃 official，还是 `official + replay + reset_archives`）
          - 固定版本留痕（`label_version / version_id / artifact_path / trained_at / sample_window`）
          - 固定保留策略（至少保留最近几版成功模型）
          - 固定失败回退策略（本轮失败时继续保留上一版）
          - 固定消费者绑定（哪些读板/UI/报告可以读，哪些正式裁决绝不能读）
          - replay 若要作为 held 补样本来源，还缺更完整的历史账户快照；当前不能假设 replay 一定能产出 held 动作。
        - 人话：
          - 现在它已经不是纸面方案，而是最小可运行版本；但离“自动周更、全 trader 覆盖、正式迁移审批完备”的完整生产能力还有一段距离。
    - 实施时机（推荐）
      - 现在先做：方案固化 + 归档历史影子补证据 + 标签设计，不立刻切生产实现。
      - 下一阶段再做：基于“归档历史 + 当前 official 样本”为主补齐样本；正式语义 replay 只有在历史账户快照足够时再作为补样本来源。
      - 暂不建议现在直接改成监督学习正式生产：
        - 原因 1：当前最新正式窗口空仓，实时 held 样本不足；
        - 原因 2：`stable / opportunistic` 样本仍稀疏，短期只能先以 `insufficient_samples` 身份留在统一框架里；
        - 原因 3：Stage C / D 还没到正式删 RL 输入或正式收口的时候。
      - 人话：
        - 这条线应该现在先写方案、补样本、做 shadow；等证据厚了，再让它真正帮 RL 减负。
    - 最省心技术路线
      - 第 1 步：保留当前 `rule_shadow_baseline`，继续作为解释层基线。
      - 第 2 步：新增 `supervised_shadow`，但只做 shadow，不动正式持仓裁决。
      - 第 3 步：模型结构走“共享基础 held 特征 + per-trader 个性化判断”：
        - 共享基础特征：
          - `current_position_ratio / held_days / unrealized_return / drawdown_from_recent_high / turnover_cost_hint`
          - `held_reasoning_snapshot.style_metrics`
          - `style_fit_score`
          - `stock_selection_quality_ref`
        - per-trader 个性化判断：
          - `stable / trend` 更看延续性与回撤约束；
          - `opportunistic / explorer` 更看短线衰竭、修复失败与回撤放大。
      - 第 4 步：当 shadow 证据稳定后，再决定是否进入 `formal_candidate`；在此之前不进正式持仓裁决。
    - 生产化治理设计（当前推荐）
      - 训练频率
        - 第一阶段只做 `weekly shadow retrain`（人话：每周重训一次就够，不需要每天都训）；
        - 推荐挂到周度训练/诊断维护链之后执行，而不是挂到每天计划导出后立即重训；
        - 若本周 `held_action_label_learnability_last.json` 显示有效新增样本不足，允许跳过本周重训，只刷新可学性读板。
      - 训练样本范围
        - 推荐固定用三层来源：
          - `reports/trader_plans` 当前 official 历史；
          - 正式语义一致且带历史账户持仓快照的 replay / alignment 历史；
          - `runtime_data/reset_archives/trading_reset_*/reports__trader_plans`
        - 推荐默认滚动窗口先取最近 `18` 个月；若某 trader 样本不足，再允许扩到 `24` 个月，但必须在 manifest 留痕 `sample_window_months` 与 `sample_sources`。
      - 训练对象与阶段策略
        - 4 个 trader 统一走同一训练入口与同一报告协议；
        - 当前优先训练成功的 trader：
          - `explorer`：优先做 `keep / reduce / exit` 监督式 shadow；
          - `trend`：先做 `keep_vs_nonkeep` 或 `hold_quality_score`，避免被 `keep=100` 的类别失衡带歪；
        - `stable / opportunistic` 当前保留在同一框架内的 `insufficient_samples + rule_shadow_baseline`，等待 replay / official 补样本后再进入训练成功态。
      - 版本与产物留痕
        - 未来监督式 held artifact 必须显式写：
          - `held_action_source_mode=supervised_shadow`
          - `held_action_shadow_version_id`
          - `held_action_shadow_label_version`
          - `held_action_shadow_artifact_path`
          - `held_action_shadow_trained_at`
          - `sample_window_months`
          - `sample_sources`
          - `sample_count_by_trader`
          - `label_horizons`
        - 4 个 trader 必须允许“共享基础 held 特征 + per-trader 个性化模型/头部”，并在 artifact 写明 `feature_cols_by_trader`。
      - 保留与回退策略
        - 至少保留 `latest + 最近 3 次成功版本`；
        - 若某次监督式 held 重训失败，只允许写 `stale_previous_version_kept` 并继续保留上一版成功模型，禁止清空 `latest` 指针。
      - 消费者边界
        - 可消费：
          - `held_action_score_report(supervised_bound)`、review case pack、context hub、AI 解释层；
        - 不可消费：
          - 正式持仓裁决、最终下单、Team Gate 正式权重、RL 训练 label。
      - `formal_candidate` 历史证据固定入口（2026-04-20，北京时间）
        - 我们想做什么（目标）：新增只读汇总 `runtime_data/tmp/held_action_formal_candidate_evidence_last.json`，扫描 official/reset archive/replay 历史 held 样本，统计 `same_direction_with_formal_plan` 与 `formal_candidate_allowed`。
        - 为什么要做（贴近炒股赚钱）：单日样本容易偶然；汇总历史证据后，才能更稳地判断监督式 held 是否真能接住“同方向持仓动作解释/候选增强”职责，避免过早让它影响真钱交易。
        - 做完如何判断有没有用（验收）：报告必须写出扫描天数、held 动作数、监督式动作数、同向数、候选允许数、按 trader 分布和样例；同时必须保持 `formal_use_allowed=false`。
        - 生产边界：内部只能逐日复用 `generate_held_action_score_report(..., evidence_mode=formal_candidate, write=False)`，不得新建第二套评分算法；不得触发下单、不得进入正式持仓裁决、不得作为 RL 训练 label。
        - 自动积累入口：正式 `trader_plan_export` 成功写出计划文件后，会 best-effort 刷新一次 `held_action_formal_candidate_evidence_last.json`；默认只扫 official/root + reset archive 近端窗口，失败只写 task metadata，不阻断主链。
        - 复盘防遗忘入口：`held_action_formal_candidate_evidence_last.json` 必须进入 `formal_evidence_summary` 和 `review_case_pack` 附件引用；后续 AI / 新窗口复盘时会先看到样本数、扫描窗口、按 trader 分布和同向候选样例。人话：它不接交易主链，但接进复盘主入口，避免“没正式上线所以没人再看”。
        - 当前真实汇总（2026-04-20，北京时间）：完整手动扫描曾覆盖 `104` 个交易日，发现 held 动作 `19` 条、监督式动作 `10` 条、同向候选 `1` 条；自动近端 latest 当前按 `max_dates_per_root=30` 覆盖 `54` 个交易日，发现 held 动作 `3` 条、监督式动作 `3` 条、同向候选 `1` 条，`formal_candidate_allowed_rate=0.333333`。本结论只能证明 formal_candidate 只读链路已通，不能证明 held 模型已经可以接正式持仓裁决；后续看趋势时必须同时看扫描窗口，不能只比较 headline 数字。
      - `held_action_score` 进入生产持仓链路的阶梯（2026-04-20，北京时间）
        - 我们想做什么（目标）：把 held 从“只读解释”到“可影响正式持仓”的路线写清楚，避免文档永远停在 shadow 不能收口。
        - 为什么要做（贴近炒股赚钱）：held 处理的是“已经买进来的票该拿、减、卖还是候选加一点”，这会直接影响亏损扩散和利润回吐；如果证据不足就直接接生产，可能让真钱账户频繁卖飞或死扛亏损。
        - 做完如何判断有没有用（验收）：任何人看本节能知道当前是哪一档、下一档需要什么证据、哪些行为仍然禁止。
        - `H0 shadow`：当前状态；只读解释，`formal_use_allowed=false`，不改交易。
        - `H1 formal_candidate`：当前正在补强；只统计“监督式 held 与正式计划是否同方向”，不改交易。
        - `H2 same_direction_assist`：下一档可申请的最小生产接入；只允许在正式主链已经给出同方向 held 动作时做有界辅助，冲突时只写诊断不覆盖主链。
        - `H3 independent_override`：独立覆盖正式 held 动作；当前禁止，不属于本阶段收口目标，未来若要做必须另立重大行为变更方案。
        - `H2` 最低门槛：
          - 4 个 trader 都在统一监督式框架内留痕；可以按 trader 单独开正式开关，但未成熟 trader 必须写 `formal_disabled_with_reason`，不能拆第二套实现。
          - 被申请接入的 trader 不能是 `insufficient_samples`。
          - 样本来源必须可追踪：official、reset archive、或带隔离账户快照的 replay；每次 evidence 必须带 `trace_id / source_lane / effective_plan_root`。
          - 连续版本读板必须给出：`same_direction_rate / conflict_rate / formal_candidate_allowed_rate / by_trader`。
          - 系统级复核不能反对：`offline_eval / promotion_evidence / profit_path_diagnostics` 不得新增明显收益、回撤、换手、费用损害。
          - UI / AI 读板必须显示 `shadow | formal_candidate | same_direction_assist` 档位。
        - 当前结论：
          - `held_action_score` 的文档收口不是“必须现在接正式裁决”，而是必须把接生产的阶梯和门槛写死。
          - 当前仍停在 `H1 formal_candidate`，下一步应先补 replay held 样本，而不是直接开 `H2`。
          - 上面这句在 2026-04-20 的进一步收口是：replay 补样本链路本身已经打通，但真正短板不是回放代码，而是 `default/team` 计划在研究窗口里长期空仓，导致 replay 补不出 held 样本；因此后续不能盲目继续扩窗，而要先确认 held 研究样本是否允许从 `per-trader` 计划或其他已归档 official/reset 来源补充。
      - replay 补 held 样本的正确路线（2026-04-20，北京时间）
        - 我们想做什么（目标）：用已有回放能力生成“研究用历史持仓上下文”，补厚 held 样本，而不是只等真实时间慢慢积累。
        - 为什么要做（贴近炒股赚钱）：held 模型学的是老仓动作；如果历史样本太少，模型无法学会“哪些票该继续拿、哪些票该及时减/卖”，也就不能安全替 RL 分担持仓管理职责。
        - 做完如何判断有没有用（验收）：新产物必须能显著增加 `held_action_count / supervised_action_count / by_trader`，并且所有 replay 样本都带 `source_lane=replay` 和独立 trace，不污染正式账本。
        - 现有能力核对：
          - `production_aligned_replay(rebuild_all_with_current_incumbents)` 已能按当前正式主链重建历史计划，并写入独立 `effective_plan_root`。
          - 但它当前只会从 `runtime_data/accounting/account_snapshot_history` 读取已有历史账户快照；没有快照时，当天计划看不到历史持仓，自然很难生成 held 样本。
          - `generate_paper_trading_last_report(...)` 已能从某个 plan root 做纸面成交回放，输出 `portfolio_history / trade_history`。
          - 但非 official plan root 目前只允许 evidence-only，不会写官方 `account_events.jsonl`；这是正确护栏，不能绕开。
        - 推荐方案（最省心）
          - 新增“隔离 replay 持仓快照生成”外壳，不新建交易算法：
            - 第 1 步：用 `production_aligned_replay --replay-mode rebuild_all_with_current_incumbents` 生成隔离 `effective_plan_root`。
            - 第 2 步：对该 `effective_plan_root` 跑 `paper_trading` 回放，但输出到隔离目录，拿到 `portfolio_history / trade_history`。
            - 第 3 步：把 `portfolio_history` 转成隔离 `account_snapshot_history`，路径形如 `runtime_data/held_action_replay_sandboxes/<trace_id>/account_snapshot_history/`。
            - 第 4 步：扩展 `production_aligned_replay` 支持 `account_snapshot_root` 参数，第二轮重建计划时从隔离账户快照读取持仓。
            - 第 5 步：用第二轮 `effective_plan_root` 生成 `held_action_formal_candidate_evidence`，标记 `source_lane=replay`，只做研究候选。
          - 当前最小实现（2026-04-20，北京时间）：
            - 服务：`zservices/trading/held_action_replay_sandbox_service.py`
            - CLI：`tools/diagnostics/build_held_action_replay_sandbox.py`
            - 产物：`runtime_data/held_action_replay_sandboxes/<trace_id>/held_action_replay_sandbox_last.json`
            - 当前口径：第一轮 replay 只生成隔离计划；`paper_trading` 仅对该隔离 plan root 做 evidence-only 回放；账户快照写入隔离 `account_snapshot_history`；第二轮 replay 读取 `account_snapshot_root`；最终 evidence 只写沙盒目录，不覆盖正式 latest。
            - 当前读板增强：`held_action_replay_sandbox_last.json` 的 `paper_trading` 节点会固定输出 `headline / root_cause_tags / hints / signals_days_with_any_signal / portfolio_nonzero_position_days`，用于快速区分“链路 bug”与“窗口内根本没形成持仓”。
          - 当前实测结果（2026-04-20，北京时间）：
            - `smoke_20260420_b`（`2026-04-14 → 2026-04-17`，4 个交易日）：
              - sandbox 链路跑通，`round2` 已正确读取隔离 `account_snapshot_root`，不是“第二轮 replay 没吃到隔离持仓”。
              - 但 `paper_trading` 读板显示：前 `3` 天 `default/team` 计划 `no_signals`，仅最后 `1` 天出单；窗口内 `trade_count=0`、`portfolio_nonzero_position_days=0`，所以 held evidence 为空。
            - `smoke_20260420_c`（`2026-03-20 → 2026-04-17`，20 个交易日，`scheduler_iofast` 实跑约 `24` 分钟）：
              - 链路同样跑通，paper/evidence 均成功写出。
              - 但 `paper_trading.headline` 明确显示：`信号日 1/20，成交 0 笔，持仓非空日 0 天`；`root_cause_tags` 包含 `trade_history_empty / portfolio_never_held / signals_concentrated_or_sparse / last_day_signals_not_filled_within_window / cash_almost_unused`。
              - 业务结论：当前 replay 补样本的真正瓶颈不是代码，而是 `default/team` 计划本身在该研究窗口几乎始终空仓；继续只对 `default` 计划扩窗，不能稳定补出 held 样本。
            - 当前阶段建议：
              - 先保留这条隔离 replay sandox 作为“链路已通”的固定入口。
              - 后续若要继续补 held 样本，应优先评估：是否允许从 `per-trader` 计划、reset archive 或 official 归档中补“已有持仓”研究样本，而不是先继续拉长 `default/team` paper 窗口。
          - 代价：两轮回放会比单轮慢，但复用现有计划生成、纸面成交、offline_eval 口径，脑裂风险最低。
        - 备选方案（更强但更复杂）
          - 做“逐日顺序 replay 引擎”：每天先读前一日隔离账户快照，生成当天计划，再按 T+1 执行更新隔离账户，进入下一天。
          - 优点：最贴近真实交易因果链。
          - 缺点：复杂度高，容易变成第二套 production_aligned_replay；不建议作为第一步。
        - 关键禁止：
          - 禁止把 replay 生成的持仓快照写入 `runtime_data/accounting/*` 正式账户目录。
          - 禁止把 replay plans 覆盖 `reports/trader_plans/*`。
          - 禁止把 replay held evidence 和 official held evidence 混成一个正式结论；必须分 `source_lane` 看。
      - 做完如何判断有没有用（验收）
        - 第一关：`held_action_label_learnability_last.json` 连续给出可训练结论；
        - 第二关：shadow 报告能稳定区分 trader 风格，并保留来源/version/label 留痕；
        - 第三关：系统级证据不冲突后，再申请 `formal_candidate`，而不是直接升正式。
    - 最小标签设计（当前推荐）
      - 不建议直接照抄 selector 的 `5/10/20/60` 主标签：
        - 选股是在决定“买哪只票”；
        - held 动作是在决定“已有仓位现在该怎么处理”；
        - 两者业务时间尺度不完全一样。
      - 当前推荐 held 监督学习标签走“短中结合，但以短中期为主”：
        - 共享基础窗口：`3d / 5d / 10d`
        - 辅助风险窗口：`20d`
        - `60d` 当前只建议做后验业务观察，不建议进 held 主训练标签。
      - 具体建议：
        - 主收益标签：未来 `3d / 5d / 10d` 收益
        - 主风险标签：未来 `5d / 10d / 20d` 最大回撤
        - 动作对照标签：
          - `keep`：看持有后收益/回撤是否优于“立即减/退”
          - `reduce`：看减仓后是否有效降低后续回撤，同时不明显错失主要上涨
          - `exit`：看退出后是否有效规避明显回撤/走弱
          - `add_candidate`：当前先不作为第一批主标签，待 held add 样本更充分后再纳入
      - per-trader 标签权重建议：
        - `stable / trend`：`5d / 10d / 20d` 权重更高
        - `opportunistic / explorer`：`3d / 5d / 10d` 权重更高
      - 人话：
        - 老仓动作比选股更偏“现在要不要动手”，所以不能把 `60d` 这种长窗口当主标签；但也不能只看 `1d`，否则太噪。
  - `[已完成]` 评估 `scarcity / crowding` 先做诊断字段还是继续延后
    - 当前结论：继续延后正式接入；原因是 crowding 是否有真实 alpha 尚未被同窗口回放证明。当前只在 `fix_jiaqiang_stage1_rootcause_last.json::deferred_candidate_review` 固定进入条件。
  - `[已完成]` 补训练 / 质量 / 计划链路测试
    - 当前验证：posterior 只读字段、Trading Plan 简报透传、阶段 1 根因读板与执行卡测试已在 Docker 内通过；未改变训练、排序、仓位或 Team Gate 正式语义。

### 8.5 阶段 4：Team Gate 继续证据化

- 业务目标
  - 让系统更会根据市场状态决定“今天该多信谁”，但仍然是证据优先，不急着直接改真钱行为。

- 实施前先看
  - 先看 `6.3.1` 的坑 2 / 坑 3 / 坑 5；
  - 再看 `8.7.1` 第 4 层，避免把 Team Gate 扩成第二下单中心。

- 为什么要做
  - 当前已有 `off|shadow|apply` 地基，最适合做解释增强而不是另起权重中心。

- 验收方式
  - 验收分级：解释增强按 C/D 类；从 shadow 升 apply 或改变最终权重按 E/F 类。
  - Team Gate 报告能说明权重来源、市场状态、证据来源；
  - 不复制 `seat_budget / reentry` 的正式执行门禁。
  - shadow 必须有测试证明不改变正式 signals / 权重，只新增 diagnostics。
  - apply 必须先有 Team Gate compare、`offline_eval / promotion_evidence / profit_path_diagnostics` 支撑；重大升级必须跑 Team Gate 长窗 compare 或生产对齐回放。
  - 若 compare 结果和赚钱诊断冲突，先追上游选股、posterior、seat / reentry 是否变化，不能直接写成 Team Gate 成败。
  - 若 apply 证据不足，不回退为“不能做”；降级保留为 shadow / apply_candidate，继续输出解释和 compare 证据。

- 工作项
  - `[已完成]` 开工前必须回看 `7.1 小卡 4`，确认本轮只是解释增强、shadow，还是申请 apply
    - 当前状态（2026-04-17，北京时间）：本轮只做解释增强，不申请 apply。
  - `[条件触发]` 若申请 Team Gate apply，必须按小卡 4 输出准入证据：shadow 不改正式行为、compare 同窗口同成本、`promotion_evidence / profit_path_diagnostics` 不冲突、`off` 回退路径明确
  - `[条件触发]` 若未满足 `project_compare_ready_windows >= 3` 且 `project_compare_positive_delta_windows >= 2`，只能保留 shadow / apply_candidate，不得进入 apply
  - `[条件触发]` 若 apply 未达门槛，必须记录降级原因和下一步需要补的 compare / 诊断证据，避免重复申请正式接入
    - 当前真环境复核（2026-04-18 夜间，北京时间）：现有 `runtime_data/promotion_evidence_last.json` 未给出满足 `project_compare_ready_windows >= 3 && project_compare_positive_delta_windows >= 2` 的 Team Gate apply 证据；历史 `temp/*/team_gate_apply_18m/final_summary.json` 多为 `partial / summary_only`，不足以当正式 apply 依据；同时 `fix_jiaqiang_stage1_rootcause_last.json` 当前读到 `team_gate_loss.metric_value=-0.080332`、`loss_signal=team_gate_weaker_than_baseline`。因此当前正式结论是：继续停在 `shadow / apply_candidate`，不进入 apply。人话：现在没有足够证据证明“开 Team Gate 正式调权会更赚钱”，反而已有迹象说明它可能在吃利润。
    - 口径澄清：这里的“继续停在 `shadow / apply_candidate`，不进入 apply”指的是**本阶段不新增或强化新的 Team Gate apply 方案**；不等于否认仓库里既有 `market_env_weight_policy_mode=apply` 的基础正式能力。后者是当前生产已有地基，前者是本方案下“是否允许继续加强/重准入”的结论，两者不要混读。
  - `[已完成]` 强化 `market_env_weight_policy_mode=shadow|apply` 的诊断字段
    - 当前状态：既有 `team_gate.market_env_bias` 已记录 `mode / status / freshness / apply_candidate`；本轮继续在简报侧暴露来源摘要，不改正式行为。
  - `[已完成]` 给 Team Gate 增加更清楚的 trader 权重来源说明
    - 当前落地：`trading_plan_brief.team_weights[*].weight_source_summary` 透传 `weights_source_mode / team_gate_weight / market_env_bias_*`。
  - `[已完成]` 把 Team Gate 权重解释同步到 `cloud_review / review_case_pack / evaluation_asset_manifest / profit_path_diagnostics`
    - 当前落地：`formal_evidence_summary.team_gate_context`、`review_case_pack.market_plan_summary.team_weights`、`evaluation_asset_manifest.rootcause_layers`、`profit_path_diagnostics.aggregate.team_gate_loss`。
  - `[条件触发]` 若评估 Bandit，只允许 shadow，不直接进 apply
    - 当前原因：本轮没有申请 Bandit 评估；继续留在延后候选池。
  - `[已完成]` 用现有 Team Gate 测试保护新字段与旧语义
    - 当前验证：`tests/unit/test_trading_plan_briefing_service.py` 与 `tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py` 已在 Docker 内通过。

### 8.6 阶段 5：自动调参研究辅助

- 业务目标
  - 把自动调参当研究助手，不让它直接决定真钱怎么跑。

- 实施前先看
  - 先看 `6.3.1` 的坑 2 / 坑 6；
  - 本阶段任何结果若要碰正式配置，必须先回到 `6.3` 总顺序重新确认。

- 为什么要做
  - 它可以帮你缩小搜索空间，但不能替代正式赚钱证据。

- 验收方式
  - 验收分级：研究候选按 A/B 类；若要进入正式配置或冠军表，必须升级为 D/E 类。
  - 所有自动调参结果只进入研究报告和候选列表；
  - 不改正式配置、冠军表、真钱入口。
  - 最小测试必须证明研究脚本只写 sandbox / 研究产物，不静默改正式 SSOT、latest、history 或生产配置。
  - 候选参数只有通过固定链路 `offline_eval / promotion_evidence / 人工复核` 后，才允许进入下一轮正式采用讨论。
  - 若正式采用证据不足，自动调参结果继续保留为研究候选，不得写入正式配置。

- 工作项
  - `[已完成]` 明确可调范围只限研究参数，不包含正式主脑切换
    - 当前边界：`trading_policy_tuning_batch` 与 `trading_policy_tuning_gate_preview` 只做 TradingPolicy 研究候选，不切换正式训练主脑或正式交易主脑。
  - `[已完成]` 所有结果只写研究报告或诊断产物，不直写生产 SSOT
    - 当前落地：`runtime_data/trading_policy_tuning_batch_last.json`、`runtime_data/trading_policy_tuning_gate_preview_last.json`、对应 history；均为 facts-only / monitoring-only。
  - `[已完成]` 建立“候选参数 -> offline_eval / promotion_evidence / 人工复核”固定链路
    - 当前链路：`trading_policy_tuning_batch -> trading_policy_tuning_gate_preview / trading_policy_chain -> promotion_evidence / manual_review_ack`；
    - 当前边界：未有发布级证据与人工 ack 前，不自动改生产配置或默认参数。
  - `[已完成]` 补最小测试，确保研究脚本不会静默改正式配置
    - 当前验证：`tests/tools/test_trading_policy_tuning_gate_preview.py`、`tests/tools/test_trading_policy_tuning_batch_service.py`、`tests/unit/zservices/jobs/test_scheduler_trading_policy_tuning_batch_task.py` 已在 Docker 内通过。

### 8.7 阶段 6：RL 减负迁移动线与回灌规则固化

- 业务目标
  - 先把“RL 哪些职责逐步迁出、谁接手、项目怎么用、哪些能回灌 RL”写成正式施工图，防止后续边做边猜。

- 实施前先看
  - 先完整看 `6.3.1` 的 6 个坑，再进入本章；
  - 本章不是“看完就可以直接迁出 RL”，还必须对照 `8.7.1` 的对应层状态与准入边界。

- 为什么放到后面
  - 只有当前 1–5 阶段把上游、中游和 Team Gate 的证据地基做稳后，才知道 RL 真该卸什么职责，而不是瞎减负。

- 当前阶段状态（防误读）
  - `[已完成-文档/边界]` 迁移动线、五层职责矩阵、禁止回灌边界、阶段顺序与回滚原则已落盘。
  - `[未完成-正式行为]` `RL observation / serving` 的正式输入可见性还没有按减负方案真正收口；当前不能宣称“RL 已整体完成减负”。
  - 人话：这一阶段现在完成的是“施工图和红线”，不是“已经把 RL 身上的活都卸下来了”。

- 验收方式
  - 验收分级：迁移矩阵按 A 类；涉及 RL 输入可见性或禁止回灌测试时按 G 类。
  - 形成一份 `RL 职责迁移矩阵`，至少写清：
    - 当前职责；
    - 接手模块；
    - 项目是否直接使用；
    - RL 是否只读参考；
    - 禁止回灌原因；
    - 回滚条件。
  - 必须补“禁止回灌 RL 终局裁决字段”的最小测试计划：RL observation / serving 输入不得包含最终 `promotion_evidence` 建议、最终 Team Gate 结论、最终 `capital_scale_hint`、最终执行门禁结果。
  - 若只是文档矩阵，不宣称行为已落地；若开始改 RL observation / serving，则必须执行模型一致性校验。

- 迁移批次准入条件（当前执行顺序）
  - 第一批：只读解释与读板迁移
    - 迁移内容：
      - `cloud_review / review_memory / evaluation_asset_manifest / context_hub_manifest / profit_path_diagnostics` 的“先分层、后归因”顺序；
      - `responsibility_layer / owner_module / evidence_mode / rootcause_layers` 这类解释字段。
    - 准入条件：
      - 字段只读；
      - 不改变正式 signals、排序、仓位、权重、门禁；
      - Docker 单测与 smoke 证明旧读板仍能读。
    - 当前状态：
      - 已完成。
  - 第二批：影子评分与正式候选前的监督证据
    - 迁移内容：
      - `style_fit` 影子特征；
      - `held_action_score` 影子评分；
      - trader posterior / regime posterior 的解释增强。
    - 准入条件：
      - 必须先有最小契约和落盘路径；
      - `formal_use_allowed=false` 默认不变；
      - 影子输出不得进入正式排序 / 持仓裁决 / Team Gate 权重；
      - 至少能和 `offline_eval / promotion_evidence / profit_path_diagnostics` 同窗口对照。
    - 当前状态：
      - 这批的“地基工作”已完成：`style_fit` 与 `held_action_score` 都已有最小契约、固定落盘路径与解释层消费者；
      - `style_fit` 的影子读板入口为 `runtime_data/tmp/style_fit_shadow_report_last.json`，且已在后续小权重正式排序接入时继续保留 diagnostics 留痕；
      - `held_action_score` 的只读落盘入口已定为 `runtime_data/tmp/held_action_score_report_last.json`，当前仍只做影子解释，不宣称已迁出 RL 职责。
  - 第三批：正式接入或 RL 输入可见性变更
    - 迁移内容：
      - 监督评分进入正式候选排序；
      - posterior 影响正式仓位；
      - Team Gate shadow 升 apply；
      - RL observation / serving 输入字段调整。
    - 准入条件：
      - 必须升级 E/F/G 类验收；
      - 必须有同窗口正式赚钱证据；
      - 必须证明没有把最终 `promotion_evidence / Team Gate / capital_scale_hint / execution_gate` 回灌给 RL；
      - 必须有明确回滚路径。
    - 当前状态：
      - 本阶段不做“RL observation / serving 输入字段调整”；
      - 但其中的 `style_fit -> 正式候选排序小权重混分` 已在后续监督式证据稳定后小步落地，当前正式排序允许在 `supervised_source_guard` 下消费监督式 `style_fit`；
      - `held_action_score`、Team Gate 新 apply 方案与 RL 输入可见性变更，当前仍未进入这批正式迁移。

- 工作项
  - `[已完成]` 开工前必须回看 `7.1 小卡 1`，确认迁出字段当前状态属于 `已诊断 / 影子验证 / 待实现`，还是已具备正式接入条件
    - 当前状态（2026-04-19，北京时间）：本轮先完成第一批只读解释与读板迁移，并把第二批所需契约/落盘路径补齐；后续 `style_fit` 已在独立监督式证据满足后进入第三批里的“小权重正式排序”子项，但这不代表 RL observation / serving 已整体完成减负迁移。
  - `[已完成]` 建立 `RL 职责 -> 接手模块 -> 使用规则` 迁移矩阵（文档草案）
    - 当前状态（2026-04-19，北京时间）：本文件已补 `8.7.1 RL 职责迁移矩阵（草案）`，把“谁接手、项目是否直用、RL 是否只读参考、哪些禁止回灌、当前是否已落地”写成统一表述；当前必须明确区分“迁移动线/边界已落盘”与“RL 正式行为已大量外迁”是两件事，禁止混写成“阶段 6 做完 = RL 已减负完成”。
  - `[已完成]` 为 `style_fit / held_action_score / posterior / Team Gate` 输出定义“项目直用 / RL 只读参考 / 禁止回灌”分类（文档草案）
    - 当前状态（2026-04-15，北京时间）：已把你最关心的 5 层风格承载能力并入同一张迁移矩阵，后续多 AI 可直接按这张表排“先做哪层、哪些字段先只读、哪些结果不能再喂回 RL”。
  - `[已完成]` 明确第一批、第二批、第三批迁移职责的准入条件
  - `[已完成]` 把迁移动线同步到 README/docs 对应契约入口
    - 当前入口：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/RL_MAINLINE_GUIDE.md`、`docs/howto/rl_role_contracts_and_style_divergence.md`
  - `[已完成]` 让 `cloud_review / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 的固定读板顺序切到“先分层、后归因”
    - 当前补充：`context_hub_manifest` 也已补 `rootcause_layers`，方便新窗口 AI 从资料总目录进入同一套分层口径。
    - 当前真环境核对（2026-04-18 夜间，北京时间）：`context_hub` 的正式输出路径已统一为 `runtime_data/context_hub/manifest/context_hub_last.json`；周度 `offline_eval` 自动刷新 metadata 已同步改为该路径，避免继续指向旧的 `runtime_data/manifest/context_hub_last.json`。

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

### 8.7.2 RL 减负执行版分步方案（当前推荐顺序）

- 我们想做什么（目标）
  - 把 RL 减负从“方向”变成“能按步骤施工的方案”，让后续实施时知道先减什么、后减什么、每一步怎么验收、失败怎么停。
- 为什么要做（贴近炒股赚钱）
  - RL 现在仍是正式 trader 主脑；如果减负时一次动太多，很容易把本来还能赚钱的局部动作能力一起砍掉，导致正式选股、持仓、调权、执行解释同时失真。
- 做完如何判断有没有用（验收）
  - 每一步都必须能回答 3 个问题：
    - 这一步是不是只动了一层；
    - 正式赚钱证据有没有被带坏；
    - 回滚后能不能回到上一步稳定状态。

- 总原则（必须同时满足）
  - 一次只动一层，不允许“候选池 + posterior + Team Gate + RL reward”同批混改。
  - 先让替代模块稳定直用，再减少 RL 对应职责；不允许“接手者还没站稳，就先砍 RL”。
  - 先改项目直用链，再决定 RL 是否只读参考；最后才讨论 reward / observation / serving 适配。
  - 减负的目标不是“让 RL 变弱”，而是“让 RL 只做它最擅长、最难被规则稳定接管的局部动作”。

- 与五层职责迁移矩阵的对应关系（防遗漏）
  - 第 1 层：上游候选池 / 角色题库
    - 对应 `Step B1`；先稳住候选池风格分化，再谈 RL 少看什么。
  - 第 2 层：`style_fit / held_action_score`
    - 对应 `Step B2`；`style_fit` 可先小权重正式直用，`held_action_score` 继续 shadow。
  - 第 3 层：posterior / 仓位可信度
    - 对应 `Step B3`；先让仓位可信度与 regime 解释稳定归位。
  - 第 4 层：Team Gate / 团队调权
    - 对应 `Step B3 + Step C`；先做解释和证据，再审计哪些中间字段未来允许 RL 只读参考。
  - 第 5 层：RL 保留层 / trader 内局部动作与 held 微调
    - 对应 `Step D`；这是最终收口对象，不应提前削弱。
  - 结论：
    - 当前 `A-D` 已覆盖五层矩阵，没有漏掉“RL 仍需保留的第 5 层”；
    - 但执行时必须继续坚持“先 1–4 层稳定，再动第 5 层”，否则会伤到正式交易能力。

- Step A：固定边界，不做 RL 行为改动
  - 目标：
    - 把“哪些层项目直接用、哪些层 RL 只读参考、哪些层禁止回灌”写死，防止假减负。
  - 当前对应：
    - 已由 `8.7 / 8.7.1`、`README.md`、`docs/architecture/PROJECT_CONTRACTS.md` 完成大部分落地。
  - 本步不允许做的事：
    - 不改 `RL incumbent basket serving`；
    - 不改 reward；
    - 不改 observation 输入；
    - 不改动作空间。
  - 停止条件：
    - 若还答不清“这层是项目直用、RL 只读、还是禁止回灌”，不能进入 Step B。

- Step B：先让非 RL 层稳定接手“解释与辅助排序职责”
  - 目标：
    - 先把最适合由非 RL 层承担的职责做稳，例如候选池风格分化、`style_fit` 风格适配、posterior 仓位可信度、Team Gate 权重解释。
  - 当前推荐顺序：
    - B1：上游候选池 / `feature_scope_by_trader`
    - B2：`style_fit` 小权重正式排序 + `held_action_score` 继续 shadow
    - B3：posterior / Team Gate trader 级解释
  - 验收锚点：
    - `stock_selection_quality`
    - `selector_money_first_v2`
    - `promotion_evidence`
    - `profit_path_diagnostics`
  - 进入下一步前必须满足：
    - 至少有一层替代模块已经稳定直用；
    - 没有明显拖坏正式收益质量、回撤、换手或持有稳定性。

- Step C：只在“替代层已稳定”后，才评估 RL 是否真的可以少看/少管
  - 目标：
    - 不是立刻改 RL，而是先判断：某项职责是否已经被别的层接稳，RL 是否可以从“直接承担”降为“只读参考”或“完全不看”。
  - 当前重点对象：
    - C1：最终候选裁决结果，禁止再回灌 RL
    - C2：最终 `Team Gate` 结论，禁止再回灌 RL
    - C3：最终 `capital_scale_hint / execution_gate`，禁止再回灌 RL
    - C4：中间稳定证据字段，才允许讨论是否作为 RL 只读参考
  - 本步允许的改动：
    - 只做“输入可见性审计 / 回灌边界测试 / 影子回放”
  - 本步不允许的改动：
    - 不直接改正式 reward 默认值；
    - 不直接改正式训练默认 observation；
    - 不直接改 RL serving 主语义。
  - 进入下一步前必须满足：
    - `rl_closure_readiness` 显示前置条件满足；
    - 已有对应 G 类测试与模型一致性校验路径。

### 8.7.3 Step C：RL 输入可见性审计清单（真正开始减负前必须逐项核对）

- 我们想做什么（目标）
  - 在真正调整 `RL observation / serving` 前，先把“RL 现在能看到什么、以后不该再看到什么、哪些中间证据可以考虑只读参考”查清楚。
- 为什么要做（贴近炒股赚钱）
  - 如果不先做这份清单，最容易出现的坏结果就是：表面上别的模块接手了，实际上最终候选、最终调权、最终门禁结果还在偷偷喂给 RL，系统会变成假减负。
- 做完如何判断有没有用（验收）
  - 看这份清单能不能把每个输入字段明确归入 4 类：`保留`、`候选只读`、`禁止回灌`、`待裁定`；并且能落到代码入口、测试和回滚路径。

- 审计范围（必须覆盖）
  - `RL observation builder`
  - `RL serving runtime`
  - `trader_signals_snapshot`
  - `trading_plan_generation_service_trader_rl_serving`
  - 与 `TeamDecisionCoordinator / Team Gate / posterior / execution gate` 相邻的输入拼装点

- 每个字段必须回答的 6 个问题
  - 这是谁生产的？
  - 这是中间证据，还是最终裁决？
  - 项目是否已经直接使用它？
  - RL 当前是否在读它？
  - 若继续给 RL 读，它是“稳定中间证据”还是“最终答案伪装”？
  - 去掉后是否会破坏当前正式主链语义？

- 4 类审计结论（固定标签）
  - `keep_in_rl`
    - 人话：这是 RL 当前仍应保留的局部动作上下文，不能随意拿掉。
  - `readonly_candidate_for_rl`
    - 人话：这是稳定中间证据，未来可以讨论只读参考，但不能直接当最终答案。
  - `forbidden_feedback_to_rl`
    - 人话：这是项目最终裁决层结果，绝不能再回灌 RL。
  - `need_manual_decision`
    - 人话：当前还说不清是中间证据还是最终答案，必须单独立项判断。

- 当前默认应判为 `forbidden_feedback_to_rl` 的内容
  - 最终候选裁决结果
  - 最终 `Team Gate` 结论
  - 最终 `capital_scale_hint`
  - 最终执行门禁结果
  - 最终 `promotion_evidence` 建议
  - 任何已经带有“系统最终批准/拒绝/放大/缩小”语义的字段

- 当前可优先评估为 `readonly_candidate_for_rl` 的内容
  - 稳定版 trader 身份摘要
  - 候选池范围摘要
  - 非最终的 posterior 中间解释字段
  - 非最终的 regime 条件证据字段
  - 不直接带最终裁决语义的持仓上下文统计

- 当前默认应继续 `keep_in_rl` 的内容
  - `trader_intended_target_position`
  - `urgency`
  - `held_keep / held_reduce / held_exit / held_add` 局部动作上下文
  - trader 内局部持仓/现金/槽位约束中，确属局部动作必需的非最终统计

- 审计输出格式（后续实施固定照抄）
  - 字段名
  - 生产模块
  - 消费模块
  - 当前分类：`keep_in_rl | readonly_candidate_for_rl | forbidden_feedback_to_rl | need_manual_decision`
  - 业务理由
  - 相关测试
  - 移除/保留后的回滚方式

- 进入 Step D 前，Step C 必须满足的完成定义
  - 至少完成一版“RL 输入可见性审计表”
  - 至少补一组“禁止回灌 RL 终局裁决字段”测试
  - 至少确认一批字段属于 `forbidden_feedback_to_rl`
  - 没有出现“删掉后正式赚钱链路直接坏掉，但原因说不清”的情况

- 当前基于真实代码入口的 RL 输入审计表草案（2026-04-19，北京时间）
  - 入口 1：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
    - 当前职责：
      - 把上游 per-trader 候选与账户/持仓上下文喂给 `predict_trader_rl_target_rows(...)`，再把 RL 输出映射成正式 `signals`。
    - 当前真实输入组：
      - `ranked_symbols`
      - `selection_scores_raw`
      - `effective_scores`
      - `symbol_to_df`
      - `portfolio_context`
      - `owned_symbol_positions`
    - 当前审计判断：
      - `ranked_symbols / selection_scores_raw / effective_scores` → `readonly_candidate_for_rl`
        - 人话：这是上游候选范围和相对强弱摘要，当前可作为 RL 的局部上下文参考；它们不是最终团队裁决，也不是最终下单答案。
      - `symbol_to_df / owned_symbol_positions / portfolio_context` → `keep_in_rl`
        - 人话：这是 RL 做局部目标仓位判断的基础市场与持仓上下文，短期不能直接拿掉。
  - 入口 2：`zservices/training/rl_serving_runtime.py`
    - 当前职责：
      - 把 live state 注入正式 seat env，构造 observation，调用 incumbent 模型，输出每个 symbol 的 `target_position / action_hint / urgency`。
    - 当前真实依赖：
      - manifest / registry signature（`observation_schema_version / feature_set_id / env_family / action_space_family / seat_symbol_count`）
      - live seat state（`approved_buying_power / deployable_cash / reserved_cash / committed_capital`）
      - live holding state（`shares_total / sellable_shares / locked_shares_today / avg_cost / current_position_ratio`）
      - selection context（`ranked_symbols / effective_scores / selection_scores_raw`）
    - 当前审计判断：
      - manifest/signature → `keep_in_rl`
        - 人话：这是保证模型和输入配方一致的基本契约，不属于减负优先删除对象。
      - live seat state / live holding state → `keep_in_rl`
        - 人话：这是 RL 做局部动作必须知道的席位预算和持仓事实。
      - selection context → `readonly_candidate_for_rl`
        - 人话：可以给 RL 看“有哪些候选、相对谁更强”，但不应升级成“系统已经替 RL 做完最终答案”。
  - 入口 3：`zservices/training/rl_serving_runtime_observation.py`
    - 当前职责：
      - 把 `portfolio_context + owned_symbol_positions + ranked_symbols + symbol_to_df` 投影成 live seat state 和 active symbols。
    - 当前真实输入组：
      - `seat_state.deployable_cash / reserved_cash / approved_buying_power / committed_capital`
      - `position_rows.shares_total / sellable_shares / locked_shares_today / avg_cost`
      - `ranked_symbols`
      - `symbol_to_df.close`
    - 当前审计判断：
      - seat / position / latest price → `keep_in_rl`
      - ranked_symbols → `readonly_candidate_for_rl`
    - 重点提醒：
      - 这里当前没有读 `promotion_evidence`、最终 `Team Gate` 结论、最终 `capital_scale_hint` 或最终执行门禁结果；后续若这些字段出现在这里，默认按高风险处理。
  - 入口 4：正式最终裁决结果（当前应持续禁入 RL）
    - 当前默认应保持 `forbidden_feedback_to_rl`：
      - 最终 `promotion_evidence` 建议
      - 最终 `Team Gate` 结论
      - 最终 `capital_scale_hint`
      - 最终执行门禁结果
      - 最终下单批准/拒绝结果
    - 人话：
      - 这些都属于“项目已经替 RL 做完决定”的答案，若再喂回 RL，就不是减负，而是换名字继续让 RL 学系统最终裁决。
  - 入口 5：消费者已核对、当前可以收口的字段
    - 当前归类 `forbidden_feedback_to_rl`：
      - `policy_entry_score`
      - `seat_action_mode`
      - `seat_budget_ok`
      - `budget_block_reason`
    - 当前新增边界读板：
      - `portfolio_context_guard`
      - 固定策略名：`seat_state_snapshot_only_v1`
      - 人话：这是“RL 入口这次到底保留了哪些 portfolio_context key、又挡掉了哪些 key”的边界摘要，只负责说明护栏有没有生效，不参与任何交易裁决。
    - 当前仍保留 `need_manual_decision`：
      - 未来若出现的 `team_gate.market_env_bias` 中间解释字段
    - 人话：
      - 上面 4 个字段现在已经确认是“项目正式输出给下游策略/合同/读板使用的后处理字段”，不应再回灌给 RL；真正还没判清的，只剩未来可能出现的新中间解释字段。

- 当前 4 个边界字段的消费者核对结论（2026-04-19，北京时间）
  - 字段：`policy_entry_score`
    - 当前正式消费者：
      - `zservices/trading/trading_policy_service.py`
      - `zservices/trading/score_return_calibration_service.py`
      - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_exit_policy.py`
      - `docs/architecture/PROJECT_CONTRACTS.md` 固定契约
    - 业务结论：
      - 这是项目下游直接使用的“稳定入场可比较分数”，不是 RL observation 该回看的原始环境事实。
    - 为什么不能回灌 RL：
      - 它已经是 RL 输出与上游选股强度、目标缺口等做完组合后的下游消费分；若再喂回 RL，会把“项目后处理判断”倒灌回主脑。
    - 当前归类：
      - `forbidden_feedback_to_rl`
  - 字段：`seat_action_mode`
    - 当前正式消费者：
      - `zservices/trading/contracts/trading_plan_contracts.py`
      - `zservices/preflight/profit_path_diagnostics_service.py`
      - `docs/architecture/PROJECT_CONTRACTS.md`
      - 多个 UI / evidence / offline_eval 读板测试
    - 业务结论：
      - 这是正式计划对“当前动作属于 blocked / active_buy / held_keep / held_reduce / held_exit”的执行语义标签，属于项目输出解释层。
    - 为什么不能回灌 RL：
      - 它是 RL action 与预算/持仓事实组合后的后处理标签，不是原始局部上下文；回灌会把执行解释结果再喂回主脑。
    - 当前归类：
      - `forbidden_feedback_to_rl`
  - 字段：`seat_budget_ok`
    - 当前正式消费者：
      - `zservices/trading/contracts/trading_plan_contracts.py`
      - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py`
      - `docs/architecture/PROJECT_CONTRACTS.md`
      - 交易计划页 / overview / evidence 读板测试
    - 业务结论：
      - 这是把 live seat 预算事实压缩成“当前是否允许该加仓动作”的后处理布尔结论，给项目下游合同和解释链直接使用。
    - 为什么不能回灌 RL：
      - RL 已经能直接看到 `approved_buying_power / deployable_cash / reserved_cash / committed_capital`；再看这个布尔结果，只会学到下游预算判断答案。
    - 当前归类：
      - `forbidden_feedback_to_rl`
  - 字段：`budget_block_reason`
    - 当前正式消费者：
      - `zservices/trading/contracts/trading_plan_contracts.py`
      - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py`
      - `docs/architecture/PROJECT_CONTRACTS.md`
      - 交易计划页 / evidence / profit_path diagnostics 读板
    - 业务结论：
      - 这是给人和下游诊断解释“为什么没买成/为什么被预算卡住”的明确原因字段。
    - 为什么不能回灌 RL：
      - 这不是环境原始事实，而是已经做完预算判读后的解释答案；回灌只会让 RL 读到“系统已经帮你总结好的原因”。
    - 当前归类：
      - `forbidden_feedback_to_rl`

- `team_gate.market_env_bias` 系列字段的当前收口与未来新增规则（2026-04-19，北京时间）
  - 当前已知真实消费者：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py`
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py`
    - `zservices/preflight/trading_plan_briefing_service.py`
    - `zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py`
  - 当前业务结论：
    - 这类字段现在主要承担 Team Gate 权重来源解释、briefing 摘要和 offline_eval 报告留痕职责。
    - 人话：现在它是“给人看懂为什么 Team Gate 这样偏”的说明材料，不是 RL 该直接消费的交易上下文。
  - 当前默认状态：
    - `diagnostics_only`
    - `need_manual_decision`
  - 当前硬边界：
    - 未完成字段级消费者核对前，不得进入 `predict_trader_rl_target_rows(...)`、`build_live_seat_runtime_state(...)`、`build_trader_signals_from_rl_serving(...)` 的正式输入。
    - 未完成同窗口 `offline_eval / promotion_evidence / profit_path_diagnostics` 复核前，不得从 `diagnostics_only` 升级成 `readonly_candidate_for_rl`。
    - 若未来字段语义已经接近“最终 Team Gate 结论 / 最终权重缩放答案”，直接按 `forbidden_feedback_to_rl` 处理，不再走灰区。
  - 新增字段即审计规则（固定执行）
    - 只要新增 `team_gate.market_env_bias*` 同族字段，必须先回写本节，再改代码。
    - 每个新增字段必须至少写清：
      - 字段名
      - 生产模块
      - 消费模块
      - 当前分类
      - 业务后果（贴近炒股赚钱）
      - 相关测试
      - 回滚方式
    - 若只进入 briefing / offline_eval / diagnostics / UI 解释层，可暂留 `diagnostics_only + need_manual_decision`。
    - 若申请进入 RL 只读输入，必须先补：
      - 字段消费者核对
      - “不等于最终 Team Gate 裁决”的业务说明
      - 最小禁止回灌测试
      - 必要时的同窗口正式证据复核
  - 最小测试计划（当前先锁规则，不改行为）
    - 文档回归：`tests/unit/test_fix_jiaqiang_1_execution_cards.py`
    - RL 入口边界：`tests/unit/zservices/test_rl_serving_runtime.py`
    - Team Gate 现有模式/解释链地基：`tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py`
  - Step C 附卡：`market_env_bias_*` 升级为 RL 只读输入的准入清单
    - 目标：
      - 只在确有业务价值时，才允许某个 `market_env_bias_*` 字段从 `diagnostics_only` 升到 `readonly_candidate_for_rl`。
    - 为什么要做（贴近炒股赚钱）：
      - 如果把 Team Gate 的解释字段过早喂给 RL，最直接的坏处不是“多一个字段”，而是 RL 会学到系统已经做过的权重判断，后面真实交易更可能变成重复系统答案，而不是学更好的局部动作。
    - 5 个必须同时满足的准入条件：
      - 第 1 条：字段消费者已核对
        - 必须明确写出生产模块、消费模块、当前只在哪些 briefing / diagnostics / offline_eval 路径出现。
      - 第 2 条：字段不等于最终 Team Gate 裁决
        - 必须用易懂中文说明：它只是中间解释，不是最终 `weights_by_trader`、最终 `apply` 结论、最终缩放答案。
      - 第 3 条：同窗口正式证据不冲突
        - 必须核对 `offline_eval / promotion_evidence / profit_path_diagnostics`，确认没有出现“解释字段看着很好，但正式赚钱证据反而变差”的冲突。
      - 第 4 条：最小禁止回灌测试已补
        - 必须补 RL 入口边界测试，确保只允许申请中的那一个字段进入讨论，不把同族终局字段一并带进来。
      - 第 5 条：回滚路径明确
        - 必须能一键退回 `diagnostics_only + need_manual_decision`，且不影响 Team Gate 现有 briefing / offline_eval 解释链。
    - 任一条不满足时的默认动作：
      - 不升级；
      - 保持 `diagnostics_only + need_manual_decision`；
      - 只允许继续写解释层，不允许进入 RL 正式输入。
    - 当前阶段结论：
      - 截至 `2026-04-19`，`market_env_bias_*` 还不满足上述 5 条同时成立，因此当前不申请升级为 `readonly_candidate_for_rl`。

- 当前字段级审计表（最小固定版，后续新增字段先补这里）
  - 字段：`ranked_symbols`
    - 生产模块：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
    - 消费模块：`zservices/training/rl_serving_runtime.py`、`zservices/training/rl_serving_runtime_observation.py`
    - 当前分类：`readonly_candidate_for_rl`
    - 业务理由：候选池范围摘要可以给 RL 看“有哪些题”，但它不是最终放行答案。
    - 相关测试：`tests/unit/zservices/test_rl_serving_runtime.py`
    - 回滚方式：若后续发现它造成假减负误读，可先退回“只保留 held symbols + 必要 live state”，不影响正式 Team Gate / promotion 主链。
  - 字段：`selection_scores_raw`
    - 生产模块：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
    - 消费模块：`zservices/training/rl_serving_runtime.py`
    - 当前分类：`readonly_candidate_for_rl`
    - 业务理由：这是上游原始强弱摘要，不是系统最终批准/拒绝结果。
    - 相关测试：`tests/unit/zservices/test_rl_serving_runtime.py`
    - 回滚方式：若后续怀疑它仍过近最终答案，可先只保留 `ranked_symbols`，移除 raw score 但不改正式排序主链。
  - 字段：`effective_scores`
    - 生产模块：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
    - 消费模块：`zservices/training/rl_serving_runtime.py`
    - 当前分类：`readonly_candidate_for_rl`
    - 业务理由：这是候选相对强弱的稳定中间证据，不等于最终团队裁决。
    - 相关测试：`tests/unit/zservices/test_rl_serving_runtime.py`
    - 回滚方式：若后续要进一步减负，可先改成“不传 effective 只传 ranked order”，正式候选池不回滚。
  - 字段：`symbol_to_df.close`
    - 生产模块：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
    - 消费模块：`zservices/training/rl_serving_runtime_observation.py`
    - 当前分类：`keep_in_rl`
    - 业务理由：这是 RL 计算局部目标仓位、持仓比例和 T+1 可卖状态的市场事实，短期不能拿掉。
    - 相关测试：`tests/unit/zservices/test_rl_serving_runtime.py`
    - 回滚方式：不回滚；若要改，只能在模型契约升级时连同 observation contract 一起改。
  - 字段：`portfolio_context.seat_state_snapshot.{approved_buying_power,deployable_cash,reserved_cash,committed_capital}`
    - 生产模块：`TeamDecisionCoordinator / trading plan inputs` 组装链
    - 消费模块：`zservices/training/rl_serving_runtime.py`、`zservices/training/rl_serving_runtime_observation.py`
    - 当前分类：`keep_in_rl`
    - 业务理由：这是 RL 做局部动作时看到的席位预算事实，不是最终晋级建议。
    - 相关测试：`tests/unit/zservices/test_rl_serving_runtime.py`、`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`
    - 回滚方式：不直接回滚；若以后收口，必须先证明替代层已稳定接手局部预算判断。
  - 字段：`owned_symbol_positions.{shares_total,sellable_shares,locked_shares_today,avg_cost}`
    - 生产模块：持仓快照/账户上下文链
    - 消费模块：`zservices/training/rl_serving_runtime.py`、`zservices/training/rl_serving_runtime_observation.py`
    - 当前分类：`keep_in_rl`
    - 业务理由：这是 RL 管已持仓微调必须知道的真实持仓事实。
    - 相关测试：`tests/unit/zservices/test_rl_serving_runtime.py`
    - 回滚方式：不直接回滚；若要减少，只能在“RL 不再负责 held 微调”被证实后另立项。
  - 字段：`policy_entry_score`
    - 生产模块：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
    - 消费模块：`zservices/trading/trading_policy_service.py`、`zservices/trading/score_return_calibration_service.py`、`trading_plan_generation_service_exit_policy.py`
    - 当前分类：`forbidden_feedback_to_rl`
    - 业务理由：它已被正式策略与评估链直接消费，是 RL 输出经下游稳定组合后的项目直用分数，不再属于 observation 原始上下文。
    - 相关测试：`tests/zservices/trading/test_trading_policy_service.py`、`tests/unit/zservices/test_rl_serving_runtime.py`
    - 回滚方式：若后续有人误接回 RL，优先回退 observation/serving 入口改动，保留它在正式策略/评估链的消费职责不变。
  - 字段：`seat_action_mode / seat_budget_ok / budget_block_reason`
    - 生产模块：`zservices/training/rl_serving_runtime.py`
    - 消费模块：`zservices/trading/contracts/trading_plan_contracts.py`、`trading_plan_generation_service_team_signals.py`、交易计划页 / diagnostics / evidence 读板
    - 当前分类：`forbidden_feedback_to_rl`
    - 业务理由：这是 RL action 经预算/持仓事实判读后的正式执行语义与解释结果，项目下游直接消费，但不应回喂主脑。
    - 相关测试：`tests/unit/zservices/test_rl_serving_runtime.py`、`tests/unit/zservices/test_phaseA_seat_contracts.py`
    - 回滚方式：若后续有人误把这组字段接回 RL，回退 RL 输入改动；同时继续保留它们在正式合同/读板中的解释职责。
  - 字段：最终 `promotion_evidence` 建议
    - 生产模块：`zservices/trading/promotion_evidence_service.py`
    - 消费模块：正式晋级审查链
    - 当前分类：`forbidden_feedback_to_rl`
    - 业务理由：这是系统已经给出的“是否值得继续投入/放行”的最终答案，不能喂回 RL。
    - 相关测试：当前以 `tests/unit/test_fix_jiaqiang_1_execution_cards.py` 文档护栏 + `tests/unit/zservices/test_promotion_evidence_service.py` 正式职责边界保护
    - 回滚方式：若未来有人尝试接入，必须先回退该入口改动，并恢复“promotion 只读正式证据链”边界。
  - 字段：最终 `Team Gate` 结论 / 最终 `capital_scale_hint` / 最终执行门禁结果
    - 生产模块：Team Gate / posterior / execution gate 正式裁决链
    - 消费模块：正式团队调权、仓位缩放、执行约束链
    - 当前分类：`forbidden_feedback_to_rl`
    - 业务理由：这些都属于系统最终裁决层结果，若回灌 RL，会让 RL 学到“系统最后怎么判我”，不是学更好的局部动作。
    - 相关测试：当前以 `tests/unit/test_fix_jiaqiang_1_execution_cards.py` 文档护栏 + RL serving 正式入口参数边界测试保护
    - 回滚方式：若未来误接入，优先从 RL serving / observation 入口移除，再复跑 RL 主链回归测试确认主线未污染。

- `readonly_candidate_for_rl` 后续若继续缩减的建议顺序（2026-04-19，北京时间）
  - 我们想做什么（目标）
    - 给后续 RL 减负一个稳妥顺序，明确先减哪组、后减哪组，避免一次删错把正式交易链带坏。
  - 为什么要做（贴近炒股赚钱）
    - 这 3 组字段都来自候选池上下文，但它们对正式交易输出的影响轻重不同；先删影响最轻的，才能减少对真钱计划、回放解释和下游评分的破坏。
  - 做完如何判断有没有用（验收）
    - 后续若真开始缩减，必须按这个顺序逐项尝试；每减一项，都要看 `offline_eval / promotion_evidence / profit_path_diagnostics` 有没有被带坏。
  - 第 1 优先：`selection_scores_raw`
    - 推荐先减原因：
      - 它当前主要用于 `dropped_ranked_symbols_examples` 和正式输出里的 `selection_score_raw` 留痕；
      - 不直接参与 RL 模型 observation；
      - 也不直接参与 `action_hint / target_position` 的生成。
    - 人话：
      - 它更像“原始分数说明”，不是当前 RL 局部动作必需的骨架字段。
    - 开减前必须补：
      - 确认下游读板/解释层允许缺少 raw score，或已有替代摘要。
  - 第 2 优先：`effective_scores`
    - 推荐第二个减原因：
      - 它虽然不直接进 observation，但当前会参与 `confidence / raw_strength / dropped_ranked_score_*` 这类后处理输出；
      - 比 `selection_scores_raw` 更接近正式输出质量，所以不宜先动。
    - 人话：
      - 它不是最底层 observation，但已经会影响“系统怎么看这笔动作有多强”，所以要晚于 raw score 再减。
    - 开减前必须补：
      - 明确 `confidence / raw_strength` 改由什么稳定替代；
      - 确认交易计划页与 diagnostics 不会因此失去关键解释。
  - 第 3 优先：`ranked_symbols`
    - 推荐最后再碰原因：
      - 它当前参与 active symbols 投影，是 RL seeing 哪些候选票、哪些 held 之外新票能进 slots 的结构性输入；
      - 过早拿掉，最容易直接造成“只有 held，没有新候选”或 observation slots 失真。
    - 人话：
      - 这是当前 3 组里最接近骨架的一个，不能先删。
    - 开减前必须补：
      - 先有稳定的替代投影机制，例如确定性的 slot 候选摘要或更窄但可复现的候选集合；
      - 确认 `no_active_symbols_for_rl_serving / projection_loss` 不会明显恶化。
  - 当前最省心结论：
    - 若阶段 6 后续真要继续减 `readonly_candidate_for_rl`，推荐顺序固定为：
      - `selection_scores_raw` → `effective_scores` → `ranked_symbols`
    - 未按这个顺序推进时，必须先在本节补“为什么要跳步”的业务理由。
  - `readonly_candidate_for_rl` 缩减时的最小 shadow 实验验收清单（固定口径）
    - 我们想做什么（目标）
      - 验证“这项责任拆出去后，系统主链没有被破坏，替代承担方能稳定接住这部分职责”，而不是证明“比 RL 更赚钱”。
    - 为什么要做（贴近炒股赚钱）
      - RL 减负是在做职责迁移，不是在做新的赚钱 PK；局部 shadow 若被误做成“必须更赚钱”，最容易把职责迁移和系统级收益归因混在一起，最后既说不清哪里坏了，也补不准新责任承担方。
    - 基础总原则（适用于所有 RL 拆职责，除非单独写明特殊原因）
      - 局部 shadow：只看稳定与可归因。
      - 正式删除前：再看系统级业务证据。
      - 局部 shadow 是“定位器”，不是“正式删除审批器”。
      - 人话：先看“主链有没有被带坏、差距能不能定位”，再看“整套系统最终赚钱证据是否仍成立”。
    - 局部 shadow 的最小对比要求
      - 同窗口
      - 同模型
      - 同上游候选
      - 同下游 Team Gate / posterior / order builder / offline_eval 口径
      - 只改一个变量（本轮申请删除的那一个字段）
      - 人话：一次只动一个旋钮，才能知道差异到底是不是这项字段造成的。
    - 局部 shadow 必看 4 类验收点
      - 第 1 类：主链合同是否稳定
        - 不能出现 signal 缺字段、异常 fallback、正式契约破坏。
      - 第 2 类：局部动作是否失真
        - 重点看 `action_hint / target_position / confidence / raw_strength / urgency` 是否异常跳变。
      - 第 3 类：候选投影是否恶化
        - 重点看 `no_active_symbols_for_rl_serving`、`projection_loss_status`、`dropped_ranked_score_*` 是否明显恶化。
      - 第 4 类：差距是否可归因
        - 若出现变化，必须能说明更像是“替代承担方还没接稳”，还是“字段本身本来就不能删”。
    - 局部 shadow 明确不作为硬门槛的内容
      - 不要求“这一步单独必须更赚钱”
      - 不要求“这一步单独必须优于旧版 RL 输入”
      - 人话：局部实验不是比赛，是看拆责任后系统有没有散架。
    - 正式删除前的系统级验收
      - 必须再看 `offline_eval / promotion_evidence / profit_path_diagnostics`
      - 必须确认没有出现系统级收益质量、回撤、换手、解释链明显恶化
      - 若系统级证据不足，只允许继续保留 shadow 结论，不得正式删除该字段
    - 当前固定推进口径
      - 局部 shadow 通过 ≠ 可以直接正式删除
      - 局部 shadow 失败 ≠ RL 永远不能减负
      - 正确动作是：若局部 shadow 暴露缺口，优先补新的责任承担方，而不是直接把职责塞回 RL
      - 真正决定“能不能正式删”的，仍是后面的系统级业务证据，而不是局部 shadow 单次胜负。

- 当前最省心的 Step C 落地顺序
  - 第一步：先把当前真实输入字段按上面 4 类固定到审计表，不改代码。
  - 第二步：补“禁止回灌 RL 终局裁决字段”的测试，只防守，不减行为。
  - 第三步：只挑一小批最像最终答案的字段做可见性核查，不一次动所有输入。
  - 第四步：若测试和影子回放都稳定，再讨论哪些 `readonly_candidate_for_rl` 字段以后可以进一步缩减。
  - 当前最小实现（2026-04-19，北京时间）
    - 当前统一入口已改成 `TradingPlanGenerationConfig.rl_serving_readonly_candidate_shadow_field`：默认 `off`，当前允许值 `off | selection_scores_raw | effective_scores | ranked_symbols`；旧的 `rl_serving_selection_scores_raw_shadow_mode` 只保留兼容回读，不再作为正式写入口。
    - 当前新增固定护栏（2026-04-19 夜间，北京时间）：正式 RL serving 入口会先把 `portfolio_context` 收口成最小白名单再下传 runtime；当前白名单只允许 `seat_state_snapshot`，不允许 `team_gate / market_env_bias* / promotion* / capital_scale_hint / execution_gate` 这类终局或解释字段借道混入 RL。人话：以后就算外层计划输入里多带了 Team Gate 或晋级解释字段，RL 也只会看到席位状态，不会偷偷把系统终局答案一起学回去。
    - 当前新增读板（2026-04-19 夜间，北京时间）：`rl_serving_summary.portfolio_context_guard` 会固定输出这次 `portfolio_context` 原始 key、保留 key、以及被白名单挡掉的 key；固定策略名为 `seat_state_snapshot_only_v1`。人话：以后想知道 RL 入口到底有没有被偷偷塞进 Team Gate / promotion 之类字段，直接看这块就够了。
    - 当前 UI 已上浮到正式读板（2026-04-19 夜间，北京时间）：`TradingPlanPage -> 📏 仓位原因解释 -> RL 输入边界护栏` 会直接展示每个 RL trader 原始输入、保留输入、以及被挡掉的终局类字段。人话：现在不用翻原始 JSON，也能一眼看出 RL 入口是不是只看了席位快照。
    - `selection_scores_raw` 已先落“局部 shadow compare”最小实现：显式打开 `rl_serving_readonly_candidate_shadow_field=selection_scores_raw` 时，会在现有 `rl_serving` 诊断里附着局部 compare 摘要。
    - 当前附着位置：`diag.rl_step_c_shadow_summary` 与 `diag.rl_serving_summary.step_c_shadow_summary`。
    - 当前 UI 已上浮局部 shadow 读板（2026-04-19 夜间，北京时间）：`TradingPlanPage -> 📏 仓位原因解释 -> Step C 局部 shadow 验收` 会直接展示每个 RL trader 正在减哪项输入、局部 shadow 是否通过、骨架/投影是否稳定、以及归因提示。人话：以后继续减 `selection_scores_raw / effective_scores / ranked_symbols` 时，不用翻 JSON 也能先看“主链有没有被带坏”。
    - 当前隔离真环境读板复核（2026-04-19 夜间，北京时间）：复用 `reports/trader_plans/2026-04-17/trading_plan_default.json` 的真实 `plan_inputs`，但只写隔离目录 `runtime_data/test/step_c_readout_smoke/`，不覆盖正式计划；`off` lane 的 4 个 trader 均能读到 `portfolio_context_guard`，且统一只保留 `seat_state_snapshot`；`ranked_symbols` lane 的 4 个 trader 均能读到 `step_c_shadow_summary`，`local_shadow_passed=true`，UI 同款读板函数输出 `已核对 4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=ranked_symbols`。人话：当前代码在真实输入上能把“护栏”和“局部 shadow 验收”展示出来；但旧的正式 `reports/trader_plans/2026-04-17/*` 是补代码前生成的旧产物，缺少这些新字段本身不代表代码失败，下次正式重导后才会自然带上。
    - 当前补齐剩余两条 lane 的隔离真环境读板复核（2026-04-20 凌晨，北京时间）：继续复用同一份真实 `plan_inputs`，只写 `runtime_data/test/step_c_readout_smoke/selection_scores_raw/` 与 `runtime_data/test/step_c_readout_smoke/effective_scores/`，不覆盖正式计划。结果是：4 个 trader 在 `selection_scores_raw` lane 全部 `local_shadow_passed=true`，且 `difference_symbol_count=0`、UI 同款读板输出 `已核对 4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=selection_scores_raw`；4 个 trader 在 `effective_scores` lane 也全部 `local_shadow_passed=true`，`difference_symbol_count=8 / allowed_difference_symbol_count=8 / unexpected_difference_symbol_count=0`，UI 同款读板输出 `已核对 4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=effective_scores`。人话：现在 3 条 `readonly_candidate_for_rl` 研究 lane（`selection_scores_raw / effective_scores / ranked_symbols`）都已经在真实输入上证明“护栏存在、局部 shadow 可读、且主链没有被带坏”；其中 `effective_scores` 的差异只落在允许的强弱说明层，不是正式交易骨架被改坏。
    - 当前删除候选讨论准入结论（2026-04-20，北京时间）
      - 我们想做什么（目标）
        - 把 Step C 当前到底到了哪一步写死：现在已经具备“进入删除候选讨论”的资格，但还不具备“正式删 RL 输入字段”的资格。
      - 为什么要做（贴近炒股赚钱）
        - 如果把“局部 shadow 通过”误当成“已经能正式删字段”，最直接的后果不是文档难看，而是可能把 RL 还在用的局部动作骨架提前删掉，导致正式交易计划失真、真钱证据变差，后面连亏在哪里都说不清。
      - 做完如何判断有没有用（验收）
        - 后续任何人只要看这一节，就能立刻回答 4 个问题：现在是否允许讨论删除候选、是否允许正式删除、下一步能做什么、下一步不能做什么；并且这些答案要和 `TradingPlanPage` 读板、隔离 smoke 结果、以及 `tests/unit/test_fix_jiaqiang_1_execution_cards.py` 一致。
      - 当前已满足的条件
        - 已有固定版 `RL 输入可见性审计表`，并明确 `keep_in_rl / readonly_candidate_for_rl / forbidden_feedback_to_rl / need_manual_decision` 四类边界。
        - 已补“禁止回灌 RL 终局裁决字段”的正式边界与测试地基，且 `portfolio_context` 已被正式白名单护栏收口为只允许 `seat_state_snapshot`。
        - `TradingPlanPage -> 📏 仓位原因解释` 已能直接读到 `RL 输入边界护栏` 与 `Step C 局部 shadow 验收`，不需要翻原始 JSON 才能复核。
        - 3 条 `readonly_candidate_for_rl` 研究 lane（`selection_scores_raw / effective_scores / ranked_symbols`）都已在同一份真实 `plan_inputs` 上完成隔离真环境复核，并证明 `local_shadow_passed=true` 或差异仍在允许归因范围内。
      - 当前仍未满足的条件
        - 还没有补齐同窗口 `offline_eval / promotion_evidence / profit_path_diagnostics` 的系统级证据复核，所以现在还不能宣称“正式删掉该字段后，整套赚钱链仍成立”。
        - 旧的正式 `reports/trader_plans/2026-04-17/*` 仍是补代码前生成的历史产物，没有自然带上新字段；这不影响当前隔离 smoke 结论，但也不能拿旧正式文件缺字段当成“正式删除已完成”的证据。
        - 还没有任何一个 `readonly_candidate_for_rl` 字段完成“删后正式链系统级不恶化”的审批闭环，因此 Step C 目前只到“可讨论删除候选”，还没有到“批准正式删除”。
      - 当前正式结论
        - `ready_for_deletion_discussion = yes`
        - `ready_for_formal_deletion = no`
        - 人话：现在可以认真讨论“下一项先试着减谁、怎么减更稳”，但还不能直接改正式 RL serving 输入，把字段真删掉。
      - 当前允许做的下一步
        - 继续基于这套固定读板与隔离 smoke 口径，准备某个 `readonly_candidate_for_rl` 字段的同窗口系统级复核方案。
        - 继续保留并复用 `portfolio_context_guard`、`step_c_shadow_summary`、隔离 `runtime_data/test/step_c_readout_smoke/` 这条证据链，不新开第二套 compare / 第二套评分 / 第二套读板。
      - 当前不允许做的下一步
        - 不允许仅凭 `local_shadow_passed=true`，就把 `selection_scores_raw / effective_scores / ranked_symbols` 从正式 RL serving 输入中删除。
        - 不允许覆盖正式 `reports/trader_plans/*` 历史产物来“补做”证据；若要正式带上新字段，只能等下次正式重导自然生成。
        - 不允许把 Step C 的局部 shadow 结论包装成系统级赚钱证明；正式删字段前，仍必须回到 `offline_eval / promotion_evidence / profit_path_diagnostics`。
    - Step C 系统级复核执行卡（正式删除前固定口径，2026-04-20，北京时间）
      - 我们想做什么（目标）
        - 给 `readonly_candidate_for_rl` 字段从“删除候选讨论”进入“正式删除”的最后一关，固定一张只读复核卡。
      - 为什么要做（贴近炒股赚钱）
        - RL 减负的目的不是为了少传几个字段，而是让系统职责更清楚、交易更稳；如果删除字段后收益质量、回撤、换手或执行归因变差，就说明替代承担方还没接稳，不能为了“看起来减负”牺牲真实赚钱能力。
      - 做完如何判断有没有用（验收）
        - 后续任何删除申请都必须按这张卡逐项填证据；若证据缺失或冲突，只能继续保留 shadow / 讨论状态，不得正式删字段。
      - 适用字段
        - `selection_scores_raw`
        - `effective_scores`
        - `ranked_symbols`
      - 固定输入
        - 申请字段：本轮只允许填 1 个字段，禁止一次删多项。
        - 局部证据：`rl_serving_summary.step_c_shadow_summary`，必须能回答 `row_contract_stable / projection_stable / action_counts_stable / seat_action_mode_counts_stable / local_shadow_passed / attribution_hint`。
        - 边界证据：`rl_serving_summary.portfolio_context_guard`，必须确认 `portfolio_context` 仍只保留 `seat_state_snapshot`。
        - 系统级证据：只读引用现有正式 SSOT：`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/promotion_evidence_last.json`、`runtime_data/profit_path_diagnostics_last.json`。
      - 固定看板指标
        - `offline_eval`：至少看扣费后总收益、最大回撤、换手、费用、交易次数、胜率、profit_factor；不允许只看收益不看风险。
        - `promotion_evidence`：不得出现明确暂停、延后、反对晋级或要求人工阻断的结论。
        - `profit_path_diagnostics`：不得新增明显的上游选股损耗、posterior 仓位损耗、Team Gate 损耗或执行约束损耗。
        - `TradingPlanPage`：必须能继续看到 `RL 输入边界护栏` 与 `Step C 局部 shadow 验收`，否则说明可解释链断了。
      - 通过条件
        - 局部 shadow 通过，且差异能归因；
        - 系统级收益质量没有明显恶化；
        - 最大回撤没有明显恶化；
        - 换手、费用、交易次数没有出现“靠更频繁交易换表面收益”的异常；
        - `promotion_evidence / profit_path_diagnostics` 没有给出相反证据；
        - 回滚方式明确：一键回到“RL 输入不变，只保留回灌边界审计结果”。
      - 停止条件
        - 任一正式 SSOT 缺失或过期，停止正式删除，只保留候选讨论。
        - 指标互相冲突，停止正式删除，先做跨层归因。
        - 需要重算第二套 `offline_eval / promotion_evidence / profit_path_diagnostics` 才能解释结论，停止正式删除。
        - 上一条不包括“局部 shadow 已证明 `difference_symbol_count>0` 且 `unexpected_difference_symbol_count=0` 后，按固定隔离目录重放 `candidate_lane` 的审批专用隔离证据”；这类隔离证据只允许服务当前字段审批，不得覆盖正式 latest。
        - 需要覆盖正式 `reports/trader_plans/*` 历史产物才能补证据，停止正式删除。
      - 当前状态
        - `ready_for_deletion_discussion = yes`
        - `ready_for_formal_deletion = no`
        - 当前还没有任何一个 `readonly_candidate_for_rl` 字段完成这张系统级复核卡，因此仍不得正式删字段。
    - `selection_scores_raw` 同窗口系统级复核模板（第一条样板，待执行，2026-04-20，北京时间）
      - 我们想做什么（目标）
        - 先把最轻的一项 `selection_scores_raw` 做成可照抄的系统级复核模板；当前只定义模板，不正式删除字段。
      - 为什么先选它（贴近炒股赚钱）
        - 这项当前更像“原始分数说明”，局部 shadow 已显示 `difference_symbol_count=0`，比 `effective_scores / ranked_symbols` 更适合做第一条低风险样板；如果连它的系统级证据都说不清，后面更重的字段更不能动。
      - 做完如何判断有没有用（验收）
        - 后续执行时，只要按这张模板填完，就能清楚回答：删掉 `selection_scores_raw` 会不会改变正式信号/订单、会不会让赚钱证据变差、是否仍能回滚。
      - 固定实验名
        - `step_c_selection_scores_raw_system_review_v1`
      - 固定复核窗口
        - 必须使用同一批 `plan_inputs`、同一组 incumbent RL 模型、同一套 selector 输出、同一套 Team Gate / posterior / order builder / offline_eval 口径。
        - 推荐先复用最近已经完成局部 smoke 的窗口：`2026-04-17`；若正式证据新鲜度不足，再选最近一个同时具备正式 `offline_eval / promotion_evidence / profit_path_diagnostics` 的窗口。
      - 固定两条 lane
        - `baseline_lane`：正式默认输入，不删 `selection_scores_raw`，只读现有正式 SSOT。
        - `candidate_lane`：只在隔离目录里模拟“RL 不依赖 `selection_scores_raw`”，不得覆盖正式 `reports/trader_plans/*`、不得写入官方账本、不得替换正式 latest。
      - 局部先验条件
        - 必须先读到 `rl_serving_summary.portfolio_context_guard.policy=seat_state_snapshot_only_v1`。
        - 必须先读到 `rl_serving_summary.step_c_shadow_summary.field_under_test=selection_scores_raw`。
        - 必须满足 `local_shadow_passed=true`、`row_contract_stable=true`、`projection_stable=true`、`action_counts_stable=true`、`seat_action_mode_counts_stable=true`。
        - 若 `difference_symbol_count=0`，说明正式信号/订单预计不会变化；此时系统级复核可以先复用同窗口现有正式 SSOT 做“不变性确认”，不强制重跑一套隔离 offline_eval。
        - 若 `difference_symbol_count>0`，必须进入隔离生产对齐回放，再生成隔离 `offline_eval / promotion_evidence / profit_path_diagnostics` 对照；仍不得覆盖正式 latest。
      - 系统级读数表（执行时逐项填写）
        - `offline_eval.window_end`
        - `offline_eval.candidate.total_return`
        - `offline_eval.candidate.max_drawdown`
        - `offline_eval.execution_diagnostics.cost.turnover`
        - `offline_eval.execution_diagnostics.cost.fees_total`
        - `offline_eval.candidate.trade_count`
        - `offline_eval.candidate.win_rate`
        - `offline_eval.candidate.profit_factor`
        - `promotion_evidence.final_decision_or_status`
        - `profit_path_diagnostics.aggregate.upstream_selection_loss`
        - `profit_path_diagnostics.aggregate.posterior_sizing_loss`
        - `profit_path_diagnostics.aggregate.team_gate_loss`
        - `profit_path_diagnostics.aggregate.execution_constraint_loss`
      - 通过判定
        - `candidate_lane` 与 `baseline_lane` 正式 signals/orders 无变化，或变化能被隔离回放解释清楚。
        - `offline_eval` 没有显示收益质量、最大回撤、换手、费用、交易次数明显恶化。
        - `promotion_evidence` 没有给出暂停、延后、反对晋级或人工阻断。
        - `profit_path_diagnostics` 没有新增明显损耗层。
        - UI 读板仍能看到 `RL 输入边界护栏` 与 `Step C 局部 shadow 验收`。
      - 输出结论格式（固定）
        - `field=selection_scores_raw`
        - `system_review_status=pending | passed | failed | blocked`
        - `ready_for_formal_deletion=yes | no`
        - `blocking_reason`
        - `evidence_refs`
        - `rollback_plan=restore_rl_input_unchanged_keep_audit_only`
      - 当前状态
        - `system_review_status=blocked`
        - `ready_for_formal_deletion=no`
        - 本次只读复核结论（2026-04-20，北京时间）
          - 局部先验：通过。`runtime_data/test/step_c_readout_smoke/selection_scores_raw/2026-04-17/trading_plan_default.json` 中 4 个 trader 都有 `field_under_test=selection_scores_raw`、`local_shadow_passed=true`、`row_contract_stable=true`、`projection_stable=true`、`action_counts_stable=true`、`seat_action_mode_counts_stable=true`、`difference_symbol_count=0`、`attribution_hint=selection_scores_raw_only_affects_diagnostics`。
          - 当前正式证据：已补齐。`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/promotion_evidence_last.json`、`runtime_data/profit_path_diagnostics_last.json` 已在 `2026-04-20` 通过正式单窗口回放链刷新到 `window_end=2026-04-17`。
          - `offline_eval` 当前事实：已包含 `default + stable + trend + opportunistic + explorer` 的 `5/20/60` 窗口结果。
          - `promotion_evidence` 当前事实：`recommendation.decision=propose_pause_and_investigate`、`status=pending_review`、`reason=paper_trading_feedback_insufficient_days`。
          - `profit_path_diagnostics` 当前事实：
            - `upstream_selection_loss.status=ready`，且 `team_minus_equal_weight_total_return=-0.004146`；
            - `team_gate_loss.status=ready`，当前窗口未看到团队调权更差；
            - `posterior_sizing_loss.status=needs_execution_followup`，仍需保守解读执行层稀释。
          - 不采用替代证据：`runtime_data/reset_archives/*` 与 `runtime_data/*_history/*` 可以辅助追溯，但不能替代当前 latest 正式 SSOT 来批准删除。
          - 当前结论：`system_review_status=blocked`，`ready_for_formal_deletion=no`。
          - 更准确的人话：
            - `selection_scores_raw` 本身看起来已经很轻，去掉它预计不会改变正式 signals/orders；
            - 但当前项目级正式证据还没有进入“可以放心动正式删除”的状态：晋级证据仍是 `pending_review`，赚钱诊断还明确显示 team 相对等权在吃利润，所以这一步不能先走。
          - 下一步允许动作：
            - 保留“`selection_scores_raw` 是最优先删除候选”的讨论结论；
            - 等 `promotion_evidence` 不再是 `pending_review`，且 `profit_path_diagnostics` 不再给出当前这组明显阻断后，再重跑本复核卡；
            - 在此之前只保留候选讨论与 shadow 证据，不正式删除字段。
    - `effective_scores` 同窗口系统级复核模板（第二条样板，待执行，2026-04-20，北京时间）
      - 我们想做什么（目标）
        - 把第二优先字段 `effective_scores` 也纳入同一张 Step C 固定复核卡；当前仍只定义模板与只读结论，不正式删除字段。
      - 为什么现在补它（贴近炒股赚钱）
        - `effective_scores` 比 `selection_scores_raw` 更接近正式强弱分数；如果不先把它“允许变什么、不允许变什么”写清，后面很容易把解释层波动误判成交易骨架被带坏，导致 RL 减负走偏。
      - 做完如何判断有没有用（验收）
        - 后续任何人只要按这张模板执行，就能回答 3 个问题：`effective_scores` 被拿掉后，变化是否仍只落在后处理强弱层；是否需要固定隔离回放；以及正式删除当前为什么还不能批。
      - 固定实验名
        - `step_c_effective_scores_system_review_v1`
      - 固定复核窗口
        - 必须使用同一批 `plan_inputs`、同一组 incumbent RL 模型、同一套 selector 输出、同一套 Team Gate / posterior / order builder / offline_eval 口径。
        - 当前优先复用已完成局部 smoke 的窗口：`2026-04-17`；若后续正式证据刷新到更近窗口，允许同卡换窗，但不得改口径。
      - 固定两条 lane
        - `baseline_lane`：正式默认输入，不删 `effective_scores`，只读现有正式 SSOT。
        - `candidate_lane`：只在固定隔离目录里模拟“RL 不依赖 `effective_scores`”；若需要系统级审批专用隔离证据，只允许写隔离目录，不得覆盖正式 `reports/trader_plans/*`、不得写入官方账本、不得替换正式 latest。
      - 局部先验条件
        - 必须先读到 `rl_serving_summary.portfolio_context_guard.policy=seat_state_snapshot_only_v1`。
        - 必须先读到 `rl_serving_summary.step_c_shadow_summary.field_under_test=effective_scores`。
        - 必须满足 `local_shadow_passed=true`、`row_contract_stable=true`、`projection_stable=true`、`action_counts_stable=true`、`seat_action_mode_counts_stable=true`。
        - 差异只允许落在 `confidence / raw_strength / effective_selection_score`；这是当前 `zservices/training/rl_serving_runtime.py` 写死的允许差异字段，超出即不合格。
        - 若 `unexpected_difference_symbol_count>0`，直接判失败，先做根因复核，不进入正式删除讨论。
        - 若 `difference_symbol_count>0` 且 `unexpected_difference_symbol_count=0`，说明差异仍在允许归因范围内；此时不能只复用正式 latest 做批准，必须按固定隔离目录补一套 `candidate_lane` 审批专用回放证据。
      - 系统级读数表（执行时逐项填写）
        - `offline_eval.window_end`
        - `offline_eval.candidate.total_return`
        - `offline_eval.candidate.max_drawdown`
        - `offline_eval.execution_diagnostics.cost.turnover`
        - `offline_eval.execution_diagnostics.cost.fees_total`
        - `offline_eval.candidate.trade_count`
        - `offline_eval.candidate.win_rate`
        - `offline_eval.candidate.profit_factor`
        - `promotion_evidence.final_decision_or_status`
        - `profit_path_diagnostics.aggregate.upstream_selection_loss`
        - `profit_path_diagnostics.aggregate.posterior_sizing_loss`
        - `profit_path_diagnostics.aggregate.team_gate_loss`
        - `profit_path_diagnostics.aggregate.execution_constraint_loss`
      - 通过判定
        - `candidate_lane` 与 `baseline_lane` 的差异仍只落在后处理强弱层，不得把 `target_position / action_hint / projection` 这类交易骨架带坏。
        - 审批专用隔离 `offline_eval` 没有显示收益质量、最大回撤、换手、费用、交易次数明显恶化。
        - 审批专用隔离 `promotion_evidence` 没有给出暂停、延后、反对晋级或人工阻断。
        - 审批专用隔离 `profit_path_diagnostics` 没有新增明显损耗层。
        - UI 读板仍能看到 `RL 输入边界护栏` 与 `Step C 局部 shadow 验收`。
      - 输出结论格式（固定）
        - `field=effective_scores`
        - `system_review_status=pending | passed | failed | blocked`
        - `ready_for_formal_deletion=yes | no`
        - `blocking_reason`
        - `evidence_refs`
        - `rollback_plan=restore_rl_input_unchanged_keep_audit_only`
      - 当前状态
        - `system_review_status=blocked`
        - `ready_for_formal_deletion=no`
        - 本次只读复核结论（2026-04-20，北京时间）
          - 局部先验：通过。`runtime_data/test/step_c_readout_smoke/effective_scores/2026-04-17/trading_plan_default.json` 中 4 个 trader 都有 `field_under_test=effective_scores`、`local_shadow_passed=true`、`row_contract_stable=true`、`projection_stable=true`、`action_counts_stable=true`、`seat_action_mode_counts_stable=true`、`difference_symbol_count=8`、`allowed_difference_symbol_count=8`、`unexpected_difference_symbol_count=0`、`attribution_hint=effective_scores_affects_post_processing_only`。
          - 当前局部差异解释：差异只允许落在 `confidence / raw_strength / effective_selection_score`，因此现结论不是“完全没变”，而是“正式交易骨架没变，变化仍停留在后处理强弱层”。
          - 当前正式证据：`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/promotion_evidence_last.json`、`runtime_data/profit_path_diagnostics_last.json` 已在 `2026-04-20` 刷新到 `window_end=2026-04-17`，但这些 latest 仍是正式 baseline，不是 `candidate_lane` 审批专用隔离证据。
          - `promotion_evidence` 当前事实：`recommendation.decision=propose_pause_and_investigate`、`status=pending_review`、`reason=paper_trading_feedback_insufficient_days`。
          - `profit_path_diagnostics` 当前事实：
            - `upstream_selection_loss.status=ready`，且 `team_minus_equal_weight_total_return=-0.004146`；
            - `team_gate_loss.status=ready`；
            - `posterior_sizing_loss.status=needs_execution_followup`。
          - 当前阻断不是 1 个，而是 2 个：
            - 阻断 1：当前项目级正式证据本身还没进入“可以放心动正式删除”的状态；
            - 阻断 2：`effective_scores` 的 `difference_symbol_count>0`，按固定口径必须先补 `candidate_lane` 审批专用隔离回放，不能直接拿正式 latest 批删除。
          - 当前结论：`system_review_status=blocked`，`ready_for_formal_deletion=no`。
          - 更准确的人话：
            - `effective_scores` 现在看起来已经不是“决定 RL 骨架动作”的那层输入，更像是后处理强弱说明；
            - 但它还比 `selection_scores_raw` 更重，因为去掉它后确实会改 `confidence / raw_strength / effective_selection_score` 这些正式输出解释字段，所以必须多走一步固定隔离回放审批，不能直接删。
          - 下一步允许动作：
            - 保留“`effective_scores` 是第二优先删除候选”的讨论结论；
            - 先等待正式 latest 不再被 `pending_review` 和当前损耗信号阻断；
            - 条件满足后，再按固定隔离目录补 `candidate_lane` 审批专用回放，而不是临时新造第二套 compare 口径；
            - 在此之前只保留候选讨论与 shadow 证据，不正式删除字段。
    - `ranked_symbols` 同窗口系统级复核模板（第三条样板，待执行，2026-04-20，北京时间）
      - 我们想做什么（目标）
        - 把第三优先字段 `ranked_symbols` 也纳入同一张 Step C 固定复核卡；当前仍只定义模板与只读结论，不正式删除字段。
      - 为什么最后补它（贴近炒股赚钱）
        - `ranked_symbols` 是“候选股票顺序”的直接表达，比 `selection_scores_raw / effective_scores` 更接近 RL 看到的题目顺序；如果未来直接删错，最坏结果是 RL 看到的候选集合或排序变形，导致买票意图和正式选股逻辑脱节。
      - 做完如何判断有没有用（验收）
        - 后续任何人只要按这张模板执行，就能判断：用确定性替代顺序后，候选仍有票可看、投影仍稳定、交易动作骨架没有被带坏，并且正式赚钱证据没有反对。
      - 固定实验名
        - `step_c_ranked_symbols_system_review_v1`
      - 固定复核窗口
        - 必须使用同一批 `plan_inputs`、同一组 incumbent RL 模型、同一套 selector 输出、同一套 Team Gate / posterior / order builder / offline_eval 口径。
        - 当前优先复用已完成局部 smoke 的窗口：`2026-04-17`；若后续正式证据刷新到更近窗口，允许同卡换窗，但不得改口径。
      - 固定两条 lane
        - `baseline_lane`：正式默认输入，保留原始 `ranked_symbols`，只读现有正式 SSOT。
        - `candidate_lane`：只在固定隔离目录里模拟“RL 不直接依赖原始 `ranked_symbols`”，替代顺序必须固定为 `effective_scores → selection_scores_raw → symbol`；不得置空候选池、不得覆盖正式 `reports/trader_plans/*`、不得写入官方账本、不得替换正式 latest。
      - 局部先验条件
        - 必须先读到 `rl_serving_summary.portfolio_context_guard.policy=seat_state_snapshot_only_v1`。
        - 必须先读到 `rl_serving_summary.step_c_shadow_summary.field_under_test=ranked_symbols`。
        - 必须读到 `shadow_ranked_symbols_source=effective_scores_then_selection_scores_raw_then_symbol`。
        - 必须满足 `local_shadow_passed=true`、`row_contract_stable=true`、`projection_stable=true`、`action_counts_stable=true`、`seat_action_mode_counts_stable=true`。
        - 必须确认没有把“有票可看”打成 `no_active_symbols_for_rl_serving`。
        - 若 `projection_stable=false` 或 `seat_action_mode_counts_stable=false`，直接判失败，先做根因复核，不进入正式删除讨论。
        - 若 `difference_symbol_count>0`，必须进入固定隔离目录的 `candidate_lane` 审批专用回放；若 `difference_symbol_count=0`，可以先复用同窗口现有正式 SSOT 做“不变性确认”，但仍不得跳过 `promotion_evidence / profit_path_diagnostics`。
      - 系统级读数表（执行时逐项填写）
        - `offline_eval.window_end`
        - `offline_eval.candidate.total_return`
        - `offline_eval.candidate.max_drawdown`
        - `offline_eval.execution_diagnostics.cost.turnover`
        - `offline_eval.execution_diagnostics.cost.fees_total`
        - `offline_eval.candidate.trade_count`
        - `offline_eval.candidate.win_rate`
        - `offline_eval.candidate.profit_factor`
        - `promotion_evidence.final_decision_or_status`
        - `profit_path_diagnostics.aggregate.upstream_selection_loss`
        - `profit_path_diagnostics.aggregate.posterior_sizing_loss`
        - `profit_path_diagnostics.aggregate.team_gate_loss`
        - `profit_path_diagnostics.aggregate.execution_constraint_loss`
      - 通过判定
        - 确定性替代顺序没有让候选池变空、没有改变正式 `target_position / action_hint / projection` 骨架。
        - `offline_eval` 没有显示收益质量、最大回撤、换手、费用、交易次数明显恶化。
        - `promotion_evidence` 没有给出暂停、延后、反对晋级或人工阻断。
        - `profit_path_diagnostics` 没有新增明显损耗层。
        - UI 读板仍能看到 `RL 输入边界护栏` 与 `Step C 局部 shadow 验收`。
      - 输出结论格式（固定）
        - `field=ranked_symbols`
        - `system_review_status=pending | passed | failed | blocked`
        - `ready_for_formal_deletion=yes | no`
        - `blocking_reason`
        - `evidence_refs`
        - `rollback_plan=restore_rl_input_unchanged_keep_audit_only`
      - 当前状态
        - `system_review_status=blocked`
        - `ready_for_formal_deletion=no`
        - 本次只读复核结论（2026-04-20，北京时间）
          - 局部先验：通过。`runtime_data/test/step_c_readout_smoke/ranked_symbols/2026-04-17/trading_plan_default.json` 中 4 个 trader 都有 `field_under_test=ranked_symbols`、`local_shadow_passed=true`、`row_contract_stable=true`、`projection_stable=true`、`action_counts_stable=true`、`seat_action_mode_counts_stable=true`、`difference_symbol_count=0`、`shadow_ranked_symbols_source=effective_scores_then_selection_scores_raw_then_symbol`、`attribution_hint=ranked_symbols_replaced_by_deterministic_shadow_order`，即归因固定为 `ranked_symbols_replaced_by_deterministic_shadow_order`。
          - 当前局部差异解释：按 `effective_scores → selection_scores_raw → symbol` 的确定性替代顺序，当前窗口没有改变正式 signals/orders 骨架；但这不等于“候选顺序字段已经可以随便删”，因为未来窗口的候选分布可能不同。
          - 当前正式证据：`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/promotion_evidence_last.json`、`runtime_data/profit_path_diagnostics_last.json` 已在 `2026-04-20` 刷新到 `window_end=2026-04-17`。
          - `promotion_evidence` 当前事实：`recommendation.decision=propose_pause_and_investigate`、`status=pending_review`、`reason=paper_trading_feedback_insufficient_days`。
          - `profit_path_diagnostics` 当前事实：
            - `upstream_selection_loss.status=ready`，且 `team_minus_equal_weight_total_return=-0.004146`；
            - `team_gate_loss.status=ready`；
            - `posterior_sizing_loss.status=needs_execution_followup`。
          - 当前阻断：
            - 局部先验虽然通过且 `difference_symbol_count=0`，但当前项目级正式证据仍未进入“可以放心动正式删除”的状态；
            - `ranked_symbols` 是候选顺序层，比前两项更接近 RL 看到的题目，因此即使本窗口零差异，也必须保持第三优先，不能越过前两项先删。
          - 当前结论：`system_review_status=blocked`，`ready_for_formal_deletion=no`。
          - 更准确的人话：
            - 当前看，用确定性替代顺序接住 `ranked_symbols` 这件事没有把交易动作骨架搞乱；
            - 但它是 3 条候选里最贴近“RL 看哪些股票、按什么顺序看”的字段，必须等项目级证据更健康、并且前两条更轻字段先走完审批后，才适合讨论正式删除。
          - 下一步允许动作：
            - 保留“`ranked_symbols` 是第三优先删除候选”的讨论结论；
            - 在 `selection_scores_raw / effective_scores` 未取得正式删除准入前，不建议提前推进它的正式删除；
            - 在此之前只保留候选讨论与 shadow 证据，不正式删除字段。
    - 当前验收重点：`row_contract_stable / projection_stable / action_counts_stable / seat_action_mode_counts_stable / local_shadow_passed`。
    - 当前根因复核结论（2026-04-19 晚间，北京时间）：`selection_scores_raw` 的 shadow 差异，主因不是字段本身影响了 RL 目标仓位，而是 `predict_trader_rl_target_rows(...)` 在 serving 过程中会给传入的 `symbol_to_df` DataFrame 原地补列（如 `market_environment_code / gap_up_freq_20d` 等），导致 baseline 用的是“原始输入”，shadow 第二次调用吃到的是“已被补列后的脏输入”。人话：不是这项字段真的让 RL 想法变了，而是两次比较时喂给 RL 的材料已经不是同一份。
    - 当前修法（2026-04-19 晚间，北京时间）：正式 serving 入口已改成先隔离复制 `symbol_to_df`，确保每次调用都基于干净 DataFrame；后续 Step C 的局部 shadow 先按这条口径继续推进，不再把这种共享状态污染误判成字段影响。
    - 当前新增最小实现（2026-04-19 晚间，北京时间）：`effective_scores` 已接入同一条 Step C shadow 主线；这项字段当前允许“只影响后处理强弱字段（如 `confidence / raw_strength / effective_selection_score`）”，但不允许把 `target_position / action_hint / projection` 这类骨架字段带坏。人话：这次不是要求去掉 `effective_scores` 后一点变化都没有，而是要求变化只出现在“解释强弱”这一层，不能把正式交易骨架搞乱。
    - 当前新增最小实现（2026-04-19 夜间，北京时间）：`ranked_symbols` 已接入同一条 Step C shadow 主线；但这项字段不做“直接置空”，而是改用确定性的替代候选顺序（`effective_scores → selection_scores_raw → symbol`）进入局部 shadow。验收重点固定看：`projection` 是否稳定、有没有把“有票可看”打成 `no_active_symbols_for_rl_serving`、以及差异是否仍可归因。人话：这一步不是要直接删掉候选池顺序，而是先验证“更窄、更稳定的候选替代方式能不能接住这部分职责”。
    - 当前真实 Docker smoke（2026-04-19 夜间，北京时间，`scheduler_iofast`）：复用 `reports/trader_plans/2026-04-17` 的正式 `plan_inputs`，只打开 `rl_serving_readonly_candidate_shadow_field=ranked_symbols`，4 个 trader（`stable / trend / opportunistic / explorer`）全部得到 `local_shadow_passed=true`，并且 `row_contract_stable / projection_stable / action_counts_stable / seat_action_mode_counts_stable` 全部为 `true`。人话：这说明按当前正式股票池和正式 RL 模型，`ranked_symbols` 这项输入先换成“稳定替代顺序”后，主交易链没有被带坏。
    - 人话：先看“去掉这个字段可见性后，正式信号有没有乱、投影有没有坏、差距是否能归因”；不是拿这一步单独去比谁更赚钱。

- Step D：最后才做 RL 专项收口与训练适配
  - 目标：
    - 当上游、中游、调权、仓位解释都更稳定后，再决定 RL 是否要进一步缩回“局部目标仓位意图 / 已持仓微调 / trader 内局部动作”。
  - 当前允许做的事：
    - 影子回放；
    - `reward_candidate` 研究；
    - `ent_coef / turnover_penalty_coef / 动作边界` 等专项评估。
  - 当前不允许做的事：
    - 在还没证明替代层稳定前，直接把 reward 当成主要修法；
    - 把最终项目裁决结果改头换面喂回 RL。
  - 正式推进前必须看：
    - `offline_eval`
    - `promotion_evidence`
    - 收益质量 / 回撤 / 换手 / 稳定性

- 每一步的固定停止条件（防止越改越乱）
  - 任一步若出现以下任一情况，必须先停，不继续减负：
    - 正式收益证据明显变差；
    - 回撤明显变差；
    - 换手明显升高但收益没有同步改善；
    - 新模块解释不清，无法说清谁在负责什么；
    - 需要一次跨两层以上同时改动才能“看起来成立”。

- 每一步的固定回滚原则
  - Step B 出问题：
    - 回滚到“替代模块只留 diagnostics / shadow，不影响正式链”。
  - Step C 出问题：
    - 回滚到“RL 输入不变，只保留回灌边界审计结果”。
  - Step D 出问题：
    - 回滚到“现有 RL incumbent basket serving + 现有正式 reward / observation / serving 契约”。

- 当前最省心的实施判断
  - 现在最适合的位置是：
    - Step A 已完成；
    - Step B 部分完成，其中 `style_fit` 已进入正式小权重排序，`held_action_score` 仍在 shadow；
    - Step C 只完成了边界与准入门槛，还没有正式开始改 `RL observation / serving`；
    - Step D 仍是后置研究，不应提前。
  - 人话：
    - 现在不是“赶紧去砍 RL 输入”，而是“先确认外面的接手模块真的站稳了，再决定 RL 还能少管哪些事”。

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
    - `style_fit`：是；当前已按监督式来源门禁小权重进入正式 `LGBMRanker` 排序主分，同时保留 `style_fit_shadow_report` 与 diagnostics 解释链；
    - `held_action_score`：否；当前仍只做影子解释与读板，不进入正式持仓裁决。
  - RL 是否只读参考：
    - 允许；这是当前最典型的“项目先用、RL 可只读参考”的第二类字段。
  - 禁止回灌原因：
    - 当前仍不能把这层的最终业务结论直接喂给 RL 学“系统已经裁好的答案”；
    - `style_fit` 虽已进入正式小权重排序，但它服务的是项目正式选股，不代表可以把最终混分结果反向当成 RL 训练真值；
    - `held_action_score` 仍属中间证据，更不能越过契约直接变成 RL 标签或正式持仓裁决。
  - 当前状态：
    - 部分落地；
    - `style_fit` 已从“只读影子”推进到“监督式小权重正式排序 + 影子读板并存”；当前正式排序以 `score_lgbm_raw / score_lgbm_percentile / score_style_fit / score_final` 留痕，缺监督式证据时只回退纯 LGBM；
    - `held_action_score` 已完成最小 shadow 契约、固定输出 `runtime_data/tmp/held_action_score_report_last.json`、计划落盘后 best-effort 自动刷新，并已同步到 `review_case_pack / review_memory / profit_path_diagnostics` 的解释层；
    - 当前仍不得把 `held_action_score`、最终 `style_fit` 混分结果、Team Gate 正式权重或最终持仓裁决回灌成 RL 训练标签。
  - 工作状态：
    - 当前归类：`部分直用 + 部分影子，禁止夸大为已正式接管 RL 职责`
    - Stage B 收口提醒（2026-04-20，北京时间）：
      - `style_fit` 算“已接稳的正式辅助排序职责”；
      - `held_action_score` 算“影子中的持仓解释职责”；
      - 这两项合起来仍不能写成“Stage B 已把 RL 职责整体接走”。
    - 实施前核对：
      - 先核对这次改动是“影子评分/解释字段”，还是“正式主排序/正式执行字段”；
      - 若涉及正式排序或正式持仓裁决，必须先补最小契约与 Docker 回归；
      - 未核对前，不允许把 `style_fit / held_action_score` 写成“已正式接管 RL 职责”。
    - 验收锚点：
      - `fix-rl-3.md` 的 `style_fit` 影子实验段
      - `cloud_review / review_case_pack / review_memory / evaluation_asset_manifest / profit_path_diagnostics`
      - 后续最小契约测试
  - 回滚条件：
    - 若 `style_fit` 正式混分后不能改善正式赚钱证据、或引入明显副作用，则回退到“纯 LGBM 正式排序 + 保留监督式影子读板”状态；`held_action_score` 若证据不足，则继续停留在只读 shadow。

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
  - 阶段 6 当前完成的是“迁移动线、边界和禁止回灌规则”；不能把它误读成“RL observation / serving 已整体完成减负”；
  - 当前更准确的现状是：部分职责已由上游/中游模块承担或增强，但 RL 仍保留局部动作与 held 相关核心职责。
  - 当前最省心的推进顺序仍是：
    - 先把上游候选与角色身份做实；
    - 再继续增强 `held_action_score` 影子证据，并按正式口径继续验证 `style_fit` 小权重混分是否持续有益；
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

- 当前阶段状态（防误读）
  - `[已完成-门槛/契约]` `rl_closure_readiness`、影子读板入口、G 类保护边界已落盘。
  - `[未完成-正式收口]` 还没有形成“RL 可以正式进一步缩责”的影子回放结论，更没有进入默认 reward / observation / serving 变更。
  - 人话：第 7 阶段现在是“准备好什么时候可以评估 RL 收口”，不是“已经把 RL 收口做完了”。
  - 最新只读复核（2026-04-20，北京时间）
    - 读取证据：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::rl_closure_readiness`。
    - 当前读数：`status=not_ready`，`formal_mainline_change_allowed=false`，`reason=upstream_or_posterior_or_behavior_evidence_not_ready`，`rl_feedback_policy=readonly_shadow_only`。
    - 同窗口正式证据：`runtime_data/trading_plan_offline_eval_last.json` 与 `runtime_data/profit_path_diagnostics_last.json` 已刷新到 `window_end=2026-04-17`；`runtime_data/promotion_evidence_last.json` 仍是 `recommendation.status=pending_review`、`recommendation.decision=propose_pause_and_investigate`、`reason=paper_trading_feedback_insufficient_days`；`profit_path_diagnostics` 仍显示 `team_minus_equal_weight_total_return=-0.004146`。
    - 当前结论：阶段 7 不具备进入正式缩责、reward 调整、observation 调整、serving 默认输入变更的条件。
    - 允许动作：只允许更新读板状态、保留只读 shadow 证据、等上游股票池 / trader 差异 / posterior / Team Gate / seat 约束解释和系统级赚钱证据变健康后再重开。
    - 禁止动作：不得因为阶段 6 的局部 shadow 通过，就直接把阶段 7 当成“RL 可以缩责”；不得新开第二套 RL 评分、第二套 promotion evidence 或第二套 profit path 口径。

- 验收方式
  - 验收分级：影子读板按 C/G 类；reward / 超参专项按 G 类；若要宣称更赚钱，必须补 D/E 类正式证据。
  - 形成“继续维持 / 局部收口 / 明确不收口”的证据结论；
  - 若进入 reward / 超参专项，必须能单独归因；
  - 不误切正式主链。
  - reward / `turnover_penalty` / 动作边界变化必须说明训练在鼓励什么、正式考核在奖励什么、业务真正想要什么。
  - 训练成绩只能作为研究证据；是否值得正式推进，必须看 `offline_eval / promotion_evidence` 是否改善收益质量、回撤、换手和稳定性。
  - 若正式赚钱证据不足，RL 专项只能保留为 shadow 读板或研究报告，不进入正式训练默认配置。

- 工作项
  - `[已完成]` 定义 RL 收口准入门槛
    - 当前落地：`runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::rl_closure_readiness`，固定必须先满足上游股票池、trader 差异、posterior / Team Gate / seat 约束解释、影子回放等前置条件。
  - `[已完成]` 先做影子读板与回放，不改正式主脑
    - 当前状态：已先做 `rl_closure_readiness` 读板契约；正式 `RL incumbent basket serving` 不变。下一步若进入影子回放，需要单独按 C/G 类验收立项。
    - 当前新增（2026-04-19 夜间，北京时间）：`rl_closure_readiness` 已同步进入 `formal_evidence_summary.rl_closure_readiness`，`cloud_review` 和后续 AI 读板时可以直接看见“RL 主脑当前是否允许继续动、为什么不允许、下一步差什么”；仍只作门槛说明，不包装成赚钱证据。
    - 当前补刷验证（2026-04-19 夜间，北京时间，`scheduler_iofast`）：已按正式链补齐 `runtime_data/review/review_case_pack_last.json`、`runtime_data/review/review_memory_last.json`、`runtime_data/review/strategy_quality_last.json`，随后重新执行 `python tools/diagnostics/build_cloud_review_payload.py --input-root runtime_data --output-root runtime_data/test` 得到 `status=ok`。当前 `runtime_data/test/review/cloud_review_payload_last.json` 已能读到 `formal_evidence_summary.rl_closure_readiness`，并带上 `review_case_pack / review_memory / strategy_quality / fix_jiaqiang_stage1_rootcause` 这条正式证据链。人话：现在不是 payload 缺件，而是门槛链已经能被 AI 正式读到，只是 `rl_closure_readiness.status` 仍是 `not_ready`，说明 RL 主脑暂时还不该乱动。
    - 当前只读复核（2026-04-20，北京时间）：`rl_closure_readiness.status=not_ready`，`formal_mainline_change_allowed=false`，`rl_feedback_policy=readonly_shadow_only`；正式 evidence 仍有 `pending_review / propose_pause_and_investigate / team_minus_equal_weight_total_return=-0.004146`，因此本工作项只能保持“影子读板入口完成”，不能升级为“正式收口完成”。
  - `[已完成]` 仅在阶段 6 迁移动线稳定后，再评估 reward / 超参是否要专项立项
    - 当前结论：未满足专项立项门槛，reward / 超参继续延后，避免把上游选股、posterior、Team Gate 与 RL 训练原因混在一起。
  - `[已完成]` 若专项立项，优先评估 reward 结构、`ent_coef`、`turnover_penalty_coef`、动作边界
    - 当前边界：这些只写入准入门槛，不进入默认训练配置。
  - `[已完成]` 用 RL 主链测试保护“不误切正式主链”
    - 当前验证：阶段 1 根因读板与执行卡测试锁定 `formal_mainline_change_allowed=false`；后续若动 RL observation / reward / serving，仍必须追加 RL 主链专项测试。

### 8.9 阶段 8：延后候选池复核（主方案完成后再决定）

- 业务目标
  - 把高价值但当前不宜直接开工的想法集中管理，避免后续谁想到概念就单独开坑。

- 为什么要单列
  - 这些方向不是没价值，而是当前缺前置条件或容易与现有主链冲突。

- 验收方式
  - 验收分级：延后项复核按 A/B 类；若某项申请进入正式执行或正式配置，先回到对应阶段按 D/E/F 类重立项。
  - 每个延后项都明确“进入条件 / 不进入原因 / 下一次复核时间点”。
  - `scarcity / crowding / replacement / Bandit / execution intelligence` 只能先写研究证据和进入条件，不得绕过 `seat_budget / reentry / promotion_evidence` 直接变成正式门禁。

- 工作项
  - `[已完成]` 复核 `scarcity_value_score` 是否有真实 alpha
    - 当前结论：证据不足，正式接入继续延后；进入条件已写入 `deferred_candidate_review`。
  - `[已完成]` 复核 `replacement_advantage_score` 与现有执行门禁的关系
    - 当前结论：与 `reentry governance / seat_budget / order builder` 高度重叠，不能新增第二 replacement gate；仅保留未来只读机会成本报告入口。
  - `[已完成]` 复核 Bandit shadow 是否仍有必要
    - 当前结论：继续延后；先把现有 Team Gate `off|shadow|apply` compare 做厚。
  - `[已完成]` 复核模仿学习准入条件是否满足
    - 当前结论：老师动作样本还没有被固定赚钱证据验证，继续延后，避免学到噪声。
  - `[已完成]` 复核更复杂 execution intelligence 是否值得立项
    - 当前结论：阶段 1 尚未证明执行层是主损耗，继续延后；只有上游与 posterior 稳定后仍显示执行损耗为主，才重新立项。

## 9）停止条件

- 若以下任一项不清晰，必须暂停，不允许边改边猜
  - 新能力到底属于哪一层；
  - 它的正式 SSOT 写到哪里；
  - 它与现有 `profitability_gate / reentry / seat_budget / promotion_evidence` 是否冲突；
  - Docker 内正式测试怎么证明“这次增强没有把主链改坏”。
  - 它当前状态到底是 `已生产使用 / 已诊断 / 文档草案 / 待实现 / 禁止接入` 中哪一类。
  - 它是否会把最终 Team Gate、最终仓位缩放、最终 promotion / profitability 结论回灌给 RL。

- 若本方案后续完成以下条件，可视为阶段性成功
  - 现有机制边界已梳理清楚，并写入 README/docs；
  - 至少 1 个 Bayes/Kelly 扩展进入正式证据链；
  - 至少 1 个监督学习增强进入正式诊断链或正式候选链；
  - 所有新增入口都被测试护住；
  - 至少清理掉一批无消费者旧脚本或重复入口，且未破坏正式主链。
