# 文件路径：fix-jiaqiang-1.md
# 文件名：fix-jiaqiang-1.md
# 文件职责：定义“保留完整交易主链，持续削弱 downstream 过度压制”的 downstream 实施子方案，作为 `fix-celue-1.md` 第三阶段的执行入口。

# fix-jiaqiang-1 downstream 实施子方案

## 结论小结（北京时间 2026-05-18 10:30）

- 本文档不再承担“当前总主线”职责。
- 当前推荐读法是：
  - `fix-celue-1.md` 负责总优先级与总入口；
  - 本文档只负责 downstream 正式实施子方案。
- 当前若准备真正开工，必须先回看：
  - `fix-celue-1` 的 `0.3 / 0.6 / 0.6.1`
  - 先确认项目是否真的已经进入第三阶段
- 当 `fix-celue-1` 进入“分 trader / 分状态处理 downstream”的阶段时，推荐主线是：
  - 保留完整交易主链；
  - 持续降低 downstream 对赚钱能力的过度压制；
  - 只做窄边界、可回滚、证据充分的小修正。
- 本方案只覆盖“上游已有交易能力，但 downstream 没有充分保留收益”的正式主线，不同时重做：
  - selector / LGBM
  - RL 主脑
  - Team Gate / trader 权重仲裁
- 与当前方案强相关、且已经进入正式主链的两层能力，统一纳入本方案：
  - `PositionSizing` 正式边界
  - `TradingPolicy` 账户级预算层
- 当前正式已生效、且证据最稳的增强项只有：
  - `v3.2 strong-only take-profit slowdown`
- 当前不应再作为近期正式主线推进的分支：
  - `normal-only held continuation`
  - 自动加仓 / 买入加速
  - TradingPolicy 市场事实 shadow 正式接线
  - 市场 4 档直接拆成 4 套正式参数

## 0. 优先级与冲突处理

- 本文档是 downstream 子方案执行入口，但不是当前总入口，也不是高于正式契约的 SSOT。
- 若本文档与以下内容冲突，优先级按顺序处理：
  1. `README.md`
  2. `docs/architecture/PROJECT_CONTRACTS.md`
  3. 当前正式代码实现
  4. 研究文档与历史归档
- 人话：
  - 当前总顺序先看 `fix-celue-1`；
  - 本文档只负责 downstream 那一段怎么安全落地；
  - 真正的正式口径仍以 README、项目契约和当前代码为准；
  - 如果后续发现本文档与正式口径不一致，应先修本文档，不要让文档脑裂继续扩散。

### 0.1 与 `fix-celue-1 / fix-jiaqiang-2` 的关系

1. `fix-celue-1`
   - 当前总入口
   - 决定先修上游、再修排序、再做 downstream、最后才看 holding / reward
2. `fix-jiaqiang-1`
   - 只负责第三阶段的 downstream 实施
3. `fix-jiaqiang-2`
   - 负责非 downstream lane
   - 不应与本文档同轮混改正式行为
4. 本文档任一阶段完成后
   - 必须回写 `fix-celue-1` 的当前状态与结论
   - 再由 `fix-celue-1` 决定是否继续 downstream，还是切回其它主线

### 0.2 开工前最小检查

新人或新 AI 若只打开本文，开工前最少先确认 3 件事：

1. `fix-celue-1 0.6.1` 是否仍把 downstream 标成 `未实施`
2. 当前主线是否已经完成上游送池 / 排序阶段的本轮目标
3. 本轮是否会和 `fix-jiaqiang-2` 的 selector / RL / Team Gate lane 混改

若以上任一项答案不清楚，先回到 `fix-celue-1`，不要直接从本文启动正式改动。

## 1. 目标

- 保留正式 `PositionSizing + TradingPolicy + generation_limits + seat/execute` 完整主链。
- 避免项目退回“只有 raw 信号、弱治理保护”的高波动模式。
- 在不破坏已有保护层的前提下，持续修正 downstream 对赚钱能力的错误压缩。
- 本文档只负责修“已有交易能力在 downstream 被压掉”的问题，不同时承担 selector、RL、Team Gate 的正式重做。
- 把后续工作收敛到：
  - `仓位管理`
  - `持仓续航`
  - `止盈节奏`

## 2. 已确认结论

### 2.1 关于 raw vs formal

- 本地真实历史数据与隔离研究链路已经反复说明：
  - `raw trader layer` 确实有更强赚钱冲动；
  - `formal downstream` 在部分弱市 / 不稳窗口里确实有保护价值；
  - 当前问题不是 formal 全错，而是 formal 在部分窗口压得太狠。

### 2.2 关于当前最稳正式增强

- 当前唯一已正式落地、且证据仍支持保留的增强项是：
  - `v3.2 strong-only take-profit slowdown`
- 它的业务语义必须继续收敛为：
  - 强确认续航时，少一点过早止盈 / 过早减仓
- 不允许外推成：
  - 自动加仓
  - 明显延长持仓
  - 市场 4 档参数分裂

### 2.3 关于 held continuation 候选

- `pullback_quality / distribution_risk_score / breadth` 的字段方向没有被推翻。
- 但 `normal-only held continuation` 已被反复验证为：
  - 不是“再调一调阈值就能接正式”的状态；
  - 两段厚窗里都没有出现稳定正向证据；
  - 当前只能保留研究身份，不得继续包装成近期主线。

## 3. 当前正式主线

截至 `2026-05-17`，当前正式主线应理解为：

1. `raw trader layer` 提供原始交易想法与赚钱冲动；
2. `formal downstream` 继续负责：
   - 仓位控制
   - 交易纪律
   - 现金约束
   - 风险与执行保护
3. 当前只允许在最窄边界上修正“过度压缩”，而不是重写主链。

