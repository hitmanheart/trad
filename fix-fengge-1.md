<!--
文件路径：fix-fengge-1.md
文件名：fix-fengge-1.md
文件职责：固化 trader 风格重构第一阶段的业务目标、现状事实、实施阶段、影响面与验证清单，避免后续把“候选池、LGBM、RL、README 风格描述”脑裂开发。
-->

# fix-fengge-1

## 0）文档使用说明（防脑裂必读）

- 当前文档状态
  - 状态：`方案已形成，待分阶段实施`
  - 当前阶段：`Stage A：风格定义与影响面收口`
  - 当前主目标：在不推翻现有 `candidate_generation -> LGBM -> RL` 主链的前提下，把 `stable / trend / opportunistic / explorer` 的赚钱定位重新拉开，减少“名义多风格、实际同一批票”的隐性重复下注。

- 当前版本锚点（实施前必须认清）
  - 当前正式候选池 latest：
    - `runtime_data/candidate_symbols_by_trader.json`
    - `stable=200 / trend=200 / opportunistic=200 / explorer=450`
  - 当前正式 LGBM 最终池 latest：
    - `runtime_data/stock_selection_by_trader.json`
    - `stable=20 / trend=20 / opportunistic=20 / explorer=60`
    - `stock_selector_version_id=lgbm_ranker_formal__fix_lgbm2_18m_20260326`
    - `candidate_generation_version_id=baseline`
  - 当前候选池唯一股票数（4 trader 合并去重）：
    - `594`
  - 当前正式股票池规模：
    - 约 `5055`
  - 当前最值得注意的事实：
    - `trend` 与 `opportunistic` 候选池重叠高，交集 `158`，Jaccard `0.6529`
    - 最终 LGBM 下发池重叠低，说明 LGBM 精筛已经把风格进一步拉开

- 本文档适用边界
  - 本文档负责：
    - trader 风格定义重构
    - 候选池风格边界调整
    - 风格变化对 LGBM / RL / README /训练配置的配套工作规划
    - 回归验证与旧描述清理纪律
  - 本文档不直接负责：
    - 改仓位层主链
    - 新增复杂常驻告警系统
    - 把候选池层整体替换成新模型框架

- 实施规则
  - 任何人后续实施前，必须先看：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
    - `12345.md`
    - 本文档
  - 若代码现状与本文档冲突：
    - 先补“现状事实/偏差说明”
    - 再改代码
    - 禁止一边改代码一边临时改风格口径

## 1）结论小结

- 我们想做什么（目标）
  - 把 4 个 trader 的赚钱风格重新定义清楚，并把这份定义同步落到：
    - 候选池粗筛
    - LGBM 标签语义与最终配额
    - RL 训练奖励/搜索宽度/训练配置
    - README 与项目级契约描述

- 为什么要做（贴近炒股赚钱）
  - 如果 `trend` 和 `opportunistic` 实际抓的是同一种钱，系统虽然看起来有多个 trader，实质上只是重复下注，既拖慢训练，也不利于找到真正更会赚钱的新路线。
  - 如果 `explorer` 的“探索”只是更躁动、更高频的机会型变体，那么它更容易带来高换手和大回撤，不一定真能给系统带来新的赚钱模式。

- 做完如何判断有没有用（可执行验收）
  - README / 候选池 / LGBM / RL 的风格描述一致，不再互相打架。
  - `trend / opportunistic / explorer` 的候选逻辑能用“人话”解释清楚各自在赚什么钱。
  - 后续临时评估时，能看到：
    - 候选池重叠度至少不继续恶化
    - 最终 LGBM 池依旧保持低重叠
    - 周对照与训练结果开始更符合各自风格的赚钱预期

## 2）Step 1：需求理解

- 业务目标
  - 不追求“股票池绝对差异越大越好”。
  - 真正目标是：
    - 风格有清晰业务意义
    - 最终能赚钱
    - 配套训练资源与数据准备量仍可控

