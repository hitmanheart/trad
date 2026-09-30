# Trend PIT 逐日候选投影 Seed1

## 目标

这是现有 `trend` RL 主链的单变量正式 challenger。它只验证同一训练链 stage2 使用 point-in-time selector 逐日排名后，能否提高训练与 serving 的候选投影一致性；不改变 observation、reward、动作空间、账户或下游订单主链。

## 冻结设计

- Incumbent 取值：`episode_static_v1`。
- Candidate 取值：`selector_daily_held_first_v1`。
- stage1 保持固定候选槽位；stage2 先保留持仓，再按每个决策日通过血缘校验的 PIT selector 排名补齐空槽。
- 正式 schedule：`config/training_schedule_trend_pit_daily_union_seed1_20260817.json`。
- selector 输入：显式冻结 `2026-08-14` current-selector 快照和匹配的 selector 版本。
- policy RAW：同一冻结 incumbent、20 万元 equal-seat、四席各 5 万元、相同费用/滑点、T+1 和连续 25 个交易日窗口。

## 发布边界

seed1 只能生成 challenger，禁止写 registry 或 serving。训练诊断和 smoke 结果不是盈利证据。只有 seed1 的 paired policy RAW 严格胜出才允许启动独立 seed2；两个 seed 都必须严格胜过同一冻结 incumbent，才允许 registry 原子发布，否则关闭假设并保留 incumbent。

本实验不恢复固定周频、买单倍率，不把 formal-current 当成模型证据，也不新增第二训练或交易主链。`formal`、`temporal` 和 `rolling20` 诊断不得覆盖有效的 policy RAW 裁决。

## 验收留痕

最终回执必须包含 requested/effective policy、PIT 日期与血缘覆盖、候选并集、incumbent 身份、selector/account digest、policy RAW 状态、费后收益差值和 registry/serving 写入状态。任何身份缺失或混用都必须 fail-closed。

## 实际执行与契约修复

- smoke run `rl_trend_20260817_060008_7318` 只验证了 PIT 接线、候选并集和数值稳定，`policy RAW=not_run`，未作为盈利证据。
- formal seed1 run `rl_trend_20260817_061859_7432` 使用 seed `15401` 完成 `400000 + 160000` timesteps；requested/effective policy 均为 `selector_daily_held_first_v1`，25 个 stage2 决策日 PIT 血缘完整，候选并集为 226 只，未丢弃不可用股票。
- 首次 policy RAW sidecar 因请求同时包含团队目标 `default` 和 `equal_seat` 而 fail-closed，错误为 `default_team_target_requires_production_allocation`。这不是收益失败。修复只把 sidecar `trader_types` 收窄为四个命名席位，保留底层 replay 对 `default + equal_seat` 的拒绝护栏；未改变模型、selector、行情、账户、费用、执行语义或正式消费者。
- 修复后在 `policy_raw_compare/recheck_20260817_default_exclusion_v1/` 建立独立 recheck，保留原失败 sidecar，不覆盖历史证据，也不重训 seed1。

## 最终裁决

- recheck 状态：`ready`；主指标：`profitability_after_fee`；winner：`incumbent`。
- challenger 费后 RAW 收益：`-0.0635799260`；冻结 incumbent：`-0.0550271380`；challenger 落后 `-0.0085527880`，即约 0.8553 个百分点。
- challenger 最大回撤：`-0.1513425760`；incumbent：`-0.1023229617`；challenger 同时恶化约 4.9020 个百分点。
- paired selector digest、账户 seed digest、`policy_raw_equal_seat_200k_four_50k_v1` 和连续 25 日账户证据均为 `ok`，因此该结果可用于本实验裁决。
- 结论：关闭“`trend` stage2 改为逐日 PIT selector 排名并持仓优先，可改善同窗 policy RAW”假设。seed2 `15402` 按门禁跳过，不补第三 seed，不调整门槛，不改名重跑。
- 正式 registry 未写入，正式 `trend` incumbent 保持 `trader_rl_trend_2026-08-04_rl_trend_20260807_104525_15224`。本结论只否定该单变量机制，不否定 RL 或 selector 整体；近期 selector 周度质量证据不足仍是独立数据缺口。

## 失败归因与停止条件

