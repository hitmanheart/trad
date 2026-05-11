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

- 额外补充的旧路线评估结论：
  - 采纳“不要再开 P0.7 / 不继续包装硬编码规则”；旧状态分类路线已经走到是否继续存在的一票否决点，继续叠加候选只会延长噪音路线。
  - 不采纳“继续把 P0 样本扩到 252 天再判失败”作为主线，因为 P1 已触发停止，继续扩样本会把资源继续消耗在旧状态分类路线，而不是转向 raw facts to RL。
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
| P0 | 记录路线切换设计 | 已完成 | 本文档、README、PROJECT_CONTRACTS、fix-menv-1 同步 |
| P0.5 | 上游数据可训练性前置审计 | 已完成（breadth 延后） | 已确认 v10 第一期不带 `raw_breadth`，注入层写 `raw_breadth_deferred_reason`；指数 raw facts 已接入；`sector_heat_resonance_score` 仅保留候选，不进本批 RL v10 |
| P0-UI | UI 口径审计 | 已完成（主读法已降级） | 已查清 `zui/services/system_tools_data_service.py`、`zui/pages/trading_plan_page.py`、`zui/pages/system_overview_page.py`：旧 `market_environment / trend / risk` 不再拼成当前市场答案；板块主展示改为 `sector_heat_resonance_score` 连续事实和切换次数，level/phase 仅作历史诊断 |
| P1 | 设计 v10 observation 契约 | 已完成 | 已新增 `d1_observation_v10_raw_env_facts` candidate，v9 仍是 formal/rollback，feature_set_id 写入训练契约 |
| P2 | 实现 v10 observation builder | 已完成 | 单测锁定 v9/v10 差异；v10 不吃五轴 candidate；v9 14 维兼容不变 |
| P2-1 | 拆分 MarketEnv 概率契约 | 已完成 | `D1_MARKET_ENV_PROBABILITY_CORE_FEATURE_NAMES / AXIS_CANDIDATE / RAW_MARKET / RAW_FACTS` 已拆分 |
| P2-2 | 建立市场广度 v10 reader | 已由 P5-2 承接完成（v10.1） | v10 第一期不伪造 breadth 历史；v10.1 已通过显式 `enable_market_env_raw_breadth` 从 `market_breadth_daily_history` 读取 raw breadth，仍禁止 silent fallback 最新快照 |
| P2-3 | 建立指数 raw fact join | 已完成 | `rl_training_runtime_market_env.py` 从 index daily 派生 6 个 raw index facts 并按交易日注入 |
| P2-4 | 明确 sector resonance 准入 | 已完成（连续事实候选） | 代码审计确认 `sector_heat_resonance_score` 由 `sector_heat_strength -> rolling persistence -> 3/5/7/10/20d signal -> weighted score` 单向生成，再派生 level/phase；v10 只允许 score 作为连续事实候选，禁止 resonance level / trend phase 进入 v10 |
| P2-5 | UI facts-only 口径改造 | 已完成（最小主读法改造） | 交易计划页、系统概览页、工具摘要不再把 `market_environment / market_trend_direction / market_risk_level / sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code` 展示为主结论或交易暗示 |
| P2-6 | 改造 RL 注入层 | 已完成 | `rl_training_runtime_market_env.py` 已按 `enable_market_env_raw_facts` 在 v9 14 维与 v10 15 维之间切换 |
| P3 | 退役状态 shadow 代码 | 已完成（轻量收口，不大删） | 已完成消费者轻量确认、契约冻结说明和关键防回流测试；旧诊断/LGBM/UI 消费者暂不大规模删除 |
| P4 | 按 v10 安排 RL 最小 smoke 训练 | 已完成（candidate 留痕，不晋级） | 已完成两次最小 smoke：第一次 batch=`c523acdbbd74`，run=`rl_stable_20260507_195838_36463`，链路可训练但质量门禁未通过（profitability≈-0.0051，win_rate≈0.3737）；第二次 batch=`50166b33dc46`，run=`rl_stable_20260507_202041_36794`，manifest 写出 `d1_observation_v10_raw_env_facts / candidate / market15 / raw_env_facts`，质量门禁与证据门禁通过，但因 schema lifecycle 仍为 candidate，被 `observation_schema_lifecycle_not_formal` 阻断晋级；可控长训 batch=`212a85e045ea`、run=`rl_stable_20260507_222310_37839`，费前收益约 `0.0036`、现实最低佣金费后约 `-0.0104`、最大回撤约 `-0.0089`、胜率约 `0.4141`、交易胜率约 `0.5088`，相对兼容 incumbent 分数未改善，被 `score_improvement_below_threshold` 阻断；stable v9 incumbent/serving current 保持不变 |
| P5-0 | raw facts 覆盖证据补齐 | 已完成（只读审计扩展） | 复用 `raw_snapshot_coverage_audit`，新增 `market_breadth_history / sector_global_snapshots / rl_raw_env_facts_readiness` facts-only 证据；只回答 raw breadth 和 sector raw facts 是否具备 v10.1 接入条件，不触发下载、训练、交易或正式 registry |
| P5-1 | market breadth facts-only 历史回填 | 已完成（730 日训练窗口） | 新增并执行 `tools/diagnostics/backfill_market_breadth_daily_history.py`，复用 `generate_market_breadth_daily_report` 按交易日回填；短窗口先完成 `2026-04-01~2026-05-07` 共 23 个交易日；随后按 v10.1 推荐训练窗口回填 `2024-05-07~2026-05-07` 共 485 个开市日，462 个新写入、23 个已有跳过、错误 0；2 年覆盖审计显示 `market_breadth_history=ready 485/485` |
| P5-2 | v10.1 raw breadth observation 候选接入 | 已完成（candidate，不晋级） | 新增 `d1_observation_v10_1_raw_env_facts`，MarketEnv 输入从 v10 的 15 维扩为 20 维（9 维概率核心 + 6 维指数 raw facts + 5 维 market breadth raw facts）；只在显式 schema/profile 请求时启用，生命周期仍为 `candidate`，不得写正式 registry/current/serving |
| P5-3 | v10.1 raw breadth 最小 smoke | 已完成（candidate 留痕，不晋级） | batch=`4edafd20ecec`，run=`rl_stable_20260508_092550_39132`；manifest 写出 `d1_observation_v10_1_raw_env_facts / candidate / market20 / raw_env_facts_with_breadth`，raw breadth 历史 `ready` 且覆盖 `2024-05-07~2026-05-07` 共 485 个开市日；质量门禁与证据门禁通过，但因 `observation_schema_lifecycle_not_formal` 被阻断晋级，正式 v9 incumbent/serving current 未改变 |
| P5-4 | sector moneyflow 历史缺口补齐尝试 | 已完成（无法由当前接口补齐） | 2 年窗口 `moneyflow_ind_ths / moneyflow_cnt_ths` 各缺 91 个交易日，集中在 `2024-05-07~2024-09-09`，另有 `2024-11-04 / 2025-01-20`；复用 `backfill_missing_date_snapshots.py` 补缺，Tushare provider 对缺口日返回空结果，行业资金流 `attempted=91/succeeded=0/failed=91`，概念资金流抽样同样失败；近期自动更新正常，现有最早快照为 `20240910`，因此 THS sector moneyflow 不进入 v10.2 前置，除非未来取得可回补数据源 |
| P5-5 | v10.2 sector raw no-state observation 接入 | 已完成（formal-ready，四 trader smoke 可用） | 新增 `d1_observation_v10_2_raw_env_sector_facts`：复用 v10.1 的 `market20`，但 sector 从 `sector13` 收缩为 `sector7`，只保留 `ths_daily` 可追溯连续事实 `sector_pct_change / sector_turnover_rate / sector_count / sector_heat_strength / sector_heat_persistence / sector_breadth_ratio / sector_concentration_hhi`；不读取 `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code`，也不读取 2 年窗口缺口的 THS moneyflow 字段；2026-05-08 四 trader 最小 smoke 成功，stable/trend batch=`1a7aef1f3387`，opportunistic/explorer batch=`86dd3582c2fb`，manifest 写出 `sector7 / market20 / feature_count=565`，`learning_fields_shadow.status=success` 且禁入字段为空；v10.2 lifecycle 已切为 `formal`，长训产物通过质量/证据门禁后允许写正式 registry/current/serving |
| P5 | 根据训练结果调参 | 冻结（不主动自动调参） | v10.1 candidate 已证明“能吃 raw breadth 且不污染正式”，但最低佣金费后仍为负（约 `-0.0024`）；自动调参容易把模型调向短期过拟合或高换手，除非后续有明确长训证据，否则不推进 |