- 影响模块
  - 候选池粗筛：
    - `zservices/trading/trader_universe_policy.py`
    - `zservices/trading/candidate_generation_service.py`
    - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`
  - LGBM：
    - `share/utils/stock_selection_supervised_features.py`
    - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
    - `strategies/stock_selector_lgbm_ranker.py`
  - RL：
    - `config/training_schedule.json`
    - `zservices/training/rl_training_runtime.py`
  - 文档与契约：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - 可能涉及 `MODEL_VERSION_REGISTRY / MODEL_FEATURE_INTEGRATION_GUIDE`

- 输入输出
  - 输入：本地正式股票池、本地 OHLCV、流动性、市值、波动、近期收益、现有 LGBM/RL 风格配置
  - 输出：一套新的、可解释的 4-trader 风格定义，以及对应的实施路线图

- 与系统长期演化关系
  - 本次属于“在现有两层结构内做风格校准”
  - 不推翻当前：
    - `CandidateGeneration` 粗筛
    - `LGBM` 精筛
    - `RL` 训练接力

## 3）Step 2：方案对比

- 推荐方案（最省心）
  - 保留“简单候选池 + LGBM 精筛 + RL 接力”的三层结构
  - 重点重构三件事：
    - `trend`：纯粹做趋势延续
    - `opportunistic`：纯粹做高赔率机会进攻
    - `explorer`：改成“结构修复型探索 trader”

- 备选方案（更强但更复杂）
  - 让 `LGBM` 同时承担：
    - 从全市场粗筛 `200/200/200/200`
    - 再精筛 `20/20/20/20`

- 为什么当前不推荐备选方案
  - 当前候选池 4 trader 合并后唯一股票约 `594`，而正式股票池约 `5055`
  - 若让 LGBM 直接承担全市场粗筛，特征准备与推理压力会放大到约 `8.5x`
  - 这会把：
    - 股性补齐压力
    - 特征准备压力
    - 训练/推理时长
    - 故障面
    一起放大
  - 同一个 LGBM 同时做粗筛与精筛，在业务语义上也容易形成“同一评分体系做两次重复劳动”

## 3.1）关于 explorer 是否改成 200 / 20

- 结论
  - **方向上支持，实施上不建议立刻硬切。**

- 支持点
  - 如果 explorer 不再走“超宽探索面”，而是走“结构修复型探索”，那它的候选池和最终池都可以收敛到更像正式交易员的规模。
  - 当前 `450 / 60` 的配置，本质上来自“探索面优先”的旧假设；如果业务定位变了，规模也应该跟着变。

- 为什么不建议第一刀就硬改成 `200 / 20`
  - explorer 现在不仅是候选池规模更大，它在：
    - LGBM 标签族
    - RL 训练宽度
    - README 业务描述
    - held-add 评估语义
    上也都带着“探索性更强”的旧设定
  - 如果只改配额，不同步改其余部分，会变成“名字改了，系统内在假设没改”

- 推荐实施方式
  - Stage B：
    - 先改 explorer 业务定义与候选池打分逻辑
    - 允许先保留 `450 / 60` 做一个过渡版本
  - Stage C：
    - 若结构修复型 explorer 的候选逻辑跑通且解释成立，再把正式目标收敛到：
      - 候选池：`200`
      - 最终池：`20`

## 3.2）技术军师结论（是否支持当前方案）

- 是否支持当前方案
  - **支持“先出文档、再分阶段实施”的总方向。**
  - **不支持现在就直接硬改 `explorer=200/20`。**
  - **不支持把候选池层整体替换成 LGBM 全市场粗筛。**

- 主要支持点
  - 现有主链 `candidate_generation -> LGBM -> RL` 已能形成正式闭环，先在这条链上校准风格，收益最大、风险最低。
  - 当前真正的业务矛盾，不是“股票池不够不同”，而是“某些 trader 的赚钱口径还不够清楚”。
  - `trend/opportunistic` 在候选层重叠高，但最终 LGBM 池重叠低，说明系统并没有完全失控，更适合做“定向校准”，不适合推翻重做。

- 主要反对点
  - 只改候选池数量，不同步改 README / LGBM 标签 / RL 配置，会让系统表面变了，实际训练口径没变。
  - 只追求候选池差异数字，会把实现推向“为了不同而不同”，反而伤害最终赚钱能力。

- 短期风险清单
  - `README.md` 当前对 `explorer` 仍保留较重“宽探索/侦察兵”口径；若直接改代码，文档会先失真。
  - `config/training_schedule.json` 当前 `explorer` 仍带更宽搜索宽度和更高探索系数；若候选池先收窄，RL 仍会按旧假设训练。
  - 若先砍 `explorer` 配额，再去想 LGBM / RL / held_add 证据怎么解释，容易造成后续 compare 无法归因。

- 长期风险清单
  - 若未来 README、候选池、LGBM、RL 各自维护一套风格定义，项目会再次脑裂，导致后续每次训练都要重新调研。
  - 若 `explorer` 业务定义不稳定，后续高预算 RL、周训、晋升审核会反复换口径，难以形成稳定赚钱证据。

- 可落地替代方案
  - 推荐方案（最省心）
    - 保持 4 trader 架构不动，先统一风格定义和配套契约，再分阶段改候选池、LGBM、RL。
  - 备选方案（更强但更复杂）
    - 直接把 `explorer` 一次性收敛到 `200/20`，并同步 LGBM / RL / README 一起改。
    - 代价：
      - 一次改动面更大
      - 回归定位更难
      - 若收益变差，不容易判断是风格问题还是配额问题

## 3.3）本轮复核后的进一步结论（2026-03-27 更新）

- 结论 1
  - `explorer=200/20` 可以直接作为正式目标，不需要再设计一条复杂过渡线。

- 为什么现在改成这个结论
  - 当前项目里并没有强证据表明“结构修复型 explorer 必须长期保留 `450/60` 的更大池子”。
  - 从候选缓冲契约看，`top_k=20` 只要求候选池不要明显低于 `20 * 3 = 60`。
  - 直接给 `200` 候选，已经是 `20` 的 `10x` 缓冲，工程上完全够用。

- 结论 2
  - 先前“保留 `450/60` 作为过渡版本”的表述，偏保守、偏复杂，应改成：
    - 正式目标：`explorer=200/20`
    - 验证策略：轻量 smoke + 1 轮正式 compare

- 结论 3
  - 当前真正高必要性的修复，不是继续讨论 explorer 要不要超大池，而是先把“代码默认值 / README / 周期任务 / 训练入口”统一成单一口径。

## 4）Step 3：关键确认点（本轮方案结论）

- 确认点 1
  - 不追求“候选池越不重叠越好”
  - 追求的是：
    - 各自赚钱逻辑清楚
    - 最终收益和回撤更符合各自职责

- 确认点 2
  - `trend` 与 `opportunistic` 当前风格边界不够清楚，是本轮第一优先级问题

- 确认点 3
  - `explorer` 不建议做成“更频繁出手的高频短线 trader”
  - 推荐改成“结构修复型探索 trader”

- 确认点 4
  - 若 explorer 最终不再承担超宽探索面，则长期目标可以收敛为：
    - 候选池 `200`
    - 最终池 `20`

- 确认点 5
  - 不新增常驻重叠度告警系统
  - 仍采用“需要时临时算”的低复杂度方案

## 5）Step 4：反脑裂调研摘要

- 使用的检索关键词
  - `trader_universe_policy`
  - `candidate_generation_service`
  - `quality_guard_v2`
  - `trend_retention_v2`
  - `asymmetric_offense_v2`
  - `discovery_balance_v2`
  - `training_schedule`
  - `explorer`
  - `opportunistic`
  - `12345.md`

- 关键命中摘要
  - `zservices/trading/trader_universe_policy.py`
    - `stable`：容量+流动性+低波动
    - `trend`：收益延续+流动性+适度波动
    - `opportunistic`：高弹性+流动性+偏正收益
    - `explorer`：高波动+反转偏好+流动性
  - `runtime_data/candidate_symbols_by_trader.json`
    - 当前正式候选池：
      - `stable=200`
      - `trend=200`
      - `opportunistic=200`
      - `explorer=450`
  - 当前正式候选池重叠
    - `trend vs opportunistic`：交集 `158`，Jaccard `0.6529`
  - 当前正式最终池重叠
    - 各 trader 最终池重叠很低，说明 LGBM 精筛已把风格拉开
  - `README.md`
    - 当前 explorer 在业务描述、held-add 准入和 shadow 证据上都仍带有“探索面较宽”的旧假设
  - `config/training_schedule.json`
    - explorer 的：
      - `continue_stage1_scale=0.55`
      - `continue_stage2_scale=1.25`
      - `turnover_penalty_coef=5e-05`
      - `algo_overrides.ent_coef=0.04`
    - 都偏“更宽搜索、更高探索”
  - `12345.md`
    - 推荐 explorer 走“结构修复型”，而不是纯短线高频或纯弹性冲刺

## 6）当前结构 → 目标结构

- 当前结构
  - `stable`：稳健持有 / 低波动趋势
  - `trend`：中期顺势波段
  - `opportunistic`：中短线机会捕捉
  - `explorer`：确定性探索代理，探索面更宽
  - 问题：
    - `trend / opportunistic` 候选池过像
    - `explorer` 与 `opportunistic` 的业务直觉边界也不够清楚

- 目标结构
  - `stable`
    - 定位：稳健主线 / 容量优先 / 少吃大亏
  - `trend`
    - 定位：趋势延续 / 中期顺势
  - `opportunistic`
    - 定位：高赔率进攻 / 大肉机会
  - `explorer`
    - 定位：结构修复型探索 trader

- 迁移动线
  - 第 1 段：先统一文档、契约、角色定义
  - 第 2 段：再改候选池风格逻辑
  - 第 3 段：再同步 LGBM 标签语义与候选/最终池配额
  - 第 4 段：最后再调 RL 训练配置与奖励/搜索宽度

## 6.1）当前已发现的契约偏差（实施前必须先认账）

- 文档偏差
  - `README.md` 里 `explorer` 仍偏“确定性探索代理 / 侦察兵 / 更宽探索面”口径。
  - 若本方案成立，README 需要先收口到“结构修复型探索 trader”的新定义，再允许改代码。

- RL 偏差
  - `config/training_schedule.json`
    - `explorer.continue_stage1_scale=0.55`
    - `explorer.continue_stage2_scale=1.25`
    - `explorer.algo_overrides.ent_coef=0.04`
  - 这套参数仍在支持“更宽搜索、更强探索”的旧假设。

- LGBM 偏差
  - `share/utils/stock_selection_supervised_features.py`
    - `explorer=discovery_balance_v2`
  - 该标签族仍更接近“探索发现”，未明确声明“结构修复”。

- UI / 读板偏差
  - 交易计划页、系统总览、晋升审核页当前已有 4 trader 读板口径。
  - 若 trader 风格定义变化，页面人话描述与说明文案也必须同步，避免业务误读“explorer 还是老角色”。

- 配额默认值偏差（高优先）
  - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`
    - 候选池默认把 `explorer` 设为 `max(default_max, 450)`
    - 最终池默认把 `explorer` 兼容回退到 `60`
  - `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`
    - 周期工作流默认 metadata 又写成了 `explorer=200`
  - 人话：当前代码里同时存在 `200 / 450 / 60` 三套口径，后续若不统一，新的候选池与最终池会继续让人看不懂，也会误导 RL 前置准备。

