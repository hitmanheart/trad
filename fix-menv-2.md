# 文件路径：fix-menv-2.md
# 文件名：fix-menv-2.md
# 文件职责：记录 MarketEnv / SectorEnv 状态路线停止后，转向“原始准确事实喂给 RL”的新设计、阶段计划、退役清单与防脑裂边界。

# RL Raw Facts 环境输入设计

## 1）结论小结（北京时间 2026-05-07）

- 推荐新路线：停止继续强化 MarketEnv / SectorEnv 的“状态分类/分层解释”主线，改为把更可追溯的原始事实和轻加工事实喂给 RL。
- 赚钱逻辑：少让规则中间层替 RL 下结论，降低错误市场状态、错误板块状态误导仓位和交易节奏的风险。
- 最小落地：先做契约切换，再做 observation 新版本；不先做 shadow 训练，按新 observation 作为下一轮 RL 初始正式训练配置。
- 验收方式：看 observation 契约、训练 manifest、Docker 单测、正式 RL 训练后 `offline_eval / promotion_evidence / phase25`，而不是再看 MarketEnv 五轴准确率。

## 2）第一性原理决策校验

- 事实约束：
  - MarketEnv 分层 P1 草案只赢 `turn_explanation`，输 `jump_rate / multi_index_consensus`，已触发停止条件。
  - 趋势 raw score 平滑只改趋势方向，不重算 KMeans/Transformer 概率；`turn_capture` 还下降，不能作为正式替换。
  - SectorEnv 历史成员在 `2026-03-01` 前不能证明 governed-safe，旧历史板块状态不能冒充真实当时板块状态。
  - 当前正式 RL observation 为 `d1_observation_v9_sector13`，已包含技术、板块、筹码、MarketEnv 概率、股性、组合事实。
- 剔除惯例理由：
  - “其他系统都有市场状态分类”不能作为继续分类的理由。
  - “分层解释更像人话”不能替代赚钱证据。
  - “先影子训练更稳”在本轮不是默认，因为用户明确要求新配置直接进入后续正式训练安排。
- 底层矛盾：
  - 项目真正要的是提高交易收益/回撤质量；当前 MarketEnv / SectorEnv 中间状态本身不可靠，继续包装会把噪声变成更像答案的噪声。
- 决策：
  - 从事实与约束出发，仍应转向 raw facts to RL；旧状态设计只保留护栏、历史解释和必要回放兼容。

## 3）市场状态建议-1/2/3/4/5 采纳矩阵

| 文件 | 核心建议 | 采纳结论 | 落到本项目的动作 |
|---|---|---|---|
| `市场状态建议-1.txt` | 五轴语言没错，错在让 KMeans 5 类标签同时承担五轴；KM 应从“判官”降为“相似环境/不确定性传感器” | 采纳 | 停止用五轴准确率推进 MarketEnv；旧 KM 只保留历史解释、概率分布和相似环境线索，不作为 RL 硬状态答案 |
| `市场状态建议-2.txt` | 五轴组合样本量不够；成功项目多用 2-3 档或不分类；三档 cap_factor 可用极简规则 | 部分采纳 | 不把三档 cap_factor 作为 v10 observation 主设计；三档可留给 Team Gate / cap_factor 侧另行治理，RL v10 只吃事实，不吃仓位建议 |
| `市场状态建议-3.txt` | RL 减负方向对，错在 MarketEnv KMeans 方法；应把错误分类改成原始市场数值，让 RL 学隐状态 | 采纳 | v10 重点是 raw market facts + probability/entropy，不再强喂人工硬标签；不改 reward/action/label |
| `市场状态建议-4.txt` | KMeans 硬标签该退，5 类概率和 entropy 仍有价值；板块保留热度/资金流/广度事实，不复活五阶段生命周期 | 采纳 | v10 可保留 5 类概率、top1 强度、entropy 作为连续不确定性事实；禁止板块生命周期/阶段标签回流 |
| `市场状态建议-5.txt` | 明确删硬标签、留概率与原始事实；板块删 `sector_heat_level_code`，可用 `sector_heat_resonance_score` 替换；动作空间不变但模型必须重训 | 采纳但修正 | v10 不保留硬标签；动作空间不变；必须重训；`sector_heat_resonance_score` 仅在 S2 稳定性证据继续成立时进入 v10：切换次数相对旧单日 heat level 明显下降，且只读作连续热度持续度，不读作阶段标签 |

- 额外借鉴 `123p0.txt`：
  - 采纳“不要再开 P0.7 / 不继续包装硬编码规则”。
  - 不采纳“继续把 P0 样本扩到 252 天再判失败”作为主线，因为 P1 已触发停止，继续扩样本会延长状态分类路线。