当前唯一已正式接线的续航增强：

- `v3.2 strong-only take-profit slowdown`

## 4. 市场 4 档状态的使用原则

- 项目已有 `strong / normal / short_risk / extreme_risk` 四档正式上下文，而且已经进入当前正式主链：
  - `PositionSizing` 正式单票上限与风险 floor 已复用 4 档事实；
  - `TradingPolicy` 正式风险档推导也优先复用 4 档事实。
- 因此，本方案不是否定 4 档正式存在，而是限制“后续新增改动”不要继续扩成 4 套正式行为参数。
- 当前允许的使用方式：
  - 继续作为 `PositionSizing / TradingPolicy` 的正式上下文事实；
  - 作为读板上下文；
  - 作为历史分层分析参考；
  - 作为“哪里可能压缩过头、哪里更像保护层”的候选证据。
- 当前不允许的使用方式：
  - 直接拆成 4 套正式参数；
  - 直接决定 raw / formal 双主链切换；
  - 直接成为自动加仓、自动续航放权开关。

人话：

- 可以用 4 档帮助理解“现在大概是什么市场路况”；
- 也允许它继续作为当前正式主链里的基础路况事实；
- 但还不能把它进一步升级成“不同路况就自动换整套驾驶规则”。

## 5. 后续只允许推进的改动类型

- 窄边界、可回滚、低复杂度的小改动。
- 必须优先针对以下问题：
  - 过早止盈；
  - 过早减仓；
  - 明显不必要的压仓位。
- 必须满足：
  - 有本地真实历史数据或隔离研究链路支持；
  - 不新开第二套正式主链；
  - 不扩大正式代码面过快；
  - 有清晰停止条件。
- 优先复用当前已经存在的正式抓手，不优先新建机制：
  - `v3.2 strong-only take-profit slowdown`
  - `idle_cash_deployment`
  - `exposure_entry_score_curve_by_risk`
  - 现有 `target_cash_ratio / max_daily_turnover_buy / generation_limits`

### 5.1 方案边界

- 本方案只负责修“上游已有交易能力，但 downstream 没有充分保留收益”的问题。
- 本方案不同时承担：
  - selector / LGBM 正式主线重做；
  - RL `reward / observation / default training` 正式主线重做；
  - Team Gate / trader 权重正式接线重做。
- 上述内容统一收口到：
  - `fix-jiaqiang-2.md`

人话：

- `fix-jiaqiang-1` 只管“后处理不要把本来能赚的钱压掉太多”；
- 不负责同时把“选什么股、RL 怎么学、4 个 trader 怎么重新分权”也一起重做。

### 5.2 与当前方案强相关的 `PositionSizing` 正式边界

- 当前正式主线里的 `PositionSizing` 职责仍应保持：
  - 上游先给原始目标仓位；
  - `PositionSizing` 负责单票 cap 与风险 floor；
  - `TradingPolicy` 再负责账户级预算、换手、入场阈值与止盈止损纪律。
- 当前正式 `PositionSizing` 仍以：
  - `30% / 20% / 15%`
  - `strong / normal / short_risk / extreme_risk`
  的 split-only 边界运作。
- 当前允许继续推进的强相关工作只有：
  - 继续保持 4 档只作为正式上下文与诊断事实；
  - 继续用现有 compare 证据观察 `max_position_size` research 候选；
  - 在不扩张正式 cap 语义的前提下，继续让 `TradingPolicy` 预算层去修“压得过早”的问题。
- 当前不允许的做法：
  - 把 4 档继续扩成 4 套正式行为参数；
  - 因为 `strong` 就自动放大单票 cap；
  - 让 `Bayes/Kelly / posterior` 静默接管当前正式单票仓位主线。
- 当前排序判断：
  1. `position_sizing_mode` 不继续扩 4 档正式参数；
  2. `max_position_size=0.20` 仍只保留为 research compare 候选；
  3. 只有当现有 `TradingPolicy` 预算层三抓手都无法解释收益压制时，才值得把 `max_position_size` research 重新抬高优先级。

### 5.3 与当前方案强相关的 `TradingPolicy` 账户级预算层

- 账户级预算层，是当前最贴近“downstream 压缩过头”主损耗点的正式抓手。
- 它当前最值得推进的 3 个正式抓手，顺序固定为：
  1. `idle_cash_deployment`
  2. `exposure_entry_score_curve_by_risk`
  3. `target_cash_ratio / max_daily_turnover_buy`
- 这样排的原因：
  - `idle_cash_deployment` 最直接对应“明明有合格机会，但长期只买一点点”；
  - `exposure_entry_score_curve_by_risk` 最直接对应“仓位中高段收得过早”；
  - `target_cash_ratio / max_daily_turnover_buy` 更像底层预算旋钮，应放在前两项之后做收口。
- 本地 runtime 证据当前支持这个排序：
  - `trading_policy_tuning_batch_last` 显示“逐窗口 composite-best 相对 baseline”常能拿到正的 `delta_total_return`；
  - 但这些正向结果并没有自动收敛成“一组可长期复用的固定新参数”；
  - 因此合理结论是：预算层值得继续做，但必须按单变量 compare 推进，不能把 batch 里的逐窗最优值直接抄进正式配置。

人话：

- 现在最可能压收益的，不是仓位模式名字，而是账户层太谨慎；
- 但也不能因为看到一批窗口里“某组参数看着更赚钱”，就直接整包换正式参数。

## 6. 统一验收口径与停止条件

### 6.1 单变量实施纪律

- 每轮正式行为改动只允许动一个抓手。
- 不允许同一轮同时修改：
  - `v3.2 strong-only take-profit slowdown`
  - `idle_cash_deployment`
  - `exposure_entry_score_curve_by_risk`
  - `target_cash_ratio / max_daily_turnover_buy`
  - `max_position_size`
