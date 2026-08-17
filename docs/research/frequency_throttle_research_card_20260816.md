# 交易频率节流研究卡（2026-08-16）

## 结论小结（北京时间 2026-08-16）

本研究已完成并关闭，不改变正式交易主链。完整每日连续账户轨迹证明固定周频能减少暴露和连续加仓，但买单后验不支持“每周第一次买入”稳定识别更高确定性机会。历史报告保留审计，临时执行开关已退出稳定 replay 服务和 CLI。

## 假设

- 目标 trader：`trend`
- 变量：`weekly_buy_day_throttle_v1`
- 机制：按 T+1 实际执行日所属 ISO 周最多一个买入日；第一次出现买单的执行日获得该周买入资格；同一执行日对应计划的全部买单保留；卖出和减仓不受影响。历史曾预注册 `buy_quantity_multiplier=2.0`，只在保留买入日把 trend 买单数量放大 2 倍，`1.0` 为低频基线；该假设现已按下文停止标准关闭，当前实现对该字段 fail-closed。
- 职责层：下游研究回放的买入资格/交易节奏，不属于 selector、RL reward 或 RL policy。
- 保持不变：baseline 的 selector 排名、RL signals、模型 serving、费用、滑点、A 股一手、T+1、卖出逻辑和 equal-seat 资金约束；candidate 使用同一份冻结 baseline 计划，不重新生成 signals，仅用过滤后的订单推进自己的隔离账户。

## 反例与风险

- 反弹只持续数日时，周内第一次买入过早可能错过后续更好机会。
- `opportunistic` 的高弹性可能被同一规则压低，因此不纳入本假设。
- `stable` 的历史窗口曾出现低频变差，不能把 trend 结果外推到四席。
- 计划买单被抑制不等于原始 RL 信号消失；报告必须同时检查 `signals_unchanged` 和实际执行订单。
- 现金不足、部分成交和有效 25d 证据不足仍是下游事实，不能通过频率规则掩盖。

## 输入冻结与预算

- 仅允许非 `official` runtime channel。
- 必须使用 `rebuild_all_with_current_incumbents`、`formal-current`、`equal_seat`、`latest_only` 完整每日回放和 `use_resume=false`。
- 研究产物只能写入隔离 generated plan、trajectory、research runtime/history；禁止写正式 plan、正式账户、registry、latest、serving 或资金/订单/仓位主链。
- baseline 与 candidate 必须使用相同日期、同一 selector digest、同一 RL serving 身份、同一账户种子、同一执行语义和同一 `evaluation_target_source`。baseline 先生成完整每日计划，并保留该 baseline replay report；candidate 必须同时显式传入 baseline generated-plan root 和 report path。服务校验 report 的 status、effective plan root、selector digest、account seed digest、target source，再逐日读取 baseline 计划 `plan_metadata.evaluation_target_source`；任一字段缺失或与 candidate 请求混用 `formal_current` / `policy_raw_seat_local` 时 fail-closed。

### 低频后买单放大 2 倍预注册

- 对照：同一窗口的低频 `buy_quantity_multiplier=1.0`；候选只改为 `2.0`，其余输入与节流规则冻结。
- 预算：仅运行下文两个互不重叠的严格 F25D 窗口，不枚举其他倍率、不增加第三窗口。
- 通过：两个窗口的 trend 费后收益都必须严格高于低频 `1.0x`，且各自最大回撤相对 `1.0x` 恶化不超过 1 个百分点。
- 失败：任一窗口收益未严格提高、最大回撤恶化超过 1 个百分点、输入身份或 signals 不一致，立即关闭“低频后放大仓位”假设；不得换倍率补跑。

## 通过与关闭标准

本卡在运行前没有量化“业务最小差距”，因此不得在看到结果后追认一个数值阈值并宣称正式通过。方向性证据至少要求两个互不重叠、完整且同源的 paired F25D 窗口同时满足：

1. `trend` candidate 的费后净收益与最大回撤方向不劣，并能由成交、买卖单、现金占比和拒单路径共同解释；不能只看累计收益。
2. `signals_unchanged=true`、输入 digest 一致、计划覆盖完整、provenance 校验通过，无新增资金/订单契约错误。
3. 结果只允许支持“继续研究减少坏入场”，不自动证明系统能够识别确定性机会，也不自动进入正式主链。

