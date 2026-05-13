# 文件路径：fix-jqxx-1.md
# 文件名：fix-jqxx-1.md
# 文件职责：记录 TradingPolicy 规则学习化评估、职责边界、技术路线、分阶段实施计划与当前进展。

# TradingPolicy 规则学习化评估与分阶段实施记录

## 0. 结论

- 不建议把 `TradingPolicy` 所有规则都交给机器学习。
- 建议把 `TradingPolicy` 中“软参数选择”逐步学习化，把“硬安全护栏”继续保留为确定性规则。
- 推荐目标不是让模型直接改订单或仓位，而是让模型输出可审计、可回滚的参数建议，再由 `TradingPolicy` 按硬规则裁剪。
- 当前项目已有 `trading_policy_tuning`、`trading_policy_tuning_batch`、`paper_active/trading_policy_config.json`、`trading_policy_chain` 等基础，适合做“参数顾问”，不适合直接做“全规则 ML 接管”。
- 当前阶段应先做 facts-only / shadow，不应直接改正式生产配置。
- 近期只建议推进 Phase 0～Phase 1；Phase 2 只允许先做 schema / shadow 设计，不建议立即训练模型或接入正式行为。
- advisor 不拥有独立 apply 权，只能作为现有 tuning / batch 的建议摘要进入现有 `trading_policy_chain` 证据链。
- MarketEnv 五轴当前可信度不足，只能作为诊断背景；Phase 1 默认不按五轴或 market_env 状态分桶，先做“不分桶、全局最佳候选”baseline，避免错误环境判断把参数选坏。
- 本文提到的能力提升百分比只表示“参数适应能力 / 资金利用能力”的预估，不承诺最终收益率。

## 1. 背景与业务目标

### 1.1 当前想解决什么

- `TradingPolicy` 当前负责把团队信号变成更可执行的目标仓位约束。
- 现有硬编码规则能保证可回放、可审计，但对市场变化的适应速度有限。
- 已观察到当前 tuning 产物存在“空闲现金过多、交易次数偏少、仓位使用不足”的现象。
- 业务上希望在不破坏风险底线的前提下，让现金比例、买入节奏、入场阈值等参数更灵活。

### 1.2 为什么要做

- 直接收益：减少长期低仓位或错过合格机会的问题。
- 风险收益：在不同市场环境下动态调整现金和换手，避免牛市过保守、熊市过激进。
- 工程收益：把参数选择从纯人工经验，升级为“历史证据 + 多窗口评估 + 可回滚建议”。
- 风险控制：把模型限制在参数建议层，不让它绕过止损、现金缓冲、单票上限、订单约束等硬护栏。

### 1.3 不要误解的目标

- 不是保证每次规则调整都更赚钱。
- 不是让模型直接输出最终订单。
- 不是让模型替代 selector、PositionSizing、Team Gate、RL。
- 不是让 paper/replay/backfill 的研究结果直接写入正式生产。
- 不是用单个窗口的回测胜负决定正式接管。

## 2. 当前结构与职责分工

### 2.1 当前结构

- `config/system/trading_policy_config.json`
  - TradingPolicy 的正式配置 SSOT。
  - 包含 `risk_level_defaults`、`take_profit_ladder`、`idle_cash_deployment`、`stop_loss_policy`。