## 7）推荐的新风格定义（业务口径）

### 7.1）stable

- 我们想做什么（目标）
  - 让 stable 继续做“稳健赚钱”的主线 trader

- 为什么要做（贴近炒股赚钱）
  - 它负责系统里最可持续、最抗回撤的那条赚钱主线

- 做完如何判断有没有用（可执行验收）
  - 候选池仍偏容量、偏流动性、偏低波动
  - LGBM / RL 结果里回撤与大亏尾巴控制仍优先

- 业务定义
  - 赚“流动性好、趋势不坏、但不过热”的钱

### 7.2）trend

- 我们想做什么（目标）
  - 让 trend 只做“趋势延续”

- 为什么要做（贴近炒股赚钱）
  - 它要赚的是“趋势真正留下钱”的那段，而不是修复、反转或过度进攻

- 做完如何判断有没有用（可执行验收）
  - 候选池会更偏中期收益为正、趋势未破坏、波动不过度扩张

- 业务定义
  - 赚“已经走出来，且还在继续”的钱

### 7.3）opportunistic

- 我们想做什么（目标）
  - 让 opportunistic 只做“高赔率大肉机会”

- 为什么要做（贴近炒股赚钱）
  - 这类 trader 应该追求赔率，不该和 trend 一起去追同一批温和强势股