- 如果确实想验证联动，只允许先做只读 compare，不允许一步正式接线。

### 6.2 每轮 compare / rollback 要求

- 每次正式行为改动，必须至少补齐以下 4 件事：
  1. 改前基线：明确当前正式参数、窗口与 diagnostics 摘要；
  2. 改后对照：同窗口、同口径 compare；
  3. 正式评估：回到正式 `offline_eval` 口径看收益、回撤、换手；
  4. 回退方式：明确回退到哪组参数 / 哪个旧契约快照。
- 没有改前基线，不允许正式改；
- 没有改后同口径 compare，不允许正式改；
- 没有明确回退方式，不允许正式改。

### 6.3 统一验收与停止条件

- 后续所有改动，统一只认当前正式评估主链，不新开第二套赚钱 KPI：
  - `runtime_data/trading_plan_offline_eval_last.json`（+ history）
  - `runtime_data/promotion_evidence_last.json`（+ history，作为 advisory / 发布语义参考，不单独代替收益判断）
- 主指标：
  - `total_return`
- 保护指标：
  - `max_drawdown`
  - `volatility`
  - `trade_count`
  - `win_rate`
  - `profit_factor`
  - `execution_diagnostics.cost.turnover`
- 月度平均收益率的统一读法：
  - 优先复用正式 `offline_eval history` 的 `20` 交易日滚动窗口 `total_return`；
  - 以其均值 / 中位数作为“月度等价收益”辅助判断；
  - 不单独新建另一套月收益报表或新 schema。
- 最低验收要求：
  - 不能只拿单一强窗口收益改善当正式证据；
  - 必须同时回答“收益、回撤、换手”三件事；
  - 若 `20d/60d` 正式窗口读法不改善，或收益改善只来自极少数窗口，则不晋级。
- 停止条件：
  - 回撤明显恶化但收益没有同步改善；
  - 换手 / 成本明显抬升但收益没有覆盖；
  - 只是在研究层看起来好，但落到正式 `offline_eval` 不成立；
  - 为了提升收益，不得偷偷引入第二套正式主链或环境切换主链。

## 7. 当前明确不做的事

- 不退回 `raw-only` 正式主线。
- 不继续把 `normal-only held continuation` 包装成下一版主目标。
- 不推进自动加仓 / 买入加速正式接线。
- 不推进 TradingPolicy 市场事实 shadow 正式接线。
- 不按市场 4 档直接拆正式参数。
- 不为了“版本延续”硬造 `v3.3`。

## 8. 后续工作优先级

### 8.1 第一优先级

- 继续复核并稳住当前正式 `v3.2 strong-only take-profit slowdown`
- 持续观察：
  - 触发频率；
  - 触发后的收益分布；
  - 触发后的回撤表现；
  - 是否存在明显误伤场景。

### 8.2 第二优先级

- 在不新增第二套行为链的前提下，按固定顺序复用当前正式代码里已有的账户级预算抓手：
  1. `idle_cash_deployment` 是否在强 / 正常窗口仍过保守；
  2. `exposure_entry_score_curve_by_risk` 是否在高仓位阶段收得过早；
  3. `target_cash_ratio / max_daily_turnover_buy` 是否把合理部署压掉。

### 8.3 第三优先级

- 用既有 `raw vs formal` 隔离研究资产继续找：
  - 哪些 downstream 压缩点在强/正常窗口里更像负贡献；
  - 哪些约束在弱窗口里确实是保护。

### 8.4 第四优先级

- 仅在第二优先级积累更多稳定证据后，才考虑：
  - 是否把 `max_position_size` research compare 重新抬高优先级；
  - 是否把“市场 4 档 / 上下文分层”升级成更正式的参数适配候选。

## 9. 参考历史结论

### 9.1 来自 `fix-learn-1`

- `structure_pullback_quality / structure_distribution_risk_score` 已进入当前正式 LGBM v11.1 主线。
- 它们当前最适合继续服务：
  - 结构判断；
  - 续航质量判断；
  - 止盈节奏读板；
  - 只读历史分析。
- 除当前已经批准的 `v3.2 strong-only take-profit slowdown` 这条窄边界正式用法外，它们不应无边界进入：
  - 订单
  - 仓位
  - Team Gate
  - 其他新的 TradingPolicy / PositionSizing 正式裁决

### 9.2 来自 `fix-yinzi-1`

- `energy_profile_v1` 的有效成果已进入当前正式 LGBM v11.1 trader-specific 主线：
  - `trend / opportunistic / explorer` 启用；
  - `stable` 排除。
- 这些字段当前更适合继续服务：
  - 选股层；
  - trader-specific 解释与收益归因；
  - 不适合直接进入当前仓位管理主线正式裁决。

## 10. 配套测试与落点

- 当前方案依赖的正式行为与读板，已经有现成测试落点，不需要新开第二套测试体系：
  - `tests/zservices/trading/test_trading_policy_service.py`
    - 负责保护 `v3.2 strong-only take-profit slowdown`
    - 负责保护 `continuation_shadow_v1`
    - 负责保护 `market_fact_shadow` 继续保持只读
  - `tests/unit/zui/test_trading_plan_page_evidence_renderers.py`
    - 负责保护 `TradingPlan diagnostics` 对 `v3.2` 和相关证据的展示口径
- 后续若按本文档推进：
  - 优先复用并修订上述既有测试；
  - 不建议为了本方案再新开平行测试主链，除非未来真的新增独立正式模块。

## 11. 文档边界

- 本文档是后续主线执行入口，不是长篇研究档案。
- 本文档只覆盖 downstream 主线。
- 与盈利强相关、但不应混入本方案的一组能力线，统一另见：
  - `fix-jiaqiang-2.md`