P4 追加硬护栏（2026-05-07）：
- `d1_observation_v10_raw_env_facts` 当前生命周期仍是 `candidate`，即使能完成 smoke，也不得写入正式 `trader_rl_incumbent_registry` 或 `serving_model_snapshots` current。
- 首轮 / 无兼容 incumbent 场景也必须先通过 `quality_gate` 与 `evidence_gate`；不得因为“没有同签名冠军”把亏损 smoke 模型晋级成 incumbent。
- 第二次 smoke 的 `promotion_decision.reason=observation_schema_lifecycle_not_formal`、`registry_write_gate.allowed=false`、`serving_model_snapshots.status=skipped`，证明 lifecycle 护栏已生效；正式入口仍指向 v9 `trader_rl_stable_2026-05-03_rl_stable_20260503_094836_361`。
- 可控长训（batch=`212a85e045ea`）使用 `d1_observation_v10_raw_env_facts / candidate / market15`，MarketEnv 15 维字段中五轴 candidate 命中数为 0，`raw_breadth_deferred_reason=market_breadth_history_not_connected_in_v10_initial_slice` 已写入 coverage；本轮费后收益仍为负，且 `promotion_decision.reason=score_improvement_below_threshold`、`registry_write_gate.allowed=false`，因此不能读作 v10 已具备正式赚钱优势。
- smoke 产物只作为“链路能吃 v10 raw facts / 护栏能阻断 candidate 晋级”的证据，不作为“v10 已经更赚钱、可以上正式”的证据。