- challenger 最终 NAV 为 `46821.0037`，incumbent 为 `47248.6431`，差额 `-427.6394` 元。两侧平均实际股票暴露几乎一致，分别为 `54.2102%` 与 `54.2803%`；因此失败不是由 challenger 持续更高或更低的平均仓位造成。
- challenger 总成交额比 incumbent 高 `33163.64` 元，佣金多 `3.9794` 元，报告绝对滑点多 `6.66` 元；费用与滑点差合计 `10.6394` 元，只占最终 NAV 差额约 `2.49%`，不能解释主损失。
- 路径差异高度集中：`2026-07-21` challenger 一度落后 `6459.5925` 元；其后追回并在 `2026-08-12` 反超 `1597.3216` 元，最终两日又回吐。`2026-07-20` challenger 接近满仓而 incumbent 空仓，次日 challenger 空仓而 incumbent 股票暴露约 `85.44%`，两日相对损失合计约 `6557.82` 元。
- 两侧共涉及 50 只股票，仅 7 只重合；主要负向差异来自个股替换与进出场时点。challenger 独有的 `600488.SH` 贡献约 `-3287.25` 元，且 `2026-07-20` 卖单被涨跌停限制拒绝、次日才成交；incumbent 独有的 `600664.SH` 盈利约 `2185.91` 元。challenger 另有 3 笔拒单和 3 笔现金约束部分成交，incumbent 61 笔订单全部成交。拒单是损失放大器，但缺少反事实成交价，不能把全部个股损失归因于拒单。
- 换槽频率同样很高：challenger 在 `24/25` 个交易日发生 EOD 持仓集合变化，incumbent 为 `21/25`；两侧中位持有期都只有 1 个交易日。现有证据只支持“逐日候选替换改变了个股与暴露路径，并在本窗放大尾部风险”，尚不能支持某一个更细参数或阈值必然改善收益。
- `policy_raw_fairness_qualification.status=ok` 且 `can_be_used_for_model_promotion=true`；结果中的 temporal overlap 只按正式契约作为 diagnostic，不得撤销本次 RAW 失败裁决，也不得在未来否决 RAW 胜者。
- 停止条件：不围绕 `600488.SH`、单日暴露翻转或换槽频率直接改 reward、仓位、门禁或订单逻辑，不启动同方向 seed2/第三 seed。下一步只允许先做跨历史窗口的只读抽样，判断“候选替换后首日暴露翻转或受限成交导致尾部损失”是否重复；只有形成 trader 职责内、单变量、可反证的机制假设后，才预注册下一实验。

## 跨历史轨迹复核

- 全仓库 205 个 trend trajectory 文件形成 41 个同根 pair。按窗口、资金、成本模型、逐日收益、组合、成交、订单和执行诊断做内容去重后，严格主样本为 31 组 `policy_raw_order_based_v1 + named_seat + 双方 50000 元 + 同窗 25 日 + ready` pair；它们只覆盖 4 个高度重叠窗口、35 个交易日。旧 `formal_current_order_based_v1` 不混入主结论。
- challenger 平均股票暴露为 `67.54%`，incumbent 为 `51.88%`；平均绝对暴露差 `32.36` 个百分点，单 pair 峰值差均值 `83.35` 个百分点。平均费用差仅 `+25.14` 元/25 日，不支持把主要损失归因于费用。
- 以相邻日双方暴露差从不低于 `+50` 个百分点翻到不高于 `-50` 个百分点或反向变化定义极端翻转：有翻转 10/31 组，最终相对收益均值 `-9.49%`；无翻转 21/31 组，均值 `-2.63%`。但有翻转组仍有 3 组最终领先，无翻转组仍有 11 组最终落后，所以翻转既非充分条件，也非必要条件。
- `2026-07-20 -> 2026-07-21` 的严格双向暴露翻转在两个产物中出现，但两个窗口高度重叠且对应同一市场事件；它只支持“该事件上的尾部损失模式可复现”，不构成跨独立市场阶段证据，也不能据此修改 reward、仓位或执行规则。
- 描述性统计中，暴露差、拒单差和 partial fill 差与相对损失同向，但模型代际、市场日期和执行异常相互混杂。当前只支持“RL 动作/暴露路径与执行约束存在值得继续拆分的交互”，不支持 selector、费用、Team Gate 或正式风控的因果归因。

## 训练样本独立性复核

- 四席 episode 均从同一时间起点重复有限行情路径，没有随机时间起点的实际采样证据。`episode_static_v1` 的随机 8 股提供部分横截面变化，但 manifest 未记录实际抽样组合，不能据此证明独立轨迹数。
- 按 `timesteps x 8 槽 / 唯一(股票, 日期转移)` 估算路径复用，stable 的 stage1/stage2 约为 `142.9x/640x`，trend 为 `182.1x/500x`，opportunistic 不低于 `2702.7x/3200x`，explorer 为 `5555.6x/6400x`。该倍率只描述行情样本重复消费，不等同于统计有效样本量。
- 当前 holdout 只是 stage1 股票切分，不是时间 OOS；其中 stable 有 2/48 只名义 holdout 进入 stage2，trend 为 51/51，opportunistic 为 2/4，explorer 为 4/4。因此 trend/explorer 的训练内 eval 不能称为独立股票泛化，四席也都没有独立市场阶段证据。
- opportunistic 的 stage1 16 股来自冻结 Top20 按 `holdout_ratio=0.2` 拆出的训练部分，stage2 的 291 股来自 25 个决策日逐日 PIT TopK 有序并集；两侧均完整加载，`max_broad_symbols=240` 只是上限。因此 `16/291` 本身不是加载 bug，也不能单凭数量差认定课程设计失配。真正的独立性问题是 4 只 stage1 holdout 中有 2 只进入 stage2，且有限时间路径被高频重复消费。

## 风险应对与下一步