- 额外借鉴 `12345.txt`：
  - 采纳“top2 margin 去留、概率常量拆分、指数事实 join、市场广度消费者边界升级仍需精确化”的评估。
  - 采纳“`sector_heat_resonance_score` 的来源稳定要写验收标准”，但不把 `sector_heat_resonance_level_code / sector_heat_trend_phase_code` 一并放入 v10。
  - 不采纳“把 market_breadth 的 RL 消费边界简单从 FORBIDDEN 改 ALLOWED”这种表述；正确做法是新增 v10 专用 reader / contract，明确只读数值事实和 missing flag，不放开旧 S1 展示产物整体进入 RL。
- 额外借鉴 `123456.txt`：
  - 采纳“当前方案方向正确，但还缺可执行工程细节”的判断；补齐上游历史数据、v9/v10 函数级兼容、消费者影响面三块，避免 P2 实现时反复返工。
  - 采纳“市场广度历史不足需先审计/回填”的提醒；当前本地 `runtime_data/market_breadth_daily_history/` 仅观察到单个最新快照，不能直接满足 RL 历史训练。
  - 采纳“`market_trend_direction / market_volatility_state` 对 v10 是状态结论、对 daily facts 仍是兼容字段”的区分；v10 不读，但不从正式 daily facts schema 硬删。
  - 采纳“`market_env_probability_top1` 数值可保留、`market_env_probability_top1_label` 字符串禁入”的字段名澄清，防止一字之差把硬标签接回 RL。
  - 采纳“`sector_heat_resonance_score` 需先审计来源”的提醒；若它依赖黑名单 level/phase 字段派生，则同样不得进入 v10。
- 额外借鉴 `1234567.txt`：
  - 采纳“改动重心在注入层”的判断；`zservices/training/rl_training_runtime_market_env.py` 当前按交易日把 14 维 MarketEnv 概率字段逐列注入每只股票 DataFrame，v10 需要在这里拆成概率核心、raw_market、raw_breadth 等独立注入。
  - 采纳“旧 6 字段常量 `D1_MARKET_ENV_FEATURE_NAMES` 已不存在”的发现；黑名单中的旧硬标签是防回流护栏，不是 P2 要删除的现存 observation 常量。
  - 采纳“`market_env_transition_axis_score_candidate` 当前硬编码 `0.0`”的发现；这说明五轴 candidate 不只是效果差，其中一轴从未产出有效信号。
  - 采纳“breadth 历史只有 1 天是硬阻塞”的判断，但补充最小推进分支：若回填不可在可接受时间完成，v10 第一期先不带 raw_breadth，后续 v10.1 再补，不让单一数据源卡死整条 raw facts 路线。
  - 采纳“`sector_heat_resonance_score` 当前代码推导链为单向”的审计结论；当前可按连续事实候选推进，但仍禁止 `sector_heat_resonance_level_code / sector_heat_trend_phase_code` 进入 v10。
- 人话结论：
  - 硬标签和阶段标签该退。
  - 概率、entropy、原始涨跌/波动/广度/板块事实可以留。
  - RL 不需要人类先告诉它“今天是什么市”，只需要看到干净事实并通过 reward 学隐状态。

## 4）新业务目标

- 目标 A：让 RL 直接看到更真实的市场与板块原始事实，自己学习何时该买、卖、轻仓、观望。
- 目标 B：退役不可靠的状态分类主线，避免系统把“看不清”包装成“看清了”。
- 目标 C：保持项目干净，删除或冻结无消费者、无继续价值的 shadow 脚本和测试，保留防回流护栏。
- 目标 D：下一轮训练直接使用新 observation 初始配置，训练后再用正式赚钱链判断效果。

## 5）现状防脑裂

- 当前正式 RL 训练入口：`zservices/training/rl_training_runtime.py`。
- 当前 observation builder：`strategies/ai_traders/trader_stable_observation.py`。
- 当前正式 schema：`d1_observation_v9_sector13`。
- 当前 MarketEnv 正式字段：`D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES` 共 14 维，含概率和五轴候选事实。
- 当前不存在旧 6 字段常量 `D1_MARKET_ENV_FEATURE_NAMES`；相关旧硬标签只作为防回流黑名单保留，不能被理解为 P2 要删除的现存 observation 常量。
- 当前 SectorEnv 正式字段：`D1_SECTOR_FEATURE_NAMES` 共 13 维，含板块涨跌、换手、数量、资金流、热度、广度、集中度。
- 当前禁止：
  - 不恢复旧标签市场字段。
  - 不把 `MarketStateLayeredShadow`、趋势 override、SectorEnv governed-safe samples 接正式 RL。
  - 不新建第二套 MarketEnv / SectorEnv 主链。
  - 不把仓位建议、cap_factor 三档、Team Gate 结论倒灌进 RL observation。

## 6）推荐设计

- 推荐方案（最省心）：
  - 新增 RL observation 版本：`d1_observation_v10_raw_env_facts`。
  - 复用现有 observation builder，替换或关闭不可靠状态结论字段。
  - 保留技术、筹码、股性、组合事实。
  - 市场输入改为原始指数 facts / 广度 facts / 5 类概率与 entropy；不再喂五轴候选状态结论。
  - 板块输入改为 `ths_daily`、资金流、成分数量、广度、集中度和稳定的连续热度事实；不喂不可靠状态分类。
