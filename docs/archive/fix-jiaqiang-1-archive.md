# 文件路径：docs/archive/fix-jiaqiang-1-archive.md
# 文件名：fix-jiaqiang-1-archive.md
# 文件职责：归档保存 downstream 实施子方案与历史 compare/实施记录，保留第三阶段曾经的收口证据，不再作为当前开发入口。

> 归档说明（2026-05-30）
>
> - 本文档已从仓库根目录迁入 `docs/archive/`。
> - 本文档只保留 downstream 历史方案、compare 记录与阶段结论，不再作为当前开发入口。
> - 文中出现的“当前入口 / 当前推荐 / 下一步建议”等表述，默认按写入当时的历史快照理解。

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

当前入口与历史区说明：

- **当前真正入口**：`0~11`、`14 工作项状态总表`、`15 当前测试与后续修订建议`
- **历史实施记录区**：`12~13`，保留阶段性实施卡、compare 过程与方案审计，用于追溯“为什么冻结 / 为什么不 promote”
- 当前若只想判断“还该不该继续做 downstream”，先看 `14 工作项状态总表`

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

## 12. 历史实施记录入口（历史记录 / 非当前入口）

说明：

- `12A ~ 12D` 主要保留当时的实施卡、比较过程与冻结理由；
- 这些内容对后续开发有参考价值，但**当前不再作为默认执行入口**；
- 当前执行判断以 `14 工作项状态总表` 为准。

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

#### 12B.1 当前 formal 口径 residual zeroed 样本分桶（`2026-05-22`，基于 paper_active 正式解耦后的 5 日隔离 smoke）

- 本轮只读依据：
  - 当前代码已完成 formal `default/team` 与 `paper_active` 的正式边界修复；
  - formal config 已切到部分晋升版；
  - 随后对 `2026-05-12 / 14 / 18 / 20` 的真实 snapshot + account snapshot 做了 5 日隔离 smoke；
  - 当前 residual `trading_policy_target_zeroed` 样本共 `7` 个。
- 当前分桶结论：
  - **更像合理保守 / 不值得立刻继续修**
    - `2026-05-12`
      - `300450.SZ`
      - `600176.SH`
      - 当日 `entry_threshold_effective = 0.8249`
      - 两票 `policy_entry_score = 0.7857 / 0.7993`
      - 同日更高分的 `603019.SH (0.8818)` 已正常通过
      - 人话：这更像“低分尾部被正常截掉”，不是当前最值得继续放松的主压制点。
    - `2026-05-14`
      - `300604.SZ`
      - `601138.SH`
      - `688008.SH`
      - 当日 `entry_threshold_effective = 0.8682`
      - 三票 `policy_entry_score = 0.8500 / 0.8109 / 0.8070`
      - 同日两个 `1.0` 分样本已保留
      - 人话：这天更像“高门槛下只保最强票”，保守但自洽，不像明显 BUG。
    - `2026-05-20`
      - `688347.SH`
      - 当日 `entry_threshold_effective = 0.0`、`entry_rejected = 0`
      - 同日更高分的
        - `601766.SH (1.0)`
        - `002407.SZ (0.85)`
        - `000938.SZ (0.7828)`
        已获得部分或主要目标仓位
      - 人话：这更像预算/换手在多票竞争下优先保更强信号，不像需要马上拆的新 BUG。
  - **值得继续做 residual compare / 但仍先保持 no-write**
    - `2026-05-18`
      - `301308.SZ`
      - 当日 `entry_threshold_raw_before_ceiling = 1.0`
      - `entry_threshold_effective = 1.0`
      - 该票 `policy_entry_score = 0.9744`
      - 同日两个 `1.0` 分样本（`000021.SZ / 000066.SZ`）已通过并保留正目标仓位
      - 人话：卡2A 修完后，这一票是当前最像“仍被 near-ceiling 阈值压住”的 residual 样本；如果第三阶段继续推进，它比继续调 `medium 0.90 -> 0.88` 更值得先做只读条件化 compare。

#### 12B.2 `2026-05-18 / 301308.SZ` 正确账户口径 replay 复核（`2026-05-22`）

- 本轮复核原因：
  - 前面的 5 日 formal smoke 主要用于确认 `formal` / `paper_active` 接线已回到 SSOT；
  - 但其中部分产物未带入有效 `seat_ledger`，会把所有 seat 压成 `no_owned_signals_today`，不适合直接作为单日 residual 根因证据；
  - 因此本轮改用带真实 `runtime_data/accounting` 的单日 `production_aligned_replay`，只读重建 `2026-05-18 / default`。
- 本轮只读依据：
  - 隔离 replay 产物：
    - `runtime_data/tmp/research_near_ceiling_301308_20260522/cff92e9a535fa441/2026-05-18/trading_plan_default.json`
  - 账户快照：
    - `runtime_data/accounting/account_snapshot_history/2026-05-18_account_snapshot.json`
    - `runtime_data/accounting/seat_ledger_history/2026-05-18_seat_ledger.json`
- 复核结论：
  - 同日正式 buy 信号里：
    - `000021.SZ`
      - `policy_entry_score = 1.0`
      - `policy_original_target_position = 0.3`
      - 最终 `target_position = 0.2399785844`
      - `override_reason = trading_policy_target_reduced`
    - `000066.SZ`
      - `policy_entry_score = 1.0`
      - `policy_original_target_position = 0.3`
      - 最终 `target_position = 0.2399785844`
      - `override_reason = trading_policy_target_reduced`
    - `301308.SZ`
      - `policy_entry_score = 0.9756362885`
      - `policy_original_target_position = 0.3`
      - 最终 `target_position = 0.0`
      - `override_reason = trading_policy_target_zeroed`
  - 同日 `TradingPolicy.effects.entry_rejected = 1`，也就是当前正确口径下唯一 entry reject 就是 `301308.SZ`。
  - 同日阈值证据：
    - `entry_threshold_raw_before_ceiling = 1.0`
    - `entry_threshold_effective = 1.0`
    - 说明它确实是“略低于 1.0 的 near-ceiling 新买入样本”，不是中低分尾部。
  - 更关键的是：它不是被后段仓位预算层压掉，而是先在 `TradingPolicy` 被清零：
    - `policy_adjusted_target_position = 0.0`
    - `local_intended_target_position_before_position_sizing = 0.0`
    - 也就是在进入 PositionSizing 之前就已经没有目标仓位了。
  - 若只看下游学习意图 / PositionSizing 候选，它其实并不差：
    - `learning_intent_successor_target_position = 0.15468785523`
    - `learning_intent_governed_apply_guard.status = passed`
    - `scoped_new_buy_entry_relaxation_applied = true`
    - 人话：如果前面的 `TradingPolicy` 没先把它清零，后段并不会把它机械拦掉。
  - 进一步按当日 buy cap 做静态 no-write 估算：
    - 当前两只已通过 buy 的原始 `policy_original_target_position` 合计为 `0.6`
    - 当日 `buy_cap_effective = 0.4799571687`
    - 若把 `301308.SZ` 的候选目标 `0.15468785523` 一起纳入同一 buy cap 比例缩放，则：
      - 估算缩放因子约为 `0.63597`
      - `301308.SZ` 估算最终目标仓位约为 `0.09838`
    - 人话：即便考虑同一天买入总额上限，它也不是“放出来后还是 0”；更像会保留一个较小但为正的目标仓位。
  - 同日总预算也不像主瓶颈：
    - `target_cash_ratio_effective = 0.1`
    - `gross_exposure_before = 0.3400856625`
    - `gross_exposure_after = 0.4799571687`
    - `max_daily_turnover_buy_effective = 0.4799571687`
    - 人话：这天更像“entry 门槛卡住了一只 near-ceiling 票”，不像“现金/换手已经挤满，后面装不下”。