关闭条件：trend 在两个新窗口明显劣于 baseline；最大回撤或尾部损失恶化；输入身份、费用、T+1、账户或计划覆盖不一致；或发现实验实际改变了 selector/RL signals。正式采用还需另行预注册可量化的业务门槛、近期反弹漏失约束和独立部署验收。

## 实施边界

研究运行时曾复用 `zservices/trading/production_aligned_replay_service.py` 的隔离研究车道。节流后处理只删除研究计划中的非允许周买单，保留计划层卖出/减仓和同日全部买单；candidate 账户因入场变化而产生的持仓差异、卖出拒单和成交差异单独报告，未表述为“卖出逻辑保持不变”。研究完成后，专属订单过滤、baseline 复制、CLI 参数和专属契约已退出稳定代码；历史产物不得复用为新请求，也不得作为 RL seed1/seed2、selector OOS 或 registry 晋级证据。

## 严格 F25D 窗口一（2026-07-10 至 2026-08-14）

- candidate report：`runtime_data/production_aligned_replay_last__research_frequency_trend_weekly_v1_20260816_window1_candidate_v7.json`；request fingerprint `06d456c827dea07b`。
- baseline report/plan 内容摘要分别为 `a7d9b7c55a37cc06` / `d7f8c8ed722eb7a3`；selector/account seed 摘要分别为 `fcd3aa9899d52f95` / `89abc4656722365d`。26/26 计划覆盖，完整 paired identity、fairness 和 provenance 均为 `ok`。
- 四席 signals 逐日一致，signal digest mismatch 为 0；`stable`、`opportunistic`、`explorer` 的收益、订单和账户轨迹完全不变。
- `trend` baseline 费后收益 `-5.5027%`、最大回撤 `-10.2323%`、61 笔成交、平均现金占比 `45.72%`；candidate 为 `+4.4159%`、`-3.2204%`、21 笔成交、平均现金占比 `82.88%`。candidate 抑制 24 笔计划买单，并有 17 笔原样保留的卖单因未建立对应持仓而被拒绝。
- 四席等权组合费后收益由 `+0.3685%` 变为 `+2.8482%`，最大回撤由 `-4.8880%` 变为 `-3.0329%`。

## 严格 F25D 窗口二（2026-06-01 至 2026-07-07）

- candidate report：`runtime_data/production_aligned_replay_last__research_frequency_trend_weekly_v1_20260816_window2_candidate_v6.json`；request fingerprint `94e42e486a7c11bd`。
- baseline report/plan 内容摘要分别为 `2c34c641d5b2dbda` / `2eb667530423cf31`；selector/account seed 摘要分别为 `b3728f71644cae45` / `29280da4853aa2a9`。26/26 计划覆盖，完整 paired identity、fairness 和 provenance 均为 `ok`；canonical `runtime_data/stock_selection_history` 未被写入。
- 四席 signals 逐日一致，signal digest mismatch 为 0；`stable`、`opportunistic`、`explorer` 的收益、订单和账户轨迹完全不变。
- `trend` baseline 费后收益 `-7.1519%`、最大回撤 `-22.9004%`、53 笔成交、平均现金占比 `39.96%`；candidate 为 `+0.0808%`、`-3.6448%`、18 笔成交、平均现金占比 `79.88%`。candidate 抑制 21 笔计划买单，并有 15 笔原样保留的卖单因未建立对应持仓而被拒绝。
- 四席等权组合费后收益由 `-7.9501%` 变为 `-6.1419%`，最大回撤由 `-11.1738%` 变为 `-7.2020%`。

## 评估口径修复（2026-08-16）

- baseline report 现在必须与 candidate 的日期、trader 集合、horizons、replay/window/alignment、equal-seat、account contract、账户/席位排序语义、selector/account digest、target source 和 effective plan root 完整一致。
- baseline report 与 baseline plan 的内容摘要进入 candidate request fingerprint；复制前后再次校验 plan 摘要，防止报告复用错窗或计划在回放中被改写。
- baseline 与 candidate 位于同一父目录下的兄弟目录是允许的；服务只在实际 fingerprint candidate root 上做重叠检查。窗口末日若没有可验证 T+1 执行日，不伪造执行周；缺失 incumbent identity contract 时保留诊断结果但禁止替换依据。
- 计划文件缺少 `evaluation_target_source` 或混用 `formal_current` / `policy_raw_seat_local` 时拒绝；旧的 26 日含 preroll、非严格 F25D 或 provenance 不完整数值全部降级为历史排查背景，不再作为本卡结论。