P5-0 覆盖证据口径（2026-05-07）：
- 最小充分流程：不新建第二套 RL raw facts 审计脚本，复用 `tools/diagnostics/raw_snapshot_coverage_audit.py` 与 `zservices/preflight/raw_snapshot_coverage_audit_service.py`。
- 新增只读字段：
  - `market_breadth_history`：统计 `runtime_data/market_breadth_daily_history/*_market_breadth_daily.json` 在交易日窗口内的覆盖率，若只有 latest 或单日历史，则状态为 `sparse`。
  - `sector_global_snapshots`：统计 `ths_index / ths_member` global_versioned 快照是否存在和最新滞后天数；该快照只能读作近似 as_of 成分证据，不得包装成逐日真实历史成分。
  - `rl_raw_env_facts_readiness`：汇总 raw breadth、`ths_daily`、`moneyflow_ind_ths`、`moneyflow_cnt_ths`、`ths_index`、`ths_member` 覆盖状态，只给出 `ready/blocked` 与 blockers。
- 业务读法：该报告只决定“是否值得进入 v10.1 接入 raw breadth / sector raw facts”，不决定买卖、不改变 RL observation、不写正式 registry；如果 blockers 非空，继续保持 `raw_breadth_deferred_reason`，先补数据覆盖。
- 本轮 Docker 读数（`2026-05-07`，lookback≈0.1 年 / 23 个交易日）：`ths_daily / moneyflow_ind_ths / moneyflow_cnt_ths` 均 `missing=0`，`sector_global_snapshots.status=ready`；`market_breadth_history.status=sparse`，覆盖 `1/23`，最新历史日 `2026-04-30`，`rl_raw_env_facts_readiness.status=blocked`，blocker=`raw_breadth_history_sparse`。
- 回填后 Docker 读数（`2026-05-07`，lookback≈0.1 年 / 23 个交易日）：`market_breadth_history.status=ready`，覆盖 `23/23`，最新历史日 `2026-05-07`；`sector_global_snapshots.status=ready`；`rl_raw_env_facts_readiness.status=ready`，blockers=[]。
- 结论：短窗口内 raw breadth 和 sector raw facts 已具备 v10.1 接入设计条件；但这仍只是覆盖证据，不等于已经接入 RL、不等于 v10.1 会赚钱。下一步只能进入“v10.1 observation 契约与 reader 设计”，不得跳过契约直接训练。
- 730 日窗口补充审计（`2026-05-07`，lookback=2.0 年 / 485 个交易日）：`market_breadth_history.status=ready`，覆盖 `485/485`，最新历史日 `2026-05-07`；综合 `rl_raw_env_facts_readiness.status=blocked`，blocker=`sector_daily_or_moneyflow_snapshot_gaps`，原因是 sector moneyflow 快照存在 91 个缺口。业务读法：这不阻断“只接 raw_breadth 的 v10.1 smoke”，但阻断“同时接 sector raw facts”的更大方案。