- 当前读法收紧为：
  - `2026-05-18 / 301308.SZ` 现在不是“单票特例”，而是当前 formal 口径下最干净的 near-ceiling residual 样本；
  - 如果继续推进第三阶段卡2，下一步应优先做：
    - **只针对 `threshold=1.0` 且 `score` 非常接近 `1.0` 的极窄 no-write 条件化 compare**
  - 暂不建议直接回头继续调：
    - `12A idle_cash_deployment`
    - `12B candidate-a (0.90 -> 0.88)`

#### 12B.3 若打开卡2B，推荐公共规则边界（草案，仍先 no-write）

- 目标不是“给 `301308.SZ` 单独开后门”，而是验证一条**极窄、可解释、公共**的新买入 near-ceiling 规则：
  - 只影响 `TradingPolicy` 的新买入 entry reject；
  - 不改 held 票；
  - 不改后段 `PositionSizing / turnover / cash target`；
  - 不新增第二套策略分支。
- 结合当前代码实现点（`zservices/trading/trading_policy_service.py`）与样本证据，推荐先验证的最小条件是：
  - `not is_held`
  - `raw_tp > 0`
  - `entry_threshold_effective >= 1.0 - 1e-12`
  - `cand_score >= 0.97`
  - 命中后不再走 `entry_rejected += 1; continue` 这条清零分支，而是保留原 `policy_original_target_position`
- 为什么先推荐 `0.97`，而不是别的数：
  - `0.98`
    - 当前样本一个也打不到，过窄；
  - `0.975`
    - 能打到本轮 replay 的 `301308.SZ (0.975636...)`；
    - 但打不到历史正式产物里的同票 `0.974439...`，对轻微 score 漂移不稳；
  - `0.97`
    - 能覆盖这两个版本的同类样本；
    - 以当前本地样本看，blast radius 仍很小：
      - 近 30 个正式计划目录里的 `trading_policy_target_zeroed` 样本中，没有别的 `0.97~1.0` 票；
      - 本轮 7 日正确账户口径 replay 里，也只有 `2026-05-18 / 301308.SZ` 命中这个区间。
- 因此卡2B若继续推进，推荐顺序固定为：
  - 先做 `0.97` 边界的 no-write 条件化 compare；
  - 观察它是否只恢复 `301308.SZ` 这类 near-ceiling residual；
  - 确认不会把 `2026-05-12` 的低分样本、`2026-05-20` 的预算竞争样本一起误放出来；
  - 证据通过后，才考虑最小实现。

#### 12B.4 near-ceiling monkeypatch compare 复核：`301308.SZ` 仍不会形成真实订单（`2026-05-22`）

- 本轮只读方式：
  - 不改仓库文件；
  - 仅在 Docker/app 内对 `TradingPolicy.apply_trading_policy(...)` 做内存态 monkeypatch：
    - 当 `entry_threshold_effective == 1.0`
    - 且 `trading_policy_target_zeroed`
    - 且 `policy_entry_score >= 0.97`
    - 就临时恢复到 `policy_original_target_position`
  - 然后只重跑 `2026-05-18 / default` 一天的隔离计划：
    - `runtime_data/tmp/research_near_ceiling_monkeypatch_20260522/2026-05-18/trading_plan_default.json`
- 复核结果：
  - `301308.SZ` 在 signal 层确实被恢复了：
    - `target_position = 0.3`
    - `override_reason = near_ceiling_compare_relaxed`
    - `near_ceiling_compare_relaxed_symbols = [301308.SZ]`
  - 但最终 `orders` 里仍然没有 `301308.SZ` 买单；
  - 真实订单列表仍只有：
    - 两笔卖出：`601766.SH`、`603019.SH`
    - 两笔买入：`000021.SZ`、`000066.SZ`
- 根因不是又被 `TradingPolicy` 或 `PositionSizing` 清零，而是**订单构建层 + seat 预算 + A 股整手约束**：
  - `opportunistic` seat 当日总 `approved_buying_power / deployable_cash` 约 `17983.82`
  - 先买完 `000021.SZ` 后，该 seat 剩余预算约 `6874.82`
  - `301308.SZ` 当日收盘价约 `592.22`
  - A 股最小 1 手 = `100` 股，单手成本约 `59222 * (1 + cost_rate)`，约 `59240+`
  - 人话：这只票当天一手就要将近 6 万，而这个 seat 全部预算才 1.8 万，买完第一只后只剩 6800 多，所以不管 signal 多漂亮，都下不出真实订单。
- 当前业务含义：
  - `301308.SZ` 这个样本现在证明的不是“卡2B 一上就能多赚到这只票”；
  - 它证明的是：
    - `TradingPolicy` 层确实存在 near-ceiling 清零现象；
    - 但在这个具体样本上，**真实交易结果还受 seat 预算 / order lot-size 约束主导**；
    - 因此仅做卡2B，当前样本看不到真实订单增量。