- 做完如何判断有没有用（可执行验收）
  - 候选池更偏高弹性、高流动性、正向爆发，而不是简单趋势延续

- 业务定义
  - 赚“有爆发力、赔率高、但仍可交易”的钱

### 7.4）explorer

- 我们想做什么（目标）
  - 把 explorer 改成“结构修复型探索 trader”

- 为什么要做（贴近炒股赚钱）
  - 它去赚的是“错误定价被修复”的钱，这条线与顺势、进攻、稳健都不同，更可能给系统带来新的赚钱来源

- 做完如何判断有没有用（可执行验收）
  - 候选池能解释成：
    - 前期有回撤
    - 近期开始修复
    - 流动性仍足够
    - 不是最高位追涨，也不是纯抄底接飞刀

- 业务定义
  - 赚“从没人信到开始有人信”的那段钱

## 8）实施阶段与工作项

### Stage A：风格定义与影响面收口

- 状态
  - `已完成`

- 工作项
  - [x] 调研现有候选池 / LGBM / RL / README 风格定义
  - [x] 明确 `trend / opportunistic / explorer` 的推荐新定位
  - [x] 形成本方案文档
  - [x] 补充风险、替代方案、配套影响面、阶段边界
  - [x] 在 `README.md` 增加本方案入口或同步核心口径
  - [x] 在 `docs/architecture/PROJECT_CONTRACTS.md` 固化新的 trader 风格契约摘要