- 备选方案（更强但更复杂）：
  - 保留 `d1_observation_v9_sector13` 作为正式，新增 `v10` 只做候选训练 lane。
  - 代价：用户不希望先影子训练；同时需要维护两套训练入口，短期变慢。
- 本轮结论：
  - 采用推荐方案：文档先行，下一阶段直接改 v10 observation 并安排正式 RL 训练。

## 7）建议喂给 RL 的数据

- v10 最小字段原则：
  - 只做替换，不做无边界加字段；目标维度小幅变化，避免从“状态臃肿”变成“raw facts 臃肿”。
  - 动作空间、reward、action、label 不变；模型必须按新 observation schema 重训。
  - 旧 v9 incumbent 必须可回退，不允许硬续训或硬 serving。
- 市场原始事实：
  - 多指数 OHLCV、涨跌幅、成交额、近 5/10/20 日收益、回撤、波动、均线距离。
  - 市场广度：上涨家数、下跌家数、平盘家数、breadth ratio、rolling breadth。
  - 位置事实：指数距 20/60 日高低点距离，但只作为数值事实，不输出“高位/低位状态”。
- 市场概率事实：
  - 保留 `market_env_prob_high_volatility / low_volatility / trend_up / trend_down / neutral`。
  - 保留 `market_env_probability_top1` 作为最强概率值，不读作标签。
  - 保留 `market_env_probability_top2_margin` 作为第一名和第二名概率差距，人话是“模型有没有把握拉开差距”。
  - 保留 `market_env_probability_entropy` 作为不确定性事实。
  - 可保留 `market_env_probability_missing_flag` 作为缺失事实。
  - 默认删除或禁入 `market_env_*_axis_score_candidate` 五轴候选事实，除非后续证明它们是稳定原始事实而不是状态判断。
- 板块原始事实：
  - 同花顺板块日行情：`open/high/low/close/pct_change/vol/turnover_rate/total_mv/float_mv`。
  - 板块成分数量、成员快照日期、是否 governed-safe。
  - 行业/概念资金流：净额、平衡比例、人均净额；覆盖不足时写 missing flag。
  - 板块广度和集中度：上涨占比、HHI，但不输出“强主线/弱主线”结论。
  - 保留连续事实：`sector_heat_strength`、`sector_heat_persistence`。
  - 候选替换：用 `sector_heat_resonance_score` 替换 `sector_heat_level_code`，前提是只读作连续热度持续度，不读作板块阶段；验收标准是 S2 稳定性证据继续显示 resonance 切换次数显著少于旧单日 heat level，且不会引入 `sector_heat_resonance_level_code / sector_heat_trend_phase_code`。
- 组合和执行事实：
  - 当前持仓、现金、可用仓位空间、席位预算事实、交易成本事实。
- 不建议喂：
  - `probability_top1_label` 这类单标签结论。
  - `market_env_probability_top1_label / market_environment_code / market_trend_direction_code / market_risk_level_code` 这类硬标签或派生状态。
  - `market_env_trend_axis_score_candidate / market_env_volatility_axis_score_candidate / market_env_location_axis_score_candidate / market_env_transition_axis_score_candidate / market_env_confidence_stability_axis_score_candidate` 这类五轴候选状态。
  - `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code` 这类等级或生命周期状态。
  - `trend_phase / resonance_level / long_term_background / recent_tempo` 这类规则状态。
  - 任何仓位建议、买卖建议、Team Gate 结论。

### 7.1）v10 初版字段草案

| 分组 | 字段方向 | 处理 |
|---|---|---|
| `technical` | 现有 21 维股票 OHLCV / MA / MACD / RSI / BOLL / volume MA | 保留 |
| `cyq` | 现有 4 维筹码事实 | 保留 |
| `stock_behavior` | 现有 5 维股性事实 | 保留 |
| `portfolio` | 现有 5 维组合事实 | 保留 |
| `market_probability` | 5 类概率 + top1 强度 + top2 margin + entropy + missing flag | 保留为连续事实 |
| `raw_market` | `index_ret_5d / index_ret_20d / index_vol_20d / index_above_ma20 / index_drawdown_60d / index_rally_60d` | 从 `index_daily + market_index_features_v1` 派生，不依赖 KM daily facts 派生字段 |
| `raw_breadth` | `market_breadth / market_breadth_5d_avg / up_count / down_count` | 从市场广度历史序列读取，缺失写 missing flag |
| `raw_sector` | 现有板块事实，删除 `sector_heat_level_code`，`sector_heat_resonance_score` 仅审计通过后可候选加入 | 替换，不扩张生命周期标签 |

### 7.2）v10 禁入字段黑名单