- 当前结论收紧：
  - **不建议因为 `301308.SZ` 这个样本直接推进正式卡2B 实现**
  - 若继续做卡2B，最多也只应作为：
    - 解释层 / signal 语义修正候选
    - 而不是当前第三阶段最优先的“真钱收益修复卡”

#### 12C 第三抓手前置分析：`target_cash_ratio / max_daily_turnover_buy` 里谁更像主绑定（`2026-05-22`）

- 本轮依据：
  - 正确 `account + seat_ledger` 口径的 7 日 replay：
    - `runtime_data/tmp/research_stage3_accountctx_20260522/cb84a0d45ac1a9b9/*/trading_plan_default.json`
  - 当前 formal config：
    - `config/system/trading_policy_config.json`
  - 当前代码公式：
    - `zservices/trading/trading_policy_service.py`
    - 当前 `idle_cash_deployment` 的 buy cap 生效式是：
      - `max_buy = min(max_buy_cap, buy_turn, base_max_buy + deployable_gap * deployment_fraction)`
- 7 日 replay 只读统计：
  - `6/7` 个交易日出现 `buy_raw > buy_cap_effective` 的 buy 压缩；
  - 合计有 `20` 个 `trading_policy_target_reduced` 样本；
  - 其中 `policy_entry_score >= 0.85` 的有 `11` 个；
  - `policy_entry_score >= 0.95` 的也有 `6` 个；
  - 压缩日平均 `scale_buy ≈ 0.5966`
  - 人话：这不是个别票现象，而是一个连续多日、且经常压到高分票的公共预算层现象。
- 当前 formal 参数：
  - `low.target_cash_ratio = 0.0`
  - `low.max_daily_turnover_buy = 0.2`
  - `idle_cash_deployment.deployment_fraction = 0.5`
  - `idle_cash_deployment.max_daily_turnover_buy_cap_by_risk.low = 0.5`
  - `idle_cash_deployment.min_cash_buffer_ratio = 0.1`
- 当前代码 + 数据共同指向的结论：
  - 现阶段主绑定并不是 `target_cash_ratio`
    - 因为 `low.target_cash_ratio` 已经是 `0.0`
    - 真正的 cash floor 更多来自 `min_cash_buffer_ratio = 0.1`
  - 也不优先是 `entry_threshold`
    - near-ceiling 样本已证明对真钱订单不构成主矛盾
  - **当前更像是 `deployment_fraction = 0.5` 在先绑定**
    - 例如：
      - `2026-05-18`
        - `base = 0.2`
        - `deployable_gap ≈ 0.5599`
        - 当前 `0.2 + gap * 0.5 ≈ 0.47996`
        - 正好等于当天 `effective_max_daily_turnover_buy`
      - `2026-05-20`
        - `0.2 + gap * 0.5 ≈ 0.41699`
        - 也正好等于当天 `effective_max_daily_turnover_buy`
    - 人话：很多天不是先撞上 `0.5` 的总上限，而是先被“只释放一半可动用现金缺口”这条规则拦住了。
- 静态 no-write 推演（只改 `deployment_fraction`，先不动其它参数）：
  - 若 `0.5 -> 0.6`
    - `2026-05-13 / 14 / 15 / 18` 会直接顶到现有 `0.5` cap
    - `2026-05-19 / 20` 会明显放宽，但未必顶满 `0.5`
  - 若 `0.5 -> 0.65`
    - `2026-05-19` 也会顶到 `0.5`
    - `2026-05-20` 继续改善，但还未到 `0.5`
  - 若 `0.5 -> 0.7`
    - `2026-05-20` 才会顶到 `0.5`
- 因此当前最合理的下一张卡顺序是：
  - **先做 `deployment_fraction 0.5 -> 0.6` 的 no-write compare**
    - 理由：低风险、仍受现有 `0.5` 总 cap 保护、能覆盖多数压缩日
  - 若证据仍显示“高分票普遍被压得太狠”，再考虑第二刀：
    - `max_daily_turnover_buy_cap_by_risk.low 0.5 -> 0.55`
  - 暂不推荐先动：
    - `target_cash_ratio`
    - 因为当前 `low` 档本来就不是它在主绑定

#### 12C.1 `deployment_fraction` 候选 replay：`0.6` vs `0.65`（`2026-05-22`）

- 本轮只读 replay：
  - `deployment_fraction = 0.6`
    - `runtime_data/tmp/research_stage3_deployfrac06_20260522/ec2ad745409af9ee/*/trading_plan_default.json`
  - `deployment_fraction = 0.65`
    - `runtime_data/tmp/research_stage3_deployfrac065_20260522/3b273236506888d0/*/trading_plan_default.json`
  - 对照基线：
    - `runtime_data/tmp/research_stage3_accountctx_20260522/cb84a0d45ac1a9b9/*/trading_plan_default.json`
- 真实订单层结果（不是只看 diagnostics）：
  - `0.6`
    - 出现真实 buy 订单增量的交易日：`3` 天（`2026-05-18 / 19 / 20`）
    - 合计新增买入金额约：`4353`
    - 具体变化：
      - `2026-05-18`
        - `000066.SZ` `+100` 股（约 `+2021`）
      - `2026-05-19`
        - `601669.SH` `+200` 股（约 `+1162`）
        - `601766.SH` `+100` 股（约 `+591`）
      - `2026-05-20`
        - `601766.SH` `+100` 股（约 `+579`）
  - `0.65`
    - 出现真实 buy 订单增量的交易日：同样 `3` 天，但增量更大
    - 合计新增买入金额约：`8744`
    - 相比基线新增变化：
      - `2026-05-18`
        - `000066.SZ` `+100` 股（约 `+2021`）
      - `2026-05-19`
        - `601669.SH` `+200` 股（约 `+1162`）
        - `601766.SH` `+200` 股（约 `+1182`）
      - `2026-05-20`
        - `000938.SZ` `+100` 股（约 `+3221`）
        - `601766.SH` `+200` 股（约 `+1158`）
    - 相比 `0.6` 的额外放松，主要多出来的是：
      - `2026-05-19`
        - `601766.SH` 再多 `+100` 股
      - `2026-05-20`
        - `000938.SZ` 再多 `+100` 股
        - `601766.SH` 再多 `+100` 股
- 当前读法：
  - `0.6` 已经证明第三抓手不是“只会让 diagnostics 变好看”，而是能产生真钱层订单增量；
  - `0.65` 进一步放大了增量，但也明显更激进，开始把 `2026-05-20` 的额外买入力度继续往上推。
