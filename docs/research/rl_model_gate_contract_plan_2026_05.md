# 文件路径：docs/research/rl_model_gate_contract_plan_2026_05.md
# 文件名：rl_model_gate_contract_plan_2026_05.md
# 文件职责：承接 `docs/archive/fix-celue-1-archive.md -> docs/archive/fix-jiaqiang-2-archive.md 4.3.8` 的归档专题子文档，用于沉淀 `RL` 模型门 / business advisory 的三年只读拆解、`4 trader` 统一契约与实施收口记录。

# RL 模型门与 Business Advisory 统一治理设计与实施记录（2026-05）

## 结论小结（北京时间 2026-05-26 23:02）

1. 本文不是新的正式主线，而是归档总方案 `docs/archive/fix-celue-1-archive.md` 之下保留的**历史专题子文档**。
2. 当前实施入口以 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/RL_MAINLINE_GUIDE.md`、`docs/architecture/RL_TRAINING_GOVERNANCE.md` 与实际代码为准；本文只作只读追溯和历史决策对照，不得作为恢复旧 gate、旧训练参数或旧 business advisory 硬门的依据。
3. 当前最重要的结构性问题不是训练量，而是：
   - `trader` 风格一套；
   - `reward / 训练参数` 一套；
   - `promotion gate` 又是一套；
   - 三者没有完全统一。
4. 当前正式 `promotion_decision` 已暴露出职责混合：
   - 一部分在回答“模型有没有进步”；
   - 一部分在回答“当前业务落地最近窗口是否顺风”；
   - 这两件事后续必须拆开。
5. 自 `2026-05-26` 起，`V3-card-1` 已首轮落地到正式 `rl_model_gate_v2`：
   - trader-aware `window_score_ranges`
   - `soft_tol + hard_cap + compensation`
   - `120d recent market window` 已退回 `business_advisory`，不再作为正式硬门
   - `max_drawdown / win_rate / RAR / turnover_cost` 已改按 trader `primary window` 读取，不再回退成根节点总窗口硬门
   - `730d long horizon` 已退出训练页主表，`long_horizon_window_days` 不再作为正式 compare 主字段
   - `tools/replay_model_gate_v3.py` 只读重判工具
6. 当前推荐方向已经固定：
   - 正式 `current` 替换只由**纯 `RL` 模型门**决定；
   - `business advisory` 保留为只读参考，不阻断模型接班；
   - 高预算 replay、`score_delta_min` 冻结与 `4 trader` 统一正式重训都已完成；`2026-05-27` 起，`RL formal training` 的 early-stop 也已从正式训练主链退役。当前下一步不再是继续开跑，而是先拆清“模型真退步”和“回撤门/补偿带仍偏紧”的边界。
7. `2026-05-27` 新增收口：
   - 正式代码已开始把“多出来的回撤值不值”从旧的“收益增量 + `RAR delta`”判法，切到 `profit_per_drawdown` 主导；
   - `RAR` 在 `model_gate` 中退为辅助 floor，不再担任“值不值”的主裁判；
   - `recent_120d` 仍只允许留在 `business advisory`，不得回流正式硬门。
8. 同日继续收口：
   - 旧的僵硬 `hard_cap` 一票否决已降级；
   - `hard_cap` 继续保留为诊断留痕与极端回撤观察字段，但正式是否放行，不再由“超过 `hard_cap` 就直接失败”决定；
   - 只要 `soft_tol` 以上的回撤恶化，统一进入 `profit_per_drawdown + primary delta + RAR floor` 的“值不值”判定。
9. `2026-05-27` 晚间继续收口：
   - 正式 `promotion_decision.reason` 已切到 `model_gate_passed / model_gate_reason` 口径，不再继续把 `unified_release_gate_passed` 误当成正式主裁决；
   - `win_rate_delta`、`turnover_cost_delta` 已从 `model_gate` 的硬失败集合退为 `diagnostic_flags`，保留提示，但不再覆盖“收益更强且值不值成立”的正式晋级判断；
   - `release_gate_passed / release_gate_metric_breakdown` 继续只做历史兼容留痕，不再代表正式 `current` 替换结论。
10. `2026-05-30` 新增只读复核结论：
   - 基于 `runtime_data/tmp/rl_training_batch_last.json` 中保留的 `challenger_compare_summary / incumbent_compare_summary`，按当前代码重放 `rl_model_gate_v2`，`stable / opportunistic` 都会通过现行 `RL-only model gate`；
   - 这说明前面不少“为什么它们没过门”的讨论，当前已经部分失效，不能再把旧 batch 里的历史判定口径直接当成现状；
   - 当前更需要盯的是“风格目标与真实持有行为是否一致”，而不是继续追旧的晋级失败原因。

## 0. 文档关系

- 总入口：
  - `docs/archive/fix-celue-1-archive.md`
- 所属 lane：
  - `docs/archive/fix-jiaqiang-2-archive.md -> 4.3.8`
- 正式治理母文档：
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
- 当前约束：
  - 本文负责历史设计、只读拆解、实施卡与实施后收口记录；
  - 后续若再改正式治理文档或代码，应先读当前正式入口与代码事实；本文只作为历史对照材料，不是新的变更前置审批或当前 SSOT。

## 1. 当前问题定义

### 1.1 当前要解决的不是“继续加训练量”

- `400K + 120K` scratch challenger 已完成一次正式长跑；
- 结果说明：
  - `stable` 确有退步；
  - `trend / opportunistic / explorer` 并非完全没提升；
  - 但现有正式 gate 没有把“模型进步”和“业务阶段不顺”拆开。

### 1.2 当前最需要统一的三层口径

1. `trader` 风格契约
2. `RL reward / 训练参数` 契约
3. `RL model gate` 契约

后续 `business advisory` 也必须围绕这三层写，不得再自成一套主门。

## 2. 当前已确认事实

### 2.1 现有 compare 已部分 trader-aware

- `config/training_schedule.json` 里：
  - `stable / trend` 与 `opportunistic / explorer` 的 `compare_score_weights` 已不同；
  - 说明训练 compare 并非完全统一口径。

### 2.2 现有正式 release gate 只部分 trader-aware

- `stable` 已有单独 gate profile；
- 其它 `3` 个 trader 当前仍共用一套 release gate；
- 因此“训练 compare 分层”和“正式晋级门分层”还没有完全对齐。

### 2.3 当前 `120` 交易日窗口的真实含义

- 它是：
  - `current_market_window_days`
  - 即最近市场阶段窗口
- 它不是：
  - 单票平均持仓天数
  - 各 trader 真实持有周期

### 2.4 当前三年证据覆盖现状

- 已有直接可读的正式证据，当前主要分成两类：
  1. `formal RL batch / scratch challenger / weekly formal training`
  2. `reward regression matrix`
- 当前覆盖并不完全对称：
  - `2026`：
    - 已有较多 `formal batch` 可直接用于 challenger vs incumbent 对照
  - `2024 / 2025`：
    - 当前更完整的是 `opportunistic reward regression` 矩阵证据；
    - 其它 trader 仍需继续从现有草案、handoff 与历史 batch 中补抽样本
- 当前统一读法：
  - 不能把“现在批量 formal batch 主要集中在 `2026`”误读成“`2024 / 2025` 没有可用证据”；
  - 但也不能在 `2024 / 2025` 证据不齐时，把 `2026` 结果包装成跨三年定论。

## 3. 当前设计原则

### 3.1 只保留一个正式门禁中心

- 正式实现仍集中在：
  - `zservices/training/rl_training_runtime_promotion.py`
- 不新建第二套正式晋级脚本。

### 3.2 正式替换 `current` 的唯一依据

- 只认：
  - `model_gate_passed`

### 3.3 business advisory 的定位

- 只回答：
  - 当前市场阶段下，模型落地有什么风险提示
- 不回答：
  - 模型是否应接班

### 3.4 统一契约优先于局部调参

- 后续不先拍 `gamma / ent_coef / recent window`；
- 先把每个 trader 的：
  - 赚哪种钱
  - 允许什么节奏
  - 主考核窗口是什么
  - 主指标/辅指标是什么
  统一说清楚。

## 4. 本文输出目标

本文后续只产出 4 类内容：

1. `2024 / 2025 / 2026` 多窗口只读拆解
2. `4 trader` 的 `model_gate_contract` 草案
3. `4 trader` 的 `business_advisory_contract` 草案
4. 最小正式实施卡

## 5. 当前待补内容

### 5.1 多窗口只读拆解

- 待补：
  - `2024 / 2025 / 2026`
  - 多窗口
  - challenger vs incumbent
  - 拆开看：
    - 纯模型提升
    - business advisory 提示项

### 5.1A 第一批只读发现（已由本地数据支持）

#### A. 现有正式 gate 确实在挡“长周期更强、近期更弱”的 challenger

基于：

- `runtime_data/tmp/rl_training_batch/a8d8680ea45b.json`
- `runtime_data/tmp/rl_training_batch/*.json` 中 `2026` 年 formal batch 聚合

当前第一批明确发现：

1. `stable`
   - 最近一次高预算 scratch challenger 不是“被门禁错杀”，而是**纯模型也退步**：
     - 长周期 fee 后收益差：`-0.1725`
     - 近期 fee 后收益差：`-0.1776`
   - 说明：
     - 这次 `stable` challenger 本身不应接班；
     - 不是先怪 gate。

2. `trend / opportunistic / explorer`
   - 最近一次高预算 scratch challenger 都出现了同一类结构：
     - 长周期 fee 后收益差为正；
     - 近期 fee 后收益差为负；
     - `legacy_compare_promoted=True` 或接近 promote；
     - 但 `release_gate_passed=False`
   - 人话：
     - 模型能力不是完全没提升；
     - 但现有正式 gate 把“最近市场阶段不顺”压得很重，因此挡住了接班。

3. 这不是单一最新 batch 的偶然现象
   - 从 `2026` 年 formal batch 聚合看：
     - `trend`：`74` 个样本里，`legacy_promoted=20`，`release_passed=4`
     - `opportunistic`：`110` 个样本里，`legacy_promoted=27`，`release_passed=3`
     - `explorer`：`76` 个样本里，`legacy_promoted=18`，`release_passed=4`
   - 当前统一读法：
     - 旧 compare 判“模型更强”的次数，明显高于正式 gate 最终放行次数；
     - 说明当前 gate 的确不仅在做“谁更强”，也在做“最近是否够稳”。

#### B. 当前 gate 拦截的核心，不是长期收益，而是近期窗口

最近一次统一 `400K + 120K` scratch challenger（`2026-05-25`）里：

1. `trend`
   - 长周期 fee 后收益差：`+0.0324`
   - 近期 fee 后收益差：`-0.1269`
2. `opportunistic`
   - 长周期 fee 后收益差：`+0.0505`
   - 近期 fee 后收益差：`-0.1228`
3. `explorer`
   - 长周期 fee 后收益差：`+0.2244`
   - 近期 fee 后收益差：`-0.1673`

当前统一读法：

- 现有 gate 对“最近窗口”的惩罚足够大，足以覆盖长周期增益；
- 这进一步支持把：
  - `model gate`
  - `business advisory`
  拆开治理。

#### C. `opportunistic` 的跨年 reward regression 证据，已经证明“纯模型门”是有必要的

基于：

- `runtime_data/tmp/opportunistic_reward_regression_matrix_20260523.json`
- `runtime_data/tmp/opportunistic_reward_regression_v2a_matrix_20260523.json`
- `runtime_data/tmp/opportunistic_reward_regression_v2a1_matrix_20260524.json`
- `runtime_data/tmp/opportunistic_reward_regression_v2a1_expand3_matrix_20260524.json`

当前已由数据支持的结论：

1. 第一张卡不成立
   - `mean_delta_net5 ≈ -0.0053`
   - 交易更积极，平均收益没站稳

2. `v2a / v2a.1` 方向已明显修正
   - `v2a`：
     - `mean_delta_net5 ≈ +0.0064`
     - `executed_total` 下降
   - `v2a.1`：
     - `mean_delta_net5 ≈ +0.0072`
     - `executed_total` 继续下降

3. 扩大样本后，正向仍保留，但风格噪音开始回升
   - `v2a.1_expand3`：
     - `mean_delta_net5 ≈ +0.0049`
     - 但 `executed_total` 又转为上升

当前统一读法：

- `opportunistic` 的 reward 调整并不是“完全无效”；
- 相反，它已经证明：
  - reward 方向可以让模型更会赚钱；
  - 但 business 侧的额外约束与市场阶段，会把部分模型进步遮住；
- 因此必须把“纯模型进步判定”从最终是否替换 `current` 的业务 gate 中拆出来。

### 5.1B 三年证据覆盖的真实强弱

这一节只回答一件事：

- 当前跨 `2024 / 2025 / 2026` 的证据，到底哪些强，哪些还只是补强。

#### A. `2026` 年 formal batch 证据最强

基于：

- `runtime_data/tmp/rl_training_batch/*.json`

当前按 `trader × year` 聚合的 formal 统计：

| trader | year | samples | `legacy_promoted` | `release_passed` |
|---|---:|---:|---:|---:|
| `stable` | `2026` | `85` | `19` | `3` |
| `trend` | `2026` | `74` | `20` | `4` |
| `opportunistic` | `2026` | `110` | `27` | `3` |
| `explorer` | `2026` | `76` | `18` | `4` |

当前统一读法：

1. `2026` 年已经足够支持：
   - 当前正式 gate 不只在判“模型强不强”；
   - 也在重判“最近窗口顺不顺”。
2. 这也是本文当前优先解决 `model gate / business advisory` 拆分的直接证据来源。

#### B. 最近一次高预算 scratch challenger 的读法已经很清楚

基于：

- `runtime_data/tmp/rl_training_batch/a8d8680ea45b.json`
- 对应 child batch：
  - `068eb29b05ac`
  - `b776bdffac70`
  - `7b952ee52cc1`
  - `14c178ddba5e`

当前已由数据支持的关键差值：

| trader | long horizon fee 后收益差 | recent horizon fee 后收益差 | `legacy_compare_promoted` | `release_gate_passed` |
|---|---:|---:|---|---|
| `stable` | `-0.1725` | `-0.1776` | `false` | `false` |
| `trend` | `+0.0324` | `-0.1269` | `false` | `false` |
| `opportunistic` | `+0.0505` | `-0.1228` | `true` | `false` |
| `explorer` | `+0.2244` | `-0.1673` | `true` | `false` |

当前统一读法：

1. `stable`
   - 这次 challenger 是真退步；
   - 不应误读成“只是被 gate 错杀”。
2. `trend`
   - 长周期已有正增益；
   - 但最近窗口掉得更重；
   - 说明 trend 后续主门必须 trader-aware。
3. `opportunistic / explorer`
   - 已出现“纯模型层更强，但正式放行失败”的清晰案例；
   - 这是拆分 `model gate` 与 `business advisory` 的直接证据。

#### C. `2024 / 2025` 当前主要是 `opportunistic reward regression` 补强证据

基于：

- `runtime_data/tmp/opportunistic_reward_regression_v2a1_expand3_matrix_20260524.json`
- `runtime_data/tmp/rl_training_batch/*.json` 中 `2024 / 2025 opportunistic` 的 baseline / reward_candidate 留痕

当前已由数据支持的结论：

1. `v2a1_expand3`
   - 覆盖：
     - `2024-12-27`
     - `2025-03-12`
     - `2026-03-27`
   - 共 `9` 个样本
   - 聚合：
     - `mean_delta_net5 ≈ +0.0049`
     - `positive_delta_net5_count = 5 / 9`
     - `mean_delta_executed_total ≈ +916.6`
2. `rl_training_batch` 留痕也支持：
   - `2024`：
     - baseline `6`
     - `v1` candidate `3`
     - `v2a` candidate `3`
     - `v2a1` candidate `6`
   - `2025`：
     - baseline `6`
     - `v1` candidate `3`
     - `v2a` candidate `3`
     - `v2a1` candidate `6`

当前统一读法：

1. `2024 / 2025` 不是完全没有证据；
2. 但当前最完整、最可比的跨年证据，主要集中在：
   - `opportunistic reward regression`
3. 因此当前跨三年结论必须明确写成：
   - `2026 formal batch` 对 gate 结构问题的证据最强；
   - `2024 / 2025` 主要补强“reward 方向不是拍脑袋，且跨市场仍有平均正向”；
   - 还不能包装成“4 个 trader 都已完成对称的三年 formal gate 统计校准”。

#### D. 当前最稳妥的证据口径

因此，本文后续统一采用下面这句口径：

- `2026`：
  - 已足够支持“当前正式 gate 混入了过重的最近窗口业务约束”
- `2024 / 2025`：
  - 已足够支持“至少 opportunistic 的 reward 方向具备跨年平均正向证据”
- 但：
  - `stable / trend / explorer` 的跨年 formal gate 证据仍需继续补；
  - 所以后续正式实现可以先按契约设计推进，但阈值不应伪装成“已由三年完全对称数据精确校准”

### 5.2 `4 trader` 统一契约

- 待补：
  - `stable`
  - `trend`
  - `opportunistic`
  - `explorer`

每个 trader 统一回答：

1. 风格定义
2. reward 主目标
3. 训练参数协同原则
4. model gate 主指标
5. business advisory 观察指标

### 5.3 最小实施卡

- 待补：
  - 在当前 `promotion` 中心里如何追加：
    - `model_gate_profile`
    - `business_advisory_profile`
    - `final_promoted_by_model_gate`

## 5.2A `4 trader` 统一契约骨架（第一版）

这一节先只定骨架，不先拍具体数值阈值。

### A. `stable`

- 风格定义：
  - 稳健质量持有腿
  - 目标是赚“质量更稳、回撤更小、拿几天也不容易崩”的钱
- reward / 训练应服务的目标：
  - 利润保留
  - 降低无意义换手
  - 对票质变坏时更及时去风险
- `model gate` 主考核：
  - 长周期 fee 后收益
  - 风险调整收益
  - 回撤控制
  - 胜率
- `model gate` 对近期窗口的读法：
  - 可看，但只应做辅助分，不应主导接班
- `business advisory` 重点：
  - 当前市场阶段是否对稳健腿不友好
  - 当前执行摩擦是否显著放大

### B. `trend`

- 风格定义：
  - 趋势延续腿
  - 目标是赚趋势形成后的顺势延续收益
- reward / 训练应服务的目标：
  - 真趋势拿住
  - 假突破少追
  - 趋势失效时更快去风险
- `model gate` 主考核：
  - 中长周期收益
  - 趋势持有期内的风险调整收益
  - 止损区去风险质量
- `model gate` 对近期窗口的读法：
  - 应保留，但不宜继续用统一 `120` 天总收益强压
  - 更适合看“趋势阶段内”的适配，而不是单一最近窗口总收益
- `business advisory` 重点：
  - 当前市场是否处于明显弱趋势 / 高反转噪音阶段
  - 当前模型是否容易在此阶段被误伤

### C. `opportunistic`

- 风格定义：
  - 受控进攻型机会腿
  - 目标是少出手、打高赔率、高确定性前排机会
- reward / 训练应服务的目标：
  - 少而精
  - 真续航才放行
  - 冲高回吐时别硬扛
- `model gate` 主考核：
  - 机会窗口收益质量
  - `trade_win_rate`
  - 风险调整收益
  - 是否在更少交易下仍维持正向
- `model gate` 对近期窗口的读法：
  - 不能再简单套 `120` 交易日总收益主导
  - 更适合看多窗口机会样本上的平均胜率与赔率质量
- `business advisory` 重点：
  - 当前市场是否缺少高赔率机会
  - 当前执行摩擦是否把高价/高波动前排机会打折

### D. `explorer`

- 风格定义：
  - 结构修复确认腿
  - 目标是赚错杀修复、结构修复、反转确认逐步成立的钱
- reward / 训练应服务的目标：
  - 等修复确认
  - 修复成立后适当给时间
  - 修复失败时尽快放弃
- `model gate` 主考核：
  - 修复确认窗口内收益
  - 回吐控制
  - 风险调整收益
  - 修复失败时的去风险能力
- `model gate` 对近期窗口的读法：
  - 不应继续由统一 `120` 天窗口总收益主导
  - 更适合围绕修复阶段窗口做 trader-aware 判定
- `business advisory` 重点：
  - 当前市场是否普遍不给修复腿时间
  - 当前执行摩擦是否对修复确认后的加仓节奏有额外打折

## 5.2B 当前统一设计方向

基于现有代码、文档和本地数据，当前先固定这 4 条：

1. `model gate` 必须按 trader 分 profile
   - 不再允许 `stable` 之外的 `3` 个 trader 共用同一套正式接班主门

2. `120` 交易日最近窗口保留，但降级
   - 它是市场阶段窗口
   - 不是持仓周期
   - 更适合作为 `business advisory` 或 `model gate` 辅助项

3. 正式 `current` 替换只认 `model gate`
   - `business advisory` 不阻断接班

4. `reward / 训练 / gate` 必须共用同一份 trader 契约
   - 后续任何正式实施卡，先回答：
     - 风格想赚什么钱
     - reward 奖励什么
     - gate 又在考什么

## 5.2C `4 trader` 主窗口 / 辅窗口草案（第一版）

这一版不是最终阈值，只是把当前已由本地数据支持的“该看哪段收益”先固定下来。

### A. 已由本地数据支持的窗口读法

当前主要依据来自：

- `fix-celue-1 18.4A / 18.4C`
- `docs/research/opportunistic_holding_compare_plan_2026_05.md`
- `runtime_data/tmp/stable_reward_regression_v2_draft_20260525.md`
- `runtime_data/tmp/trend_reward_regression_v1_draft_20260525.md`
- `runtime_data/tmp/explorer_reward_regression_v1_1_draft_20260525.md`
- `runtime_data/tmp/pre_rl_trader_cross_year_compare_18w_v3_20260524.json`
- `runtime_data/tmp/opportunistic_frontrow_holding_profile_20260518.json`

当前统一读法：

1. `stable`
   - 已有本地 oracle 证据支持：
     - `20d > 10d > 5d`
     - 并兼顾 `60d` 利润保留参考
2. `trend`
   - 已有本地数据支持：
     - `20d ~= 10d > 5d`
     - `60d` 值得保留，但不应一开始压成唯一主目标
3. `opportunistic`
   - 已有本地数据支持：
     - `10d > 5d > 20d`
   - 同时已有正式 holding 只读证据支持：
     - 当前真实已买到样本，并不支持机械延长到统一 `5/10/15` 天就更赚钱
4. `explorer`
   - 已有本地数据支持：
     - `20d > 10d > 5d`
     - `60d` 保留为修复续航参考

### A1. 跨年持有目标与当前 RL 本体行为的差距（2026-05-26 收口）

这一节固定当前最重要的一条统一口径：

- 上面的 `5d / 10d / 20d / 60d` 读法，不是“固定持有 N 天规则”；
- 它是后续 `reward / 训练参数 / model gate / business advisory` 必须共用的风格目标；
- 以后再谈 RL 参数或奖励修订，默认先回答：
  - 当前 trader 想主要赚哪一段的钱；
  - 当前 RL 本体行为离这段钱有多远；
  - 这次修订是让行为更接近目标，还是更偏离目标。

当前已由本地三年只读数据与 RL-only run 共同支持的第一版结论：

1. `stable`
   - 跨年目标持有表达：
     - `20d > 10d > 5d`
     - `60d` 只保留为利润保留参考，不升格为主目标
   - 当前 RL-only 连续持有 run（近端正式主读口）：
     - 平均约 `1.364d`
     - 最长 `4d`
     - `run<=2d` 占比约 `87.9%`
   - 结论：
     - 当前 RL 本体显著短于目标风格；
     - 后续 reward / 参数修订应优先服务“少卖早、把中期利润更多留住”。

2. `trend`
   - 跨年目标持有表达：
     - `20d ~= 10d > 5d`
     - `60d` 保留为趋势续航参考，但不压成唯一目标
   - 当前 RL-only 连续持有 run（近端正式主读口）：
     - 平均约 `1.070d`
     - 最长 `3d`
     - `run<=2d` 占比约 `97.7%`
   - 结论：
     - 当前 RL 本体同样显著短于目标风格；
     - 后续修订重点不是一味拉长，而是让它更会拿 `10d / 20d` 的真趋势，少吃假突破回吐。

3. `opportunistic`
   - 跨年目标持有表达：
     - `10d > 5d > 20d`
     - 允许少量 `20d` 参考，用来防止把真龙头统一卖太早
   - 当前 RL-only 连续持有 run（近端正式主读口）：
     - 平均约 `1.061d`
     - 最长 `2d`
     - `run<=2d` 占比 `100%`
   - 结论：
     - 它是当前 4 个 trader 里唯一“明显偏短”仍与风格方向不冲突的角色；
     - 但当前 RL 本体仍比 `10d` 主机会窗更短，后续修订应回答“如何在不乱动的前提下，更接近高赔率机会窗”，而不是简单把它做成统一快进快出。

4. `explorer`
   - 跨年目标持有表达：
     - `20d > 10d > 5d`
     - `60d` 保留为修复续航参考
   - 当前 RL-only 连续持有 run（近端正式主读口）：
     - 平均约 `1.654d`
     - 最长 `4d`
     - `run<=2d` 占比约 `84.6%`
   - 结论：
     - 当前 RL 本体明显短于“修复确认后给时间”的目标；
     - 后续 reward / 参数修订应优先服务“试对后别太快切走”，而不是把它继续压成短打。

### A2. 从现在开始固定的统一纪律

1. 跨年持有目标，是正式设计目标，不是一次性研究备注。
2. `reward / 训练参数 / model gate / business advisory` 必须共用这一组目标窗口。
3. 后续若 RL-only 连续持有 run 与目标窗口长期明显背离，优先解释为：
   - reward 主目标不够强；
   - 或训练参数把风格冲淡；
   - 不能直接把门禁改回统一长窗或统一短窗。
4. 不把这组窗口目标写成“硬性持有满 N 天才允许卖”。
5. 不允许 downstream 业务噪音反过来重定义 trader 风格本体。

### B. 第一版窗口策略建议

| trader | model gate 主窗口 | model gate 辅窗口 | 暂不作为主门的窗口 | 当前读法 |
|---|---|---|---|---|
| `stable` | `5d` | `10d` + `20d` | `60d retention reference` + 统一 `120d recent market window` | 先看短中期利润保留，再看是不是能更久留住利润 |
| `trend` | `5d` + `10d` 双核心 | `20d` continuation reference | `60d` reference + 统一 `120d recent market window` | 重点考趋势初段到中段的延续质量 |
| `opportunistic` | `10d` | `5d` + 低权重 `20d` | `60d`、统一 `120d recent market window` | 重点考高赔率机会窗口，不鼓励机械长拿 |
| `explorer` | `20d` | `10d` + `60d repair reference` | `5d`、统一 `120d recent market window` | 重点考修复确认后的中期延续，不考短打 |

### C. 为什么先不把 `120d` recent market window 继续放进主门

当前已经可以明确：

- `120d` 是最近市场阶段窗口；
- 它不是：
  - trader 真实持仓周期；
  - 也不是 oracle 研究里每个 trader 的主要赚钱段；
- 因此：
  - `120d` 继续作为 `business advisory` 很合理；
  - 但继续作为全部 trader 共用的 `model gate` 主门，不合理。

### D. 第一版窗口治理纪律

后续正式实现前，先固定这 4 条：

1. 不把窗口理解成“固定持有 N 天奖励”
2. 不把 `60d` 直接升格为所有 trader 的主考核窗口
3. 不再让 `120d recent market window` 主导 `current` 替换
4. 每个 trader 至少明确：
   - `1` 个主窗口
   - `1~2` 个辅窗口
   - `1` 个只做 advisory 的市场阶段窗口

### E. `model_gate_v2` 语义修订建议（2026-05-25 只读收口）

这轮进一步确认一件事：

- `730d` 与 `120d` 都有研究价值；
- 但它们不应继续被读成：
  - trader 真实单票持有周期；
  - 或正式 `current` 替换的主考核窗口。

#### E1. 当前高置信结论

1. `730d`
   - 本质是长周期模型能力观察窗口；
   - 适合回答：
     - 这个模型是不是只会赚某一小段市场的钱；
     - 长周期 fee 后收益、回撤、风险调整收益是否站得住；
   - 不适合回答：
     - 单票真实会不会持有这么久。

2. `120d`
   - 本质是最近市场阶段窗口；
   - 适合回答：
     - 当前市场风格下，这个模型是否明显逆风；
     - 是否存在近期急性塌方；
   - 不适合继续作为全部 trader 共用的正式晋级主门。

3. 真实持有证据目前最硬的是 `opportunistic`
   - 已有只读证据支持：
     - 近端正式主读口下，连续持有 run 最长只有 `2d`
     - 更早期 reset/archive 读法里曾见到 `3d` 上限，但结论一致：真实 run 仍极短
     - `>=5d` 命中为 `0`
   - 因此：
     - `opportunistic` 若继续由 `120d/730d` 主导晋级，和真实业务语义明显脱节。

4. `stable / trend / explorer`
   - 当前更高置信的不是“真实持有 run 精确分布”；
   - 而是 oracle-first 与 reward 设计都持续支持：
     - `stable` 这一段属于早期中间判断；当前正式口径已改为 `20d > 10d > 5d`
     - `trend` 这一段属于早期中间判断；当前正式口径已改为 `20d ~= 10d > 5d`，并保留 `60d` 趋势续航参考
     - `explorer` 更像修复确认后的 `20d / 60d`

#### E2. 推荐的正式两层门

后续正式 `model_gate_v2` 建议改为两层：

1. **第一层：style-aligned 主门**
   - 只回答：
     - 这个 challenger 是否更会赚该 trader 本来该赚的钱。
   - 主窗口只允许从：
     - `5d`
     - `10d`
     - `20d`
     - `60d`
     中按 trader 选择。

2. **第二层：reference / advisory 层**
   - `120d recent market window`
     - 降级为 `business_advisory` 主体
     - 仅保留“急性塌方”风险提醒
   - `730d long horizon`
     - 降级为长周期参考层
     - 用于判断模型是否出现结构性退化
     - 不单独一票否决风格窗口已明显更强的 challenger

#### E3. 推荐窗口表（`model_gate_v2` 草案）

| trader | 主窗口 | 辅窗口 | 参考窗口 | 当前建议读法 |
|---|---|---|---|---|
| `stable` | `5d` | `10d` + `20d` | `60d` + `120d` advisory + `730d` long reference | 先看短中期利润保留，再看是否能更久留住利润 |
| `trend` | `5d` + `10d` 双核心 | `20d` | `60d` + `120d` advisory + `730d` long reference | 重点考真趋势初段到中段是否更能拿住 |
| `opportunistic` | `10d` 主核 + `5d` 强辅助 | `20d` 低权重 | `120d` advisory + `730d` long reference | 重点考高赔率机会窗口，不再被长窗总收益主导 |
| `explorer` | `20d` | `10d` + `60d` | `120d` advisory + `730d` long reference | 重点考修复确认后的中期延续，不考短打 |

#### E4. 门禁纪律修订建议

后续正式实现前，再固定这 5 条：

1. 不把 `730d` 再解释成真实持仓周期
2. 不把 `120d` 再作为全部 trader 共用的正式晋级主门
3. 不把窗口治理误写成“固定持有 N 天奖励/门禁”
4. `5/10/20/60` 只负责 trader 风格对齐，不替 selector / downstream 背锅
5. 若保留 recent hard floor，只允许定义为：
   - `当前市场阶段急性塌方保护`
   - 不再把它读成“trader 真实风格本体”

## 5.2D `4 trader` model gate / business advisory 契约表（可执行草案）

这一节开始把骨架压成后续可落代码的表，但仍然不先拍精确阈值。

### A. 统一字段纪律

后续无论哪个 trader，都先固定这 5 类字段：

1. `primary_windows`
   - 真正决定“模型是不是更会赚这类钱”的主窗口
2. `secondary_windows`
   - 辅助确认，不单独一票否决
3. `primary_metrics`
   - 主考核指标
4. `secondary_metrics`
   - 辅助解释指标
5. `advisory_only_metrics`
   - 只做风险提示，不阻断接班

### B. `stable`

| 项目 | 当前建议 |
|---|---|
| 风格定义 | 稳健质量持有腿，赚中期利润保留、浅回撤、少乱动的钱 |
| `primary_windows` | `20d` |
| `secondary_windows` | `10d`，`60d retention reference` |
| `primary_metrics` | `profitability_after_fee`、`risk_adjusted_return`、`max_drawdown`、`win_rate` |
| `secondary_metrics` | `trade_win_rate`、`turnover_cost_ratio`、利润回吐质量 |
| `advisory_only_metrics` | 统一 `120d recent market window`、执行摩擦、最近阶段风格逆风提示 |
| 当前读法 | 主门先看中期利润保留与稳健质量，最近 `120d` 只做提醒，不再主导接班 |

### C. `trend`

| 项目 | 当前建议 |
|---|---|
| 风格定义 | 趋势延续腿，赚趋势初段到中段延续的钱，少吃假突破回吐 |
| `primary_windows` | `20d` + `10d` 双核心 |
| `secondary_windows` | `60d continuation reference` |
| `primary_metrics` | `profitability_after_fee`、`risk_adjusted_return`、趋势期回吐控制、去风险质量 |
| `secondary_metrics` | `max_drawdown`、`win_rate`、`trade_win_rate`、`turnover_cost_ratio` |
| `advisory_only_metrics` | 统一 `120d recent market window`、当前趋势市场顺逆风、假突破噪音强弱 |
| 当前读法 | 主门重点考真趋势是否更能拿住，不再让统一最近窗口把趋势腿一票压死 |

### D. `opportunistic`

| 项目 | 当前建议 |
|---|---|
| 风格定义 | 受控进攻型机会腿，少出手，打高赔率、高确定性的前排机会 |
| `primary_windows` | `10d` |
| `secondary_windows` | `5d`，低权重 `20d` |
| `primary_metrics` | `profitability_after_fee`、`trade_win_rate`、`risk_adjusted_return`、机会窗赔率质量 |
| `secondary_metrics` | `win_rate`、`max_drawdown`、`turnover_cost_ratio`、是否在更少交易下仍保持正向 |
| `advisory_only_metrics` | 统一 `120d recent market window`、当前是否缺少高赔率机会、执行摩擦对高价票打折程度 |
| 当前读法 | 主门不再按 `60d` 或统一最近窗口主导，核心是“短中期机会窗是否更会赚钱，且不是靠乱动” |

### E. `explorer`

| 项目 | 当前建议 |
|---|---|
| 风格定义 | 结构修复确认腿，赚错杀修复、反转确认后逐步成立的钱 |
| `primary_windows` | `20d` |
| `secondary_windows` | `10d`，`60d repair reference` |
| `primary_metrics` | `profitability_after_fee`、`risk_adjusted_return`、回吐控制、修复失败去风险质量 |
| `secondary_metrics` | `max_drawdown`、`trade_win_rate`、`turnover_cost_ratio` |
| `advisory_only_metrics` | 统一 `120d recent market window`、修复腿是否普遍拿不到时间、执行摩擦对加仓节奏的打折 |
| 当前读法 | 主门重点考修复确认后的中期延续，不再让统一最近窗口或短打口径主导 |

### F. 当前明确降级出主门的指标

后续 4 个 trader 当前统一先降级出 `model gate` 主门的项：

1. 统一 `120d recent market window` 总收益
2. 过强业务落地噪音解释项
   - “当前市场阶段顺不顺”
   - “当前执行摩擦大不大”
3. 不分 trader 统一解释的近期窗口总分

这些项保留价值，但统一降级到：

- `business advisory`
- `model gate` 的辅助解释字段

不再作为最终 `promoted` 的主裁决来源。

### G. 当前与 reward / 训练的对应关系

后续正式实现前，先固定这 4 条：

1. `stable`
   - reward / 训练若强调利润保留
   - 主门就必须优先考 `20d` 中期利润是否留下来
2. `trend`
   - reward / 训练若强调真趋势延续
   - 主门就必须优先考 `10d / 20d` 的趋势延续质量
3. `opportunistic`
   - reward / 训练若强调少而精的机会窗
   - 主门就必须优先考 `10d` 机会质量，而不是统一长周期总收益
4. `explorer`
   - reward / 训练若强调修复确认后给时间
   - 主门就必须优先考 `20d` 修复后延续，而不是统一短打口径

### H. 当前还不能假装已经完成的事

虽然上面的契约已足够支持后续代码设计，但当前还不能假装下面两件事已经完成：

1. 没有完成 4 trader 对称的三年 formal 阈值校准
2. 没有完成正式 `model_gate_profile` 的代码接线

因此当前正确读法是：

- 契约层已经可以收口；
- 阈值层后续仍需保持保守、可回退；
- 正式代码实现应按“先并存、再切换”的最小卡推进。

### I. 第一轮与第二轮的边界（本轮评审后修订）

基于当前代码现状与本轮外部评审，后续正式实施必须拆成两轮，不允许混写成一步到位。

#### `V1` 第一轮：先拆职责，不假装已经实现 trader 主窗口

`V1` 只解决一件事：

- 把“正式接班裁决”与“当前市场阶段/执行摩擦提示”拆开。

`V1` 当前允许使用的指标，只能来自现有稳定管线：

1. `profitability_after_fee`
2. `recent_profitability_after_fee`
   - 当前真实来源仍是：
     - `current_market_window_days=120`
3. `max_drawdown_mean`
4. `win_rate_mean`
5. `risk_adjusted_return_mean`
6. `turnover_cost_ratio`

`V1` 的正确读法是：

- 已经按 `4 trader` 分 profile；
- 已经把 `model gate` 与 `business advisory` 拆开；
- 但还**没有**在代码里真正实现：
  - `10d / 20d / 60d` 的 trader 主窗口考核。

#### `V2` 第二轮：补齐 trader 主窗口指标管线，再落真正窗口门

只有当后续确认：

1. `offline_eval`
2. `challenger_summary`
3. `promotion evidence / manifest`

都能稳定给出各 trader 所需窗口指标后，才允许进入 `V2`：

- `stable`
  - 重点落实 `20d`
- `trend`
  - 重点落实 `10d / 20d`
- `opportunistic`
  - 重点落实 `10d`
- `explorer`
  - 重点落实 `20d`

当前统一纪律：

- `V1` 不得冒充已经完成 trader 主窗口落地；
- `V2` 未开之前，`5.2C / 5.2D` 里的窗口表是契约目标，不是现有代码事实。

## 6. 当前禁止误读

1. 本文不是新的正式治理母文档
2. 本文不是新的主线入口
3. 本文不是“业务门禁废除方案”
4. 本文不是“继续拍脑袋改 reward”的入口

## 7. 最小正式实施卡（第一版草案）

### 7.1 目标

在**不新开第二套正式主链**的前提下，把当前 `promotion_decision` 从“混合门”拆成：

1. `model_gate`
   - 唯一决定：
     - 是否替换正式 `current`
2. `business_advisory`
   - 只读参考：
     - 当前业务阶段风险
     - 当前执行摩擦提示
     - 当前市场阶段适配提示

### 7.2 实现位置

- 继续集中在：
  - `zservices/training/rl_training_runtime_promotion.py`

当前统一原则：

- 不新建第二套 `promotion` 脚本
- 不改训练入口主链
- 不改 registry 落盘路径

### 7.2A 同轮前置文档同步（本轮评审后升级为必做项）

当前判断：

- 这一条建议属实，且应直接采纳。

后续只要开始正式代码实施，必须同轮同步这两份正式治理文档：

1. [docs/architecture/PROJECT_CONTRACTS.md](/G:/gp/trad/docs/architecture/PROJECT_CONTRACTS.md)
   - 至少同步 `6.1.1 统一冠军替换门`
2. [docs/architecture/RL_TRAINING_GOVERNANCE.md](/G:/gp/trad/docs/architecture/RL_TRAINING_GOVERNANCE.md)
   - 至少补一张 `4 trader` 契约总表

当前不建议新开第三份正式治理母文档。

人话：

- 第一轮代码卡不能只改研究子文档和代码；
- 否则会出现：
  - 研究稿一套
  - 正式契约一套
  - 代码又一套

这违反当前项目“契约优先于实现”的主线纪律。

### 7.3 结构调整建议

#### A. 保留现有 compare summary 构造

- 保留：
  - `challenger_compare_summary`
  - `compare_score_formula`
  - `legacy_compare_decision`
- 原因：
  - 这些已经是现有稳定证据层；
  - 只需要把后续裁决拆分，不需要推倒重来。

#### A1. 当前代码里的真实接线点

基于：

- `zservices/training/rl_training_runtime_promotion.py`

当前最小实施必须围绕下面 5 个 helper 展开：

1. `_resolve_release_gate_profile(...)`
   - 当前职责：
     - 返回 trader 相关的 release gate profile
   - 当前问题：
     - `stable` 单独一套
     - 其余 `3` 个 trader 仍共用一套
2. `_build_periodic_scratch_challenger_metric_breakdown(...)`
   - 当前职责：
     - 把长周期收益、最近窗口收益、回撤、胜率、RAR、成本打成统一分数
   - 当前问题：
     - 混合了 `model gate` 与 `business advisory` 的职责
3. `_apply_training_release_gate(...)`
   - 当前职责：
     - 合成 `legacy_compare_*`
     - 计算 `release_gate_*`
     - 最终直接改写 `promoted`
   - 当前问题：
     - 这里是当前“混合门”真正落地的位置
4. `_evaluate_promotion_decision(...)`
   - 当前职责：
     - 组织 challenger vs incumbent compare
     - 最终统一走 `_apply_training_release_gate(...)`
   - 当前读法：
     - 是裁决流入口，但不是最佳拆分点
5. `_evaluate_registry_write_gate(...)`
   - 当前职责：
     - 只看 `promotion_decision.promoted`
   - 当前读法：
     - registry write gate 本身很干净
     - 后续最小改法应优先复用这一点

当前结论固定为：

- 第一轮正式实施不应重写整个 promotion 流；
- 只应在 `_apply_training_release_gate(...)` 这一层，把“混合门”拆成：
  - `model_gate`
  - `business_advisory`
  - 然后把 `promoted` 改由 `model_gate_passed` 驱动。

#### B. 新增 `model_gate_profile`

- 按 trader 分 profile
- 由同一个中心函数统一返回
- 未来字段建议：
  - `model_gate_version`
  - `model_gate_profile_id`
  - `primary_metrics`
  - `secondary_metrics`
  - `window_policy`
  - `thresholds`

#### B1. 第一轮建议的真实做法

第一轮不建议直接删掉 `_resolve_release_gate_profile(...)`。

更稳妥的最小做法是：

1. 新增：
   - `_resolve_model_gate_profile(...)`
2. 保留：
   - `_resolve_release_gate_profile(...)`
3. 让旧函数继续服务：
   - `legacy_release_gate_*` 兼容字段
4. 让新函数服务：
   - `model_gate_*` 正式接班字段

当前这样做的原因：

- 改动最小；
- 历史字段不会丢；
- 后续可以并存一段时间再决定是否彻底退役旧 release gate profile。

#### B2. `4 trader` profile 必须在第一轮显式落地

当前判断：

- 这一条建议属实，且应直接采纳。

第一轮代码卡里，`_resolve_model_gate_profile(...)` 不允许继续保留：

- `stable` 一套
- 其余 `3` 个 trader 共用一套

第一轮最少也要显式返回 4 套骨架：

1. `stable_model_gate_v1`
2. `trend_model_gate_v1`
3. `opportunistic_model_gate_v1`
4. `explorer_model_gate_v1`

但要注意：

- `v1` 的“4 套 profile”说的是：
  - trader 分层已经落地
- 不是说：
  - `10d / 20d / 60d` 主窗口已经全都在代码里实现。

当前推荐做法：

- `V1` 先用现有稳定指标做 4 套不同权重/阈值 profile；
- `V2` 再补真正的 trader 主窗口指标。

#### C. 新增 `business_advisory_profile`

- 同样按 trader 分 profile
- 但不参与 `promoted` 决策
- 未来字段建议：
  - `business_advisory_version`
  - `business_advisory_profile_id`
  - `market_stage_metrics`
  - `execution_friction_metrics`
  - `recent_window_metrics`

#### C1. 第一轮 advisory 的边界

第一轮 `business_advisory` 只做三类提示，不做复杂 serving：

1. `recent_window_headwind`
   - 最近市场阶段是否逆风
2. `execution_friction_warning`
   - 当前执行摩擦是否偏大
3. `style_market_mismatch_hint`
   - 当前 trader 风格是否处在明显不友好的市场段

第一轮明确不做：

1. 不做自动调权
2. 不做自动降预算
3. 不做自动阻断 promotion
4. 不引入新的外部数据源

当前统一读法：

- `business_advisory` 第一轮就是解释层；
- 目的是把今天“不适合接班”和“今天接班但要谨慎看”拆开。

#### C2. 本卡不解锁 reward / observation / action_space 调尺度

当前判断：

- 这一条建议属实，且应直接采纳。

后续在 `4.3.8` 落地时，必须明确：

- 本卡只拆门；
- 不解锁：
  1. `reward` 新尺度
  2. `observation` 新字段
  3. `action_space` 新行为
  4. 自动调权 / 自动降预算

人话：

- 这张卡只解决“谁决定接班”；
- 不顺手放开别的训练或交易尺度。

#### D. `promotion_decision` 的新字段建议

未来建议新增：

- `model_gate_passed`
- `model_gate_reason`
- `model_gate_score`
- `model_gate_score_delta`
- `model_gate_metric_breakdown`
- `business_advisory_level`
- `business_advisory_reasons`
- `business_advisory_metrics`
- `legacy_release_gate_passed`
- `legacy_release_gate_reason`

并把最终裁决改成：

- `promoted = model_gate_passed`

#### D1. 第一轮字段级最小卡

第一轮建议追加，但不强制一次加满所有理想字段。

建议按下面两层追加：

**第一层：必须有**

- `model_gate_profile_id`
- `model_gate_passed`
- `model_gate_reason`
- `model_gate_metric_breakdown`
- `business_advisory_level`
- `business_advisory_reasons`
- `legacy_release_gate_passed`
- `legacy_release_gate_reason`

**第二层：有余力再加**

- `model_gate_score`
- `model_gate_score_delta`
- `business_advisory_profile_id`
- `business_advisory_metrics`

当前建议这样分层的原因：

- 第一层已经足够驱动正式接班
- 第二层主要提升读板解释性
- 可以减少第一轮实现风险

#### D2. 现有字段的保留/改名建议

第一轮不建议删除现有这些字段：

- `release_gate_passed`
- `release_gate_decision_reason`
- `release_gate_metric_breakdown`

但建议在内部读法上统一降级为：

- `legacy_release_gate_passed`
- `legacy_release_gate_reason`
- `legacy_release_gate_metric_breakdown`

是否真的改字段名，第一轮可以分两步：

1. manifest 里先并存：
   - 新字段 + 旧字段
2. 后续确认无消费者依赖旧字段后，再讨论是否外显改名

#### D3. `model_gate` 内必须保留一条“急性塌方”硬门槛

当前判断：

- 这一条建议属实；
- 但应修订后采纳，而不是直接把“近期窗口全部恢复成主门”。

当前推荐做法：

- `business_advisory` 继续保持 non-blocking；
- 但 `model_gate.thresholds` 内保留一条只挡“塌方级别退化”的 hard floor。

`V1` 由于当前稳定可用的近期指标仍是：

- `recent_profitability_after_fee`
  - 来源：`current_market_window_days=120`

因此第一轮最稳妥的 hard floor 建议是：

- `recent_profitability_after_fee_delta >= negative_floor`

其中：

- `negative_floor`
  - 不能写成 `0`
  - 也不能放到“随便多负都行”
  - 必须在后续“指标管线对账卡”后保守设定

当前统一读法：

- 这条 hard floor 只负责挡“明显塌方”；
- 不负责把最近窗口重新抬回主裁决中心。

因此：

- `123-1` 的这一条建议，采纳；
- 但采用“保留急性塌方 hard floor”的修订版，而不是把 recent 重新变成全面主门。

#### D4. trader 主窗口指标管线必须先对账，再落阈值

当前判断：

- 这一条建议属实，且应直接采纳。

在任何 `V2` 窗口门落代码前，必须先补一张小卡，对账下面三层是否真能稳定吐出所需指标：

1. `offline_eval`
2. `challenger_summary`
3. `promotion_decision / manifest / evidence`

对账目标：

- `stable`
  - `20d / 10d / 60d retention`
- `trend`
  - `20d / 10d / 60d continuation`
- `opportunistic`
  - `10d / 5d / 20d`
- `explorer`
  - `20d / 10d / 60d repair`

当前统一纪律：

- 没做完这张对账卡前，不允许把 `5.2C` 的窗口表直接写成正式阈值。

#### D4A. `2026-05-25` 只读对账结论

本轮已按代码现状把 `V2` 前置缺口缩小到可执行范围，结论如下。

1. `offline_eval` 层
   - **已由代码支持的结论**
     - 当前正式训练链已经具备“按窗口裁剪 symbol map 后复用同一套 `_eval_once(...)`”的能力；
     - 现有实现不是不会做多窗口，而是**当前只实际跑了两套**：
       - `long_eval_symbol_map`
       - `recent_eval_symbol_map`
   - 代码锚点：
     - `zservices/training/rl_training_runtime_data.py::_clip_symbol_map_to_recent_window(...)`
     - `zservices/training/rl_training_runtime_eval.py::_build_eval_symbol_maps(...)`
     - `zservices/training/rl_training_runtime.py` 中 `eval_metrics / recent_eval_metrics` 两次 `_eval_once(...)`
   - 人话：
     - 评估引擎本身不用重写，`V2` 可以直接复用现有 eval，只需要再补 `10d / 20d / 60d` 的窗口裁剪与聚合。

2. `challenger_summary` 层
   - **已由代码支持的结论**
     - 当前 `challenger_compare_summary` 只稳定产出：
       - `recent_horizon_window_days = 120`
       - `recent_profitability_*`
       - `recent_compare_status`
     - 这些字段来自：
       - `zservices/training/rl_training_runtime_eval_diagnostics.py::_build_post_eval_gate_and_compare_payloads(...)`
   - **明确缺口**
     - 当前还**没有** trader 主窗口事实字段，例如：
       - `window_10d`
       - `window_20d`
       - `window_60d`
       - 或对应的 `retention / continuation / repair` 口径摘要
   - 人话：
     - `V2` 的主缺口不在 promotion，而在 compare summary 还没把 trader 主窗口事实吐出来。

3. `promotion_decision / manifest / evidence` 层
   - **已由代码支持的结论**
     - `promotion_decision`
     - `manifest.metadata.compare_summary`
     - `runtime_metadata.compare_summary`
     - `registry incumbent.summary`
     - `promotion_evidence` 读取链
     - 当前都只是**透传已有 compare summary**
   - 代码锚点：
     - `zservices/training/rl_training_runtime_metadata.py`
     - `zservices/training/rl_training_runtime_registry.py`
     - `zservices/trading/promotion_evidence_service.py`
   - 结论：
     - 这几层当前**不是结构 blocker**；
     - 只要 `challenger_compare_summary` 补出新窗口字段，后段大概率不用大改。

4. 当前 `V2` 最小实施点
   - 推荐顺序固定为：
     1. 先在 eval 层补 trader-aware 多窗口评估事实
     2. 再把这些窗口事实写入 `challenger_compare_summary`
     3. 然后只在 `model_gate` 中切换读取新字段
   - 当前**不建议**先动：
     - `promotion_decision` 结构
     - `registry_write_gate`
     - `promotion_evidence` 裁决逻辑
     - reward / observation / action_space

5. 当前最小卡建议
   - `V2-card-1`：
     - 在 `rl_training_runtime_eval.py / rl_training_runtime_eval_diagnostics.py` 增加多窗口 eval summary
     - 先补事实字段，不改门禁
   - `V2-card-2`：
     - 在 `rl_training_runtime_promotion.py` 的 `model_gate_profile` 中改为按 trader 主窗口读新字段
     - 再做阈值校准与最小测试

当前统一读法：

- `V2` 不是“重做 promotion 链”；
- 而是“先补 eval/summary 事实，再让 gate 读取这些事实”；
- 因此 `V2` 的第一张卡是**评估事实层小卡**，不是门禁大改卡。

#### D4B. `V2-card-1` 已完成（2026-05-25）

本轮已完成 `V2-card-1`，当前代码状态如下：

1. `rl_training_runtime.py`
   - 已在正式 eval 流程中补跑：
     - `5d`
     - `10d`
     - `20d`
     - `60d`
   - 这些窗口当前仍复用同一套 `_eval_once(...)`，没有引入第二套评估引擎。

2. `rl_training_runtime_eval.py`
   - 已新增 `eval summary` helper，用于把窗口评估结果压成稳定 facts-only 摘要。

3. `rl_training_runtime_eval_diagnostics.py`
   - 已把多窗口窗口事实写入：
     - `challenger_compare_summary.trader_window_eval_summaries`

4. 当前窗口事实字段语义
   - 当前只是“统一窗口评估事实摘要”：
     - `window_5d`
     - `window_10d`
     - `window_20d`
     - `window_60d`
   - 还不是：
     - `stable/trend/opportunistic/explorer` 各自正式主门
   - 人话：
     - 现在是先把原材料送到 compare summary；
     - 下一张卡才是让各 trader 的 gate 真正按这些原材料来读。

5. 验证状态
   - Docker / `app`：
     - `pytest tests/zservices/training/test_rl_training_runtime.py -q` passed
   - 当前 `V2-card-1` 已满足“正式事实层已落地”的最小验收。

#### D4C. `V2-card-2` 已完成（2026-05-25）

本轮已完成 `V2-card-2`，当前正式代码收口如下：

1. `model_gate` 已按 trader 主窗口读取 `trader_window_eval_summaries`
   - `stable`：
     - `primary = window_20d`
     - `secondary = window_10d`
     - `tertiary = window_60d`
   - `trend`：
     - `primary = window_20d`
     - `secondary = window_10d`
     - `tertiary = window_60d`
   - `opportunistic`：
     - `primary = window_10d`
     - `secondary = window_5d`
     - `tertiary = window_20d`
   - `explorer`：
     - `primary = window_20d`
     - `secondary = window_10d`
     - `tertiary = window_60d`

2. 本轮阈值校准只做最小收口
   - 不改 `promotion_evidence` 裁决结构
   - 不改 `business_advisory` 只读解释语义
   - 不把 secondary window 升级成通用硬门
   - 只保留两类硬门：
     - 原有质量 / compare ready / drawdown / cost 底线
     - `recent_profitability_after_fee` 的急性塌方 hard floor

3. 本轮实际校准结果
   - `challenger_total_score_min` 收口到更保守的 `56.0`
   - `score_delta_min` 按 trader 分层：
     - `trend = 1.5`
     - `stable = 1.0`
     - `explorer = 1.0`
     - `opportunistic = 0.5`
   - `primary_window_profitability_after_fee_delta_min`
     - 只保留在 `opportunistic`
     - 其余 trader 改为参考分，不单独硬拦

4. 当前统一读法
   - `V2-card-2` 做的不是“重做 promotion 链”
   - 而是把：
     - trader-aware 多窗口 eval facts
     - trader-aware model gate
     在正式代码里真正接起来
   - 人话：
     - 现在模型晋级时，已经开始按不同 trader 真正看不同持仓节奏窗口；
     - 但近期急性塌方仍会被挡住；
     - `business_advisory` 仍只负责解释，不再反向决定是否 promote。

6. 2026-05-28 收口补充
   - incumbent 不再允许从旧 `730d/120d` 根节点摘要回退冒充 `window_20d / window_10d / window_60d`
   - `profitability_after_fee_delta_negative` 不再作为正式硬门；根节点总收益只保留解释价值
   - `60d` 继续保留为持续性参考，不再承担硬拦截职责
   - 正式主收益锚调整为：
     - `rolling_20d_profitability_after_fee_p50`
     - `rolling_20d_profitability_after_fee.mean` 已退役；缺失 `p50` 时按缺证处理，不再 fallback
     - `eval_profitability_after_fee_20d_equivalent` 已退役；现行实现不再新写出，也不再参与正式门禁/摘要/UI 主链
   - 正式辅助窗口口径调整为“邻域聚合窗口（approx / band windows）”：
     - `band_5d = 4-6d`
     - `band_10d = 8-12d`
     - `band_20d = 18-22d`
     - `band_60d = 55-65d`
   - 其中 `band_10d / band_60d` 仅做辅助参考，不再作为缺窗硬拦截；在正式 `v2 model_gate_profile` 中，它们也不再承担拦门分值，只保留解释和诊断展示。
   - `fixed_window_profitability_after_fee_20d` 已退出现行写链；当前只作为旧 history/replay 可能出现的历史字段，不再进入 `model_gate_metric_breakdown`、compare summary 或训练结果默认解释层
   - 人话：
     - 现在主门只看“完整 eval 窗里这位 trader 的 rolling 20d 费后收益中位数/均值”，不再回退到 20 个交易日等效收益；
     - 这样看的是完整交易序列里的真实赚钱能力，不是只盯某个固定持仓窗口；
     - 近似 `5/10/20/60` 日窗口现在会按邻域聚合窗口来读，不再机械卡单点；
     - 固定 20 日窗口收益现在只算历史兼容痕迹，不再替代主收益门，也不再作为现行辅助窗口口径写回新产物；
   - `avg_monthly_return_20d` 这个名字已经退役，不再作为现行实现口径。
7. 2026-05-30 收口补充
   - 正式 `model_gate` 已继续收口到“真钱能力优先”：
   - `rolling_20d_profitability_after_fee_p50` 作为正式主收益门；
     - `5d / 10d / 20d / 60d` 邻域窗口只保留为 trader 风格辅助解释，不再承担赚钱硬门；
     - `stable` 的风格辅助口径同步改回更接近 `20d > 10d > 5d`，不再把 `5d` 当成正式主赚钱风格。

5. 验证状态
   - Docker / `app`：
     - `pytest tests/zservices/training/test_rl_training_runtime.py -q` passed
   - 当前 `V2-card-2` 已满足“主窗口接线 + 最小阈值校准”的最小验收。

当前下一步固定为：

- 直接进入 `V2-card-2`
  - 让 `model_gate_profile` 改按 trader 主窗口读取：
    - `stable`
    - `trend`
    - `opportunistic`
    - `explorer`
  - 再做最小阈值校准和测试

### 7.4 保留兼容字段

为了不破坏现有读板、manifest、history、UI：

- `legacy_compare_promoted`
- `release_gate_passed`
- `release_gate_decision_reason`
- `release_gate_metric_breakdown`

建议继续保留一段时间，但统一降级为：

- 历史兼容字段
- 解释层字段
- 不再作为正式接班唯一依据

### 7.4A 第一轮代码改动顺序建议

第一轮正式实施建议按下面顺序改，避免一次大改：

1. 先新增 profile resolver
   - `model_gate_profile`
   - `business_advisory_profile`
2. 再新增两个 builder
   - `model_gate_metric_breakdown`
   - `business_advisory_payload`
3. 最后只改 `_apply_training_release_gate(...)`
   - 保留 legacy compare / legacy release gate
   - 新增 model gate / advisory
   - 把 `promoted` 改由 `model_gate_passed` 驱动

当前不建议第一轮直接改：

- `_evaluate_registry_write_gate(...)` 的结构
- compare summary 的生成方式
- 训练入口
- registry 路径

### 7.4B 当前不采纳的建议

本轮评审里，有一条建议当前不纳入第一轮实施卡：

1. `promote` 后若两轮真钱评估失败，自动回退到 default profile

当前判断：

- 问题意识合理；
- 但第一轮不采纳。

原因：

1. 这会新增一层新的自动流程
2. 当前主矛盾仍是“先把混合门拆干净”
3. 若在第一轮同时加自动回退，容易把问题从“门禁职责”扩成“发布编排新系统”

当前更稳妥的做法：

- 第一轮先保留人工 review / 现有证据链回退；
- 自动回退若未来仍有必要，再单独立题。

### 7.5 registry write gate 的调整原则

当前 registry write gate 只认：

- `promotion_decision.promoted`

因此后续最小改法是：

- 不改 registry write gate 的结构职责
- 只改它读取的 `promoted` 来源
- 即：
  - `promoted` 改由 `model_gate_passed` 驱动

这样最省心，也最不容易脑裂。

### 7.5A 为什么 registry write gate 基本可以不动

当前代码里：

- `_evaluate_registry_write_gate(...)`
  - 本身只看：
    - `promotion_decision.promoted`

这意味着第一轮最小落地只需要保证：

- `promotion_decision.promoted = model_gate_passed`

就可以让 registry write gate 自动沿新语义工作。

当前结论：

- registry write gate 不是当前主矛盾；
- 真正要拆的是 `_apply_training_release_gate(...)` 里的混合裁决逻辑。

### 7.6 第一轮不做的事

第一轮正式实施卡明确不做：

1. 不同时重写 compare summary
2. 不同时重写 reward
3. 不同时重写 observation
4. 不同时引入 team / offline_eval / equal_weight 到 model gate 主判定
5. 不在第一轮就做复杂市场状态分段 serving

### 7.6A 第一轮最小验收条件

后续真写代码时，第一轮最小验收只看 4 件事：

1. `promotion_decision` 同时写出：
   - `legacy_compare_*`
   - `legacy_release_gate_*`
   - `model_gate_*`
   - `business_advisory_*`
2. `promoted` 的来源已切到：
   - `model_gate_passed`
3. `_evaluate_registry_write_gate(...)` 无需结构改动即可继续工作
4. 对旧 manifest / history / 读板消费者不产生结构性破坏

并额外增加 2 条：

5. 对历史 batch fixture 或固定样本重放时：
   - `legacy_compare_*`
   - `release_gate_*`
   的字段值与切换前保持一致
6. 第一轮实现后，仍能明确证明：
   - 本卡没有顺手放开 `reward / observation / action_space`

人话：

- 第一轮不追求“门禁最聪明”；
- 只追求“职责拆干净，能稳定接线，能简单回退”。

### 7.7 回退边界

若第一轮实现不成立，回退必须简单：

1. 保留现有 `legacy release gate` 计算
2. 新增字段允许保留，但不启用
3. `promoted` 可直接退回旧来源

也就是说：

- 先做“并存”
- 再做“切换”
- 不直接一次性替换全部旧逻辑

### 7.7A 推荐实施步骤（代码层）

后续进入代码实施时，当前推荐顺序固定为：

1. 在 [zservices/training/rl_training_runtime_promotion.py](/G:/gp/trad/zservices/training/rl_training_runtime_promotion.py) 内追加：
   - `model_gate_profile`
   - `business_advisory_profile`
2. 保留现有 `release_gate_*` 计算，作为 legacy 兼容层
3. 在 `_apply_training_release_gate(...)` 内：
   - 先生成 `legacy_release_gate_*`
   - 再生成 `model_gate_*`
   - 再生成 `business_advisory_*`
   - 最后统一：
     - `promoted = model_gate_passed`
4. 保持 `_evaluate_registry_write_gate(...)` 不改结构
5. Docker 内做最小训练/manifest 验证，确认字段落盘与回退都正常

### 7.7B 推荐正式落地顺序（本轮评审后修订）

当前推荐顺序固定为：

1. 先补前置文档同步
   - `PROJECT_CONTRACTS.md 6.1.1`
   - `RL_TRAINING_GOVERNANCE.md` trader 契约总表
2. 再做 `V1`
   - `4 trader` 独立 `model_gate_profile`
   - `business_advisory_profile`
   - `promoted = model_gate_passed`
   - 保留一条“急性塌方” hard floor
3. `V1` 稳定后，再开 `V2`
   - trader 主窗口指标管线对账
   - 再决定 `10d / 20d / 60d` 的正式阈值落地

当前不允许：

- 跳过前置文档同步直接改代码
- 把 `V1` 写成已经完成 trader 主窗口门
- 在 `V1` 同轮顺手放开 reward / observation / action_space

## 7. 下一步

1. 本节保留为早期设计推进记录，当前不再作为实施顺序
2. 当前有效下一步以 `8.10A / 8.10B` 为准
3. `score_delta_min` 冻结、统一默认配方接线与 `1000K+250K` 统一正式重训都已完成，不再重复执行“先 replay 扩样本、再准备重训”的旧顺序

## 8. `V3-card-1` 回撤联动门与窗口计分去饱和修订卡（2026-05-26，已实现首轮收口）

### 8.1 方案名与标题

- 方案名：`model_gate_v2_v3_card_1`
- 方案标题：`回撤联动门与窗口计分去饱和最小修订卡`

本卡不是新主线。

- 它仍然挂在：
  - `fix-celue-1 -> RL 模型门 / business advisory 统一治理`
- 它解决的是 `V2-card-2` 正式长跑后暴露出来的两个新问题：
  - 回撤硬门过于一刀切，误伤“收益明显更强但回撤只适度放大”的 challenger；
  - `trend / opportunistic / explorer` 的主窗口收益计分区间复用了长周期区间，高位直接封顶，导致更强 challenger 的窗口优势进不到 `score_delta`。

本版 `review v1.1` 已吸收两份外部审阅意见后的高置信修订：

1. `explorer` 的补偿带不再使用过窄的 `0.05 -> 0.06`
2. 明确保留“急性塌方” hard floor，不允许被回撤补偿带覆盖
3. `score_delta_min` 不允许直接把 `V2-card-2` 旧值当最终正式新值；必须在本卡首轮实现后继续按可得高预算样本重标定
4. `V3` 实现时必须同步覆盖 `_apply_training_release_gate(...)` 与 `_evaluate_promotion_decision(...)`
5. 先补可回放重判工具、测试清单和实施时的契约文档同步要求

### 8.1A 实现状态（2026-05-26）

当前本卡已完成首轮实现与只读重判：

1. 代码已落到
   - [zservices/training/rl_training_runtime_promotion.py](/G:/gp/trad/zservices/training/rl_training_runtime_promotion.py)
2. 工具已补齐
   - [tools/replay_model_gate_v3.py](/G:/gp/trad/tools/replay_model_gate_v3.py)
3. Docker 主测试已补齐并通过
4. 首轮只读 replay 已完成
   - `cycle_id = mgv2_prod_500k120k_retry1`
   - `4` 个高预算 run 中：
     - `explorer`：`model_gate_passed` 从 `False -> True`
     - `opportunistic`：继续不过
     - `stable`：首轮 replay 一度暴露出 `120d recent` 与主风格窗口不一致；同日已把这条线退回 `business_advisory`
     - `trend`：窗口去饱和后 `score_delta` 已转正，但仍因回撤超过 `hard_cap` 且 `RAR delta < 0` 不过
5. 因此当前高置信结论是：
   - `V3-card-1` 已修正“窗口封顶失真”和“回撤单值误杀”这两个结构问题；
   - 但 `score_delta_min` 还不能只靠这 `4` 个样本直接冻结正式新值，仍需继续扩到当前可得的完整高预算 batch 全量重判。

### 8.2 实施前诊断与实施后复核

基于 `2026-05-25` 可信高预算批次 `mgv2_prod_500k120k_retry1` 的 4 个 run，下面这组事实分成两层读：

1. 实施前诊断：
   - 用来解释为什么要做 `V3-card-1`
2. 实施后复核：
   - 用 `tools/replay_model_gate_v3.py` 重放确认修订后究竟是谁真翻转、谁仍不过

当前统一读法：

- `trend / explorer` 的窗口封顶失真确已修正；
- `stable` 的“回撤硬门误杀”已修正；
- `120d recent` 不再留在正式 `model_gate`，当前只保留为 `business_advisory` 提示；
- `opportunistic` 仍是主窗口自身退化，不属于本卡要放松的对象。

1. `stable`
   - 实施前诊断指向“被过严回撤硬门误杀”。
   - 关键事实：
     - fee 后总收益增量约 `+0.3307`
     - `5d` 主窗口增量约 `+0.0571`
     - `10d` 辅窗口增量约 `+0.0464`
     - `RAR` 增量约 `+0.2263`
     - `model_gate_score_delta = +5.0219`
     - 最大回撤增量约 `-0.0500`
   - 当日进一步收口后：
     - 已不再因 `max_drawdown_degraded_too_much` 失败；
     - `120d recent` 也不再作为正式主门硬失败。

2. `trend`
   - 不是“收益没提升”，而是“主窗口收益提升后被计分封顶吃掉，同时回撤也恶化过深”。
   - 关键事实：
     - fee 后总收益增量约 `+0.2429`
     - `20d` 主窗口增量约 `+0.1299`
     - `10d` 辅窗口增量约 `+0.1073`
     - 但 `model_gate_score_delta = -1.7828`
   - 当前负向 `score_delta` 不是高置信业务结论，而是高位计分饱和后的结构性失真。

3. `explorer`
   - 与 `trend` 同类，也暴露出“窗口收益明显更强，但窗口分数已封顶”的问题。
   - 关键事实：
     - fee 后总收益增量约 `+0.4279`
     - `20d` 主窗口增量约 `+0.1535`
     - `10d` 辅窗口增量约 `+0.0370`
     - 但 `model_gate_score_delta = -0.6927`

4. `opportunistic`
   - 这次不是门禁误杀，而是主窗口自身退化。
   - 关键事实：
     - fee 后总收益增量约 `+0.4856`
     - 但 `10d` 主窗口增量约 `-0.0458`
     - `5d` 辅窗口增量约 `-0.0009`
   - 因此本卡不允许为了放过 `opportunistic` 而顺手放松主窗口纪律。

### 8.3 本卡目标

本卡只解决两件事：

1. 把“合理承担更多回撤换取明显更高收益”和“风险释放过头”拆开。
2. 让主窗口分数重新具备区分更强 challenger 的能力，不再被高位封顶吃掉。

本卡明确不做：

1. 不改 reward
2. 不改 observation
3. 不改 selector
4. 不改 downstream
5. 不顺手重训

### 8.4 回撤门修订原则

#### 8.4A 不采纳的简单方案

当前不建议直接采用以下简化方案：

1. 只把 `max_drawdown_degrade_tolerance` 统一放大
   - 原因：
     - 会把 `stable` 与 `trend` 这两类不同问题混成一个问题；
     - 也会让 `opportunistic` 这种主窗口退化 challenger 更容易靠别的长处混过去。

2. 只用单一 `收益增量 / 回撤增量` 比值做硬门
   - 原因：
     - 分母很小时不稳定；
     - 不区分 trader 风格；
     - 不看主窗口是否也变强；
     - 容易让“长窗更赚钱但风格主窗口变差”的 challenger 假通过。

#### 8.4B 推荐正式结构

本卡建议把当前单层回撤硬门改成三段式：

1. 第一段：`soft_tol`
   - 在容忍带内，不因回撤略增直接失败。

2. 第二段：`compensation_band`
   - 当回撤恶化超过 `soft_tol` 但未超过 `hard_cap` 时：
     - 允许 challenger 继续竞争；
     - 但必须证明“收益提升足以补偿这段新增回撤”。

3. 第三段：`hard_cap`
   - 一旦超过 `hard_cap`，仍然直接失败。

4. 第四段：`recent_cliff_floor`
   - 无论是否进入补偿带；
   - 只要近期市场阶段表现出现“急性塌方”；
   - 仍然直接失败。

人话：

- 回撤补偿带只解决“多承担一点波动，是否换来了更值钱的收益”；
- 不解决“最近阶段已经明显塌了”的问题；
- `recent` 维度仍保留为安全底线，而不是重新升格为主裁决中心。

#### 8.4C 补偿条件

进入 `compensation_band` 后，正式口径改成“收益优先，但必须证明这段新增回撤买得值”，而不是继续把 `RAR delta >= 0` 当单独硬门。

后续同一批 compare 产物里，必须使用同一窗口、同一 fee 后收益口径、同一回撤统计口径，统一读取下面 4 组值：

1. `profitability_after_fee_delta`
2. `primary_window_profitability_after_fee_delta`
3. `max_drawdown_degradation`
4. `risk_adjusted_return_delta`

其中第 `4` 项保留，但默认降级为辅助参考，不再单独一票否决。

正式通过条件改成同时满足：

1. `profitability_after_fee_delta >= required_profit_delta`
2. `primary_window_profitability_after_fee_delta >= required_primary_delta`
3. `profit_per_drawdown = profitability_after_fee_delta / max_drawdown_degradation >= required_profit_per_drawdown`
4. `risk_adjusted_return_delta >= required_rar_floor`

其中：

- `required_rar_floor` 默认只做“不能明显塌方”的地板；
- 不再要求所有 trader 都必须 `RAR delta >= 0`
- 当收益明显更高、主窗口也更强、且回撤恶化仍在补偿带内时，允许 `RAR` 小幅负值，但不允许出现材料性塌陷。

人话：

- 不只看“总收益是不是更高”；
- 还要看“是不是更会赚该 trader 本来该赚的钱”；
- 还要看“每多承受 1 单位回撤，换回来的收益到底值不值”；
- `RAR` 继续保留，但只负责防明显失真，不再压掉“整体更赚钱、代价也合理”的 challenger。

### 8.4C.1 当前新增收口（2026-05-27）

基于 `2026-05-26` 统一正式重训后的只读拆分，当前再补一条明确结论：

1. 当前正式代码还**没有**用最合理的方法回答“这段新增回撤到底值不值”。
2. `2026-05-27` 之前的问题，确实是补偿带的主判据还没有直接回答“值不值”。
   - 当时更偏向：
     - `support_window_profitability_delta`
     - `primary_window_profitability_delta`
     - `risk_adjusted_return_delta >= required_rar_delta`
   - 也因此更像在问：
     - “主窗口够不够强、support window 够不够强、RAR 有没有转负”
     - 而不是直接问：
       - “多承担这 `1` 段回撤，换回来的收益是否足够值”
3. `2026-05-27` 当前代码事实已更新为：
   - `profit_per_drawdown` 已进入正式补偿判定；
   - `RAR` 已退为 floor；
   - `hard_cap` 已降为诊断留痕；
   - 因此本节后续若再讨论“值不值”，必须以当前代码事实为准，不再把旧判法当成现状。

当前统一正式设计方向固定为：

1. `profit_per_drawdown` 已升格为正式 `model_gate` 回撤补偿主判据；
2. `RAR` 当前已保留为“不能明显塌方”的 floor；
3. `hard_cap` 当前已保留为诊断与极端回撤观察字段，不继续承担“值不值”的主体判断；
4. `recent_cliff_floor` 若后续重新接回主门，也只做 safety floor，不得替代 `profit_per_drawdown`。

人话：

- 以后正式主门判断回撤，不该只问“有没有更差”；
- 而要问“多出来的这点回撤，到底买没买回足够多的利润”；
- 这件事现在已经落到正式代码；因此当前主矛盾已不再是“补偿门会不会认”，而是“训练目标是否也在朝同一方向学”。

#### 8.4D `recent_cliff_floor` 重新落地原则

本卡明确重新落地一条“急性塌方” hard floor，语义固定为：

1. 只回答：
   - challenger 在最近市场阶段是否已经出现塌方级退化
2. 不回答：
   - trader 的真实持有周期
   - trader 的风格主目标

第一版建议口径：

- `recent_profitability_after_fee_delta < -0.10`
- 且 `challenger_recent_profitability_after_fee < 0.0`

则直接失败。

说明：

- 这条线对 `4 trader` 默认全部接入；
- 对 `opportunistic` 也是与主窗口门做 `AND` 关系，不允许因为已有限定主窗口门就跳过近期塌方底线；
- 这条线只作为 safety floor；
- 不参与回撤补偿带谈判；
- 也不允许反过来压回 `120d recent window` 成为正式主门。
- 当前之所以仍写“重新落地”，是因为截至 `2026-05-27`，`V3-card-1` 已经完成 `profit_per_drawdown` 主导补偿带，但 `recent_cliff_floor` 仍未重新接回正式主门，只保留在 `business_advisory`。

### 8.5 第一版 trader-aware 参数草案

状态说明（北京时间 2026-05-26 14:22）：

- 本节 `8.5A ~ 8.5D` 混合了两层内容：
  1. 当前一轮**已落代码**的最小补偿带实现
  2. 下一轮仍可继续争取的增强目标
- 当前代码真实口径以 `zservices/training/rl_training_runtime_promotion.py` 为准：
  - 已落代码：
    - `soft_tol / hard_cap`
    - `required_profit_per_drawdown`
    - `required_primary_delta`
    - `required_rar_floor`
    - `hard_cap_exceeded` 诊断留痕
  - 尚未显式落代码：
    - `recent_cliff_floor` 重新接回 `model_gate` 硬失败链
- 因此：
  - 本节若与当前代码冲突，应先以代码事实为准；
  - `profit_per_drawdown` 不再属于“下一轮增强候选”，而是当前正式代码事实；
  - 真正还停留在下一轮设计层的，是 `recent_cliff_floor` 是否需要回接，以及 `max_drawdown` 是否应进入训练一阶目标。

#### 8.5A `stable`

- `soft_tol = 0.03`
- `hard_cap = 0.06`
- 当 `0.03 < 回撤恶化 <= 0.06` 时，要求：
  - `5d 主窗口增量 >= +0.03`
  - `profit_per_drawdown >= 2.5`
  - `challenger_primary_window_rar >= 0.8`

当前样本判断：

- `stable` 的当前重点不再是“回撤硬门直接误杀”；
- 当前更重要的是继续区分：
  - 它是真正模型变弱；
  - 还是训练目标仍没有把中期利润保留学稳。

#### 8.5B `trend`

- `soft_tol = 0.03`
- `hard_cap = 0.08`
- 当 `0.03 < 回撤恶化 <= 0.07` 时，要求：
  - `5d 主窗口增量 >= +0.05`
  - `profit_per_drawdown >= 1.8`
  - `challenger_primary_window_rar >= 0.45`

当前样本判断：

- `trend` 仍不适合因为长窗更高就自动放行；
- 关键不是把 `RAR` 单项卡死，而是要求它在 `5d / 10d` 主风格窗口里也更强，且收益/回撤交换比达标。

补一条 `2026-05-27` 的训练后只读结论：

- 本轮 `trend` challenger`：
  - `20d` 主窗口增量约 `+0.1528`
  - 长收益增量约 `+0.3436`
  - 回撤恶化约 `0.0739`
  - `RAR delta ≈ -0.0448`
- 对应：
  - `长收益 / 回撤恶化 ≈ 4.65`
  - `主窗口收益 / 回撤恶化 ≈ 2.07`

当前读法：

1. 它不是“只多赚一点点，却把回撤放大很多”的 challenger；
2. 旧门下它确实更像“收益很强，但被回撤主门挡掉”；
3. 但这已经不是当前正式代码事实。

统一结论：

- `trend` 当前不再归类为“回撤门仍偏紧”的主矛盾；
- 下一轮若继续做 `trend`，重点不再是放松 gate，而是看训练目标是否仍把它学成：
  - 回撤更深；
  - 但没有同步把主窗口质量稳定住。

补一条 `2026-05-27 现代码重判` 收口：

- 基于当前正式代码再次只读重判同一 `trend` manifest，结果已变为：
  - `model_gate_passed = true`
  - `model_gate_reason = model_gate_passed`
- 对应事实：
  - `model_gate_score ≈ 77.94`
  - `model_gate_score_delta ≈ +9.68`
  - 回撤恶化约 `0.0739`
  - `profit_per_drawdown ≈ 2.93`
  - `challenger_primary_window_rar ≈ 1.281`
- 当前统一读法更新为：
  1. 旧 manifest 中的 `max_drawdown_degraded_too_much` 已不再代表当前正式代码事实；
  2. 在 `hard_cap` 退为诊断字段、`profit_per_drawdown` 接入正式补偿判定后，`trend` 当前样本已可通过；
  3. 因此本轮 `trend` 不再属于“总分门仍偏紧”的存量主矛盾，而更像是“旧门判断尚未回放更新”的留痕问题。

#### 8.5C `explorer`

- `soft_tol = 0.04`
- `hard_cap = 0.08`
- 当 `0.04 < 回撤恶化 <= 0.08` 时，要求：
  - `20d 主窗口增量 >= +0.05`
  - `profit_per_drawdown >= 1.4`
  - `challenger_primary_window_rar >= 0.35`

当前样本判断：

- 本轮 `explorer` 已接近“收益明显更强、回撤略深但仍可接受”的类型；
- 在新门下，允许进入晋级竞争。

补一条 `2026-05-27` 的训练后只读结论：

- 本轮 `explorer` challenger：
  - `20d` 主窗口增量约 `+0.0953`
  - 长收益增量约 `+0.5380`
  - 回撤恶化约 `0.0638`
  - `RAR delta ≈ -0.0483`
- 对应：
  - `长收益 / 回撤恶化 ≈ 8.44`
  - `主窗口收益 / 回撤恶化 ≈ 1.50`

当前读法：

1. `explorer` 已处在补偿带内，不是撞到极端止损线；
2. 主窗口更强、总收益明显更强，这两点都已满足；
3. 这些都属于旧门下的失败解释，不再代表当前正式代码事实。

统一结论：

- `explorer` 当前也不再归类为“回撤门过紧误杀”的主矛盾；
- 它已经完成了“为什么要把 `profit_per_drawdown` 接进正式门”的样本使命；
- 下一步应回到训练目标层，解释为什么模型仍会学出“更赚但更抖”的行为。

补一条 `2026-05-27 现代码重判` 收口：

- 基于当前正式代码再次只读重判同一 `explorer` manifest，结果已变为：
  - `model_gate_passed = true`
  - `model_gate_reason = model_gate_passed`
- 对应事实：
  - `model_gate_score ≈ 77.54`
  - `model_gate_score_delta ≈ +6.08`
  - 回撤恶化约 `0.0638`
  - `profit_per_drawdown ≈ 2.27`
  - `challenger_primary_window_rar ≈ 1.268`
- 当前统一读法更新为：
  1. `explorer` 最新正式样本已不再被当前代码拦截；
  2. 旧的 `max_drawdown_compensation_requirements_not_met` 只代表修订前的门禁留痕；
  3. 当前更重要的工作不再是继续放松 `trend / explorer` 的回撤门，而是回到训练目标层，解决 reward / gate 错位，以及“最大回撤是否应进入训练一阶目标”的问题。

#### 8.5D `opportunistic`

`opportunistic` 当前不走回撤补偿放权逻辑放松主门，仍固定：

- `10d primary delta >= 0.0`
- `score_delta_min` 仍需满足 trader 自身要求

原因：

- 本轮它的核心主窗口先退化；
- 不应靠长一点窗口更赚钱来覆盖其风格主门失败。

补充固定纪律：

- `opportunistic` 的回撤判断继续服务于“别突然大亏”，不是服务于“只要长窗更高就能翻案”；
- 只有当 `10d` 主窗口先转正后，才允许再讨论回撤补偿带是否需要放入第二层比较。

#### 8.5E `score_delta_min` 重标定要求

本卡明确不允许直接把 `V2-card-2` 的旧值原封不动当成最终正式值：

- `stable = 1.0`
- `trend = 1.5`
- `explorer = 1.0`
- `opportunistic = 0.5`

原因：

- 去饱和后，窗口分数的可用动态范围会显著放大；
- 若沿用旧值，等于事实上的统一放宽门禁；
- 会把一部分原本只是“边缘改善”的 challenger 误放进晋级区。

因此本卡固定新增一个实施前前置动作：

1. 对当前可得高预算 batch 与可得周训 incumbent 样本做 `V2 -> V3` 重放；
2. 统计各 trader 新 `score_delta` 分布；
3. 再按分布重定 `score_delta_min`。

当前推荐的定值方法先固定为：

- 取“通过回撤与主窗口底线后的 challenger”新 `score_delta` 分布；
- 样本足够时优先用 `P50 ~ P75` 区间选正式阈值；
- 当单个 trader 的高预算 clean 样本仍不足 `3` 个时，不硬套 `P50 ~ P75`，改用“高预算主证据 + 全量 periodic scratch 旁证”冻结保守值；
- 不允许只凭当前单批 `mgv2_prod_500k120k_retry1` 直接定正式值。

重标定执行顺序固定为：

1. 先冻结 `8.6C` 的窗口区间表；
2. 再冻结 `8.5A ~ 8.5D` 的回撤补偿带参数；
3. 最后做当前可得高预算 batch 的 `V2 -> V3` 重放，统计各 trader 新 `score_delta` 分布；
4. 再据 `P50 ~ P75` 选择正式 `score_delta_min`。

若 `8.6C` 的窗口区间在重放过程中被调整，则本轮重放结果作废，必须重启重放。

`2026-05-26` 本轮冻结结果：

- 当前可得高预算完整 batch 为 `3` 轮：`psc_20260525T051650Z`、`mgv2_prod_500k120k`、`mgv2_prod_500k120k_retry1`，共 `12` 个 manifest；
- 另补充读取全部 `periodic_scratch_challenger` manifest（当前 `28` 个）作为旁证，不替代高预算主证据；
- replay 过程中发现旧 manifest 可能缺少 `challenger_compare_summary.trader_type`，已在 `tools/replay_model_gate_v3.py` 修正为回退到 `manifest.trader_type`，避免把 `stable / opportunistic / explorer` 错判回通用阈值。

据此冻结为：

- `stable = 1.0`：保持不动。当前高预算样本里 `score_delta` 不是主矛盾，且 clean 正样本不足，暂无证据支持上调或下调；
- `trend = 1.5`：保持不动。高预算 clean 样本存在 `1.167` 的近边界失败，但样本仍不足以支持把主门继续放松；
- `explorer = 1.0`：保持不动。当前高预算样本主要被回撤补偿带拦截，`score_delta_min` 不是主矛盾；
- `opportunistic = 2.5`：正式上调。高预算主证据与全量 periodic scratch 旁证都显示，当前 `0.5` 明显低于 clean 样本下沿，属于去饱和后偏松的旧值残留；本轮取 `2.5` 作为保守 rounded floor，避免把“边缘改善”误放进晋级区。

### 8.6 主窗口计分去饱和修订

#### 8.6A 当前根因

当前 `_linear_score(...)` 本身没有问题。

真正的问题是：

- `primary / secondary / tertiary window` 的收益打分区间
- 复用了 `long_horizon_profitability_after_fee` 的区间上限

导致：

- 一旦窗口收益超过当前 `max`
- 分数直接封顶为 `max_score`
- challenger 与 incumbent 都拿满分
- 窗口更强的那一部分优势，不再进入 `model_gate_score_delta`

这在本轮样本中已明确发生于：

1. `trend`
   - `20d / 10d / 60d` 窗口分数全部封顶
2. `opportunistic`
   - `10d / 5d / 20d` 窗口分数全部封顶
3. `explorer`
   - `20d / 10d / 60d` 窗口分数全部封顶

#### 8.6B 推荐修订方式

本卡不取消主窗口分数机制，而是：

1. 保留统一总分框架
2. 为 `primary / secondary / tertiary window` 新增独立 `window_score_ranges`
3. 不再复用 `long_horizon_profitability_after_fee` 的区间

人话：

- 不是不要分数；
- 而是要让分数真正能反映“谁更强”。

#### 8.6B1 为什么不再新增一套 `window_score_weights`

本卡当前不单独新增另一套 `window_score_weights`。

原因：

1. 当前 `primary_window_profitability_after_fee / secondary / tertiary`
   - 已分别通过各自 `max_score` 承担权重职责
2. 本轮主矛盾是：
   - 区间封顶导致 challenger 与 incumbent 同分
   - 不是现有主/辅/三层权重缺失
3. 若同轮再新增第二套窗口权重：
   - 会把“去饱和修 bug”和“重新分配窗口权重”混成一张卡
   - 不利于后续定位问题来源

当前策略固定为：

- 本卡先修“区间去饱和”；
- 主/辅/三层相对权重仍沿用现有 `max_score`；
- 若后续仍证明某 trader 的主窗口被辅窗口稀释，再另起小卡讨论窗口权重重配。

#### 8.6C 第一版窗口区间落值

建议先使用固定、trader-aware、且避免再次大面积触顶的第一版区间：

| trader | primary range | secondary range | tertiary range |
|---|---|---|---|
| `stable` | `[-0.15, 0.55]` | `[-0.15, 0.50]` | `[-0.20, 0.65]` |
| `trend` | `[-0.20, 0.75]` | `[-0.20, 0.65]` | `[-0.20, 0.85]` |
| `opportunistic` | `[-0.25, 0.85]` | `[-0.25, 0.75]` | `[-0.20, 0.90]` |
| `explorer` | `[-0.20, 0.70]` | `[-0.20, 0.55]` | `[-0.20, 0.80]` |

说明：

1. `stable`
   - 窗口收益分布通常更窄；
   - 不适合继续与 `trend / opportunistic` 共用同一高顶板
2. `trend`
   - 主窗口与趋势续航更容易在强市触及高值；
   - 区间上限需要比 `stable` 更宽
3. `opportunistic`
   - 极端机会窗口天然更尖；
   - 需要保留更高顶板，避免再次被短窗封顶吃掉
4. `explorer`
   - 保持居中，不抄 `stable` 的窄板，也不抄 `opportunistic` 的极宽板

当前这些区间已作为 `V3-card-1` 首轮落值进入正式 `rl_model_gate_v2`；
后续仍需按 `8.5E` 扩样本重放，确认是否需要继续微调 `score_delta_min`，而不是推翻本轮区间落值。

当前只读试算支持：

1. `stable`
   - 现有 `model_gate_score_delta = +5.0219`
   - 修订后仍保持明显正值，约 `+4.6891`

2. `trend`
   - 现有 `model_gate_score_delta = -1.7828`
   - 去饱和后可恢复为明显正值，约 `+6.5477`

3. `opportunistic`
   - 现有 `model_gate_score_delta = +0.1035`
   - 去饱和后会更清楚地暴露主窗口退化，约 `-1.3017`

4. `explorer`
   - 现有 `model_gate_score_delta = -0.6927`
   - 去饱和后可恢复为明显正值，约 `+7.4355`

因此当前高置信判断固定为：

- 去饱和不会“强行美化差模型”；
- 它只是把当前被封顶吃掉的窗口事实重新放回总分。

### 8.7 代码落点（已实现）

本卡最小实现集中在：

- [zservices/training/rl_training_runtime_promotion.py](/G:/gp/trad/zservices/training/rl_training_runtime_promotion.py)

最小代码动作已落实以下 5 件事：

1. 在 `model_gate_profile` 内新增：
   - `window_score_ranges`
   - `max_drawdown_compensation`

2. 在主窗口计分处：
   - `primary / secondary / tertiary` 改读 `window_score_ranges`
   - 不再复用 `long_horizon_profitability_after_fee` 的区间

3. 在 `max_drawdown_degraded_too_much` 判定处：
   - 从单一 `max_drawdown_degrade_tolerance` 改为：
     - `soft_tol`
     - `hard_cap`
     - `required_profit_delta`
     - `required_primary_delta`
     - `required_rar_delta`

4. 在近期塌方判定处：
   - 显式保留 `recent_cliff_floor`
   - 不允许被回撤补偿带绕过

5. 同步覆盖两个正式判定点：
   - `_apply_training_release_gate(...)`
   - `_evaluate_promotion_decision(...)`

说明：

- 当前代码这两个点都各自带有回撤退化判定；
- 若只改一处，会出现 `model_gate` 与 `promotion_decision` 回撤语义打架的脑裂。

### 8.7A 已补齐的只读重判工具

本卡已补齐一份可回放工具：

- `tools/replay_model_gate_v3.py`

当前最低职责：

1. 输入：
   - 一组历史 `manifest.json` 路径
2. 输出：
   - `V2` 与 `V3` 的：
     - `model_gate_score`
     - `model_gate_score_delta`
     - `model_gate_passed`
     - `promotion_decision.reason`
     - 通过/失败翻转记录
3. 保证：
   - 文档里写出的示例数值可以被重放复现

人话：

- 文档里的 `-1.78 -> +6.55`
- `-0.69 -> +7.44`
- 不能只停留在手工试算
- 必须变成任何人都能重跑的证据。

### 8.8 本卡最小验收（已通过首轮）

最小验收只看 6 件事：

1. `stable`
   - 在现有高预算 run 上按新门禁只读重判时，不再因单一回撤硬门直接失败；若不过，应由 `recent_cliff_floor` 或其他明确 safety floor 解释

2. `trend / explorer`
   - 在现有高预算 run 上，主窗口分数不再出现 challenger 与 incumbent 同时满分导致的失真

3. `opportunistic`
   - 仍因主窗口退化被挡住，不因放松回撤或去饱和被误放行

4. 对旧 manifest / history / 读板消费者
   - 不新增破坏性结构变更

5. 至少补齐以下测试：
   - `test_window_score_range_desaturation_*`
   - `test_compensation_band_*`
   - `test_recent_cliff_floor_*`
   - `test_promotion_decision_uses_same_drawdown_rule_as_model_gate_*`
   - `test_recent_cliff_floor_applies_to_all_traders_*`
   - `test_score_delta_min_recalibration_evidence_*`

6. 必须能用 `tools/replay_model_gate_v3.py`
   - 对当前 `4` 个高预算 run 复现文档中的方向性结论

### 8.8A 本卡实施时必须同步更新的契约文档

本卡已进入实现卡，并已同轮同步正式契约；后续继续维护至少这 4 处：

1. [docs/architecture/PROJECT_CONTRACTS.md](/G:/gp/trad/docs/architecture/PROJECT_CONTRACTS.md)
2. [docs/architecture/RL_TRAINING_GOVERNANCE.md](/G:/gp/trad/docs/architecture/RL_TRAINING_GOVERNANCE.md)
3. [docs/architecture/RL_MAINLINE_GUIDE.md](/G:/gp/trad/docs/architecture/RL_MAINLINE_GUIDE.md)
4. [fix-celue-1-archive.md](/G:/gp/trad/docs/archive/fix-celue-1-archive.md) 的 `0.6.1` 历史总主帐

同步原则固定为：

- `PROJECT_CONTRACTS`
  - 写稳定规则与字段契约
- `RL_TRAINING_GOVERNANCE`
  - 写 4 trader 的风格一致性与 gate 业务语义
- `RL_MAINLINE_GUIDE`
  - 写当前 RL 主线读法与本轮 V3-card-1 的实施入口
- `fix-celue-1 0.6.1`
  - 必须在实施同轮登记 `V3-card-1` 的状态、入口和下一步，避免总主帐与专题子卡脑裂

不允许：

- 先改代码
- 先让 `V3` 进入正式判定
- 再事后补契约

### 8.9 与 `fix-celue-1` 的关系

本卡在总主线中的身份固定为：

- 所属主线：
  - `fix-celue-1`
- 所属分支：
  - `RL 模型门 / business advisory 统一治理`
- 当前阶段：
  - `V3-card-1`
- 任务性质：
  - 已完成首轮落地；当前转入扩样本 replay 与阈值收口阶段

### 8.10 后续收口关注点

当前下一步重点看 5 个问题：

1. `stable` 这轮到底是模型真退步，还是 reward / 训练参数仍没把行为推向目标窗口
2. `trend` 的回撤硬门与补偿带，是否在“收益明显更强”时仍过紧
3. `explorer` 的补偿带是否仍偏严，导致“更赚钱但回撤略深”的 challenger 被挡住
4. `opportunistic` 的 `10d` 主窗口为什么仍转负，是否说明 reward / 风格 / 实际持有节奏仍不一致
5. 当前固定窗口区间与回撤判据，是否已经足够简单、稳定、可维护

### 8.10A 统一正式重训结果（2026-05-26，已完成）

本节只记录已经发生的正式事实，不再混入实施前假设。

#### A. 本轮训练批次

1. 高预算外壳批次：
   - `74fb621ba555`
2. 内层 regression 结果：
   - `afec15090a68`
3. formal batch：
   - `70a5999e05dd`
4. 统一训练预算：
   - `stage1=1000000`
   - `stage2=250000`
   - `formal_repeat_runs=1`
   - `4 trader` 并行
   - `disable_incumbent_continue=true`
   - `disable_shadow_reset=true`

#### B. 统一结果摘要

本轮 `4 trader` **全部未晋级**：

1. `stable`
   - `promoted=false`
   - `reason=max_drawdown_compensation_requirements_not_met`
   - `model_gate_score=78.4258`
   - `incumbent_score=81.0328`
   - `score_delta=-2.6070`
2. `trend`
   - `promoted=false`
   - `reason=max_drawdown_degraded_too_much`
   - `model_gate_score=77.9382`
   - `incumbent_score=68.2580`
   - `score_delta=+9.6802`
3. `opportunistic`
   - `promoted=false`
   - `reason=primary_window_profitability_after_fee_delta_negative`
   - `model_gate_score=66.8231`
   - `incumbent_score=66.5969`
   - `score_delta=+0.2263`
4. `explorer`
   - `promoted=false`
   - `reason=max_drawdown_compensation_requirements_not_met`
   - `model_gate_score=77.5367`
   - `incumbent_score=71.4588`
   - `score_delta=+6.0780`

#### C. 这组结果当前怎么读

1. `stable`
   - 当前更像是 challenger 本身没有打赢 incumbent。
   - 它不是“明明更强，只是被门禁误杀”的典型样本。
2. `trend / explorer`
   - 当前是“模型总分更强，但回撤门 / 补偿带没放行”。
   - 这两条线不能简单读成“模型没提升”。
3. `opportunistic`
   - 当前不是回撤门的问题；
   - 而是它最关键的 `10d` 主窗口 fee 后收益还没转正。

统一人话：

- 这轮正式重训已经把问题分层了；
- 现在不该继续讨论“接线通不通”或“要不要再加训练量”；
- 当前该做的是按 trader 拆清：哪些是模型本体弱，哪些是门禁偏紧，哪些是 reward / 风格 / 主窗口仍不一致。

### 8.10B 当前推荐下一步（只读）

1. 先做训练后根因拆分，不立刻开下一轮重训
2. `stable`
   - 先复盘这轮纯 `RL` 交易行为是否仍明显短于目标窗口，确认是 reward / 参数问题，还是这轮训练结果本身不稳
3. `trend / explorer`
   - 先只读复盘回撤门、补偿带与 `RAR delta` 的边界，看是否存在“收益增量已足够，但硬门仍过僵”的情况
4. `opportunistic`
   - 先只读复盘 `10d` 主窗口为什么转负，以及纯 `RL` 持有节奏是否仍被压在过短区间
5. 若要改正式代码：
   - 只允许从最小门禁修订卡入手；
   - 不建议先回头重做训练入口或再次盲目加训练量

### 8.10C 当前新增推荐下一步（2026-05-27）

基于 `trend / explorer` 本轮只读拆分，当前推荐顺序进一步固定为：

1. 先做 `model_gate` 最小修订卡：
   - 把“值不值”的判断正式落到代码；
   - 主方向为：
     - `profit_per_drawdown` 主导
     - `RAR floor` 辅助
     - `hard_cap` 保留极端止损语义
2. 优先验证 `explorer`
   - 因为它当前最像“收益明显更强、回撤略深但仍合理，却被过紧补偿门挡住”
3. 再验证 `trend`
   - 重点不是直接放行；
   - 而是确认当前 `hard_cap` 是否把本应进入补偿判定的 challenger 过早挡掉
4. 暂不在这一轮回头大改 reward
   - 除非 `model_gate` 修订后，`trend / explorer` 仍高置信表现为“主窗口与长收益一起弱”，才再回到 reward 卡