- 详细历史过程与旧方案全文，统一看：
  - `docs/archive/fix-learn-1-archive.md`
  - `docs/archive/fix-yinzi-1-archive.md`
  - `docs/research/position_management_mainline_status_2026_05_16.md`
  - `docs/research/raw_vs_formal_research_account_2024_2026.md`

## 12. 下一步建议

- 后续若继续推进，默认按本文档执行。
- 若未来再开新分支，必须先回答：
  - 它是在降低 downstream 过度压制，还是又在新增复杂度；
  - 它是否真的比当前 `v3.2` 主线更接近可验证闭环；
  - 它是否会重新引入第二套正式主链或市场环境误判风险。

## 12A. 稳定实施卡 v1

说明：

- 本节不是新方案，而是把第一步正式实施边界写死，让后续 AI 看到文档后能稳定执行。
- 当前只允许锁定第一张实施卡：
  - `idle_cash_deployment`
- 在这张实施卡完成并复核前，不允许同轮继续改：
  - `exposure_entry_score_curve_by_risk`
  - `target_cash_ratio / max_daily_turnover_buy`
  - `max_position_size`
  - `v3.2 strong-only take-profit slowdown`

### 12A.1 实施目标

- 第一轮正式实施只允许回答一个问题：
  - 当前 `idle_cash_deployment` 是否仍过保守，导致“明明有合格买入信号，但账户长期只买一点点”。
- 本轮不回答：
  - 高仓位曲线是否过早收紧；
  - 基础 `target_cash_ratio / max_daily_turnover_buy` 是否过严；
  - 单票 cap 是否应放宽。

### 12A.2 允许修改的文件

- 正式代码：
  - `zservices/trading/trading_policy_service.py`
- 正式默认配置：
  - `config/system/trading_policy_config.json`
- 必须同步的测试：
  - `tests/unit/zservices/test_trading_policy_cash_deployment.py`
- 视需要补充的联动测试：
  - `tests/zservices/trading/test_trading_policy_service.py`

### 12A.3 禁止修改的范围

- 本轮禁止改以下内容：
  - `PositionSizing` 正式逻辑与 cap 语义
  - `market_regime_position_overlay_*`
  - `exposure_entry_score_curve_by_risk` 的 band 设计
  - `risk_level_defaults` 里的基础 `target_cash_ratio / max_daily_turnover_buy`
  - `reserve_release_extra_gross_exposure_by_risk`
  - `v3.2 strong-only take-profit slowdown`
  - selector / RL / Team Gate / posterior / calibration 任意正式逻辑
- 人话：
  - 这一轮只允许修“空闲现金部署太保守”；
  - 不允许顺手把高仓位曲线、基础现金目标、单票仓位、续航节奏一起改掉。

### 12A.4 第一轮可调参数边界

- 第一轮只允许审计并小步调整以下参数：
  - `idle_cash_deployment.enabled`
  - `idle_cash_deployment.min_cash_ratio_above_target`
  - `idle_cash_deployment.deployment_fraction`
  - `idle_cash_deployment.max_daily_turnover_buy_cap`
  - `idle_cash_deployment.max_daily_turnover_buy_cap_by_risk`
- 第一轮不允许调整：
  - `min_cash_buffer_ratio`
  - `max_gross_exposure_by_risk`
  - `reserve_release_*`
  - `exposure_entry_score_curve_by_risk`

### 12A.5 预期观察口径

- 正向目标：
  - 强 / 正常窗口里，账户在有合格买入信号时，`buy_cap_effective` 与 `effective_max_daily_turnover_buy` 适度抬高；
  - `avg_cash_ratio` 下降，`avg_invested_ratio` 上升；
  - 正式 `offline_eval` 的 `total_return` 改善。
- 安全底线：
  - 不能破坏 `min_cash_buffer_ratio` 与 `max_gross_exposure_by_risk` 的安全边界；
  - 不能因为调大 deployment 就自然推到接近满仓；
  - 不能只换来更高换手和成本，而没有收益覆盖。

### 12A.6 验收产物与验证口径

- 必看配置 / 代码证据：
  - `config/system/trading_policy_config.json`
  - `zservices/trading/trading_policy_service.py`
- 必看测试：
  - `tests/unit/zservices/test_trading_policy_cash_deployment.py`
  - 必要时 `tests/zservices/trading/test_trading_policy_service.py`