- 第一轮推荐（仅保留归档；若与 `12C.2` 冲突，以 `12C.2` 为准）：
  - **推荐方案（最省心）**
    - 若第三阶段继续开新卡，先看：
      - `deployment_fraction 0.5 -> 0.6`
    - 当时理由：
      - 已有真实订单增量；
      - 仍受现有 `0.5` 总 buy cap 保护；
      - 风险明显低于 `0.65`
  - **备选方案（更强但更复杂）**
    - 若后续 `0.6` 的 order / offline_eval 证据仍嫌不够，再看：
      - `deployment_fraction 0.5 -> 0.65`
    - 代价：
      - 会进一步抬高 `2026-05-19 / 20` 的买入力度；
      - 需要更严格看回撤与拥挤风险。
- 当前收口：
  - `curve_or_exposure_budget_zeroed` 这条 residual 线，在当前 formal 口径下并没有形成新的“大面积主压制”；
  - 若以正确 `account + seat_ledger` 口径的 7 日 replay 为准，当前 `trading_policy_target_zeroed` 样本只剩 `4` 个：
    - `2026-05-12`
      - `300450.SZ`
      - `600176.SH`
      - 低于当日 `0.8249` 门槛，更像正常保守；
    - `2026-05-18`
      - `301308.SZ`
      - 当前唯一值得继续拆的 near-ceiling residual；
    - `2026-05-20`
      - `688347.SH`
      - 当日 `entry_rejected = 0`，更像后段预算/优先级竞争，不属于本张 near-ceiling 卡的主样本；
  - 因而当前更值得继续看的 residual，本质上只剩：
    - `2026-05-18 / 301308.SZ`
    - 这种 `threshold 接近 ceiling、score 也接近 1.0` 的 near-ceiling 样本；
  - 因此若第三阶段继续推进：
    - **不推荐先回去重做 `12A`**
    - **不推荐立刻继续微调 `12B candidate-a` 那条 `0.90 -> 0.88`**
    - **near-ceiling residual 的 no-write compare 已做完；当前证据不支持把卡2B作为下一张正式实现卡**
    - **更合理的下一步是转第三抓手 `target_cash_ratio / max_daily_turnover_buy`，或者若业务确实要覆盖高价股，再单开“seat 预算 / lot-size / order allocation”职责卡，而不是把问题混进 TradingPolicy 卡2B**

#### 12C.2 `deployment_fraction` 第二轮正式账户复核：`0.55 / 0.6 / baseline`（`2026-05-23`）

- 为避免只凭 `7` 日近端样本就把第三张卡推进正式实现，本轮补做了带真实 `runtime_data/accounting` 的 `20` 交易日正式账户 replay：
  - 基线：
    - `runtime_data/production_aligned_replay_last__research_stage3_deployfrac_base20_20260522.json`
    - `runtime_data/trading_plan_offline_eval_history/2026-05-20_fa15aeeb9278_trading_plan_offline_eval.json`
  - `deployment_fraction = 0.6`：
    - `runtime_data/production_aligned_replay_last__research_stage3_deployfrac06_20d_20260522.json`
    - `runtime_data/trading_plan_offline_eval_history/2026-05-20_da395f720c91_trading_plan_offline_eval.json`
  - `deployment_fraction = 0.55`：
    - `runtime_data/production_aligned_replay_last__research_stage3_deployfrac055_20d_20260522.json`
    - `runtime_data/trading_plan_offline_eval_history/2026-05-20_659b453a1abe_trading_plan_offline_eval.json`
- 真实订单层结果：
  - `0.6`
    - 相对基线新增买入交易日：`3` 天（`2026-05-18 / 19 / 20`）
    - 合计新增买入金额约：`4353`
  - `0.55`
    - 相对基线新增买入交易日：同样 `3` 天
    - 合计新增买入金额约：`3772`
    - 和 `0.6` 的唯一区别是：
      - `2026-05-19 / 601669.SH`
      - `0.55` 只多加了 `+100` 股，而不是 `+200` 股
      - 因此比 `0.6` 少了约 `581`
- `offline_eval` 关键结果：
  - `20d total_return`
    - baseline：`0.028383018`
    - `0.55`：`0.028017322`
    - `0.6`：`0.027627766`
  - `20d sharpe_ratio`
    - baseline：`3.397561`
    - `0.55`：`3.339797`
    - `0.6`：`3.279750`
  - `20d max_drawdown`
    - 三者都约为：`-0.012654`
  - `5d total_return`
    - baseline：`-0.002686339`
    - `0.55`：`-0.004090668`
    - `0.6`：`-0.004426375`
  - `5d sharpe_ratio`
    - baseline：`-1.487314`
    - `0.55`：`-2.029045`
    - `0.6`：`-2.160270`
- 当前读法：
  - `0.55` 不是没效果，而是“保留了大部分真钱加仓增量，同时比 `0.6` 稍微收敛”；
  - 但无论 `0.55` 还是 `0.6`，在这轮覆盖关键增量日的 `20d` 正式账户口径里，都没有超过 baseline；
  - 因此第三抓手当前的稳定结论应改成：
    - **方向存在，但当前已验证档位还不足以进入正式实现卡**
- 当前收口：
  - **不把 `deployment_fraction 0.5 -> 0.6` 直接推进成第三阶段下一张正式卡**
  - **`0.55` 也不作为折中版 promote**
  - 后续若继续沿这条线深挖，只允许两种场景：
    - 先补更长窗口或更分层的只读证据，确认“多买”能否稳定转成收益；
    - 或者回到职责拆解，改查 `target_cash_ratio / max_daily_turnover_buy / seat budget / lot-size` 哪一层才是真正限制点

#### 12C.3 第三抓手职责拆解：账户预算、seat 预算与整手约束谁在先绑定（`2026-05-23`）

- 本轮额外做了 `20` 交易日 baseline 正式账户口径的 symbol 级只读拆解，目的不是再试新参数，而是回答：
  - 当前剩余压制，到底主要发生在：
    - `target_cash_ratio`
    - `max_daily_turnover_buy / deployment_fraction`
    - `seat budget`
    - `lot-size`
    的哪一层。
- 代码职责顺序已核对：
  - `TradingPolicy` 先算账户级：
    - `target_cash_ratio_effective`
    - `max_daily_turnover_buy_effective`
    - `exposure_entry_score_curve`
  - 然后 `team_seat_budget` 给每个 seat 单独算：
    - `deployable_cash`
    - `approved_buying_power`
  - 最后 `order_builder` 再按：
    - seat 剩余现金
    - A 股整手 `lot_size=100`
    做最终下单裁剪