### Stage B：候选池风格重构（低风险第一刀）

- 状态
  - `进行中`

- 工作项
  - [x] 修改 `zservices/trading/trader_universe_policy.py`
  - [x] 统一 `explorer` 默认配额到 `200/20`
  - [x] 清理 `scheduler_stock_selection.py` / `scheduler_core_mixin.py` 中 `explorer` 的旧默认值残留
  - [x] 让 `trend` 更偏“趋势延续”，减少与 `opportunistic` 的重叠
  - [x] 让 `opportunistic` 更偏“高赔率弹性”，不与 `explorer` 抢“修复型”定位
  - [x] 让 `explorer` 改成“结构修复型”粗筛逻辑
  - [x] 补候选池相关测试
  - [x] 跑 1 次正式选股 smoke，确认新的 `candidate/latest` 与 `stock_selection/latest` 已真实刷新

### Stage C：LGBM 配套收口

- 状态
  - `进行中`

- 工作项
  - [x] 审视 `share/utils/stock_selection_supervised_features.py` 中 4 类 trader 标签族是否仍与新风格一致
  - [x] 确认需要新增 explorer 新标签族：`structural_repair_v1`
  - [x] 确认 LGBM 最终池正式配额已跟随 `explorer=200/20`
  - [x] 已同步：
    - `scheduler` 默认配额
    - compare / 训练 manifest / 文档说明
    - LGBM 结果读板里的 trader 配额说明
  - [ ] 以同一训练入口重训 LGBM，禁止新增第二套临时训练脚本
  - [ ] 新 manifest adopt 后，确认运行时 `stock_selector_version_id` 已从旧 `label_v6` 产物切换到新 `label_v7` 产物