P5-1 market breadth 回填边界（2026-05-07）：
- 新脚本 `tools/diagnostics/backfill_market_breadth_daily_history.py` 只是单日 `build_market_breadth_daily` 的交易日循环包装，复用 `generate_market_breadth_daily_report`，不新增第二套 breadth 算法。
- 输出只写 facts-only `runtime_data/market_breadth_daily_history/` 与 `runtime_data/market_breadth_daily_last.json`，不写 RL observation、reward、action、label、serving、订单、仓位、Team Gate 或 selector registry。
- 第一轮只回填短窗口 `2026-04-01~2026-05-07`，用于消除 v10.1 近期 smoke 的覆盖 blocker；第二轮已按 `2024-05-07~2026-05-07` 训练窗口补齐 485 个开市日。后续若训练窗口超过 730 日，必须再按对应窗口回填并重新跑 `raw_snapshot_coverage_audit`。

P5-2 v10.1 raw breadth observation 边界（2026-05-08）：
- `d1_observation_v10_1_raw_env_facts` 是 v10.1 candidate，不是 formal；v9 `d1_observation_v9_sector13` 仍是正式 incumbent/rollback，v10 `d1_observation_v10_raw_env_facts` 保持不变。
- 新增字段只复用 `runtime_data/market_breadth_daily_history/*_market_breadth_daily.json` 的 facts-only 历史，映射为 `market_breadth_ratio / market_breadth_5d_avg / market_breadth_up_count / market_breadth_down_count / market_breadth_missing_flag`；禁止 silent fallback 成 latest。
- 训练注入层通过 `enable_market_env_raw_breadth` 显式切换到 `raw_env_facts_with_breadth`，feature_set_id 读作 `market20`；未显式请求时 v9/v10 字段清单不变。
- 验收口径：只证明“RL 能吃进市场广度原始事实且不污染正式入口”；真正是否更赚钱必须后续用 fee-aware smoke/训练看费后收益、回撤、交易胜率和 registry gate，不得凭字段接入直接晋级。

P5-3 v10.1 raw breadth smoke 结果（2026-05-08）：
- Docker 命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/run_rl_training_from_schedule.py --mode smoke --trader-types stable --as-of-date 2026-05-07 --device cpu --max-parallel-traders 1 --observation-schema-version d1_observation_v10_1_raw_env_facts --smoke-stage1-timesteps 512 --smoke-stage2-timesteps 256 --smoke-eval-episodes 1"`。
- 产物：batch=`4edafd20ecec`，run=`rl_stable_20260508_092550_39132`，manifest=`runtime_data/training_runs/rl_stable_20260508_092550_39132/manifest.json`。
- 输入确认：`observation_schema_version=d1_observation_v10_1_raw_env_facts`，`observation_schema_lifecycle=candidate`，`feature_set_id` 含 `market20`，`market_env_feature_mode=raw_env_facts_with_breadth`，`raw_breadth_enabled=true`，`raw_breadth_history_status=ready`，`raw_breadth_rows=485`。
- 交易读数：`profitability_mean≈0.0029`，最低佣金口径费后收益≈`-0.0024`，最大回撤≈`-0.0085`，正收益日比例≈`0.5253`，交易胜率≈`0.5172`，compare_score≈`0.2222`。
- 护栏确认：`promotion_decision.reason=observation_schema_lifecycle_not_formal`，`registry_write_gate.allowed=false`，`serving_model_snapshots.status=skipped`；`trader_rl_incumbent_registry` 与 bootstrap registry 均未出现本 run、artifact 或 v10.1 schema。
- 业务结论：v10.1 证明“RL 能吃到市场广度原始事实，且 candidate 护栏能挡住误上线”；但最低佣金费后仍为负，只能作为链路证据，不能读作已经增强赚钱能力。