- 近端样本拆解后的稳定结论：
  1. **`target_cash_ratio` 不是当前主绑定**
     - 这轮关键增量日 `2026-05-18 / 19 / 20` 的 `target_cash_ratio_effective` 都固定在约 `0.10`
     - baseline、`0.55`、`0.6` 都一样
     - 因此这几天的订单变化不是它造成的
  2. **`max_daily_turnover_buy / deployment_fraction` 只负责“账户级多给一点总买入空间”**
     - 例如 `2026-05-19 / stable / 601669.SH`
       - baseline：
         - `deployable_cash ≈ 22681`
         - 一手成本约 `581`
         - 最终下单 `900` 股
       - `0.55`：
         - 最终下单 `1000` 股
       - `0.6`：
         - 最终下单 `1100` 股
     - 这说明：
       - `seat` 本身并不缺钱；
       - 真正变化来自账户级 `effective_max_daily_turnover_buy` 被放宽后，`TradingPolicy` 给了更大的最终目标仓位
  3. **高价股 `301308.SZ` 的主问题不是“再多放一点账户级买入预算”**
     - `2026-05-18 / opportunistic / 301308.SZ`
       - `policy_original_target_position = 0.3`
       - `policy_entry_score ≈ 0.9756`
       - 当前先被 `TradingPolicy` 归零（`override_reason=trading_policy_target_zeroed`）
       - 但即便假设恢复 signal：
         - seat `deployable_cash ≈ 17984`
         - 一手成本约 `59222`
       - 也仍然远超当前 opportunistic seat 可用现金
     - 因此它暴露的真实问题是：
       - **高价股整手成本 > seat 预算**
       - 不是继续微调 `deployment_fraction` 就能解决
  4. **`688347.SH` 更像 seat 内部预算竞争 / order allocation，而不是整手绝对买不起**
     - `2026-05-20 / opportunistic / 688347.SH`
       - `policy_original_target_position = 0.3`
       - `policy_entry_score ≈ 0.7308`
       - 当前也被 `TradingPolicy` 归零
       - 但它的一手成本约 `17780`
       - 同日 opportunistic seat 可用现金约 `17945`
     - 也就是说：
       - 单看这只票，一手其实勉强买得起；
       - 但同 seat 当天已经先买了 `002407.SZ`，成交额约 `16276`
       - 剩余现金已不足再买 `688347.SH`
     - 因此它更像：
       - **同一 seat 内部优先级 / order allocation 竞争**
       - 不是单纯的“整手绝对超预算”
- 把近端 baseline 的 `policy_original_target_position > 0`、最终被压到 `0` 的样本按职责分桶后，当前只看到 `5` 个核心样本：
  - `normal_low_score`：
    - `2026-05-12 / 300450.SZ`
    - `2026-05-12 / 600176.SH`
    - 这两只更像正常低分拦截
  - `near_ceiling + lot-size/seat budget absolute mismatch`：
    - `2026-05-18 / 301308.SZ`
  - `seat budget / execution competition`：
    - `2026-05-20 / 688347.SH`
  - 另有一只 `2026-04-28 / 600986.SH`
    - 更像历史 seat `deployable_cash=0` 的持仓背景样本，不作为当前第三抓手主修题
- 当前收口：
  - **阶段三下一张卡不应再是 `deployment_fraction` 微调**
  - **若目标是继续追回 `601669.SH / 601766.SH` 这类低价、seat 不缺钱的票，当前没有足够证据说明再调账户级预算就会继续带来净收益**
  - **若目标是覆盖 `301308.SZ` 这类高价股，应该单开 `seat budget / lot-size / order allocation` 职责卡**
  - **若目标是解释 `688347.SH` 这类“理论上一手买得起、但同 seat 内部没轮到”的残差，优先查 `seat` 内部优先级与 order allocation，而不是继续调 `TradingPolicy` 基础预算**

#### 12C.4 同 seat 多买入候选的执行顺序复核：这是排序 bug，还是合理保守（`2026-05-23`）

- 本轮继续做了两类只读核对，目的是回答：
  - `688347.SH` 这类 residual，是否真的是 `order_builder` 把同一 `seat` 的买单顺序排错了；
  - 如果只是把同 seat 内部排序改一下，是否就能自然补回这些漏单。
- 代码链路核对结果：
  - `order_builder` 自己只做：
    - **先卖后买**
    - buy 之间不再按 `seat` / `policy_entry_score` / `team_score` 二次重排
  - 真正的 buy 顺序来自上游 `team_signals` 的插入顺序：
    - 先写 `forced_sell_symbols`
    - 再写 `reduce_symbols`
    - 最后按全队 `ranked.sort(key=(max_score, consensus_count, sum_score), reverse=True)` 的顺序，把 `chosen` 依次写入 `signals`
  - 因此当前事实是：
    - **同一 seat 的多个买入候选，不是 seat 内独立排队；**
    - **而是先参加全队排名，再以该全队顺序进入最终订单构建。**
- 用 `2026-05-20 / opportunistic` 的真实样本复核：
  - `signals` 实际顺序是：
    1. `002407.SZ`
    2. `688347.SH`
  - 当天 `opportunistic` seat：
    - `approved_buying_power = deployable_cash ≈ 17945.16`
  - 两只票的关键分数：
    - `002407.SZ`
      - `policy_entry_score = 0.85`
      - `team_score ≈ 0.1954`
      - `selection_score = 1.0`
    - `688347.SH`
      - `policy_entry_score ≈ 0.7308`
      - `team_score ≈ 0.1382`
      - `selection_score ≈ 0.6634`
  - 这说明：
    - 即便单独按 `policy_entry_score`
    - 或单独按 `team_score`
    - 或单独按当前 `selection_score`
    - **seat 内顺序也仍然会是 `002407.SZ` 在前、`688347.SH` 在后。**
  - 当天实际成交：
    - `002407.SZ` 先成交，买入金额约 `16276`
    - 成交后 seat 剩余可用现金只剩约 `1669`
    - 已不足以覆盖 `688347.SH` 一手成本约 `17780`
  - 因此这个样本更准确的解释是：
    - **强票先吃掉了有限 seat 预算；**
    - **次强票随后被整手约束挡掉；**
    - **不是“顺序写反了”导致弱票被强票挤掉。**