### Stage D：RL 配套收口

- 状态
  - `待实施`

- 工作项
  - [ ] 核对 `config/training_schedule.json` 中 `trend / opportunistic / explorer` 的预算与搜索宽度是否仍合理
  - [ ] 若 explorer 不再强调超宽探索面，评估下调：
    - `continue_stage1_scale`
    - `continue_stage2_scale`
    - `ent_coef`
    - `max_fine_symbols`
    - `fine_selection_priority_ratio`
  - [ ] 不把 explorer 直接改成高频短线 trader
  - [ ] 保持 RL manifest 的候选池追溯字段完整

### Stage E：文档、测试、清理

- 状态
  - `待实施`

- 工作项
  - [ ] 更新 README 中 4 trader 风格描述
  - [ ] 更新项目契约文档里的相关表述
  - [ ] 更新涉及 4 trader 角色说明的 UI/读板文案
  - [ ] 补测试，防止风格描述与实现回归
  - [ ] 若有旧文档/旧脚本已明显误导，再做安全删除

## 8.1）配套影响面总表（防止只改一层）

- 候选池层
  - 文件：
    - `zservices/trading/trader_universe_policy.py`
    - `zservices/trading/candidate_generation_service.py`
  - 必做事项：
    - 只改风格逻辑与解释，不改 service 主入口
    - 确保新逻辑真实写出新的：
      - `runtime_data/candidate_symbols_by_trader.json`
      - `runtime_data/stock_selection_by_trader.json`
    - 让后续 RL 训练读取到的新 latest 与新的 history 快照保持一致

- LGBM 层
  - 文件：
    - `share/utils/stock_selection_supervised_features.py`
    - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
    - `strategies/stock_selector_lgbm_ranker.py`
  - 必做事项：
    - 确认 trader 标签族与新风格一致
    - 保证训练 manifest / 结果快照能看出本次使用的是哪版风格参数
    - 保证正式选股 smoke 后，下发给 trader 的最终池数量已按 `20/20/20/20`

- RL 层
  - 文件：
    - `config/training_schedule.json`
    - `zservices/training/rl_training_runtime.py`
  - 必做事项：
    - 让 RL 的搜索宽度、探索强度、候选池读取方式与新 trader 定位一致
    - 禁止出现“候选池变窄了，RL 还按旧探索宽度乱跑”的隐性错配
    - 确保 RL 训练前置能直接消费新的正式 latest 候选池，不需要人工手改路径

- 文档 / UI 层
  - 文件：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - 相关读板页面与说明文案
  - 必做事项：
    - 统一对外人话解释
    - 避免审核页、系统总览、训练文档各说各话

## 8.2）版本号与留痕策略（高优先，避免新旧结果混淆）

- candidate_generation 版本
  - 需要变更。
  - 原因：
    - 本轮不是简单调参数，而是改变了 `explorer` 的业务语义与默认配额。
    - RL manifest、候选池 history、后续 compare 都依赖 `candidate_generation_version_id` 来追溯“这轮候选池到底按什么规则生成”。
  - 推荐命名
    - `cg_fix_fengge1_v1`
  - 人话：
    - 以后回看 RL 或 LGBM 结果，一眼就知道这批股票池是不是“结构修复型 explorer + 200/20”那一版。

- stock_selector_version_id
  - 分两种情况：
    - 只改候选池粗筛与配额，但未重训/未 adopt 新 LGBM manifest：
      - **不强制变更现有正式 LGBM 模型 version_id**
      - 但选股结果里必须同时写清新的 `candidate_generation_version_id`
    - 若 Stage C 重训并 adopt 了新 LGBM：
      - **必须产生新的 `stock_selector_version_id`**
  - 人话：
    - 模型本身没换，就别假装是新模型；但候选池语义变了，一定要把候选版本号写出来。