P5-4 sector moneyflow 缺口根因（2026-05-08）：
- 2 年窗口审计命令：`docker compose exec -T scheduler sh -lc "cd /app && python tools/diagnostics/raw_snapshot_coverage_audit.py --end-day 20260507 --lookback-years 2.0"`。
- 读数：`ths_daily_snapshot missing=0`；`ths_industry_moneyflow_snapshot missing=91`；`ths_concept_moneyflow_snapshot missing=91`；`market_breadth_history ready 485/485`。
- 缺口分布：`moneyflow_ind_ths / moneyflow_cnt_ths` 现有文件数均为 394，最早本地文件均为 `20240910_*`；缺口主要是 `2024-05-07~2024-09-09` 的早期历史，另有 `2024-11-04 / 2025-01-20`。
- 补齐尝试：`backfill_missing_date_snapshots.py --data-type moneyflow_ind_ths --start-day 20240507 --end-day 20260507 --write-progress` 对行业资金流尝试 91 天，`succeeded=0 / failed=91`；`moneyflow_cnt_ths` 抽样 `20240507` 同样失败。
- 失败原因：provider 返回 `empty provider result for trade_date snapshot`，说明当前 Tushare 接口/权限/历史可得性无法补这些日期；不是本地扫描口径导致的假缺口，也不是新增门禁能解决的问题。
- 业务结论：sector raw facts 从纯理论上可能有价值，但当前不可作为 v10.1/v10.2 的训练前置；若未来要接入，只能使用 `20240910` 之后可证明连续的窗口，或取得可回补的外部数据源后再重做覆盖审计。

## 10）退役清单

### 10.0）P3 轻量收口结论（北京时间 2026-05-11 10:18）

- 本轮 P3 只做轻量收口，不做大规模源码删除。
- 消费者确认：
  - RL raw sector observation 只读连续事实，不读 `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code`。
  - MarketEnv 五轴 candidate 已由 registry 与 observation contract 测试锁定为诊断专用，不进入 LGBM/RL/交易/仓位/Team Gate 正式消费者。
  - `validation_report_*`、`sector_validation_service`、`stock_selection_lgbm_ranker`、UI/周治理仍可能读取 sector 状态码作为历史诊断或候选研究，不在本轮删除。
- 契约冻结：
  - `fix-menv-1.md` 已压缩为旧路线停止证据，不再承担执行计划。
  - README / PROJECT_CONTRACTS / 本文件继续作为防回流护栏：history-only 可以解释历史，forbidden-for-v10 不得回流 RL。
- 测试防回流：
  - 关键测试锁定 raw sector observation 不含 sector 状态码。
  - 既有测试锁定 MarketEnv 五轴 candidate 不进入正式训练消费者。
- P5 调参冻结：
  - 当前不做自动调参；除非未来长训证据证明 raw facts schema 稳定带来收益，否则不主动调 reward / 超参数。

- 冻结保留：
  - `docs/architecture/PROJECT_CONTRACTS.md` 中旧标签不得恢复、shadow 不得接正式的护栏。
  - `README.md` 中 MarketEnv / SectorEnv 历史边界入口。
  - 旧训练 manifest / 历史 observation schema 生命周期说明。
- 退役不再推进：
  - `MarketStateLayeredShadow v0`、`fix-menv-1` 的 P0.5/P0.6/P0.6b/P1 分层路线。
  - `score_ema3_ema5_raw_v1` 趋势 override 候选。
  - `SectorEnv governed-safe samples v0` 作为“先做样本再决定状态”的路线。