- MarketEnv 硬标签：`market_environment_code`、`market_trend_direction`、`market_volatility_state`、`market_trend_direction_code`、`market_risk_level_code`、`probability_top1_label`、`market_env_probability_top1_label`。
- MarketEnv 五轴候选：`market_env_trend_axis_score_candidate`、`market_env_volatility_axis_score_candidate`、`market_env_location_axis_score_candidate`、`market_env_transition_axis_score_candidate`、`market_env_confidence_stability_axis_score_candidate`。
- SectorEnv 状态标签：`sector_heat_level_code`、`sector_heat_resonance_level_code`、`sector_heat_trend_phase_code`。
- 分层 shadow 标签：`long_term_background`、`recent_tempo`、`trend_phase`、`resonance_level`、`MarketStateLayeredShadow` 输出字段。
- 字段名澄清：`market_env_probability_top1` 是数值强度，v10 可保留；`market_env_probability_top1_label` 是字符串标签，v10 禁入，二者不得混用。
- 兼容边界：`market_trend_direction / market_volatility_state` 可继续留在 `market_env_daily_facts` 给非 RL 消费者和历史回放使用，但 v10 observation 不读取、不映射、不作为五轴 candidate 输入。
- 黑名单性质：部分旧硬标签当前已不在 v9 observation 常量中，保留它们是为了防止回流；不得把黑名单误读为“必须删除一个现存字段”。
- 五轴退役证据：`market_env_transition_axis_score_candidate` 当前由构建函数固定输出 `0.0`，从未形成有效转折信号，是 v10 排除五轴 candidate 的额外理由。

### 7.3）上游数据前置与历史回填

- 市场广度历史：
  - 当前本地 `runtime_data/market_breadth_daily_history/` 仅观察到单个最新快照，P1 前必须先审计覆盖。
  - 若历史不足，复用 `stock_daily/daily` 全历史重算上涨/下跌/平盘、breadth ratio、rolling breadth，写入 v10 专用历史事实入口。
  - 产物必须是 facts-only 数值序列；不得把 S1 展示警示、crosscheck 结论或 forbidden uses 整体接进 RL。
  - 若回填预计超过 30 分钟、覆盖不可证明或本地原始数据缺口太大，v10 第一期允许不带 `raw_breadth`，只写 `raw_breadth_deferred_reason` 到方案/manifest；后续 v10.1 再补，避免单一数据源卡死 P1-P4。
- 指数 raw facts：
  - 推荐新增或复用同层派生：`market_index_features_v1`。
  - 输入选择 `index_daily` 原始 OHLCV，计算 ret、vol、MA distance、drawdown/rally 等轻加工事实。
  - 不把 `market_env_daily_facts` 的 KM 配套派生字段作为 v10 raw market 主来源；必要兼容只能用于缺口诊断，不作为正式 v10 主链。
- 板块 resonance 来源审计：
  - 当前代码审计结论：`sector_heat_resonance_score` 由 `sector_heat_strength -> persistence -> 多周期 signal -> resonance_score` 单向推导，再由 score 派生 level，不读取 `sector_heat_resonance_level_code / sector_heat_trend_phase_code` 反向派生。
  - 因此 `sector_heat_resonance_score` 可作为 v10 连续事实候选；但 level/phase 字段仍禁入，且 UI 不得把 score 包装成板块阶段答案。

### 7.4）v9 → v10 字段切换代码改动点

- `share/contracts/market_env_contracts.py`：
  - 拆出概率核心字段，例如 `D1_MARKET_ENV_PROBABILITY_CORE_FEATURE_NAMES`，或给 `build_market_env_probability_observation_features` 增加 `include_axis_candidates: bool = True`。
  - v9 默认保持 14 维兼容；v10 只读取 5 类概率 + top1 + top2 margin + entropy + missing flag，不能一次性吃回五轴 candidate。
- `share/contracts/model_version_contracts.py`：
  - 新增 `d1_observation_v10_raw_env_facts` 生命周期常量，初始不得直接替换 `RL_OBSERVATION_SCHEMA_VERSION_FORMAL`。
  - v9 在 v10 训练产物、manifest、serving 签名、回退验证完成前仍保持 formal；v10 通过后再切 formal，v9 再降级为 history-only/rollback。
- `strategies/ai_traders/trader_stable_observation.py` 与训练 observation runtime：
  - 新增 v10 分支，复用现有 builder 结构，接入 raw market、raw breadth、raw sector 字段。
  - feature_set_id、feature_groups、schema_version 必须进入训练 manifest，禁止硬续训 v9 incumbent。
- `zservices/training/rl_training_runtime_market_env.py`：
  - 当前 `_attach_market_env_feature_frame_to_symbol_map` 会把 `D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES` 14 列一次性按交易日注入每只股票 DataFrame。
  - v10 的主要手术点在这里：拆成概率核心 9 列、raw_market N 列、raw_breadth M 列的独立注入，避免 observation builder 只换字段名但注入层仍带回五轴 candidate。
  - 建议实现最小辅助函数：`_ensure_raw_market_feature_columns`、`_ensure_raw_breadth_feature_columns`；若 `raw_breadth` 暂缓，则显式写 missing/deferred 标记，不 silent fallback 成最新快照。