## 低频后买单放大 2 倍结果（关闭）

- 严格窗口一 `2026-07-10..2026-08-14` 已完成：report 为 `runtime_data/production_aligned_replay_last__research_frequency_trend_weekly_v1_20260816_window1_multiplier2.json`，request fingerprint 为 `4ce589f91c6fd7a2`；26/26 计划覆盖，identity、fairness、baseline provenance 和有效 25d 证据均为 `ok`。
- trend 低频 `1.0x` 为费后收益 `+4.4159%`、最大回撤 `-3.2204%`、21 笔成交、平均现金占比 `82.88%`、17 笔拒单；`2.0x` 为 `+27.0661%`、`-9.7647%`、12 笔成交、平均现金占比 `26.74%`、26 笔拒单，并出现 4 笔现金不足拒单和 3 笔现金约束部分成交。
- 收益提高，但最大回撤恶化约 `6.54` 个百分点，超过预注册的 `1` 个百分点上限，因此本假设失败并关闭。按停止规则不运行窗口二、不测试其他倍率、不改名补跑。
- stable、opportunistic、explorer 的收益、回撤、成交和现金轨迹在 `1.0x/2.0x` 间保持不变；差异只来自 trend 保留买单数量放大。该结果说明提高市场暴露能放大该窗口收益与风险，不能证明确定性选股或形成正式仓位参数。
- 为避免失败实验永久膨胀稳定 replay 服务，临时 `buy_quantity_multiplier` 执行分支在结果固化后已删除；正式契约与长期 CLI 不提供该参数。历史 request/report 仅用于本卡审计，不得复用或扩展。

## 买单后验归因与固定周频关闭（2026-08-16）

- 数据截止日为 `2026-08-14`。以 baseline 计划买单为事件，按 candidate 是否保留分组；入场价为 T+1 原始开盘价乘当日复权因子，退出价为第 1/3/5/10 个持有交易日收盘价乘对应复权因子，统一扣除双边费用 `0.064%`。只统计在截止日前已成熟的事件，不对未成熟买单填充未来收益。
- 两窗合并后，保留组共 22 笔、抑制组共 45 笔。保留组 1/3 日费后均值为 `+1.1714% / +0.8892%`，抑制组为 `-0.1400% / +0.5920%`；但 5/10 日保留组降至 `-4.8305% / -7.6072%`，抑制组为 `+1.0004% / +5.5707%`。价值加权结果方向相同：保留组 5/10 日为 `-4.6803% / -5.5419%`，抑制组为 `+0.7940% / +4.6625%`。
- 方向未跨窗稳定。窗口一保留组在 5/10 日均值为 `-4.9554% / -5.2039%`，抑制组为 `-1.0626% / +1.5402%`；窗口二保留组为 `-4.7473% / -8.8088%`，抑制组为 `+2.8669% / +7.8739%`。窗口一受数据截止影响，5/10 日成熟样本分别只有保留 8/6 笔、抑制 19/12 笔，因此不把精确差值包装成稳定参数，但反例已足以否定“首次买入长期更优”。
- 固定周频改善 replay 收益的可支持解释是：少买、保持更多现金、阻止周内连续加仓，并改变后续持仓和卖单可执行路径。它不是 selector 质量提升，也不是 RL 已学会事前识别高胜率机会。
- 风险应对：关闭 `weekly_buy_day_throttle_v1` 和所有倍率扩展，不外推其他 trader，不进入资金/订单/仓位主链；稳定代码只保留通用轨迹能力，非空 `research_experiment_flags` 在没有新注册实验时 fail-closed。

## 最终判断

- 固定“每周第一次买入”假设已关闭；不支持固定“每周一次、每月四次”，不支持外推其他 trader，也不支持任何倍率放大单笔仓位。
- “减少坏入场”仍有业务价值，但下一步必须研究 point-in-time 可知的市场、板块、资金和个股质量事实，而不是用日历频率代替机会识别。新方向必须先做冻结历史特征的只读归因，再预注册一个职责内变量；不得复活本实验或新增第二套订单过滤链。
- 本研究形成的可复用证据是：交易次数下降本身不等于确定性提升；评价低频策略必须同时比较暴露、现金、买单后验、尾部、持仓路径和反弹漏失，不能只看组合累计收益与回撤。