- 候选删除对象，必须用户审核后执行：
  - `tools/diagnostics/build_market_state_layered_shadow.py`（已删除）。
  - `tests/tools/test_build_market_state_layered_shadow.py`（已删除，护栏迁移到 `tests/tools/test_market_state_layered_shadow_retirement_contract.py`）。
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
| P3-0 | 全仓退役审计 | 已完成（不执行删除） | 已用 `rg` 覆盖旧状态字段、分层 shadow、趋势 override、Sector 状态字段的生产者和消费者；已用 `git ls-files` 确认候选源码/测试被追踪、tmp 产物未追踪；结论见 10.4 |
| P3-1 | 消费者迁移确认 | 已完成（轻量） | 已确认 RL raw sector 分支不消费硬标签、五轴候选、板块生命周期状态；validation / LGBM / UI 仍有历史诊断消费者，暂不大删 |
| P3-2 | 契约冻结标记 | 已完成（最小） | README / PROJECT_CONTRACTS 已写清 raw facts to RL、history-only、forbidden-for-v10 和非 RL 诊断边界；本文件同步冻结 P5 |
| P3-3 | 测试防回流 | 已完成（关键项） | 已补关键 no-state-leak 测试：raw sector observation 不含 `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code`；既有测试锁定五轴 candidate 不进正式训练消费者 |
| P3-4 | 小批次删除 | 已完成（第一批） | 已删除未追踪 tmp 产物、趋势 override writer、MarketStateLayeredShadow v0 脚本与旧测试；防回流护栏迁移到轻量 contract test |
| P3-5 | 删除后验收 | 暂不适用 | 本轮不做大规模删除；以后每删除一个旧入口时再执行 Docker 局部测试、ruff、`git diff --check` 与引用检查 |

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
  - `tools/diagnostics/build_market_state_layered_shadow.py`（已删除）。
  - `tests/tools/test_build_market_state_layered_shadow.py`（已删除，替代测试为 `tests/tools/test_market_state_layered_shadow_retirement_contract.py`）。
  - `tools/diagnostics/build_market_env_validation.py` 中趋势 override writer 函数、CLI 参数和短摘要字段（已删除）。
  - `tests/tools/test_build_market_env_validation.py` 中趋势 override writer 测试（已删除）。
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

### 10.4）P3-0 全仓退役审计结果（2026-05-07）

| 对象 | Git 追踪 | 关键消费者 / 引用 | P3-0 结论 | 原因 |
|---|---:|---|---|---|
| `tools/diagnostics/build_market_state_layered_shadow.py` | 是 | 原引用为旧测试、README、PROJECT_CONTRACTS、fix-menv-2 | 已删除 | 2026-05-07 已确认无正式消费者；P0/P0.5/P0.6/P1 已停止，运行入口退役 |
| `tests/tools/test_build_market_state_layered_shadow.py` | 是 | 原直接 import 分层 shadow 工具 | 已删除 | 旧重测试随脚本删除；防回流改由 `tests/tools/test_market_state_layered_shadow_retirement_contract.py` 锁定 |
| `tools/diagnostics/build_market_env_validation.py` 趋势 override writer | 是 | 原引用为 `tests/tools/test_build_market_env_validation.py`、README、PROJECT_CONTRACTS | 已删除 | 2026-05-07 已小批次删除 writer 函数、CLI 参数和短摘要字段；保留 MarketEnv validation 主入口 |
| `tests/tools/test_build_market_env_validation.py` 趋势 override writer 测试 | 是 | 原引用为 validation CLI 参数和 writer 函数 | 已删除 | writer 已退役，测试同步删除；正式防回流改由 README / PROJECT_CONTRACTS / fix-menv-2 记录“不得恢复” |
| `runtime_data/tmp/market_state_layered_shadow/` | 否 | tmp 产物，无源码追踪 | 已删除 | 2026-05-07 已确认路径在仓库内且未被 Git 追踪后删除；只清临时证据，不读作源码功能退役完成 |
| `runtime_data/tmp/market_env_trend_override_candidate/` | 否 | tmp 产物，无源码追踪 | 已删除 | 2026-05-07 已确认路径在仓库内且未被 Git 追踪后删除；正式 daily facts、active pointer、manifest 不受影响 |
| `zservices/preflight/stable_env_shadow_summary.py` | 待单独确认 | weekly / brief / review_case_pack / UI | 不删 | 它是 S3 facts-only 只读摘要，仍被周治理、简报、review 和 UI 消费；只能保持禁止接 RL/仓位/订单 |
| `zservices/sector/sector_feature_provider.py` 的 `sector_heat_resonance_*` | 是 | SectorEnv validation、周治理、LGBM 候选、UI 诊断 | 不删，只降级读法 | `sector_heat_resonance_score` 是可复用连续事实；level/phase 只能历史诊断，不进 v10 |
| `zservices/market_env/validation_report_service.py` | 是 | MarketEnv validation、rootcause、历史读板 | 不删 | 巨型脚本仍有正式验证消费者；只能继续按函数级瘦身，不得整文件删除 |