- 维持本实验关闭，不启动 seed2、不补第三 seed、不更换名称重跑；registry、serving、资金、订单和仓位主链保持不变。
- opportunistic 最新严格同窗 RAW 为 `+8.6020%`，但 MDD 为 `-14.8222%`、最差单日约 `-7.33%`；同窗现金为 `0%`、沪深300为 `-0.6283%`。另两个高度重叠窗口分别出现 `-16.4805%` 与 `+9.8689%`，且账户起点和计划路径不完全一致，说明结果路径敏感，不能称为跨市场阶段稳定盈利。
- opportunistic 的近同窗 RL 已选股票固定持有 H5 为 `-7.9180%`，较早同类窗口为 `-10.0374%`；它们支持关闭“固定 H5 或机械延长持有即可改善”的方向，但日期重叠且模型/selector 身份不同，不能据此归因 selector 或 RL。oracle 机会边界只作损失定位，不作为可执行基线。
- 历史记录（按 2026-08-17 当时口径）：在获得不进入任何训练阶段的股票留出或时间留出证据前，不预注册新的 RL 长训。现有动态 task-aligned eval 继续只作训练内诊断，不能把 stage1 `holdout_symbols` 包装成两阶段独立 OOS。现行规则已改为：fair25d 仅作适应性诊断，正式冠军裁决需要训练截止日之后的 paired policy RAW OOS。
- “降低相邻日极端暴露反向切换”目前只是待验证机制，不是参数建议。只有在不重叠市场窗口复现、排除 selector 和执行层混杂、确认属于 RL 动态决策职责后，才允许定义一个单变量 challenger。
- 独立 holdout 若需要进入正式评估，将改变模型评估契约，必须另行完成影响面、回滚、文档和测试设计并取得确认；不得在本研究卡中静默实现第二套评估链。

## 历史多轨迹覆盖审计与关闭

- canonical `runtime_data/stock_selection_history` 有 715 个日期快照；按交易日历核验，`2023-09-01～2026-08-14` 的 714 个开市日无缺日，但四席都能按现行 stage2 契约闭合 selector、席位模型、label、manifest 和 dataset cutoff 的共同连续区间仅为 `2026-05-20～2026-08-14`，共 62 个交易日。
- 该 62 日最多可拆成两段互不重叠的 25 个 selector 决策日，但每段还需要 20 日 observation warm-up；两段完整行情包络仍重叠约 20 个交易日，不能视为两个独立市场阶段。
- `2026-05-20～2026-07-02` 快照引用的四席历史 selector 模型文件已不存在。排名快照和 manifest 可审计，但不能由原模型物理重放；模型文件完整的连续区间仅为 `2026-07-03～2026-08-14`，共 31 个交易日，只够一条 25 日轨迹。
- 可用区间内未发现 dataset cutoff 晚于决策日，9 段正式 selector 版本变化属于 PIT 历史演进；允许的 `v2_float_aligned / selector_score_return_blend_v1` schema 未出现同日四席混用。该结果排除了明显未来泄漏，但没有补足独立轨迹。
- 裁决：关闭“现在新增 dynamic stage2 多历史轨迹训练可提升市场阶段覆盖”的实施方向，不新增训练代码，不启动 smoke、seed1 或 replay。当前缺口是历史独立性与物理产物完整性，不是 timesteps 或 PPO 参数不足。
- 重新开放条件：至少存在两条各含 25 个 action、计入 20 日 warm-up 后行情包络仍互不重叠的轨迹；每一天的快照、允许 schema、对齐 scores、候选数量、selector/模型/label/manifest/cutoff 血缘和原模型文件都完整，且无需同时修改 reward、PPO、timesteps、stage1、评估门禁或 serving。

## selector 排名与 held 行为只读复核

- 同源 current-incumbents policy RAW fair25d 的 25 个状态日共得到 1,916 条 selector 候选和 800 条 RL active-slot 信号；selector rank / score 与次日 `T+1 open -> close` 收益的 Spearman 约为 `+0.0011 / +0.0015`，与 RL 目标仓位的 Spearman 约为 `+0.060 / +0.027`。当前窗口不支持新增 selector rank、score 或固定 TopN observation，也不支持按排名过滤候选。
- 100 个“日期 x 席位”投影均满足 held-first，未发现顺序、重复、缺失或单日候选被 serving 上限截断；跨日 226 只只是 dynamic stage2 行情加载并集，每日 PIT 榜仍为 20 只，不能据此宣称 train-serving 候选范围漂移。
- explorer 的 54 个 held 动作按 RAW `target-current` 重算后为 30 次增仓、4 次减仓、20 次清仓；13 个浮亏增仓意图只有 1 次形成实际买单，且 stable/trend 存在同类反例。该证据否定“explorer 普遍死扛”及全局 held 惩罚，不支持重开 holding-age、dynamic stage2 或新 reward 长训。
- 复核同时发现 policy RAW 适配器此前改写 `target_position` 后沿用预算后旧 `delta_target_position`，会污染 UI 与 held-action 归因，但订单和收益回放只读取重建后的 `target_position`，不受该诊断字段影响。现已在既有适配边界按 RAW 席位目标、当前仓位和账户缩放同源重算 `target_position / current_position / delta_target_position`；不改变模型、selector、订单、资金、仓位、晋级门禁或历史产物。