- `share/utils/stock_selection_features_v2.py`：
  - 已发现其消费 `D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES` 和构建函数。
  - v10 改动不得误伤选股/LGBM 链；默认选股链继续使用 v9 兼容 14 维，是否迁移另行评审。

### 7.5）消费者影响面完整列表

| 消费者 | 影响判断 | v10 处理 |
|---|---|---|
| `strategies/ai_traders/trader_stable_observation.py` | 必改 | 新增 v10 observation 分支和字段白/黑名单 |
| `zservices/training/rl_training_runtime_observation.py` | 必改 | 注册 v10 profile，写出 manifest 签名 |
| `zservices/training/rl_training_runtime.py` | 必改 | 训练 manifest、schema、feature_set_id 对齐 v10 |
| `zservices/training/rl_training_runtime_market_env.py` | 必改且改动量最大 | 注入层从 14 列一次性注入改为概率核心、raw_market、raw_breadth 独立注入；breadth 不可用时显式 deferred |
| `share/contracts/model_version_contracts.py` | 必改 | v10 生命周期常量与 formal 切换时机 |
| `share/contracts/market_env_contracts.py` | 必改 | 概率核心字段与五轴 candidate 兼容拆分 |
| `share/utils/stock_selection_features_v2.py` | 受影响但不随 v10 迁移 | 继续使用 v9 兼容口径，避免 LGBM/选股链被 RL 改动误伤 |
| `zservices/preflight/weekly_governance_review_service.py` | 只读读板影响 | 可继续读取 `market_trend_direction / market_volatility_state` 给人看，不作为 v10 输入 |
| `zservices/preflight/trading_plan_briefing_service.py` | 只读简报影响 | 可继续展示 market breadth / trend 文案，不反向影响 RL |
| `zservices/market_env/daily_facts_runtime.py` | 数据源兼容影响 | daily facts schema 保留历史字段，v10 reader 明确不读状态结论 |
| `strategies/stock_selector_lgbm_ranker.py` | 间接受影响 | 通过 `stock_selection_features_v2` 保持 v9 兼容，迁移另立评审 |
| `zui/pages/trading_plan_page.py` | UI 主读法需调整 | 不再把 `sector_heat_level_code / sector_heat_resonance_level_code` 做主标题或交易暗示，只能降级为历史/诊断展开项 |
| `zui/pages/system_overview_page.py` | UI 摘要需调整 | 不再把板块 resonance level 当系统概览主指标；优先展示 facts-only breadth、概率、不确定性和原始板块事实 |
| `zui/services/system_tools_data_service.py` | UI 人话总结需调整 | 不再拼接 `market_environment / market_trend_direction / market_risk_level` 作为“当前市场答案”，改为概率/广度/不确定性摘要 |
| `zui/pages/market_env_review_page.py` | 保留但降级 | 继续作为 MarketEnv 回滚/历史审批详情，不作为 v10 市场状态主看板 |

### 7.6）UI 展示口径与退役计划

- UI 调整原则：
  - UI 不直接影响 RL observation、订单、仓位，但会影响人对盘面的理解；旧状态结论若继续放在主标题，会把噪声重新带回人工决策。
  - v10 后 UI 主读法必须跟随 raw facts to RL：展示事实、概率、不确定性、覆盖缺口，不展示“系统已经判定今天是什么市/什么板块阶段”。
  - 能保留为历史/诊断展开项的，不马上删除；能改文案降级的，不新建页面；能复用既有页面的，不新增第二套 UI。
- UI 主展示允许：
  - MarketEnv 概率分布、`market_env_probability_top1` 数值、top2 margin、entropy、missing flag。
  - 市场广度 facts：上涨/下跌/平盘数量、breadth ratio、rolling breadth、缺失标记。
  - 指数 raw facts：多指数涨跌、波动、回撤、均线距离，但只读作事实。
  - 板块 raw facts：板块涨跌、成交/换手、资金流、广度、集中度、`sector_heat_strength / sector_heat_persistence`。
- UI 主展示禁用：
  - `market_environment / market_trend_direction / market_volatility_state / market_risk_level` 不得作为“当前市场答案”或红绿灯主标题。
  - `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code` 不得作为“板块阶段/主线强弱答案”或交易暗示。
  - `MarketStateLayeredShadow`、趋势 override、`long_term_background / recent_tempo / trend_phase / resonance_level` 不得进入 UI 正式主读法。
- UI 保留边界：
  - `market_env_review` 页面保留为回滚审批、历史解释和诊断详情；页面标题和说明必须避免让用户误读为 v10 正式市场状态看板。
  - 交易计划页可展示 facts-only market breadth / probability / uncertainty；旧 trend/risk/heat level 只能放到“历史兼容/诊断展开”，并明确“不影响订单、仓位、RL 输入”。
  - 系统概览页不再突出 resonance level；若保留，必须标注 research/history-only，且不能变成顶部核心指标。