- `zservices/trading/trading_policy_service.py`
  - TradingPolicy 规则执行入口。
  - 核心函数：`derive_policy_params(...)`、`apply_trading_policy(...)`。
  - 作用：根据市场风险、当前持仓、信号分数、价格/成本等信息，调整 target weights，并输出 `diagnostics.trading_policy`。
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
  - default/team 计划生成中调用 TradingPolicy。
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py`
  - 读取 paper-active TradingPolicy override。
  - 用 TradingPolicy 推导当日有效生成限制。
- `zservices/trading/trading_policy_tuning_batch_service.py`
  - facts-only 多窗口调参汇总。
  - 不修改生产参数，不写 paper_active。
- `zservices/trading/trading_policy_chain_evidence_service.py`
  - 串联 offline eval / tuning / paper auto evolution / paper active / manual ack 的证据链。

### 2.2 当前正式消费者

- `TradingPolicy` 仅允许作用于 default/team plan。
- per-trader artifacts 保持 evidence-only，不能让 TradingPolicy 学习化后偷偷接管单个 trader 计划。
- `diagnostics.trading_policy` 是关键审计出口，必须持续落盘参数快照、触发原因、效果摘要。

### 2.3 当前数据与产物基础

- `runtime_data/trading_policy_tuning_last.json`
  - 单窗口调参结果。
  - 当前窗口：`2026-05-08`。
  - 最近报告显示 60 日窗口内交易较少、idle days 较多，适合发现“仓位偏保守”问题，但不足以支撑全规则接管。
- `runtime_data/trading_policy_tuning_batch_last.json`
  - 多窗口调参汇总。
  - 当前历史记录显示 52 个窗口，具备多窗口对比基础。
- `runtime_data/trading_policy_chain_last.json`
  - 证据链产物。
  - 用于检查 offline eval、tuning、paper auto evolution、paper active 是否一致。
- `runtime_data/paper_active/trading_policy_config.json`
  - paper-active 参数覆盖。
  - 用于 paper lane，不应等同正式生产配置。
- `runtime_data/window_ends_position_sizing_last12.txt`
  - 可作为近期窗口批量评估入口之一。

## 3. 机器学习适合接管什么

### 3.1 最适合学习化的职责

- `target_cash_ratio`
  - 人话：不同市场风险下留多少现金。
  - 适合原因：这是连续参数，能通过多窗口收益、回撤、现金利用率评估。
  - 接管方式：模型输出建议值，TradingPolicy 再按最低现金缓冲和总仓位上限裁剪。
- `max_daily_turnover_buy / max_daily_turnover_sell`
  - 人话：一天最多买多少、卖多少。
  - 适合原因：交易过慢会错过机会，过快会增加费用和回撤；适合用历史窗口调参。
  - 接管方式：只允许在安全区间内调整，且保留高风险降速。
- `entry_delta_score`
  - 人话：买入信号门槛松紧。
  - 适合原因：不同市场阶段适合不同门槛，能通过命中率、收益、回撤和交易次数评估。
  - 接管方式：模型建议门槛偏移，不改 `policy_entry_score` 的生产者语义。
- `idle_cash_deployment` 的软参数
  - 包括 `deployment_fraction`、`min_cash_ratio_above_target`、部分 buy cap。
  - 适合原因：现金闲置问题可被历史回测和 paper feedback 量化。
  - 接管方式：先 shadow，再 paper-active；不允许突破 `min_cash_buffer_ratio`。
- `exposure_entry_score_curve_by_risk`
  - 人话：仓位越高，继续买入需要多强信号。
  - 适合原因：曲线形状可用多窗口数据校准。
  - 接管方式：只允许学习曲线参数，不允许绕过总仓位上限。

### 3.2 暂时只适合辅助建议的职责

- `take_profit_ladder`
  - 止盈阶梯可以做 shadow 对照，但不建议第一阶段自动接管。
  - 原因：止盈会影响持仓周期和回撤路径，样本噪音大，容易过拟合。
- `stop_loss_policy` 的阈值倍数
  - 可以做只读建议，例如不同市场环境下止损阈值是否过紧/过松。
  - 但止损“只减不增”的最终安全语义不能交给模型。
- 风险档映射
  - 可以研究市场环境到 `low/medium/high` 的映射是否合理。
  - 第一阶段不应替换现有 MarketEnv / risk_level 主链。

### 3.3 不应交给机器学习的职责

- 最低现金缓冲 `min_cash_buffer_ratio` 的硬底线。
- 总仓位上限 `max_gross_exposure_by_risk` 的硬上限。
- 高风险状态下的扩仓速度限制。
- 止损 forced sell 的最终裁决权。
- 单票上限、订单整数手、现金不足、费用、滑点、交易权限。
- `policy_entry_score` 的语义生产权。
- selector / posterior / sizing / Team Gate / RL 的职责。
- 是否把 shadow / paper / replay 结果直接推进正式生产。

## 4. 其他技术建议

### 4.1 推荐优先使用的技术

- 以下是技术推荐优先级，不等于实施阶段编号；Phase 1 实际只采用“第一优先级（固定网格搜索）+ 第三优先级（多窗口离线参数选择器）”的最小组合。
- 第一优先级：固定网格搜索 + 多窗口离线参数选择器
  - 最省心，和现有 tuning 服务最兼容。
  - 适合先扩展 `cash_shift / turnover_scale / entry_delta_shift`。
  - 新人开发读法：先在现有 `trading_policy_tuning` 里扩展候选参数集合，然后复用 offline eval 逐个候选回测评分。
  - 这一步严格说不是“训练模型”，而是“离线参数搜索”；它是 TradingPolicy 学习化的第一阶段。
- 第二优先级：贝叶斯优化候选生成（Phase 1b 条件增强）
  - 人话：在网格搜索发现“候选空间太粗”或“参数维度变多”后，用更少评估次数探索更可能好的参数。
  - 项目已有 `optuna` 依赖，不需要重建容器。
  - 但它不是 Phase 1 最小闭环必需项；第一版不强制实现。
- 第三优先级：离线参数选择器增强
  - 人话：把多窗口 tuning 结果整理成“哪组参数在多窗口里更稳”的查表型建议器。
  - 技术形态：规则化评分 + 稳定性门禁；分桶统计只能作为后续验证项，不能作为第一版默认行为。
  - 新人开发读法：输入 batch 结果、paper feedback 和必要的只读上下文摘要，输出 `{recommended_candidate, confidence, reasons, blocked_reasons}`。
  - 这一步仍然不需要训练复杂模型，但已经能根据历史证据给建议。
- 第四优先级：Bayes/Kelly 后验经验复用
  - 人话：项目仓位控制已有 Bayes/Kelly 证据治理经验，TradingPolicy 应复用其“证据成熟、fail-closed、窗口复评、门禁晋级”的治理模式。
  - 注意：这不是让 TradingPolicy 直接调用 `position_sizing_posterior` 接管参数；两者职责不同。
- 第五优先级：上下文多臂老虎机 contextual bandit
  - 人话：不同市场环境选择不同参数包。
  - 只适合长期使用，并且必须先证明上下文分桶优于“不分桶全局候选”。
  - 禁止直接使用 MarketEnv 五轴候选字段；若使用上下文，优先使用更可追溯的 raw facts、概率分布、广度、波动和已验证的风险档。
  - 第一版只做 shadow，不直接 apply。
- 第六优先级：单调约束模型 / 可解释模型
  - 例如 GAM、Explainable Boosting Machine、带单调约束的树模型。
  - 适合学习“风险越高，目标仓位不应越高”这类有方向约束的参数。
- 离线策略评估 OPE
  - 人话：不真实下单，也估算另一个策略当时可能怎样。
  - 适合验证参数建议是否只是在单窗口碰巧好。

### 4.1.1 本方案明确采用哪种技术

- Phase 1 最小闭环明确采用：固定网格搜索 + 多窗口离线参数选择器。
- Phase 1b 条件增强：Optuna / 贝叶斯优化候选生成。
- 近期不采用：深度学习、端到端强化学习、黑盒模型、大模型生成参数。
- 已具备依赖：`requirements.txt` 已有 `optuna`，可支持贝叶斯优化，不需要为此重建 Docker。
- 长期候选：contextual bandit 或单调约束可解释模型。
- 新人第一阶段开发目标：
  - 扩展现有 tuning 候选参数；
  - 先只支持固定网格候选；
  - 汇总多窗口候选表现；
  - 输出稳定性评分和推荐参数；
  - 写入 facts-only 报告；
  - 不训练模型、不改正式行为。
- 新人第二阶段开发目标：
  - 定义 advisor shadow schema；
  - 把第一阶段推荐结果包装成只读建议；
  - 接入现有读板；
  - 仍不拥有 apply 权。
- Optuna 触发条件：
  - 固定网格已完成至少 `8` 个有效窗口，推荐最近 `12` 个窗口，并形成可解释 baseline；
  - 候选空间扩大到人工网格成本明显变高；
  - 单次/多窗口评估耗时可控；
  - 已明确最大候选数、参数边界和停止条件。

### 4.1.2 贝叶斯优化与离线参数选择器的职责差异

- 贝叶斯优化负责“提议下一批候选参数”。
  - 输入：历史候选参数与评分结果。
  - 输出：下一批值得评估的参数组合。
  - 强项：候选空间变大时，比全量网格更省评估次数。
- 离线参数选择器负责“从已评估候选中选择当前建议”。
  - 输入：多窗口 tuning / batch 结果、paper feedback、门禁状态；MarketEnv 只能提供只读背景，且第一版不参与分桶决策。
  - 输出：推荐候选、置信度、原因、阻断原因。
  - 强项：更适合做治理决策，能解释为什么推荐 / 为什么不推荐。
- 谁更强：
  - 搜候选方面，贝叶斯优化更强；
  - 做治理决策、解释、阻断方面，离线参数选择器更强；
  - 两者不是替代关系，推荐组合使用。
- 在本项目中的推荐分工：
  - Phase 1：固定网格搜索提供稳定 baseline，多窗口选择器给出可解释建议；
  - Phase 1b：贝叶斯优化只作为候选生成增强，不替代 baseline；
  - Phase 2：离线参数选择器汇总候选结果并生成 shadow 建议；
  - Phase 3 以后：仍由 paper-active / chain evidence / ack 决定是否进入 paper，不由贝叶斯优化直接决定。

### 4.1.3 与现有 Bayes/Kelly 的关系

- 当前项目已有 Bayes/Kelly 仓位控制闭环，负责可信度、调仓证据与仓位缩放。
- TradingPolicy 参数学习不应复制 Bayes/Kelly 的仓位后验职责。
- 可以复用的经验：
  - 样本成熟后才晋级；
  - 证据不足 fail-closed；
  - 多窗口复评；
  - latest/history/manifest；
  - 不把单窗口赚钱当正式放行。
- 不能复用成一件事：
  - Bayes/Kelly 负责 position sizing 的 posterior / scale；
  - TradingPolicy 参数学习负责现金、换手、入场阈值等 policy 参数建议；
  - 两者都影响仓位，但 owner 不同，不能互相覆盖。

### 4.2 不建议优先引入的技术

- 端到端深度强化学习直接接管 TradingPolicy。
  - 风险过高，样本不足，难审计，容易绕过硬护栏。
- 让大模型直接生成正式参数。
  - 可用于解释和辅助 review，不应作为正式参数生产者。
- 复杂规则引擎替代现有 TradingPolicy。
  - 当前问题不是规则表达能力不足，而是参数如何依据证据更新。
- 新开第二套 TradingPolicy 主链。
  - 会造成脑裂，破坏现有 `diagnostics.trading_policy` 和 paper-active 链路。

## 5. 关键契约与边界

### 5.1 模型治理契约

- 模型名称建议：`trading_policy_parameter_advisor_v1`。
- 职责：只产参数建议、置信度、证据摘要，不直接改订单、不直接改仓位。
- apply 权限：无独立 apply 权；任何建议必须通过现有 chain evidence、paper-active 和人工 ack 机制。
- 生产者：offline eval、trading_policy_tuning、tuning_batch、paper feedback。
- 消费者：
  - 第一阶段：诊断报告和人工评审。
  - 第二阶段：shadow 读板。
  - 第三阶段：paper-active 参数配置。
  - 正式阶段：仅在治理门禁通过后，以受限参数覆盖形式使用。
- 版本字段必须包含：
  - `advisor_version`
  - `training_window`
  - `source_artifact_paths`
  - `source_artifact_hashes`
  - `candidate_params`
  - `confidence`
  - `fallback_policy_version`
  - `facts_only`

### 5.1.1 防脑裂约束

- 不新增第二套 TradingPolicy 执行入口。
- 不新增第二套 paper-active 参数覆盖入口。
- 不新增第二套多窗口调参 latest。
- 不新增第二套正式读板结论。
- advisor 只能读取现有产物并产出建议摘要，不能替代：
  - `trading_policy_tuning_last.json`
  - `trading_policy_tuning_batch_last.json`
  - `trading_policy_chain_last.json`
  - `runtime_data/paper_active/trading_policy_config.json`
- 若未来必须新增 advisor 产物，必须挂入现有 `trading_policy_chain`，并明确 `facts_only=true / behavior_changed=false`。

### 5.1.2 MarketEnv 与 risk_level 使用边界

- 当前事实：
  - `README.md` 已明确 `runtime_data/market_env_validation_last.json` 只服务验证 / 治理，禁止反向改写训练或交易计划主链。
  - MarketEnv 五轴 candidate 已在 `fix-menv-2.md` 中定位为诊断专用，不进入 LGBM / RL / 交易 / 仓位 / Team Gate 正式消费者。
  - 本轮只读抽取 `runtime_data/market_env_validation_last.json`：多指数摘要语义一致率约 `26.1%`，转折捕获率约 `6.6%`，原始低置信率约 `85.9%`；`123.txt` 中 `23.9% / 11.1% / 81.3%` 对应 `000300.SH` 等局部口径，方向属实但不应当作全局唯一数字。
- 使用原则：
  - Phase 1 默认不使用 MarketEnv 五轴或 market_env 状态分桶。
  - Phase 1 baseline 必须先做“不分桶、全局最佳候选”。
  - 如果后续尝试分桶，只能作为 shadow 对照，并必须证明分桶结果优于不分桶 baseline。
  - 五轴候选字段不得成为 TradingPolicy 参数选择、训练标签、正式门禁或 apply 依据。
  - 如需市场上下文，优先使用可追溯 raw facts、概率分布、广度、波动，以及现有 `TradingPolicy` 已消费的 `risk_level` 结果；仍必须保留回退到全局候选。
- 人话：当前市场环境五轴“说不准”的概率较高，不能让它决定真钱参数；最多先当旁证看，证明有用后再一点点接入。

### 5.1.3 advisor 与现有 `_infer_risk_level()` 优先级

- 当前代码事实：`zservices/trading/trading_policy_service.py::_infer_risk_level()` 已读取 `market_env_evidence`，先看 `risk_level`，再用 `environment / trend_direction / volatility_state` 推导 `low / medium / high`，随后由 `risk_level_defaults` 推导 `target_cash_ratio` 等默认参数。
- 冲突风险：
  - 现有路径是 `market_env -> risk_level -> risk_level_defaults -> target_cash_ratio`。
  - 新 advisor 若也读取同源 MarketEnv 并直接建议 `target_cash_ratio`，会形成双重消费或互相打架。
- 推荐边界：
  - Phase 1～2 中，advisor 的 `target_cash_ratio` 只能理解为“在现有 `risk_level` 档位确定后的档内微调候选”，不能替代 `risk_level -> risk_level_defaults` 映射。
  - 冲突时，优先级固定为：硬护栏 > `config/system/trading_policy_config.json` > `_infer_risk_level()` 与 `risk_level_defaults` > advisor shadow 建议。
  - 长期若要让 advisor 直接建议现金比例，必须先证明其多窗口稳定性优于现有 risk_level 查表，并补齐冲突优先级、回退规则、测试与契约。

### 5.2 门禁契约

- 当前阶段：增强阶段，不是正式替换阶段。
- 主目标：提升资金使用效率，同时控制回撤、换手和交易成本。
- 主指标：
  - 扣费后净收益；
  - 最大回撤；
  - 平均现金比例；
  - 交易次数与换手。
- 辅助指标：
  - 胜率；
  - profit factor；
  - idle days；
  - 订单拒绝 / 部分成交；
  - 单票集中度；
  - 高风险日扩仓次数。
- 安全底线：
  - 不突破最低现金缓冲；
  - 不突破总仓位上限；
  - 不绕过止损只减不增；
  - 不改变 `policy_entry_score` 生产语义；
  - 不扩大 TradingPolicy 消费者范围；
  - 不自动写正式生产配置。
- 禁止门禁：
  - 禁止要求每个窗口都更赚钱；
  - 禁止用单个 fail 否定 shadow 研究；
  - 禁止只看收益、不看回撤和换手；
  - 禁止把 paper/replay 结果冒充正式生产证据。

## 6. 训练设计评估

### 6.1 当前是否应该训练模型

- 当前不建议直接训练独立模型。
- 原因：
  - 现有证据足够做调参和 shadow 建议，但不足以支撑正式模型接管。
  - 最近 paper auto evolution 显示 `paper_trading_feedback_insufficient_days:12<20`，说明 paper 反馈仍不足。
  - TradingPolicy 参数样本本质是低频决策，直接训练复杂模型容易过拟合。
  - 当前已有 tuning / batch / paper-active 链路，先扩展这些链路比新训模型更省心、更稳。
- 近期合理目标：
  - Phase 1：先做规则化评分 + 多窗口调参；
  - Phase 2：只设计 advisor schema 和 shadow 读板；
  - 训练模型只能作为 Phase 2 后半段或 Phase 5 的候选，不进入近期实施。

### 6.2 训练输入数据是否具备

- 已具备的高可信输入：
  - `runtime_data/trading_policy_tuning_last.json`
  - `runtime_data/trading_policy_tuning_batch_last.json`
  - `runtime_data/trading_policy_chain_last.json`
  - `runtime_data/paper_active/paper_auto_evolution_last.json`
  - `runtime_data/paper_active/trading_policy_config.json`
  - trading plan offline eval 产物；
  - paper trading feedback；
  - 现有 `TradingPolicy` 已推导的 `risk_level` 与参数快照；
  - `diagnostics.trading_policy` 参数快照与效果留痕。
- 低可信或受限输入：
  - MarketEnv 五轴候选字段当前只允许 diagnostic-only，不能直接进入参数选择器、训练标签或正式门禁。
  - `market_env_validation_last.json` 只能用于验证“上下文是否可信”，不能作为反向改写 TradingPolicy 参数的依据。
  - 市场上下文第一版只能做报告旁证；若发现上下文分桶弱于全局 baseline，必须降级为不分桶。
- 当前不足：
  - paper feedback 天数不足；
  - 单窗口交易样本偏少；
  - tuning batch 有 reused 历史报告，需要复核与当前主链是否完全一致；
  - 反事实标签不足，例如“如果当时使用另一组参数，5/20/60 日扣费后表现如何”；
  - 状态桶样本不足，例如不同 risk_level / volatility / breadth 下的参数效果。
- 是否能自动持续更新：
  - 现有 scheduler / weekly governance 已有 TradingPolicy tuning batch 任务基础；
  - paper-active 和 chain evidence 已有产物基础；
  - 但“训练数据集”尚未形成稳定 manifest，不应直接进入模型训练。
- 这句话的准确含义：
  - 可以自动跑评估；
  - 可以自动更新 facts-only tuning / batch 报告；
  - 暂不应该自动训练独立模型；
  - 暂不应该自动把模型建议写入 paper-active 或正式配置。
- manifest 是什么：
  - 人话：训练数据清单。
  - 它要写清楚用了哪些输入文件、哪些窗口、生成时间、hash、样本数量、标签口径、过滤规则、是否含 replay/backfill。
  - 没有 manifest，就不知道模型到底学了哪批数据，后续复盘、回滚、追责都会困难。
- 训练数据集 manifest 最小字段：
  - `dataset_version`
  - `generated_at`
  - `window_ends`
  - `source_artifact_paths`
  - `source_artifact_hashes`
  - `sample_count`
  - `label_definition`
  - `feature_schema_version`
  - `excluded_sources`
  - `official_like_only`
  - `fallback_policy_version`
- 是否全面：
  - 对软参数调参基本够用；
  - 对全规则学习、止损学习、上下文参数选择不够。
- 是否高可信：
  - 正式 offline eval、paper feedback、diagnostics 属于高可信来源；
  - 已经进入 TradingPolicy 诊断的 `risk_level` 可作为现状对齐字段，但不能把它误读成 MarketEnv 五轴已可靠；
  - replay/backfill 只能作为研究候选，不能直接当正式训练真值。

### 6.3 训练特征与标签设计

- 推荐特征：
  - 市场环境：第一版只保留 `risk_level`、波动、广度、概率分布 / raw facts 摘要作为只读解释字段，不使用 MarketEnv 五轴候选分桶；
  - 账户状态：现金比例、持仓数量、总仓位、单票集中度；
  - 信号状态：候选数量、最高 `policy_entry_score`、分数分布、持仓/新增信号比例；
  - 执行状态：历史换手、订单拒绝、部分成交、费用、滑点；
  - 当前参数：`target_cash_ratio`、`max_daily_turnover_buy/sell`、`entry_delta_score`、idle cash 参数。
- 推荐标签：
  - 5/20/60 日扣费后净收益；
  - 最大回撤；
  - 平均现金比例；
  - idle days；
  - 换手与交易成本；
  - 订单失败 / 现金约束次数；
  - 参数候选相对 baseline 的 delta。
- 禁止标签：
  - 不得用未来不可得信息；
  - 不得用正式订单结果反推 selector / RL 职责；
  - 不得把 paper/replay 单一路径结果当唯一真值；
  - 不得把“最终赚钱”硬塞给局部参数学习。

### 6.4 训练参数设计

- 第一阶段不训练预测模型，只做候选参数搜索：
  - `cash_shift`
  - `turnover_scale`
  - `entry_delta_shift`
  - `deployment_fraction`
  - `min_cash_ratio_above_target`
- 候选生成方式：
  - Phase 1 只用固定网格，保证 baseline 稳定、可复现；
  - Phase 1b 才允许加入贝叶斯优化，在固定边界内补充少量更可能优的候选；
  - 两者产物都必须进入同一套 tuning / batch / chain evidence。
- 若后续训练 advisor，建议先用可解释、低容量模型：
  - 线性/岭回归；
  - GAM / EBM；
  - 带单调约束的树模型；
  - contextual bandit 的离线候选选择器。
- 参数边界必须硬编码在 TradingPolicy 或配置校验层：
  - 目标现金不能低于最低现金缓冲；
  - 总仓位不能超过风险档上限；
  - 高风险状态买入 cap 不能被模型放大；
  - 止损只减不增不能被模型取消。
- 模型复杂度控制：
  - 禁止第一版使用端到端深度 RL；
  - 禁止第一版使用大模型直接产正式参数；
  - 禁止无解释黑盒模型直接进入 paper-active。

### 6.5 奖励 / 目标函数设计

- 推荐目标函数：
  - `score = net_return - drawdown_penalty * abs(max_drawdown) - turnover_penalty * turnover - concentration_penalty * concentration - order_failure_penalty * order_failures`
- 已有基础：
  - 当前 tuning 已有类似 `total_return - drawdown_penalty*abs(max_drawdown) - turnover_penalty*(turnover/avg_nav)` 的综合评分。
- 建议新增惩罚项：
  - 现金过度闲置惩罚；
  - 高风险日扩仓惩罚；
  - 订单失败 / 部分成交惩罚；
  - 单票集中度惩罚；
  - 参数频繁跳变惩罚。
- 禁止奖励设计：
  - 禁止只奖励收益；
  - 禁止奖励更高仓位本身；
  - 禁止把 TradingPolicy 训练成 selector；
  - 禁止把止损未触发误奖励为“持有更久”；
  - 禁止要求每个窗口分数单调提升。

### 6.6 周期性自动训练 / 调参设计

- 当前阶段只建议周期性自动评估，不建议周期性自动训练。
- 不是不能自动化；而是先自动评估，再决定是否需要训练。
- 推荐频率：
  - 每周一次 TradingPolicy tuning batch；
  - 每月一次多窗口稳定性复核；
  - paper feedback 达到最小天数后再触发 paper-active 评审；
  - 市场剧烈变化时允许人工触发一次 no-write 评估。
- 资源约束：
  - 长跑 / 大 I/O / 多窗口评估优先放 `scheduler_iofast`；
  - 不建议放慢盘 `scheduler` 跑 TradingPolicy 多窗口评估；
  - 不抢正式 `scheduler` request 消费入口；
  - 避免与 RL 周训、selector 周训、全量 backfill 同时跑；
  - 默认使用最近 12 个窗口做轻量评估，必要时人工确认后再扩大。
- 调度建议：
  - 不新增第一版周期任务；
  - 先复用 weekly governance / existing scheduler training mixin 的调度语义，但实际长跑执行容器优先用 `scheduler_iofast`；
  - 只有 Phase 1 产物稳定后，才考虑新增或打开周期任务。
- 自动写入限制：
  - 自动任务只写 facts-only tuning / batch；
  - 不自动写 `paper_active`；
  - 不自动写正式配置；
  - paper-active 必须人工 ack。

### 6.6.1 不周期自动训练，如何适应市场变化

- 适应市场变化不等于每周重训模型。
- 近期适应方式：
  - 每周自动评估参数候选；
  - 每月复核多窗口稳定性；
  - 市场剧烈变化时人工触发 no-write 评估；
  - 默认用全局最佳候选适应，不按 MarketEnv 五轴切换参数；
  - 如需上下文，只允许先用已验证的 `risk_level` 或 raw facts / 概率分布做 shadow 对照，且必须证明优于不分桶；
  - 证据足够后再更新 paper-active。
- 为什么这样更合理：
  - TradingPolicy 是低频策略参数层，频繁训练会放大噪音；
  - 市场短期波动不一定代表结构变化；
  - 自动评估比自动训练更省资源、更可审计；
  - 先更新参数建议，比训练复杂模型更快适应。
- 后续如果数据集 manifest 稳定，可以升级为：
  - 每周自动生成数据集；
  - 每月训练一次 advisor shadow；
  - 训练结果只进入 shadow；
  - paper feedback 达标后再人工 ack 进入 paper-active；
  - 正式 governed apply 仍需要额外门禁。

### 6.7 是否纳入统一评估

- 必须纳入统一评估。
- 推荐进入：
  - weekly governance review；
  - trading policy chain evidence；
  - formal evidence summary；
  - review case pack；
  - trading plan brief。
- 评估展示内容：
  - 当前参数版本；
  - 候选参数；
  - baseline vs candidate；
  - 多窗口净收益 / 回撤 / 换手 / 现金比例；
  - 是否满足 paper feedback 天数；
  - 是否允许进入 shadow / paper-active；
  - `behavior_changed=false` 或实际接管范围。
- 禁止：
  - 不允许 advisor 单独成为发布门禁；
  - 不允许只用一个 tuning report 做正式结论；
  - 不允许把 shadow 证据写成正式接管。

### 6.8 UI 展示设计

- 第一选择：利旧，不新建 UI。
- 推荐利旧入口：
  - weekly governance review；
  - trading plan brief；
  - review case pack；
  - 交易计划页已有 TradingPolicy / 仓位原因区域。
- 展示方式：
  - 新增只读卡片，而不是新页面；
  - 标明 `facts_only / shadow / paper-active / governed apply` 阶段；
  - 展示推荐参数、原因、风险、回退版本；
  - 展示“不能宣称什么”，例如不能宣称正式收益提升。
- 何时考虑新 UI：
  - 当 Phase 2 shadow 产物稳定；
  - 当多个策略/参数顾问都需要统一比较；
  - 当现有读板无法承载多窗口参数对比。
- 当前结论：
  - 不建议新建 UI；
  - 先利旧读板入口，避免重复展示和维护成本。

## 7. 分阶段实施路线

### Phase 0：冻结边界与白名单

- 目标：先说清楚哪些能学、哪些不能学。
- 工作项：
  - 梳理 `TradingPolicy` 参数白名单。
  - 梳理硬护栏黑名单。
  - 明确消费者仍限 default/team plan。
  - 明确失败回退到 `config/system/trading_policy_config.json`。
- 产物：
  - 本文档。
  - 后续可补 README / PROJECT_CONTRACTS 的最小契约入口。
- 验收：
  - 新人能读懂边界；
  - 不需要改代码即可判断后续任务是否越界。
- 状态：进行中；本文档为首版记录。

### Phase 1：扩展 facts-only 参数评估

- 目标：复用现有 tuning，不引入第二套主链。
- 近期范围：只做到 facts-only tuning / batch，不训练独立模型，不接入正式行为。
- 技术：固定网格搜索 + 多窗口离线参数选择器。
- 默认策略：先不分桶，输出全局最佳候选 baseline；MarketEnv 五轴不参与参数选择。
- 工作项：
  - 检查现有 `trading_policy_tuning_last.json` 和 batch 结果口径是否与当前主链一致。
  - 扩展候选参数，但先限制在软参数：
    - `cash_shift`
    - `turnover_scale`
    - `entry_delta_shift`
    - `deployment_fraction`
    - `min_cash_ratio_above_target`
  - 输出多窗口稳定性摘要。
- 产物：
  - `runtime_data/trading_policy_tuning_last.json`
  - `runtime_data/trading_policy_tuning_batch_last.json`
  - 可选新增 shadow/advisor 诊断产物，但不得替代现有 latest。
- 验收：
  - Docker 内能生成报告；
  - 报告 facts-only；
  - 不写 `paper_active`；
  - 不改正式配置；
  - 至少覆盖最近 `12` 个窗口或现有 batch 可用窗口，并标明样本不足窗口；
  - 输出 baseline vs candidate 的扣费后净收益、最大回撤、换手、平均现金比例、订单失败 / 拒绝摘要；
  - 多窗口稳定性的最小读法：多数窗口不劣于当前 baseline，且不存在“单个窗口大赢、其余窗口普遍变差”的形态。
- 状态：待实施。

### Phase 1b：Optuna / 贝叶斯优化候选增强

- 目标：当固定网格已经证明有价值，但候选空间变大时，用更少评估次数探索更优参数。
- 触发条件：
  - Phase 1 多窗口稳定，至少完成 `8` 个有效窗口，推荐优先看最近 `12` 个窗口；
  - 固定网格候选已形成可解释 baseline，且最优候选在相邻窗口的参数偏差不超过一个网格步长，或差异能被样本不足解释；
  - 当前网格过粗或新增参数后组合数量明显膨胀；
  - 已有明确参数边界、最大候选数、超时限制；
  - 仍保持 facts-only，不写 paper-active。
- 技术：Optuna / 贝叶斯优化候选生成。
- 工作项：
  - 复用 Phase 1 的评分函数；
  - 限制候选数量，例如额外 5～10 组；
  - 与固定网格候选一起进入 batch 汇总；
  - 输出“Optuna 是否真的比固定网格多带来稳定增益”。
- 状态：条件增强，不属于 Phase 1 最小闭环。

### Phase 2：参数顾问 shadow

- 目标：让模型/算法给出建议，但不改计划。
- 近期范围：先定义 schema 和读板口径；模型训练等待 Phase 1 多窗口证据稳定后再评估。
- 技术：离线参数选择器，先不用复杂模型。
- 工作项：
  - 定义 `trading_policy_parameter_advisor_v1` 输出 schema。
  - 输入多窗口 tuning、paper feedback、只读上下文摘要。
  - 输出候选参数、置信度、推荐原因、风险提示。
  - 在读板或 governance review 中展示。
- 可用技术：
  - 先用规则化评分 + 固定网格结果；
  - Phase 1b 通过后再纳入贝叶斯优化候选；
  - 样本足够后考虑 contextual bandit。
- 验收：
  - `facts_only=true`；
  - `behavior_changed=false`；
  - 缺数据时明确 degraded；
  - 不影响订单、仓位、正式配置；
  - paper feedback 有效天数不足 `20` 天时，只能展示 pending，不得推动 paper-active；
  - advisor 建议必须同时展示“不分桶全局候选”和“任何上下文候选”的对照，防止误把环境分桶当优势。
- 状态：暂不实施；只允许先做设计评审。

### Phase 3：paper-active 小范围接管

- 目标：在 paper lane 中验证参数建议，不影响正式生产。
- 工作项：
  - 在人工 ack 后写入 `runtime_data/paper_active/trading_policy_config.json`。
  - 只允许覆盖白名单参数。
  - 写清楚 `policy_version`、来源窗口、候选参数、回退版本。
  - 用 `trading_policy_chain_last.json` 串联证据。
- 验收：
  - paper-active 生效路径可审计；
  - 无 ack 不写入；
  - paper feedback 有效天数不足 `20` 天时保持 pending；
  - 参数建议在 paper lane 中至少完成 `20` 个有效反馈日，且没有放大回撤、换手、订单失败；
  - 失败时回退到 SSOT 配置。
- 状态：已有 paper-active 基础；待按新边界收口。

### Phase 4：governed apply 最小接管

- 目标：只在证据充分时，让少量软参数进入受治理的正式行为。
- 前置条件：
  - 多窗口结果稳定，至少 `8` 个有效窗口，推荐最近 `12` 个窗口；
  - paper feedback 达标，至少 `20` 个有效反馈日；
  - 净收益在多数窗口优于或不劣于 baseline；
  - 最大回撤恶化不超过 `3%`，换手恶化不超过 `10%`，订单失败 / 拒绝不恶化；
  - 消费者边界未扩大；
  - 文档、测试、回滚齐全。
- 允许接管：
  - `target_cash_ratio`
  - `max_daily_turnover_buy/sell`
  - `entry_delta_score`
- 不允许接管：
  - 止损最终裁决；
  - 最低现金缓冲；
  - 总仓位硬上限；
  - 订单构建和资金权限。
- 状态：暂不建议立即进入。

### Phase 5：上下文参数选择

- 目标：根据市场环境选择参数包，而不是固定参数。
- 技术：contextual bandit 或单调约束可解释模型。
- 工作项：
  - 先证明“不分桶全局候选”已经稳定，再评估上下文是否有增益。
  - 禁止按 MarketEnv 五轴候选字段分桶。
  - 可研究按已验证 `risk_level`、volatility、breadth、raw facts、概率分布置信桶分桶。
  - 使用 contextual bandit 或可解释模型选择参数。
  - 保留硬护栏和回退配置。
- 验收：
  - 每个状态桶样本充足，建议每桶有效样本不少于 `20`，否则自动降级为全局候选；
  - MarketEnv 相关上下文必须先通过独立验证，候选阈值可参考语义一致率 `>=55%`、转折捕获率达到当期契约下限、`ready_for_formal_promotion=true`，实施前必须按最新 README / validation 契约复核；
  - 上下文分桶必须稳定优于不分桶 baseline，否则停止；
  - 不要求每个桶每次都赚钱；
  - 只看长期多窗口风险收益和稳定性。
- 状态：长期方向，当前不做。

## 8. 影响面分析

### 8.1 数据源

- 配置：
  - `config/system/trading_policy_config.json`
  - `config/config.json`
- runtime_data：
  - `runtime_data/trading_policy_tuning_last.json`
  - `runtime_data/trading_policy_tuning_batch_last.json`
  - `runtime_data/trading_policy_chain_last.json`
  - `runtime_data/paper_active/trading_policy_config.json`
  - `runtime_data/manual_review_ack.json`
  - `runtime_data/window_ends_position_sizing_last12.txt`
  - `runtime_data/market_env_validation_last.json`，只用于验证 / 治理读法，不用于反写参数选择。
- 上游服务：
  - offline evaluation；
  - paper trading feedback；
  - MarketEnv，只能作为受限只读上下文；
  - trading plan generation。

### 8.2 消费者

- 正式消费者：
  - default/team trading plan。
- 影子 / 研究 / 诊断消费者：
  - trading_policy_tuning；
  - trading_policy_tuning_batch；
  - weekly governance review；
  - review case pack；
  - formal evidence summary；
  - UI / 读板。
- 不应被影响的消费者：
  - per-trader plans；
  - selector；
  - RL observation / reward / action_space；
  - Team Gate；
  - PositionSizing 正式主责；
  - 订单构建硬约束。

### 8.3 直接影响

- TradingPolicy 参数选择。
- `diagnostics.trading_policy` 字段与读法。
- paper-active 参数覆盖。
- tuning / batch 报告口径。
- governance review 展示。

### 8.4 间接影响

- 现金使用率。
- 目标总仓位。
- 当日买入/卖出节奏。
- 换手、费用、滑点。
- 回撤和风险暴露。
- paper feedback 与人工审核。

## 9. 流程复杂度自检

- 当前流程：
  - 已有 facts-only tuning；
  - 已有 batch；
  - 已有 paper-active；
  - 已有 chain evidence。
- 最重 / 最慢 / 最易返工处：
  - 多窗口调参耗时；
  - 参数接管边界容易混入正式生产；
  - paper/replay/backfill 证据容易被误读成正式证据。
- 新流程增加内容：
  - 参数白名单 / 黑名单；
  - advisor shadow 产物；
  - 参数建议门禁；
  - paper-active 接管边界。
- 真实收益：
  - 防止“全规则 ML 化”误伤安全护栏；
  - 让软参数能根据历史证据逐步更新；
  - 降低低仓位、空闲现金过多、阈值过死的风险。
- 更小方案：
  - 不新开主链；
  - 复用现有 tuning / batch / paper-active；
  - 第一阶段只做文档和 facts-only 报告。
- 删除 / 降级条件：
  - 如果 advisor 连续多窗口没有稳定增益，则停留 facts-only；
  - 如果 paper feedback 不足，则不进入 apply；
  - 如果发现消费者边界扩大，立即回退。

## 9.1 方案合理性自评

- 是否符合当前项目：
  - 符合，因为优先复用 tuning / batch / paper-active / chain evidence。
- 是否新人可开发：
  - 初版仍需按 Phase 1 细化任务，但技术路线已明确为“固定网格搜索 + 多窗口离线参数选择器”；Optuna 是 Phase 1b 条件增强，不是第一版必做。
- 是否过度设计：
  - Phase 0～Phase 1 不过度；
  - Phase 1b 只有在固定网格有效但不够细时才不过度；
  - Phase 2 只做 schema / shadow 不过度；
  - Phase 3 以后如果现在实施就过度；
  - Phase 5 只是长期方向，不应近期开发。
- 实施顺序是否合理：
  - 合理，先边界，后数据，再评估，再 shadow，再 paper，最后才可能 governed apply。
- 为什么不先训练：
  - 因为训练数据 manifest、paper feedback、状态桶样本还不足；
  - 先用固定网格做参数搜索，再用多窗口选择器做治理建议，能更快产生可验证收益；
  - 贝叶斯优化虽然可用，但第一版同时上会增加实现和解释成本；
  - 复杂模型会增加维护成本和过拟合风险。
- 为什么不先做 UI：
  - 现有 weekly / brief / review / 计划页已经能承载只读建议；
  - 新 UI 会增加维护成本并可能形成第二读板结论。
- 当前最大风险：
  - 把 Phase 5 当近期任务；
  - 把 advisor 当 apply 引擎；
  - 把自动评估误读成自动训练或自动上线。
  - 把低可信 MarketEnv 五轴当成可直接分桶的市场答案。
- 当前最小可执行闭环：
  - Phase 0 契约补齐；
  - Phase 1 扩展 facts-only tuning；
  - 输出多窗口稳定性摘要；
  - 不改正式行为。
- 中长期组合：
  - 保留固定网格作为 baseline；
  - 需要扩大搜索时加入 Optuna；
  - 只有上下文数据质量和分桶收益都过关时，才考虑 contextual bandit；
  - 后续可调整，但任何调整都必须保留 baseline、chain evidence 和回退。

## 10. 当前工作项进展

### 10.1 `123.txt` 评审采纳记录

| 评审意见 | 是否属实 | 采纳方式 | 说明 |
|---|---|---|---|
| MarketEnv 质量风险缺失 | 基本属实 | 采纳 | 已补 `5.1.2`，五轴降为 diagnostic-only；Phase 1 默认不分桶 |
| Phase 升级条件缺少量化标准 | 基本属实 | 采纳并收敛 | 已补 `8/12` 窗口、`20` 个 paper feedback 日、回撤 `3%`、换手 `10%` 等候选阈值；阈值不是赚钱承诺 |
| advisor 与 `_infer_risk_level()` 存在双重消费风险 | 属实 | 采纳 | 已补 `5.1.3`，短期 advisor 只能做风险档内微调候选 |
| 技术优先级编号易混淆 | 属实但低风险 | 采纳 | 已在 `4.1` 说明“技术优先级不等于实施阶段” |
| 五轴数字 `23.9% / 11.1% / 81.3%` | 方向属实，口径不完整 | 借鉴 | 当前多指数摘要约为 `26.1% / 6.6% / 85.9%`；原数字更像 `000300.SH` 局部口径 |

| 工作项 | 状态 | 说明 | 下一步 |
|---|---|---|---|
| 评估是否全规则 ML 化 | 已完成 | 结论是不建议 | 保留为边界 |
| 明确可学习参数白名单 | 初版完成 | 现金、换手、入场阈值、闲置现金软参数 | 后续写入契约 |
| 明确硬护栏黑名单 | 初版完成 | 现金底线、总仓位上限、止损最终裁决、订单硬约束 | 后续补测试保护 |
| 检查现有数据基础 | 初版完成 | 有 tuning、batch、paper-active、chain evidence | 需 Docker 内复核最新报告 |
| 设计参数顾问 v1 | 初版完成 | 建议名 `trading_policy_parameter_advisor_v1` | 待定义 schema |
| 训练输入评估 | 初版完成 | 软参数调参够用，全模型训练不足 | 等 Phase 1 证据 |
| 奖励/目标函数设计 | 初版完成 | 以净收益、回撤、换手、现金闲置和执行失败综合评分 | 先纳入 tuning，不训练复杂模型 |
| 周期性训练设计 | 初版完成 | 近期只做周期性评估，不做周期性自动训练 | 利旧 weekly 调度语义，长跑优先 scheduler_iofast |
| UI 展示设计 | 初版完成 | 先利旧 weekly/brief/review/计划页卡片 | 不新建 UI |
| 具体技术选型 | 初版完成 | Phase 1 采用固定网格 + 多窗口选择器，Optuna 作为 Phase 1b 条件增强 | 不上复杂模型 |
| 训练 manifest 解释 | 初版完成 | 无 manifest 不训练独立模型，但可自动评估 | 后续 Phase 1 产物稳定后再补 |
| 市场变化适应机制 | 已修订 | 周期评估 + 全局 baseline + 只读上下文对照 + 人工 no-write 触发 | 暂不周期自动训练，不用五轴直接分桶 |
| MarketEnv 可信度边界 | 已补齐 | 五轴仅 diagnostic-only，Phase 1 不参与参数选择 | 后续只看是否能证明上下文优于不分桶 |
| MarketEnv 低置信行为闸 | 已实施 | `confidence < 0.65` 或概率 Top1-Top2 差距 `< 0.10` 时，TradingPolicy / cap_factor / reentry / Team 权重 apply no-op；raw facts / daily facts 不受影响，仍可只读诊断和 shadow 对照 | 后续看 no-write 对照收益 |
| Team 权重 MarketEnv apply | 已降级 | `config/config.json::trading_plan_generation.market_env_weight_policy_mode` 从 `apply` 改为 `shadow` | 等环境桶、样本、多窗口收益证明后再考虑恢复 |
| 方案合理性自评 | 初版完成 | Phase 0～1 合理，Phase 3+ 暂缓 | 人工评审 |
| 扩展 facts-only tuning | 未开始 | 不改生产、不写 paper_active | 待单独任务推进 |
| shadow 读板接入 | 未开始 | 只展示建议 | 待 schema 稳定 |
| paper-active 接管 | 暂不推进 | 已有基础，但需按新边界重审 | 等 shadow 证据 |
| governed apply | 暂不推进 | 风险高 | 等多窗口和 paper 证据 |

## 11. 验证方式

### 11.1 文档验收

- 新人读本文档后，应能回答：
  - TradingPolicy 为什么不能全交给机器学习；
  - 哪些参数适合学习化；
  - 哪些硬护栏不能交给模型；
  - 当前已有数据和产物是什么；
  - 训练输入是否具备、哪里不足；
  - 奖励函数和训练参数为什么先不复杂化；
  - 周期性任务为什么先利旧、不抢资源；
  - 当前具体采用哪种机器学习/参数学习技术；
  - 为什么第一版不同时上三种技术；
  - manifest 为什么是训练前置条件；
  - 不自动训练时如何适应市场变化；
  - 为什么当前实施顺序是 Phase 0→Phase 1→Phase 2；
  - UI 为什么先利旧、不新建；
  - 后续按什么阶段推进；
  - 每个阶段如何判断能否继续；
  - 为什么 MarketEnv 五轴当前不能直接用于 TradingPolicy 参数分桶；
  - advisor 与 `_infer_risk_level()` 冲突时以谁为准。

### 11.2 后续 Docker 验证命令

- 单窗口调参报告：

```bash
docker compose exec -T app sh -lc "cd /app && python -m zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_policy_tuning_support"
```

- 多窗口调参请求：

```bash
docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/submit_trading_policy_tuning_batch_request.py --window-ends-file runtime_data/window_ends_position_sizing_last12.txt"
```

- 如 `scheduler_iofast` 未启动，先启动常驻 runner，再执行上面的命令：

```bash
docker compose up -d scheduler_iofast
```

- TradingPolicy 相关单测建议：

```bash
docker compose exec -T app sh -lc "cd /app && pytest tests/zservices/trading/test_trading_policy_service.py tests/unit/zservices/test_trading_policy_cash_deployment.py tests/tools/test_trading_policy_tuning_batch_service.py"
```

### 11.3 本轮未执行的验证

- 本轮只写文档，不改代码。
- 未跑 Docker。
- 未生成或覆盖 runtime_data。
- 未修改 README / PROJECT_CONTRACTS。

## 12. 停止条件

- 说不清参数建议谁生产、谁消费、失败如何回退时，停止。
- 数据窗口少、交易样本少、paper feedback 不足时，停止在 shadow。
- 只在单一窗口收益提升、多窗口不稳定时，停止。
- 回撤、换手、订单失败、单票集中度明显恶化时，停止。
- 发现模型建议绕过最低现金、总仓位、止损、订单硬约束时，停止。
- 发现 TradingPolicy 学到 selector / RL / Team Gate / PositionSizing 职责时，停止。
- 训练数据无法稳定自动更新，或缺少 manifest / hash / 窗口说明时，停止训练化。
- 发现上下文分桶弱于不分桶 baseline，或 MarketEnv 五轴仍未通过验证时，停止上下文参数选择。
- 周期任务会抢占 RL 周训、selector 周训、正式 scheduler request 时，停止自动化。
- UI 展示会形成第二读板结论时，停止新增 UI。

## 13. 下一步建议

- 推荐下一步：
  - 先做 Phase 0 的契约补齐，把白名单 / 黑名单、advisor 无独立 apply 权、近期只做 Phase 0～Phase 1 写入 README 或 docs/ 的项目契约入口。
- 备选下一步：
  - 直接推进 Phase 1，扩展 facts-only tuning 的候选参数，但不写 paper_active。
- 不建议下一步：
  - 不建议直接做模型训练；
  - 不建议直接改 `apply_trading_policy(...)` 正式行为；
  - 不建议直接让 paper-active 覆盖新增参数。
  - 不建议新建 UI；
  - 不建议新增周期训练任务。