- 额外对 baseline `20d` 正式账户口径做了多 seat 多买入候选的只读抽样：
  - 发现共有 `22` 个“同一 seat 有 2 只及以上正向候选”的交易日样本；
  - 其中 `9` 个样本最终只成交了部分候选或全部未成交；
  - 这些样本里既有：
    - 明显受预算 / 整手限制的情况；
    - 也有顺序与单一分数字段并不完全一致的情况；
  - 但当前证据仍不足以支持一个更强结论：
    - **“只要把同 seat buy 重排，就能稳定提升正式收益”。**
- 当前收口：
  - **没有证据支持把“same-seat buy reorder”直接作为下一张正式实施卡**
  - **`688347.SH` 这个核心样本更像“合理保守下的 seat 预算竞争”，不是显式排序 bug**
  - **如果后续要动同 seat 排序，它应被定义为新的业务策略选择，而不是 BUG 修复**
  - **第三阶段下一张更合理的职责卡，仍应优先落在 `seat budget + lot-size`，必要时再附带评估是否需要显式的 same-seat allocation policy**

#### 12C.5 近期 partial-buy 样本再分层：多数不是 allocation，主压制更像 `lot-size`（`2026-05-23`）

- 为避免把“同 seat 多票只成交一部分”都误判成 allocation 问题，本轮又补了两层只读校验：
  1. **如果把漏单那只放到最前面，它是否至少买得起一手**
     - 用 `seat_budget` 与当日本地日线 `close * 100 * (1 + cost_rate)` 比较；
  2. **即便 seat 预算足够，它当前目标仓位折算出来，是否本来也不到 100 股**
     - 订单构建前的核心量纲是：
       - `target_qty = int(decision_value * target_position / price)`
       - 然后再向下取整到 A 股整手 `100` 股
     - 人话：
       - 有些票不是 seat 没钱；
       - 而是当前目标仓位太小，换算后本来也不到一手，最终被整手约束直接打成 `0`。
- 对 baseline `20d` 的 `12` 个 partial-buy 样本补做本地价格分层后：
  - 全量分桶：
    - `has_feasible_missed_if_first`：`7`
    - `none_feasible_even_if_first`：`5`
  - 但若只看**当前阶段更相关的近期样本（`2026-05-12` 之后）**，则共有 `7` 个 partial case：
    - `has_feasible_missed_if_first`：`3`
    - `none_feasible_even_if_first`：`4`
    - 其中还有 `1` 个是 `seat_budget = 0` 的特殊日（`2026-05-19 / opportunistic`）
- 更关键的是：如果进一步只看“漏单那只当前本来就有正目标仓位”的近期样本，当前只剩非常少的候选：
  - **`2026-05-15 / opportunistic / 002008.SZ`**
    - `seat_budget ≈ 22829`
    - 一手成本约 `14335`
    - 表面看：如果让它先排，seat 钱是够的；
    - 但按当日 `decision_value ≈ 100000` 和 `target_position ≈ 0.0672` 反推：
      - `target_qty ≈ 46`
      - 向下按 `100` 股整手取整后仍是 `0`
    - 也就是说：
      - **它不是“没轮到”**
      - **而是当前目标仓位本来就不足一手**
  - **`2026-05-14 / opportunistic / 300604.SZ`**
    - `target_position ≈ 0.1593`
    - `target_qty ≈ 76`
    - 本来就不到一手；
    - 同时一手成本约 `20894`，也高于当日 seat 预算 `≈ 18263`
    - 属于：**预算不够 + 整手不足的双重约束**
  - **`2026-05-13 / trend / 001309.SZ`、`002916.SZ`**
    - 都是高价股；
    - `target_qty` 只有约 `24`
    - 一手成本也高于 seat 预算；
    - 明显不是 allocation 优先问题
  - **`2026-05-18 / opportunistic / 301308.SZ`**
    - 仍是最典型的“高价股一手绝对买不起”样本
- 与前一节合并后的更强结论：
  - **近期样本里，真正能明确归因为“同 seat allocation 改一下就能补单”的证据非常弱**
  - `688347.SH` 之所以仍保留为 `seat budget / execution competition` 样本，只是因为：
    - 从 `seat_budget` 看，它的一手边界上是可行的；
    - 但在当前正式默认计划里，它已经先被上游压成 `target_position = 0`；
    - 因而它仍不足以单独支撑“直接上 same-seat reorder 卡”
  - **当前更稳定、更公共的主压制，仍然是 `lot-size`**
    - 包括两类：
      - 高价股一手成本本来就超过 seat 预算；
      - 目标仓位折算后本来也不到一手，最终被 `100` 股整手门槛直接归零
- 当前收口进一步收紧为：
  - **第三阶段下一张候选卡，优先级应是 `seat budget + lot-size`，其中 `lot-size` 更像近端主矛盾**
  - **不建议把 `same-seat allocation / reorder` 单独作为下一张正式卡**
  - **如果后续要做 compare，最小可行设计应先围绕“整手可成交性”展开，而不是先改 seat 内排序**

#### 12D 第三阶段 residual 转卡：`seat budget + lot-size + order allocation` 职责卡（`2026-05-23`）

- 到 `12C.5` 为止，第三阶段原卡里“账户级预算是否压掉合理部署”这个问题已经有了足够清楚的答案：
  - `target_cash_ratio` 不是近端主绑定；
  - `deployment_fraction` 虽然能让账户级多买，但当前正式窗口里收益与 sharpe 都没有优于 baseline；
  - 剩余没有成交或只成交一部分的样本，主要已经不是 `TradingPolicy` 账户级预算层的问题。
- 因此当前应该明确转卡，而不是继续把 residual 混在第三阶段原卡里反复微调：
  - **阶段三原卡到这里视为收口完成；**
  - **下一张卡单独承担 `seat budget + lot-size + order allocation` 职责；**
  - **不再回头把高价股、partial-buy、same-seat 竞争重新包装成 `TradingPolicy` 门槛或账户级预算问题。**

这张卡想解决的人话问题是：

- 有些票不是“不该买”，而是“理论上想买，但最后因为 A 股整手、seat 预算或同 seat 预算竞争，没法真实下单”；
- 这类问题如果继续拿 `TradingPolicy` 去调，容易误诊，既改不准，也会把正式主链变乱。