- UI 删除/折叠条件：
  - 若某 UI 卡片只展示已停止路线的 shadow 结论，且无人工审批或历史回放价值，进入 P3 小批次删除候选。
  - 删除前必须先 `rg` 页面、服务、测试和 README 引用，并确认 Git 追踪状态；不得为了关键词清零删除安全护栏说明。
  - 若删除会影响交易计划页、周治理、人工审批或历史回放，先改为折叠/降级，不直接删除。

## 8）数据供给差异与弥补

| 需求 | 当前本地能力 | 差异 | 弥补方式 |
|---|---|---|---|
| 多指数 OHLCV | 已有 `index_daily`，MarketEnv daily facts 可作诊断参考 | 需要按 observation 日期稳定 join，且要与 KM 管道解耦 | 以 `index_daily + market_index_features_v1` 为主链；不把 KM daily facts 派生字段作为 v10 raw_market 主来源 |
| 市场广度 | 已有 `market_breadth_daily_last/history`，但本地历史覆盖需审计；当前观察到 history 仅单快照 | RL 训练需要每个训练日的历史 breadth | P1 前置审计；不足则从 `stock_daily/daily` 全历史回填 facts-only 序列；若回填太慢或不可行，v10 第一期不带 raw_breadth，v10.1 再补 |
| 板块行情 | 已有 `ths_daily / ths_index` | 历史覆盖需审计 | 先接覆盖稳定字段，缺口写 missing flag |
| 板块成员 | 已有 `ths_member` 快照 | `2026-03-01` 前 governed-safe 不足 | v10 只用成员数量/快照状态，不伪造旧历史 |
| 板块资金流 | 已有 `moneyflow_ind_ths / moneyflow_cnt_ths` 和 Top3 字段 | 覆盖不足、口径需稳定 | 复用正式 Top3 字段，缺失写 0 + missing flag，不因缺失阻断训练 |
| MarketEnv 概率 | 已有概率 5 类、top1、top2 margin、entropy | 不能继续带五轴候选状态 | v10 只保留概率和不确定性事实，移除五轴候选 |

## 9）工作阶段与状态

| 阶段 | 工作项 | 状态 | 完成标准 |
|---|---|---|---|
| P0 | 记录路线切换设计 | 进行中 | 本文档、README、PROJECT_CONTRACTS、fix-menv-1 同步 |
| P0.5 | 上游数据可训练性前置审计 | 待做 | 审计 breadth 历史覆盖、`index_daily` 派生可用性、`sector_heat_resonance_score` 来源；breadth 可 30 分钟内回填则进入 P1，否则 v10 第一期暂不带 raw_breadth |
| P0-UI | UI 口径审计 | 待做 | 查清 `zui/`、`web_ui.py`、交易计划页、系统概览页、MarketEnv review 页是否把旧状态字段作为主结论 |
| P1 | 设计 v10 observation 契约 | 待做 | 明确字段白名单、黑名单、生产者、消费者、回退、feature_set_id |
| P2 | 实现 v10 observation builder | 待做 | 单测锁定 v9/v10 差异，旧字段不误接 |
| P2-1 | 拆分 MarketEnv 概率契约 | 待做 | 在 `market_env_contracts.py` 或同层契约中区分“概率核心字段”和“五轴候选字段”，避免 v10 一次性吃回全部 14 维 |
| P2-2 | 建立市场广度 v10 reader | 待做 | 只读取 `market_breadth_daily` 数值事实和 missing flag；不把 S1 展示/警示字段整体放入 RL |
| P2-3 | 建立指数 raw fact join | 待做 | 在 observation 构建链路中按交易日 join index raw facts，明确实现文件和缺失策略 |
| P2-4 | 明确 sector resonance 准入 | 待做 | 只允许 `sector_heat_resonance_score` 作为连续事实候选，禁止 resonance level / trend phase 进入 v10 |
| P2-5 | UI facts-only 口径改造 | 待做 | UI 主标题/核心卡片只展示概率、广度、不确定性、raw facts；旧状态字段降级为历史/诊断展开 |
| P2-6 | 改造 RL 注入层 | 待做 | `rl_training_runtime_market_env.py` 将 14 维一次性 MarketEnv 注入拆成概率核心、raw_market、raw_breadth 独立注入 |
| P3 | 退役状态 shadow 代码 | 待审核 | Git 追踪状态确认，用户审核删除清单 |
| P4 | 按 v10 安排 RL 正式训练 | 待做 | manifest 写出 v10，训练后看正式赚钱证据 |
| P5 | 根据训练结果调参 | 待做 | 若收益/回撤差，再考虑 shadow 对比或参数实验 |

## 10）退役清单

- 冻结保留：
  - `docs/architecture/PROJECT_CONTRACTS.md` 中旧标签不得恢复、shadow 不得接正式的护栏。
  - `README.md` 中 MarketEnv / SectorEnv 历史边界入口。
  - 旧训练 manifest / 历史 observation schema 生命周期说明。
- 退役不再推进：
  - `MarketStateLayeredShadow v0`、`fix-menv-1` 的 P0.5/P0.6/P0.6b/P1 分层路线。
  - `score_ema3_ema5_raw_v1` 趋势 override 候选。
  - `SectorEnv governed-safe samples v0` 作为“先做样本再决定状态”的路线。