- P3-0 人话结论：
  - 当前已完成第一批小批次清理：删除未追踪 tmp 产物、趋势 override writer、MarketStateLayeredShadow v0 脚本和旧重测试。
  - 不能“大扫除式删除源码”；后续仍需逐项审计，尤其 `stable_env_shadow_summary.py`、SectorEnv validation、LGBM 候选链仍有消费者。
  - MarketStateLayeredShadow 的“不得接正式消费者”护栏已迁移到更小的 retirement contract test，防止旧分层路线以后回流。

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


### 13.1）v10.2 训练推进口径（2026-05-08）

- 推荐路径：
  - 先跑 v10.2 短 smoke，确认 `observation_schema_version=d1_observation_v10_2_raw_env_sector_facts`、`feature_set_id` 含 `sector7` 与 `market20`、`metadata.sector_features.coverage` 非空。
  - 再评估训练加速措施：优先使用 `scheduler_iofast`、减少并行 trader、复用高预算脚本 schedule、先 `50000+20000` 可控长训，再决定是否跑超过 24 小时长训。
  - 若 v10.2 覆盖 ready，则后续训练以 v10.2 为新 schema 基线产生正式冠军；v9 只作 rollback，不再作为“必须赚钱打败”的硬对比门禁。
- 当前 smoke 证据：
  - 首次 smoke batch=`6504ea41d84c` 失败于 `learning_fields_shadow` 旧维度路径：期望 `565`、实际 `613`。
  - 已修复 `_build_learning_fields_shadow_artifact -> _build_latest_seat_shadow_observation` 的 `enable_sector_raw_facts` 漏传，并新增单测锁定。
  - 复跑 stable smoke batch=`1b0fd6f2d51f`、run=`rl_stable_20260508_110941_40086` 成功；随后按 2 并行 × 2 批完成 4 trader 最小 smoke：stable/trend batch=`1a7aef1f3387`，opportunistic/explorer batch=`86dd3582c2fb`。4 个 manifest 均写出 `observation_schema_version=d1_observation_v10_2_raw_env_sector_facts`、`feature_set_id` 含 `sector7` 与 `market20`、`feature_count=565`、`sector_count=7`、`market_count=20`、`learning_fields_shadow.status=success`、禁入状态码和 THS moneyflow 字段均未进入 sector feature group。
  - 长训前扶正链路确认：若保持 v10.2 为 candidate，即使模型表现好也会被 `observation_schema_lifecycle_not_formal` 阻断；因此已将 v10.2 lifecycle 切为 `formal`，但仍保留质量门禁、证据门禁、registry_write_gate 和 v9 rollback。
- 停止条件：
  - 如果 v10.2 manifest 没有写出 schema / feature_set_id / feature_groups / sector coverage，停止。
  - 如果 v10.2 sector raw 字段大量为 0/NaN，停止，回退 v10.1 长训。
  - 如果训练流程超过 24 小时前的短训 smoke 未证明可用，不进入长训。

### 13.2）后置待办：sector 状态码安全退役

- 当前状态（北京时间 2026-05-11 10:18）：暂缓大退役；只要 RL、订单、仓位、Team Gate 不读取三个状态码，就不继续扩大治理。后续仅在明确删除某个消费者前，按消费者审计、替代字段、Docker 验证的小批次流程处理。
- 待办目标：
  - 安全退役 `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code` 的非必要消费者，减少噪音和代码复杂度。
- 当前边界：
  - v10.2 RL observation 已禁止读取三个状态码；但生成链、validation、UI 诊断、LGBM 候选历史链路仍可能引用，不能未审计直接删除。
- 最小执行顺序：
  - 先 `rg` 消费者，区分 formal / diagnostic / history-only。
  - 对 UI 主读法、validation 报告、LGBM 候选测试逐个迁移或降级。
  - 删除前执行 `git ls-files` 确认追踪状态，并给替代字段或替代入口。
  - 删除后跑 observation 契约、SectorFeatureProvider、UI no-state-main-read、LGBM 候选相邻测试。
- 验收标准：
  - RL / 计划生成 / 订单 / 仓位 / Team Gate / selector registry 均不读取三个状态码。
  - 文档只保留 history-only / diagnostic-only 说明，不把状态码解释成板块阶段答案。