- 必看 runtime / 只读证据：
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/trading_policy_tuning_last.json`
  - `runtime_data/trading_policy_tuning_batch_last.json`
  - `runtime_data/trading_policy_chain_last.json`
  - `runtime_data/promotion_evidence_last.json`

### 12A.7 Docker 验证命令口径

- 最小必跑：
  - `docker compose exec -T app sh -lc "cd /app && pytest tests/unit/zservices/test_trading_policy_cash_deployment.py -q"`
- 若正式行为或 diagnostics 摘要发生变化，再补：
  - `docker compose exec -T app sh -lc "cd /app && pytest tests/zservices/trading/test_trading_policy_service.py -q"`
- 若需要复核 tuning / chain 产物契约，再补：
  - `docker compose exec -T app sh -lc "cd /app && pytest tests/zservices/trading/test_trading_policy_tuning_report.py tests/zservices/trading/test_trading_policy_chain_evidence_service.py -q"`

### 12A.8 通过 / 失败判断

- 通过：
  - 单测通过；
  - 正式 `offline_eval` 口径下，收益改善或至少不劣且现金利用率更合理；
  - 换手 / 成本没有明显失控；
  - `promotion_evidence` 没有新增底层安全阻断。
- 失败：
  - 单测不过；
  - `offline_eval` 收益不改善，且只换来更高换手 / 更差回撤；
  - 触碰了本实施卡禁止改动的文件或语义边界；
  - 无法说明是 `idle_cash_deployment` 单变量带来的变化。

### 12A.8A `2026-05-21` 当前复核结论

- 已完成：
  - `idle_cash_deployment` 第一轮窄边界参数落地；
  - Docker 单测：
    - `tests/unit/zservices/test_trading_policy_cash_deployment.py`
    - `tests/zservices/trading/test_trading_policy_service.py`
  - `production_aligned_replay` 研究入口补齐：
    - 支持 `--trading-policy-override-path`
    - 支持 `--account-snapshot-root`
  - 两个 replay / account root 相关根因修复：
    - `AccountSnapshotService` 不再把“`as_of_date` 之前没有任何有效事件”的日期写成 `status=ok` 的空壳账户快照；
    - `production_aligned_replay` request fingerprint 已纳入 `account_snapshot_root`，避免不同账本输入串用同一 `effective_plan_root`。
  - 一次正式语义研究复核：
    - `tools/run_production_aligned_replay.py`
    - `--replay-mode rebuild_all_with_current_incumbents`
    - `--window-sampling latest_only`
    - `--runtime-channel research_policy_idle_cash_20260521`
- 当前已由数据支持的最新结果：
  - 第一轮使用正式 `runtime_data/accounting` 作为输入时，只覆盖 `17/60` 天，不能作为最终判断；
  - 随后已补齐隔离 research account 历史，并在修复 fingerprint 串台问题后，重新完成 `60/60` 覆盖的长窗 compare：
    - baseline：
      - `runtime_data/production_aligned_replay_last__research_policy_idle_cash_baseline_accountroot_fpfix_20260521.json`
      - `runtime_data/trading_plan_offline_eval_history/2026-05-14_0950b9782f31_trading_plan_offline_eval.json`
    - current：
      - `runtime_data/production_aligned_replay_last__research_policy_idle_cash_current_accountroot_fpfix_20260521.json`
      - `runtime_data/trading_plan_offline_eval_history/2026-05-14_4ce5264925fa_trading_plan_offline_eval.json`
  - 这轮 `60/60` compare 的稳定结论是：
    - 只有 `default / team plan` 发生变化，`stable / trend / opportunistic / explorer` 各 horizon 没变化；
    - 当前参数确实更激进：
      - `5d avg_cash_ratio`：`33.50% -> 29.59%`
      - `20d avg_cash_ratio`：`9.58% -> 8.00%`
      - `60d avg_cash_ratio`：`11.33% -> 8.36%`
      - `avg_invested_ratio` 同步上升；
    - 但收益并未更好：
      - `5d total_return`：`-1.82% -> -1.75%`
      - `20d total_return`：`2.78% -> 2.34%`
      - `20d max_drawdown`：`-4.08% -> -4.92%`
      - `20d sharpe`：`1.28 -> 1.01`
      - `60d total_return`：`17.68% -> 12.87%`
      - `60d max_drawdown`：`-19.59% -> -15.60%`
      - `60d sharpe`：`1.79 -> 1.38`
- 因此当前最新可信读法已经从“方向有利但证据不足”更新为：
  - **证据已补齐到 `60/60`，但当前参数未通过第一张实施卡**
  - **它证明了“更少闲置现金”，没有证明“更高收益”**
  - **`20d / 60d` 主读法下，current 不优于 baseline**
  - **不得据此直接打开第二张实施卡**
  - **也不应把这轮结果写成“`idle_cash_deployment` 已正式验证完成”**
- 当前最合理读法：
  - `12A` 继续维持 `进行中`，但结论方向已明确偏向“不通过 / 不建议 promote 当前参数”；
  - 第三阶段仍停留在第一张正式实施卡；
  - 下一步不再是补同类证据，而是先在本卡内完成：
    - 结论回写；
    - 正式参数已回退到 `baseline_pre_12a`；
    - 正式账户 pre-reset 空壳 snapshot / seat ledger 污染已清理；
    - 如需继续，只能收缩成新的更窄 candidate 再重跑。

### 12A.8B `2026-05-22` 收口结论

- 本卡新增完成事项：
  - 正式 `TradingPolicy` 已回退到 `baseline_pre_12a`；
  - 正式账户 pre-reset 空壳 `account_snapshot_history / seat_ledger_history` 污染已完成清理；
  - 同一张卡内允许的更窄候选 `candidate-b` 已完成隔离 research account 的 `60/60` 长窗 compare。
- `candidate-b` 固定参数：
  - `min_cash_ratio_above_target: 0.15 -> 0.14`
  - `deployment_fraction: 0.50 -> 0.52`
  - `max_daily_turnover_buy_cap` 与 `max_daily_turnover_buy_cap_by_risk` 保持 baseline，不再上抬。
- `candidate-b` 本轮正式证据入口：
  - replay last:
    - `runtime_data/production_aligned_replay_last__research_policy_idle_cash_baseline_bcmp_20260522.json`
    - `runtime_data/production_aligned_replay_last__research_policy_idle_cash_candidate_b_20260522.json`
  - offline eval history:
    - `runtime_data/trading_plan_offline_eval_history/2026-05-14_be14492a9684_trading_plan_offline_eval.json`
    - `runtime_data/trading_plan_offline_eval_history/2026-05-14_97a4dd91bbc6_trading_plan_offline_eval.json`
- 当前已由数据支持的最终结论：
  - `candidate-b` 与 baseline 的 `offline_eval` 结果逐 trader / 逐 horizon 全量一致；
  - 核对 `runtime_data/production_aligned_replay_generated_plans/fc4c9a09283d8eec` 与 `runtime_data/production_aligned_replay_generated_plans/3cd45296f75fe39b` 后，真实行为层也一致：
    - `orders`
    - `selected_symbols`
    - `action_summary`
    - `diagnostics.executable_orders.summary`
    - `target_positions`
    - 均未发生变化；
  - 两套产物之间的差异只剩：
    - policy version / override path；
    - `generated_at`；
    - 部分 artifacts / history 路径等元信息；
  - 人话：`candidate-b` 这次不是“更好”也不是“更差”，而是“参数放松了，但最终计划没有真正动起来”。
- 因此 `12A idle_cash_deployment` 的最终判断收口为：
  - `current` 版本过激，已被 `60/60` 证据否定；
  - `candidate-b` 版本过窄，未带来任何实际行为变化；
  - 第一张实施卡已完成，但结论是：
    - **不 promote `current`**
    - **不继续在 `12A` 内反复调小数点**
    - **`idle_cash_deployment` 暂不再作为第三阶段近期主抓手**
- 从项目推进角度的唯一推荐读法：
  - `12A` 已经回答了“是否过保守、是否值得继续放松”这个问题；
  - 这张卡现在的价值已经释放完；
  - 若第三阶段继续推进，应转入第二张实施卡，而不是继续重跑 `12A`。

### 12A.9 回退方式

- 若本轮失败，只允许回退：
  - `config/system/trading_policy_config.json` 中 `idle_cash_deployment` 本轮变更项；
  - `zservices/trading/trading_policy_service.py` 中与 `idle_cash_deployment` 本轮直接相关的改动；
  - 同步回退本轮新增 / 调整的测试断言。
- 不允许借失败顺手改：
  - `PositionSizing`
  - `exposure_entry_score_curve_by_risk`
  - `target_cash_ratio / max_daily_turnover_buy`
  - `v3.2`

### 12A.10 完成后的唯一允许下一步

- 只有在 `idle_cash_deployment` 这张实施卡完成并复核后，才允许打开第二张实施卡：
  - `exposure_entry_score_curve_by_risk`
- 在此之前，任何 AI 都不得跳过第一张卡去直接改第二张或第三张卡。

### 12B. `exposure_entry_score_curve_by_risk` 第一轮保守候选复核（`2026-05-22`）

- 本轮先做了只读归因，再做了单变量保守候选 compare。
- 只读归因结论：
  - 当前正式 `TradingPolicy` 中，这条曲线的真实拦截并不是全局现象；
  - 在 `temp/research_formal_plans_2024_2026` 的 `564` 个有效 formal default plan 中，只看到 `57` 个交易日存在实质拦截；
  - 实质拦截全部发生在 `default`，`stable / trend / opportunistic / explorer` 没有观测到实质拦截；
  - 当前最值得先试的窄边界是：
    - `medium risk`
    - `0.6 -> 0.8`
    - `min_score = 0.90`
  - 人话：这张卡不是“系统到处都被卡住”，而是 default 在中段建仓时有一小段门槛可能偏硬。
- 第一轮保守候选：
  - override 文件：
    - `runtime_data/tmp/trading_policy_overrides/exposure_curve_candidate_a_20260522.json`
  - 只改一处：
    - `idle_cash_deployment.exposure_entry_score_curve_by_risk.medium[2].min_score`
    - `0.90 -> 0.88`
  - 其它全部保持 `baseline_pre_12a` 不变。
- 长窗 compare 口径：
  - 容器：
    - `scheduler_iofast`
  - 时间窗：
    - `2026-02-06 -> 2026-05-14`
  - 账户输入：
    - `runtime_data/max_position_size_compare_research_accounts/cash_100000_research_2024_to_2026_mainline`
  - baseline：
    - `runtime_data/production_aligned_replay_last__research_policy_exposure_curve_baseline_a_20260522.json`
    - `runtime_data/trading_plan_offline_eval_history/2026-05-14_ded3f5270d36_trading_plan_offline_eval.json`
  - candidate：
    - `runtime_data/production_aligned_replay_last__research_policy_exposure_curve_candidate_a_20260522.json`
    - `runtime_data/trading_plan_offline_eval_history/2026-05-14_d614a4c292bc_trading_plan_offline_eval.json`
- 当前已由数据支持的结论：
  - 这轮 candidate 确实改到了 policy 中间层：
    - `2026-03-05` 这类样本里，`exposure_entry_score_curve` 的 `blocked_buy_delta` 从 `0.2` 变成 `0.0`；
    - `applied_buy_delta` 从 `0.6` 变成 `0.8`。
  - 但它没有穿透到最终正式 compare 结果：
    - `offline_eval` 逐 trader / 逐 horizon 全量一致；
    - `orders`
    - `selected_symbols`
    - `action_summary`
    - `diagnostics.executable_orders.summary`
    - `target_positions`
    - 在 `60/60` compare 中都没有变化。
  - 人话：
    - 这轮不是“更好”也不是“更差”；
    - 而是“曲线在中间层放松了，但最终交易行为和收益没有动”。
- 当前收口判断：
  - 第二张实施卡已经完成第一轮最保守候选验证；
  - 结论是：
    - **candidate-a 不成立**
    - **它不足以支撑正式 promote**
    - **也不值得立刻继续围绕同一阈值做小数点微调**
- 当前最合理读法：
  - `exposure_entry_score_curve_by_risk` 作为方向并未被推翻；
  - 但它在当前正式链路里的真实影响面比预期更窄；
  - 若后续继续深挖，应重新回到只读归因，优先判断：
    - 是否要转 `low 0.8 -> 0.9` 的候选；
    - 还是进入第三抓手 `target_cash_ratio / max_daily_turnover_buy`。

## 13. 基于当前本地数据与 runtime 产物的方案审计

### 13.1 本轮审计依据

- 本地原始股票日线数据可用：
  - `trad_data/unified/raw/stock/stock_daily/symbol/*.csv`
- 当前正式与研究产物可用：
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/promotion_evidence_last.json`
  - `runtime_data/position_sizing_mode_offline_compare_last.json`
  - `runtime_data/max_position_size_offline_compare_last.json`
  - `runtime_data/trade_gate_offline_compare_last.json`
  - `runtime_data/trading_policy_tuning_last.json`
  - `runtime_data/trading_policy_tuning_batch_last.json`
  - `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json`
  - `runtime_data/market_breadth_daily_last.json`
  - `runtime_data/stock_behavior_last.json`
- 当前结论同时参考：
  - `docs/research/position_management_mainline_status_2026_05_16.md`
  - `docs/research/raw_vs_formal_research_account_2024_2026.md`

### 13.2 审计结论

- 方向层面：
  - 本方案主方向仍成立，未发现需要推翻的证据。
- 当前正式/只读证据进一步说明：
  - `position_sizing_mode_offline_compare_last` 显示四档 candidate 与现行正式口径在该窗口差异为 `0`，说明“继续拆 4 套正式参数”当前缺乏收益必要性；
  - `max_position_size_offline_compare_last` 显示单票 `0.20` 在该研究窗口优于 `0.10` 基线，但这属于 research compare 结果，不足以直接替换当前正式主线；
  - `trading_policy_tuning_last` 已能给出单窗口 `best candidate`，说明预算层不是“完全没有优化空间”；
  - `trading_policy_tuning_batch_last` 又说明“逐窗口 composite-best 常有正收益增量”，但并未收敛出一组跨窗口稳定的新正式参数，因此它更支持“预算层值得继续做”，不支持“直接整包替换正式参数”；
  - `promotion_evidence_last` 当前仍是 `profitability_gate.status=fail` 且 `advisory_level=critical`，说明正式系统赚钱健康度仍偏弱，更需要优先修“过度压制”主损耗点，而不是扩新行为。
- 数据层面：
  - 原始行情、structure fullscope、market breadth、stock behavior 都具备继续做只读分析的基础；
  - 但当前部分 latest 产物在摘要字段上并不总是完整，因此后续工作项优先级仍应以“现有正式链可读、可评估、可回放”为先。

### 13.3 本轮新增改进判断

- 可以补进方案的高价值改进项：
  1. 把 `v3.2` 的正式复核从“方向正确”升级成“固定周期可读复核”；
  2. 把 `idle_cash_deployment -> exposure_entry_score_curve_by_risk -> target_cash_ratio / max_daily_turnover_buy` 的固定顺序明确写入；
  3. 把 `max_position_size=0.20` 这类 research compare 结果降级表述为“候选证据”，避免误读成下一步要直接放大仓位；
  4. 把“正式月度等价收益”的统一读法固定为 `offline_eval history` 的 `20d total_return` 统计，不另起新报表；
  5. 把“单变量正式改动 + compare / rollback 纪律”写成显式约束，避免下一轮又把多个抓手一起改，导致 attribution 失真。

## 14. 工作项状态总表

说明：

- 状态只允许使用：
  - `未实施`
  - `进行中`
  - `完成`
  - `冻结`
- `冻结` 表示当前已有明确方向性否定或不再作为近期主线推进，但保留历史参考价值。

| 工作项 | 状态 | 当前判断 | 备注 / 证据来源 |
|---|---|---|---|
| 保持正式 `PositionSizing + TradingPolicy` 主链稳定 | 进行中 | 当前主线已收口，但仍需继续按正式评估验证 | `position_management_mainline_status_2026_05_16` |
| `PositionSizing 30/20/15 + split-only 4-state` 正式边界收口 | 完成 | 当前正式边界已明确，不继续扩成 4 套正式行为参数 | README / `PROJECT_CONTRACTS` |
| `TradingPolicy` 账户级预算层三抓手顺序收口 | 完成 | 当前固定按 `idle_cash_deployment -> exposure_entry_score_curve_by_risk -> target_cash_ratio / max_daily_turnover_buy` 推进 | 本文档第 5 节 |
| 单变量正式 compare / rollback 纪律 | 完成 | 已写入方案，后续正式改动必须遵守 | 本文档第 6 节 |
| `v3.2 strong-only take-profit slowdown` 正式保留 | 完成 | 已正式接线，当前方向仍支持保留 | README / `PROJECT_CONTRACTS` / `test_trading_policy_service.py` |
| `v3.2` 正式复核读板与摘要 | 进行中 | 已补最小 diagnostics 摘要，但还需继续积累运行证据 | `TradingPlan diagnostics` 展示已补 |
| `normal-only held continuation` 正式接线 | 冻结 | 当前证据不足，不再作为近期正式主线 | `raw_vs_formal_research_account_2024_2026` |
| `v3.1` 买入加速 / 自动加仓 | 冻结 | 已被历史研究否定，不继续推进正式接线 | `position_management_mainline_status_2026_05_16` |
| TradingPolicy 市场事实 shadow 正式接线 | 冻结 | v1/v2/v3 当前都不具备正式接线条件 | README / `PROJECT_CONTRACTS` / 相关测试 |
| 市场 4 档直接拆 4 套正式参数 | 冻结 | 当前无必要性证据，且 compare 窗口差异为 0 | `position_sizing_mode_offline_compare_last.json` |
| `idle_cash_deployment` 是否过保守 | 完成 | 已完成本地分层归因、参数落地、Docker 单测、隔离 `account_snapshot_root` 支持、account snapshot / replay fingerprint 两处根因修复、正式参数回退、正式账本 pre-reset 污染治理，以及基于隔离 research account 的两轮 `60/60` compare。最终收口结论是：`current` 参数虽然降低闲置现金、提高仓位，但 `20d/60d` 收益与 sharpe 不优于 baseline；进一步收窄的 `candidate-b` 又没有带来任何实际行为变化。因此第一张实施卡已完成，但不 promote 当前参数，也不再继续在 `12A` 内反复微调 | 本文 `12A.8A / 12A.8B` + `runtime_data/production_aligned_replay_last__research_policy_idle_cash_baseline_accountroot_fpfix_20260521.json` / `runtime_data/production_aligned_replay_last__research_policy_idle_cash_current_accountroot_fpfix_20260521.json` / `runtime_data/production_aligned_replay_last__research_policy_idle_cash_baseline_bcmp_20260522.json` / `runtime_data/production_aligned_replay_last__research_policy_idle_cash_candidate_b_20260522.json` + `runtime_data/trading_plan_offline_eval_history/2026-05-14_0950b9782f31_trading_plan_offline_eval.json` / `2026-05-14_4ce5264925fa_trading_plan_offline_eval.json` / `2026-05-14_be14492a9684_trading_plan_offline_eval.json` / `2026-05-14_97a4dd91bbc6_trading_plan_offline_eval.json` |
| `exposure_entry_score_curve_by_risk` 是否收得过早 | 进行中 | 已完成只读归因与第一轮保守候选 `candidate-a` 的 `60/60` 长窗 compare。当前可信结论是：`medium 0.6->0.8` 的 `0.90 -> 0.88` 确实改到了 policy 中间层，但没有穿透到最终订单、目标仓位或 `offline_eval` 结果，因此第一轮候选不成立。后续若继续，必须重新做只读归因后再决定是否切到 `low 0.8->0.9` 或转第三抓手 | 本文 `12B` + `runtime_data/production_aligned_replay_last__research_policy_exposure_curve_baseline_a_20260522.json` / `runtime_data/production_aligned_replay_last__research_policy_exposure_curve_candidate_a_20260522.json` + `runtime_data/trading_plan_offline_eval_history/2026-05-14_ded3f5270d36_trading_plan_offline_eval.json` / `2026-05-14_d614a4c292bc_trading_plan_offline_eval.json` |
| `target_cash_ratio / max_daily_turnover_buy` 是否压掉合理部署 | 未实施 | 应优先走现有 tuning / offline compare / diagnostics 复核 | `trading_policy_tuning_last` / batch |
| `max_position_size` research compare 结果归因与是否值得重开 | 未实施 | 当前 `0.20` 窗口结果较优，但仍属 research-only | `max_position_size_offline_compare_last.json` |
| 用 `offline_eval history` 固定月度等价收益读法 | 进行中 | 方案已定义口径，但还未沉淀成固定复核工作流 | 本文档第 6 节 |
| `raw vs formal` 按强/正常/弱环境继续分层审计 downstream 压缩点 | 进行中 | 已有跨年研究基础，但后续仍可继续补强 | `raw_vs_formal_research_account_2024_2026` |
| 结构字段继续服务 LGBM v11.1 与只读续航分析 | 完成 | 当前边界清晰，已有正式/只读消费者 | README / `PROJECT_CONTRACTS` |
| energy profile 字段继续服务 trader-specific LGBM | 完成 | 当前边界清晰，已有正式消费者 | README / `PROJECT_CONTRACTS` |

## 15. 当前测试与后续修订建议

### 15.1 当前已存在的关键测试落点

- `tests/zservices/trading/test_trading_policy_service.py`
  - 已覆盖：
    - `v3.2 strong-only take-profit slowdown`
    - `continuation_shadow_v1`
    - `market_fact_shadow` 保持只读
- `tests/unit/zui/test_trading_plan_page_evidence_renderers.py`
  - 已覆盖：
    - `TradingPlan diagnostics` 中 `v3.2` 续航摘要展示
- `tests/unit/zservices/test_max_position_size_offline_compare_service.py`
  - 已覆盖：
    - `max_position_size_offline_compare` 的 research-only 边界与输入约束
- `tests/unit/zservices/test_position_sizing_mode_offline_compare_service.py`
  - 已覆盖：
    - `position_sizing_mode_offline_compare` 的 fair replay 与 formal root 防误用
- `tests/unit/zservices/test_trade_gate_offline_compare_service.py`
  - 已覆盖：
    - `trade_gate_offline_compare` 的基础只读 compare 口径
- `tests/unit/zservices/test_trading_policy_cash_deployment.py`
  - 已覆盖：
    - `idle_cash_deployment`
    - `exposure_entry_score_curve_by_risk`

### 15.2 当前是否需要修订测试

- 仅就本轮方案修订本身：
  - 不需要立即修改测试；
  - 因为本轮只调整了方案文档，未改代码。
- 若后续按本方案推进下面两类工作：
  - `idle_cash_deployment` 收紧 / 放松
  - `exposure_entry_score_curve_by_risk` 阶梯调整
  - `target_cash_ratio / max_daily_turnover_buy` 预算调整
  则必须优先扩充：
  - `tests/unit/zservices/test_trading_policy_cash_deployment.py`
  - 必要时补 `tests/zservices/trading/test_trading_policy_service.py`
- 若未来真的重开：
  - `max_position_size` 正式 compare
  则必须优先复用：
  - `tests/unit/zservices/test_max_position_size_offline_compare_service.py`

### 15.3 不建议的测试方向

- 不建议为 `fix-jiaqiang-1` 单独新建一套平行测试主链。
- 不建议为了方案文档再发明新的 compare service 或新 runtime schema。
- 后续应继续复用现有：
  - formal behavior 测试
  - diagnostics 展示测试
  - compare service 边界测试