- 候选删除对象，必须用户审核后执行：
  - `tools/diagnostics/build_market_state_layered_shadow.py`
  - `tests/tools/test_build_market_state_layered_shadow.py`
  - `tools/diagnostics/build_market_env_validation.py` 中趋势 override writer 相关代码
  - `tests/tools/test_build_market_env_validation.py` 中趋势 override writer 测试
  - 与上述路线只相关、且无正式消费者的 tmp 产物目录
- 删除前必须执行：
  - `git ls-files <path>` 确认是否 Git 追踪。
  - `rg "<符号或文件名>" README.md docs tests tools zservices strategies share` 确认消费者。
  - Docker 跑相关 observation / validation 单测，确认不会回归。

### 10.1）P3 退役与清理分阶段计划

| 阶段 | 工作项 | 状态 | 完成标准 |
|---|---|---|---|
| P3-0 | 全仓退役审计 | 待做 | `rg` 查清旧状态字段、分层 shadow、趋势 override、Sector 状态字段的生产者和消费者 |
| P3-1 | 消费者迁移确认 | 待做 | RL v10 已不消费硬标签、五轴候选、板块生命周期状态；v9 rollback 仍可解释 |
| P3-2 | 契约冻结标记 | 待做 | README / PROJECT_CONTRACTS / fix-menv-2 写清哪些 history-only、哪些 forbidden-for-v10、哪些仍为非 RL 正式消费者保留 |
| P3-3 | 测试防回流 | 待做 | no-state-leak、probability split、breadth reader、index join、serving signature 测试通过 |
| P3-4 | 小批次删除 | 待审核 | 仅删除已确认无正式消费者的 shadow 脚本、CLI 参数、测试和 tmp 产物；删除前确认 Git 追踪 |
| P3-5 | 删除后验收 | 待做 | Docker 局部测试、ruff、`git diff --check` 通过，且 README / PROJECT_CONTRACTS 无已删除入口 |

### 10.2）退役对象分层

- A 类：必须保留为护栏。
  - 旧标签不得恢复、shadow 不得接正式、v10 禁入黑名单、防回流测试。
  - 原因：这些不是旧功能残留，而是防止后续把坏输入接回 RL 的安全栏。
- B 类：保留为历史兼容。
  - `d1_observation_v9_sector13`、旧训练 manifest、旧 serving 签名、历史回放解释。
  - 原因：v10 训练失败时需要 v9 incumbent 回退，不能把历史 schema 一删了之。
- C 类：冻结不再推进。
  - `MarketStateLayeredShadow v0`、`fix-menv-1` 的 P0.5/P0.6/P0.6b/P1 分层路线、`score_ema3_ema5_raw_v1` 趋势 override、`SectorEnv governed-safe samples v0` 状态路线。
  - 原因：这些路线已触发停止或不再符合 raw facts to RL 主线。
- D 类：迁移替换，不直接删除。
  - `D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES` 需要拆成概率核心字段与五轴候选字段。
  - `D1_SECTOR_FEATURE_NAMES` 的 v10 版本需要从 `sector_heat_level_code` 迁到连续事实候选。
  - `market_breadth_daily` 需要 v10 专用 reader，只读数值事实和 missing flag。
  - 原因：这些仍有数据价值，问题是消费者和字段语义要切开。
- E 类：候选删除。
  - `tools/diagnostics/build_market_state_layered_shadow.py`。
  - `tests/tools/test_build_market_state_layered_shadow.py`。
  - `tools/diagnostics/build_market_env_validation.py` 中趋势 override writer 函数、CLI 参数和短摘要字段。
  - `tests/tools/test_build_market_env_validation.py` 中趋势 override writer 测试。
  - `runtime_data/tmp/market_state_layered_shadow/`、`runtime_data/tmp/market_env_trend_override_candidate/` 等 tmp 产物。
  - 原因：确认无正式消费者后才可删；删除不是 P2 前置，必须等 v10 防回流测试成型后小批次执行。
- F 类：当前明确不得删除。
  - `zservices/market_env/validation_report_service.py`。
  - `tools/diagnostics/build_market_env_validation.py` 主入口。
  - `zservices/sector/sector_feature_provider.py`。
  - `runtime_data/market_env_daily_facts_last.json` 指针语义。
  - `runtime_data/market_breadth_daily_last.json` 事实源语义。
  - 原因：这些仍被训练、周治理、rootcause、LGBM/选股、读板或 v10 raw facts 数据供给复用；只能瘦身具体无效分支，不能整文件删除。

### 10.3）删除批准规则

- 删除文件前必须先给出：
  - `git ls-files <path>` 结果，确认是否 Git 追踪。
  - `rg "<文件名/函数名/字段名>"` 结果，确认消费者。
  - 替代入口：删除后哪个正式入口仍能回答同一问题。
  - Docker 验证命令：至少覆盖 observation 契约、serving 签名和被删工具相邻测试。