##### 12D.1 当前已由本地数据支持的稳定结论

1. **高价股一手绝对买不起，首先是 `lot-size × seat budget` 问题**
   - 典型样本是前文的高价股 residual。
   - 特征是：
     - 票本身分数不一定低；
     - 但一手成交成本已经高于当日对应 seat 的可用现金；
     - 这时就算恢复上游 signal，最终也下不出单。
2. **很多 partial-buy 不是 allocation 排序问题，而是目标仓位折算后本来也不到一手**
   - 即：
     - 上游给了正的 `target_position`；
     - 但换算成股数后不足 `100` 股；
     - 最终被 A 股整手直接向下取整成 `0`。
   - 这类样本如果误判成“顺序排错了”，后续会把问题带偏。
3. **same-seat 竞争确实存在，但当前证据不足以支持先做 reorder 正式卡**
   - 目前更像：
     - 强票先吃掉有限 seat 预算；
     - 次强票随后被整手约束挡掉；
   - 这更接近“合理保守下的预算竞争”，还不是排序 bug 结论。

##### 12D.2 这张卡的职责边界

- 这张卡只负责回答三个问题：
  1. **账户总钱够不够，但分到 seat 后不够？**
  2. **seat 钱够不够一手？**
  3. **seat 钱理论上够一手，但同 seat 前序成交后不够？**
- 这张卡暂时不负责：
  - 重写 `TradingPolicy` 门槛；
  - 重开 `deployment_fraction` 正式 promote；
  - 直接推进 same-seat reorder 正式改动；
  - 改 A 股整手规则本身。

##### 12D.3 推荐的最小先行设计

- 下一步不直接改正式代码，先按统一分桶做只读 compare：
  1. `lot_size_absolute_mismatch`
     - 一手成本本来就大于 seat 可用现金。
  2. `target_qty_below_one_lot`
     - `target_position` 为正，但折算股数本来也不到 `100`。
  3. `seat_competition_after_fill`
     - 如果该票排在同 seat 第一个，理论上可买一手；
     - 但前序更强票先成交后，剩余 seat 现金不足。
  4. `account_budget_upstream_zeroed`
     - 真正仍值得回头检查账户级预算层的少量残差。
- 只有当第 3 类样本占比和收益影响都足够高时，才值得单开：
  - `same-seat allocation policy`
  - 或更细的 `order allocation` compare。

##### 12D.4 推荐验收口径

- 这张卡的第一验收，不是直接看长窗收益，而是先看执行层是否真的修到了主矛盾：
  1. `partial-buy` 样本里，能解释清楚的比例是否提升；
  2. `target_position > 0` 但最终 `buy_qty = 0` 的样本，是否能按上面 4 类稳定归因；
  3. 若进入正式 compare，订单形成率是否改善；
  4. 改动后是否没有把明显保护层误删。
- 只有在执行层证据过关后，才继续看：
  - `3d / 5d / 20d` 收益变化；
  - 回撤和极弱市保护是否恶化。

##### 12D.5 当前推荐结论

- **第三阶段原卡到此结束，不再继续扩张。**
- **下一张正式候选卡，优先级应落在 `seat budget + lot-size`，必要时再附带评估 `order allocation`。**
- **`same-seat reorder` 当前不按 BUG 修复处理，只能作为后续可能的新策略 compare。**
- **若后续正式实现，推荐顺序应是：**
  1. 先补“整手可成交性”只读归因；
  2. 再决定是否需要最小执行层 compare；
  3. 最后才决定是否值得动正式代码。

##### 12D.6 高性价比复核收口：当前更适合冻结正式实现（`2026-05-23`）

- 本轮继续按 `12D.3` 做了最小只读分桶，直接读取当前 replay 计划与本地日线，不改正式代码。
- 样本口径：
  - `runtime_data/production_aligned_replay_generated_plans/32660b837e01f0fc`
  - 统计对象只看：
    - **非持仓新买入候选**
    - **`target_position > 0`**
    - **最终没有形成买单**
- 当前窗口共抓到 `15` 个样本，分桶结果是：
  - `target_qty_below_one_lot`：`8`
  - `double_bind_below_lot_and_over_budget`：`7`
  - `seat_competition_after_fill`：`0`
- 人话：
  - 这批 residual 里，**没有抓到明确的“同 seat 先后顺序一改就能补单”的主样本**；
  - 主问题几乎都落在：
    - 目标仓位换算后本来也不到 `100` 股；
    - 或者票价太高，一手本来就超过当前 seat 可用现金；
    - 很多还是两者同时成立。

- 又额外做了一个高价值只读判断：
  - 如果账户级资金从约 `10` 万放大到约 `30` 万，当前这 `15` 个样本里：
    - 只有 `3` 个会自然变成可下单；
    - 仍有 `10` 个继续卡在“目标仓位不到一手”；
    - 还有 `2` 个仍然是“不到一手 + 一手仍偏贵”的双重约束。
- 人话：
  - **账户放大能缓解一小部分，但解决不了大多数 residual；**
  - **多数问题不是简单钱少，而是当前正式目标仓位本来就设计得不够一手。**

- 因此当前高性价比结论应收紧为：
  1. **`same-seat reorder` 可以冻结**
     - 没有足够证据支持它是当前主矛盾；
     - 也不值得当下一张正式卡。
  2. **整个 `12D` 当前也不值得直接进入正式实现**
     - 若要真修，就会碰到：
       - `target_position` 语义
       - A 股整手约束
       - seat 预算与执行层职责边界
     - 复杂度高，而且会直接碰正式交易语义。
  3. **当前更合理的状态是：保留研究结论，冻结正式代码推进**
     - 除非后续拿到更强证据，说明：
       - 某一小类 residual 占比显著更高；
       - 且对收益有明确、稳定、可归因的真钱影响。

- 当前一句话收口：
  - **`12D` 已完成高性价比复核；现阶段不建议推进正式实现，先冻结。**