- LGBM 设计版本 / profile
  - 本轮结论
    - `design_version` 维持 `stock_selection_lgbm_fix_lgbm_2_v1`
    - `training_profile_id` 维持 `stock_selection_lgbm_profile_18m_td84_msw_soft_v1`
    - 单独升级 `label_family_version=label_v7`
  - 原因
    - 这轮没有改训练窗口、样本衰减、市场状态加权，也没有新增特征集
    - 真正变化的是 explorer 学习目标，因此用 `label_family_version` 留痕最清晰，避免版本号膨胀
  - 人话
    - 以后分辨新旧 LGBM，先看 `label_family_version`；不是每次都要把整套设计版本和 profile 全改一遍

- RL observation version
  - 本轮不因 `explorer=200/20` 单独变更。
  - 原因：
    - 这次没有改 observation 字段结构，只改了候选池来源与后续训练输入样本集合。
  - 真正需要变化的是：
    - RL run manifest
    - 候选池追溯字段
    - 若后续调整训练宽度/奖励，再在 RL 配置和 run metadata 里留痕

## 8.3）对未来周期性工作的影响（必须提前评估）

- 会影响的正式周期工作
  - `daily_workflow` / `智能选股`
    - 会影响默认候选池生成与最终池下发口径
  - `stock_selection_lgbm_weekly_workflow`
    - 会影响周训前最新股票池的默认配额与历史快照口径
  - `RL` 周度训练 / 高预算训练
    - 会影响训练前读取到的 `candidate_symbols_by_trader.json`

- 不应该被影响的部分
  - 数据下载
  - 股性派生
  - market_env / sector_env observation schema
  - 交易计划生成主契约字段名
  - 共享历史扫描供给方式

- Stage C 已确认的不变项（2026-03-27）
  - `stock_behavior`
    - 仍由 LGBM 正式训练入口按训练窗口自动 preflight 补齐
    - 不靠 `label_family_version` 变化触发，也不需要为 explorer 单独多跑一套
  - 共享历史扫描
    - 仍由 `build_ssot_ranker_datasets_shared_scan(...)` 在单轮训练里给 4 个 trader 共用一次扫描
    - explorer 从 `450/60` 收口到 `200/20` 不会改变这套供给分类，只会改变候选/最终池和标签语义
  - 特征供给注册表
    - `derived / shared_scan / temporary` 的注册方式保持不变
    - 这轮不新增新的派生层，也不新增新的缓存契约

- 必须同步检查的文件/说明
  - `README.md`
    - 4 trader 风格描述
    - LGBM / RL 默认配额说明
  - `docs/architecture/PROJECT_CONTRACTS.md`
    - 候选池/最终池 SSOT 与 trader 风格契约
  - `docs/architecture/TRAINING_CONTAINER_ROUTING.md`
    - 若命令示例、职责说明里带旧口径，必须同步
  - `config/training_schedule.json`
    - 若 explorer 的训练宽度仍按“超宽探索”配置，需同步收口
  - `tests/unit/test_scheduler_lgbm_weekly_training.py`
    - 锁住周度正式 workflow 的默认口径
  - 其他涉及 explorer 数量或“宽探索”口径的测试/说明

- 对周期性工作的最终要求
  - 周期任务不需要人工干预，就能自动产出：
    - 新版候选池
    - 新版最终池
  - 后续 RL 正式训练能够直接吃到这份新池子的红利
  - 不允许出现：
    - 文档说 explorer=200/20
    - 但周六实际任务还在刷 450/60

- 暂不纳入本轮主线
  - `MoESelector`
    - 本轮不把风格重构和 MoE 清理绑在一起，避免任务跨层膨胀
    - 若后续确认它仍影响正式默认链路，再单开文档收口

## 9）契约优先：建议的函数/配置变更边界

- 候选池粗筛
  - 文件：
    - `zservices/trading/trader_universe_policy.py`
  - 建议变更：
    - 只改权重、阈值、风格解释
    - 不改 service 入口契约