- 禁止：
  - 因为 `fix-menv-2` 不再使用某功能，就删除仍被 LGBM、周治理、rootcause、交易计划读板或历史回放消费的代码。
  - 为了关键词清零删除 `must_not_read_as`、history-only、forbidden-for-v10 这类安全护栏。
  - 一次性删除 `validation_report_service.py` 这类仍有正式消费者的巨型脚本。

## 11）模型治理五问

- 模型在学什么：
  - RL 学“在原始市场、板块、个股、组合事实下，哪个 trader 应如何调整目标仓位”。
- 谁生产它：
  - `zservices/training/rl_training_runtime.py` 与正式 RL 训练 runner。
- 谁消费它：
  - 4 个 trader 的 `RL incumbent basket serving`，再进入 `trader -> team fusion -> final plan`。
- 失败时如何回退：
  - v10 训练失败或签名不兼容时，保留当前 v9 incumbent，不清空上一版可用模型。
- 版本与产物如何追踪：
  - `MODEL_VERSION_REGISTRY.md`、`model_version_contracts.py`、训练 manifest、observation contract、feature_set_id 同步写明。

## 12）测试与防回归要求

- 必须新增或修订的测试：
  - observation 契约测试：v9 仍可解释，v10 字段清单稳定。
  - no state leakage 测试：v10 不包含 `probability_top1_label / trend_phase / layered / resonance_level` 等状态结论字段。
  - probability retained 测试：v10 保留 5 类概率、top2 margin 和 entropy，避免误把“概率不确定性事实”也删掉。
  - probability split 测试：v10 不能通过 `D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES` 一次性吃回全部 14 维，必须排除五轴候选字段。
  - injection split 测试：`rl_training_runtime_market_env.py` 对 v10 不能把 14 维 MarketEnv 字段整包注入每只股票 DataFrame，必须按 feature group 注入。
  - v9 compatibility 测试：v9 和选股/LGBM 链仍能使用 14 维兼容概率字段，不被 v10 拆分误伤。
  - schema lifecycle 测试：v10 训练验证完成前 `RL_OBSERVATION_SCHEMA_VERSION_FORMAL` 仍指向 v9；v10 签名不兼容时可回退 v9。
  - sector replacement 测试：v10 不含 `sector_heat_level_code`，如加入 `sector_heat_resonance_score`，必须证明它按连续事实读取。
  - sector resonance source 测试：`sector_heat_resonance_score` 不得由 `sector_heat_resonance_level_code / sector_heat_trend_phase_code` 反向派生。
  - breadth reader 测试：v10 只读市场广度数值事实，不读取 S1 展示用风险提示或 forbidden uses。
  - breadth history coverage 测试：训练窗口内 breadth 历史覆盖不足时写 missing flag 或阻断 v10 训练准备，不 silent fallback 成最新快照。
  - breadth deferred 测试：若 P0.5 判定 breadth 回填不可行，v10 第一期 manifest 必须明确 `raw_breadth_deferred_reason`，且 observation 字段清单不含伪造 breadth。
  - index join 测试：v10 能按交易日对齐指数 raw facts，缺失时写 missing flag，不 silent fallback 成状态标签。
  - index feature derivation 测试：`market_index_features_v1` 从 `index_daily` 派生 ret/vol/drawdown 等事实，不读取 KM 状态字段。
  - training manifest 测试：v10 训练 manifest 写出 schema、feature_set_id、feature_groups。
  - serving 签名测试：v10 模型签名不兼容 v9 时不得硬续训或静默 serving。
  - UI no-state-main-read 测试：交易计划页、系统概览页和工具摘要不得把 `market_environment / market_trend_direction / market_risk_level / sector_heat_level_code / sector_heat_resonance_level_code` 渲染为主结论或交易暗示。
  - UI history-only disclosure 测试：若 UI 保留旧状态字段，必须带 history-only / diagnostic-only / no behavior change 说明。
- 推荐 Docker 命令：
  - `docker compose exec -T scheduler sh -lc "cd /app && python -m pytest tests/zservices/training/test_rl_training_env_enable_fundamental.py tests/unit/zservices/test_rl_serving_runtime.py --no-cov -q"`
  - `docker compose exec -T scheduler sh -lc "cd /app && python -m ruff check strategies/ai_traders/trader_stable_observation.py share/contracts/model_version_contracts.py share/contracts/market_env_contracts.py"`

## 13）停止条件

- 如果 v10 只是把旧状态字段改名，没有减少不可靠中间结论，停止。
- 如果需要恢复旧标签市场、旧 MarketEnv 五轴主链或第二套 SectorEnv 状态主链，停止。
- 如果 v10 训练 manifest 不能清楚写出字段、版本和回退，停止。
- 如果正式训练后 `offline_eval / promotion_evidence / phase25` 明确变差，回退 v9 incumbent，不继续堆字段。
- 如果继续新增文档和字段但没有 observation 行为变化或训练验证，停止扩写，转实现最小闭环。