## 13. 基于当前本地数据与 runtime 产物的方案审计（历史记录 / 非当前入口）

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
| 保持正式 `PositionSizing + TradingPolicy` 主链稳定 | 完成 | 当前 downstream 主线已完成收口；后续只保留正式评估观察，不再作为继续扩卡的理由 | `position_management_mainline_status_2026_05_16` |
| `PositionSizing 30/20/15 + split-only 4-state` 正式边界收口 | 完成 | 当前正式边界已明确，不继续扩成 4 套正式行为参数 | README / `PROJECT_CONTRACTS` |
| `TradingPolicy` 账户级预算层三抓手顺序收口 | 完成 | 当前固定按 `idle_cash_deployment -> exposure_entry_score_curve_by_risk -> target_cash_ratio / max_daily_turnover_buy` 推进 | 本文档第 5 节 |
| 单变量正式 compare / rollback 纪律 | 完成 | 已写入方案，后续正式改动必须遵守 | 本文档第 6 节 |
| `v3.2 strong-only take-profit slowdown` 正式保留 | 完成 | 已正式接线，当前方向仍支持保留 | README / `PROJECT_CONTRACTS` / `test_trading_policy_service.py` |
| `v3.2` 正式复核读板与摘要 | 完成 | 已补最小 diagnostics 摘要，当前读板与正式语义已对齐；后续只保留运行观察 | `TradingPlan diagnostics` 展示已补 |
| `normal-only held continuation` 正式接线 | 冻结 | 当前证据不足，不再作为近期正式主线 | `raw_vs_formal_research_account_2024_2026` |
| `v3.1` 买入加速 / 自动加仓 | 冻结 | 已被历史研究否定，不继续推进正式接线 | `position_management_mainline_status_2026_05_16` |
| TradingPolicy 市场事实 shadow 正式接线 | 冻结 | v1/v2/v3 当前都不具备正式接线条件 | README / `PROJECT_CONTRACTS` / 相关测试 |
| 市场 4 档直接拆 4 套正式参数 | 冻结 | 当前无必要性证据，且 compare 窗口差异为 0 | `position_sizing_mode_offline_compare_last.json` |
| `idle_cash_deployment` 是否过保守 | 完成 | 已完成本地分层归因、参数落地、Docker 单测、隔离 `account_snapshot_root` 支持、account snapshot / replay fingerprint 两处根因修复、正式参数回退、正式账本 pre-reset 污染治理，以及基于隔离 research account 的两轮 `60/60` compare。最终收口结论是：`current` 参数虽然降低闲置现金、提高仓位，但 `20d/60d` 收益与 sharpe 不优于 baseline；进一步收窄的 `candidate-b` 又没有带来任何实际行为变化。因此第一张实施卡已完成，但不 promote 当前参数，也不再继续在 `12A` 内反复微调 | 本文 `12A.8A / 12A.8B` + `runtime_data/production_aligned_replay_last__research_policy_idle_cash_baseline_accountroot_fpfix_20260521.json` / `runtime_data/production_aligned_replay_last__research_policy_idle_cash_current_accountroot_fpfix_20260521.json` / `runtime_data/production_aligned_replay_last__research_policy_idle_cash_baseline_bcmp_20260522.json` / `runtime_data/production_aligned_replay_last__research_policy_idle_cash_candidate_b_20260522.json` + `runtime_data/trading_plan_offline_eval_history/2026-05-14_0950b9782f31_trading_plan_offline_eval.json` / `2026-05-14_4ce5264925fa_trading_plan_offline_eval.json` / `2026-05-14_be14492a9684_trading_plan_offline_eval.json` / `2026-05-14_97a4dd91bbc6_trading_plan_offline_eval.json` |
| `exposure_entry_score_curve_by_risk` 是否收得过早 | 冻结 | 已完成只读归因与第一轮保守候选 `candidate-a` 的 `60/60` 长窗 compare。当前可信结论是：候选虽改到 policy 中间层，但没有穿透到最终订单、目标仓位或 `offline_eval` 结果，因此收益 / 复杂度比不足，不再作为近期主线推进 | 本文 `12B` + `runtime_data/production_aligned_replay_last__research_policy_exposure_curve_baseline_a_20260522.json` / `runtime_data/production_aligned_replay_last__research_policy_exposure_curve_candidate_a_20260522.json` |
| `target_cash_ratio / max_daily_turnover_buy` 是否压掉合理部署 | 完成 | 已完成 `target_cash_ratio` vs `deployment_fraction` 的职责归因、`deployment_fraction 0.55 / 0.6 / 0.65` 的分轮只读 replay，以及近端 `20d` baseline 的 symbol 级职责拆解。当前稳定结论是：`target_cash_ratio` 不是近端主绑定；`deployment_fraction` 虽能多买，但当前正式窗口收益与 sharpe 仍不如 baseline，因此不再作为第三阶段正式 promote 方向。该题到此收口，后续 residual 统一转交 `seat budget + lot-size + order allocation` 职责卡，不再继续在账户级预算层内扩卡 | 本文 `12C / 12C.1 / 12C.2 / 12C.3 / 12C.4 / 12C.5` + 新增 `12D` + `runtime_data/production_aligned_replay_last__research_stage3_deployfrac_base20_20260522.json` / `runtime_data/production_aligned_replay_last__research_stage3_deployfrac06_20d_20260522.json` / `runtime_data/production_aligned_replay_last__research_stage3_deployfrac055_20d_20260522.json` |
| `seat budget + lot-size + order allocation` residual 职责卡 | 冻结 | 已完成只读职责拆解与高性价比复核。当前 `21` 个交易日窗口里，共抓到 `15` 个“有正目标仓位但最终未买成”的样本，其中 `8` 个是“目标仓位本来也不到一手”，`7` 个是“不到一手且一手本身又偏贵”，`same-seat` 竞争主样本为 `0`。进一步把账户资金假设放大到约 `30` 万后，也只有 `3/15` 个样本会自然转为可下单，说明这条线大部分不是低成本可追回收益，而是高复杂度的正式语义问题。因此当前更适合冻结正式实现，不把它作为下一张正式卡推进 | 本文 `12D / 12D.6` |
| `max_position_size` research compare 结果归因与是否值得重开 | 冻结 | 当前 `0.20` 窗口结果较优，但仍属 research-only，且不属于当前 downstream 正式主线的高性价比动作 | `max_position_size_offline_compare_last.json` |
| 用 `offline_eval history` 固定月度等价收益读法 | 冻结 | 方案口径已定义，但当前更偏读板解释层，业务收益有限，不再作为近期正式主线推进 | 本文档第 6 节 |
| `raw vs formal` 按强/正常/弱环境继续分层审计 downstream 压缩点 | 冻结 | 已有跨年研究基础，继续补强的解释价值大于直接收益，不再作为近期正式主线推进 | `raw_vs_formal_research_account_2024_2026` |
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