- 候选池调度
  - 文件：
    - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`
  - 建议变更：
    - 若 explorer 最终配额要降到 `200 / 20`，在这里改正式默认参数

- LGBM
  - 文件：
    - `share/utils/stock_selection_supervised_features.py`
  - 建议变更：
    - 若 explorer 业务定义变化足够大，再考虑新标签族
    - 禁止先改训练口径、后补文档说明

- RL
  - 文件：
    - `config/training_schedule.json`
    - `zservices/training/rl_training_runtime.py`
  - 建议变更：
    - 只在 Stage C 结论稳定后再调
    - 禁止与候选池改造并行乱改，避免无法归因

## 10）测试与验证清单

- 单元测试
  - `tests/zservices/jobs/test_scheduler_helpers.py`
    - 继续保护 full / partial 快照门禁
  - 新增或扩展候选池测试
    - trader 风格排序结果
    - explorer 修复型过滤逻辑
    - `trend / opportunistic` 边界样例

- 关键路径测试
  - Docker 内：
    - 候选池生成
    - 正式选股 smoke
    - RL manifest 候选池追溯字段
    - README / 契约变更后对应页面读板 smoke

- 最小生效验收（本轮必须看到）
  - `runtime_data/candidate_symbols_by_trader.json`
    - `stable=200`
    - `trend=200`
    - `opportunistic=200`
    - `explorer=200`
  - `runtime_data/stock_selection_by_trader.json`
    - `stable=20`
    - `trend=20`
    - `opportunistic=20`
    - `explorer=20`
  - 产物元信息
    - `candidate_generation_version_id` 命中新版本
    - 若未重训 LGBM，则 `stock_selector_version_id` 可保持不变
  - RL 前置
    - RL smoke / formal manifest 能读到新的 candidate snapshot facts

- 业务验收
  - 临时计算：
    - 候选池两两重叠
    - 最终池两两重叠
  - 固定观察：
    - LGBM compare
    - RL 周训 / 高预算训练
    - deep backtest 真实收益证据

## 11）不做事项（强约束）

- 不做“为了追求数字差异而追求差异”
- 不做复杂常驻重叠度告警系统
- 不把 explorer 直接改成高频短线 trader
- 不把候选池整层替换成 LGBM 粗筛
- 不新增第二套长期并行训练脚本

## 12）当前推荐的实施顺序

- 第一优先
  - 先改风格定义与文档说明

- 第二优先
  - 再改候选池粗筛逻辑

- 第三优先
  - 再决定 explorer 是否正式收敛到 `200 / 20`

- 第四优先
  - 最后才动 LGBM 重训与 RL 配套参数

## 12.1）各阶段停止条件（做到这里才能进入下一段）

- Stage A 停止条件
  - README / 契约文档已能用一致人话说清 4 trader 在赚什么钱
  - 不再存在“README 讲旧 explorer、方案文档讲新 explorer”的冲突

- Stage B 停止条件
  - 候选池粗筛逻辑可解释
  - `trend / opportunistic / explorer` 的边界样例测试通过
  - 临时重叠度复核没有继续明显恶化
  - 正式 latest 已真实刷新成 `200/20/20/20` 口径（其中候选池 explorer=200，最终池 explorer=20）

- Stage C 停止条件
  - LGBM 使用同一正式训练入口完成重训
  - 训练产物能追溯到新的 trader 风格参数/版本
  - 若评估 explorer 缩到 `200 / 20`，已有明确 compare 结论支持

- Stage D 停止条件
  - RL 配置与新风格一致
  - formal / smoke / 高预算训练都知道该吃哪份候选池
  - manifest 里能追溯候选池快照和生成版本

## 13）当前一句话推荐

- 保留当前两层选股结构，不追求“绝对差异化”，但要把：
  - `trend` 做成真正的趋势延续
  - `opportunistic` 做成真正的大肉机会进攻
  - `explorer` 做成真正的结构修复型探索
  这样后续系统才更可能靠不同 trader 找到不同赚钱来源，而不是重复下注同一类票。
