# 文件路径：fix-celue-1.md
# 文件名：fix-celue-1.md
# 文件职责：沉淀 2024-2026 oracle-first 只读马后炮研究，并作为当前总入口，收口选股、downstream、持股修题的统一优先级与实施入口。

# 2024-2026 oracle-first 选股与持股研究

## 结论小结（北京时间 2026-05-19 22:01）

使用提醒：

- 新人 / 新 AI 先看本文 `0.6.1 总工作项状态台账`，再按该行的“所属文档 / 入口”决定是否进入 `fix-jiaqiang-1 / fix-jiaqiang-2`；
- 不要先从子文档挑 lane 开工；子文档阶段完成后，也必须先回写本文总表。

1. 本文当前唯一主线已经收口为：**`oracle-first + 正式 4 档 + 先修选股主矛盾`**。
2. 当前最重要的高置信结论不是“统一止盈止损怎么改”，而是：
   - **系统主要损失先发生在上游选股**
   - **四个 trader 都是上游高优先修题对象**
   - 其中：
     - `opportunistic / explorer` 的候选池漏失尤其重
     - `stable / trend` 除了送池不足，排序问题也明显
3. 当前最该执行的优先级已经明确：
   - **第一优先：选股主矛盾修题**
     - `opportunistic / explorer` 先看 `candidate_generation` 候选池质量
     - `stable / trend` 先看 `selector / ranking` 承接失败
   - **第二优先：其余选股残差**
   - **第三优先：分 trader / 分状态处理 downstream**
   - **第四优先：holding / reward / 卖点节奏**
4. 当前必须防止一种误读：
   - **`explorer` 已有正式 current 落地（按正式调度 / 运行口径计的 `v5+50`）**
   - **`opportunistic` 当前 registry/selector formal current 已在生产；这轮 `candidate_generation per_trader` 上游补强也已于 `2026-05-21` 并入 formal current**
   - `opportunistic` 当前完成的是：
     - 前段“配置字段假生效”机制修正
     - challenger / forward compare / holding 只读研究收口
   - 当前还没完成的是：
     - 基于正式 4 档的分状态收口
     - 与持有 / reward 的闭环验证
5. 当前 downstream 不能按“整体过保守”去处理，而应收口为：
   - `trend / opportunistic`：
     - `strong / normal` 下优先研究减弱保护或放权
   - `stable`：
     - 主要是 `extreme_risk` 下保护过重，不宜全局放松
   - `explorer`：
     - 多数状态下 formal 并不是拖累，不能简单跟着放权
6. `held / holding` 当前仍不是第一主矛盾：
   - 继续保留研究和只读证据价值
   - 但不应抢在上游选股和 downstream 分层修题之前
7. 项目正式市场状态只认：
   - `strong / normal / short_risk / extreme_risk`
   - 来源：`market_index_risk_facts -> position_cap_4_state_read`
   - 本文早期出现的 `普涨主升 / 指数偏强但分化 / 震荡轮动 / 退潮防守`，当前只保留为**历史探索标签/复盘语言**，不再作为本文主线结论。
8. 后文若和本结论小结冲突，以这里和 `14.* / 20.* / 21.*` 的最新结论为准。

## 0. 当前主线读法

为了防止本文越写越大后前后打架，先把当前唯一主线固定下来：

1. **研究主轴**
   - 用 `oracle-first` 找历史最强票
   - 不再以“现有 trader 已选股票”为研究起点

2. **市场状态主轴**
   - 只认项目正式 4 档：
     - `strong`
     - `normal`
     - `short_risk`
     - `extreme_risk`

3. **修题主轴**
   - 先看：
     - 强票有没有进候选池
     - 进池后有没有排上来
   - 再看：
     - 命中后是否卖早

4. **当前最该修的 trader 读法**
   - 四个 trader 都先修上游
   - 其中：
     - `opportunistic / explorer`：先看候选池漏失
     - `stable / trend`：先看候选池 + 排序双问题
   - 不再保留“只有 `opportunistic / explorer` 在前面”的旧排序

5. **本文内部优先级**
   - 当前最该看的章节：
     - `14.*`
     - `16.*`
     - `17.*`
     - `18.*`
     - `19.*`
     - `20.*`
     - `21.*`
   - `3~13` 更多保留为早期探索、分散周样本与收口过程记录

### 0.1 当前执行摘要

如果后面不想读长文，只按当前最高优先级执行，直接看这一节即可。

#### 当前唯一有效优先级

1. **第一优先：`candidate_generation / selector` 上游送池**
   - 四个 trader 都先修
   - 尤其：
     - `opportunistic / explorer` 的候选池漏失
     - `stable / trend` 的利润保留型强票 / 真趋势票漏检
2. **第二优先：`selector` 排序**
   - 尤其：
     - `stable`
     - `trend`
   - `opportunistic / explorer` 也要看，但不是它们当前第一矛盾
3. **第三优先：分 trader / 分状态处理 `downstream`**
   - `trend / opportunistic`：
     - `strong / normal` 下优先研究减弱
   - `stable`：
     - 主要关注 `extreme_risk` 下是否压得过重
   - `explorer`：
     - 不建议简单视为 downstream 受害者
4. **第四优先：`holding / reward / 卖点节奏`**
   - 暂时不抢主优先级

#### 当前最该修的 trader

1. `stable / trend`
   - 重点：
     - `stable`：利润保留型强票、续航质量
     - `trend`：真趋势延续、假突破过滤
   - 原因：
     - 这两条线当前仍是未实施状态，且都在 `candidate_generation / selector` 第一优先层
2. `opportunistic`
   - 重点：
     - 量能爆发
     - 右侧确认
     - 真爆发 vs 假爆发
   - 当前状态：
     - 机制层“新字段假生效”已修完
     - 已有 challenger / forward compare / holding 只读证据
     - 但当前**还不是正式 current promote 完成**
     - 下一步回到真正的送池质量补强，并补正式 4 档状态切片
3. `explorer`
   - 重点：
     - 修复成功
     - 回踩质量
     - 二次确认
   - 当前状态：
     - 正式 current 已切到 `v5+50`
     - 剩余只保留 `50/60` 影子稳定性观察与上下文门控，不再回到第一主线长跑

#### 当前最不该做的事

1. 不要先把主要精力放到统一止盈止损
2. 不要把上游漏票问题甩给 `RL / reward`
3. 不要把 `explorer` 简化成“被 downstream 压坏”
4. 不要把临时研究标签升格成正式状态机
5. 不要把未来路径统计字段直接当正式实时特征

### 0.2 已降级读法

下面这些内容仍保留在文档里，但当前只作历史对照、探索记录或复盘语言，不再作为本文主线结论：

1. **临时研究标签**
   - `普涨主升`
   - `指数偏强但分化`
   - `震荡轮动`
   - `退潮防守`
   - 当前只保留为早期探索标签，不进入正式主线

2. **分散周样本阶段的持有比较**
   - `3~13` 里基于分散周和临时标签的 `hold_20 / hold_10 / hold_5` 比较
   - 当前只保留作历史探索记录

3. **早期“下一步建议”**
   - `13.*` 只作阶段记录
   - 当前正式下一步，以 `0.1 / 20.10 / 21.7` 为准

### 0.3 当前唯一有效的修题顺序

为了避免后文不同阶段留下多套优先级，当前统一只认这一版：

1. **先修上游送池**
2. **再修 selector 排序**
3. **再按 trader / 状态处理 downstream**
4. **最后才补 holding / reward / 卖点节奏**

后文若再次出现“第一优先 / 第二优先 / 第三优先”之类表述，默认都是这套顺序的展开版，而不是另一套独立结论。

#### 0.3.1 当前阶段与禁止跳转

为了防止实施时把“后续准备动作”误读成“现在就该开工”，当前阶段再固定成一句话：

- **第 1~3 阶段的主线目标已基本收口；当前已完成第 4 阶段 `RL / reward + RL model gate` 的统一正式重训，主线临时转入“训练后结果解释、门禁/风格一致性复核、是否需要下一张最小修订卡”的只读收口。**

补一条最新执行解释（北京时间 2026-05-27）：

- 当前这句里的“只读收口”，已经进一步收窄为：
  1. `RL model gate` 正式代码事实与旧训练留痕拆开；
  2. 确认 `trend / explorer` 现代码 replay 已可过门，不再把它们继续当作 gate 主矛盾；
  3. 把主问题切换为：
     - `reward / gate` 错位；
     - `max_drawdown` 是否应进入训练一阶目标；
     - `stable / opportunistic` 为什么在统一重训后仍没有把主窗口学强。

这句话展开后只允许这样理解：

1. **第 1 阶段：上游送池主线，已基本收口**
   - `opportunistic` 的 `candidate_generation per_trader` 补强已并入 formal current
   - `explorer formal current = v5+50` 已按正式调度 / 运行口径生效
   - `stable` 已完成“candidate model + override off”切换，不再依赖 runtime override
2. **第 2 阶段：selector 排序主线，已基本收口**
   - `trend selector-scope targeted adopt` 已正式落地
   - `stable / trend` 当前剩余主要是运行观察、解释层留痕、SSOT/契约收口，不再阻塞进入第 3 阶段
3. **当前主实施线**
   - `fix-jiaqiang-2` 的统一正式重训结果复盘
   - `RL model gate / reward / trader 风格` 的一致性复核
4. **当前可并行但不应抢主线的工作**
   - `downstream` residual 的冻结维护
   - `style_fit shadow`、解释层留痕、用途边界这类 SSOT / 契约收口
5. **当前明确不能误读成已开工正式实施的工作**
   - 不应因为这轮 `4 trader` 都未晋级，就立刻再开下一轮重训
   - 不应回头把 `downstream` 第三阶段 residual 重新膨胀成主实施线
   - 不应为了追求完美，再回头扩 selector 新实验当主线
   - 旧 `candidate A(held_days>=5...)` 的长跑验证

人话：

- 现在不是“回到阶段三继续补小卡”，因为阶段三主卡已经基本收口；
- 也不是“马上再训一次看看”，因为这轮 `1000K+250K` 统一正式重训已经把新问题暴露出来了；
- 当前该做的是**先拆清楚：哪些是模型真没变强，哪些是门禁偏紧，哪些是 reward / 风格 /主窗口仍不一致。**

### 0.4 当前可执行总表

这一节把后文 `16~21` 的重复建议压成一张当前可执行总表。

只要后文继续调研，优先更新这里，而不是再新增一套平行优先级。

| trader | 当前主问题 | 当前最优先动作 | 所属层 | 证据等级 | 当前是否可直接推进 |
|---|---|---|---|---|---|
| `opportunistic` | 大量最强爆发票没进候选池；命中后也常未被当核心票 | 把量能爆发、右侧确认、真爆发 vs 假爆发前置到送池偏好 | `candidate_generation / selector` | 高 | 是 |
| `explorer` | 高质量修复票没稳定进候选池；高波动乱试与真修复混在一起 | 把修复成功、回踩质量、二次确认前置到送池偏好 | `candidate_generation / selector` | 高 | 是 |
| `stable` | 利润保留型强票送池不足；进池后排序仍弱 | 强化利润保留型强票识别，减少“看着稳但拿不住”的票，并补排序修正 | `candidate_generation / selector + selector 排序` | 高 | 是 |
| `trend` | 真趋势延续票送池和排序都不够强 | 强化趋势保留，过滤假突破和拥挤末端假趋势 | `candidate_generation / selector + selector 排序` | 高 | 是 |
| `trend / opportunistic` | `strong / normal` 下 formal final target 持续压低 RL/raw 表达 | 按 trader / 状态研究减弱 downstream 保护，不做全局放权 | `downstream / team_gate / final target` | 中高 | 是，先研究后实施 |
| `stable` | `extreme_risk` 下保护显著偏重，其他状态不宜一刀切放松 | 只评估弱市保护是否压得过头，不做全局放权 | `downstream / final target` | 中高 | 是，限弱市评估 |
| `explorer` | 多数状态下 formal 并不是拖累，不能简单归因 downstream 压制 | 保守处理 downstream，优先继续看上游与执行约束 | `downstream / execution` | 中高 | 否，不建议贸然放松 |
| `held / holding` | 当前证据仍不足以升为第一主线 | 先做持有链归因，再决定 reward / held 修题 | `holding / reward` | 中 | 否，先补证据 |
| 全系统 | 文档/元数据可能误导后续修题 | 核对并修正 `feature_scope_signature_by_trader` 等解释层留痕 | `元数据 / 文档 / 读板` | 高 | 是 |

#### 当前统一读法

1. **真正先动手的，是四个 trader 的上游选股**
2. **downstream 要分 trader / 分状态处理，不能全局一刀切**
3. **`holding / reward` 仍重要，但当前排在上游和 downstream 分层之后**
4. **元数据和文档口径必须尽快对齐**
   - 否则后续修题容易基于错误解释做错误判断

### 0.5 本文最短阅读路径

如果现在只想抓当前可执行结论，按下面顺序读就够了：

1. `0.*`
2. `14.*`
3. `20.*`
4. `21.*`
5. `16.* / 18.* / 19.*`

说明：

- `17.*` 保留作防遗忘任务映射表；
- `3~13` 保留作早期探索归档与证据追溯；
- 若不同章节之间出现表述重复或轻微口径差异，以 `0.*` 为总入口。

### 0.6 当前实施任务单（最短工程版）

如果后续要从文档进入工程动作，当前只建议按这 8 项推进。

补充当前读法：

- 从**剩余未落地实现**看，`stable / trend` 应先于继续扩大 `explorer` 研究；
- `explorer` 仍保留在任务单里，是为了记录“正式 current 已落地、后续只做影子稳定观察”的边界，不是让后续重新回到它当第一主线。

这里统一用同一口径写清楚：

- **先补什么**：当前最值得先落的改动点
- **先验证什么**：进入实现前必须先做的 paired / shadow / 只读对照
- **暂不做什么**：当前明确先不要跳过去做的事

1. **`opportunistic` 上游送池补强（当前进行中）**
   - 先补什么：
     - 强化 `amount_ratio_10v10 / volume_ratio_10d / volume_ratio_10v10 / energy_confirm_uptrend`
     - 补右侧确认
     - 降低假爆发、高波动但非真主升样本权重
   - 先验证什么：
     - 现有候选池是否仍漏掉历史最强爆发票
     - 补强后，`oracle top` 覆盖率、前排排序位置、`strong / normal` 与 `short_risk / extreme_risk` 分层命中率是否一起改善
   - 暂不做什么：
     - 不先改 `RL / reward`
     - 不先把“短持有纪律”当成第一修题点
2. **`explorer` 上游送池补强**
   - 先补什么：
     - 当前正式调度 / 运行链已经按 explorer-only `v5+50` 口径执行；后续只在 shadow 里继续收紧“修复确认 / 弱修复区门控”
     - 若继续补强，只允许围绕修复成功、缩量回踩质量、修复后二次放量确认
     - 继续使用现有结构/energy 代理逼近，不直接写“修复成功真值”
   - 先验证什么：
     - 上下文门控后，是否能同时做到：
       - 右侧顺风区少压利润
       - 弱修复区继续提升高质量修复覆盖率
   - 暂不做什么：
     - 不回头重做前段字段接线类工作
     - 不把 `explorer` 简化成 downstream 受害者
     - 不再继续做 `60` 挡位对照；`50` 已是固定正式口径
     - 不先做统一放权
     - 不与 reward / downstream 正式改动混做
3. **`stable` 上游送池 + 排序补强**
   - 先补什么：
     - 把“利润保留型强票”当成研究目标
     - 用当前可实时字段先逼近：
       - 结构质量
       - 回撤可控性
       - 续航质量代理
     - 当前优先考虑的 selector 代理方向：
     - `structure_pullback_quality`
     - `structure_distribution_risk_score`
     - `avg_amount_60d`
     - `volatility_20d` 的负向约束
     - 对“短中期走弱、只剩远期后验好看”的票做弱化
   - 本轮只读核对补充：
     - 当前不是“缺字段”主因。
     - `structure_pullback_quality / structure_distribution_risk_score` 已是正式 `LGBM v11.1` 共享特征。
     - `stable` 在正式 `LGBM v11.1` 里还已有 `relative_strength_20d / volume_ratio_10d` 个性因子。
     - 当前真正卡点是 `candidate_generation` 前段默认 role contract 与 current 配置仍偏窄，`stable` 真实前段主读法仍主要是 `float_mv_billion + avg_amount_60d + volatility_20d + return_20d`。
     - 因此下一步优先级不是新造数据源，而是把“利润保留型强票”代理字段明确下发到前段，并用 `used_fields` 做实现级验真。
   - 先验证什么：
     - 补强后是否能提高历史 oracle 强票的送池率与排序前置率
     - `strong / normal` 下是否明显改善，且不恶化 `extreme_risk`
   - 第一版最小前段 challenger 草案：
     - 目标：
       - 先把 `stable` 从“看起来稳”推向“利润更留得住”
       - 不追最热票，不把结构修复逻辑误用成右侧追涨逻辑
     - 第一版只建议启用这些前段字段：
       - `float_mv_billion`
       - `avg_amount_60d`
       - `volatility_20d`
       - `return_20d`
       - `structure_pullback_quality`
       - `structure_distribution_risk_score`
       - `relative_strength_20d`
       - `volume_ratio_10d`
     - 第一版先不建议放入：
       - `amount_ratio_10v10`
       - `volume_ratio_10v10`
       - `energy_confirm_uptrend`
       - `energy_stall_risk`
       - `quiet_pullback_quality`
     - 推荐第一版 `policy_weights` 候选读法：
       - `float_mv_billion: 0.80`
       - `avg_amount_60d: 0.35`
       - `volatility_20d: -1.10`
       - `return_20d: 0.10`
       - `structure_pullback_quality: 0.55`
       - `structure_distribution_risk_score: -0.50`
       - `relative_strength_20d: 0.18`
       - `volume_ratio_10d: 0.12`
     - 推荐第一版 gate：
       - 当 `return_20d <= 0`
       - 且 `relative_strength_20d <= 0`
       - 将 `structure_pullback_quality / volume_ratio_10d` 权重置零
       - 含义：对“短中期已经走弱，只剩后验远期好看”的票，不再让结构分硬顶进前排
     - 第一版先不加新的 hard threshold：
       - 先靠权重和 gate 拉开风格
       - 避免一开始靠过强阈值把样本削太薄
   - 第一版实施后必须先看：
       - `used_fields` 是否真实包含 `structure_pullback_quality / structure_distribution_risk_score / relative_strength_20d / volume_ratio_10d`
       - 历史 oracle 强票送池率是否提升
       - top20 前排是否减少“波动不大但后面留不住利润”的票
   - 2026-05-19 实现预检结论：
     - 已把第一版最小 challenger 挂入 runtime challenger。
     - Docker/app 只读预检已确认：
       - `used_fields` 稳定包含
         - `structure_pullback_quality`
         - `structure_distribution_risk_score`
         - `relative_strength_20d`
         - `volume_ratio_10d`
       - 候选前排确实发生变化，但 `top20` 平均仍有约 `17/20` 重合，说明当前属于“温和重排”，不是整套风格翻转。
     - 同一批 `2026` 样本日的低成本 `candidate_generation only` 预检里，`5d` 粗收益均值暂未表现出稳定正增益，因此：
       - 当前可以确认“字段真实生效、方向已进入实现层”
       - 但还不能据此认定“历史真钱质量已改善”
     - 当前产物：
       - `runtime_data/tmp/stable_candidate_generation_challenger_preflight_5d_20260519.json`
     - 因此下一步必须进入：
       - 使用历史日对应快照的更严格 compare
       - 不得直接 formal promote
   - 当前数据边界约束：
     - `stable` 这版 challenger 的核心增量，不只是 `relative_strength_20d / volume_ratio_10d`，还包含 `structure_pullback_quality / structure_distribution_risk_score`。
     - 但仓库里正式 `structure_intent_fullscope` 的稳定 history 自动刷新，是从 `2026-05-15` 才开始形成连续产物。
     - 这意味着：
       - 对 `2026-05-15` 之前的长窗历史，若要求“整版 stable challenger”给出高置信收益证据，数据口径本身并不完整。
       - 因此后续 compare 必须拆层做：
       - 第一层：实现层 / 候选层验证，确认字段是否真实生效、风格是否按预期重排；
       - 第二层：收益层验证，只能在结构快照覆盖完整的窗口上逐步积累；
       - 不得把“结构 history 尚短”误判成“stable challenger 已被证伪”。
   - 跨年分散窗口验证口径（2024 / 2025 / 2026）：
     - 目标：
       - 不只看单一年份；
       - 要看不同市场状态下，`stable` 的前段方向是否一致；
       - 但不能用不完整结构 history 强行验证整版 challenger。
     - 因此固定拆成两层：
       - A 层：`stable-lite` 跨年主验证
         - 范围：`2024 / 2025 / 2026`
         - 字段：只验证
           - `float_mv_billion`
           - `avg_amount_60d`
           - `volatility_20d`
           - `return_20d`
           - `relative_strength_20d`
           - `volume_ratio_10d`
         - 作用：
           - 回答“利润保留 / 稳定复利”这条业务方向，在不同年份、不同市场状态下是否成立；
           - 避免被 `structure_*` 历史缺口污染结论。
       - B 层：`stable-full` 结构增强补证据
         - 范围：只在 `2026-05-15` 之后、`structure_intent_fullscope` 覆盖完整的窗口内验证
         - 字段：验证整版 challenger，包括
           - `structure_pullback_quality`
           - `structure_distribution_risk_score`
         - 作用：
           - 回答“结构增强”相对 `stable-lite` 是否还能继续增益；
           - 不承担跨年主结论。
     - 市场状态分层口径：
       - 若能直接复原项目正式 4 档历史口径，则优先用正式 `strong / normal / short_risk / extreme_risk`；
       - 若历史快照未直接留痕，则用高置信 facts-only 临时分层复原，优先基于：
         - `market_breadth_daily_history`
         - 指数价格收益 / 回撤 / 波动事实
       - 临时分层只服务验证，不反写正式生产契约。
     - 第一轮建议样本：
       - `2024 / 2025 / 2026` 各取分散窗口，优先做 `6 + 6 + 6` 的 `18` 窗口主验证；
       - 本轮已按正式 `market_index_risk_facts -> multi_index_read -> split-only 4 档` 只读重扫，固定主验证窗口为：
         - `2024`
           - `2024-01-02` `normal`
           - `2024-04-09` `short_risk`
           - `2024-07-31` `short_risk`
           - `2024-08-13` `extreme_risk`
           - `2024-08-16` `normal`
           - `2024-10-25` `strong`
         - `2025`
           - `2025-01-02` `normal`
           - `2025-04-23` `extreme_risk`
           - `2025-08-04` `normal`
           - `2025-09-08` `strong`
           - `2025-10-21` `short_risk`
           - `2025-12-31` `normal`
         - `2026`
           - `2026-01-05` `normal`
           - `2026-02-13` `normal`
           - `2026-03-05` `short_risk`
           - `2026-04-01` `short_risk`
           - `2026-04-02` `normal`
           - `2026-05-12` `strong`
       - 这 `18` 个窗口的选择原则不是“挑好看日期”，而是：
         - 先保证 `2024 / 2025 / 2026` 都有覆盖；
         - 再保证正式 `strong / normal / short_risk / extreme_risk` 尽量分散；
         - 最后控制日期分布，避免窗口全挤在同一小段行情。
       - 当前可直接复用的研究入口文件：
         - `runtime_data/tmp/stable_candidate_generation_lite_window_ends_18_20260519.txt`
         - `runtime_data/tmp/stable_candidate_generation_lite_window_manifest_18_20260519.json`
       - `stable-full` 结构增强层单独做 `2026-05-15` 之后可覆盖窗口的小样本补证据。
     - 当前数据包与执行顺序：
       - `stable-lite` 跨年主验证：
         - 直接复用：
           - `runtime_data/stock_selection_history`
           - `trad_data/unified/raw/stock/stock_daily/daily`
           - `trad_data/unified/derived/stock_behavior/daily`
           - `runtime_data/market_breadth_daily_history`
           - `temp/research_formal_plans_2024_2026`
         - 当前不依赖 `structure_*` history，可先做 paired compare / candidate compare。
       - `stable-full` 结构增强补证据：
         - 结构分数补齐入口：
           - `tools/diagnostics/build_structure_intent_phase1a_probe.py --mode phase1b_scores --symbol-scope stock_daily_symbols --window-ends <dates> --output-root <隔离目录> --write`
         - 只写 `runtime_data/tmp` 或隔离 research root，不碰正式主链。
         - 当前先补 coverage / used_fields / 候选差异，不承诺立刻给出跨年真钱结论。
     - 当前必须再加一条边界：
       - 截至 `2026-05-19`，`stable-full` 可依赖的连续 `structure_intent_fullscope` history 虽已从 `2026-05-15` 开始形成，但未来 `5d / 10d` 收益观察窗本身还不完整。
       - 因此这一层当前最多只能先做：
         - 字段接线验真；
         - 覆盖率与 row quality 验真；
         - 候选前排差异验真。
       - 不能把 `2026-05-15+` 这几天现在就包装成“结构增强真钱已证实”。
    - `2026-05-20` 跨年 `stable-lite` 18 窗口只读 probe 结果：
      - 产物：
        - `runtime_data/tmp/stable_candidate_generation_lite_18d_probe_20260520.json`
        - `tools/tmp_stable_candidate_generation_lite_18d_probe_20260520.py`
      - 这轮口径：
        - 不再用“当前 stock_pool 近端 smoke”冒充主结论；
        - 直接复用本地历史：
          - `stock_daily`
          - `share_capital`
          - `stock_behavior`
        - 在 `18` 个正式四档窗口上，重建 `stable-lite` 的 `6` 个前段字段：
          - `float_mv_billion`
          - `avg_amount_60d`
          - `volatility_20d`
          - `return_20d`
          - `relative_strength_20d`
          - `volume_ratio_10d`
        - 再用当前 selector 主链，比较：
          - `candidate_top20`
          - `selected_top12`
          的未来 `5d / 10d / 20d`。
      - 已由数据支持的结论：
        1. **`stable-lite` 确实把前段候选改动做出来了**
           - `candidate_changed_days = 18/18`
           - 且 `lite_used_fields` 稳定包含：
             - `relative_strength_20d`
             - `volume_ratio_10d`
           - 这说明这一步已经不再是“字段没进来”的问题。
        2. **candidate 前排层是正向的，尤其 `20d` 不差**
           - `candidate_top20`
             - `5d avg_delta_mean ≈ +0.10pp`
             - `10d avg_delta_mean ≈ +0.41pp`
             - `20d avg_delta_mean ≈ +0.73pp`
           - 人话：
             - 只看前段送池与排序，`stable-lite` 已经比 base 更像“利润保留型强票”方向；
             - 这不是空想，历史候选前排已经有真实改善。
        3. **但最终 `selected_top12` 传导没有完全接住**
           - `selected_changed_days = 9/18`
           - `selected_top12`
             - `5d avg_delta_mean ≈ +0.33pp`
             - `10d avg_delta_mean ≈ +0.18pp`
             - `20d avg_delta_mean ≈ -0.05pp`
           - 人话：
             - 前段改善并没有稳定传到最终持仓层；
             - 当前更大的新卡点开始像是：
               - `selector` 没有把前段送进来的更好票稳定接住；
               - 或 `stable` 的最终 `top12` 仍被原有排序逻辑压回去。
        4. **按正式四档切，`short_risk` 是当前最亮的区域**
           - `selected_top12 20d avg_delta_mean`
             - `short_risk ≈ +0.11pp`
             - `strong ≈ +0.24pp`，但样本只有 `3`
             - `normal ≈ -0.16pp`
             - `extreme_risk ≈ -0.29pp`
           - 说明：
             - 这版 `stable-lite` 当前更像在弱修复/偏弱市场里，帮 `stable` 更少挑错票；
             - 在 `normal` 档还不够稳，不能直接写成全面更强。
        5. **所以这轮最有价值的结论，不是“马上 promote”，而是“主矛盾位置更清楚了”**
           - 第一层结论：
             - `stable` 前段加入
               - `relative_strength_20d`
               - `volume_ratio_10d`
             - 是有价值的；
             - 不应回退到只看
               - `float_mv_billion`
               - `avg_amount_60d`
               - `volatility_20d`
               - `return_20d`
           - 第二层结论：
             - 当前若继续只在 candidate_generation 上调，会逐步进入边际递减；
             - 下一步更该看：
               - `stable selector` 为什么只在 `9/18` 窗口里让最终 `top12` 变化；
               - 哪些被 lite 前段抬进来的票，最后在 selector 又被压掉了。
      - 当前阶段判断：
        - `stable-lite` 已经不是“纯想法”；
        - 它是一个**有候选层正证据、但持仓层仍未完成闭环**的 `in-progress` 候选；
        - 当前不建议直接 formal promote；
        - 但也不建议回退方向。
      - `2026-05-20` `stable selector` 漏传导只读归因结果：
        - 产物：
          - `runtime_data/tmp/stable_selector_transmission_probe_20260520.json`
          - `tools/tmp_stable_selector_transmission_probe_20260520.py`
        - 这轮口径：
          - 继续固定同一批 `18` 个正式四档窗口；
          - 对 `base vs stable-lite` 分别重建：
            - `candidate_top200`
            - 当前 `v11.1` ranker 全量排序
            - `stable` 正式 `top12`
          - 重点追踪：
            - `stable-lite` 新进 `candidate_top20` 的票，最终在 selector 里排第几；
            - 真正造成 `selected_top12` 变化的票，是从哪里来的。
        - 已由数据支持的结论：
          1. **`stable-lite` 前段抬起来的“新增 top20 候选”，几乎完全没有传到正式 `top12`**
             - 全样本 `22` 只新增 `candidate_top20`：
               - `0/22` 进入 `stable` 正式 `top12`
               - 只有 `1/22` 进入 selector `top20`
             - 这些新增票在当前 selector 中的平均名次约 `115`
               - 中位名次约 `124`
             - 人话：
               - `stable-lite` 抬起来的“前段更强票”，当前大多被 `v11.1` ranker 压在很后面；
               - 所以 candidate 前排改善，并没有自然传到正式持仓层。
          2. **被压掉的这些新增票，后验并不差，甚至整体明显好于被替换掉的旧票**
             - 全窗口新增 `candidate_top20`：
               - `20d` 平均收益约 `+10.51%`
             - 对应被移出的旧 `candidate_top20`：
               - `20d` 平均收益约 `-1.82%`
             - `selected_changed=9` 的窗口里：
               - 新增票 `20d` 平均收益约 `+13.85%`
               - 被移出旧票 `20d` 平均收益约 `-0.23%`
             - 说明：
               - 这已经不是“新增票其实不够强”的简单问题；
               - 更像是当前 `stable selector` 对“利润保留型强票”的打分目标仍不对齐。
          3. **真正让正式 `top12` 变化的，不是这些新增 top20 强票，而是边界位次与候选池尾部**
             - `11` 个实际换入 `top12` 的符号里：
               - `7` 个原本就在 base selector 的 `13/14` 名附近，只是被轻推到 `12`
               - `4` 个原本在 base `candidate_top200` 边界外，lite 才把它们挤进池里
             - 人话：
               - 当前 selector 层对 `stable-lite` 的响应，主要发生在边界位次；
               - 不是把你前面识别出的“更像 stable 的强票”稳定接住，而是在 `12/13/14` 和 `190-210` 这些边界位置抖动。
          4. **因此当前主矛盾已经明确转移**
             - 继续只调 `candidate_generation`，收益大概率会进入边际递减；
             - 当前更值得做的是：
               - `stable selector` 的最小 shadow 修题；
               - 看看如何让 selector 真正奖励“利润保留型强票”，而不是继续把这类票压到 `50-150` 名。
      - 当前最推荐下一步：
        1. 先做 `stable selector` 的最小只读修题设计
           - 聚焦当前最值钱的两个边界：
             - selector `12/13/14`
             - candidate `190-210`
           - 先用现有本地数据验证：
             - 哪些“利润保留 / 回吐更低 / 续航更好”的代理特征，在这些边界样本里最能解释真钱差异；
             - 尽量只挑影响大的少数字段或字段组合。
        2. 在 `stable selector` 没收口前，不继续把 `stable-full` 扩成主结论。
           - 因为当前更高优先级的信息已经确认：
             - `selector` 传导不对齐，比继续堆 `candidate_generation` 字段更卡。
      - `2026-05-20` `stable selector` 边界特征只读 probe 结果：
        - 产物：
          - `runtime_data/tmp/stable_selector_boundary_feature_probe_20260520.json`
          - `tools/tmp_stable_selector_boundary_feature_probe_20260520.py`
        - 这轮重点回答：
          1. 当前 `style-fit` 正式 blend 是否是压掉这些强票的主因；
          2. 被压掉的“更赚钱新增票”相对正式 `top12`，在当前 `v11.1` 里到底输在什么特征方向。
        - 已由数据支持的结论：
          1. **`style-fit` 会继续压这些票，但不是主因，只是次级放大器**
             - 当前 `style_fit_formal_blend_weight = 0.10`
             - `22` 个边界样本里，`score_delta_from_style_fit` 均值约 `-0.029`
             - 在“被压掉但后验更好”的样本里：
               - 平均又被往后推约 `9.3` 个名次
             - 人话：
               - `style-fit` 会让这类票更难进前排；
               - 但它不是把票从 `12` 名打到 `120` 名的主因；
               - 更大的问题仍然是 **raw LGBM 本身就没有把这类票排到前面**。
          2. **raw LGBM 本身就更像在偏爱“低波动 / 低估值 / 防守式稳定票”**
             - 这些“被压掉但后验更好”的新增票，相对正式 `stable top12`，更明显的共同特征是：
               - `relative_strength_20d` 更高
               - `return_20d / ma_spread_5_20` 更高
               - `avg_amount_60d` 更高
               - `roe / current_ratio` 更高、`debt_to_assets` 更低
               - 但同时
                 - `atr_20d` 更高
                 - `pb / ps_ttm` 更高
             - 人话：
               - 它们并不是烂票，反而更像“基本面不差、趋势更强、后面还能走”的利润保留型强票；
               - 但当前 selector 对
                 - 波动
                 - 估值
                 - 以及偏强趋势
               - 的容忍度还不够，结果把这类票系统性压后。
          3. **所以 `stable selector` 的最小修题方向已经可以收口**
             - 当前最值得优先 shadow 验证的，不是再调 `style-fit`，也不是继续扩 `candidate_generation`；
             - 而是让 `stable selector` 对下面这类方向少一点错杀：
               - 中高 `relative_strength_20d`
               - 中高 `return_20d / trend_persistence_10d / ma_spread_5_20`
               - 基本面质量不差，但 `pb / ps / atr_20d` 也偏高的利润保留型强票
             - 同时继续防止它退化成：
               - `trend / opportunistic` 的纯追热高波动票。
        - 当前统一判断：
          - `stable selector` 的主修题，优先级已经高于继续补 `stable-full` 或继续堆前段字段；
          - 第一轮 shadow 修题，应优先从 **raw LGBM 目标与特征方向** 下手；
          - `style-fit` 若要动，也只能作为第二层小修，不应误判为主因。
      - `2026-05-20` `stable selector shadow repair v1` 只读试验结果：
        - 产物：
          - `runtime_data/tmp/stable_selector_shadow_repair_v1_20260520.json`
          - `tools/tmp_stable_selector_shadow_repair_v1_20260520.py`
        - 这轮做法：
          - 不改正式模型；
          - 只对当日全部 `stable` 可交易候选，在当前 `final_score` 上叠加一个很轻的“利润保留型强票补偿”：
            - 轻奖励
              - `relative_strength_20d`
              - `return_20d`
              - `ma_spread_5_20`
              - `trend_persistence_10d`
              - `roe / current_ratio / 低 debt_to_assets`
            - 轻惩罚
              - `atr_20d`
              - `pb`
              - `ps_ttm`
        - 已由数据支持的结论：
          1. **这类轻量补偿不是完全没用，但强度还不够**
             - 全 `18` 窗口里，真正发生“换票而不是只换顺序”的只有 `10` 个窗口；
             - 这 `10` 个窗口里：
               - `20d avg_delta_mean ≈ +0.40pp`
               - `10d avg_delta_mean ≈ +0.23pp`
               - `5d avg_delta_mean ≈ -0.09pp`
             - 人话：
               - 中期方向有一点正向；
               - 但幅度偏小，短期还会受伤，不足以直接推进正式实现。
          2. **改善更像局部修正，不像已经抓住主矛盾**
             - `normal` / `extreme_risk` 有一定正向；
             - `short_risk` 只小幅正；
             - `strong` 仍有负样本。
             - 说明：
               - 仅靠“加一个小 bonus”还不够稳定；
               - 当前更像在边界位次上做修补，而不是把 raw LGBM 的核心偏好真正修正过来。
          3. **因此这版 v1 不建议直接进入正式实现**
             - 它的价值主要是：
               - 证明“方向不是错的”；
               - 但也证明“单层轻 bonus 修补”性价比一般。
             - 下一步更值得做的是：
               - 继续保持只读 / shadow；
               - 把修题从“最终分数小补偿”升级成
                 - 更聚焦边界样本的最小 rerank 规则，或
                 - 更清晰的 stable 专属 selector 训练/特征方向修题。
      - `2026-05-20` `stable selector boundary rerank v2` 只读试验结果：
        - 产物：
          - `runtime_data/tmp/stable_selector_boundary_rerank_v2_20260520.json`
          - `tools/tmp_stable_selector_boundary_rerank_v2_20260520.py`
        - 这轮做法：
          - 不改正式模型；
          - 不对全池统一加 bonus；
          - 只对 `stable-lite candidate_top20` 内、且满足“中等风险 + 明显转强”的边界候选做局部插队：
            - `candidate_rank <= 20`
            - `final_rank ∈ [13, 120]`
            - `relative_strength_20d >= 0.03`
            - `return_20d >= 0.02`
            - `ma_spread_5_20 >= 0`
            - `trend_persistence_10d >= 0.5`
            - `atr_20d <= 4`
            - `pb <= 10`
            - `ps_ttm <= 15`
        - 已由数据支持的结论：
          1. **v2 明显强于 v1，已经达到“可继续收成任务卡”的强度**
             - `18` 窗口里：
               - `selected_changed_days = 13`
               - 平均每个窗口只有 `0.83` 个 eligible 边界候选
             - 全窗口均值：
               - `5d avg_delta_mean ≈ +0.18pp`
               - `10d avg_delta_mean ≈ +0.39pp`
               - `20d avg_delta_mean ≈ +0.38pp`
             - 若只看真正换票窗口：
               - `5d ≈ +0.26pp`
               - `10d ≈ +0.55pp`
               - `20d ≈ +0.55pp`
             - 对比 v1：
               - v1 的 `20d avg_delta_mean ≈ +0.24pp`
               - 且 `5d` 还是负；
               - v2 则已经把 `5d / 10d / 20d` 三档都拉到正。
          2. **这次不再只是“边界位次稍微动一下”，而是真把更值钱的票提了上来**
             - 被提升样本的 `20d` 后验均值约 `+7.33%`
             - 被替换样本的 `20d` 后验均值约 `+0.12%`
             - 当前重复出现的主要正样本：
               - `600276.SH`
               - `002475.SZ`
             - 它们更像：
               - 基本面不差；
               - 趋势明显转强；
               - 但还没热到应被 `stable` 直接排除的利润保留型强票。
          3. **正向主要来自 `short_risk / extreme_risk`，`normal` 里仍有需要防守的误提样本**
             - 分正式四档看：
               - `short_risk`：`20d mean ≈ +0.86pp`
               - `extreme_risk`：`20d mean ≈ +0.68pp`
               - `strong`：`20d mean ≈ +0.03pp`
               - `normal`：`20d mean ≈ +0.10pp`
             - 但负样本也主要出在 `normal`：
               - `2024-01-02`
               - `2024-08-16`
               - `2025-01-02`
             - 这些负样本被提上来的，多是：
               - `600900.SH`
               - `601328.SH`
               - `601288.SH`
               - `600036.SH`
             - 人话：
               - 当前这套边界规则，对“中等波动、趋势转强的利润保留型强票”已经更有感觉；
               - 但在 `normal` 环境里，还会误把一部分大市值低波动防守票当成该被抬升的对象。
          4. **因此当前最合理的收口，不是直接 formal promote，而是收成稳定的最小 shadow 任务卡**
             - 这轮已经足以支持：
               - `stable selector` 的最小局部 rerank 方向不是空想；
               - 比“全池轻 bonus”更值得继续。
             - 但还不宜直接推进正式实现，因为：
               - `normal` 环境的误提样本还没收干净；
               - 目前更像“可执行最小 shadow 修题”，还不是“正式 current 可切换方案”。
             - 当前最省心下一步：
               - 保留 v2 为 `stable selector` 的最小 shadow 修题基线；
               - 先针对 `normal` 负样本加一层轻 guard；
               - 若 guard 后增益仍保留，再决定是否进入 `fix-jiaqiang-2` 的 selector/reward lane。
      - `2026-05-20` `stable selector boundary rerank v3/v4` 的 `normal` guard 继续试验结果：
        - 产物：
          - `runtime_data/tmp/stable_selector_boundary_rerank_v3_20260520.json`
          - `tools/tmp_stable_selector_boundary_rerank_v3_20260520.py`
          - `runtime_data/tmp/stable_selector_boundary_rerank_v4_20260520.json`
          - `tools/tmp_stable_selector_boundary_rerank_v4_20260520.py`
        - 这两轮只回答一个问题：
          - `v2` 的负样本主要集中在 `normal`，能不能用最小 guard 把误提样本切掉，同时保住主体收益。
        - `v3` 做法：
          - 在 `normal` 下额外要求 `return_20d >= 0.06`
        - `v3` 已由数据支持的结论：
          1. **`return_20d` guard 不是当前最优解**
             - 它确实切掉了：
               - `600900.SH`
               - `601328.SH`
               - `601288.SH`
               - `600036.SH`
             - 但 `2024-01-02` 会让 `002475.SZ` 顶上来，反而把 `20d` 拉到约 `-2.51pp`；
             - 整体看：
               - `20d avg_delta_mean ≈ +0.40pp`
               - 比 v2 略高；
               - 但 `5d / 10d` 都弱于 v2。
             - 统一判断：
               - `v3` 说明“要加 `normal` guard”这个方向没错；
               - 但 `return_20d` 不是当前最稳的 guard 变量。
        - `v4` 做法：
          - 在 `normal` 下额外要求 `volatility_20d >= 0.02`
        - `v4` 正式 promote 已落地（`2026-05-20`）：
          - 已作为 `stable` 专属 runtime override 写入：
            - `runtime_data/stock_selector_registry__global.json`
            - `runtime_data/stock_selector_factor_matrix.json.current_production`
          - 当前正式 version_id：
            - `lgbm_ranker__2026-05-15__p0_lgbm_ssot__v11_1_energy_profile_trader_specific_20260515__stable_selector_rerank_v4`
          - 正式接线边界：
            - 只作用于 `stable`
            - 只作用于 selector 最终排序层
            - 只复用正式四档市场事实 `market_index_risk_facts.multi_index_read.bucket_4_state`
            - 不改模型文件、不改其余 `3` 个 trader、不改 reward / downstream
          - 当前回滚方式：
            - 关闭或移除 `current.config.stable_selector_rerank_v4`
            - 或把 selector current 回退到上一条 history
        - `v4` 已由数据支持的结论：
          1. **`volatility_20d` guard 是当前更高置信的最小修题版本**
             - 本地样本上，`v2` 的 `normal` 负样本都落在：
               - `volatility_20d < 0.02`
             - 而保留下来的 `normal` 正样本：
               - `601857.SH`
               - `002475.SZ(2026-04-02)`
             - 都满足：
               - `volatility_20d >= 0.02`
          2. **v4 把 `normal` 误提样本基本切干净，同时保住了主体收益**
             - `normal` 里原来会被抬升的三个负样本窗口：
               - `2024-01-02`
               - `2024-08-16`
               - `2025-01-02`
             - 在 v4 都回到：
               - `eligible = 0`
               - `selected_changed = false`
             - 分正式四档看：
               - `normal 20d mean ≈ +0.45pp`
               - 明显好于
                 - v2 的 `≈ +0.10pp`
                 - v3 的 `≈ +0.13pp`
          3. **v4 是当前 stable selector 局部 shadow 修题的最佳只读基线**
             - 全窗口：
               - `5d avg_delta_mean ≈ +0.12pp`
               - `10d avg_delta_mean ≈ +0.38pp`
               - `20d avg_delta_mean ≈ +0.55pp`
             - 对比：
               - v2 的 `20d ≈ +0.38pp`
               - v3 的 `20d ≈ +0.40pp`
             - 被提升样本 `20d` 后验均值约 `+11.29%`
             - 被替换样本约 `-0.96%`
             - 人话：
               - 这版已经不是“有点意思”；
               - 而是当前 `stable selector` 线上，最值得保留的最小 shadow 方向。
          4. **按当前项目边界，v4 已达到“可进生产”的 selector 职责内标准**
             - 原因是：
               - 这轮验证已经覆盖 `2024 / 2025 / 2026` 三年；
               - 使用的是分散的 `18` 个正式四档窗口；
               - 且目标只回答 selector 职责内问题：
                 - 在不混入 downstream / RL / 执行噪音时，`stable` 的最终选股是否更赚钱。
             - 因此当前统一读法改为：
               - **`stable selector boundary rerank v4` 可以作为正式生产候选推进**
               - 不再要求为了“全链路一起证明”继续做额外 shadow。
             - 但仍要保留两条实施纪律：
               - 这次 promote 只解决 selector / stock selection 职责边界；
               - 不把它和 `RL / reward / downstream` 同轮混改，避免后续归因重新变脏。
          5. **`stable` 的 RL / reward 后续也要跟，但应作为下一条能力线登记，不与这次 promote 混轮**
             - 当前 `v4` 识别出来的更强样本，说明：
               - `stable` 真实想要的不是“更低波动的防守票”；
               - 而是“中等波动、趋势转强、利润保留更好”的稳健续航票。
             - 这会直接影响后续 reward 候选设计：
               - `20d > 10d > 5d`
               - 中高强度 `retrace_penalty`
               - 只对“利润保留质量持续良好”的票放开 `extension_gate`
             - 但当前不建议因为这个结论，就和 `v4` 的 selector promote 同轮一起改正式 reward baseline。
    - 暂不做什么：
      - 不直接把 `retention_20d / retention_60d / mae_20d / retrace_from_mfe` 这类未来路径字段塞进实时主链
      - 不先改 held / reward
4. **`trend` 上游送池 + 排序补强**
   - 先补什么：
     - 强化真趋势延续识别
     - 降低假突破、拥挤末端、冲高回吐样本权重
     - 优先收敛“假突破代理字段”
     - 当前优先考虑的 selector 代理方向：
     - `trend_persistence_10d`
     - `return_20d`
     - `avg_amount_60d`
     - 对 `amplitude_mean_20d / 长影线 / 换手尖峰 / 偏度噪声` 这类旧噪声因子做弱化或排除
   - 本轮只读核对补充：
     - 当前不是“缺字段”主因。
     - `trend_persistence_10d`、`return_20d`、量能画像字段在仓库内都已有生成与测试证据。
     - `trend / opportunistic / explorer` 在正式 `LGBM v11.1` 已默认启用 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality`。
     - 当前真正卡点是 `candidate_generation` 前段默认 role contract 与 current 配置仍偏窄，`trend` 真实前段主读法仍主要是 `avg_amount_60d + return_20d + volatility_20d`，还没有把“真趋势延续 / 假突破过滤”充分前置。
     - 因此下一步优先级不是补新研究链，而是先做最小 `per_trader policy_weights / threshold` 收口，再用 `used_fields` 和候选池差异确认前段真的拉开。
   - 先验证什么：
     - 补强后是否减少“看起来强但留不住利润”的趋势票
     - `strong / normal` 下送池率、排序前置率和真钱层 tail 是否改善
   - 第一版最小前段 challenger 草案：
     - 目标：
       - 先把 `trend` 从“中期涨幅粗代理”推向“真趋势延续 + 假突破过滤”
       - 不让它退化成 `opportunistic` 的短爆发追逐
     - 第一版只建议启用这些前段字段：
       - `avg_amount_60d`
       - `return_20d`
       - `volatility_20d`
       - `trend_persistence_10d`
       - `amount_ratio_10v10`
       - `volume_ratio_10v10`
       - `energy_confirm_uptrend`
       - `energy_stall_risk`
     - 第一版先不建议放入：
       - `relative_strength_20d`
       - `volume_ratio_10d`
       - `quiet_pullback_quality`
       - `amplitude_mean_20d`
     - 推荐第一版 `policy_weights` 候选读法：
       - `avg_amount_60d: 0.30`
       - `return_20d: 1.05`
       - `volatility_20d: -0.20`
       - `trend_persistence_10d: 0.55`
       - `amount_ratio_10v10: 0.18`
       - `volume_ratio_10v10: 0.18`
       - `energy_confirm_uptrend: 0.22`
       - `energy_stall_risk: -0.40`
     - 推荐第一版 gate：
       - 当 `return_20d >= 0.15`
       - 且 `energy_stall_risk >= 0.12`
       - 将 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend` 权重置零
       - 含义：已经走到拥挤尾段且回吐风险升高时，不再继续奖励追强
     - 推荐第一版轻阈值：
       - `min_return_20d: 0.02`
       - 不先上 `max_volatility_20d`
       - 含义：趋势 trader 至少要有一点中期转强，但先不靠硬阈值卡掉所有高波动趋势票
   - 第一版实施后必须先看：
       - `used_fields` 是否真实包含 `trend_persistence_10d / amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk`
       - 候选池前排是否减少“涨幅很高但回吐风险也高”的尾段趋势票
       - 历史 oracle 趋势强票的送池率、前排率是否改善
   - `2026-05-20` 只读 probe 回报：
     - 已在 `runtime_data/candidate_generation_registry__global.json` 的 `challenger.per_trader.trend` 挂入最小前段草案；
     - 已用 [tools/tmp_trend_candidate_generation_challenger_18d_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_candidate_generation_challenger_18d_probe_20260520.py) 对跨 `2024/2025/2026` 的 18 个分散窗口做只读 compare；
     - 结果文件：
       - [runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json)
     - 已由本地数据支持的结论：
       - `candidate_changed_days = 18/18`
       - `selected_changed_days = 18/18`
       - `selected_top12` 的 `20d avg_delta_mean = +0.0062`
       - `20d` 改善天数 `10/18`
       - `short_risk / extreme_risk` 的 `20d` 均值提升更明显
     - 当前不能直接 promote 的原因：
       - `5d/10d` 仍分别约为 `-0.01pp / -0.40pp`
       - `strong` 档 `10d/20d` 仍明显偏弱，说明这版 gate 对强市追强压得偏重
       - 部分历史窗口只真实消费了 `trend_persistence_10d`，没有稳定消费 `amount_ratio_10v10 / volume_ratio_10v10 / energy_*`
       - 这说明当前主矛盾已从“字段完全没前置”收敛成：
         1. `strong` 档读法还不对
         2. 量能画像字段在历史窗口上的数据就绪/兼容还不稳定
   - 因此当前状态更新为：
     - `trend` 已进入 challenger 只读验证阶段
     - 还不进入 formal current promote
     - 下一轮只允许继续做两件事：
       1. 补 `strong` 档不过度压追强的最小 gate 修正
       2. 先补量能画像字段在历史窗口上的数据就绪与兼容性核对
   - `2026-05-20` 第二轮只读归因补充：
     - 已用 `strong` 三个窗口做小样本变体核对，结论是：
       1. `2024-10-25` 这类旧窗口里，`amount_ratio_10v10 / volume_ratio_10v10 / energy_*` 历史上本身就未稳定进入特征框架；
       2. 因此 `strong` 偏弱并不全是 gate 设计错，也包含历史量能画像数据缺口；
       3. `2025-09-08` 这类新窗口里，去掉或放松当前 gate 后，`10d/20d` 明显回升，说明当前第一版 gate 对强市追强压得偏重。
     - 进一步核对后已确认：
       - 不是 `2024` 没有 `stock_behavior` 文件；
       - 而是 `trad_data/unified/derived/stock_behavior/daily` 在 `2024-11-29` 之前仍是旧 schema；
       - 这些旧文件只有 `volume_ratio_10d / relative_strength_20d` 等老字段，不包含：
         - `amount_ratio_10v10`
         - `volume_ratio_10v10`
         - `energy_confirm_uptrend`
         - `energy_stall_risk`
         - `quiet_pullback_quality`
       - 新 schema 的扩展列在本地历史文件里首次稳定出现的时间点是：
         - `2024-12-02`
       - 因而 `2024-01-02 ~ 2024-11-29` 这段历史，当前不能用来公平验证这批量能画像字段。
     - 现有机制边界也已确认：
       - 当前 `candidate_generation per_trader` 只有：
         - 静态 `policy_weights`
         - 阈值过滤
         - 基于单票行内字段的 `contextual_zero_weight_gates`
       - 还没有“按正式四档市场状态切分不同 gate / 不同权重”的现成机制；
       - 因此第二轮不建议为了 `trend strong` 新增一套市场状态分流机制。
     - 已补充 post-schema 只读 compare：
       - 结果文件：
         - [runtime_data/tmp/trend_post_schema_variant_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_post_schema_variant_probe_20260520.json)
       - 范围：
         - 仅使用 `2025-01-02` 之后、已具备新 schema 的 12 个窗口
       - 结论：
         - 第一版 `v1`：`20d avg_delta_mean = +0.0086`，但 `10d` 仍略负
         - 去 gate `v2`：`10d avg_delta_mean` 转正到 `+0.0008`，`20d` 升到 `+0.0090`
         - 软 gate `v3`：当前三版里最优，`10d avg_delta_mean = +0.0017`，`20d avg_delta_mean = +0.0099`
       - 当前读法：
         - 在新 schema 完整窗口里，第二轮方向更像“保留 gate 思想，但显著放轻”，而不是继续维持第一版硬 gate。
     - 已完成第二轮 `soft gate` 完整 18 窗口主 probe：
       - 结果文件：
         - [runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json)
       - 当前第二轮配置已同步到 `challenger.per_trader.trend` 研究口径：
         - `energy_stall_risk: -0.20`
         - gate 阈值上调到 `return_20d>=0.18 & energy_stall_risk>=0.16`
         - gate 目标收缩为只置零 `amount_ratio_10v10 / volume_ratio_10v10`
       - 完整 18 窗口结果：
         - `20d avg_delta_mean = +0.0070`
         - `20d hit_delta_mean = +0.0307`
         - `10d avg_delta_mean = -0.0023`
       - 与第一版对比：
         - `20d` 略好于第一版
         - `10d` 也比第一版更接近持平
         - `strong` 档仍未完全转正，但在 post-schema 新窗口里已明显收敛于第一版硬 gate
       - 当前正式读法：
         - 第二轮 `soft gate` 已优于第一版硬 gate，应作为后续唯一保留的 challenger 研究口径；
         - 但因为 `10d` 仍略负、`2024 strong` 仍受旧 schema 限制，当前还不建议直接 promote 到 formal current。
     - 已完成 post-schema promote preflight：
       - 脚本：
         - [tools/tmp_trend_soft_gate_promote_preflight_20260520.py](/G:/gp/trad/tools/tmp_trend_soft_gate_promote_preflight_20260520.py)
       - 结果文件：
         - [runtime_data/tmp/trend_soft_gate_promote_preflight_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_soft_gate_promote_preflight_20260520.json)
       - 范围：
         - 只看 `2024-12-02` 之后、已具备新 schema 的 `12` 个窗口
       - 结果：
         - `window_count = 12`
         - `used_fields_ready_windows = 12`
         - `post_schema_ready = true`
         - `readiness_note = post-schema soft gate has promote-preflight value`
         - `5d avg_delta_mean = -0.0073`
         - `10d avg_delta_mean = +0.0017`
         - `20d avg_delta_mean = +0.0099`
       - 当前读法：
         - `trend soft gate` 在新 schema 完整区间里，已经从“只读方向验证”推进到“具备更小范围 promote 评估价值”；
         - 但它仍只是选股职责边界内的 promote-preflight 结论，不是 formal current promote 结论；
         - 因此下一步应先做更小范围 promote 评估，而不是先做旧 schema 大回填或提前切去 reward lane。
     - 已完成更小范围 promote scope probe：
       - 脚本：
         - [tools/tmp_trend_soft_gate_promote_scope_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_soft_gate_promote_scope_probe_20260520.py)
       - 结果文件：
         - [runtime_data/tmp/trend_soft_gate_promote_scope_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_soft_gate_promote_scope_probe_20260520.json)
       - 关键结果：
         - `selector_scope_shadow_ready = true`
         - `formal_current_ready = false`
         - `recommended_scope = post-schema selector-scope shadow / promote-review only`
         - 当前唯一明确阻塞项已收敛到：
           - `post-schema normal bucket` 的 `20d avg_delta_mean` 仍为负（约 `-0.0062`）
       - 当前读法进一步收口为：
         - `trend soft gate` 已足够进入 post-schema 的 selector-scope shadow / promote-review；
         - 但还不能写成 formal current promote 候选；
         - 当前最该优先解释的，不再是旧 schema，也不是 `strong`，而是 `normal` 档里那几个负拖累窗口：
           - `2025-01-02`
           - `2025-08-04`
           - `2026-02-13`
           - `2026-04-02`
     - 已完成 `normal` 负拖累窗口的只读预判拆分：
       - 结论不是“normal 全部一起修”，而是至少分成两类：
         1. **前段候选池本身变差**
            - 代表窗口：
              - `2025-08-04`
              - `2026-04-02`
            - 现象：
              - `candidate_top20` 的 `20d` 已明显变差，再传到 `selected_top12` 继续变差；
            - 读法：
              - 这类不是 selector 单独压坏，而是当前 `soft gate` 在部分 `normal` 窗口里，前段已经把票推向了“不够留得住”的假趋势/过热票。
         2. **前段候选池略好，但 selector 传导后变差**
            - 代表窗口：
              - `2025-01-02`
              - `2026-02-13`
            - 现象：
              - `candidate_top20` 的 `20d` 已转好或少变差，但 `selected_top12` 反而更差；
            - 读法：
              - 这类说明只继续改前段权重未必高性价比，问题更像“前段抬进来的票，当前 selector 排名目标并不偏爱”。
       - 因此下一步策略预判固定为：
         - 不做“全局继续放大/继续减小 gate”这种一刀切修法；
         - 先只围绕 `normal` 负拖累窗口做高性价比小修题：
           1. 对“前段已变差”的窗口，优先查 challenger 是否把票推向了过热/回吐风险更高的画像；
           2. 对“前段略好但 selector 压坏”的窗口，优先查 selector 传导 mismatch，而不是继续堆前段字段。
       - 与 `explorer v5+50` 的参照关系也已明确：
         - `explorer` 当时更像“第一阶段池子太宽太杂，缩池后纯度提升，收益跟着改善”；
         - 但 `trend` 当前 **不能直接照搬成“缩池就会更强”**。
       - 当前只读数据支持的读法是：
         - `post-schema normal` 6 个窗口里，`challenger` 相对 `base` 的平均：
           - 第一阶段候选质量变化（`candidate_top20 20d`）约为 `-0.0348`
           - 第二阶段传导变化（`selected_top12 相对 candidate_top20`）约为 `+0.0285`
           - 最终 `selected_top12 20d` 仍约为 `-0.0062`
         - 人话：
           - 当前 `trend` 在 `normal` 档里的平均问题，更像第一阶段把部分窗口的候选方向带偏了；
           - 不是平均意义上的 selector 完全没接住；
           - 所以下一步优先级应是先修“前段哪些 normal 窗口会把池子带偏”，而不是先抄 `explorer` 去做统一缩池。
     - 已完成 `normal` 负拖累窗口的前段画像归因：
       - 脚本：
         - [tools/tmp_trend_normal_negative_window_profile_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_normal_negative_window_profile_probe_20260520.py)
       - 结果文件：
         - [runtime_data/tmp/trend_normal_negative_window_profile_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_normal_negative_window_profile_probe_20260520.json)
       - 覆盖窗口：
         - `2025-01-02`
         - `2025-08-04`
         - `2026-02-13`
         - `2026-04-02`
       - 聚合画像结论（`added_candidates - removed_candidates`）：
         - 明显更高：
           - `amount_ratio_10v10`（约 `+5.76`）
           - `volume_ratio_10v10`（约 `+4.20`）
           - `energy_confirm_uptrend`（约 `+0.65`）
           - `trend_persistence_10d`（约 `+0.10`）
           - `turnover_spike_freq_20d`（约 `+0.19`）
         - 反而不更高，甚至更低：
           - `return_20d`（约 `-0.23`）
           - `relative_strength_20d`（约 `-0.21`）
       - 当前读法：
         - 负拖累窗口里，被 challenger 新前置的票，不是更成熟的“中期强趋势票”；
         - 更像“右侧量能爆发确认很强、换手很活跃、短期趋势连续性看起来不错”，
           但 **20 日相对强度和中期涨幅并没有同步更强** 的票；
         - 人话：
           - 当前这版 `soft gate` 在部分 `normal` 窗口里，把 `trend` 往“强确认/强爆发”方向推得略过了，
             有点偏向了“看起来很热、很像要继续冲”的票，
             而不够像“已经证明自己能走成中期趋势、后面还留得住利润”的票。
      - 随后补完 `normal` 正窗口（`2025-12-31`、`2026-01-05`）的完整画像后，读法进一步收口：
        - 正窗口里，challenger 新前置的票并不是“量能确认更弱”的票；
        - 相反，它们同样有更高的 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend`，
          甚至平均还更高；
        - 真正更像分界线的，反而是：
          - 更高的 `trend_persistence_10d`
          - 更低的 `volatility_20d`
          - 更浅的 `pullback_from_20d_high`
        - 同时，正窗口新增票的 `return_20d / relative_strength_20d` 平均并不更高，
          说明“给 `return_20d / relative_strength_20d` 回补”并不是当前高置信方向。
      - 因此下一步高性价比修题建议更新为：
        1. 不继续全局放大量能确认权重；
        2. 不先做统一缩池；
        3. 不再把主假设放在 `return_20d / relative_strength_20d` 回补上；
        4. 优先验证更窄的“高确认 + 低持续性 + 高波动”约束；
        5. 目标不是削弱 `trend` 的确认能力，而是避免它在 `normal` 窗口里被推向更像 `opportunistic` 的爆发票。
     - 已完成“全局回补中期强度”的最小修题版 probe：
       - 脚本：
         - [tools/tmp_trend_soft_gate_rebalance_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_soft_gate_rebalance_probe_20260520.py)
       - 结果文件：
         - [runtime_data/tmp/trend_soft_gate_rebalance_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_soft_gate_rebalance_probe_20260520.json)
       - 改动思路：
         - 轻降 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend`
         - 轻升 `return_20d / relative_strength_20d`
         - 对“高确认但中期强度不足”加最小 gate
       - 结果：
         - 相对当前 `soft gate`，`candidate_top20` 的 post-schema `normal` 20d 均值确实回升：
           - `-0.0348 -> -0.0130`
         - 但最终 `selected_top12` 反而明显变差：
           - post-schema 全体 `20d avg_delta_mean`
             - 当前 `soft gate`：`+0.0099`
             - 这版 repair：`-0.0127`
           - `normal` 档 `20d avg_delta_mean`
             - 当前 `soft gate`：`-0.0062`
             - 这版 repair：`-0.0422`
         - 典型副作用窗口：
           - `2025-12-31`
           - `2026-01-05`
           - 原本当前 `soft gate` 为明显正收益，这版被明显压坏
       - 当前结论：
         - **这版全局 reweight / 回补不是可 adopt 方向**
         - 它说明“方向判断”并非完全错：
           - 候选池平均确实更接近要修的方向；
         - 但“全局一起回补 + 一起降量能确认”会伤到原本该保留的正窗口，属于过度修正。
      - 因此下一步读法继续收口为：
        1. 不采用这版全局 rebalanced weights；
        2. 后续若继续修，只做更窄的 **conditional constraint**，
           不做全局统一回补；
        3. 目标应从“全面降爆发确认权重”改成：
           - 只抑制“确认很强但持续性偏弱、波动偏高”的那类票，
           - 不伤到已经同时具备确认和延续性的真趋势票。
    - 已完成“高确认 + 低持续性 + 高波动”窄约束 probe：
      - 脚本：
        - [tools/tmp_trend_soft_gate_conditional_constraint_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_soft_gate_conditional_constraint_probe_20260520.py)
      - 结果文件：
        - [runtime_data/tmp/trend_soft_gate_conditional_constraint_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_soft_gate_conditional_constraint_probe_20260520.json)
      - 约束条件：
        - `energy_confirm_uptrend >= 0.95`
        - `trend_persistence_10d <= 0.70`
        - `volatility_20d >= 0.050`
        - 命中后置零：
          - `amount_ratio_10v10`
          - `volume_ratio_10v10`
          - `energy_confirm_uptrend`
      - 先行静态命中率读法：
        - 在 `normal` 4 个负窗口新增票里，平均命中约 `47.5%`
        - 在 `normal` 2 个正窗口新增票里，平均命中约 `0%`
        - 人话：这条窄 gate 对“坏前置票”画像的静态识别是有区分度的。
      - 但 selector-scope replay 结果：
        - `candidate_top20` 的 post-schema `normal` 20d 均值，确实回升：
          - `-0.0348 -> -0.0197`
        - 但最终 `selected_top12` 没有净改善：
          - post-schema 全体 `20d avg_delta_mean`
            - 当前 `soft gate`：`+0.0099`
            - 这版 conditional：`+0.0086`
          - `normal` 档 `20d avg_delta_mean`
            - 当前 `soft gate`：`-0.0062`
            - 这版 conditional：`-0.0076`
        - 关键窗口：
          - `2026-02-13` 有明显回升（相对当前 `+0.0418`）
          - `2026-01-05` 被明显压坏（相对当前 `-0.0355`）
      - 当前结论：
        - **这版 conditional constraint 也不进入 adopt / shadow-ready**
        - 它说明：
          - 静态画像已经能较高置信识别一类“错前置”的票；
          - 但问题不只在“前段有没有错票”，还在“这些票被 selector 接过去后，最终 selected 端如何传导”。
    - 已完成 `candidate_top20 -> selected_top12` 的 selected 传导归因：
      - 脚本：
        - [tools/tmp_trend_selector_propagation_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_selector_propagation_probe_20260520.py)
      - 结果文件：
        - [runtime_data/tmp/trend_selector_propagation_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_selector_propagation_probe_20260520.json)
      - 范围：
        - 只看 post-schema `normal` 的 `6` 个窗口
      - 关键结果：
        - challenger 前段新增票平均每窗约 `10` 只；
        - 其中平均只有 `0.5` 只 raw rank 能进 selector `top12`；
        - 最终平均只有 `0.67` 只真正进 `selected_top12`；
        - 新增票里，**没被选中的那批** `future_20d` 均值约 `+0.0321`，
          反而高于 **被选中的那批**（约 `+0.0053`）。
      - 方法口径补充：
        - 这版 probe 用来判断 **raw rank 传导失败** 是足够的；
        - 但其中 `style-fit / final_rank` 细项当时复用了 `stable` 的 detail helper，
          因此只能当低置信辅助线索，不能直接当正式主因证据。
      - 已完成 `trend` trader-specific 纠偏 probe：
        - 脚本：
          - [tools/tmp_trend_selector_rank_mismatch_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_selector_rank_mismatch_probe_20260520.py)
        - 结果文件：
          - [runtime_data/tmp/trend_selector_rank_mismatch_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_selector_rank_mismatch_probe_20260520.json)
        - 纠偏后关键结果：
          - “前段新增但未进 selected、且后验明显更好”的样本共 `20` 只；
          - 这批票 `future_20d` 均值约 `+0.3005`，但
            - `raw_rank_mean ≈ 122.9`
            - `final_rank_mean ≈ 124.5`
            - `raw_rank <= 12` 为 `0`
          - 对照当前 `selected_top12`：
            - `raw_rank_mean ≈ 7.25`
            - `final_rank_mean ≈ 6.5`
            - 但 `future_20d_mean` 仅约 `+0.0570`，中位数仍为负；
          - 更关键的是：
            - 这批 missed-good 样本 `score_delta_from_style_fit_mean ≈ +0.0169`
            - 当前 selected 样本反而约 `-0.0141`
        - 纠偏后读法：
          - `trend` 当前真正的高置信主因，是 **raw ranker 本体就没有把这批票排进前列**；
          - `style-fit` 不能再被读成“稳定压坏这批票”的主因，
            - 平均上它对 missed-good 样本反而是小幅加分；
            - 最多只保留为第二层局部残差核查对象。
      - 主因归因：
        - 这说明当前主矛盾不是 tradable 过滤，也不是“前段新增票本身都很差”；
        - 更像是 **selector raw ranker 本身就没有把这批前段新票排进核心前列**；
        - `style-fit` 目前不再读成统一压制主因：
          - 旧 propagation probe 里的负号读法已降级为低置信旧线索；
          - trader-specific 纠偏后，这批 missed-good 样本平均反而是小幅加分；
          - 但真正出现“raw 能进 top12、被 style-fit 压出去”的样本本来就极少。
        - 人话：
          - 现在不是“selector 本来已经认同这批票，只是被一点 blend 噪音压坏”；
          - 而是 selector 自己就大多不认这批票，`style-fit` 至多只是第二层局部残差。
      - 因此下一步继续收口为：
        1. 暂停继续拍新的前段阈值；
        2. `trend` 下一轮不再优先改 style-fit，而是优先查 selector raw ranker 的风格 mismatch；
        3. 重点回答：
           - 为什么候选池层面的回升，最终没有稳定传导到 selected 端；
           - 当前 `v11.1` trend ranker 到底在奖励什么，为什么不认这批前段更强的新票；
           - `style-fit` 只保留为第二层局部核查，不再误判为主因。
      - 已完成 ranker 本体特征优先级 probe：
        - 脚本：
          - [tools/tmp_trend_ranker_feature_priority_probe_20260520.py](/G:/gp/trad/tools/tmp_trend_ranker_feature_priority_probe_20260520.py)
        - 结果文件：
          - [runtime_data/tmp/trend_ranker_feature_priority_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/trend_ranker_feature_priority_probe_20260520.json)
        - 新增高置信发现：
          - 当前 `trend` payload 实际特征列里：
            - **不包含** `relative_strength_20d / volume_ratio_10d`
            - 这与 `trend_v11_1_structure_plus_energy_v1` 的正式文档口径一致
          - 但 current registry 的 `feature_scope_signature_by_trader.trend`
            - 仍写成 `fx_relative_strength_20d_volume_ratio_10d`
            - 因此这是一条**解释层元数据漂移**，不能再按字面理解为“trend 当前真的在吃这两个字段”
          - 当前模型本体重要性前排更像：
            - `pb`
            - `ma_spread_20_60`
            - `atr_20d`
            - `total_mv_log`
            - `avg_amount_60d`
          - 而 missed-good 样本更明显高于已选中样本的，却是：
            - `trend_persistence_10d`
            - `amount_ratio_10v10 / volume_ratio_10v10`
            - `energy_confirm_uptrend`
            - `turnover_spike_freq_20d`
            - `return_10d / return_20d`
          - 且这些字段在当前模型里的重要性排位并不高：
            - `trend_persistence_10d` 约第 `64`
            - `energy_confirm_uptrend` 约第 `62`
            - `amount_ratio_10v10 / volume_ratio_10v10` 约第 `35 / 34`
        - 因此最小修题读法进一步收口为：
          1. **第一优先不是再加字段，而是修训练表达**
             - 当前关键字段大多已经在 payload 里；
             - 真问题更像模型本体仍在更重地奖励“估值/体量/长均线结构”。
          2. **第二优先是检查 selector metadata 漂移**
             - `feature_scope_signature_by_trader` 当前对 `trend` 的字面说明已不可靠；
             - 后续 compare / 解释 / 报告必须优先以 payload `feature_cols` 与正式文档为准。
          3. **第三优先才是 style-fit 局部残差核查**
             - 在 raw rank 主矛盾未收口前，不应再把 style-fit 当主战场。
     - 当前对“是否优先做旧 schema 回填”的只读判断：
       - `2024-12-02` 之前旧 schema 窗口共 `6` 个；
       - 这 `6` 个窗口在 `soft gate` 下的均值约为：
         - `10d avg_delta_mean = -0.0096`
         - `20d avg_delta_mean = +0.0016`
       - `2024-12-02` 之后新 schema 窗口共 `11` 个有效样本；
       - 这 `11` 个窗口在 `soft gate` 下的均值约为：
         - `10d avg_delta_mean = +0.0017`
         - `20d avg_delta_mean = +0.0099`
       - 因此当前更高性价比的做法不是先大范围回填旧 schema，而是：
         1. 直接承认旧窗口只适合验证老字段风格；
         2. 用 post-schema 窗口先做更小范围 promote 评估；
         3. 只有当后续确实需要回答“2024 strong 的量能画像是否也成立”时，才单独评估旧 schema 回填。
     - 所以下一轮 `trend` 最小收口顺序固定为：
       1. 先把 `2024-11-29` 之前旧 schema 的限制写入正式读法，不再把那段窗口误当量能画像字段反证；
       2. 当前 challenger 固定保留第二轮 `soft gate` 口径，不新增市场状态分流机制；
       3. 若后续一定要验证 `2024 strong` 的量能画像效果，需先单独评估是否回填旧区间 `stock_behavior` 扩展列；
       4. 在前段静态画像与 selected 传导归因做完前，不得继续新增新的前段阈值分叉；
       5. **训练表达 no-write compare 只允许复用现有 `run_stock_selector_quality_repair.py`，且顺序固定为 `L2 -> L3 -> L4`，`L1` 只保留为反证/补充**
          - 当前默认 `trend` 标签族本来就是 `trend_retention_v2`，所以这一步不是“补一个趋势标签”；
          - 真正要回答的是：`trend_retention_v2 + industry_neutral=true + half_life=84` 这组当前教学口径，是否把板块趋势续航、量能确认和近期真趋势样本学弱了。
          - `L2 industry_neutral_off_all` 第一优先：
            - 因为 missed-good 样本同时更强于 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / return_10d / return_20d`；
            - 且当前模型前排仍重 `pb / ma_spread_20_60 / total_mv_log / avg_amount_60d`；
            - 这更像行业中性化把“板块主线内的绝对趋势续航”压平了，适合作为最小、最可解释的第一步。
          - `L3 time_decay_half_life_42` 第二优先：
            - 因为当前有效正向窗口主要集中在 post-schema 新区间；
            - 若近期样本更能代表当前趋势续航画像，缩短半衰期比直接换标签更低混杂。
          - `L4 raw_return_plus_no_industry_neutral` 第三优先：
            - 只在 `L2/L3` 已给出方向性正反馈时再跑；
            - 它同时改绝对收益教学和行业中性化，解释力最强但混杂也最大，只适合做强化验证，不适合当第一枪。
          - `L1 raw_return_all` 暂不列为主顺序：
            - 它会直接把所有 trader 的共享老师切到 `raw_return_v1`；
            - 在当前 `trend` 主因已收口为 raw-ranker mismatch 的情况下，更适合作为“如果 `L2/L3/L4` 都不成立，再看是不是标签族本体过重回吐惩罚”的补充反证。
       6. **通过/停止标准固定**
          - 主看 `stock_selection_quality_repair_last.json::stock_selection_quality_summary_by_trader.trend`
            - `20d / 60d` 的 `topk avg_return / positive_rate / q10_return / max_loss`
            - 以及 `mean_cand_minus_eq_ret`
          - 同时看 `market_state_slice_diagnostics_by_trader.trend`
            - 不能只在单一 `market_env_probability_top1` 或单一置信桶里改善；
            - 至少要避免“只在一个切片赚钱，其他切片明显更差”。
          - 再看 `label_distribution_by_trader.trend`
            - 若 `p01/p99` 或 `extreme_tail_share_p01_p99` 明显失真，说明这轮只是把老师标签做躁了，不算通过。
          - 通过后才允许继续做 symbol 级 diff 复核，确认前排新增票更像
            - `trend_persistence_10d`
            - `amount_ratio_10v10 / volume_ratio_10v10`
            - `energy_confirm_uptrend`
            - 而不是继续被 `pb / 长均线结构 / 体量` 主导。
       6.1 **`2026-05-20` no-write compare 已完成，当前收口结果固定为：**
          - `L2 industry_neutral_off_all`
            - 当前是 **最干净的改善候选**：
              - `top10_20d: -0.0576 -> -0.0324`
              - `top10_60d: -0.1328 -> -0.0094`
              - `60d positive_rate: 0.1914 -> 0.3897`
              - `20d q10: -0.3113 -> -0.1016`
              - `dd_avg: 0.1659 -> 0.0965`
            - 但它仍未过线：
              - `breadth_20d_ex = -0.0154`
              - `breadth_60d_ex = -0.0057`
            - 当前读法：
              - 更像“取消行业中性化后，前排真钱恶化明显收敛”，
              - 当时还不足以直接当正式 promote 候选；
              - 但该结论已在 `2026-05-21` 的 breadth 残差归因后更新为：
                - `L2` 可以进入 `trend selector-scope targeted adopt` 正式候选。
          - `L3 time_decay_half_life_42`
            - 当前视为 **无有效行为变化**：
              - `training_profile_id` 已变成 `half_life_42`
              - 但 `stock_selection_quality_history` 里的 `top10_5/10/20/60d`、`rankIC_20/60d`、`spread_20/60d` 与 baseline 完全一致
            - 因此当前不再继续围绕 `L3` 扩写结论；
            - 若后续一定要追，只允许走“核查 sample-weight 是否真的进训练”的排障线，不得再把它当主 compare 方向。
          - `L4 raw_return_plus_no_industry_neutral`
            - 当前是 **更强但更混杂的长周期候选**：
              - `top10_60d: -0.1328 -> +0.1246`
              - `60d positive_rate: 0.1914 -> 0.6034`
              - `breadth_60d_ex: -0.0015 -> +0.0441`
              - 但 `top10_20d` 仍为 `-0.0150`
              - `dd_avg: 0.1659 -> 0.1824`
              - 标签分布也明显收窄到更接近 `raw_return`
            - 当前读法：
              - 它更像“偏长周期 absolute trend capture”候选，
              - 不适合直接盖过 `L2` 成为默认第一结论。
          - 因此当前统一下一步固定为：
            1. 不再新增 `trend` 前段阈值分叉；
            2. 先做 `baseline vs L2 vs L4` 的 symbol 级 diff；
            3. 重点回答“`L2` 的干净改善是否主要来自板块主线真趋势票回到前排”，以及“`L4` 是否只是拉高长周期但明显增加混杂”；
            4. 在这一步完成前，不进入 `trend reward regression`。
       6.2 **`2026-05-21` symbol 级 diff 已完成，当前画像结论固定为：**
          - `baseline vs L2`
            - `top10` 日均重叠仅约 `0.41`，说明不是“轻微排序抖动”，而是前排真实换了一批票；
            - 换进票相对换出票，平均画像更像：
              - 更高 `avg_amount_60d / total_mv_log / circ_mv_log`
              - 更高 `return_10d / return_20d / return_60d`
              - 更浅回撤：
                - `10d/20d/60d avg_max_drawdown_delta` 均为负
              - 更低 `volatility_20d`
            - 对应未来收益差也一致更好：
              - `10d +0.0064`
              - `20d +0.0263`
              - `60d +0.1287`
            - 当前固定读法：
              - `L2` 换进来的，确实更像“板块主线里的大票真趋势续航样本”，
              - 不是单纯更躁的右侧爆发票。
          - `baseline vs L4`
            - `top10` 日均重叠约 `0.69`，比 `L2` 更保守，但换进票风格更激进；
            - 换进票相对换出票，平均画像更像：
              - 更高 `avg_amount_60d / total_mv_log / circ_mv_log`
              - 更高 `return_5d / return_10d / return_20d / return_60d`
              - 但同时：
                - `volatility_20d` 更高
                - `crash_tail_ratio_20d` 更高
                - `10d/20d avg_max_drawdown_delta` 转正
            - 对应未来收益差更强：
              - `10d +0.0116`
              - `20d +0.0457`
              - `60d +0.2765`
            - 当前固定读法：
              - `L4` 更像把 `trend` 推向“绝对收益更强、但混杂和波动也更高”的长周期进攻票，
              - 不适合作为默认第一路线。
          - 因此当前 `trend` 的推荐收敛顺序固定为：
            1. 默认优先沿 `L2` 这条“更干净的趋势续航恢复”读法继续；
            2. `L4` 只保留为长周期强化反证或后续更强进攻版候选；
            3. 先把 `L2 breadth` 的残差解释清楚，再决定是否 promote；
            4. 在此之前，不切去 reward 主线。
       6.3 **`2026-05-21` 的 `L2 breadth` 残差归因已完成，当前固定收口为：**
          - `18` 个窗口里有 `17` 个窗口具备可比 `20d` 标签；
          - `selected_top12 20d avg_delta_mean` 整体仍为正，约 `+0.0070`；
          - 分状态读法已经明显收敛：
            - `normal`: 约 `-0.00026`
            - `short_risk`: 约 `+0.0143`
            - `extreme_risk`: 约 `+0.0257`
            - `strong`: 约 `-0.0010`
          - 这说明 `L2` 的 breadth 问题已经不是“跨所有状态都失效”的结构性失败，
            而是**少数 `normal` 窗口的残差拖累**。
          - 当前主要负拖累窗口固定为：
            - `2025-08-04 normal`
            - `2025-01-02 normal`
            - `2026-04-02 normal`
            - `2026-02-13 normal`
          - 其中还要再区分两类：
            1. **上游候选本身就偏掉的窗口**
               - 如 `2025-08-04 / 2026-04-02`
               - `candidate_top20 20d` 也为负
               - 更像右侧强确认 / 强爆发画像被推得略过
            2. **候选层已经改善，但 `selected_top12` 压缩没把 breadth 完整承接下来的窗口**
               - 如 `2025-01-02 / 2026-02-13`
               - `candidate_top20 20d` 已转正，但 `selected_top12 20d` 仍转负
               - 说明残差并不全在前段，也有一部分停留在最终前排压缩层
          - `normal` 负拖累窗口的共同画像也已固定：
            - 新进票通常更高：
              - `amount_ratio_10v10`
              - `volume_ratio_10v10`
              - `energy_confirm_uptrend`
            - 但并不稳定更高：
              - `return_20d`
              - `relative_strength_20d`
            - 因此当前最可信读法不是“L2 把趋势做弱了”，
              而是**在少数 `normal` 轮动窗口里，仍会把 `trend` 往右侧强确认票上推过头**。
          - 与前面的 symbol diff 一起看，当前结论已经足够明确：
            - `L2` 的主收益来源真实存在，而且换进票整体未来收益更高、回撤更浅；
            - breadth 残差已收敛为少量 `normal` 窗口代价，不再构成“不能进入正式候选”的硬阻塞；
            - 因此后续默认口径应改为：
              1. `L2` 可以作为 `trend` 的 **selector-scope targeted adopt 正式候选**
              2. `L4` 继续只保留为长周期进攻版研究候选
              3. `trend reward regression` 继续后置，不与这轮 selector promote 混改
          - `2026-05-21` 已按上述口径完成正式 adopt：
            - 正式 registry current 已切到：
              - `lgbm_ranker__2026-05-20__selector_quality_repair__lgbm_train_20260520_220402`
            - 当前正式 `trend`：
              - `model_path -> trend__selector_quality_repair__lgbm_train_20260520_220402.pkl`
              - `feature_scope_by_trader.trend -> shared_scope_all_traders`
              - `label_version_by_trader.trend -> label_v7_trend_retention_v2_h10`
            - 同轮已确认：
              - 当时 `stable_selector_rerank_v4` 尚未退役；后续已于 `2026-05-21` 完成第二段代码退役
              - `opportunistic / explorer` current 不受影响
            - 因此这条线的当前状态已经从“正式候选”进入“正式 current 观察期”。
       7. 在这几步完成前，不得把 `trend` 问题改写成 reward / held 主矛盾。
   - 暂不做什么：
     - 不先做统一长持有奖励
     - 不先把问题都归因成“卖早”
5. **按 trader / 状态评估 downstream 放权候选**
   - 先补什么：
     - 先做 `trend / opportunistic @ strong / normal` 的 shadow 放权候选
     - `stable` 只评估 `extreme_risk` 是否压得过重
     - `explorer` 先维持保守，不做统一放权对象
   - 先验证什么：
     - `raw vs formal` 配对研究里，收益提升是否成立
     - 同时确认没有把弱市回撤保护一起删掉
     - 重点看 `single_target_delta_exceeds_guard`、final target 压缩、Team Gate / crowding 约束谁是主抑制层
   - 暂不做什么：
     - 不做全局一刀切放权
     - 不在 `extreme_risk` 下先松强保护
6. **修正解释层元数据留痕**
   - 先补什么：
     - 单独核对 `feature_scope_signature_by_trader`
     - 对齐 registry / manifest / 文档里的 trader 特征说明
     - 当前已确认优先冲突点：
       - `opportunistic` 在正式 SSOT manifest 中，实际 `effective_feature_cols` 已包含 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality`
       - 但部分顶层 `feature_scope_signature_by_trader` / `training_profile_id` 仍把它写成更像 `relative_strength_20d / volume_ratio_10d`
       - 这更像解释层/留痕不一致，不应直接误判成行为层没生效
   - 先验证什么：
     - 确认真实 `effective_feature_cols` 与文本说明一致
     - 确认修正只影响解释层，不误改行为层
   - 暂不做什么：
     - 不把这个风险包装成“正式行为已错”
7. **补真实持有链归因**
   - 先补什么：
     - 用 `trader_plans / held_action evidence / replay / shadow` 回答：
       - 命中强票后到底是卖早、卖晚，还是止损位置错
   - 先验证什么：
     - 区分“持续出现在选股结果里”和“真实正式持仓吃到收益”之间的差距
     - 分 trader 看是否存在稳定卖早点
   - 暂不做什么：
     - 不先把代理层结论包装成正式持仓终稿
8. **最后才动 RL / reward**
   - 先补什么：
     - 只保留 reward candidate / shadow / regression 候选
     - 不提前改正式主线
     - 候选设计固定按 `18.4A` 执行：
       - 同一 reward 骨架
       - 分 trader 调整 `5d / 10d / 20d` horizon 权重
       - 再分别调整回吐惩罚、严重水下轻惩罚、续航放行门
   - 先验证什么：
     - 必须先有持有链证据
     - 必须确认不是在让 RL 偷偷替代 selector 职责
     - 必须先做 reward regression，验证：
       - `opportunistic` 是否更适合偏 `5/10d`
       - `explorer` 是否更适合偏 `10/20d`
       - `stable / trend` 是否更适合“利润保留 / 续航确认 / 高回吐风险”权重化表达
     - 先认清当前项目里已跑过的 reward candidate 真实改动：
       - `2026-05-12` 这批 4-trader reward candidate 当前主要只是把 `risk_pressure_reward_scale: 0.30 -> 0.00`
       - `reward_mode / turnover_penalty / invalid_action_penalty / preferred_holding_count / holding_count_penalty` 基本未变
       - 因此它们还不是“分 trader 多周期 reward”候选，只能算现有 reward 链的浅层试跑
   - 暂不做什么：
     - 不直接上正式 reward
     - 不因为 `opportunistic` 的短持有结论就立刻改全局 held 逻辑
     - 不把固定持有天数写进 reward

#### 0.6.3 关于 `candidate A` 的当前统一处理

这一条单独写清，是为了防止后续新人或新 AI 再把它误当成当前主线。

1. `candidate A(held_days>=5 + amount_ratio_10v10>=8 + return_skew_20d<0.5)` **不是当前主实施项**
2. 它当前的正式状态应理解为：
   - **旧版本直接长跑方案已冻结**
   - 保留为历史研究证据和未来条件化卖点提示候选
3. 当前不再允许的误读：
   - 不把它当成“机会型 trader 的当前正式 held 方案”
   - 不把它当成“下一步先开隔离环境重生成历史计划”的默认动作
4. 只有同时满足下面条件，才允许重新回到它的变体研究：
   - `opportunistic` 上游送池补强已经拿到更稳定的候选质量
   - `opportunistic` 第一轮 reward regression 已给出清晰正反结论
   - 新候选不再依赖 `held_days>=5` 这种已确认与真实样本结构失配的硬阈值

固定读法：

- `candidate A` 已经帮我们确认了一件重要事情：
  - 当前问题不能靠“统一多拿几天”来解
- 它的价值已经完成从“实施候选”到“反证证据”的转化
- 后续若再回到这条线，只能以新版本条件化候选身份重新立题

说明：

- 这 8 项是当前唯一推荐的工程化入口；
- 后文若出现更细任务，默认都是它们的展开。

#### 0.6.1 总工作项状态台账（唯一总追踪入口）

这一张表只服务一个目的：

- 后续实施时，只追这一张总表就能知道当前主线走到哪里；
- `fix-jiaqiang-1 / fix-jiaqiang-2` 的子表继续保留，但任一状态变化都必须同步回写这里。

说明：

- 状态只允许使用：
  - `未实施`
  - `进行中`
  - `完成`
  - `冻结`
- `冻结` 表示当前已有明确方向性否定，或不再作为近期主线推进，但保留历史参考价值。
- 若子方案状态有变化，必须同轮同步更新本文这张总表。
- 已经固化到代码、测试或用途边界的事实，尽量单列为 `完成`；
  不再把“已完成事实”和“后续 shadow/补强动作”混写在同一行里。

| 工作项 | 所属文档 / 入口 | 状态 | 当前判断 | 下一步入口 |
|---|---|---|---|---|
| `fix-celue-1` 总主线收口与优先级维护 | 本文 `0.* / 11.*` | 进行中 | 当前总顺序、总入口、回写关系已明确，后续继续作为唯一总追踪入口 | 持续回写本文 |
| `candidate_generation used_fields` 行为层修正 | 本文 `0.6 / 21.*` | 完成 | `used_fields` 已改成只报告真实参与 `_policy_score` 的字段；后续判断“字段有没有真生效”一律先看这里 | 后续若再扩字段，同步补单测 |
| `opportunistic` 上游送池补强 | 本文 `0.6` | 完成 | `candidate_generation per_trader` 最小高收益补强已在 `2026-05-21` 并入 formal current：当前正式前段已同时保留 `explorer structural_repair v5` 与 `opportunistic` 的量能爆发/右侧确认权重补强。后续不再围绕“要不要 promote”反复验证，而只跟踪正式运行效果，并把剩余工作收敛到正式 4 档切片与 reward/holding 闭环 | 后续只看正式运行效果；若继续深挖，转本文 `0.7 / 0.9` |
| `explorer formal current = v5+50` 运行口径落地 | 本文 `0.6.2A / 0.6.2B` | 完成 | 当前已确认对齐的是正式调度 / 运行口径：daily / startup-gap / 单测都使用 `explorer max_candidates_by_trader=50` + `candidate_generation_buffer_multiplier=2.5`。它表示“正式运行事实已生效”，不等于 registry `current.config` 里还必须额外挂一份同名 override | 后续若要改 current，先回写本文再改代码；若未来要求 registry / manifest 也显式留痕，则应单独立项 |
| `explorer` 上下文门控 shadow（`50` 已定论） | 本文 `0.6` | 进行中 | 当前剩余工作不是重跑“50 能不能上”。`50` 已是当前正式运行口径；`60` 已退出后续主线，不再继续做对照或讨论。剩余仅限必要的上下文门控 shadow，不与 reward / downstream 混改 | 本文 `0.6.2A / 0.6.2B / 21.3` |
| `stable` 上游送池 + 排序补强 | 本文 `0.6` | 进行中 | 已完成最小前段 challenger 挂载、Docker 单测、`stable-lite` 18 窗口跨年只读 compare、selector 漏传导归因，以及 `stable selector boundary rerank v2/v3/v4` 连续只读验证；随后又完成“candidate model + override off”正式切换与第二段代码退役，当前正式 `stable` 已不再依赖 runtime override。`stable` 第三轮 reward regression 方案卡已补齐，但尚未实施 | 后续只跟踪新 formal current 的正式运行效果，并在口径稳定后按 `fix-jiaqiang-2 4.3.4` 单开 reward regression |
| `trend` 上游送池 + 排序补强 | 本文 `0.6` | 完成 | 已完成第一版 challenger、历史 schema 根因核对、post-schema 12 窗口 compare、第二轮 `soft gate` 18 窗口主 probe、`candidate_top20 -> selected_top12` 传导归因、trend trader-specific mismatch 纠偏 probe、`2026-05-21` 的 `L2 breadth` 最小残差归因，以及同日的 `trend selector-scope targeted adopt` 正式落地。当前正式 `trend` 已切到 `L2(shared_scope_all_traders + label_v7_trend_retention_v2_h10)` | 后续只进入正式 current 观察期；若后面继续做 `trend RL / reward regression`，统一转 `fix-jiaqiang-2 4.3.6`，不再回头扩 selector 新实验 |
| 分 trader / 分状态 `downstream` 正式小步实施 | `fix-jiaqiang-1` | 进行中 | 第三阶段主修题已在 `2026-05-23` 完成收口：第一张卡 `idle_cash_deployment` 已确认 `current` 版本不通过、`candidate-b` 无实际变化；第二张卡已完成卡2A 正式落地、正式/paper 边界修复，以及 `TradingPolicy` 新买入门槛基准修正（当前持仓缺少可比分数时不再按 `0` 拉低门槛）。当前已确认：`PositionSizing scoped guard relax` 不是第三阶段卡2的收益主修题，`entry_delta_score` 全局下调不是当前正式卡，`target_cash_ratio / deployment_fraction` 当前已验证档位也不适合进入正式实现卡。因此第三阶段剩余部分不再继续在原卡内扩张。后续 residual 虽已在 `fix-jiaqiang-1 12D` 建立承接卡，但经高性价比复核后，当前更适合冻结正式实现：主样本几乎都落在“目标仓位不到一手”或“高价股一手过贵”，而不是低复杂度可修复的 same-seat 执行问题 | `fix-jiaqiang-1 12A / 12B / 12C / 12D / 12D.6` + 本文 `0.6.2C` |
| 非 downstream 能力线队列（selector / Team Gate / RL / posterior） | `fix-jiaqiang-2` | 进行中 | selector / observation / calibration 等 lane 已进入方案收口或证据累积，正式改动仍服从总顺序 | 本文 `0.3 / 0.6`，需要时转 `fix-jiaqiang-2` |
| `explorer` 风格对齐：downstream 评估 | `fix-jiaqiang-1` | 未实施 | 当前已由数据支持的判断是：`explorer` 主矛盾仍先在上游候选质量，downstream 暂不适合直接放权；后续只允许按“解释层增强 / 分状态小步 compare / 不与 selector 与 reward 混改”推进 | `fix-celue-1 17.6 / 20.*`，进入第三阶段后转 `fix-jiaqiang-1` |
| `explorer` 第二轮 reward regression 最小实施卡 | `fix-jiaqiang-2` | 未实施 | 已形成明确任务卡，但当前先让 `v5+50` 正式口径单独稳定；该卡只允许在 reward candidate 车道内验证“修复确认后的中期续航表达”，不改正式 baseline、不改 downstream 正式约束、不改 selector current | 本文 `0.6.1A / 18.4A / 17.6`，满足 `0.3` 第四阶段进入条件后转 `fix-jiaqiang-2 4.3.2 / 7` |
| compare / replay / policy / rootcause 用途边界收口 | 本文 `0.6.2B` | 完成 | 已明确 `historical_attribution_only`、`position_sizing_mode_auto_policy_only` 等只读边界，避免再把历史归因链误当 current promote 证据 | 后续新增链路沿用同边界 |
| 解释层元数据留痕修正 | 本文 `0.6` | 完成 | 已完成正式解释层读口收口：保留 `feature_scope_signature_by_trader` 旧语义，同时补齐 `feature_scope_details_by_trader / effective_feature_cols_by_trader`，并打通 registry -> trading_plan -> style_fit shadow 的一致透传；对应 Docker 单测已补齐 | 后续仅保留运行观测；若 future manifest / explain payload 再变，再以新任务重新立题 |
| 真实持有链归因补证据 | 本文 `0.6` | 完成 | 现有本地只读证据已足够完成其阶段职责：支持冻结旧 `candidate A(held_days>=5...)`，并确认真实连续持有 run 很短，且对当前已买到的票机械延长到 `5/10/15` 天平均并不更赚钱。该项后续只保留为 reward regression 进入条件证据，不再单开 holding 主线 | 后续如要重开 held 方向，必须先以更贴近真实样本的新候选重新立题 |
| `RL / reward` 分 trader 多周期候选设计 | 本文 `0.6` + `18.4A` + `fix-jiaqiang-2` | 进行中 | 已完成 `4 trader` 统一评审、统一默认配方接线、最小功能验证，以及 `1000K+250K` 统一正式重训：高预算批次 `74fb621ba555`，内层 regression `afec15090a68`，formal batch `70a5999e05dd`。本轮 `4 trader` 均未晋级，但原因已进一步拆开：`stable` 更像训练目标与中期利润保留仍未对齐；`opportunistic` 为 `10d` 主窗口 fee 后收益转负；`trend / explorer` 在当前代码 replay 下已可过门，主矛盾已从“gate 不放行”切到“训练目标层为何仍学出更赚但更抖的 challenger”。`2026-05-28` 已继续按只读根因完成 `stable / opportunistic` 最小 reward / 参数实装：`stable` 降低过重回吐惩罚、补 `60d` 低权重 retention reference，并小幅抬高 turnover penalty；`opportunistic` 降低 `5d` 权重、抬升 `10d` 权重，放松过早兑现惩罚，并把 `ent_coef` / turnover penalty 收到更克制。当前该条线下一步不再开新卡，而是直接进入下一轮正式重训验证。 | 本文 `18.4A` + `docs/research/rl_4trader_reward_regression_review_pack_2026_05.md`，按最新正式默认配方直接做下一轮正式重训与只读复盘 |
| `RL formal training` early-stop 安全退役 | `fix-jiaqiang-2 4.3.9` + `runtime_data/tmp/rl_formal_training_early_stop_retire_card_20260527.md` | 完成 | 已完成正式退役落地：`RL formal training` 主链不再消费 early-stop knobs，不再因 early-stop 提前截断 `stage1/stage2` 预算；`training_schedule.json` 与 `tools/run_rl_periodic_scratch_challenger.py` 也已同步清掉对应入口。为兼容历史读板与 manifest 消费者，`metadata.training_early_stop` 仍保留静态兼容壳，但状态固定为 `enabled=false / status=retired / reason=retired_from_rl_formal_training`。Docker/app 已通过最小 runtime 单测，确认训练预算会按计划执行。 | 回到统一正式重训后的只读根因拆分，重点区分：哪些是模型真退步，哪些仍是回撤门 / 补偿带偏紧 |
| `RL` 模型门 / business advisory 统一治理 | `fix-jiaqiang-2 4.3.8` + `docs/research/rl_model_gate_contract_plan_2026_05.md 8` | 进行中（`V1 / V2-card-1 / V2-card-2 / V3-card-1实现` 已完成，`score_delta_min` 已完成首轮重标定，`4 trader` 默认配方已统一，统一正式重训已完成） | 当前已完成九层收口：1）正式契约与 promotion 主链已切到 `promotion_decision.promoted = model_gate_passed`，`business advisory` 只做只读解释；2）`V2-card-1` 已在 eval/compare 层补齐多窗口事实，`challenger_compare_summary` 稳定带出 `trader_window_eval_summaries`（`5d/10d/20d/60d`）；3）`V2-card-2` 已让 `model_gate` 真正按 trader 主窗口读取这些字段，并完成最小阈值校准：总分线收口到 `56.0`，`score_delta_min` 按 trader 分层，secondary window 不再作为通用硬门；4）`2026-05-26` 已完成 `V3-card-1` 实装，并进一步收口 `120d recent market window` 的职责：`model_gate` 主门保留 trader-aware `window_score_ranges + soft_tol/hard_cap/compensation`，`120d recent` 退回 `business_advisory` 只读提示，不再作为正式硬门；5）同日已继续补齐正式实现细节：`max_drawdown / win_rate / RAR / turnover_cost` 也统一按 trader `primary window` 读取，`730d long horizon` 退出训练页主表与 `long_horizon_window_days` 正式 compare 主字段；6）当晚已对当前可得 `3` 个高预算完整 batch（`12` 个 manifest）完成 replay 重判，并结合全部 `periodic_scratch_challenger` manifest 做旁证，正式冻结 `score_delta_min`：`stable=1.0 / trend=1.5 / explorer=1.0 / opportunistic=2.5`；7）随后已把 `trend / explorer` 正式周训默认入口切到批准的 `reward_candidate` pack，消除 4 trader 默认配方脑裂；8）之后已完成 `1000K+250K` 统一正式重训；9）`2026-05-27` 已进一步把正式代码收口到 `profit_per_drawdown` 主导补偿判定、`RAR` 退为 floor、`hard_cap` 退为诊断留痕，并确认 `trend / explorer` 现代码 replay 已可过门。当前该条线的主问题不再是继续修 gate，而是把训练目标与 gate 口径真正对齐。 | 下一步不再直接重训，也不再先开新的 gate 修订卡；先做训练后只读根因拆分：1）明确 `max_drawdown` 是否应进入训练一阶目标；2）解释 `stable / opportunistic` 主窗口为何未学强；3）在训练目标设计收口后，再决定是否需要新的最小 reward / 参数卡 |
| `extreme_risk` 观察 -> 修复确认后 tiny probe 语义卡 | 本文 `0.6 / 21.7` | 进行中 | 当前正式代码语义已经收口为 `observe_only_until_repair_evidence`：`extreme_risk` 默认先观察，不把它读成“正式放松买入区”。现有只读证据支持：`extreme_risk` 不是完全不能做，但也不支持默认放权；若后续继续研究，只允许定义“修复确认后 very small probe”的窄候选，不得直接升级成正式加速买入或全局放松规则 | 后续只做只读 compare / 条件卡设计；未补出更高置信正式证据前，不进入实现卡 |
| `candidate A(held_days>=5...)` 旧版 holding 候选 | 本文 `0.6.3 / 0.9` | 冻结 | 已确认其核心阈值与 opportunistic 真实样本结构失配；不再作为当前主线长跑对象 | 仅保留历史证据，后续如重开，必须以新候选身份重新立题 |
| `stable runtime override` 安全退役 | 本文 `4A` | 完成 | 退役边界、职责拆分、可接受损失范围与先退正式接线、再删实现的顺序都已按计划执行。`2026-05-21` 先完成第一段：正式 current 切到 `candidate model + override off`；随后完成第二段：删除 ranker runtime 分支、registry adopt 透传、factor matrix current_production override 快照、对应单测与一次性研究脚本，并把正式 registry current 配置壳一并清掉。保留内容只剩历史证据与研究结论，不再保留运行时正式能力。 | 后续只保留历史归因证据；若未来要重新引入同类 runtime override，必须以新任务重新立题，不得复活旧实现 |
| `style_fit shadow` formal retrain SSOT 对齐 | `fix-jiaqiang-2` + `PROJECT_CONTRACTS` | 完成 | 已完成三层收口：1）正式契约已明确 formal selector current 若为 4-trader mixed current，则 formal `style_fit shadow` retrain 必须按 mixed context 一次性产出 4 个 trader shadow；2）训练服务与周训入口已按该 mixed context 取 `previous_registry_metadata` / `selector_model_matrix_by_trader`；3）Docker 单测已补齐调度护栏，锁住“不能退回 targeted manifest 单 trader 误训”。当前不再把这项当待实现卡，只保留后续运行观测职责 | 仅保留运行观测；若未来语义再变，必须以新任务重新立题 |

#### 0.6.1A `explorer` 风格对齐任务卡（主线追踪版）

这一卡只服务一个目的：

- 防止后续把 `explorer` 的上游、reward、downstream 混成一件事；
- 也防止“已经写回文档，但后面没人继续跟”。

固定分工：

1. **主入口**
   - 统一由本文 `0.6.1` 追踪状态
2. **上游 current**
   - 已由本文主线推进到 `v5+50` 正式口径
   - 当前任务是稳定观察和必要的只读 compare，不再把它当候选口头悬挂
3. **downstream 评估**
   - 子入口是 `fix-jiaqiang-1`
   - 当前状态：`未实施`
   - 只允许做：
     - 解释层增强
     - 分状态小步 compare
     - 不与 selector / reward 同轮混改
4. **reward regression**
   - 子入口是 `fix-jiaqiang-2`
   - 当前状态：`未实施`
   - 只允许做：
     - `reward candidate` 车道内的第二轮 regression
     - 偏 `20d > 10d > 5d` 的修复后续航表达验证
   - 当前明确禁止：
     - 直接改正式 baseline reward
     - 和 downstream 正式放权同轮推进
     - 和 selector current promote 混改
5. **回写纪律**
   - 以后凡是 `explorer` 的：
     - 上游 current 状态变化
     - downstream 评估状态变化
     - reward regression 状态变化
   - 都必须同轮回写本文 `0.6.1`
   - 不允许只更新 `fix-jiaqiang-1 / 2` 子文档而不回写总表

#### 0.6.1B `style_fit shadow` formal retrain 对齐任务卡（主线追踪版）

这一卡只服务一个目的：

- 防止后续把 `style_fit shadow` 的 formal retrain 继续误当“随便拿一个 targeted manifest 就能训”的单 trader 动作；
- 也防止当前已经修到机器状态里的 4-trader mixed context 事实，后面又在周训或人工 refresh 时被静默打回单 trader shadow。

已确认事实：

1. 当前正式 selector current 不是单一 trader manifest：
   - formal current 以 `runtime_data/stock_selector_registry__global.json::current` 为准；
   - 它是一个按 trader 组装后的 mixed current。
2. `2026-05-21` 的手动 refresh 已证明：
   - 若直接按某个 targeted manifest 走 shadow retrain，结果会退化成单 trader shadow；
   - 只有按 registry current 的真实 4-trader mixed context 重训，才能得到可与 formal current 对齐的 supervised shadow。

固定分工：

1. **主入口**
   - 统一由本文 `0.6.1` 追踪状态。
2. **正式职责边界**
   - 这不是 selector promote，也不是 reward / downstream 工作；
   - 它只负责保证：formal selector current 对应的 `style_fit shadow` retrain 上下文正确、可追踪、不会降级成单 trader。
3. **当前状态**
   - `已完成`
   - 机器状态、正式契约、训练服务与周训调度护栏测试都已收口；
   - 后续只保留运行观测，不再作为当前主线待实现项。
4. **成功标准**
   - formal current 若是 4-trader mixed current，则 formal retrain 必须产出 `4` 个 trader 的 supervised shadow；
   - registry `current.metadata` 与 `runtime_data/tmp/style_fit_shadow_report_last.json` 必须指向同一 shadow version；
   - 不允许单 trader shadow 覆盖或冒充 4-trader formal current 对应的正式 shadow。
5. **回写纪律**
   - 后续凡是：
     - shadow retrain 入口修正
     - formal refresh 行为变化
     - registry / report 追踪字段变化
   - 都必须同轮回写本文 `0.6.1` 与 `fix-jiaqiang-2` 子表；
   - 不允许只改实现或只改机器状态，不改任务状态。

#### 0.6.2 统一最小验证包（避免重复验证）

这一节只服务一个目的：

- 后续各条实施线尽量复用同一套最小对照和验收口径；
- 除非任务目标不同，否则不再为每条线单独新建一套重验证流程。

统一原则：

1. **先复用现有 evidence，再决定是否补新验证**
   - 能直接复用 `oracle top` 覆盖率、平均排名、分状态命中率、`weighted_top10_avg_return`、真钱层 tail 的，不再另起新报表。
2. **先做最小只读对照，再决定是否进入实现**
   - 先回答主矛盾在哪一层，再决定改哪一层。
3. **同一轮只允许一个主问题进入正式改动**
   - 避免 selector、downstream、RL、held 同轮混改，导致 attribution 失真。
4. **子方案复用总入口的状态和验收口径**
   - `fix-jiaqiang-1 / fix-jiaqiang-2` 只有在目标明显不同或现有指标无法回答问题时，才补充额外验证。

默认复用的最小验证包：

- 上游送池 / 排序问题：
  - `oracle top` 覆盖率
  - 命中后平均排名
  - 4 档状态分层命中率
  - `weighted_top10_avg_return`
  - 真钱层 tail 是否恶化
- downstream 问题：
  - `raw vs formal` 配对收益差
  - final-vs-raw 压缩率
  - 回撤保护是否显著恶化
  - 主抑制层归因是否清楚
- 持有链 / held 问题：
  - 是否真实持仓命中过 oracle 强票
  - 持仓后的收益兑现 vs 卖飞/卖晚差异
  - 是否存在 trader 级稳定偏差

默认禁止：

- 为了“更完整”重复做一套口径相同的新报表
- 同一问题在总入口、子方案、实现卡里分别定义三套通过标准
- 还没回答主问题在哪一层，就先跑大规模重算或长回测
- 已能用现有只读数据回答的问题，再额外设计高成本验证链

只有以下情况，才允许补新验证：

- 现有口径无法区分“没送进池”和“进池排太后”
- 现有口径无法区分 guard / Team Gate / crowding 谁是主抑制层
- 现有口径无法判断真实持仓是否兑现收益

#### 0.6.2A `explorer v5+50` 配置对齐规则

这一节只回答一个问题：

- 仓库里哪些研究链、回测链、对比链应该对齐当前正式 `explorer v5+50`，以及在什么极窄边界下才允许保留旧 baseline。

先补一句容易误读的边界：

- 这里的“当前正式 `explorer v5+50`”优先指正式调度任务元数据、正式运行产物与相关单测已经对齐的 current 口径；
- 它不要求 registry `current.config` 里必须再显式挂一份同名 override；若以后要补 registry / manifest 留痕，应作为单独治理项推进，而不是把当前运行事实回退成“未落地”。

先固定一条总原则：

- **凡是结论会被用于判断“当前生产是否更优、是否可晋级、是否该继续实施”的链路，一律默认对齐当前正式 `v5+50`，并优先重跑 current 产物。**
- **旧 baseline 不再允许作为默认研究口径存在；只有在显式回答“相对旧系统历史基线，到底哪一层变强/变弱了”这类反事实问题时，才允许保留 `historical-baseline` 模式。**

固定分三类：

1. **必须跟正式 `v5+50` 对齐的链路**
   - 目标：读取“当前正式事实”，不要继续假定 explorer 还是旧宽池
   - 典型对象：
     - `zservices/jobs/data_update_scheduler/scheduler_*`
     - `zservices/trading/trading_plan_offline_evaluation_service.py`
     - `zservices/trading/promotion_evidence_service.py`
     - `zservices/training/rl_training_runtime.py`
     - `zservices/training/rl_training_runtime_data.py`
     - `zservices/training/stock_selection_quality_service.py`
     - `zservices/preflight/formal_evidence_summary_service.py`
     - `zservices/preflight/trading_plan_briefing_service.py`
   - 统一读法：
     - 这类模块如果消费 `runtime_data/*latest`、正式 history 或正式 stock selection snapshot，就应以当前正式 explorer `50 -> 20` 口径为准

2. **只有显式 `historical-baseline` 模式时，才允许保留旧 baseline 的链路**
   - 目标：只在做“历史归因 / 反事实对照”时保留旧基线，不让它污染当前生产评估
   - 典型对象：
     - `zservices/trading/team_gate_long_window_compare_service.py`
     - `zservices/trading/position_sizing_mode_offline_compare_service.py`
     - `zservices/trading/max_position_size_offline_compare_service.py`
     - `zservices/trading/exit_policy_offline_compare_service.py`
     - `zservices/trading/phase0_offline_compare_service.py`
   - 统一读法：
     - 这类链路不是默认保留旧口径，而是：
       - 若要评估**当前系统**，必须也提供 `formal-current` 重跑结果
       - 只有明确声明 `historical-baseline` 时，才允许拿旧基线做对照
     - 旧 baseline 的存在价值，只是帮助回答：
       - 以前为什么会觉得某方案更强
       - 当前改动到底修掉了哪一层历史问题
     - 旧 baseline 不能直接充当“当前生产更优”的证据

3. **必须显式声明运行模式的链路**
   - 目标：避免 replay / repair / shadow 看起来像正式，实际口径却混杂
   - 典型对象：
     - `zservices/trading/production_aligned_replay_service.py`
     - `tools/replay_weekly_stock_selection_history.py`
     - `tools/replay_weekly_offline_eval_history.py`
     - `tools/run_stock_selector_quality_repair.py`
     - 其他 `shadow / replay / backfill / tmp probe` 工具
   - 统一读法：
     - 运行前必须显式说明是：
       - `formal-current`
       - `historical-baseline`
       - `research-compare`
     - 其中默认推荐模式改为：
       - 评估当前生产：`formal-current`
       - 做历史归因：`historical-baseline`
       - 做候选方案 compare：`research-compare`
     - 不允许默认口径不写，事后再靠人工猜

补一条落地要求：

1. **当前所有会被继续引用的研究结论，若原产物建立在旧 explorer 宽池口径上，后续只要用于“当前是否值得继续实施”的判断，就应补一份 `formal-current` 重跑或 current-aligned replay。**
2. **旧产物可以保留，但必须降级成“历史证据 / 归因对照”，不能再直接当当前 promote 依据。**

人话：

- 当前系统好不好，必须按当前系统口径重跑；
- 旧 baseline 只在“回头复盘历史为什么会这样”时才有价值；
- 以后不再允许“默认沿用旧口径研究，然后拿去指导当前生产”。

#### 0.6.2B 当前仓库模块清单（按 `v5+50` 对齐要求）

这一节只服务一个目的：

- 把上面的规则压成可以直接执行的模块清单；
- 后续谁接手，都不用再重新判断一次“这个模块到底算 current 还是 historical”。

固定分三类：

1. **第一类：必须立即按 `formal-current` 使用或重跑**
   - 业务语义：
     - 这些模块的结论会直接影响“当前系统是否更优、是否可晋级、是否继续实施”
   - 当前对象：
     - `zservices/trading/trading_plan_offline_evaluation_service.py`
     - `zservices/trading/promotion_evidence_service.py`
     - `zservices/training/stock_selection_quality_service.py`
     - `zservices/trading/production_aligned_replay_service.py` 中的 `rebuild_all_with_current_incumbents`
     - `tools/replay_weekly_stock_selection_history.py` 若用于补当前正式快照
     - `tools/replay_weekly_offline_eval_history.py` 若用于刷新当前正式 offline-eval 证据
     - `tools/run_stock_selector_quality_repair.py` 若输出会被继续引用为当前 selector 修复判断
   - 执行要求：
     - 默认口径必须是 `formal-current`
     - 若历史产物仍建立在 explorer 旧宽池上，应补 current 重跑后再继续引用

2. **第二类：只允许显式 `historical-baseline` 保留旧口径**
   - 业务语义：
     - 这些模块的价值主要是做“历史归因 / 反事实对照”
     - 不是当前生产配置镜像
   - 当前对象：
     - `zservices/trading/team_gate_long_window_compare_service.py`
     - `zservices/trading/position_sizing_mode_offline_compare_service.py`
     - `zservices/trading/exit_policy_offline_compare_service.py`
     - `zservices/trading/max_position_size_offline_compare_service.py`
     - `zservices/trading/phase0_offline_compare_service.py`
     - `zservices/trading/trade_gate_offline_compare_service.py`
   - 执行要求：
     - 若只是回答“历史上开/关某机制到底发生了什么”，允许保留旧 baseline
     - 但若它们的结论要继续参与当前实施判断，必须再补一份 `formal-current` 或 current-aligned replay 结果

补充状态（2026-05-19，本轮已完成的用途边界治理收口）：

1. **第二类 compare 服务本体已全部补齐统一 `usage_contract`**
   - 已覆盖：
     - `team_gate_long_window_compare_service.py`
     - `position_sizing_mode_offline_compare_service.py`
     - `exit_policy_offline_compare_service.py`
     - `max_position_size_offline_compare_service.py`
     - `phase0_offline_compare_service.py`
     - `trade_gate_offline_compare_service.py`
   - 统一口径：
     - `result_usage_scope = historical_attribution_only`
     - `current_promote_guidance = not_valid_for_current_promote_without_formal_current_pair`
   - 含义：
     - 这些 compare 结果默认只回答“历史归因 / 反事实发生了什么”
     - 不能单独作为当前生产 promote / current implementation 依据

2. **主消费链已继续把边界往下游透传**
   - 已覆盖：
     - `position_sizing_mode_policy_service.py`
     - `weekly_governance_review_service.py`
     - `tools/diagnostics/weekly_governance_review.py`
     - `tools/refresh_bayes_evidence_closure.py`
     - `tools/diagnostics/position_sizing_rootcause_report.py`
   - 当前分层语义固定为：
     - compare batch / compare report：`historical_attribution_only`
     - policy SSOT：`position_sizing_mode_auto_policy_only`
     - rootcause / weekly governance / refresh closure：只读摘要或诊断，不是通用 current promote 证据

3. **本项到此停止继续横向扩散**
   - 当前不再继续把同类 `usage_contract` 治理扩到所有边缘 research / diagnostics 小工具
   - 原因：
     - 主 compare 产物
     - policy 聚合
     - weekly governance 读板
     - refresh closure 摘要
     - rootcause 诊断
     这几条高频主使用链已经收口完成
   - 后续只有在新增工具满足以下任一条件时，才重新打开本项：
     - 会读取第二类 compare 产物并生成新的“当前建议/当前结论”摘要
     - 会被周读板、promote 评审或正式实施讨论高频引用
     - 会把 historical compare 结果再次包装成看起来像 current judgment 的结论

3. **第三类：当前最需要补“模式声明”的链路**
   - 业务语义：
     - 这些链路本身支持 replay / 隔离 plan root / sandbox
     - 真问题不是不能研究，而是容易让口径混杂
   - 当前对象：
     - `zservices/trading/production_aligned_replay_service.py`
     - `tools/replay_weekly_stock_selection_history.py`
     - `tools/replay_weekly_offline_eval_history.py`
     - `tools/run_stock_selector_quality_repair.py`
   - 执行要求：
     - 后续继续使用时，必须显式标记：
       - `formal-current`
       - `historical-baseline`
       - `research-compare`
     - 默认优先 `formal-current`
     - 不允许再出现“脚本能跑，但事后说不清它到底代表哪套系统”的情况

当前最推荐的执行顺序固定为：

1. 先清第一类
   - 把会影响当前结论的 current 口径清干净
2. 再清第三类
   - 给 replay / repair 工具补模式声明，避免后面继续混口径
3. 最后才回头整理第二类
   - 把 historical-baseline 明确降级成“只供归因，不供当前 promote”
- 当前改动触碰了正式主链安全边界，必须补最小 compare / rollback 验证

#### 0.6.2C 第三阶段卡2：先修 `position_sizing` guard 主抑制，再看下游残余压缩（修订版设计）

这一卡只服务一个目的：

- 在不切正式默认模式、不新开第二套主链的前提下，
- 先追回默认正式链路里一批“被过早压成 0 或推进过慢”的买入利润；
- 优先用最小复杂度追到当前 raw-vs-formal 收益差中的高价值部分。

补充复核（2026-05-22，本轮二次核实后收口）：

1. **这张卡的第一版 current 结论需要纠正**
   - 之前的读法是：
     - `PositionSizing scoped guard` 放松已经命中主误杀点；
     - 只是后续 replay 没穿透出收益差
   - 本轮对纯净 A/B replay 逐票复核后确认：
     - 这个读法不够准确
     - 当前 A/B 无收益差的直接原因不是“放开后被更下游吃掉”
     - 而是同一层里先 `guard passed`，后又被 `bounded_by_trading_policy_adjusted_target` 当场压回 `0`

2. **current-incumbent 20 交易日 A/B 窗口里，主拒绝链首先是 `TradingPolicy`**
   - 统计窗口：
     - `2026-04-20 ~ 2026-05-20`
     - 同 incumbents、同账户快照、同 20 交易日 replay，只切 scoped guard 开/关
   - 新开仓买入且最终 `target_position = 0` 的样本：
     - 共 `10` 个
   - 分桶结果：
     - `8` 个属于 `entry_threshold_reject`
     - `2` 个属于 `curve_or_exposure_budget_zeroed`
   - 这 `10 / 10` 全部同时满足：
     - `policy_applied = true`
     - `override_reason = trading_policy_target_zeroed`
     - `single_target_delta_exceeds_guard` 也命中
   - 当前读法：
     - current 口径里并不存在“纯 guard 单独误杀、放开后就能直接变成订单”的主样本群
     - 当前真正先要拆的是 `TradingPolicy` 的新买入拒绝链

3. **这次 scoped guard 修订的 A/B 结果，实际上被同层 policy 约束自我抵消**
   - 纯净 A/B 实际发生变化的只有 `5` 个 symbol：
     - `2026-05-14`: `300604.SZ`, `601138.SH`
     - `2026-05-18`: `000021.SZ`, `000066.SZ`, `301308.SZ`
   - 它们在 ON 版本里的共同特征是：
     - `learning_intent_governed_apply_guard.status = passed`
     - `scoped_new_buy_entry_relaxation_applied = true`
     - 但 `final_target_position` 仍然是 `0`
     - 原因统一落在：
       - `bounded_by_trading_policy_adjusted_target`
   - 这意味着：
     - 这次 replay 还没有真正把行为变化放行到最终有效目标仓位
     - 更没有穿透到订单或收益层

4. **正式历史样本也支持“先拆 policy，再谈 guard”**
   - 正式 `reports/trader_plans` 的近端样本（`2026-04-30 ~ 2026-05-20`）里：
     - 同口径样本共 `11` 个
   - 分桶结果：
     - `8` 个是 `entry_threshold_reject`
     - `3` 个是 `curve_or_exposure_budget_zeroed`
   - 当前读法：
     - guard 不是完全没有问题
     - 但当前真实业务问题已经不能再被简化成“只修 guard 就能追回利润”

5. **本卡当前状态收口**
   - `PositionSizing scoped guard relax`：
     - 可保留为语义修正 / diagnostics 清理候选
     - 当前不成立为第三阶段卡2的收益主修题
   - 原 `Phase A = 先修 guard`：
     - 不再作为当前默认主线
   - 新的当前主线应改为：
     - **先拆 `TradingPolicy` 新买入拒绝链 rootcause**
     - 再做只针对该拒绝链的隔离 compare
     - 只有当 policy 子层证据成立后，才决定是否需要继续触碰 guard / scheduler

当前固定读法：

1. **这不是 `order_builder` 主修题**
   - 当前真实计划日只读归因已表明：
     - 主损耗先发生在 `policy_original_target_position -> final_target_position`
     - 次损耗发生在 `final_target_position -> scheduled_target_today`
     - `scheduled_target_today -> order` 当前没有形成新增主损耗
   - 因此本卡不应先改 `order_builder` 末端执行逻辑。

2. **这不是正式默认模式切换卡**
   - 不改：
     - `PositionSizing = market_regime_position_overlay_v1`
     - `RebalanceScheduler = learning_intent_successor_v1`
     - `ExitPolicy = enforce(5d, require_ack=true)`
   - 只允许修正上述既有正式链路内部的行为过度保守问题。

3. **这不是全面追平 raw 的大改卡**
   - 当前目标不是一次性追平全部差值；
   - 而是先以最小复杂度追回其中 `0.85 ~ 0.95` 目标区间内最可能的高价值部分；
   - 若复杂度明显升高或泛化性变差，应在第一段正贡献后停止，不升级成更大重构。

当前执行顺序（以本轮复核后的最新口径为准）：

1. **先拆 `TradingPolicy` 新买入拒绝链**
   - 先区分：
     - `entry_threshold_reject`
     - `curve_or_exposure_budget_zeroed`
     - 以及是否还存在其他 current 子层
   - 目标不是先放宽所有 policy
   - 而是先回答：
     - 哪一层真的解释了当前默认正式链路的主要新买入缺口

2. **再做只针对 `TradingPolicy` 拒绝链的隔离 compare**
   - 必须保持：
     - 同 incumbents
     - 同账户快照
     - 同 replay 窗口
   - 只允许切明确子层，不得把多层改动混在一起

3. **最后才决定 guard / scheduler 是否还要继续修**
   - 如果 policy 子层已经解释大多数 current 样本：
     - guard 降级为语义修正 / 兼容清理
   - 如果 policy 子层拆完后仍残留稳定的 `guard-only` 样本：
     - 再单独回到 guard 卡

当前最推荐的下一张实施卡（低风险高收益优先）：

1. **卡2A：`entry_threshold_effective` 上界钳制到 score ceiling**
   - 本地数据支持：
     - `policy_entry_score` 当前历史最大值就是 `1.0`
     - 但 `2026-05-18` 正式与 current replay 都出现了：
       - `entry_threshold_effective = 1.02`
       - 结果是当日所有新买入票数学上都不可能通过阈值
   - 当前读法：
     - 这比“全局统一降低 entry_delta”更像明确 BUG / 公式越界
     - 也是比大范围 policy 放宽更低风险的第一修题点
   - 推荐最小实现：
     - 只在 `TradingPolicy` 内把 `entry_threshold_effective` 钳制到 `1.0`
     - 同时在 diagnostics 写明：
       - `entry_threshold_raw_before_ceiling`
       - `entry_threshold_ceiling_applied`
       - `entry_threshold_ceiling = 1.0`
   - 预期收益：
     - 至少能救回 `score = 1.0` 但被 `threshold > 1.0` 错杀的样本
     - 当前近端 formal/current 样本里，最直接命中的是 `2026-05-18` 的 `000021.SZ / 000066.SZ`
   - 当前明确不做：
     - 不同步全局降低 `entry_delta_score`
     - 不同步改 `curve / budget / cash_deployment`
     - 不同步触碰 `PositionSizing / Scheduler`

   - `2026-05-22` 实施与复核结果：
     - 代码已落地：
       - `TradingPolicy` 内新增 `POLICY_ENTRY_SCORE_CEILING = 1.0`
       - `entry_threshold_effective = min(entry_threshold_raw, 1.0)`
       - diagnostics 新增：
         - `entry_threshold_raw_before_ceiling`
         - `entry_threshold_ceiling`
         - `entry_threshold_ceiling_applied`
     - 纯净 research A/B replay 复核确认：
       - 真正发生业务变化的是 `default` 全局计划，不是 seat 级 `trading_plan_opportunistic / trend`
       - `2026-05-18`：
         - `000021.SZ`
         - `000066.SZ`
       - `OFF`（不钳制）时：
         - 两票都在 `trading_plan_default.json` 被压成 `target_position = 0`
         - `override_reason = trading_policy_target_zeroed`
       - `ON`（钳制到 `1.0`）时：
         - 两票都恢复到 `target_position = 0.3`
         - `default` 计划新增两笔买单
     - 同日还确认了一个关键评估口径问题：
       - 旧 `offline_eval` replay 会把 `target_position <= 0` 的信号直接丢掉
       - 结果是“压成 0 的退出语义”没有被回放，组合会错误地长期抱住旧仓位
       - 这就是第一轮看起来“计划变了但收益不变”的直接原因之一
     - 已同步修复评估口径：
       - `generate_trading_plan_offline_evaluation_report` 现已像 `paper_trading` replay 一样保留 zero-target exit 语义
       - 已补针对性回归测试，防止以后再次把 `target=0` 静默丢掉
     - 在修正后的 20 交易日 `formal-current` offline eval 下：
       - `default__20 total_return`：
         - `OFF = 1.4015%`
         - `ON = 2.6907%`
         - 提升约 `+1.2892%`
       - `default__20 max_drawdown`：
         - `OFF = -2.1816%`
         - `ON = -1.3873%`
       - `default__20 trade_count`：
         - `OFF = 79`
         - `ON = 82`
       - 其余 `stable / trend / opportunistic / explorer` 的 20d 指标未见变化
     - 当前收口：
       - 卡2A 不再是“仅逻辑修正”
       - 已可定义为第三阶段卡2的低风险正贡献修题
       - 下一步应转去：
         - `curve_or_exposure_budget_zeroed`
         - 以及 `TradingPolicy` 其余新买入拒绝子层的隔离 compare

2. **卡2B：若卡2A 证据不足，再单独评估“高阈值尖峰日的条件化放宽”**
   - 只在卡2A 完成后再判断
   - 当前不推荐直接做全局 `entry_delta_shift = -0.03 / -0.06`
   - 原因：
     - 现有 `trading_policy_tuning_last.json` 显示该 60 日窗口里，`entry_delta_shift` 三档结果完全一致
     - 说明“全局统一降阈值”不是稳定有效的通用旋钮

第一轮修订版旧结论（当前仅保留归档；若与上面的 `2026-05-22` 补充复核冲突，以补充复核为准）：

1. **近期正式样本里，主抑制层首先是 `position_sizing.learning_intent_governed_apply_guard`**
   - 只读统计范围：
     - `2026-05-12 / 14 / 15 / 18 / 19 / 20`
   - 统计口径：
     - 正式 `trading_plan_default.json`
     - 仅看“有买入意图（`increase / active_buy`）、`local_intended_target_position_before_position_sizing > 0`、但最终 `target_position = 0`”的样本
   - 统计结果：
     - 共 `9` 个样本被压成 `0`
     - `9 / 9` 全部命中：
       - `position_sizing_guard:single_target_delta_exceeds_guard`
   - 当前读法：
     - 当前真实主损耗先发生在：
       - `policy_original_target_position -> final_target_position`
     - 而且是 `position_sizing` guard 直接把一批买入票压成了 `0`

2. **`team_seat_budget` Phase A 修的是实题，但不是当前正式主链的主抑制层**
   - 已完成的只读核对表明：
     - `owned_signal_count = 0 && shared_signal_count > 0` 的真实命中很少
     - 近期重点样本日里基本没有命中
   - 进一步核对 `plan_inputs.default.portfolio_context.seat_state_snapshot` 后可见：
     - 一部分 named seat 即使 budget history 看起来受限，
       正式计划仍会通过 fallback 补回正的 `approved_buying_power / deployable_cash`
   - 当前读法：
     - Phase A 可以保留为“已做且合理的低频边缘修题”
     - 但不应继续把它当成当前卡2的主推进方向

3. **`rebalance_scheduler` 当前更像第二层压缩，不是最近正式样本里把票直接压成 `0` 的首要根因**
   - 当前真实计划日只读归因已表明：
     - 主损耗先发生在 `policy_original_target_position -> final_target_position`
     - 次损耗才发生在 `final_target_position -> scheduled_target_today`
   - 当前读法：
     - `scheduler` 仍值得后续复核
     - 但不应在 guard 主问题未拆干净前，抢跑成为当前卡2主修题

第一轮 guard 主修版最小实现方案（当前不再作为默认执行顺序，只保留归档）：

##### Phase A：先修 `position_sizing` 的 `single_target_delta_exceeds_guard`

- 目标：
  - 先解决近期正式样本里最稳定、最集中的“买入票被直接压成 `0`”主抑制层
  - 只修 `learning_intent_governed_apply_guard` 的过硬约束，不改正式模式名
- 允许触碰：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py`
  - 与 guard 行为直接相关的最小测试
  - 必要 diagnostics / 文档同步
- 禁止触碰：
  - 正式默认模式名
  - `team_gate / exit_policy / order_builder` 主职责
  - `RL reward / observation / action_space`
  - 新开第二套 `position_sizing` 主链
- 推荐最小读法：

##### 0.6.2C 收口（2026-05-23）

这一轮之后，第三阶段当前可以按下面的边界正式收口：

1. **已完成并进入正式代码 / 正式口径的部分**
   - 卡2A：`entry_threshold_effective` 上界钳制到 `1.0`
   - `offline_eval` 零目标退出语义补齐
   - 正式 `default/team` 与 `paper_active` 的边界修复
   - `TradingPolicy` 新买入门槛基准修正：
     - 当前持仓若缺少可比分数，不再按 `0` 参与 q20 基准，避免把正式门槛错误拉低

2. **已明确不再作为第三阶段当前主线继续推进的部分**
   - `PositionSizing scoped guard relax`
     - 当前不成立为第三阶段卡2收益主修题
   - 卡2B：高阈值尖峰日条件化放宽
     - 当前证据不足，不进入下一张正式实现卡
   - `entry_delta_score` 全局下调
     - 不是当前稳定有效的正式旋钮
   - `target_cash_ratio / deployment_fraction`
     - 方向存在，但当前已验证档位不适合进入正式实现卡

3. **当前剩余问题的正确读法**
   - 当前 residual 已不应继续混在第三阶段原卡里追：
     - `601669.SH / 601766.SH` 这类增量更像账户级 `max_daily_turnover_buy`
     - `301308.SZ` 这类高价股残差更像 `seat budget + lot-size`
     - 近期更多 partial-buy case 直接卡在 `target_position -> 100股整手`
   - 人话：
     - 这些已经不再是同一张“TradingPolicy 新买入拒绝链修题卡”里的问题；
     - 若继续追，必须转成新的执行层 / 预算层职责卡。

4. **阶段三剩余部分是否还值得继续在原卡里推进**
   - 当前判断：**不值得继续在第三阶段原卡里推进**
   - 原因：
     - 已经拿到明确正贡献的正式规则修复；
     - 剩余问题已分化到不同职责层；
     - 再继续把它们压回同一张卡，只会提高复杂度、降低收口质量。

5. **后续若要继续，只允许两种方式**
   - 方式 A：阶段三正式结束，只保留历史证据，不再扩卡
   - 方式 B：把 residual 单独转卡，例如：
     - `seat budget / lot-size / order allocation`
     - `账户预算残差 vs seat 执行残差`
   - 当前状态：
     - `fix-jiaqiang-1 12D` 已作为方式 B 的首张承接卡建立

当前收口结论固定为一句话：

- **第三阶段主修题已完成；剩余部分不再值得在原卡里继续推进，应停止扩张并按职责转卡。**
  - 只对明确高频误杀场景做隔离修订
  - 优先围绕：
    - `policy_original_target_position = 0.30`
    - successor 候选落在 `0.11 ~ 0.23`
    - 现行 `max_single_target_delta = 0.05` 直接触发 block
  - 推荐先做：
    - 只读 compare / shadow 候选
    - 优先覆盖 `trend / opportunistic`
    - `strong / normal` 优先
  - 当前不推荐：
    - 一步取消整个 hard guard
    - 一步把所有 trader / 所有状态统一放宽
    - 先把 Team Gate、crowding 或 scheduler 责任混进 guard 修题

##### Phase B：再隔离下游残余压缩来源

- 目标：
  - 在 guard 主抑制层放松后，再看剩余损耗是不是主要来自：
    - `rebalance_scheduler`
    - Team Gate
    - crowding
    - final allocation / shared symbol 约束
- 允许触碰：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py`
  - 下游只读 diagnostics / compare 工具
  - 与其直接相关的最小测试
- 禁止触碰：
  - 正式默认模式名
  - `order_builder` 订单整数手 / 现金 / 费用语义
  - 把 seat budget、guard、Team Gate 职责偷偷塞回 scheduler
- 推荐最小读法：
  - 只在 Phase A 证明 guard 放松后仍有明显残余压缩时再进入
  - 继续坚持“有条件提速”，不做全局统一提速
  - 当前不推荐：
    - 直接把全局 `max_trade_fraction_per_day` 一刀切调大
    - 为 scheduler 新开正式模式
    - 在还没拆清主抑制层前，把 scheduler 当成收益主修题

影响面分析（本卡固定必查）：

1. **直接生产者**
   - `trading_plan_generation_service_position_sizing`
   - `team_seat_budget_snapshot_service`
   - `trading_plan_generation_service_rebalance_scheduler`

2. **直接消费者**
   - canonical default/team 计划生成主链
   - `trading_plan_default.json`
   - `diagnostics.position_sizing`
   - `diagnostics.team_seat_budget`
   - `diagnostics.rebalance_scheduler`

3. **间接消费者**
   - `trading_plan_brief`
   - `profit_path_diagnostics`
   - downstream compare / replay / rootcause 工具
   - 周评审与研究读板

4. **明确不应受影响的模块**
   - `PositionSizing` 正式模式选择
   - `ExitPolicy` 正式 apply 语义
   - `RL reward / observation / action_space / training_label`
   - 正式 latest/history/manifest 的模式契约

5. **数据源与约束来源**
   - `reports/trader_plans/*/trading_plan_default.json`
   - `runtime_data/team_seat_budget_history/*.json`
   - 本地账户 / seat ledger / account exposure 事实
   - 本地计划 diagnostics 与 offline-eval 结果

最小验证顺序固定为：

1. **先做只读 no-write compare**
   - 先回答：
     - `0.30 -> 0.00` 的票是否明显减少
     - `policy_original_target_position -> final_target_position` 压缩是否先明显下降
     - 是否主要改善集中在 `trend / opportunistic @ strong / normal`

2. **再做隔离链路 replay / compare**
   - 重点看：
     - `20d total_return`
     - 最大回撤
     - 换手
     - 拥挤度 / 主题集中度
     - `final_target_position -> scheduled_target_today` 是否仍存在显著残余压缩
   - 当前不要求所有指标同时变好；
     但必须明确 guard 放松后的收益改善是否足以覆盖新增风险。

3. **最后才考虑正式接线**
   - 若只读 compare 不能证明主损耗减少，禁止直接进正式；
   - 若收益提升接近噪音，默认停止继续扩改。

推荐验收指标：

- `policy_original_target_position -> final_target_position` 压缩量下降
- `0.30 -> 0.00` 的买入票数量下降
- `final_target_position -> scheduled_target_today` 压缩量若仍明显存在，再单独立下游卡
- `20d total_return` 有实质改善
- 最大回撤不出现不可接受的新恶化
- `theme_crowding` 仍能保留安全底线，不出现明显失控扩仓

回滚方式固定为：

1. 代码回滚：
   - 单独回退本卡涉及的 `trading_plan_generation_service_position_sizing.py`
   - 或单独回退 `team_seat_budget_snapshot_service.py`
   - 或单独回退 `trading_plan_generation_service_rebalance_scheduler.py`
2. 行为回滚：
   - 先撤销下游残余压缩隔离，再撤销 guard 修订
   - 不需要切换正式默认模式名
3. 文档回滚：
   - 同轮回写本文 `0.6.1` 总表状态与本卡结论

当前固定停止条件：

- 如果 guard 修订的只读 compare 不能明显减少 `0.30 -> 0.00` 样本，
  则不自动进入更复杂的下游 Phase B
- 如果下游 Phase B 的收益改善小于噪音、但换手或回撤明显变差，
  则停止，不再为追平 raw 继续扩大修改面
- 如果实现开始触碰 `ExitPolicy / RL reward` 主职责，
  说明任务已越界，必须停止并重新立题

### 0.7 前 1~5 项的实现前检查表与数据验收指标

这一节只服务一个目的：

- 后面若从 `0.6` 进入实现，先用这里做最小检查和验收；
- 不再临时口头补规则。

#### 1. `opportunistic` 上游送池补强

- 实现前检查：
  - 当前研究是否仍明确指向 `amount_ratio_10v10 / volume_ratio_10d / volume_ratio_10v10 / energy_confirm_uptrend`
  - 是否仍以“候选池漏失”为第一矛盾，而不是先改持有
  - 是否明确区分“真主升”和“高波动假爆发”
- 数据验收指标：
  - `oracle top` 候选池覆盖率提升
  - 命中后平均排名前移
  - `strong / normal` 与 `short_risk / extreme_risk` 分层命中率不恶化
  - `weighted_top10_avg_return` 与真钱层 tail 不恶化

#### 2. `explorer` 上游送池补强

- 实现前检查：
  - 是否仍以“修复成功、回踩质量、二次确认”作为主方向
  - 是否继续使用现有结构/energy 代理，而不是直接写未来真值
  - 是否明确区分“高质量修复”和“高波动乱试”
  - 是否先修正前段真实消费字段，而不是只在后段 selector 或 reward 上补语义
  - 是否避免继续让 explorer 前段默认依赖 `return_20d` 粗代理充当“修复确认”
- 数据验收指标：
  - 修复型 `oracle top` 样本覆盖率提升
  - 命中后平均排名前移
  - `strong / normal / short_risk / extreme_risk` 分层下覆盖率不出现明显单侧恶化
  - 不把高波动乱试样本错误抬成前排核心

补充事实（2026-05-18 只读核对）：

1. `trader_universe_policy` 当前 explorer 前段角色契约仍写成：
   - `avg_amount_60d`
   - `volatility_20d`
   - `return_20d(repair_zone_preference)`
2. baseline 真实权重也仍是：
   - `avg_amount_60d=0.30`
   - `return_20d=-0.25`
   - `volatility_20d=0.60`
   - 并额外对负 `return_20d` 给正向修复偏置
3. 当前全局 challenger 只给 `opportunistic` 配了 `per_trader.policy_weights`
   - 还没有给 `explorer` 单独接入前段修复型字段
4. 但正式 v11.1 特征契约已经明确：
   - `trend / opportunistic / explorer` 应优先使用
     - `amount_ratio_10v10`
     - `volume_ratio_10v10`
     - `energy_confirm_uptrend`
     - `energy_stall_risk`
     - `quiet_pullback_quality`
   - 且继续排除 stable 专用 `relative_strength_20d / volume_ratio_10d`

当前直接结论：

- `explorer` 的第一补强点不是先改 reward
- 而是先让前段 candidate_generation 真正开始消费“修复质量 / 二次确认 / 缩量回踩质量”这类代理字段
- 这属于高收益、低绕路的当前主线动作

补充事实（2026-05-18 只读代理复核）：

1. 这轮额外用本地真实历史数据做了一个 **代理层 explorer oracle top10 对照**：
   - 时间：`2025-01-02 ~ 2026-05-15`
   - 可对照日：`88`
   - 事件数：`880`
   - oracle 口径：按项目现有 `structural_repair_v1 + explorer 多周期权重` 复算每日 top10
   - 候选池口径：使用 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` 中当日 explorer `candidate_universe`
   - 边界：这是 **补充代理统计**，不是 `21.3` 原 focused 拆解的完全同口径复刻
2. 这轮代理统计里，`hit` 相比 `candidate_miss` 更明显具备：
   - 更高的 `amount_ratio_10v10`
   - 更高的 `volume_ratio_10v10`
   - 更高的 `energy_confirm_uptrend`
   - 更低的 `energy_stall_risk`
3. `quiet_pullback_quality` 在这轮 explorer 全样本代理统计中 **没有表现为适合单独正向加分的裸因子**：
   - `candidate_miss` 均值反而高于 `hit`
   - 更适合保留为条件型辅助信号，不能直接当主驱动

当前更收敛的第一版字段建议：

- 正向主字段：
  - `amount_ratio_10v10`
  - `volume_ratio_10v10`
  - `energy_confirm_uptrend`
- 反向 guard：
  - `energy_stall_risk`
- 条件型辅助：
  - `quiet_pullback_quality`
    - 只建议在“已有量能确认 / 修复确认”成立后再小权重使用
    - 不建议单独把它抬成 explorer 前段主加分项

补充事实（2026-05-18 接线与防假生效复核）：

1. 当前 `candidate_generation` 的配置接线并不是只支持 `opportunistic`
   - `resolve_candidate_generation_config_for_trader()` 已确认会按：
     - `per_trader.default`
     - `per_trader.<trader>`
     逐 trader merge 生效配置
   - `trader_universe_policy.py` 当前也已改成：
     - **任意数值型 `policy_weights` 字段，只要 stock pool 里真有该列，就会真实进入 `_policy_score`**
2. 当前正式主线默认只读取 registry 的 `current`
   - `challenger` 只会在 scheduler 中额外跑一条 `shadow` 链
   - 并单独落盘到：
     - `runtime_data/candidate_history/*__shadow_<version>.json`
   - 所以如果只盯正式 `current` 快照，本来就看不到 challenger 新字段是否生效
3. 当前最容易制造误判的地方，不再是“打分器完全不支持新字段”
   - 而是 **对外候选分数留痕 `candidate_scores_by_trader[*].factors` 仍只暴露老 4 项**
     - `avg_amount_60d`
     - `float_mv_billion`
     - `volatility_20d`
     - `return_20d`
   - 即使新字段已真实进入 `_policy_score`，这里也不会显示出来
   - 当前真正可靠的生效证据，应看：
     - `diagnostics.per_trader.<trader>.policy.used_fields`
     - `diagnostics.per_trader.<trader>.policy.degrade_reason`
4. 这也解释了前面为什么会出现“配置写了很多新字段，但看起来还是老逻辑”的现象
   - 一部分是当时前段实现还没改成通用字段消费
   - 另一部分是 **正式 current / shadow challenger 本来就是两条落盘链**
   - 再叠加 `factors` 解释层仍旧字段化，外部很容易把“看不见”误读成“没进分”

当前对 `explorer` 的第一版最小实施入口，应收敛为：

1. 不新开机制
2. 直接沿用现有 registry 结构，在：
   - `runtime_data/candidate_generation_registry__global.json`
   - `challenger.config.per_trader.explorer.policy_weights`
   写第一版修复型 challenger
3. 第一版只建议放入“可直接线性消费”的高置信字段：
   - `avg_amount_60d`
   - `return_20d`
   - `volatility_20d`
   - `amount_ratio_10v10`
   - `volume_ratio_10v10`
   - `energy_confirm_uptrend`
   - `energy_stall_risk`
4. `quiet_pullback_quality` 当前 **不建议进第一版最小 challenger**
   - 原因不是它永远没用
   - 而是当前前段只支持直接加权，还不支持“先确认修复，再小权重加分”的条件型消费
   - 在没有条件 gating 的情况下，先把它放进去，性价比不高，也容易误抬普通高波动回踩

第一版 shadow 起始权重草案（只作只读 compare 起点，不是 formal 结论）：

- `avg_amount_60d: 0.30`
- `return_20d: -0.20`
- `volatility_20d: 0.55`
- `amount_ratio_10v10: 0.35`
- `volume_ratio_10v10: 0.35`
- `energy_confirm_uptrend: 0.30`
- `energy_stall_risk: -0.25`

补充状态（2026-05-18）：

- 以上第一版权重草案已挂入：
  - `runtime_data/candidate_generation_registry__global.json`
  - `challenger.config.per_trader.explorer.policy_weights`
- 同时把 challenger 版本名从偏误导的：
  - `cg_fix_fengge1_opportunistic_v1`
  收口为：
  - `cg_fix_fengge1_opportunistic_explorer_v1`
- 这样后续新产生的 shadow 快照不会再给人“这版 challenger 只服务 opportunistic”的错误印象
- 当前 formal `current` 未变，仍是：
  - `cg_fix_fengge1_v1`
- 因此当前状态应理解为：
  - **explorer 第一版 shadow 接线已完成，下一步进入只读 compare，而不是继续补接线**

当前对其他 trader 的同类隐患边界，也一并固定：

1. `stable / trend / explorer` 当前没有发现“per_trader 配了却完全 merge 不进去”的独立结构性 bug
2. 但只要后续给任何 trader 新增前段字段，都必须同时核对：
   - `shadow/current` 看的是不是同一条链
   - `policy.used_fields` 是否真的出现该字段
   - `degrade_reason` 是否出现 `missing_column_for_weight:*`
3. 对四个 trader 都仍然存在的共同隐患是：
   - `candidate_scores_by_trader[*].factors` 仍偏老口径
   - 它更适合当“简版回看信息”，不适合继续当“新字段是否真的进分”的唯一证据

#### 3. `stable` 上游送池 + 排序补强

- 实现前检查：
  - 是否仍以“利润保留型强票”为研究目标，而不是直接塞未来路径字段
  - 是否已有可实时代理字段去逼近续航质量和回撤可控性
  - 是否同时覆盖送池与排序，而不是只改一层
- 数据验收指标：
  - `oracle top` 覆盖率提升
  - 排序前置率提升
  - `strong / normal` 下真钱层 tail 改善
  - `extreme_risk` 不出现明显恶化

#### 4. `trend` 上游送池 + 排序补强

- 实现前检查：
  - 是否仍以“真趋势延续识别 + 假突破过滤”为主
  - 是否已有可解释的假突破代理字段，而不是只写抽象原则
  - 是否同时覆盖送池与排序
- 当前只读验证补充（2026-05-20）：
  - 已确认当前正式 `candidate_generation current` 只有 `explorer` 挂了 `per_trader` 配置，`trend` 当前仍无正式前段专属配置；
  - 已确认当前正式 `trend` 前排真钱层显著偏弱，问题优先级高于 reward / downstream；
  - 因此 `trend` 当前最小正式修题应先落在：
    - `candidate_generation per_trader challenger`
    - 再看 selector 排序残差
  - 当前不建议先复制 `stable selector rerank v4` 这类运行时 selector override。
- 数据验收指标：
  - `oracle top` 覆盖率提升
  - 排序前置率提升
  - `strong / normal` 下真钱层 tail 改善
  - “看起来强但留不住利润”的样本占比下降

#### 4A. `stable` runtime override 的长期边界与退出条件

- 当前事实：
  - `stable_selector_rerank_v4` 是 **selector 最终排序层** 的一条 runtime override；
  - 它不是周训自然产出的训练 manifest，也不是 4 个 trader 的通用模式；
  - 当前只作用于 `stable`，且只在显式开启配置时生效。
- 这条 override 的职责边界：
  - 只修“边界位次误杀”；
  - 不替代 `candidate_generation`；
  - 不替代下一轮训练/特征/label 修题；
  - 不外溢成 `trend / opportunistic / explorer` 的默认治理方式。
- 当前可接受它存在的原因：
  - `stable` 当时已确认：
    - 前段有一部分更像“利润保留型强票”的候选被抬进来；
    - 但最终 selector 边界位次仍把它们压掉；
  - 因此用一个薄的、可回滚的 runtime 修正先补正式 current，是合理的过渡方案。
- 它的结构性风险：
  - 参数是静态的，不会自己训练更新；
  - 虽然会读取当天正式四档市场状态，并在 `normal` 下附加一层波动 guard，
  - 但它不会自动随周训、市场风格、标签变化自适应调参；
  - 长期保留会增加解释成本、训练外行为层复杂度和维护负担。
- 固定读法：
  - 这是 **过渡性补丁**，不是长期理想结构；
  - 后续优先目标应是：
    1. 把该规则尽量前移到 `candidate_generation`
    2. 或吸收到下一轮 `stable` selector 训练/特征/样本权重里
    3. 当模型本体已能稳定接住这类票后，移除该 runtime override
- 最小退出条件：
  1. `stable` 前段和/或训练层已能稳定识别“利润保留型强票”；
  2. 关闭 `stable_selector_rerank_v4` 后，正式 `top12` 不再明显丢失这类边界好票；
  3. 关闭后 `stable` 的 `oracle top` 覆盖率、排序前置率、真钱层 tail 不明显恶化；
  4. 有明确回滚方式：重新打开 `current.config.stable_selector_rerank_v4`。
- 当前推荐退役结构：
  - `candidate_generation / selector`：
    - 负责尽量把 override 当前救回来的“利润保留型强票”前移进正式送池与排序；
    - 接住“选到谁”的主体能力；
  - `stable reward regression`：
    - 负责接住“拿多久、何时卖”的剩余能力；
    - 重点放在 `10d/20d` 利润保留、回吐惩罚、不过早卖；
  - `downstream`：
    - 只保留风险底线与极端状态保护；
    - 不负责替代 selector 的送钱能力，也不负责替代 reward 的持有表达。
- 当前可接受的退役标准：
  - 不要求 `candidate_generation / selector` 100% 复刻 override 全部效果；
  - 可以接受少量边界位次修饰能力损失，前提是：
    1. 真钱主增益没有丢；
    2. 结构更简单；
    3. 周训 / 状态分流 / reward lane 更容易继续接力；
    4. 对动态市场的适应性高于长期静态 override。
- 当前不可接受的退役方式：
  - 为了删 override，把“利润保留型强票”的正式识别能力一起丢掉；
  - 把本该由 `reward / 持有` 解决的问题，硬塞回 selector；
  - 把本该由 `downstream` 负责的极端风险保护，偷渡回 selector / reward。
- 当前关于“能不能直接删 `v4/override` 代码”的固定结论：
  - **不能现在删。**
  - 原因不是情绪上保守，而是当前代码仍有真实消费者：
    1. 正式 registry `current.version_id` 仍显式挂着 `stable_selector_rerank_v4`
    2. runtime ranker 仍会读取 `_runtime_selector_config.stable_selector_rerank_v4`
    3. 单测、registry 透传和多份只读研究脚本都还在消费这条能力
  - 因此安全退役必须分两步：
    1. **先退正式接线**
       - 先让正式 current 不再依赖 `stable_selector_rerank_v4`
       - 并完成最小观察，确认真钱主增益没有被误删
    2. **再删实现代码**
       - 一次性清掉 registry 透传、ranker 分支、测试与研究脚本
       - 避免出现“正式已停用，但实现和契约半残留”的维护噪音
  - 在这一步完成前：
    - 允许继续保留现有实现
    - 不允许再把这套 runtime override 扩散复制到其他 trader
- 第一段正式切换任务卡（只切正式接线，不删实现）：
  - 目标：
    - 把 `stable` 正式 current 切到 `candidate model + override off`
    - 验证 `profit-first` 口径下，是否已经可以不用 `v4` 继续跑正式
  - 建议切换形态：
    1. targeted adopt：
       - `runtime_data/stock_selection_lgbm_ranker/2026-05-20_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260521_000531.json`
       - 只替换 `stable`
    2. override 状态：
       - 不删代码
       - `current.config.stable_selector_rerank_v4.enabled = false`
       - 第一段先保留整段配置，只把 `enabled` 显式改成 `false`
       - 原因：这样 auto-promotion 后续仍会保留“关闭态”，不会被周训静默重新打开
  - 同步文件：
    - `runtime_data/stock_selector_registry__global.json`
    - `runtime_data/stock_selector_factor_matrix.json`
    - `README.md`
    - 本文 `4A`
  - 最小验收：
    1. current 里 `stable` 模型路径已切到 `20260521_000531`
    2. runtime config 里 `stable_selector_rerank_v4.enabled == false`
    3. factor matrix `current_production` 与 registry 一致
    4. 与当前 `current_on` 相比，`20d` 真钱主增益不出现材料性恶化
    5. `stable` 大回撤保护没有出现新的明显缺口
  - 回滚：
    1. 直接回退 registry history 到上一版 current
    2. 或重新把 `stable_selector_rerank_v4.enabled` 打回 `true`
  - 当前边界：
    - 这一步只回答“正式是否还需要开着 override”
    - 不回答“代码能不能删”
    - 代码删除必须等第一段切换稳定后再做第二段
  - `2026-05-21` 执行结果：
    1. current 已切到：
       - `lgbm_ranker__2026-05-20__selector_quality_repair__lgbm_train_20260521_000531`
    2. `stable` 正式模型路径已切到：
       - `stable__selector_quality_repair__lgbm_train_20260521_000531.pkl`
    3. `stable_selector_rerank_v4.enabled == false`
    4. factor matrix `current_production` 已同步到同一版本
    5. 当前状态已从“任务卡”进入“正式观察期”
- 当前量化拆分结论（只读研究）：
  - `base -> stable-lite`：
    - `5d avg_delta_mean = +0.0033`
    - `10d avg_delta_mean = +0.0018`
    - `20d avg_delta_mean = -0.0005`
    - 读法：前段风格更像“利润保留型强票”，但真钱改善多数还停留在候选层，没有稳定传到最终 `top12`
  - `stable-lite -> stable selector boundary rerank v4`：
    - `5d avg_delta_mean = +0.0012`
    - `10d avg_delta_mean = +0.0038`
    - `20d avg_delta_mean = +0.0055`
    - 且 `promoted_future20d_mean = +0.1129`，显著高于被挤出的边界票
    - 读法：override 当前救回的，主要是 selector 边界位次里真正更赚钱的少量票
- 已完成关闭 override 的 retire preflight：
  - 脚本：
    - [tools/tmp_stable_selector_override_retire_preflight_20260520.py](/G:/gp/trad/tools/tmp_stable_selector_override_retire_preflight_20260520.py)
  - 结果文件：
    - [runtime_data/tmp/stable_selector_override_retire_preflight_20260520.json](/G:/gp/trad/runtime_data/tmp/stable_selector_override_retire_preflight_20260520.json)
  - 范围：
    - 跨 `2024/2025/2026` 的 `18` 个正式四档窗口
  - 结果：
    - `selected_changed_days = 6/18`
    - 直接关闭 override（`off`）相对开启（`on`）的均值变化：
      - `5d avg_delta_mean = -0.0007`
      - `10d avg_delta_mean = -0.0014`
      - `20d avg_delta_mean = -0.0035`
    - `20d avg_better_days = 1/18`
  - 当前读法：
    - 这已经把“直接关掉 override 会损失多少真钱层能力”的边界量化出来了；
    - 结论不是“override 可直接退役”，而是“当前不能直接退役，但已经具备进入承接设计与最小 no-write compare 的条件”；
    - 也就是说，这条线已经从原则讨论推进到可执行设计阶段，不再停留在抽象风险判断。
- `2026-05-20` 承接 compare 已完成并收口：
  - 已新增脚本：
    - [tools/tmp_stable_selector_override_forward_recovery_probe_20260520.py](/G:/gp/trad/tools/tmp_stable_selector_override_forward_recovery_probe_20260520.py)
  - 目标：
    - 量化 `forward_only_off` 相对 `current_off / current_on / forward_plus_override` 的恢复比例；
    - 直接回答“上游 alone 能接住多少 override 增益”。
  - 结果：
    - `forward_plus_override_vs_forward_only_off`：
      - `selected_changed_days = 0`
      - 各 horizon 均值变化约 `0`
    - `forward_only_off_vs_current_on`：
      - `20d avg_delta_mean = -0.00393`
    - `forward_only_off_vs_current_off`：
      - `20d avg_delta_mean = -0.00048`
  - 读法：
    - `stable-lite` 上游前移后，旧 override 在 lite universe 上已经**不再额外加分**；
    - 但 `forward_only_off` 的 `20d` 仍追不平当前正式 `current_on`；
    - 因此结论不是“override 已无价值”，而是：
      1. 当前 override 的剩余增益，不再体现在“lite universe 上再挂一层 rerank”；
      2. 真正缺的是 **谁来承接这些边界好票的最终 selected 能力**。
  - 已完成承接画像归因：
    - 脚本：
      - [tools/tmp_stable_override_carryover_probe_20260520.py](/G:/gp/trad/tools/tmp_stable_override_carryover_probe_20260520.py)
      - [tools/tmp_stable_override_selector_rank_probe_20260520.py](/G:/gp/trad/tools/tmp_stable_override_selector_rank_probe_20260520.py)
    - 结果文件：
      - [runtime_data/tmp/stable_override_carryover_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/stable_override_carryover_probe_20260520.json)
      - [runtime_data/tmp/stable_override_selector_rank_probe_20260520.json](/G:/gp/trad/runtime_data/tmp/stable_override_selector_rank_probe_20260520.json)
    - 关键发现：
      - 当前被 override 救回的票，`6/6` 全都还在 `forward_only_off` 的 `candidate_top20` 里；
      - 但 `6/6` 都没有进入 `forward_only_off` 的最终 `selected_top12`；
      - 这些票在 `forward_only_off` selector 中的 raw rank 大多落在：
        - `28~94`
      - final rank 还会再被 style-fit 继续压后：
        - 典型 `rank_shift_final_minus_raw = +9 ~ +20`
        - `score_delta_from_style_fit` 多为明显负值
    - 当前主因读法：
      - 这说明承接点已经不是“上游有没有把票送进来”；
      - 而是 **selector / ranker 本体没有把这批 stable 边界好票排进前列**；
      - `style-fit` 会继续压它们，但它更像次级放大器，不是唯一主因。
  - 当前运行层补充结论：
    - 已确认 `scheduler_iofast` 确实是更快的正确容器，不是误用：
      - 单窗口 `forward_only_off` 基准：
        - `app` 容器约 `26.9s`
        - `scheduler_iofast` 约 `7.5s`
      - 读法：
        - `iofast` 对这类任务约有 `3x~4x` 的真实提速。
    - 因此后续这类长 compare 的默认运行建议固定为：
      1. 优先 `scheduler_iofast`
      2. 不再用过短的 `2min / 10min` 包裹超时去判断“逻辑失败”
      3. 需要长 compare 时，默认放宽到更合理的长超时口径，或在容器内直接跑完
  - 当前阶段性读法：
    - 不影响大方向判断：
      1. `base -> stable-lite` 已说明上游风格前移成立；
      2. `current_on -> current_off` 已说明直接关 override 会掉真钱；
      3. `stable-lite -> override v4` 已说明当前主增益主要还在边界位次修正层；
      4. 新补的承接画像又进一步说明：
         - 当前剩余主矛盾已经收口到 selector / ranker / style-fit 承接层，
           不是继续补上游 top20。
- 因此当前退役优先级固定为：
  1. 先设计“如何让 selector / 训练层接住这批边界好票”的方案；
  2. 再做关闭 override 的 no-write compare；
  3. 不建议在还没做承接 compare 之前，直接尝试删 override。
- `2026-05-20` 最小承接任务卡：
  1. **先做 selector / training 承接，不再继续补上游 `top20`**
     - 因为 override 救回票 `6/6` 都已在 `forward_only_off candidate_top20` 里；
     - 当前缺的是“最终谁把它们排进 `selected_top12`”，不是“谁把它们送进池子”。
  2. **selector raw ranker 是第一优先**
     - 当前救回票 raw rank 主要落在 `28~94`；
     - 说明第一优先不是改 runtime override 本身，而是让模型本体先把这批票推进到更靠前的 raw rank。
  3. **training / label / sample-weight 优先级高于继续加字段**
     - 因为这批票的关键画像，在当前特征链里已经基本存在：
       - 更高 `return_20d / relative_strength_20d`
       - 更高 `trend_persistence_10d`
       - 更浅 `pullback_from_20d_high`
       - 较低到中等 `volatility_20d`
       - 更大 `float_mv_billion / avg_amount_60d`
     - 所以下一轮更高性价比的动作，应优先是：
       - selector 训练样本重权
       - label / target 对“利润保留型强票”的表达修正
       - 而不是先扩新字段或再补前段 gate。
  4. **style-fit 只做第二层残差核查**
     - 因为这批票 final rank 仍常被再压 `+9~+20` 位；
     - 但前提是 raw rank 先有明显改善；
     - 若 raw rank 仍在 `28~94`，先改 style-fit 收益通常不高。
  5. **最小 no-write 验收顺序固定为：**
     - 先做 selector/training 承接方案只读 compare；
     - 再看关闭 override 后，`selected_top12` 是否还能接住这批票；
     - 只有达到这个条件，才允许进入 override 退役 compare。
  5.1 **当前最小承接 compare 入口固定**
     - 第一优先不新造验证器，直接复用现有 `run_stock_selector_quality_repair.py` 的单 trader label compare 入口；
     - 第一枪固定用：
       - `selector_stable_drawdown_aware_compounding_quality_v2`
     - 原因：
       - 它复用当前已正式支持的 `stable_compounding_quality_floor_v1` 标签语义，不额外发明新训练老师；
       - 更贴近当前 override 救回票的共同画像：
         - `return_20d / relative_strength_20d` 更高
         - `trend_persistence_10d` 更高
         - `pullback_from_20d_high` 更浅
         - `volatility_20d` 低到中等
         - `float_mv_billion / avg_amount_60d` 更大
       - 人话：先验证“利润保留型强票”能不能被训练层自然前移，而不是先复制 runtime rerank 逻辑。
     - 第二优先才考虑：
       - `selector_stable_profit_capture_no_cap_v1`
     - 只在第一枪出现“过度偏平滑、真钱不够强”的迹象时再上；
       否则不要同时跑多条 stable 标签支线。
  5.2 **当前最小承接 compare 的对照组固定**
     - `current_on`：
       - 历史第一段切换前的 `override on` 对照口径
     - `current_off`：
       - 历史第一段切换前、关闭 override 的同模型口径
     - `candidate`：
       - 新的 stable selector/training paired-control 候选
       - 要求 **override 关闭**
     - 最小要回答两个问题：
       1. 新候选相对 `current_off`，能否把原来 override 救回的边界好票自然推前；
       2. 新候选相对 `current_on`，真钱层差距是否已缩到“可以接受的残差”，而不是继续明显掉收益。
  5.3 **stable 承接 compare 的成功标准固定**
     - 不是要求 100% 复刻 override；
     - 但至少要同时满足：
       - override 救回票不再大多卡在 `raw_rank 28~94`
       - `final_rank` 不再被 style-fit 普遍再压 `+9~+20`
       - 关闭 override 后，相对 `current_on` 的 `20d` 均值损失明显收敛
       - `stock_selection_quality_summary_by_trader.stable` 的 `20d / 60d` 不出现“只变平滑、真钱更弱”的退化
     - 若出现“回撤更浅但真钱明显更差”，这轮只记为反证，不得当退役依据。
   5.4 **`2026-05-20` 第一枪承接 compare 结果**
     - `selector_stable_drawdown_aware_compounding_quality_v2` 已完成 paired-control：
       - `top10_20d: -0.0663 -> +0.1039`
       - `top10_60d: -0.1611 -> +0.2340`
       - `breadth_20d_ex: -0.0048 -> +0.0165`
       - `breadth_60d_ex: -0.0323 -> +0.0353`
       - `dd_avg: 0.1797 -> 0.1537`
       - `dd_worst: 0.8903 -> 0.5403`
     - 当前固定读法：
       - 这一步已经足够证明“训练层有希望自然前移利润保留型强票”；
       - 但它还不是 override 可退役证据，因为还没回答：
         1. 关闭 override 后，原来救回票是否真的进入 `selected_top12`
         2. `raw_rank 28~94` 与 `final_rank +9~+20` 的边界压制是否真的明显收敛
     - 因此下一步只允许继续做：
       - `current_on / current_off / candidate(override off)` 的最小 no-write compare
       - 以及对应 symbol 级承接核查
     - 在这一步完成前：
       - 不得宣称 override 可以退役
       - 也不得提前把主线切到 `stable reward regression`
  5.5 **`2026-05-21` 第二枪承接 compare 纠偏结果**
     - 产物：
       - [tools/tmp_stable_selector_candidate_override_off_compare_v2_20260521.py](/G:/gp/trad/tools/tmp_stable_selector_candidate_override_off_compare_v2_20260521.py)
       - [runtime_data/tmp/stable_selector_candidate_override_off_compare_v2_20260521.json](/G:/gp/trad/runtime_data/tmp/stable_selector_candidate_override_off_compare_v2_20260521.json)
     - 这一步的关键纠偏：
       - 旧的一次性 compare 曾写出 `candidate_off` 相对 `current_off` 为 `0` 增益；
       - 现已确认那次只是改了 manifest 路径字段，没有真正替换 `payload["model"]`，因此技术口径错误，不能继续引用。
     - 用正确 candidate payload 重跑后的真实结果：
       - override 当前救回票总计仍是 `6` 只；
       - `candidate_off` 仍是 `6/6` 都能保留在 `candidate_top20`；
       - 但 `0/6` 能自然进入 `selected_top12`；
       - `candidate_off` 的 `selected_top12` 在 `18/18` 个窗口都与 `current_off`、`current_on` 不同；
       - 相对 `current_off`：
         - `5d avg_delta_mean ≈ +0.32pp`
         - `10d avg_delta_mean ≈ +0.32pp`
         - `20d avg_delta_mean ≈ +2.93pp`
       - 相对 `current_on`：
         - `5d avg_delta_mean ≈ +0.32pp`
         - `10d avg_delta_mean ≈ +0.18pp`
         - `20d avg_delta_mean ≈ +2.59pp`
       - `20d` 分状态大致为：
         - `normal ≈ +3.32pp`
         - `short_risk ≈ +3.47pp`
         - `extreme_risk ≈ +4.11pp`
         - `strong ≈ -1.10pp`
     - 当前固定读法改为：
       - `stable` 训练层方向不只是“可能对”，而是当前 candidate 新模型整体真钱已经明显更强；
       - 但它并不是按 override 同职责把那 `6` 只边界票接回 `selected_top12`；
       - 因此 override 还不能按“等价替代已成立”口径直接退役；
       - 下一步只允许继续补 `candidate_off vs current_on/current_off` 的 `raw_rank / final_rank / style-fit` 边界承接归因，不再重复争论旧的假 `0` 增益结论。
     - `2026-05-21` 又补了 `rank bridge` 只读归因：
       - [tools/tmp_stable_candidate_override_rank_bridge_probe_20260521.py](/G:/gp/trad/tools/tmp_stable_candidate_override_rank_bridge_probe_20260521.py)
       - [runtime_data/tmp/stable_candidate_override_rank_bridge_probe_20260521.json](/G:/gp/trad/runtime_data/tmp/stable_candidate_override_rank_bridge_probe_20260521.json)
     - 已由数据支持的进一步结论：
       - 那 `6` 只 override 边界票在 `current_off` 下本来也不是 `13/14` 名附近的轻边界票；
       - 它们在 `current_off` 的 `raw_rank` 平均约 `56`、`final_rank` 平均约 `67.8`；
       - 到 `candidate_off` 后反而进一步掉到：
         - `raw_rank` 平均约 `111.2`
         - `final_rank` 平均约 `116.3`
       - `6` 只里：
         - `0/6` 进入 `candidate_off final_top12`
         - 只有 `1/6` 进入 `candidate_off final_top20`
       - 这批票在 `current_off` 的 `final_rank` 平均会被 style-fit 再压约 `+11.8` 名；
       - 到 `candidate_off` 后平均只再压约 `+5.2` 名。
     - 因此当前主因进一步收口为：
       - **不是 style-fit 在 candidate 新模型里把这 6 只票临门一脚压掉；**
       - **而是 candidate 新模型的 raw rank 本身就没有打算把它们放进前排。**
     - 同时也要避免误读：
       - `candidate_off` 整体真钱更强，不等于“那 6 只 override 票其实不重要”；
       - 但对业务目标的优先级必须改正：
         1. **第一目标是整体更赚钱、尾部风险不过度恶化**，不是复刻 override 当年救过的具体符号；
         2. candidate 新模型已经换成了一套整体更赚钱的前排票型，这是当前最重要的正证据；
         3. 那 `6` 只 override 票现在更适合作为“模型盲区解释样本”，而不是 candidate 新模型必须逐只接回的硬验收项；
         4. 所以下一步该补的是：
            - `profit-first` 口径下，candidate 新模型是否已经足够强到可以作为 override 退役主候选；
            - 以及 `raw_rank` 还遗漏了哪类“利润保留型边界好票”；
            - 而不是继续把“是否接回 override 同票”当成主目标。
  6. **建议直接排出的低性价比方向：**
     - 不先扩新字段；
     - 不先改 `candidate_generation`;
     - 不先尝试“弱化 override 看能不能自然过渡”；
     - 因为现有数据已表明，当前缺口主要不在这些层。
- 禁止扩散：
  - 不因为 `stable v4` 这次有效，就默认给 4 个 trader 都各挂一层 selector rerank；
  - `trend` 当前先修 selector / raw ranker mismatch，不先复制 rerank 结构；
  - 只有在后续明确证明“前段已修、训练已修、仍只剩边界误杀”时，才允许把 rerank 作为极小例外再讨论。

#### 5. 按 trader / 状态评估 downstream 放权候选

- 实现前检查：
  - 是否仍只聚焦：
    - `trend / opportunistic @ strong / normal`
    - `stable @ extreme_risk`
  - 是否仍明确：
    - `explorer` 暂不作为统一放权对象
    - 不做全局一刀切放权
  - 是否能分开识别：
    - `single_target_delta_exceeds_guard`
    - final target 压缩
    - Team Gate / crowding 约束
- 数据验收指标：
  - `raw vs formal` 配对收益差改善
  - 回撤保护不显著恶化
  - `trend / opportunistic` 在 `strong / normal` 下 final-vs-raw 压缩率下降
  - `stable` 只在 `extreme_risk` 下评估是否存在“压得过头”的缓解

### 0.8 当前补充调研收口：holding / downstream 还需要看到什么

这一节只回答两个问题：

1. `holding / held` 当前还能下到什么结论；
2. `downstream` 下一步 shadow 实验到底该怎么设计，才不会又走成一刀切。

#### 0.8.1 holding / held 当前结论

当前可以固定的结论：

1. **`holding / held` 仍不是第一主线**
   - `held_action_score_report_last.json` 仍是：
     - `formal_use_allowed=false`
     - `held_action_source_mode=supervised_shadow`
   - 说明当前 held 仍是影子证据，不是正式行为入口。

2. **当前 held 证据强弱分化很大，不能统一推进**
   - `stable`：
     - `22` 条 held 动作
     - 同向仅 `4` 条
     - 同向率约 `18.2%`
   - `trend`：
     - `2` 条 held 动作
     - 同向 `2` 条
     - 但样本太少
   - `opportunistic`：
     - `2` 条 held 动作
     - 同向 `0` 条
   - `explorer`：
     - `15` 条 held 动作
     - 同向 `11` 条
     - 同向率约 `73.3%`

3. **这还不够把 holding 升成正式主线**
   - 全体样本只扫描到 `90` 个交易日里 `41` 条 held 动作；
   - 总同向率约 `41.46%`；
   - 当前只能支持：
     - `explorer` 继续保留观察价值；
     - `stable / opportunistic` 先不要推进正式 held 修题；
     - `trend` 继续补样本，不做结论升级。

4. **对“卖早”也只能收口到这个程度**
   - 代理层证据说明：一旦 oracle 强票当天已经命中，后续并没有出现特别强的一日游现象；
   - 但这仍不是正式持仓账本终稿；
   - 因此当前更准确的口径是：
     - **先看上游漏票和 downstream 压缩**
     - **holding 只保留为下一阶段补证据线**

#### 0.8.2 downstream shadow 实验设计

当前 downstream 不建议直接正式改，而应先按下面顺序做 shadow / paired-control：

1. **Phase A：先隔离 `single_target_delta_exceeds_guard`**
   - 目标：
     - 判断 `trend / opportunistic @ strong / normal` 的主要压缩，是不是先来自 target guard
   - 做法：
     - 只改 guard 候选，不动正式 cash / risk / exit 主链
     - 继续使用 research account / formal replay / raw adapter replay 口径
   - 通过标准：
     - 配对收益改善
     - 回撤不显著恶化
     - final-vs-raw 压缩率下降

2. **Phase B：再隔离 Team Gate / crowding / final allocation**
   - 目标：
     - 判断 guard 放松后，剩余压缩是不是主要还来自 Team Gate、shared symbol、crowding 或 final allocation
   - 做法：
     - 保持上游输入不变，只拆分下游约束来源
   - 通过标准：
     - 能明确哪一层继续压利润
     - 不把保护层责任和执行层责任混在一起

3. **Phase C：只对明确正贡献的状态做有限放权**
   - 当前只推荐候选：
     - `trend / opportunistic @ strong / normal`
     - `stable @ extreme_risk` 只评估“是否压得过头”
   - 当前不推荐：
     - `explorer` 做统一放权对象
     - `short_risk / extreme_risk` 做全局放松
     - 自动加仓、提高仓位上限、扩大正式预算

4. **当前 shadow 实验统一禁止项**
   - 不写回正式 `runtime_data/accounting`
   - 不改正式默认配置
   - 不把 shadow 结果包装成 governed-safe 正式证据

### 0.9 新人可执行的实施卡片（最小版）

这一节只服务“新人能否稳定实施”。

原则：

- 每张卡片都只给最小写入范围；
- 明确禁止触碰范围；
- 默认先做研究/paired-control，再谈正式接线。

#### 卡片 A：`opportunistic` 上游送池补强

- 目标：
  - 提高历史最强爆发票的送池率和前排排序位置
- 建议先看文件：
  - `zservices/data/stock_behavior_runtime.py`
  - `share/utils/stock_selection_feature_builders.py`
  - `strategies/stock_selector_lgbm_ranker.py`
  - `tests/unit/share/utils/test_stock_selection_feature_builders.py`
  - `tests/strategies/test_stock_selector_lgbm_ranker.py`
- 禁止先碰：
  - `trading_policy`
  - `position_sizing`
  - `held_action`
  - 正式账户 / 正式 latest 指针
- 第一轮只允许做的写入范围：
  - `stock_behavior` 相关特征构建
  - selector 可读入的现有特征组合或排序使用方式
  - 与上述改动直接相关的最小测试
- 第一轮建议先做的 3 件事：
  1. 核对 `amount_ratio_10v10 / volume_ratio_10d / volume_ratio_10v10 / energy_confirm_uptrend` 当前是否已稳定进入 `opportunistic` 实际生效特征链
  2. 补一轮只读对照，确认历史最强爆发票当前究竟是“没送进候选池”还是“进池但排位太后”
  3. 只在不引入未来字段的前提下，补强右侧确认与真爆发过滤代理
- 第一轮只读对照当前结论：
  - 现有文档内已可复用证据显示：
    - `candidate_miss` 约 `86.55%`
    - `ranking_miss` 约 `7.85%`
    - `hit` 约 `5.61%`
  - 对应总表口径：
    - 候选池覆盖率约 `7.61%`
    - 候选池漏失率约 `92.39%`
    - 命中后平均排名约 `87.48`
  - 当前应先把它理解为：
    - **主损失先在候选池漏失**
    - 排序也有问题，但不是第一轮主矛盾
  - 当前链路补充判断：
    - `candidate_generation` 前段主要仍由 trader universe policy 的基础字段收敛候选池，核心更像 `avg_amount_60d / volatility_20d / return_20d` 一类前段治理
    - `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend` 已进入正式 LGBM ranker 的实际生效列，但这更像候选池内的后段打分能力
    - 曾做过一轮最小 `per_trader` 配置试挂，最早容器只读对照显示：当前 candidate_generation 读取到的 stock pool 阶段缺少 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / relative_strength_20d`
    - 后续已补通 `stock_behavior -> stock_pool_manager -> candidate_generation` 的前段供数链路；当前容器复核已确认这些字段现在已经“可供读取”
    - 但进一步做实现级只读验证后，当前又确认了一个更关键的事实：
      - `trader_universe_policy.py` 的 `opportunistic` 前段真实打分实现，实际只显式消费 `avg_amount_60d / volatility_20d / return_20d`（以及通用分支下可选的 `float_mv_billion`）
      - 把 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / relative_strength_20d / energy_stall_risk / quiet_pullback_quality` 在配置里权重拉到极高，前段 top50 排名与 `_policy_score` 仍完全不变
      - 这说明这些字段当前在 `opportunistic` candidate_generation 前段里属于“配置已声明、实现未真正消费”的状态
    - 本轮已完成最小机制修正：
      - `candidate_generation` 前段打分已改成按配置通用消费数值字段，不再依赖手工给每个新字段补 `if col == ...`
      - `used_fields` 已从“配置里声明的字段”改成“实际进入 `_policy_score` 的字段”
      - 缺失列仍显式写入 `missing_column_for_weight:*`，避免静默假生效
      - 针对性 Docker 测试已通过：`tests/unit/zservices/test_trader_universe_policy_thresholds.py`
    - 在实现口径修正后重新跑 `2025-11-26 / 2025-12-01 / 2025-12-19 / 2025-12-23` 四个历史窗口，当前 challenger 已出现本质变化：
      - `used_fields` 已明确包含 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / relative_strength_20d`
      - top10 不再只是轻微换位，而是多个窗口接近全量换票
      - 说明新增爆发字段现在已经真实进入前段排序
    - 但修正后的真实结果并不支持立即晋级：
      - `2025-11-26`：top10 / top20 的 `10d / 20d / 60d` 收益都明显转弱，回撤也没有同步改善
      - `2025-12-01`：top10 / top20 的中短期收益基本不占优，但 `60d` 有一定改善
      - `2025-12-19`：top10 / top20 的 `10d / 60d` 明显转弱，只有 `20d top10` 略好于 baseline
      - `2025-12-23`：top10 的 `10d / 20d` 显著改善且回撤更好，但 `60d` 仍不占优；top20 改善幅度也不稳定
      - 综上，这版 challenger 更像“更激进、更分裂”，而不是“稳定更优”
    - 因此，前面那版 challenger 的历史窗口差异，不能解释成“新增爆发字段已经把票抬进来了”；更准确的解释应是：
      - challenger 当前真实生效的，仍主要只是 `avg_amount_60d / return_20d / volatility_20d` 三字段权重变化
      - 新增爆发字段更多是相关性共现，而不是当前前段排序变化的直接成因
    - 但最新历史窗口前瞻对照（`2025-11-26 / 2025-12-01 / 2025-12-19 / 2025-12-23`）显示：
      - top10 层面经常只是轻微换位，收益改善不稳定
      - top20 层面在部分窗口能抬高 `10d / 20d / 60d` 平均收益
      - 但多数改善伴随更深的 `20d / 60d` 平均回撤
    - 进一步把这 4 个窗口里 challenger 新增票 vs baseline 被替票做逐票配对后，已由数据支持的结论是：
      - challenger 新进票整体明显更像“强放量 + 强右侧确认 + 更高波动”的票：相对被替票，`amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend` 平均都更高，`volatility_20d` 也更高
      - 但这里应明确区分“共现”与“因果”：在当前实现里，这些字段更像被换票后的伴随画像，不是当前前段排序差异的直接打分来源
      - 当前真正直接驱动前段换票的，仍主要是三字段权重变化；而这些变化带来的结果，更像“放松了部分高流动性/高波动弹性票的进入方式”，不是“新增爆发字段已被前段精确消费”
      - 因此，当前问题已经从“字段没供上来”升级成“字段供上来了，但前段实现没真正用上”
    - 因此该配置当前仍只应保留为 challenger 研究候选，不能误读成已经具备 formal current 的晋级证据
    - `candidate_history` 的 78 期正式快照里，`opportunistic` 生效 policy 始终只有 `avg_amount_60d / return_20d / volatility_20d`，没有出现额外前段爆发代理字段，也没有 degrade
    - 同一批快照里，前排存在明显“常驻票占坑”现象：`300308.SZ` 在 78/78 期都进入 top10，且有 61/78 期直接排在 top1；`300502.SZ` 在 77/78 期进入 top10
    - 更关键的是，这种前排常驻并不等于真爆发前置：top1 股票里约 `55.13%` 的样本当日 `return_20d` 仍为负，说明前段当前更像“高流动性 + 可交易波动优先”，而不是“右侧确认后的真爆发优先”
    - 但这也不支持“把常驻高流动性票一刀切踢掉”：已有 `opportunistic` 前排 diff 样本显示，某些换票试验虽然把旧前排票换掉了，却把更多后续 `20d/60d` 更差、回撤更大的票换进来；例如 `2025-12-01 / 2025-12-03 / 2025-12-08 / 2025-12-22 / 2025-12-23` 这些样本里，`300308.SZ` 被换出后，候选新增票整体并没有更强，甚至更差
    - 因此，第一轮正确方向不是“去高流动性化”，而是**减少低质量常驻占坑，同时只把真正更像爆发右侧确认的票抬进前段前排**
    - 因此不能把“ranker 已接入 energy 字段”误读成“前段送池问题已经解决”
- 第一轮禁止扩写项：
  - 不新增第二套 selector 主链
  - 不把“爆发”直接写成未来收益标签
  - 不顺手混改 `explorer / stable / trend`
- 完成前必须回答：
  - 这次改动主要修的是候选池漏失，还是排序落后
  - 新增或调整的字段，是否全部来自当前可实时获得数据
  - 是否已经看到至少一项核心验收指标改善，而不是只多了说明材料
- 通过标准：
  - `oracle top` 覆盖率提升
  - 命中后平均排名前移
  - `strong / normal` 与 `short_risk / extreme_risk` 分层命中率不恶化
- 停止扩改条件：
  - 如果第一轮对照发现主问题并不在 `opportunistic` 上游送池
  - 或者补强后覆盖率/排位都没有改善
  - 则先回写 `fix-celue-1` 总表，不继续顺手扩成更大改动

#### `opportunistic` 第一轮最小落地建议

- 保留：
  - `avg_amount_60d` 作为流动性底座
- 追加：
  - `return_20d` 的轻度正向偏置
- 已供前段读取、但当前 `opportunistic` 实现尚未真实消费：
  - `amount_ratio_10v10`
  - `volume_ratio_10v10`
  - `energy_confirm_uptrend`
  - `relative_strength_20d`
- 暂不动：
  - `amplitude_mean_20d` 这类纯弹性观察项先不作为第一轮主抓手
  - `limit_up_like_freq_60d / crash_tail_ratio_20d` 先保留为观察项，不做一刀切删除
- 解释：
  - 先减少低质量常驻占坑，再把真右侧确认票抬到前排
  - 不做“去高流动性化”，只做“去低质量占坑化”
  - 当前不是“字段还没供上来”，也不是“这版权重已经真实证明不稳”，而是：
    - 字段已经供上来；
    - 且本轮已修正 `opportunistic` 前段实现，使这些字段后续可被真实纳入 `_policy_score`
  - 本轮完成真实历史窗口复核后，当前最优先动作已从“验证字段是否生效”切换为“收缩 challenger 激进度”
  - 此时再做第二版 challenger，优先方向应是：
    - 不是继续加大爆发权重；
    - 而是引入 `energy_stall_risk / quiet_pullback_quality` 这类反假爆发 guard，或整体下调爆发字段权重，减少全量换票
  - 已完成一轮小样本只读权重网格后，当前最值得保留的收缩版候选是：
    - **`v4_guard_heavier`**：在收缩爆发权重的同时，适度加强 `energy_stall_risk` 惩罚与 `quiet_pullback_quality` 奖励
  - 但这仍只是研究候选，不支持直接晋级：
    - 按 4 个历史窗口汇总，`v4_guard_heavier` 的 `top10` 平均 `20d / 60d` 收益改善最好
    - `top20` 的 `20d / 60d` 收益也优于当前 `v1 challenger`
    - 但 `top20` 的 `20d / 60d` 平均回撤仍比 baseline 更深
  - 因此当前更准确的结论是：
    - 收缩 + guard 的方向是对的；
    - 但还没收敛到“稳定更优、可 formal promote”的程度
  - 进一步按“收益增量是否值得接受回撤增量”来看，本地数据当前支持的边界是：
    - `top10 / front-row`：
      - 以 `v4_guard_heavier` 为代表的收缩版候选，平均 `20d / 60d` 收益增量为正，且新增回撤幅度相对可控
      - 这说明对 `opportunistic` 这类高波动角色，front-row 的更强进攻是**可以研究接受**的
    - `top20`：
      - 虽然收益也有提升，但新增回撤仍偏大，当前还不足以证明“更赚钱到值得接受”
      - 因此更宽的 candidate 深度暂不适合一起放大进攻
  - 这给当前职责边界一个更清晰的约束：
    - `candidate_generation / selector`：
      - 负责把“更值得冒险的高波动票”限制在更窄的 front-row，而不是整段 top20 一起激进化
    - `held / 止盈 / 持股周期判断 / 交易控制`：
      - 更适合处理“高波动票回撤难免，但是否应更早止盈、缩短持有周期”的问题
      - 这一层可以作为后续 RL / held / execution 线的研究边界，但本轮不强塞进前段评分逻辑
  - 但这条 holding 边界也要避免被过度简化：
    - 本轮继续用本地统一行情对 `baseline / v4_guard_heavier` 的 `top10 / front-row` 逐票补齐 `5d / 10d / 20d / 60d` 后，
    - `baseline` 的最佳持有期落在 `5d / 10d` 的比例约 `55%`
    - `v4_guard_heavier` 的最佳持有期落在 `5d / 10d` 的比例只约 `42.5%`
    - 同时 `v4_guard_heavier` 的平均收益表现是：
      - `ret_10d_mean ≈ 11.83%`
      - `ret_20d_mean ≈ 9.26%`
      - `ret_60d_mean ≈ 10.44%`
      - 明显强于 baseline 的 `ret_60d_mean ≈ -0.01%`
  - 因此当前不能再把 `opportunistic front-row` 简化成“默认统一 `5-10` 天兑现”：
    - 更准确的高置信边界应是：
      - **front-row 强票默认不支持统一更早止盈**
      - **只有少数极端爆量后续航接不上的票，才适合研究更快兑现**
  - 当前逐票画像上，真正更偏短兑现的样本，更像：
    - `energy_confirm_uptrend` 很高
    - `amount_ratio_10v10 / volume_ratio_10v10` 极高
    - 但 `20d / 60d` 接续明显变差
    - 人话：更像“短线爆量冲一下”的票，而不是“选对后可以继续拿的 front-row 强票”
  - 进一步用 `v4_guard_heavier top10/front-row` 的 40 个样本做最小规则穷举后，当前最值得保留的**短兑现研究候选**不是单因子，而是更窄的组合：
    - 候选 A：`amount_ratio_10v10 >= 8.0` 且 `return_skew_20d < 0.5`
      - 命中 `7` 个样本
      - `short_best_ratio ≈ 85.7%`
      - `ret_10d_mean ≈ 17.63%`
      - `ret_20d_mean ≈ 1.21%`
      - `ret_60d_mean ≈ 2.37%`
    - 候选 B：`amount_ratio_10v10 >= 8.0` 且 `turnover_spike_freq_20d >= 0.35` 且 `return_skew_20d < 0.5`
      - 命中 `6` 个样本
      - `short_best_ratio ≈ 83.3%`
      - `ret_10d_mean ≈ 22.81%`
      - `ret_20d_mean ≈ 4.09%`
      - `ret_60d_mean ≈ 5.01%`
  - 这组结果说明：
    - **单看爆量不够**
    - 更像要同时满足：
      - 已经极端放量
      - 且近 20 日收益结构并不平顺，存在“偏左尾 / 非持续抬升”的味道
    - 人话：不是所有强爆发票都该快卖，而是“冲得很猛、但走势结构不够顺”的那一小类，更像短兑现对象
  - 再往前看“这组规则值不值得进入 offline compare”，当前只读统计给出的判断是：
    - **值得进入下一轮单 lane compare**
    - 但**只适合作为少数样本触发的卖出候选，不适合做 opportunistic 全局 held 规则**
  - 原因是它的 precision 明显高于 recall：
    - 候选 A（`amount_ratio_10v10 >= 8.0` 且 `return_skew_20d < 0.5`）：
      - 命中 `7` 个样本
      - `10d` 相比 `20d` 的平均收益优势约 `+16.42%`
      - `10d` 相比 `60d` 的平均收益优势约 `+15.26%`
      - `false_positive_ratio ≈ 14.3%`
      - 但漏掉的短兑现样本仍约占全部 short-best 的 `64.7%`
    - 候选 B（再叠加 `turnover_spike_freq_20d >= 0.35`）：
      - 命中 `6` 个样本
      - `10d` 相比 `20d` 的平均收益优势约 `+18.72%`
      - `10d` 相比 `60d` 的平均收益优势约 `+17.81%`
      - `false_positive_ratio ≈ 16.7%`
      - 漏掉的短兑现样本约占全部 short-best 的 `70.6%`
  - 这说明：
    - 它很适合回答“哪一小类票该快兑现”
    - 不适合回答“opportunistic 整体该怎么卖”
  - 所以后续若做 `RL / held / execution`，建议也收紧成：
    - 不是把 opportunistic 整体改成统一短打
    - 而是只对这类“极端爆量、后续续航弱”的少数画像，研究更快兑现规则
  - 当前职责归位建议：
    - `selector / candidate_generation`：
      - 不要因为这组规则存在，就反过来把它做成前段扣分硬过滤
      - 因为它回答的是“拿进来以后怎么卖”，不是“这票一开始就不该进 front-row”
    - `RL / holding / execution`：
      - 更适合把这组规则作为下一轮 replay / shadow compare 的最小候选
      - compare 时优先看：
        - `10d` 提前兑现相对 `20d / 60d` 的真实收益优势
        - 回撤改善是否稳定
        - `false_positive_ratio`
        - 被漏掉的 short-best 样本比例
    - `业务读板`：
      - 可以先只做只读提示，例如 `opportunistic_take_profit_hurry_hint`
      - 但不要直接冒充正式自动卖出规则
  - 当前最推荐的实施入口也已经收敛：
    - 不新建 compare 框架
    - 直接复用 `held_action_replay_sandbox` 研究车道
    - 第一轮只做 `opportunistic` 的 holding candidate compare
    - baseline 保持当前链路，candidate 先从候选 A 开始
  - 截至 `2026-05-18`，这条 research-only 基础接线已经落地：
    - sandbox 会从 `paper_trading_last.json.result.order_history` 恢复最小 `purchase_lots / buy_date`
    - round2 replay 已支持显式注入 `research_experiment_flags`
    - `opportunistic` 的 candidate A 已前挂到 RL row 生成前侧，只在 research flag 开启时生效
    - 当前仍然不改正式默认请求、不污染正式 `reports/trader_plans`、正式 `runtime_data/accounting/*`、正式 offline_eval latest
  - 这意味着后续 holding compare 不再停在“理论建议”，而是已经具备最小可跑的 baseline / candidate A 对照基础设施
  - 这样做的好处是：
    - 复用现有“隔离 replay -> 隔离 paper -> 第二轮 replay -> held evidence”闭环
    - 不污染正式 `reports/trader_plans`、正式 `runtime_data/accounting/*`、正式 offline_eval latest
    - 不会为了一条 holding 研究线再发明第二套执行流程
  - 截至 `2026-05-18`，第一轮真实对照也已经补上了一个关键纠偏：
    - `held_action_replay_sandbox` 不能直接用默认 `round1_replay_mode=rebuild_all_with_current_incumbents` 去做 baseline
    - 因为默认 `round1` 没有历史 `account_snapshot_root`，会导致 `effective_plan_days=0`
    - 后续 `paper_trading_last` 只是对空计划目录做空回放，得到 `trade_count=0 / portfolio_nonzero_days=0`
  - 当前已确认的正确入口口径是：
    - `plan_root` 指向真实可成交的历史 per-trader 计划根
    - `round1_replay_mode=historical_artifacts_only`
    - `paper_trader_type=opportunistic`
  - 第一轮短窗口真实结果（`2025-04-21 -> 2025-04-30`）是：
    - baseline `held_action_count=3`
    - candidate A `held_action_count=3`
    - 两边 `same_direction_count=0`
    - 两边 `formal_candidate_allowed_count=0`
  - 这说明：
    - candidate A 目前不是“触发后输钱”
    - 而是“在这轮样本里根本没有命中画像”
  - 逐条归因后，主因也已经明确：
    - 3 条 opportunistic held 样本都集中在同一只票 `300757.SZ`
    - `2025-04-23 / 2025-04-29 / 2025-04-30` 的 lot `buy_date` 分别只对应 `2025-04-22 / 2025-04-28`
    - 当前 candidate A 的首个硬条件是 `held_days >= 5`
    - 所以这轮没有触发，不是 amount/turnover 条件不对，而是持有天数还不够
  - 截至 `2026-05-18`，为避免继续无效长跑，又补做了一轮只读长窗口预估：
    - 直接复用已有 `opportunistic` archive sandbox，而不是再新开长跑
    - `smoke_held_opportunistic_archive_20260420_b`（`2025-03-10 -> 2025-05-20`）里：
      - `held_action_count=10`
      - 仅分布在 `300548.SZ / 688048.SH / 688205.SH`
      - `held_days >= 5` 命中数 `0`
      - `held_days >= 3` 命中数也只有 `1`
    - `smoke_held_opportunistic_archive_20260420`（`2025-06-10 -> 2025-07-04`）里：
      - `held_action_count=1`
      - 该条样本 `held_days=1`
    - 两个真实 `opportunistic` archive 窗口合并后，`67` 个交易日里共 `11` 条 held 动作，但 `held_days >= 5` 仍是 `0`
  - 但这轮只读预估也补出了一个更关键的口径纠偏：
    - `candidate A` 当前代码只在
      - `trader_type=opportunistic`
      - `has_position=true`
      - `action_hint == hold`
      - `sellable_shares > 0`
      时才评估，目的是把“本来准备继续持有”的样本改成更早 `reduce/sell`
    - 我们前面复用 archive sandbox 时，看到的几乎全是已经落成 `held_exit` 的样本；这能说明“当前正式/研究链很少把 opportunistic 持仓继续拖着拿”，但**不能单独作为 candidate A 全面证伪**
    - 同时，进一步扫描 `reset_archive` 里更原始的 `opportunistic` seat ledger 后，也发现另一个更强事实：
      - `2025-03-11 -> 2026-04-17` 共 `186` 个交易日
      - opportunistic 连续持有 run 最长只有 `3` 天
      - `>=5` 天的 run 数仍是 `0`
    - 再补一层“真实买后若机械多拿会怎样”的只读核对后，结论进一步收紧：
      - 用 `reset_archive` 的 opportunistic 真实持仓 run，结合本地 `stock_daily` 日线，对每次真实买入做“实际退出 vs 多持到 `5/10/15` 个交易日开盘”的对照
      - 在当前已买到的样本里：
        - `2025` 年样本 `10` 条，`hold_5/10/15` 相对实际退出的平均超额收益分别约为 `-3.1% / -4.9% / -3.7%`
        - `2026` 年样本 `6` 条，`hold_5/10/15` 相对实际退出的平均超额收益分别约为 `-6.9% / -6.1% / +4.8%`
      - 这说明“历史最强 opportunistic 股票更适合 `5-10` 天”与“当前系统已买到的 opportunistic 票应该机械多拿到 `5-10` 天”不是同一个命题
      - 当前系统真实买到的票，很多并不是真龙头延续票；若机械延长持有，平均并不会更赚钱
    - 再对 `reports__trader_plans` 里的已有持仓信号做只读归因，发现另一个关键事实：
      - 当前很多 opportunistic 已持仓行并不是被下游被动砍掉
      - 而是 `learning_fields_ready_override` 已直接把 `intended_target_position` 压到较低值，计划自然落成 `held_reduce`
      - 因而当前 `1-3` 天过短持有，更像 RL/持仓续航意图本身偏短，而不是单纯“每天做计划导致被动换股”
    - 这说明当前问题不是“只看错了一个短窗口”，而是：
      - 现有 opportunistic 真实链路本身就极少把仓位拖到 `5` 天以上
      - 因而 `candidate A(held_days>=5)` 的阈值，与当前系统真实样本结构严重失配
  - 当前更合理的收口应改成：
    - 不放弃“opportunistic 更早兑现”这个研究方向
    - 但放弃当前这版 `candidate A(held_days>=5 + amount_ratio_10v10>=8 + return_skew_20d<0.5)` 作为直接长跑对象
    - 保留现有 compare 基础设施
    - 后续若继续做 held 方向，应先重定义为更贴近真实样本的画像，再决定是否重开 compare
    - 更重要的是：当前第一修题点仍不是“直接强行最短持有 `>=5` 天”，而是：
      - 先提升 opportunistic 选到真爆发/真续航票的概率
      - 再修 RL 对已命中强票的续航意图，避免过早把目标仓位打回 `0`
    - 当前主线优先级仍应回到：
      - `0.6` 的 `opportunistic` 上游送池补强
      - `0.7` 的解释层/留痕修正
      - `0.9` 的 `trend / opportunistic @ strong / normal` downstream 压缩研究

#### 卡片 B：`explorer` 上游送池补强

- 目标：
  - 把“高质量修复”与“高波动乱试”拉开
- 建议先看文件：
  - `zservices/data/stock_behavior_runtime.py`
  - `share/utils/stock_selection_feature_builders.py`
  - `strategies/stock_selector_lgbm_ranker.py`
  - `tests/unit/share/utils/test_stock_selection_feature_builders.py`
  - `tests/strategies/test_stock_selector_lgbm_ranker.py`
- 禁止先碰：
  - `downstream` 正式 apply
  - `reward / held`
  - 正式市场 4 档定义
- 通过标准：
  - 修复型 `oracle top` 样本覆盖率提升
  - 命中后平均排名前移
  - 高波动乱试样本不被错误抬高

#### 卡片 C：`trend / opportunistic @ strong / normal` downstream shadow 放权

- 目标：
  - 验证 formal 下游是否在主赚钱状态里稳定压掉高质量 RL/raw 表达
- 建议先看文件：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py`
  - `zservices/trading/trading_policy_service.py`
  - `zservices/preflight/profit_path_diagnostics_service.py`
  - `tools/submit_position_sizing_mode_offline_compare_request.py`
  - `tools/submit_team_gate_long_window_compare_request.py`
- 禁止先碰：
  - 正式默认 `config`
  - 正式 apply mode
  - 自动加仓 / 提高仓位上限
- 通过标准：
  - `raw vs formal` 配对收益差改善
  - 回撤不显著恶化
  - final-vs-raw 压缩率下降
  - 能指出主抑制层是 guard、Team Gate 还是 crowding

#### 卡片 D：解释层元数据修正

- 目标：
  - 修正 `feature_scope_signature_by_trader` 与真实生效特征方向不一致的问题
- 建议先看文件：
  - `tools/run_stock_selector_quality_repair.py`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 相关 registry / manifest 生成与测试文件
- 禁止先碰：
  - 真实 `effective_feature_cols` 行为逻辑
  - 正式选股模型输入范围
- 通过标准：
  - 文本说明与真实生效特征一致
  - 只影响解释层，不影响行为层

## 1. 本次分析想回答什么（背景与方法）

说明：

- 这一节保留本文最初的问题定义；
- 当前执行层结论已经前置到 `0.*`；
- 因此这里主要作为背景，不再承担“当前优先级入口”的职责。

- 2024、2025、2026 年里，分散抽样的交易周中，什么股票事后最赚钱。
- 这些股票更像哪一类 trader 的机会：
  - `stable`
  - `trend`
  - `opportunistic`
  - `explorer`
- 它们出现时的市场阶段、板块状态、风格特征是什么。
- 若按不同 trader 性格去拿 5/10/20 个交易日，或者加不同止盈止损规则，哪种更接近赚钱。

## 2. 数据来源与口径（背景与方法）

说明：

- 这一节回答“证据从哪里来”；
- 当前主线执行顺序和修题优先级，不再从这里进入，而以前置摘要 `0.*` 为准。

本次结论基于以下本地只读数据：

- 股票日线：`trad_data/unified/raw/stock/stock_daily/daily/*.csv`
- 板块日线：`trad_data/unified/raw/sector/ths_daily/daily/*.csv`
- 板块成分：`trad_data/unified/raw/sector/ths_member/ths_member_*.csv`
- 板块索引名称：`trad_data/unified/raw/sector/ths_index/ths_index_*.csv`
- 股票行为特征：`trad_data/unified/derived/stock_behavior/daily/*_stock_behavior.csv`
- 市场环境事实：`runtime_data/market_env_daily_facts/...000001.SH...csv`
- 股票基础信息：`trad_data/unified/stock_basic.csv`

说明：

- 这是只读马后炮分析，不是正式回测主链。
- 没有改代码、没改正式参数、没改数据产物。
- 2024 早期 `stock_behavior` 与 2025/2026 字段版本不完全一致；缺失字段按中性值处理，避免跨年失真。

## A. 早期探索归档区（3~13）

这一大段保留的目的只有两个：

1. 留下本文早期从分散周样本走向全量 oracle-first 的证据轨迹；
2. 让后文最新结论可以追溯“为什么当时会那样判断”。

当前执行时不要从这里重新提炼另一套主线，统一以 `0.* / 14.* / 20.* / 21.*` 为准。

若 archive 区与 `0.*` 当前入口或当前代码口径冲突，统一以 `0.*` 和代码现状为准；archive 只保留“为什么当时会这样判断”的追溯价值，不再直接作为工作项入口。

## 3. 样本选择与市场状态口径（早期探索记录）

### 3.1 分散周样本

说明：

- 这一节是本文早期探索阶段的入口；
- 后续主研究已经升级为 `14.*` 的全量 oracle-first；
- 因此这里保留作对照，不再代表当前主结论。

- 2024：20 周
  - `20240102, 20240115, 20240205, 20240304, 20240318, 20240408, 20240429, 20240513, 20240603, 20240624, 20240708, 20240729, 20240819, 20240902, 20240923, 20241014, 20241028, 20241118, 20241209, 20241230`
- 2025：20 周
  - `20250102, 20250113, 20250205, 20250224, 20250310, 20250331, 20250421, 20250512, 20250526, 20250616, 20250707, 20250728, 20250811, 20250901, 20250922, 20251013, 20251027, 20251117, 20251208, 20251229`
- 2026：18 周（截至 `2026-05-11` 可用周）
  - `20260105, 20260112, 20260119, 20260126, 20260202, 20260209, 20260224, 20260302, 20260309, 20260316, 20260323, 20260330, 20260407, 20260413, 20260420, 20260427, 20260506, 20260511`

### 3.2 分析口径

- 每个样本周取当周第一个交易日。
- 看该日股票行为特征与后续 `5 / 10 / 20` 个交易日表现。
- trader 归类方式：
  - 不是读取正式系统信号，而是根据 `stock_behavior` 特征做“角色风格拟合”
  - 再用后续收益/回撤路径判断哪些股票最符合该 trader 的赚钱方式

### 3.3 市场状态口径说明

这里必须把两套口径分开：

- **项目正式 4 档**
  - `strong`
  - `normal`
  - `short_risk`
  - `extreme_risk`
  - 来源：`zservices/market_env/market_index_risk_facts_service.py`
  - 正式消费口径：`position_cap_4_state_read`
- **本文第一版临时研究标签（仅保留为早期探索标签）**
  - `普涨主升`
  - `指数偏强但分化`
  - `震荡轮动`
  - `退潮防守`
  - 作用：只用于这份马后炮研究里的复盘描述
  - 当前还不是项目正式状态机

### 3.4 市场状态可置信性复核

本节结论基于本地只读硬事实复核：

- 指数硬事实：`trad_data/unified/raw/index/daily/*.csv`
- 股票广度硬事实：`trad_data/unified/raw/stock/stock_daily/daily/*.csv`
- 板块广度硬事实：`trad_data/unified/raw/sector/ths_daily/daily/*.csv`
- 正式 latest / 契约：`runtime_data/market_env_daily_facts_last.json`、README、`PROJECT_CONTRACTS`

复核结论：

1. **正式 4 档可高置信复原**
   - 复原区间：`2024-04-02 ~ 2026-05-15`
   - 可用样本：`511` 个交易日
   - 分布：
     - `normal=325`
     - `strong=104`
     - `short_risk=49`
     - `extreme_risk=33`
   - 这套口径是明确公式，不依赖低置信语义标签，属于“能复算、能复现、能解释”的正式风险分档。

2. **正式 4 档是“风险仓位读法”，不是“未来指数收益单调排序器”**
   - `extreme_risk` 后续 `20` 日平均指数收益仍可能为正，首轮样本里约为 `+4.69%`
   - 这不代表状态失效，而代表它更像“跌深/高风险/可能有反抽”的风险桶，不该被误读成“预测一定继续跌”
   - 人话：它回答的是“该不该保守”，不是“未来一定怎么走”

3. **临时研究标签只有 3 档接近高置信，1 档不够**
   - `普涨主升`：均值特征清晰，`stock_breadth=0.7186 / sector_breadth=0.7938 / candidate_confidence=0.7453`
   - `指数偏强但分化`：也有较清晰边界，`stock_breadth=0.3701 / sector_breadth=0.4175 / candidate_confidence=0.7346`
   - `退潮防守`：边界较清晰，`stock_breadth=0.2144 / sector_breadth=0.2172 / candidate_confidence=0.6759`
   - `震荡轮动`：当前只是剩余样本兜底桶，`candidate_confidence=0.3265`，远低于前 3 档

4. **因此本文后续使用原则必须收敛**
   - 正式研究主轴优先用项目正式 4 档
   - 若为了复盘表达继续保留临时标签，只能把
     - `普涨主升`
     - `指数偏强但分化`
     - `退潮防守`
     当成研究标签
   - `震荡轮动` 暂时只能作为描述性残差桶，不得写成高置信正式状态

## 4. 总体观察（分散周样本阶段）

### 4.1 最重要的 5 个发现

1. 超额收益主要来自局部极强票，不来自平均市场。
2. 真正的大牛股经常出现在 `震荡轮动 / 退潮防守` 阶段，而不是全面牛市。
3. `stable` 与 `explorer` 在退潮期并不天然该空仓，关键是要买“少数逆势强修复票”。
4. `trend` 在样本里整体最难做，说明“看着像趋势”的票，很多其实是拥挤后衰减，不适合机械长拿。
5. `opportunistic` 的大肉最多，但也最依赖短节奏，不适合拖成 20 天慢持有。

### 4.2 各角色样本概况

按“角色风格拟合较强”的样本统计：

- `stable`：`10387` 条，20 日平均收益 `+1.96%`，20 日中位收益 `+0.38%`
- `trend`：`23163` 条，20 日平均收益 `+0.42%`，20 日中位收益 `-2.36%`
- `opportunistic`：`8321` 条，20 日平均收益 `+2.71%`，20 日中位收益 `-1.74%`
- `explorer`：`48465` 条，20 日平均收益 `+1.69%`，20 日中位收益 `+0.36%`

人话：

- `stable` 和 `explorer` 更像“靠筛掉烂票、抓住结构好票赚钱”。
- `trend` 样本里有少数大牛，但总体分布偏差，说明很容易买在拥挤尾段。
- `opportunistic` 能抓超级牛股，但大多数票并不适合久拿。

## 5. 全样本最赚钱 10 只股票（分散周样本阶段）

这里按样本内 `20` 个交易日收益排序，只保留 trader 风格拟合较高的记录。

| 日期 | 股票 | 角色 | 行业 | 市场阶段 | 板块/概念 | 5日 | 10日 | 20日 | 20日最大浮盈 | 20日最大回撤 |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|
| 20240923 | 佳先股份 `920489.BJ` | opportunistic | 化工原料 | 震荡轮动 | 同花顺低盈利 | 37.4% | 50.2% | 427.6% | 457.2% | -0.8% |
| 20240923 | 海能达 `002583.SZ` | stable | 通信设备 | 震荡轮动 | 通信设备 | 40.1% | 84.0% | 345.2% | 345.2% | 10.1% |
| 20250113 | 并行科技 `920493.BJ` | opportunistic | 软件服务 | 震荡轮动 | 华为昇腾 | 13.0% | 32.2% | 308.5% | 425.4% | -0.2% |
| 20240923 | 旭杰科技 `920149.BJ` | opportunistic | 建筑工程 | 震荡轮动 | 股权转让(并购重组) | 44.0% | 52.1% | 278.6% | 278.6% | 0.9% |
| 20240923 | 银之杰 `300085.SZ` | opportunistic | 软件服务 | 震荡轮动 | 信息科技咨询与其它服务 | 148.9% | 177.5% | 277.3% | 286.9% | -0.8% |
| 20250113 | 每日互动 `300766.SZ` | trend | 互联网 | 震荡轮动 | 横向通用软件 | 5.4% | 50.2% | 267.2% | 290.4% | -1.5% |
| 20241014 | 佳先股份 `920489.BJ` | opportunistic | 化工原料 | 普涨主升 | 股性不活跃 | 142.2% | 251.4% | 259.0% | 356.7% | -2.6% |
| 20240923 | 微创光电 `920198.BJ` | opportunistic | IT设备 | 震荡轮动 | 计算机设备 | 47.4% | 42.6% | 225.4% | 225.4% | -4.3% |
| 20241028 | 粤桂股份 `000833.SZ` | explorer | 综合类 | 普涨主升 | 昨日打首板以上表现 | -8.2% | 24.1% | 222.4% | 222.4% | -9.9% |
| 20251027 | 合富中国 `603122.SH` | explorer | 医药商业 | 普涨主升 | 海峡两岸 | 61.2% | 148.5% | 217.4% | 291.9% | -1.5% |

结论：

- 超级赚钱样本高度集中在：
  - 小盘高弹性
  - 局部题材强催化
  - 北交所 / 创业板 / 高波动主题
  - 震荡期的独立主线
- 这说明“系统赚钱”不能只盯大盘环境，更该识别局部强主题里的龙头和修复领涨票。

## 6. 4 个 trader 分别适合买什么（分散周样本阶段）

## 6.1 stable

### 更像 stable 的赚钱股票画像

- 相对强度中高，但不是最疯的那批
- 极端回撤少
- 上影线风险低
- 更偏“强中带稳”的局部龙头，而不是纯爆量妖股

### 最赚钱 10 只

| 日期 | 股票 | 行业 | 市场阶段 | 板块/概念 | 20日收益 |
|---|---|---|---|---|---:|
| 20240923 | 海能达 `002583.SZ` | 通信设备 | 震荡轮动 | 通信设备 | 345.2% |
| 20241014 | 光智科技 `300489.SZ` | 专用机械 | 普涨主升 | 光学元件 | 211.8% |
| 20260202 | 豫能控股 `001896.SZ` | 火力发电 | 退潮防守 | 昨日非ST二板表现 | 157.9% |
| 20240408 | 百川股份 `002455.SZ` | 化工原料 | 退潮防守 | 昨日换手前十 | 136.5% |
| 20251013 | *ST东易 `002713.SZ` | 装修装饰 | 退潮防守 | 昨日ST连板股表现 | 131.2% |
| 20240624 | 大众交通 `600611.SH` | 公共交通 | 退潮防守 | 上证指数(旧) | 119.3% |
| 20240729 | *ST景峰 `000908.SZ` | 化学制药 | 震荡轮动 | 同花顺情绪指数 | 97.8% |
| 20240902 | 南都电源 `300068.SZ` | 电气设备 | 退潮防守 | 两轮车 | 115.7% |
| 20250205 | 安必平 `688393.SH` | 医疗保健 | 震荡轮动 | 人工智能 | 102.5% |
| 20240819 | 深圳华强 `000062.SZ` | 元器件 | 震荡轮动 | 华为海思概念股 | 166.4% |

### 对应策略结论

- `stable` 不是只能买慢票，它真正赚钱的样本往往是：
  - 退潮或震荡里少数逆势转强票
  - 有明显题材承接，但路径干净
- 最不该做的是：
  - 提前用过紧止盈把强票切掉
  - 因为大盘弱就机械砍掉全部局部龙头

## 6.2 trend

### 更像 trend 的赚钱股票画像

- 有趋势延续，但不是最热最挤的那批
- 量价确认有帮助，但“过热确认”反而常常已经太晚
- 最佳样本多数在 `震荡轮动`，不是全面主升

### 最赚钱 10 只

| 日期 | 股票 | 行业 | 市场阶段 | 板块/概念 | 20日收益 |
|---|---|---|---|---|---:|
| 20250113 | 每日互动 `300766.SZ` | 互联网 | 震荡轮动 | 横向通用软件 | 267.2% |
| 20251208 | 天力复合 `920576.BJ` | 小金属 | 震荡轮动 | 近期强势 | 181.3% |
| 20251229 | 湖南白银 `002716.SZ` | 小金属 | 震荡轮动 | 白银(A股) | 166.5% |
| 20260330 | 海泰新光 `688677.SH` | 医疗保健 | 震荡轮动 | 同花顺小盘 | 156.4% |
| 20250728 | 东芯股份 `688110.SH` | 半导体 | 指数偏强但分化 | 创业科创板昨日涨停 | 158.3% |
| 20260105 | 志特新材 `300986.SZ` | 建筑工程 | 普涨主升 | 创业科创板昨日涨停 | 181.7% |
| 20260119 | 田中精机 `300461.SZ` | 专用机械 | 普涨主升 | 昨日非ST二板表现 | 148.1% |
| 20260126 | 通源石油 `300164.SZ` | 石油开采 | 退潮防守 | 油气开采及服务 | 143.0% |
| 20250113 | 长盛轴承 `300718.SZ` | 机械基件 | 震荡轮动 | 同花顺创指 | 154.3% |
| 20251208 | 再升科技 `603601.SH` | 玻璃 | 震荡轮动 | 昨日非ST涨停表现 | 128.0% |

### 对应策略结论

- `trend` 最怕买成“拥挤末端假趋势”。
- 真正赚钱的趋势样本不一定最热，反而常见：
  - 中等偏强的量价确认
  - 还没过分高潮
  - 在轮动市场里接到新的主升段

## 6.3 opportunistic

### 更像 opportunistic 的赚钱股票画像

- 高赔率、高波动、小盘题材票
- 事件驱动、并购重组、AI 题材、北交所高弹性样本很多
- 赚钱主要靠短时间爆发，不靠慢慢拿

### 最赚钱 10 只

| 日期 | 股票 | 行业 | 市场阶段 | 板块/概念 | 20日收益 |
|---|---|---|---|---|---:|
| 20240923 | 佳先股份 `920489.BJ` | 化工原料 | 震荡轮动 | 同花顺低盈利 | 427.6% |
| 20250113 | 并行科技 `920493.BJ` | 软件服务 | 震荡轮动 | 华为昇腾 | 308.5% |
| 20241014 | 恒拓开源 `920415.BJ` | 软件服务 | 普涨主升 | 股性不活跃 | 195.2% |
| 20240923 | 晶赛科技 `920981.BJ` | 元器件 | 震荡轮动 | 汽车电子 | 210.4% |
| 20240923 | 银之杰 `300085.SZ` | 软件服务 | 震荡轮动 | 信息科技咨询与其它服务 | 277.3% |
| 20241014 | 天马新材 `920971.BJ` | 化工原料 | 普涨主升 | 昨日高振幅 | 194.3% |
| 20240729 | ST香雪 `300147.SZ` | 中成药 | 震荡轮动 | 高贝塔值 | 108.2% |
| 20251027 | 华盛锂电 `688353.SH` | 化工原料 | 普涨主升 | 技术硬件与设备 | 126.4% |
| 20240923 | 旭杰科技 `920149.BJ` | 建筑工程 | 震荡轮动 | 股权转让(并购重组) | 278.6% |
| 20241014 | 华岭股份 `920139.BJ` | 半导体 | 普涨主升 | 集成电路封测 | 180.3% |

### 对应策略结论

- `opportunistic` 的牛股最多，但最不适合“长期拿住等更大”。
- 这类票的正确问题不是“能不能拿 20 天”，而是：
  - 能不能在 5-10 天里抓住主升
  - 能不能避免回撤把利润吐光

## 6.4 explorer

### 更像 explorer 的赚钱股票画像

- 修复、反转、二次启动
- 低位转强、回踩再起、主题修复
- 不一定最强，但路径更像“从弱转强”

### 最赚钱 10 只

| 日期 | 股票 | 行业 | 市场阶段 | 板块/概念 | 20日收益 |
|---|---|---|---|---|---:|
| 20240923 | 蒙草生态 `300355.SZ` | 环境保护 | 震荡轮动 | 一带一路 | 163.0% |
| 20251027 | 合富中国 `603122.SH` | 医药商业 | 普涨主升 | 海峡两岸 | 217.4% |
| 20240923 | 新安洁 `920370.BJ` | 环境保护 | 震荡轮动 | 同花顺低盈利 | 125.7% |
| 20250512 | 三生国健 `688336.SH` | 生物制药 | 普涨主升 | 同花顺高动量 | 131.1% |
| 20240923 | 长虹能源 `920239.BJ` | 电气设备 | 震荡轮动 | 无人机 | 131.1% |
| 20250901 | 沃尔德 `688028.SH` | 机械基件 | 普涨主升 | 昨日打首板表现 | 102.5% |
| 20250616 | 浙江东日 `600113.SH` | 区域地产 | 普涨主升 | 人工智能 | 102.1% |
| 20241028 | 粤桂股份 `000833.SZ` | 综合类 | 普涨主升 | 昨日打首板以上表现 | 222.4% |
| 20240923 | 美之高 `920765.BJ` | 家居用品 | 震荡轮动 | 家庭装饰品 | 176.0% |
| 20241118 | 一鸣食品 `605179.SH` | 乳制品 | 退潮防守 | 上证指数(旧) | 194.1% |

### 对应策略结论

- `explorer` 不是乱试错，而是“结构修复型探索”。
- 最好的 explorer 样本通常具备：
  - 先前偏弱或不显眼
  - 回撤有限
  - 随后出现干净的修复段

## 7. 不同市场阶段里，谁更适合赚钱（早期探索标签口径）

说明：

- 本节保留早期临时研究标签的复盘读法；
- 当前正式主线不再以这组标签做策略结论；
- 后续若与正式 4 档结论冲突，以 `14.5 / 20.* / 21.*` 为准。

按“每个 trader 的日内 top10 风格匹配样本，直接拿 20 个交易日”的口径看：

- `stable` 最强阶段：`震荡轮动`
- `trend` 最强阶段：`震荡轮动`
- `opportunistic` 最强阶段：`退潮防守`，但中位数仍偏弱，说明靠少数大牛拉均值
- `explorer` 最强阶段：`退潮防守`

解释：

- 退潮期并不等于没机会，而是只有少数“逆势强/修复强”的票值得做。
- 轮动期最适合：
  - `trend` 去接新主升
  - `opportunistic` 去抓短爆发
- 普涨主升期更容易给高弹性票正反馈，但如果过热，`trend` 很容易买晚。

### 7.1 市场阶段 × trader 优先级矩阵

| 市场阶段 | 优先 trader | 次优 trader | 应谨慎 trader | 解释 |
|---|---|---|---|---|
| 普涨主升 | `stable` | `explorer` | `trend / opportunistic` | 普涨时看起来很多票都强，但样本里最容易赚钱的是路径更干净的强票与修复延续票，纯追热反而容易拥挤。 |
| 指数偏强但分化 | `stable` | `opportunistic / explorer` | `trend` | 指数强但个股不跟时，最怕把指数强误读成全面做多；稳健筛选反而更重要。 |
| 震荡轮动 | `stable / trend` | `explorer` | `opportunistic` | 这是局部主线轮动的主战场，最适合抓新趋势和结构最好的局部龙头。 |
| 退潮防守 | `opportunistic / explorer` | `stable` | `trend` | 退潮里不是全面开火，而是只做极少数逆势大波动票或低位修复票；趋势延续最容易失真。 |

### 7.2 直接可用的人话版本

- 大盘热，不代表 `trend` 就该自动加权。
- 大盘差，不代表 `stable / explorer / opportunistic` 都该一起降到很低。
- 真正该看的是：
  - 当前是全面普涨，还是指数拉着走、个股跟不上；
  - 当前有没有局部独立主线；
  - 当前强票是“主升延续”，还是“退潮里少数逆势票”。

如果后面要落系统，建议先把这套结论退回到 research-only，不要直接把临时 4 标签接成正式参数。

## 8. 持股管理、止盈止损比较（分散周样本阶段）

说明：

- 本节更多是早期抽样窗口下的持有比较；
- 当前正式主线对持有层的读法，已经以后文 `14.6 / 20.6` 为准；
- 尤其不能把本节中基于临时研究标签的 `hold_20 / hold_10 / hold_5` 结论，直接读成当前正式实现建议。

本节不是正式回测，只是对“每个角色每日 top10 风格匹配股票”做简化规则比较。

### 8.0 先看总原则

- `stable / explorer` 更适合给时间，不适合太早止盈。
- `trend` 最需要明确退出纪律，不然很容易把趋势票拿成回吐票。
- `opportunistic` 更像短跑，不像马拉松。

### 8.0.1 市场阶段 × trader × 最优持有规则

| 市场阶段 | stable | trend | opportunistic | explorer |
|---|---|---|---|---|
| 普涨主升 | `hold_10` | `tp20_sl8` | `hold_5` | `hold_10` |
| 指数偏强但分化 | `hold_10` | `tp20_sl8` | `hold_10` | `hold_10` |
| 震荡轮动 | `hold_20` | `hold_20` | `hold_5` | `hold_10` |
| 退潮防守 | `hold_20` | `tp20_sl8` | `hold_10` 但应降权 | `hold_20` |

解读：

- `stable`
  - 轮动、退潮里更适合给 `20` 天空间
  - 普涨时给 `10` 天已足够
- `trend`
  - 普遍不适合无脑久拿
  - 明确止盈止损比拖长持有更好
- `opportunistic`
  - 大部分时候 `5-10` 天就该交卷
  - 退潮期虽然会出妖股，但不代表应该整体放大它的权重
- `explorer`
  - 更适合 `10-20` 天验证修复
  - 是这次样本里最像“能在弱市里慢慢长出来”的角色之一

## 8.1 stable

最佳结果：

- `hold_20`：平均收益 `+2.90%`
- `hold_10`：平均收益 `+1.77%`
- 紧止盈止损普遍不如直接持有

解读：

- `stable` 该做的是“少乱动”。
- 真正的强票，经常需要给到 `10-20` 天空间。
- 尤其在 `震荡轮动` 里，`hold_20` 明显优于过早止盈。

建议：

- 默认先按 `10-20` 天思路管理
- 不要上来就 `15%` 止盈
- 紧止损只适合明显破坏结构的票，不适合机械执行

## 8.2 trend

最佳结果：

- `tp20_sl8`：平均收益 `+0.92%`
- `hold_10`：平均收益 `+0.05%`
- `hold_20`：平均收益 `-0.39%`

解读：

- `trend` 样本里，久拿容易把利润回吐。
- 最合理的是：
  - 先给趋势发酵空间
  - 一旦 20% 左右兑现或跌破容忍带，及时退出

建议：

- `trend` 不适合无脑长拿
- 可以优先考虑：
  - `20%` 左右止盈
  - `8%-10%` 风险止损

## 8.3 opportunistic

最佳结果：

- `hold_10`：平均收益 `+0.69%`
- `hold_5`：平均收益 `+0.61%`
- 加 trailing / 高止盈后，整体反而变差

解读：

- `opportunistic` 要赚快钱。
- 样本显示最有效的是：
  - 5-10 天窗口快速兑现
  - 不要幻想每一只都能走 20 天大主升

建议：

- 优先 `5-10` 天
- 在 `普涨主升 / 震荡轮动` 可积极一点
- 在 `指数偏强但分化 / 退潮防守` 要明显降权

## 8.4 explorer

最佳结果：

- `hold_20`：平均收益 `+1.12%`
- `hold_10`：平均收益 `+1.04%`
- 过早止盈止损同样削弱收益

解读：

- `explorer` 需要给修复票一点时间。
- 它不像 opportunistic 那样追爆发，更像“修复确认后拿一段”。

建议：

- 普通环境下可 `10` 天观察
- 若是退潮期里的低位修复强票，可延到 `20` 天

## 9. 这次分析真正支持什么策略（早期阶段结论）

### 推荐方案（最省心）

先做“4 trader 分角色治理”，不要继续推统一加强文档：

1. `stable`
   - 聚焦退潮/震荡里的局部强票
   - 持有放宽到 `10-20` 天
   - 减少过早止盈
2. `trend`
   - 只在 `震荡轮动 / 新主升启动` 重点出手
   - 不再把最热、最挤当成默认优势
   - 加入较明确的 `20% 止盈 / 8%-10% 止损`
3. `opportunistic`
   - 只做高赔率短节奏
   - 主打 `5-10` 天
   - 对退潮环境降权，不要久拿
4. `explorer`
   - 聚焦修复启动、二次转强
   - 允许 `10-20` 天验证修复
   - 不要把它训练成泛高波动试错位

### 备选方案（更强但更复杂）

基于市场阶段做 trader 级别的 entry/hold policy：

- `退潮防守`：
  - 抬高 `stable / explorer`
  - 压低 `opportunistic`
- `震荡轮动`：
  - 抬高 `trend / opportunistic`
- `普涨主升`：
  - 保留 `opportunistic / explorer`
  - 但避免追在最热最挤阶段

代价：

- 需要额外做 trader 权重、入场筛选、持股规则的分层验证
- 容易和 `fix-jiaqiang-1` 的 downstream attribution 混在一起

## 10. 这次分析不支持什么（早期阶段结论）

- 不支持继续把“市场强就全局放权”当成主逻辑。
- 不支持给 4 个 trader 用统一持股周期。
- 不支持给 `opportunistic` 长拿。
- 不支持把 `trend` 简化成“只要量价强就追”。
- 不支持把所有盈利问题都归因到 downstream 压制。

## 11. 对 fix-jiaqiang-1/2 的当前关系说明

当前统一关系如下：

1. **`fix-celue-1.md` 是当前总入口**
   - 负责：
     - 当前总优先级
     - 当前执行顺序
     - 当前实施入口
   - 后续若三份文档有冲突，当前阶段先以本文 `0.*` 为准。

2. **`fix-jiaqiang-1.md` 是 downstream 实施子方案**
   - 只负责：
     - 仓位管理
     - 止盈节奏
     - 预算层 / downstream 小步修正
   - 当前应理解为：
     - **只有当本文进入 `0.3` 的第三阶段时，才正式启用**
     - 不是当前整个项目的总入口

3. **`fix-jiaqiang-2.md` 是非 downstream 能力线队列**
   - 负责：
     - selector / LGBM
     - Team Gate
     - RL reward / observation
     - posterior / calibration
   - 当前应理解为：
     - selector lane 的先后顺序，直接受本文 `0.3 / 0.4 / 0.6` 约束
     - Team Gate / RL / posterior 等 lane 仍排在后面

4. **当前不建议删除，也不建议把三份文档硬合并**
   - 原因：
     - 三份文档职责不同
     - 现在更需要的是关系对齐，而不是做成一份超长混合文档
   - 当前最稳妥动作是：
     - 保留三份文档
     - 但统一成“1 个总入口 + 2 个子方案”

### 11.1 当前推荐读法

当前推荐读法：

1. 先看本文 `0.*`
   - 这里决定现在最先做什么
2. 当任务进入 downstream 小步正式实施时，再看 `fix-jiaqiang-1`
3. 当任务进入 selector / Team Gate / RL / posterior 的并行能力线规划时，再看 `fix-jiaqiang-2`
4. 任一子方案阶段性完成后，必须回到本文
   - 先回写本文 `0.4 / 0.6 / 11.*` 的当前状态
   - 再由本文决定下一步继续做什么

人话：

- `fix-celue-1` 先决定现在该往哪走；
- `fix-jiaqiang-1` 只负责后面那段 downstream 实施；
- `fix-jiaqiang-2` 只负责其他 lane 的排队和边界。
- 任一子方案做完一段，都要回到 `fix-celue-1` 重新挂总进度，而不是在子方案里自己继续扩成新的总主线。

### 11.2 实施闭环顺序（给新人 / 新 AI 的机械读法）

若目标是“只看文档也能顺序实施”，固定按下面走：

1. **先看 `fix-celue-1 0.6.1` 总表**
   - 先确认本轮要推进的是哪一行；
   - 不要先从 `fix-jiaqiang-1 / 2` 自己挑 lane 开工。
2. **若该行的“所属文档 / 入口”还是本文**
   - 就继续只看 `fix-celue-1` 的对应章节执行；
   - 做完后直接回写 `0.6.1` 总表状态。
3. **若该行明确转 `fix-jiaqiang-1`**
   - 说明已经进入 downstream 第三阶段；
   - 这时才打开 `fix-jiaqiang-1` 的对应实施卡；
   - 做完后必须先回写 `fix-celue-1 0.6.1`，再决定下一步是否继续 downstream。
4. **若该行明确转 `fix-jiaqiang-2`**
   - 说明进入 selector / Team Gate / RL / posterior 这类非 downstream lane；
   - 这时才打开 `fix-jiaqiang-2` 的对应 lane / 任务卡；
   - 做完后也必须先回写 `fix-celue-1 0.6.1`，不能在子文档里自己继续扩总顺序。
5. **任何一轮子方案阶段完成后**
   - 默认返回 `fix-celue-1`；
   - 由总表重新判断当前最高优先级，而不是自动连续开下一个子任务。

补一句人话：

- 现在三份文档已经形成“`fix-celue-1` 管总顺序，`fix-jiaqiang-1/2` 管分支实施”的闭环；
- 但它是**文档纪律上的自动引用与返回**，不是系统程序自动跳转。

## 12. 风险与局限（早期阶段）

- 这是马后炮分析，不是正式资金级回测。
- 样本是分散周抽样，不是全量全日遍历。
- 板块标签有些是动态概念、情绪索引或事件榜单，不一定适合直接固化成正式特征。
- 2024 早期 `stock_behavior` 字段较少，跨年对比已做中性兼容，但仍比 2025/2026 粗。

## 13. 下一步建议（已完成阶段记录）

说明：

- 本节记录的是当时阶段的“下一步”；
- 当前已经被后续章节替代；
- 当前真正执行顺序统一以 `0.1 / 0.3 / 0.6 / 0.6.1` 为准；
- 本节只保留“当时为什么会那样推进”的阶段记录。

推荐顺序：

1. **先用正式 4 档做主分层**
   - `strong / normal / short_risk / extreme_risk`
   - 这是当前唯一高置信、可复原、可未来复用的主状态轴
2. **临时研究标签只保留 3 档辅助表达**
   - `普涨主升`
   - `指数偏强但分化`
   - `退潮防守`
   - `震荡轮动` 暂不升格，只作描述桶
3. **进入 oracle-first 主研究**
   - 从全市场出发，不依赖现有 trader
   - 先定义 4 类 trader 的目标函数和约束
   - 再在各状态中找每类最强 `10/20` 只股票
4. **对每类最强股票反推最强赚钱规则**
   - 持有天数
   - 止盈 / 止损
   - 分批卖出
   - 市场降权
   - 板块确认
5. **最后再比较现有系统偏差**
   - 现有 trader 选到的票，和 oracle 最强票差多远
   - 现有持股规则，和 oracle 最强规则差多远
6. **只有在这个偏差明确后**
   - 再决定是修 `fix-jiaqiang-1`
   - 修 `fix-jiaqiang-2`
   - 还是另起更贴切的新 fix 文档

## 14. 全量 oracle-first 研究进展（2026-05-17 夜间首轮）

本节是按你最新要求补上的全量研究首轮结果。

说明：

- 这是当前主线研究的起点章节；
- 但它后面的优先级、偏差归因、根因拆解，已经被 `20.* / 21.*` 继续更新；
- 若只关心“现在最该怎么做”，统一直接看 `0.1 / 0.3 / 0.6 / 0.6.1`。

### 14.1 本轮全量研究口径

- 时间范围：`2024-01-02 ~ 2026-05-15`
- 股票日线主表：`trad_data/unified/raw/stock/stock_daily/daily/*.csv`
- 可执行样本过滤：
  - 上市满 `180` 天
  - 非 `ST/*ST`
  - `open > 1`
  - `amount > 1000`
  - 当日正式市场 4 档可读
- 最终可用样本：
  - `2,630,294` 条交易日样本
  - `5,271` 只股票
- 市场 4 档分布：
  - `normal=1,673,371`
  - `strong=536,641`
  - `short_risk=251,552`
  - `extreme_risk=168,730`

说明：

- 这轮已经不是分散周抽样，而是全量可用交易日。
- 仍是只读研究，不改变正式代码链路。

### 14.2 本轮 oracle 目标函数怎么定义

本轮不是沿用旧 trader 当前选股结果，而是直接给每条样本算“如果站在上帝视角，这只股票有多适合某个 trader”。

目标函数尽量贴近项目正式 trader 语义：

- `stable`
  - 更看重 `10/20/60` 日稳健收益
  - 更重罚回撤、终点亏损、利润回吐
- `trend`
  - 更看重 `10/20/60` 日趋势保留
  - 看重正收益保留率，不喜欢冲高回落
- `opportunistic`
  - 更看重 `5/10/20` 日高赔率爆发
  - 接受更高波动，但不能接受大亏换大赚
- `explorer`
  - 更看重 `10/20/60` 日修复成功
  - 偏好“先稳住，再走出来”，不是纯追最热

### 14.3 全量结果先给一个总判断

1. **你这次方向是对的**
   - 真正该先找“哪类股票最适合哪类 trader”，再找规则
   - 而不是先拿现有 trader 的旧票池做 compare
2. **`stable / trend / explorer` 的历史最强股票，普遍不是“早卖更好”**
   - 在它们各自的 top 股票里，`hold_20` 经常是首选
3. **只有 `opportunistic` 明显更像短跑**
   - 尤其在 `normal / short_risk / extreme_risk`
   - `hold_10` 或更快兑现，比一味长拿更符合它的赚钱方式
4. **正式 4 档下，`extreme_risk` 不是“完全不能做”**
   - 反而常常是历史最强反抽股、修复股、事件爆发股的高产区
   - 但这更支持“精选少数强票”，不支持全局放权

### 14.4 每个 trader 的全量最强股票画像

#### stable

全量 top 股票里，高频出现的画像是：

- 主板/创业板为主，不完全依赖北交所
- 行业集中在：
  - 机械基件
  - 电气设备
  - 化工原料
  - 上游资源
- 典型样本：
  - `603400.SH 华之杰`
  - `002028.SZ 思源电气`
  - `603391.SH 力聚热能`
  - `002595.SZ 豪迈科技`
  - `000893.SZ 亚钾国际`

人话：

- `stable` 最强票不是最疯的票，而是“走得顺、回撤浅、后面还能续”的票。

#### trend

全量 top 股票里，高频出现的画像是：

- 中高强度趋势延续
- `20/60` 日收益保留明显
- 主板和创业板都能出，但行业偏：
  - 专用机械
  - 电气设备
  - 元器件
  - 化工机械

典型样本：

- `603391.SH 力聚热能`
- `002353.SZ 杰瑞股份`
- `605196.SH 华通线缆`
- `603308.SH 应流股份`
- `001400.SZ 江顺科技`

#### opportunistic

全量 top 股票里，高频出现的画像最清晰：

- 创业板 / 科创板 / 北交所占比明显更高
- 强量能、强放量确认、强弹性
- 典型高频行业：
  - 元器件
  - 电气设备
  - 软件服务
  - 专用机械

典型样本：

- `301636.SZ 泽润新能`
- `001400.SZ 江顺科技`
- `300476.SZ 胜宏科技`
- `688585.SH 上纬新材`
- `688411.SH 海博思创`

它的 top10% 样本画像也和别的 trader 明显不同：

- `relative_strength_20d=0.0385`
- `volume_ratio_10d=1.1986`
- `amount_ratio_10v10=1.3079`
- `energy_confirm_uptrend=0.2124`

人话：

- 机会型真的是“放量、弹性、爆发、快节奏”这一路，不该被训练成慢持有。

#### explorer

全量 top 股票里，最强画像并不是“胡乱试错”，而是：

- 修复后走出来
- 有一段可保留的中期收益
- 行业偏：
  - 机械基件
  - 元器件
  - 电气设备
  - 专用机械

典型样本：

- `603400.SH 华之杰`
- `301595.SZ 太力科技`
- `688545.SH 兴福电子`
- `603124.SH 江南新材`
- `002379.SZ 宏创控股`

### 14.5 正式 4 档下，每类 trader 更像在哪些状态里出最强票

从首轮全量 top 股票看：

- `stable`
  - `strong / normal` 最稳定
  - `extreme_risk` 也会出一批高质量反抽票
- `trend`
  - `strong` 最符合直觉
  - 但 `extreme_risk` 里也会长出高收益反转趋势票
- `opportunistic`
  - `extreme_risk` 爆发力最强
  - `strong` 次之
  - `normal` 也有大量可做样本
- `explorer`
  - `strong / normal` 稳
  - `extreme_risk` 是修复股高产区

这说明：

- 正式 4 档更像“风险上下文”
- 真正决定赚钱的是“在这个上下文里，是否找到了最适合该 trader 的强票”

### 14.6 最强股票反推出的持有规则

这是这轮最关键的结论。

#### stable

在 top 股票样本上：

- `strong`：`hold_20` 最优
- `normal`：`hold_20` 最优
- `short_risk`：`hold_20` 最优
- `extreme_risk`：`hold_20` 最优

结论：

- `stable` 该做的是“给时间，但不要买错”
- 一旦股票选对了，过早止盈普遍在伤害收益

#### trend

在 top 股票样本上：

- `strong`：`hold_20` 最优
- `normal`：`hold_20` 最优
- `short_risk`：`hold_20` 最优，`hold_10` 次之
- `extreme_risk`：`hold_20` 最优

结论：

- 真正的趋势票，核心矛盾不是“要不要早卖”，而是“前面有没有买进假趋势”
- 对 top 趋势票来说，`20%止盈/8%止损` 并不优于直接拿住

#### opportunistic

在 top 股票样本上：

- `strong`：
  - `hold_20` 收益最高
  - 但 `hold_10` 已能吃到较大一段
- `normal`：
  - `hold_20` 第一
  - `hold_10` 更贴近短跑本性
- `short_risk`：
  - `hold_20` 第一
  - `hold_10` 非常接近，且节奏更短
- `extreme_risk`：
  - `hold_20` 第一
  - `hold_10` 第二，且收益仍很高

这里要谨慎解释：

- 上帝视角下，最强机会股当然经常“拿越久赚越多”
- 但现实系统里，`opportunistic` 更容易选到的是“高弹性但不一定真龙头”的票
- 所以落系统时，**不能机械照抄 `hold_20`**

更合理的落地结论是：

- `opportunistic` 的正式规则仍应以 `5-10` 天为主
- 只有在高置信“继续主升”证据出现时，才放行更长持有

#### explorer

在 top 股票样本上：

- `strong`：`hold_20` 最优
- `normal`：`hold_20` 最优
- `short_risk`：`hold_20` 最优
- `extreme_risk`：`hold_20` 最优

结论：

- `explorer` 真正该学的是“修复后的续航”
- 不是高波动试错，也不是短平快套利

### 14.7 本轮全量研究最重要的策略结论

1. **系统真正该先修的是上游 stock picking**
   - 因为只要票足够强，`stable / trend / explorer` 的最优动作大多都是“别太早卖”
2. **`opportunistic` 才是最需要单独短持有纪律的角色**
   - 它和其他 3 个 trader 的规则不该混
3. **正式 4 档可以直接作为后续研究主分层**
   - 不必再发明新的正式市场状态机
4. **临时状态标签只该作为复盘语言**
   - 尤其 `震荡轮动` 不能直接入正式逻辑
5. **后续偏差对照要分两层**
   - 现有 trader 能不能选到这些历史最强票
   - 现有持股规则会不会把这些强票过早卖掉

## 15. 真正赚钱股票的规律是什么

这一节不再只看“哪只股票赚得多”，而是看：

- 真正赚钱的股票反复具备什么规律；
- 哪些规律更偏“高胜率”；
- 哪些规律更偏“高利润”；
- 哪些是 4 个 trader 共同需要的；
- 哪些只属于某一类 trader。

### 15.1 先给总答案

从全量样本看，真正赚钱的股票并没有“100% 必赚规律”，但有几条**反复出现、稳定有用**的规律：

1. **不是单看涨幅，而是看涨幅能不能留下来**
   - 最稳定的赚钱规律不是“盘中冲得高”
   - 而是 `retention_20d / retention_60d` 高，也就是涨上去后没怎么吐回去
2. **真正强票普遍有“回撤更浅、回吐更小”特征**
   - `mae_10d / mae_20d` 更低
   - `retrace_20d` 更低
3. **量能确认有用，但不同 trader 用法不同**
   - 对所有 trader，`volume_ratio_10d` 偏高都更容易赚钱
   - 但 `opportunistic` 对放量和成交额放大的依赖最强
4. **高利润和高胜率不是同一个东西**
   - `opportunistic` 更偏“高利润”
   - `stable / explorer` 更偏“高胜率 + 利润保留”
   - `trend` 介于两者之间
5. **真正能落系统的核心不是“找最猛的票”**
   - 而是找到：
     - 哪些票既有利润
     - 又能保留利润
     - 且回撤没大到把真实交易者洗掉

### 15.2 四个 trader 的赚钱规律差异

#### stable

top10% 样本相对中位样本，最明显的差异是：

- `retention_20d +0.3256`
- `retention_60d +0.2082`
- `ret_60d +0.1988`
- `ret_20d +0.1316`
- `mae_20d -0.0227`
- `retrace_20d -0.0237`

人话：

- `stable` 真正赚钱，不靠爆发，而靠：
  - 中期收益留下来
  - 回撤别太深
  - 赚到的钱别吐回去

#### trend

top10% 样本相对中位样本，最明显的差异是：

- `retention_20d +0.3910`
- `retention_60d +0.2733`
- `ret_60d +0.2647`
- `ret_20d +0.1446`
- `retrace_20d -0.0339`
- `mae_20d -0.0185`

人话：

- `trend` 最有价值的规律不是“当天看起来强”
- 而是：
  - 趋势真正能保留到 20/60 日
  - 途中不会大幅冲高回落

#### opportunistic

top10% 样本相对中位样本，差异最大，也最鲜明：

- `mfe_10d +0.2410`
- `ret_20d +0.2136`
- `ret_60d +0.1951`
- `ret_10d +0.1882`
- `amount_ratio_10v10 +0.1775`
- `volume_ratio_10d +0.1713`
- `return_skew_20d +0.1547`
- `energy_confirm_uptrend +0.0860`
- `relative_strength_20d +0.0473`

人话：

- `opportunistic` 真正赚钱的核心规律就是：
  - 放量
  - 爆发
  - 偏右侧确认
  - 短中期收益大幅领先
- 它和 `stable / explorer` 完全不是一回事

#### explorer

top10% 样本相对中位样本，规律介于 stable 和 trend 之间：

- `retention_20d +0.3292`
- `ret_60d +0.2321`
- `retention_60d +0.2083`
- `ret_20d +0.1720`
- `ret_10d +0.0943`
- `mae_20d -0.0159`
- `retrace_20d -0.0218`

人话：

- `explorer` 真正赚钱不是靠乱试
- 而是靠：
  - 修复后真的能延续
  - 虽然不一定最热
  - 但后面能一段一段走出来

### 15.3 胜率和利润更平衡的策略组合

如果不追求“理论上最高收益”，而追求“胜率相对大、利润也相对高”，首轮结论如下。

#### stable

- 在 4 个正式状态里，top 股票的 `hold_20` 收益最高
- 但从真实可执行性看：
  - `hold_20` 是高利润方案
  - `hold_10` 是更收敛、更稳的次优方案

更像实盘可用的平衡结论：

- `strong / normal`：优先 `hold_20`
- 如果后续系统风控需要更保守，可降到 `hold_10`

#### trend

- `hold_20` 仍是首选
- `hold_10` 是可接受次优
- 固定 `tp20_sl8` 并没有在 top 趋势票上跑赢

平衡结论：

- 真正的趋势票，应优先解决“前面选错假趋势”的问题
- 而不是默认靠更紧止盈来补救

#### opportunistic

这是最需要区分“理论最优”和“实盘可执行”的角色。

上帝视角 top 样本里：

- `hold_20` 收益最高
- `hold_10` 胜率更高、节奏更短，也已经吃到大半利润

更平衡的实盘结论：

- `strong / normal`：`hold_10` 更像主规则
- `short_risk / extreme_risk`：更应优先 `hold_5 ~ hold_10`
- 只有高置信续航时，才放行到更长持有

#### explorer

- `hold_20` 一直最优
- `hold_10` 是次优且更收敛

平衡结论：

- explorer 更适合：
  - 先用上游把“修复型候选”选准
  - 再给 `10-20` 天窗口验证

### 15.4 可以收敛成一句话的赚钱规律

如果把这轮结果压成一句最有用的话：

- **真正赚钱的股票，不是“涨得最快”的股票，而是“涨上去以后还能留住利润、且途中回撤没有把人洗掉”的股票。**

进一步按 trader 细分：

- `stable`：留得住利润的稳强票
- `trend`：趋势能延续、不大回吐的票
- `opportunistic`：放量爆发、短期拉开收益差的票
- `explorer`：修复后能走成一段的票

## 16. 这些规律该怎么落到系统里

说明：

- 这一节负责把赚钱规律映射到模块层；
- 当前执行优先级仍以 `0.4` 为准；
- 后文如果再出现“下一步建议”，默认都是这张总表的展开，不另起第二套顺序。

你问的第三点，本质是在问：

- 哪些该补给选股；
- 哪些该喂 RL；
- 哪些该变成业务层能力。

这三层必须分开，不然很容易把不稳定信号塞进 RL，或者把应该上游解决的问题误扔给下游。

### 16.1 应该给选股补充的数据

这类数据的特点是：

- 它们更像“单票候选质量”
- 决定的是“这票像不像该 trader 该买的票”
- 不适合晚一点再靠 RL 补救

优先级最高的补充方向：

1. **利润保留类特征**
   - 目标：识别“涨上去以后吐不吐”
   - 建议补：
     - 多窗口 `retention_ratio`
     - 多窗口 `retrace_from_mfe`
     - 多窗口 `mfe / mae`
2. **量能确认类特征**
   - 尤其对 `opportunistic / trend`
   - 建议补：
     - `amount_ratio_10v10`
     - `volume_ratio_10v10`
     - 持续放量而非单日脉冲
3. **修复质量类特征**
   - 尤其对 `explorer`
   - 建议补：
     - 回撤后止跌质量
     - 缩量回踩质量
     - 修复后二次放量确认
4. **趋势保留类特征**
   - 尤其对 `trend`
   - 建议补：
     - 20/60 日收益保留
     - 趋势持续而非尖峰
5. **风险可洗出性特征**
   - 目标：识别“这票是不是中途太颠，真实持有者拿不住”
   - 建议补：
     - 多窗口 MAE
     - 深回撤频率
     - 尖峰后回吐风险

结论：

- **凡是决定“这票买不买”的规律，优先补给 selector / stock picking。**

### 16.2 应该喂给 RL 的因子或修的奖励策略

RL 不该负责“重新发明选股”，更不该偷偷学回 selector 职责。

更适合给 RL 的，是这些规律里偏“持有过程管理”的部分：

1. **利润保留相关因子**
   - 例如：
     - 已有浮盈相对历史波动的位置
     - 是否进入高回吐风险区
     - 当前利润保留质量
2. **续航 vs 回吐的状态因子**
   - 目标：判断该继续拿还是该减速止盈
   - 特别适合：
     - `stable`
     - `trend`
     - `explorer`
3. **机会型的短节奏兑现奖励**
   - 对 `opportunistic`
   - 奖励应更明确偏向：
     - 快速锁定大幅正收益
     - 避免长持后利润回吐
4. **trend 的“假突破惩罚”**
   - 对 `trend`
   - 奖励上应更惩罚：
     - 高 MFE 但低 retention
     - 终点收益不佳但中途很热的票
5. **explorer 的“修复确认奖励”**
   - 对 `explorer`
   - 奖励上应鼓励：
     - 修复后继续走强
     - 不鼓励：
       - 纯高波动乱试
       - 深跌飞刀

结论：

- **凡是决定“买入后该怎么拿、怎么卖”的规律，更适合喂给 RL 或下游持仓管理。**

### 16.3 应该给后续业务使用、提升整体能力的东西

这类不是直接进 selector，也不是直接进 RL，而是做成业务层的能力模块。

建议做成三类能力：

1. **市场状态下的 trader 优先级读板**
   - 在正式 4 档里：
     - 当前更适合谁主导
     - 当前谁应明显降权
2. **单票结构解释层**
   - 这只票为什么更像：
     - 稳健续航
     - 趋势延续
     - 高赔率爆发
     - 修复型机会
3. **持仓续航 / 止盈节奏读板**
   - 不是直接改行为
   - 先给出：
     - 当前像不像该多给耐心
     - 当前像不像该更早兑现

这层的价值是：

- 帮你减少“为什么这票买了又卖飞 / 拿着又吐回去”的黑箱感
- 也方便后面做更小、更明确的 compare

### 16.4 该怎么分层落地，避免脑裂

可以收敛成这套分工：

1. **selector 层**
   - 负责：找更像该 trader 的票
   - 重点补：量能确认、修复质量、趋势保留、回撤可控性
2. **RL / holding 层**
   - 负责：拿多久、何时止盈、是否减速卖
   - 重点补：利润保留、回吐风险、续航确认
3. **业务读板 / policy 层**
   - 负责：解释、优先级、风险上下文
   - 重点补：市场 4 档下的 trader 优先级和单票解释

最重要的一条边界：

- **不要把“应该由上游选股解决的问题”硬塞给 RL。**

### 16.5 下一步最值得做的实现顺序

说明：

- 这一节保留“分层落地顺序”的稳定读法；
- 其中优先级已被后文偏差对照进一步收紧；
- 当前执行顺序只认 `0.3`；
- 因此本节只回答“为什么是这个分层顺序”，不再单独承担当前任务排程。

如果按最省心、最可能真的提升赚钱能力的顺序：

1. 先做 **selector 侧补强**
   - 尤其 `opportunistic` 的量能爆发画像
   - 以及 `explorer` 的修复质量画像
2. 再做 **RL/holding 侧**
   - 先从：
     - 利润保留
     - 回吐风险
     - 续航确认
     三个方向做读板或轻量 reward 修订
3. 最后做 **业务读板层**
   - 把 trader 优先级、单票解释和持仓续航读出来

这更符合这轮数据结论：

- 先把票选对
- 再把票拿对
- 最后把系统解释清楚

## 17. 明确优化建议清单（防遗忘版）

说明：

- 这一节继续保留，但职责已经收紧为“防遗忘映射表”；
- 它回答的是“哪些规律该落到哪一层”；
- 不再承担“重新定义优先级”的职责。

这一节专门回答你的担心：

- 前面已经得出的赚钱规律，是否已经明确规划到：
  - `选股`
  - `RL 训练 / 奖励`
  - `业务读板`
- 答案是：**已经规划到了**
- 这里只保留“防遗忘映射”，不再重复展开完整长说明

### 17.1 selector 层差异项

1. `opportunistic`
   - 上游高优先
   - 补量能爆发、右侧确认、假爆发过滤
2. `explorer`
   - 上游高优先
   - 补修复成功、回踩质量、二次确认
3. `stable`
   - 上游高优先
   - 强化利润保留型强票识别
   - 降低“看着稳但真实拿不住”的票
4. `trend`
   - 上游高优先
   - 强化趋势保留而不是瞬时热度
   - 过滤假突破和拥挤末端假趋势

### 17.2 RL / holding 层差异项

1. `opportunistic`
   - 更偏 `5-10` 天兑现
   - 惩罚长持后回吐
2. `explorer`
   - 更偏 `10-20` 天修复续航验证
   - 不鼓励太早卖出
3. `stable / trend`
   - 核心不是统一更早止盈
   - 而是区分利润保留、续航确认和高回吐风险
4. 当前固定读法
   - `held / reward` 仍不是第一主线
   - 只有在上游和 downstream 证据收口后，才进入正式修题序列
5. 当前候选设计固定口径
   - 不做 4 套完全不同的 reward 逻辑
   - 固定按 `18.4A` 的“同一骨架 + 分 trader horizon / 回吐 / 续航权重差异”推进
   - `opportunistic` 偏 `5/10d`
   - `explorer` 偏 `10/20d`
   - `stable / trend` 重点不是固定时间，而是利润保留与回吐控制

### 17.3 业务读板层差异项

1. 输出正式 4 档下的 trader 优先级提示
2. 输出单票为什么更像某个 trader 的解释
3. 输出持仓当前更像：
   - 该多给耐心
   - 该短兑现
   - 还是已进入高回吐风险

### 17.4 跨层共性约束

1. 不要把上游漏票问题偷塞给 `RL / reward`
2. 不要把未来路径统计直接当正式实时特征
3. 不要让业务读板越权变成正式交易裁决
4. 不要让研究标签和正式 4 档状态机混用

### 17.5 当前这一节的固定职责

`17.*` 现在只负责一件事：

- 防止后面继续推进时忘记“哪类规律该落到哪一层”

真正的主入口仍然是：

1. `0.4 当前可执行总表`
2. `0.6 当前实施任务单`
3. `0.6.1 总工作项状态台账`

### 17.6 落地跟踪总表

这一节把前面已经得到的规律，再压成后续可持续跟踪的一张表。

目的不是增加新流程，而是防止后面继续调研时：

- 只记得“这类票以前赚过”
- 但忘了应该改 `selector`、`RL / reward`，还是 `业务读板`

#### stable

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 强化“利润保留型强票”识别，补 `retention_20d / retention_60d / mae_20d / retrace_from_mfe`，降低中途大颠簸票 | 中 | 现有 stable 候选池是否漏掉历史 oracle 强票；若漏掉，主要漏在“续航质量”还是“回撤质量” |
| `RL / reward` | 按 `18.4A` 候选骨架，更重 `10/20d` 利润保留，增加过早止盈惩罚，奖励“利润保留良好时延缓卖出” | 中 | 命中强票后，当前持仓管理是否系统性卖早；`10/20d` 权重化表达是否优于当前单步主线 |
| `业务读板` | 增加 `stable_continuation_hint` 与“当前卖出是否过早”解释 | 低 | 是否能明显帮助区分“该继续拿”和“只是账面浮盈” |

#### trend

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 强化趋势保留而不是瞬时热度，补“假突破后回吐风险”与 `retention / retrace` 类特征 | 中 | 当前 trend 是否把拥挤末端假趋势误当成主升段 |
| `RL / reward` | 按 `18.4A` 候选骨架，更重 `10d` 趋势延续与利润保留，惩罚冲高回落和终点收益转差 | 中 | 命中趋势票后，当前规则是“卖早”更多，还是“回吐后才卖”更多；假突破回吐惩罚是否能稳定增益 |
| `业务读板` | 增加 `trend_retention_hint`、真趋势/假趋势解释、回吐风险提示 | 低 | 是否能帮助人工快速识别“还能拿”还是“已进入高回吐风险” |

#### opportunistic

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 这是当前第一优先修题对象。强化 `amount_ratio_10v10 / volume_ratio_10d / volume_ratio_10v10 / energy_confirm_uptrend`，补右侧确认和短期收益拉开能力，降低假爆发票 | 高 | 现有 opportunistic 是否根本选不到历史最强爆发票；若选不到，缺的是量能确认、题材强度，还是右侧确认 |
| `RL / reward` | 按 `18.4A` 候选骨架，更重 `5/10d` 收益、显著加大回吐惩罚；放行长持必须基于高置信续航证据 | 中 | 命中强票后，当前持仓规则是否把短爆发拖成回吐；偏 `5/10d` 权重是否优于统一单步表达 |
| `业务读板` | 增加 `opportunistic_take_profit_hurry_hint`，提示更适合 `5 / 10 / 20` 天哪一种节奏，并在正式 4 档下提示是否降权 | 低 | 是否能帮助把短跑票和可续航票区分开 |

#### explorer

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 这是当前第二优先修题对象。强化修复成功而不是乱试，补止跌质量、缩量回踩质量、修复后二次放量确认，降低深跌飞刀与纯追热 | 高 | 当前 explorer 是否把“高波动乱试”误当成“修复确认” |
| `RL / reward` | 按 `18.4A` 候选骨架，更重 `10/20d` 修复后续航，不鼓励太早卖出；但当前仍排在 `v5+50` 上游正式收口之后，不与本轮 current promote 混改 | 中 | 命中修复强票后，当前是否普遍给的耐心不够；偏 `10/20d` 权重是否能更好保留修复收益 |
| `业务读板` | 增加 `explorer_repair_quality_hint`，显示修复启动/确认/失败风险，以及 explorer 是否适合主导；允许先做解释层增强，不先放松 downstream 正式约束 | 低 | 是否能帮助区分“可试修复”和“危险反抽” |

#### 跨 trader 总表

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 先把票选对。把“利润能否留下来”“会不会洗掉真实持有者”“单日放量 vs 持续确认放量”做成显式候选质量特征 | 高 | 现有 4 个 trader 对历史 oracle 强票的命中率、排序位置、状态分层命中率 |
| `RL / reward` | 先管拿法。固定按 `18.4A` 的同一骨架，把利润回吐、续航确认、高回吐风险拆开建模，并按 trader 调 horizon 权重，不让 RL 偷偷替代 selector | 中 | 命中 oracle 强票后，收益损失主要来自卖早、卖晚，还是止损位置不对；分 trader horizon 权重是否比统一表达更贴近真实最强股票节奏 |
| `业务读板` | 先管解释和节奏。输出正式 4 档下 trader 优先级、单票画像解释、持仓续航提示 | 中 | 这些解释是否真能帮助后续业务和人工复盘定位偏差 |

#### 当前顺序固定

说明：

- 本节是落地跟踪表口径下的固定顺序；
- 当前已与 `0.3` 对齐；
- 若后文看到别处再次写优先级，以 `0.3` 和 `0.4` 为总入口。

后续默认按这个顺序推进，除非新的只读数据证据明确反对：

1. **先做 `selector` 偏差对照**
   - 看现有 trader 是否能选到历史 oracle 最强票
2. **再做 `RL / holding` 偏差对照**
   - 看命中后是否卖早、卖晚、或没有按 trader 性格管理
3. **最后补 `业务读板`**
   - 把前两层得到的规律读出来，支持人工复盘和后续业务消费

这样后面继续分析时，就不会只停在“发现规律”，而会始终落到：

- 哪些规律该进 `selector`
- 哪些规律该进 `RL / reward`
- 哪些规律该进 `业务读板`

## 18. 这些建议能不能落地，证据够不够

## 结论小结（北京时间 2026-05-18 09:02）

1. 前面已经写入文档的建议，**不是空泛建议**，大部分都有本地数据支持。
2. 但它们的“可落地程度”并不一样，必须分成三类：
   - **可直接落到 selector 正式研究/paired-control 的建议**
   - **可直接落到业务读板/只读解释层的建议**
   - **目前只有方向证据，还不能直接落正式 RL / 持仓主链的建议**
3. 最大的边界在于：
   - `retention_20d / retention_60d / mae_20d / retrace_20d / retrace_from_mfe`
   - 这些指标很有价值，但本质上属于**未来路径统计**
   - 它们能作为研究标签、评估标准、训练目标、偏差分析指标
   - **不能直接当成当日实时选股字段喂给正式主链**
4. 因此，真正稳妥的落地方式应该是：
   - 先把这些规律当成 **oracle 评估目标**
   - 再用当前可实时获得的结构、量能、板块、市场状态字段去逼近这些目标
   - 而不是把马后炮指标直接塞进正式策略

### 18.0 当前缩略读法

如果现在只关心“这些建议到底能不能进工程”，本节只看下面 4 句：

1. `selector`
   - 大部分建议已具备正式字段或正式研究落点，当前最容易直接推进
2. `业务读板 / hint`
   - 也很容易先做，但必须保持 `facts-only / hint-only`
3. `RL / reward / holding`
   - 方向证据强，但当前仍只适合 `reward_candidate / regression / offline eval`
4. 未来路径统计
   - 只能先做评估目标、研究标签、偏差标准，不能直接塞正式实时主链

### 18.1 证据来源分层

本节结论来自 4 类证据，不能混为一谈：

1. **本地全量马后炮统计**
   - 区间：`2024-01-02 ~ 2026-05-15`
   - 可执行样本：`2,630,294`
   - 股票数：`5,271`
   - 这是“历史上什么规律更赚钱”的主证据
2. **项目现有正式字段与契约**
   - 用来判断“这些建议有没有现成落点”
3. **现有研究/归档文档**
   - 用来判断“某些字段以前是否已经做过覆盖率、IC、paired-control 或因子治理”
4. **尚未完成的偏差对照**
   - 这部分还不能包装成确定结论
   - 尤其是“当前 trader 到底漏选了多少 oracle 强票”“命中后到底是不是卖早了”

### 18.2 三种落地等级

#### A. 可直接落地

含义：

- 当前项目已有字段
- 已有正式或准正式消费位置
- 只要按既有治理流程做 paired-control / 只读接线即可推进

#### B. 可落地，但要先做桥接

含义：

- 方向有数据支持
- 但还缺“实时可用代理特征”或缺“正式消费桥接”
- 不能直接说已经能上主链

#### C. 目前只算研究结论

含义：

- 历史统计支持这个方向
- 但当前既没有正式字段，也没有足够样本或契约授权
- 只能先保留成研究假设/奖励候选/读板候选

#### 当前最有用的压缩结论

| 层 | 当前落地等级 | 当前统一读法 |
|---|---|---|
| `selector` | A / B 为主 | 先修 `opportunistic / explorer`，再补 `stable / trend`；未来路径指标只做标签和评估目标 |
| `RL / reward / holding` | B / C 为主 | 只进 `reward_candidate / regression / offline eval`，不直接改正式 baseline |
| `业务读板 / hint` | A 为主 | 可先落解释层，但不得越权变成正式裁决 |

### 18.3 selector 层：哪些能直接落

#### 高置信可直接落地

1. **`opportunistic` 的量能爆发画像**
   - 证据：
     - top10% 样本相对中位样本：
       - `amount_ratio_10v10 +0.1775`
       - `volume_ratio_10d +0.1713`
       - `energy_confirm_uptrend +0.0860`
   - 现有落点：
     - `trad_data/unified/derived/stock_behavior/daily/*.csv`
     - `zservices/data/stock_behavior_runtime.py`
     - `share/utils/stock_selection_feature_builders.py`
     - `strategies/stock_selector_lgbm_ranker.py`
     - README / `PROJECT_CONTRACTS` / `MODEL_VERSION_REGISTRY` 已明确：
       - `trend / opportunistic / explorer` 正式可用
         - `amount_ratio_10v10`
         - `volume_ratio_10v10`
         - `energy_confirm_uptrend`
         - `energy_stall_risk`
         - `quiet_pullback_quality`
   - 结论：
     - **这不是空建议，是可直接进入 selector 修题的高置信建议**

2. **`explorer` 的修复质量画像，先从现有结构/energy 代理落地**
   - 证据：
     - explorer top 样本并不是乱试错，更像修复后续航
     - `retention_20d / retention_60d` 更高，`mae_20d / retrace_20d` 更低
   - 现有落点：
     - 结构字段已正式进入 LGBM selector：
       - `structure_pullback_quality`
       - `structure_distribution_risk_score`
     - energy profile 也已正式供 `trend / opportunistic / explorer` 使用
   - 结论：
     - **可以落地**
     - 但当前落地方式不是直接用“修复成功”真值，而是先用结构+量能代理逼近

3. **正式 4 档市场状态下的 trader 权重/解释层**
   - 证据：
     - 正式 4 档来自 `market_index_risk_facts -> position_cap_4_state_read`
     - 可高置信复原，且项目已有 `market_env_trader_weight_policy`、`trading_plan_brief`、`weekly_governance_review`
   - 结论：
     - **这部分能直接落到读板和权重影子解释**
     - 但是否改正式 apply，要继续遵守当前 shadow 边界

#### 有证据，但需要桥接后落地

1. **`stable / trend / explorer` 的“利润保留型强票”识别**
   - 证据：
     - `stable` top10%：
       - `retention_20d +0.3256`
       - `retention_60d +0.2082`
       - `mae_20d -0.0227`
       - `retrace_20d -0.0237`
     - `trend` top10%：
       - `retention_20d +0.3910`
       - `retention_60d +0.2733`
       - `retrace_20d -0.0339`
     - `explorer` top10%：
       - `retention_20d +0.3292`
       - `retention_60d +0.2083`
   - 问题：
     - 这些字段本质上是未来路径统计，不能当实时线上特征直接用
   - 正确落地方式：
     - 先把它们作为：
       - selector 研究标签
       - quality repair 评估目标
       - oracle 偏差对照标准
     - 再反推哪些实时字段最能逼近它们
   - 结论：
     - **有强数据支持**
     - **但不是“现在就能直接接正式 selector 字段”的那种落地**

2. **`trend` 的假突破过滤**
   - 证据：
     - 历史上最赚钱的 trend 票并不是最热最挤的票
     - 核心差异在利润保留和回吐控制
   - 问题：
     - 当前文档更多是统计结论，还没把“假突破代理字段”彻底抽成正式可用实时特征
   - 结论：
     - **方向对，证据足**
     - **但还需要偏差对照和实时代理特征收敛**

### 18.4 RL / holding / reward：哪些还不能直接说已经能上

这一层必须更保守。

原因不是方向没价值，而是项目当前正式边界本来就更严格：

- README 已明确当前正式 baseline reward 是 `log_return_net_fee`
- reward 新点子必须走 `reward_candidate` / regression / offline eval
- `held_action_score` 当前仍主要是只读解释与研究证据
- README 还明确：
  - `trend / opportunistic` 的 held 样本补充，当前仍依赖 replay / shadow 补样本

#### 可以说“有方向证据”，但不能说“已足够正式落地”

1. **`stable / trend / explorer` 不应默认更早止盈**
   - 证据：
     - oracle top 股票上，三者普遍 `hold_20` 优于过早卖出
     - 本质原因是强票的利润保留好、回吐相对小
   - 结论：
     - **有数据支持**
     - 但这更像“持仓研究方向”和“reward candidate 方向”
     - **还不能直接说已经有足够正式证据改 RL 主线**

2. **`opportunistic` 应显著偏短持有、快兑现**
   - 证据：
     - 历史最强 opportunistic 票高度依赖短时间爆发
     - 虽然 oracle top 龙头有时 `hold_20` 更高，但现实更应以 `5-10` 天主导
   - 结论：
     - **方向有强证据**
     - 但真正落到 RL reward，需要现有持仓样本与回放证据继续补

3. **把“利润回吐”“续航确认”写入 reward**
   - 证据：
     - 这是从 oracle 路径统计里反推出来的合理方向
   - 问题：
     - 当前更多是研究层逻辑正确
     - 还缺正式 reward regression 证据证明“不伤主线、确实更赚钱”
   - 结论：
     - **属于 B 到 C 之间**
     - 适合做 reward candidate，不适合现在包装成正式已落地建议

### 18.4A 分 trader 多周期 reward candidate 参数草案

这一节只回答一件事：

- 如果后面真的开 `reward_candidate / regression / offline eval`
- 应该按什么口径，把 4 个 trader 的时间维度差异写进 reward 候选

先固定 3 条边界：

1. **不做 4 套完全不同的 reward 逻辑**
   - 应保持同一 reward 骨架
   - 只调整不同 trader 的 horizon 权重、回吐惩罚权重、续航确认权重
2. **不把固定持有天数写成 reward**
   - 允许“多周期收益项”
   - 不允许“第 5 天奖励 / 第 10 天惩罚”这类固定节奏写法
3. **不让 reward 替 selector 擦屁股**
   - reward 只回答“已命中的票怎么拿”
   - 不回答“本来该不该买这只票”

#### 建议统一骨架

后续 reward candidate 如要开，统一按下面这套骨架展开：

- `base_reward`
  - 继续用 `log_return_net_fee`
- `multi_horizon_return`
  - 只做分 trader 权重差异
- `retrace_penalty`
  - 对中途大浮盈后明显回吐做惩罚
- `underwater_penalty`
  - 只做严重水下轻惩罚
- `cost_proxy`
  - 继续保留 turnover / invalid / execution friction 类代理
- `extension_gate`
  - 只表达“高置信续航时，允许少一点过早止盈”
  - 不表达固定持有天数

#### 分 trader 参数草案

| trader | 主要风格定位 | `multi_horizon_return` 候选权重 | `retrace_penalty` | `underwater_penalty` | `extension_gate` 候选读法 | 当前判断 |
|---|---|---|---|---|---|---|
| `stable` | 稳健续航、利润保留、少乱动 | `5d=0.15 / 10d=0.35 / 20d=0.50` | 中高 | 中 | 只有利润保留质量持续良好时，少一点过早卖出 | 更像“留得住利润”，不该按短打管理 |
| `trend` | 趋势延续、真趋势保留、防假突破回吐 | `5d=0.20 / 10d=0.45 / 20d=0.35` | 高 | 中 | 只有趋势未破坏、回吐风险未显著上升时，延后止盈 | 介于 stable 和 opportunistic 之间 |
| `opportunistic` | 爆发拉开、短兑现、高赔率快钱 | `5d=0.45 / 10d=0.40 / 20d=0.15` | 很高 | 低中 | 默认不鼓励长拿；只有高置信续航时才放慢兑现 | 四者里唯一应显著偏短节奏 |
| `explorer` | 修复确认、修复后续航、不是乱试 | `5d=0.15 / 10d=0.35 / 20d=0.50` | 中 | 中 | 只有修复确认继续增强时，允许多给时间 | 更适合 `10-20` 天验证修复 |

说明：

1. 这里的 `5d / 10d / 20d` 只是 **reward candidate 的 horizon 权重草案**
   - 不是正式固定持仓天数
   - 不是正式卖点规则
2. `extension_gate`
   - 只能来自高置信续航/修复确认/趋势未破坏这类状态信号
   - 不能直接写成“持有满 N 天就放行”
3. `retrace_penalty`
   - 对 `opportunistic / trend` 应更重
   - 对 `stable / explorer` 则更强调“利润保留质量下降后再惩罚”

#### 这张表为什么和已有研究一致

1. `opportunistic`
   - 历史最强股票更像短时间爆发和快速拉开收益差
   - 但当前真实已买到样本又不支持机械统一延长到 `5/10/15` 天
   - 因此最合理的写法不是“统一短持有规则”，而是：
     - 更重 `5d / 10d`
     - 更重回吐惩罚
     - 长拿必须额外过高置信续航门
2. `explorer`
   - 历史最强股票更像修复后续航
   - 因此更适合把 reward 候选重心放在 `10d / 20d`
   - 不是奖励乱试错
3. `stable / trend`
   - 历史最强股票并不是“更早卖更好”
   - 更像：
     - 强票利润保留更好
     - 回吐更小
     - 真趋势比短期热度更重要

#### 什么时候这张表才算能升格

只有同时补齐下面 4 件事，才允许从“参数草案”升为“正式 reward candidate 任务”：

1. reward regression
2. offline eval
3. held replay / shadow 补证据
4. 20d / 60d 真钱证据不劣于当前主线

在此之前，这一节的固定口径是：

- **这是可执行的候选设计草案**
- **不是正式默认 reward**

### 18.4B 当前 reward_candidate 真实已跑参数事实

这一步专门回答：

- 项目里已经跑过的 `reward_candidate__*__2026-05-12`
- 到底真实改了哪些 reward 旋钮

只读对照结果如下：

1. **4 个 trader 一致的真实改动**
   - `optimization_lane`：`baseline -> reward_candidate`
   - `optimization_pack_id`：切到 `reward_candidate__{trader}__2026-05-12`
   - `risk_pressure_reward_scale`：`0.30 -> 0.00`
   - `risk_pressure_reward_scale_effective`：`0.30 -> 0.00`

2. **当时那批 reward candidate 的共同不变项（历史批次，只读留痕）**
   - `reward_mode` 仍是 `log_return_net_fee`
   - `invalid_action_penalty` 未改
   - `preferred_holding_count_min / max` 未改
   - `holding_count_penalty_coef` 未改

   补充当前代码事实（北京时间 2026-05-28）：

   - 这条“共同不变项”只描述当时那批历史 reward candidate；
   - 当前 `stable / opportunistic` 已继续做了最小训练侧收口：
     - `stable.turnover_penalty_coef` 已小幅上调；
     - `opportunistic.turnover_penalty_coef / ent_coef` 已同步调整；
   - 因此本段不得再被读成“当前正式默认训练配方完全没动”。

3. **当前这批 reward candidate 的更准确读法**
   - 它们并不是“分 trader 多周期收益 reward 已开跑”
   - 更像是：
     - 先把正式 baseline 里的 `risk_pressure_reward_scale`
     - 从弱引导 `0.30`
     - 降到 `0.00`
     - 看主线表现和行为是否变化

4. **治理留痕也支持这个判断**
   - 这批 manifest 都写了：
     - `reward_candidate 未注册预设 pack=...`
     - 当前仍应先看 `smoke + formal regression + 20d/60d` 真钱证据
   - 说明它们已经进入了 reward candidate 训练车道
   - 但还不是清晰注册、语义明确的正式 reward 候选包

#### 这对后续 18.4A 的意义

因此，后续如果要继续推进 `18.4A`，应该明确分成两步：

1. **先承认当前已跑过的 reward candidate 很浅**
   - 目前只证明：
     - 项目有 reward candidate 训练链
     - 且这条链已经真实跑过
   - 但还没真正进入：
     - 分 trader 多周期收益项
     - 回吐惩罚项
     - 修复续航确认项

2. **下一批真正值得开的 reward regression**
   - 才应该开始把 `18.4A` 的分 trader horizon 权重、回吐惩罚、续航放行门，逐项做成明确候选

结论固定为：

- **当前 reward candidate 训练链存在，但实际已跑参数仍很浅**
- **`18.4A` 代表的是下一阶段应开的真正 reward candidate 设计，不是对当前已跑候选的复述**

### 18.4C 基于本地 oracle TOP 股票结果的多周期 reward 规划依据

这一节只做一件事：

- 把 `14.* / 15.*` 已经用本地全量数据得出的 oracle 结果
- 直接压成多周期 reward 该怎么规划的依据

这里的依据全部来自本地只读研究，不是主观偏好：

- 时间范围：`2024-01-02 ~ 2026-05-15`
- 股票日线主表：`trad_data/unified/raw/stock/stock_daily/daily/*.csv`
- 可用样本：`2,630,294` 条交易日样本，`5,271` 只股票
- 研究口径：先按 trader 语义定义 oracle 目标函数，再看各 trader top 股票和 top10% 样本在 `5/10/20/60` 维度上的收益、利润保留、回吐和回撤差异

#### 先给结论

1. **这一步已经有本地数据支持，不是空设计**
2. **4 个 trader 的多周期 reward 不该共用同一组 horizon 权重**
3. **但也不能写成固定持有天数奖励**
4. **更合理的写法是：同一 reward 骨架下，按 trader 调整 horizon 优先级 + 回吐 / 续航惩罚权重**

#### 本地数据压出来的 horizon 优先级

| trader | 本地 oracle 结果读法 | horizon 优先级 | reward 规划含义 |
|---|---|---|---|
| `stable` | 本地全量 top 股票在四档里几乎都显示 `hold_20` 最优；top10% 样本最显著的是 `retention_20d / retention_60d` 提升、`mae_20d / retrace_20d` 更低 | `20d > 10d > 5d`，并兼顾 `60d` 利润保留 | 不追求短爆发；优先奖励中期收益留下来，惩罚中途利润大回吐 |
| `trend` | 本地全量 top 股票同样多数 `hold_20` 最优；top10% 样本对 `retention_20d / retention_60d`、`ret_60d / ret_20d` 的改善最强 | `20d ~= 10d > 5d`，并保留 `60d` 趋势保留参考 | 重点奖励趋势延续和终点收益保留，强惩罚冲高回落和假突破回吐 |
| `opportunistic` | 本地全量 top 股票虽然上帝视角下常见 `hold_20` 更高，但 top10% 样本最鲜明的是 `mfe_10d / ret_10d / ret_20d`、放量确认、右侧强度；结合真实已买到样本，又不支持机械长拿 | `10d > 5d > 20d` | 重点奖励短中期快速拉开收益差，强惩罚长持回吐；`20d` 只能保留低权重，不可当主导 |
| `explorer` | 本地全量 top 股票在四档里基本也是 `hold_20` 最优；top10% 样本显示 `ret_10d / ret_20d / ret_60d` 同时改善，但语义是修复后续航，不是短打 | `20d > 10d > 5d`，并兼顾 `60d` 修复保留 | 重点奖励修复确认后的中期延续，不鼓励过早卖出，也不奖励乱试错 |

#### 为什么 `opportunistic` 不能简单照抄 `hold_20`

本地数据已经给出两个同时成立的事实：

1. **上帝视角下的最强机会股，拿到 `20d` 往往还能更赚**
2. **但当前系统真实买到的机会股，并不支持机械延长到 `5/10/15` 天就更赚钱**

因此，`opportunistic` 的 reward 规划必须比其他 3 个 trader 更保守：

- 可以保留少量 `20d` 权重
- 但主导权重仍应放在 `5/10d`
- 且必须把 `retrace_penalty` 拉高
- 只有高置信续航时，才允许放慢兑现

#### 为什么 `stable / trend / explorer` 不该被做成短打 reward

本地全量结果已经说明：

1. `stable`
   - 关键不在爆发
   - 而在利润保留、回撤浅、赚到的钱别吐回去
2. `trend`
   - 关键不在“当天最热”
   - 而在趋势能否保留到 `20/60d`
3. `explorer`
   - 关键不在乱试
   - 而在修复后是否真的能延续一段

所以这 3 个 trader 的 reward 规划应该共同满足：

- `20d` 权重高于 `5d`
- `retrace_penalty` 不能太轻
- `extension_gate` 应该服务“少一点过早卖出”
- 不能被误做成 `opportunistic` 式快兑现

#### 对 18.4A 参数草案的直接修正读法

因此，`18.4A` 里原来的参数草案，当前应按下面口径理解：

1. `stable`
   - 继续按“`20d` 主导，`10d` 次之，`5d` 最低”
   - 更适合把 `retention / retrace / mae` 作为 reward 候选的核心参考
2. `trend`
   - 不宜把 `10d` 拉得明显高于 `20d`
   - 更合理的是 `10d / 20d` 双核心，`20d` 略优先
3. `opportunistic`
   - 是当前唯一应明显偏 `5/10d` 的 trader
   - 但仍应保留少量 `20d` 权重，防止把真龙头过早一刀切卖掉
4. `explorer`
   - 更适合和 `stable` 接近的中期权重结构
   - 但其 `extension_gate` 应更强调“修复确认继续增强”

#### 当前最推荐的第一轮 reward regression 起点

如果后面要按本地数据优先级开第一轮真正的多周期 reward regression，当前最推荐顺序是：

1. **`opportunistic`**
   - 因为它的 horizon 差异最鲜明
   - 最容易验证“偏 `5/10d` 是否比统一单步 reward 更贴近 trader 语义”
2. **`explorer`**
   - 因为它的“修复后续航”与当前 reward 主线差异也很清楚
   - 但进入 reward regression 之前，先保持 `v5+50` 正式口径单独稳定一段，避免把上游 current promote 与 reward 归因混在一起
3. **`stable / trend`**
   - 它们方向也清楚
   - 但共同点更多，且当前第一主矛盾仍是上游送池和排序，不宜抢在前面

结论固定为：

- **多周期 reward 应该先由本地 oracle TOP 股票结果反推**
- **当前本地数据已经足够支持 horizon 规划顺序**
- **第一轮最值得开的，不是四个 trader 一起上，而是先做 `opportunistic`，再做 `explorer`**

### 18.5 业务读板 / policy：落地性最强

这一层是当前最容易稳妥落地的。

原因：

- 它不直接改单子、仓位、RL 主脑
- 项目已有很多只读 summary / brief / weekly review / diagnostics 落点
- 正好适合先把 oracle 结论变成“解释能力”

#### 可高置信落地的读板建议

1. 正式 4 档下的 trader 优先级提示
2. 单票为什么更像某个 trader 的解释
3. 当前持仓更像：
   - 应继续拿
   - 高回吐风险
   - 适合短兑现
   - 修复确认不足

结论：

- **业务读板层不是空建议**
- **是当前最容易低风险承接这些规律的层**
- 但必须守住边界：
  - 先做 `facts-only / hint-only`
  - 不自动反改正式订单、仓位、RL observation、reward

### 18.6 当前最稳的判断

把前面所有建议按“是否真能落地”压缩后，当前最稳的判断是：

1. **selector 层**
   - 不是空建议
   - 大量建议已经有字段、有契约、有正式研究落点
   - 尤其 `opportunistic` 和 `explorer` 的上游修题，落地性最强

2. **RL / reward 层**
   - 不是没证据
   - 但目前更多是“方向证据强，正式落地证据还不够”
   - 只能先进入 reward candidate / held shadow / replay 补证据

3. **业务读板层**
   - 最容易先落
   - 最适合作为当前阶段把 oracle 规律沉淀成稳定能力的载体

### 18.7 后续执行纪律

后面继续推进时，必须按下面的口径执行，避免把“有价值的规律”误包装成“已经正式可用”：

1. **凡是未来路径统计字段**
   - 先当评估目标、研究标签、偏差分析指标
   - 不直接塞正式线上特征

2. **凡是已有实时字段 + 已有正式契约授权的**
   - 先从 selector paired-control 或只读读板做

3. **凡是会改 RL reward / holding 主脑的**
   - 必须额外补：
     - replay / shadow 样本
     - reward regression
     - offline eval
   - 没补齐前，不得包装成正式可直接落地

#### 18.7.1 本节和当前入口的关系

- `18.*` 当前只负责回答：
  - 哪些建议能落
  - 哪些只能先做候选
  - 哪些必须等补证据
- 真正的开工顺序仍只认：
  - `0.3`
  - `0.6`
  - `0.6.1`

## 19. 这些建议和模块职责是否匹配，会不会互相打架

## 结论小结（北京时间 2026-05-18 08:54）

1. 当前方案里大部分建议，**和模块自身职责是匹配的**。
2. 但如果不守边界，最容易出问题的地方有 3 个：
   - 把本该由 `selector` 解决的“买什么票”问题，硬塞给 `RL / holding`
   - 把 `业务读板 / hint` 误升级成自动交易裁决
   - 把研究用未来路径统计，误当成实时正式线上特征
3. 因此，这套方案不是天然不会冲突，而是必须按“**上游选票、中游拿票、下游解释**”来落：
   - `selector` 负责：更像哪个 trader、该不该进候选池
   - `RL / holding` 负责：进来以后怎么拿、怎么卖、怎么减少回吐
   - `业务读板 / policy` 负责：把状态、偏差、优先级、解释读出来
4. 只要守住这个分层，建议之间是**互补关系**，不是互相矛盾。

### 19.0 当前缩略读法

本节现在只保留 3 条最关键的职责边界：

1. `selector`
   - 负责回答“买什么”
2. `RL / holding`
   - 负责回答“买进来以后怎么拿、怎么卖”
3. `业务读板 / hint`
   - 负责回答“为什么这样做”，默认不能越权成正式交易裁决

如果只需要当前可执行约束，记住下面 3 条即可：

1. 不把上游漏票问题塞给 `RL / reward`
2. 不把 `hint / diagnostics` 升级成正式订单或仓位裁决
3. 不把未来路径统计塞进正式实时特征

### 19.1 项目正式职责边界

结合 README、`PROJECT_CONTRACTS`、`RL_MAINLINE_GUIDE`，当前正式职责读法可以压成 3 句：

1. **`selector`**
   - 负责回答：**买什么**
   - 输出的是候选股、排序、风格贴合、候选质量
   - 不直接决定最终仓位和下单

2. **`RL / holding`**
   - 负责回答：**买进来以后怎么拿、怎么减、怎么退**
   - 当前正式 RL 主线仍有严格 reward / observation / serving 边界
   - 不该偷偷接回上游选股职责

3. **`业务读板 / policy / diagnostics`**
   - 负责回答：**当前系统为什么这么做、当前风险和优先级是什么**
   - 可以解释、提示、辅助
   - 但默认不能直接把 hint 变成订单、仓位或 RL 输入

### 19.2 当前方案和职责是否匹配

#### 1. selector 建议，职责匹配度高

前面给出的这些建议，本质都在回答“什么票更值得入选”：

- `opportunistic` 的量能爆发画像
- `explorer` 的修复质量画像
- `trend` 的假突破过滤
- `stable` 的利润保留型强票筛选

这些都属于：

- 候选质量
- 风格适配
- 候选排序

因此它们天然应该归 `selector`。

结论：

- **匹配**
- 这部分不是越权

#### 2. RL / holding 建议，职责匹配，但必须克制

前面给出的这些建议，本质都在回答“已经选中的票，应该怎么拿”：

- `stable / trend / explorer` 不要过早止盈
- `opportunistic` 更适合 `5-10` 天兑现
- 奖励利润保留、惩罚利润回吐
- 奖励修复后续航，而不是只奖励瞬时冲高

这些属于持有过程管理，理论上是 `RL / holding` 职责范围内的。

但要注意两个边界：

1. **不能把“该不该买这只票”回灌给 RL**
   - 否则 RL 会被迫替 selector 擦屁股
2. **不能把固定持有天数、固定节奏硬塞进正式 reward**
   - `RL_MAINLINE_GUIDE` 已明确：
     - 固定买卖节奏
     - 固定持有天数
     - 显式仓位建议
     - 市况阶段直接硬塞 reward
     都不该直接进 reward

结论：

- **方向上匹配**
- **但落地时必须避免把 RL 重新变成第二个选股器或第二个交易政策主脑**

#### 3. 业务读板 / hint 建议，职责匹配度也高

前面给出的这些建议，本质都在回答：

- 当前为什么更适合某个 trader
- 当前持仓更像该继续拿还是该警惕回吐
- 当前市场 4 档下谁应优先
- 当前单票更像修复确认还是假突破

这类建议天然适合：

- `trading_plan_brief`
- `weekly_governance_review`
- `diagnostics`
- `style_fit / structure_intent / held_action` 只读解释层

结论：

- **匹配**
- 也是当前最不容易越权的一层

### 19.3 最容易互相影响或矛盾的地方

#### 冲突 1：selector 和 RL 重复判断“该不该买”

这是当前最需要防的。

错误做法：

- selector 没把强票选出来
- 然后希望 RL 靠 reward 学会“绕过错误候选重新赚钱”

后果：

- RL 被迫学上游缺陷
- reward 语义会变脏
- 训练不稳定
- 以后很难区分到底是选股差，还是拿法差

正确口径：

- **selector 先回答“该不该进池、排第几”**
- **RL 再回答“进来以后怎么拿”**

#### 冲突 2：业务读板和 TradingPolicy / PositionSizing / Team Gate 越权

错误做法：

- 把 `stable_continuation_hint`
- `trend_retention_hint`
- `opportunistic_take_profit_hurry_hint`
- `explorer_repair_quality_hint`

直接升级成自动改单、自动放仓、自动调权

后果：

- 只读解释变成隐形交易主链
- 破坏现有契约
- 很难审计

正确口径：

- 先作为：
  - diagnostics
  - brief
  - review
  - hint-only policy readout
- **不得直接跳成正式裁决输入**

#### 冲突 3：研究标签和正式状态机混用

错误做法：

- 把 `普涨主升 / 指数偏强但分化 / 退潮防守`
  直接当正式状态机
- 或把 `震荡轮动` 当成高置信正式状态

后果：

- 研究语义和正式消费语义混在一起
- 后续所有 compare、训练、读板都会乱

正确口径：

- 正式主状态仍用：
  - `strong / normal / short_risk / extreme_risk`
- 临时研究标签只作复盘描述，不作正式主链输入

#### 冲突 4：未来路径统计和实时特征混用

错误做法：

- 直接把
  - `retention_20d`
  - `retention_60d`
  - `mae_20d`
  - `retrace_20d`
  - `retrace_from_mfe`
  当成实时正式特征

后果：

- 语义错位
- lookahead 风险
- 研究结果伪装成线上能力

正确口径：

- 这些字段只适合：
  - oracle 评估目标
  - 研究标签
  - 偏差对照标准
  - reward / holding 候选设计参考

### 19.4 当前方案里有没有内在矛盾

目前没有发现“同一层内自相矛盾”的建议。

更准确地说：

- 它们不是互相打架
- 而是在回答不同层的问题

例如：

1. **`opportunistic`**
   - selector：更强调量能爆发和右侧确认
   - RL：更强调短兑现、少拖长
   - 读板：提示当前更适合 `5 / 10 / 20` 天哪种节奏

这三者是同一逻辑链的上下游，不矛盾。

2. **`stable / trend / explorer`**
   - selector：更强调利润保留型强票、修复质量、假突破过滤
   - RL：更强调减少过早止盈、减少利润回吐
   - 读板：解释当前是否已经进入高回吐风险

这也是上下游配合，不矛盾。

### 19.5 当前最推荐的职责对齐写法

为了避免后面执行时互相越权，后续默认按下面的写法推进：

1. **凡是“买什么票”的规律**
   - 归 `selector`

2. **凡是“买进来以后怎么拿”的规律**
   - 归 `RL / holding`

3. **凡是“为什么这样做、当前适不适合、风险在哪”的规律**
   - 归 `业务读板 / diagnostics / hint`

4. **凡是未来路径统计**
   - 只当研究目标和评估标准
   - 不直接当正式实时输入

### 19.6 结论

当前 `fix-celue-1` 里给出的分层建议，整体上：

- **职责匹配**
- **没有发现根本性自相矛盾**
- **真正的风险不在建议本身，而在后续实现时是否越权**

所以后面推进时，关键不是推翻这些建议，而是坚持下面这条纪律：

- **先修 selector 该修的**
- **再修 holding / reward 该修的**
- **最后把解释能力挂到读板**

不要跳层，不要混层，不要让下游替上游擦屁股。

## 20. 现有系统 vs oracle 的第一轮偏差对照

## 结论小结（北京时间 2026-05-18 09:23）

1. 第一轮偏差对照已经能回答一个核心问题：
   - **当前系统最大的损失，先发生在上游选股，不是在统一卖点。**
2. 更具体地说：
   - 很多历史 oracle 强票，系统连候选池都没送进来；
   - 送进来了，也经常没排进前 `20`；
   - 真正“已经选中但明显一日游、马上放弃”的证据，当前首轮只看到了弱信号。
3. 因此，后续修题优先级应进一步收紧为：
   - **第一优先：候选池 / selector 命中率**
   - **第二优先：selector 排序质量**
   - **第三优先：holding / reward / 卖点节奏**
4. 这和前面 oracle-first 研究的主结论是一致的：
   - `stable / trend / explorer` 的大问题，先不是“卖早”
   - 而是“前面没把最该买的票稳定送到手里”

### 20.1 本轮对照用了什么口径

本轮偏差对照分两层做：

1. **selector 偏差**
   - 时间：`2024-01-02 ~ 2026-05-15`
   - 对照对象：
     - 历史全市场 oracle 强票
     - `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
   - 看的不是最终收益，而是：
     - oracle 强票是否进入候选池
     - 是否进入该 trader 的 `selected_symbols`
     - 若命中，排名大概靠前还是靠后

2. **holding / 持续看好代理偏差**
   - 时间受限于 `reports/trader_plans/` 可用范围，只能先看 `2025-05-09 ~ 2026-05-15`
   - 当前只做保守代理，不直接把它包装成“正式卖点归因”：
     - oracle 强票一旦命中后，后续 `5/10` 个交易日里是否还持续进入同一 trader 的 `selected_symbols`
   - 说明：
     - 这只能回答“系统有没有持续看好”
     - 还不能完全等价于真实持仓是否卖早

### 20.2 selector 偏差主结果

首轮统计得到的核心指标如下：

| trader | 可对照日期 | oracle 事件数 | 命中率 | 候选池覆盖率 | 排序漏失率 | 候选池漏失率 | top1 日期命中率 | 命中后平均排名 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `stable` | `425` | `4250` | `0.87%` | `12.47%` | `11.60%` | `87.53%` | `1.88%` | `5.24` |
| `trend` | `425` | `4250` | `1.74%` | `14.75%` | `13.01%` | `85.25%` | `1.41%` | `9.08` |
| `opportunistic` | `465` | `4650` | `3.20%` | `7.61%` | `6.11%` | `92.39%` | `3.66%` | `87.48` |
| `explorer` | `425` | `4250` | `2.66%` | `11.62%` | `8.96%` | `88.38%` | `3.76%` | `13.30` |

先解释这些数字是什么意思：

1. **候选池覆盖率**
   - 历史 oracle 强票里，有多少至少被系统当天放进了 `candidate_universe`

2. **候选池漏失率**
   - 多少 oracle 强票，系统连候选池都没送进来

3. **排序漏失率**
   - 强票已经进池了，但没有进入该 trader 最终 `selected_symbols`

4. **命中率**
   - 最终真的进了该 trader 当天选股结果的比例

### 20.3 先看最关键的结论：主要损失先发生在候选池

这一点非常清楚。

四个 trader 都是：

- **候选池漏失率远高于排序漏失率**

也就是：

- 不是先“看到了强票，但排错了很多”
- 而是先“很多强票根本没进系统视野”

尤其明显的是：

1. **`opportunistic`**
   - 命中率虽然是 4 个 trader 里最高的 `3.20%`
   - 但候选池覆盖率只有 `7.61%`
   - 候选池漏失率高达 `92.39%`
   - 人话：真正的爆发票，大多数压根没进来

2. **`explorer`**
   - 候选池覆盖率 `11.62%`
   - 候选池漏失率 `88.38%`
   - 说明“修复后能走成一段”的票，也大多没先被送进候选池

3. **`stable / trend`**
   - 覆盖率略高一些，但也只有 `12%~15%`
   - 说明“利润保留型强票”和“真趋势票”的漏检同样很重

### 20.4 再看排序层：也有问题，但不是第一矛盾

虽然主损失先在候选池，但排序层也有清楚问题：

1. `stable`
   - 候选池覆盖率 `12.47%`
   - 最终命中率只有 `0.87%`
   - 说明就算强票已经进池，很多也没有排进最终前列

2. `trend`
   - 候选池覆盖率 `14.75%`
   - 最终命中率 `1.74%`
   - 排序层损失同样明显

3. `explorer`
   - 候选池覆盖率 `11.62%`
   - 最终命中率 `2.66%`
   - 比 `stable / trend` 好一些，但仍有明显排序损失

4. `opportunistic`
   - 一个特殊点是：
     - 它的命中后平均排名很靠后，约 `87.48`
   - 这说明在当前可比口径下，很多“后来证明确实是强票”的机会型样本，并不是作为高位核心票被系统识别出来
   - 更像是“偶然扫到，但没真正当核心”

人话：

- `opportunistic` 最像“看到了零星爆发票，但没把它们稳定当成最强核心”
- `stable / trend / explorer` 更像“前面没送够，后面排得也不够准”

### 20.5 按正式 4 档分层后，偏差有什么区别

按正式 `strong / normal / short_risk / extreme_risk` 分层看，首轮有几个清楚现象：

1. **`strong` 下命中普遍略好**
   - 尤其：
     - `explorer` 在 `strong` 下命中率 `4.82%`
     - `opportunistic` 在 `strong` 下命中率 `3.62%`
   - 说明市场偏强时，系统更容易把局部强票抓出来

2. **`short_risk / extreme_risk` 下候选池覆盖仍明显偏低**
   - 这点对 `opportunistic / explorer` 特别关键
   - 因为前面的 oracle 研究已经说明：
     - 很多历史最强爆发票、修复票，恰恰高产于 `short_risk / extreme_risk`
   - 但当前系统在这些状态下，对强票的送池能力明显不足

3. **`stable / trend` 在 `strong` 下也没明显解决问题**
   - `stable` 在 `strong` 下候选池覆盖率虽升到 `17.65%`
   - 但最终命中率仍只有 `0.82%`
   - `trend` 在 `strong` 下候选池覆盖率 `18.71%`
   - 最终命中率仍只有 `1.88%`

结论：

- 正式 4 档可以帮助我们分层定位问题
- 但真正的主矛盾依旧不是“市场状态定义错了”
- 而是“在这些状态下，对应 trader 最该抓的票，系统送池和排序都不够强”

### 20.6 命中后是否存在“一日游后很快消失”的明显证据

这里必须保守说。

当前用 `2025-05-09 ~ 2026-05-15` 的可用 `trader_plans` 和后续 `selected_symbols` 做了一个只读代理检查：

- 一旦 oracle 强票当天已经命中，后续平均仍能在同一 trader 的 `selected_symbols` 中保留：
  - `stable`：后续 `5` 日约保留 `3.91` 天，后续 `10` 日约保留 `6.04` 天
  - `trend`：后续 `5` 日约保留 `4.00` 天，后续 `10` 日约保留 `8.22` 天
  - `opportunistic`：后续 `5` 日约保留 `4.67` 天，后续 `10` 日约保留 `8.64` 天
  - `explorer`：后续 `5` 日约保留 `3.64` 天，后续 `10` 日约保留 `6.82` 天

这组结果说明：

1. **至少在“持续进入选股结果”这个代理层面，没有看到非常强的一日游问题**
2. 首轮更像是：
   - **前面就没抓到**
   - 而不是抓到以后马上完全放弃

但这里也要明确边界：

- 这只是“持续出现在选股结果里”的代理证据
- 不是正式持仓账本和真实卖点归因
- 还不能直接下结论说“holding 完全没问题”

### 20.7 四个 trader 的首轮偏差画像

#### stable

- 主问题：
  - 候选池覆盖不足
  - 即便进池，排序也经常打不上去
- 含义：
  - 当前 stable 还没有稳定识别“利润保留型强票”
  - 更像在找“看起来稳”，而不是“后面真能留利润”

#### trend

- 主问题：
  - 和 stable 类似，先漏送池，再漏排序
- 含义：
  - 当前 trend 容易抓不到“真趋势延续”
  - 或者把很多真趋势票排得不够靠前

#### opportunistic

- 主问题最集中：
  - 大量最强爆发票根本没进候选池
  - 即使命中，排名常常也不靠前
- 含义：
  - 这和前面 oracle 研究完全一致
  - 说明 `opportunistic` 的第一修题点，仍然是：
    - 量能爆发
    - 右侧确认
    - 真爆发质量识别

#### explorer

- 主问题：
  - 修复后能走出来的票，大量没先送进池
  - 进池后排序也仍有明显损失
- 含义：
  - 当前 explorer 仍容易把“高波动乱试”与“高质量修复”混在一起

### 20.8 这轮偏差分析后，修题优先级怎么调整

说明：

- 这一节已经并入本文当前统一优先级；
- 当前正式读法直接看 `0.1 / 0.3 / 0.6.1` 即可；
- 这里保留的是“当时为什么会把优先级收紧成现在这样”。

这轮之后，优先级更明确了：

1. **第一优先：candidate_generation / selector 上游**
   - 尤其：
     - `opportunistic`
     - `explorer`

2. **第二优先：selector 排序**
   - 尤其：
     - `stable`
     - `trend`

3. **第三优先：holding / reward / 卖点节奏**
   - 不是不重要
   - 而是从当前证据看，不是第一矛盾

### 20.9 这轮能支持哪些高置信结论，哪些还不能

#### 已由数据支持的高置信结论

1. 当前系统的主要损失先发生在上游选股，而不是统一卖点
2. 四个 trader 都存在大量 oracle 强票候选池漏失
3. `opportunistic / explorer` 的上游送池问题尤其严重
4. `stable / trend` 除了送池问题外，排序问题也明显

#### 仍属于待补证据的部分

1. 真实持仓里是否存在系统性“卖早”
2. 哪些 oracle 强票虽然持续进入 `selected_symbols`，但在正式资金链里没有被有效持有
3. RL / holding 具体是：
   - 卖早更多
   - 卖晚更多
   - 还是止损位置不对

### 20.10 下一步最值得继续做什么

说明：

- 这一节是偏差分析完成当时的阶段性“下一步”；
- 现在已并入 `0.4 / 0.6 / 0.6.1`；
- 保留这里只是为了说明优先级为什么会收紧成现在这样。

偏差对照做到这里，下一步顺序已经可以更精确：

1. **先补上游送池 / selector 偏差根因**
   - `opportunistic`：
     - 量能爆发
     - 右侧确认
     - 真爆发 vs 假爆发
   - `explorer`：
     - 修复成功
     - 回踩质量
     - 二次确认
   - `stable / trend`：
     - 利润保留型强票
     - 假突破过滤

2. **再做真实持仓链的卖点归因**
   - 需要进一步利用：
     - 持仓计划
     - held 研究证据
     - replay / shadow

3. **不要因为看到持有层还有问题，就跳过上游修题**
   - 从当前数据看，先修上游，才是更接近赚钱主矛盾的动作

## 21. 为什么没送进候选池：第二轮根因拆解

## 结论小结（北京时间 2026-05-18 10:11）

1. 第二轮拆解后，`opportunistic / explorer` 的漏送池问题已经比第一轮更清楚：
   - **不像单纯被某个市场状态、某个交易所、某个板块天然筛掉**
   - **更像上游偏好没有把“真正最赚钱的量能确认 / 修复质量”抬到足够高的优先级**
2. 这轮还发现了一个重要但要分开看待的风险：
   - 当前正式 `stock_selection_history` 与 manifest 的真实 `effective_feature_cols` 是对的；
   - 但 `registry / manifest` 元数据中的 `feature_scope_signature_by_trader` 文本留痕，和真实生效特征方向是反的。
3. 这意味着：
   - **行为层**不一定已经错；
   - 但**解释层 / 元数据层**已经有较高误导风险，后续修题、读板、人工判断都可能被带偏。

### 21.1 本轮想回答什么

第一轮已经知道：

- oracle 强票大量没进候选池

第二轮要继续回答：

1. 这些漏掉的票，是不是集中在：
   - 某个市场状态
   - 某个交易所
   - 某几个行业
2. 还是说：
   - 它们本身已经具备系统当前最该重视的强特征
   - 但上游偏好并没有给足权重

### 21.2 先看 `opportunistic`

按 `2025-01-02 ~ 2026-05-15` 做 focused 拆解后：

- `candidate_miss` 占比约 `86.55%`
- `ranking_miss` 占比约 `7.85%`
- `hit` 占比约 `5.61%`

说明：

- `opportunistic` 的主问题依然是**候选池漏失**

#### 不是单纯某个状态把它卡死

按正式 4 档看：

- `candidate_miss` 主要仍然发生在：
  - `normal`
  - `strong`
- `extreme_risk` 确实也漏
- 但不是说“只在极弱市才漏”

这说明：

- 问题不只是市场状态保守
- 而是即使在常规和偏强环境里，很多真爆发票也没被送进来

#### 不是单纯北交所小票被筛掉

按市场板块看：

- `candidate_miss` 里确实有北交所和科创板
- 但主板、创业板占比同样很高

人话：

- 并不是“只因为交易所限制，所以高弹性票漏掉”
- 主流交易所里的真爆发票也漏了很多

#### 漏失票本身就很强，不是“看起来一般”

`opportunistic` 的 `candidate_miss / ranking_miss / hit` 三类样本，特征均值如下：

| bucket | `volume_ratio_10d` | `relative_strength_20d` | `amount_ratio_10v10` | `volume_ratio_10v10` | `energy_confirm_uptrend` |
|---|---:|---:|---:|---:|---:|
| `candidate_miss` | `1.2472` | `0.1477` | `1.7550` | `1.5211` | `0.3407` |
| `ranking_miss` | `1.1664` | `0.2534` | `1.7470` | `1.4870` | `0.3893` |
| `hit` | `1.3045` | `0.3233` | `1.9181` | `1.5771` | `0.4254` |

解读：

1. 命中的票确实最强
2. 但大量 `candidate_miss` 票本身也已经不弱
   - 成交额放大
   - 成交量放大
   - 放量确认上涨
   都已经很明显
3. 这说明：
   - 上游不是完全没看到这类形态
   - 而是**还没有把“足够像真爆发”的票更稳定地抬进候选池**

结论：

- `opportunistic` 当前最缺的，不是再补一个抽象原则
- 而是把：
  - `amount_ratio_10v10`
  - `volume_ratio_10v10`
  - `energy_confirm_uptrend`
  - 爆发质量与假爆发过滤
  真正前置到候选池偏好里

### 21.3 再看 `explorer`

按同一区间拆解后：

- `candidate_miss` 占比约 `84.48%`
- `ranking_miss` 占比约 `10.71%`
- `hit` 占比约 `4.81%`

同样是：

- **主问题先在候选池**

#### 也不是只在极弱市漏掉

`explorer` 的 `candidate_miss` 同样主要发生在：

- `normal`
- `strong`

而不是只集中于 `extreme_risk`

这说明：

- 当前 explorer 不是单纯“弱市才不敢做修复”
- 而是平时也没有把高质量修复票稳定送上来

#### 漏失票也具备一定修复/量能质量

`explorer` 三类样本均值如下：

| bucket | `volume_ratio_10d` | `relative_strength_20d` | `amount_ratio_10v10` | `volume_ratio_10v10` | `energy_confirm_uptrend` |
|---|---:|---:|---:|---:|---:|
| `candidate_miss` | `1.0680` | `0.0750` | `1.4359` | `1.3125` | `0.2459` |
| `ranking_miss` | `1.0975` | `0.0644` | `1.4147` | `1.2968` | `0.2678` |
| `hit` | `1.1140` | `0.3407` | `1.9306` | `1.6008` | `0.4351` |

解读：

1. 命中的 explorer 票更像“修复后真走出来”
2. 但大量漏送池样本并不是纯噪音
   - 它们也有一定量能确认
   - 也不是完全没有相对强度
3. 这更支持前面的判断：
   - explorer 不是缺“敢不敢乱试”
   - 而是缺“怎么把高质量修复和普通高波动区分开”

#### 补充代理复核：`energy_stall_risk / quiet_pullback_quality`

为了不直接跳去实现，这里又补了一轮只读代理统计，目的不是重做一套新主研究，而是回答：

- explorer 第一版 challenger 到底先上哪些字段最划算

代理口径说明：

- 时间：`2025-01-02 ~ 2026-05-15`
- 可对照日：`88`
- 事件数：`880`
- daily oracle：按项目现有 `structural_repair_v1` 语义和 explorer 多周期权重，重算每日 top10
- bucket 口径：
  - `hit`：进入 explorer `selected_symbols`
  - `ranking_miss`：进了 explorer 当日 `candidate_universe`，但没进 `selected_symbols`
  - `candidate_miss`：连 explorer 当日 `candidate_universe` 都没进
- 市场状态边界：
  - 这一轮附带读取的是 `market_breadth_daily_history.health_state`
  - 只可作为补充上下文，不等同于前文正式 4 档

新增两项特征均值如下：

| bucket | `energy_stall_risk` | `quiet_pullback_quality` |
|---|---:|---:|
| `candidate_miss` | `0.0439` | `0.0248` |
| `ranking_miss` | `0.0180` | `0.0033` |
| `hit` | `0.0298` | `0.0126` |

配合前面的量能字段一起读，这轮补充代理统计更支持：

1. `energy_stall_risk` 适合做 explorer 前段的 **反向 guard**
   - 因为漏送池样本里，它并不低
   - 说明仅凭“有波动、有修复味道”不够，仍要拦住放量滞涨型假修复
2. `quiet_pullback_quality` 不适合直接当 explorer 的独立主加分项
   - 它在全样本代理统计里没有表现出“hit 显著更高”
   - 更像是需要放到“已有修复确认/量能确认”条件后再小权重使用

#### 再补一层机制结论：当前更像“接线与证据面问题”，不是 explorer 特有黑盒

这轮再顺着代码和最新 `candidate_history` 快照核对后，当前更高置信的机制结论是：

1. `explorer` 现在的主问题，首先仍是：
   - **还没有给它挂上第一版修复型 challenger**
   - 不是“它已经配了，只是完全 merge 不进去”
2. 当前正式 `current` 与 `challenger shadow` 是两条不同落盘链
   - `current` 看正式快照
   - `challenger` 看 `__shadow_<version>.json`
   - 所以只盯正式快照，无法判断 challenger 新字段是否生效
3. 当前外部最容易误读的地方，是候选分数解释层仍只暴露老字段
   - 即使新字段已进入 `_policy_score`
   - `candidate_scores_by_trader[*].factors` 也仍只会显示老 4 项
   - 因此：
     - **以后判断“字段有没有真生效”，必须以 `policy.used_fields` 为准**
     - 不能再以 `factors` 里“没看到”直接下结论
4. 这不是只会影响 `explorer`
   - 任何 trader 后续新增前段字段，都有同样的证据面误判风险
   - 但从当前代码结构看，`per_trader` merge 和通用字段消费链路已经是共享的
   - 所以后续更该防的是“证据面假没生效”，不是再担心每个 trader 都要单独补一套接线器

因此，`explorer` 的下一步最小动作应固定成一句话：

- **先在现有 registry 里补 `per_trader.explorer.policy_weights` 的 shadow challenger，并用 `policy.used_fields + shadow candidate_history` 做只读 compare；在这一步之前，不跳 reward，不跳 downstream 放权。**

#### 2026-05-18 单日 shadow replay 复核

为了避免继续停留在“只看配置”的阶段，这里补了一次最小闭环验证：

- 运行方式：
  - Docker / `app`
  - 单日 replay
  - `as_of_date=2026-05-18`
  - `trader_types=["explorer"]`
- 目标：
  - 只验证 explorer 第一版 shadow challenger 是否真的跑起来
  - 不做长跑，不做 formal promote

这次单日 replay 的高置信结果：

1. **新字段确实已经真实进入 explorer 前段打分**
   - 影子快照：
     - `runtime_data/candidate_history/2026-05-18_candidate_symbols_by_trader__shadow_cg_fix_fengge1_opportunistic_explorer_v1.json`
   - `policy.used_fields` 已明确出现：
     - `amount_ratio_10v10`
     - `volume_ratio_10v10`
     - `energy_confirm_uptrend`
     - `energy_stall_risk`
     - 同时保留：
       - `avg_amount_60d`
       - `return_20d`
       - `volatility_20d`
   - `degrade_reason=""`
   - 这说明当前 explorer 第一版 shadow challenger 已经不是“字段挂了但没进分”

2. **候选池不是轻微换位，而是接近重做了一套票池**
   - baseline explorer candidate 200 只
   - shadow explorer candidate 200 只
   - 交集仅 `42`
   - Jaccard 约 `0.1173`
   - baseline top10：
     - `300502.SZ, 300750.SZ, 688256.SH, 300308.SZ, 601899.SH, ...`
   - shadow top10：
     - `002030.SZ, 600130.SH, 002031.SZ, 000783.SZ, 002640.SZ, ...`
   - 当前应把它理解为：
     - **这版 challenger 已经足够强，会实质改变 explorer 前段送池**
     - 不是“看起来改了，其实没动”

3. **但这版换票画像当前还不够像“高质量修复增强”，更像“低流动性 + 强右侧收益抬升”**
   - 按 top20 新增票 vs 被替票做单日对照：
     - 新增票平均 `avg_amount_60d` 约 `42.71` 万
     - 被替票平均 `avg_amount_60d` 约 `699.35` 万
     - 新增票平均 `return_20d` 约 `0.3329`
     - 被替票平均 `return_20d` 约 `0.0075`
     - 新增票平均 `volatility_20d` 约 `0.0453`
     - 被替票平均 `volatility_20d` 约 `0.0381`
   - 当前更像：
     - 从“高流动性修复/强票混合池”
     - 切到“更小流动性、右侧更强、略高波动”的另一套池子
   - 这不自动等于坏事，但也**还不能直接证明它更符合 explorer 的高质量修复定位**

4. **下游 selector 的单日 shadow 结果也已经明显变化**
   - baseline selected top10：
     - `000063.SZ, 300033.SZ, 000725.SZ, 002230.SZ, 000938.SZ, ...`
   - shadow selected top10：
     - `600089.SH, 601727.SH, 000988.SZ, 688535.SH, 002600.SZ, ...`
   - 说明这轮 explorer 上游改动已经足以传导到正式 selector 的最终前排

当前阶段结论应收口为：

1. explorer 第一版 shadow challenger **接线成功**
2. 它已经具备“会实质改票池”的强度
3. 但当前单日画像还不能说明它已经准确收敛到“高质量修复增强”
4. 因此下一步不该直接 promote，也不该继续只盯接线
5. 最值得继续的是：
   - 做一个 **小样本多日 shadow compare**
   - 重点验证：
     - `candidate_miss / ranking_miss / hit`
     - 是否真的抬高“修复成功 + 二次确认”的票
     - 是否只是把 explorer 带向更激进的小票右侧追涨

#### 2026-04-30 ~ 2026-05-11 五日近端小样本 compare

在单日 replay 之后，又补了一轮更接近“是否值得继续”的小样本 compare。

这轮边界必须先写清：

- 这不是严格历史 stock pool 复刻
- 更准确地说，是：
  - **near-term local snapshot replay only**
  - 基于本地近端 snapshot、正式 scheduler 链和真实日线结果做的研究 compare
- 因为当前 stock pool 没有稳定落盘的“按日历史股票池快照”
- 所以这轮证据适合回答：
  - 这版 explorer challenger 在近端真实本地数据上，是否持续表现出一致方向
- 还不适合包装成：
  - 全历史严格口径的正式 promote 证据

样本日期：

- `2026-04-30`
- `2026-05-06`
- `2026-05-07`
- `2026-05-08`
- `2026-05-11`

产物：

- `runtime_data/tmp/explorer_shadow_multiday_compare_20260518.json`

这轮 5 日 compare 的摘要结果：

1. **候选池持续是“大幅换票”，不是偶发单日噪音**
   - `candidate_jaccard_mean ≈ 0.1345`
   - 说明 shadow explorer 前段与 baseline 在近端多日里都只保留很少交集
   - 当前可高置信理解为：
     - explorer 第一版 challenger 会持续重塑候选池

2. **换入票画像持续偏向“更低流动性 + 更高右侧收益”**
   - `shadow_avg_amount_lower_days = 5/5`
   - `shadow_return20d_higher_days = 3/5`
   - `shadow_vol_higher_days = 3/5`
   - 人话：
     - 它并不是只偶然换进一两只更强票
     - 而是在近端多日里，持续把 explorer 往“更小流动性、更右侧、更偏进攻”的池子推

3. **近端 5 日收益结果是正信号，不是空改善**
   - `shadow_5d_avg_return_better_days = 4/5`
   - `shadow_5d_hit_rate_better_days = 4/5`
   - 逐日看，前 4 个有效样本里：
     - `2026-04-30`：
       - baseline `5d avg_return ≈ 0.0629`
       - shadow `5d avg_return ≈ 0.1549`
       - baseline `hit_rate = 0.70`
       - shadow `hit_rate = 0.95`
     - `2026-05-06`：
       - baseline `≈ 0.0847`
       - shadow `≈ 0.1331`
       - baseline `0.80`
       - shadow `0.95`
     - `2026-05-07`：
       - baseline `≈ 0.0759`
       - shadow `≈ 0.1299`
       - baseline `0.70`
       - shadow `0.85`
     - `2026-05-08`：
       - baseline `≈ -0.0591`
       - shadow `≈ 0.0617`
       - baseline `0.10`
       - shadow `0.70`
   - `2026-05-11` 的 `5d` 窗口尚未成熟，因此这里不把它包装成反证或正证

4. **当前更像“值得继续，但必须防偏”**
   - 正面：
     - 这版 explorer challenger 已经不只是“理论上可能有用”
     - 它在近端 5 日小样本里，确实带来了更好的短期结果
   - 风险：
     - 这些改善目前伴随非常明显的“低流动性 + 右侧强化”画像
     - 因此它还不能自动等于“更高质量修复识别”
     - 也可能是在把 explorer 推向另一种更激进的小票追随风格

当前阶段结论再收紧成一句话：

- **explorer 第一版 shadow challenger 当前已经从“接线成功”升级为“近端 5 日小样本正信号成立”，但它的赚钱方式更像右侧进攻增强，不足以直接证明已修正到最理想的高质量修复定位。**

补充口径修正：

- 上面这组 `4/5` 的五日正信号，后来回查发现：
  - baseline 用的是正式历史里的旧 selector
  - shadow 用的是局部 replay 的新 selector
- 所以它可以保留为：
  - **“落地混合口径下的正信号”**
- 但不能继续直接包装成：
  - **“candidate_generation 第一版自身就已经高置信更优”**

#### 2026-05-18 补充：结构归因结果

在五日近端小样本 compare 之后，又补了一轮更有针对性的只读结构归因：

- 产物：
  - `runtime_data/tmp/explorer_shadow_structure_attribution_20260518.json`
- 口径：
  - 仍然是 **near-term local snapshot replay only**
  - 不是严格历史 stock pool 复刻
  - 但这轮不是只看 candidate top20，而是直接对：
    - `runtime_data/stock_selection_history/*`
    - `runtime_data/stock_selection_shadow_history/*`
    里的 explorer 实际入选票
    复用正式 `stock_selector_lgbm_ranker` 特征构建链，重建结构 / energy / 量能字段后做 baseline vs shadow 对比

这轮归因已经把前面的“待判断问题”收口成了更明确的结论：

1. **当前 shadow 并没有显示出更强的“结构修复识别”**
   - `structure_pullback_quality` 聚合均值：
     - baseline `≈ 0.5010`
     - shadow `≈ 0.3408`
     - delta `≈ -0.1602`
   - 前 4 个成熟样本日里，`shadow - baseline` 是：
     - `4/4` 全负
   - 这说明当前 shadow 选中票并不像“更高质量的回踩修复票”

2. **当前 shadow 也不属于“更强的右侧趋势延续”**
   - `return_20d` 聚合均值：
     - baseline `≈ 0.3423`
     - shadow `≈ 0.1222`
     - delta `≈ -0.2202`
   - `trend_persistence_10d` 聚合均值：
     - baseline `≈ 0.6082`
     - shadow `≈ 0.5302`
     - delta `≈ -0.0780`
   - 前 4 个成熟样本日里，这两个指标的 `shadow - baseline` 都是：
     - `4/4` 全负
   - 也就是说，它不是把 explorer 拉向“更干净的强趋势续航票”

3. **当前 shadow 更像“低流动性 + 高活跃度轮动”**
   - `avg_amount_60d` 聚合均值：
     - baseline `≈ 5933 万`
     - shadow `≈ 1670 万`
     - delta `≈ -4263 万`
   - 前 4 个成熟样本日：
     - `4/4` 都更低流动性
   - `amount_ratio_10v10` / `volume_ratio_10v10` 聚合均值：
     - 分别高出 `≈ 0.34 / 0.36`
   - 人话：
     - 这版 challenger 更像把 explorer 从“相对更主流、更强修复”的票
       推向“更小流动性、成交突然活跃起来”的另一类票

4. **当前 shadow 还伴随更高的 stall 风险，不适合包装成更高质量修复**
   - `energy_stall_risk` 聚合均值：
     - baseline `≈ 0.0140`
     - shadow `≈ 0.0717`
     - delta `≈ +0.0577`
   - 前 4 个成熟样本日：
     - `4/4` 都更高
   - `energy_confirm_uptrend` 聚合均值反而略低：
     - baseline `≈ 0.3702`
     - shadow `≈ 0.3297`
   - 这与“更高质量修复后二次确认”也并不一致

因此，这轮归因后，当前阶段最准确的口径应改成：

- **explorer 第一版 shadow challenger 已经证明：它会持续大幅换票，且在近端 5 日小样本里更赚钱；但这些改善更像“低流动性、高活跃度轮动”的收益，不像“更强的结构修复识别”，也不像“更强的右侧趋势延续”。**

这里同样要补一句边界：

- “近端 5 日小样本里更赚钱” 这句话，只能继续用于描述：
  - **混合 selector 版本的近端落地观察**
- 不能单独当成：
  - **第一版 candidate_generation 已经受控胜出**

这说明它现在的收益来源，更接近：

- 降低流动性门槛后换入另一类活跃票；
- 而不是精准抬高 `structural_repair_v1` 想要的那类“止跌质量 + 回踩质量 + 二次确认”。

因此，下一步最值得做的不是：

- 直接 promote
- 或继续只看单日 replay

而是：

1. **把 explorer challenger 从“更激进地换活跃小票”收回到“更像修复”的方向**
   - 不能再把当前小样本正收益直接解释成“高质量修复增强”
2. **下一轮前段调整应优先压回这些偏移**
   - 不再继续强化低流动性偏移
   - 不再把 `amount_ratio_10v10 / volume_ratio_10v10` 当成裸主驱动
   - 更应补足或恢复贴近修复语义的约束
3. **这条判断形成于 `explorer formal current` 仍未切到 `50` 之前，现只保留为历史阶段说明**
   - 当前正式状态以本文 `0.1 / 0.6.1 / 21.3` 和代码现状为准：
     - `explorer formal current = 50`
   - 因此后续真正还要评估的，不再是“能不能 promote 到 50”，而是：
     - `50/60` 的 shadow 稳定性
     - 上下文门控是否值得进入下一轮候选

#### 2026-05-18 补充：`explorer` 第二版只能先做“减偏版”，还做不了真正的“结构修复增强版”

为了避免继续凭感觉改第二版，这里又补了一轮更小的只读预估，先回答两个实施边界问题：

1. 当前 `candidate_generation` 前段 stock pool 里，到底有没有真正能直接表达“结构修复”的字段；
2. 如果没有，第二版最省心的正确动作是什么。

结论先写：

- 当前前段 stock pool **没有**：
  - `structure_pullback_quality`
  - `structure_distribution_risk_score`
  - `pullback_from_20d_high`
  - `trend_persistence_10d`
- 当前前段 stock pool **有**：
  - `amount_ratio_10v10`
  - `volume_ratio_10v10`
  - `energy_confirm_uptrend`
  - `energy_stall_risk`
  - `quiet_pullback_quality`
  - `avg_amount_60d / return_20d / volatility_20d`

这意味着：

- **第二版现在还不能假装直接做“结构修复增强”**
- 它当前最多只能做：
  - **从第一版的“低流动性、高活跃度轮动偏移”里收回来**
  - 也就是一个 **debias v2 preview**

只读预估产物：

- `runtime_data/tmp/explorer_shadow_v2_preview_20260518.json`

这轮不是历史 replay，只是用当前正式 stock pool 做的静态预估对比：

- baseline
- 第一版 `shadow_v1`
- 第二版 `shadow_v2_preview`

第二版预估配置的原则是：

1. **先收偏，不先追求更激进**
   - 不再继续放大 `amount_ratio_10v10 / volume_ratio_10v10`
2. **把低流动性偏移拉回**
   - 用更明确的 `min_avg_amount_60d`
3. **把极端过热和极端弱势都先挡掉一部分**
   - 用更轻的 `return_20d` 修复区偏好
   - 加 `max_volatility_20d`
4. **只保留当前前段真拿得到的“更像修复辅助”的字段**
   - `energy_stall_risk`
   - `quiet_pullback_quality`

当前第二版只读预估配置草案：

- `min_avg_amount_60d_wan: 300`
- `min_return_20d: -0.12`
- `max_volatility_20d: 0.055`
- `avg_amount_60d: 0.35`
- `return_20d: -0.08`
- `volatility_20d: 0.35`
- `amount_ratio_10v10: 0.05`
- `volume_ratio_10v10: 0.05`
- `energy_confirm_uptrend: 0.08`
- `energy_stall_risk: -0.45`
- `quiet_pullback_quality: 0.18`

这轮只读预估的关键结果是：

1. **它确实把第一版最明显的失真拉回来了**
   - `avg_amount_60d`
     - baseline top20 `≈ 1003 万`
     - shadow_v1 `≈ 42.7 万`
     - shadow_v2_preview `≈ 1037 万`
   - 说明第二版预估不再把 explorer 推向极端低流动性小票

2. **它也把第一版过强的“活跃轮动”强度压回了**
   - `amount_ratio_10v10`
     - baseline `≈ 1.16`
     - shadow_v1 `≈ 7.77`
     - shadow_v2_preview `≈ 1.26`
   - `volume_ratio_10v10`
     - baseline `≈ 1.12`
     - shadow_v1 `≈ 6.05`
     - shadow_v2_preview `≈ 1.17`
   - 说明第二版预估不会再像第一版那样，被“突然爆量”几乎单因子主导

3. **它保留了适度修复辅助，但不再走极端**
   - `energy_stall_risk`
     - baseline `≈ 0.133`
     - shadow_v1 `≈ 0.000`
     - shadow_v2_preview `≈ 0.026`
   - `quiet_pullback_quality`
     - shadow_v2_preview 至少没有像 v1 那样直接塌成 `0`

因此，当前第二版最准确的定位不是：

- `explorer structural_repair v2`

而应该明确叫成：

- **`explorer repair debias v2 preview`**

也就是：

- 先把第一版过度偏向“低流动性、高活跃轮动”的问题收回来；
- 等后续真的把 `structure_*` 字段供进前段 stock pool 之后，
  再谈“真正的结构修复增强版 challenger”。

结论：

- `explorer` 当前第一修题方向仍然应该是：
  - 止跌质量
  - 回踩质量
  - 修复后二次确认
  - 降低深跌飞刀和纯追热

#### 2026-05-18 补充：第二版 `debias v2 preview` 的受控 compare 与当前保留结论

在把第二版 challenger 实际挂到 shadow 后，又补了一轮更严格的五日受控 compare，目的不是再看“它像不像修复”，而是先回答一个更基础的问题：

- **第二版 `debias v2 preview` 在同一 selector 下，相对 explorer baseline 到底有没有增益。**

这轮新增产物：

- `runtime_data/tmp/explorer_shadow_debias_v2_controlled_compare_20260518.json`

这里把 compare 明确拆成了两种口径：

1. `official_history_vs_shadow_current`
   - baseline：正式 `stock_selection_history` 里的历史结果
   - shadow：当前 `stock_selection_shadow_history` 里的 `v2 preview`
   - 风险：
     - baseline 还是旧 selector
     - shadow 已经是 `2026-05-15` 新 selector
   - 所以这组口径只能回答：
     - 当前落地 shadow 和正式历史相比，表面结果怎样
   - 不能直接回答：
     - candidate_generation 第二版本身是否更优

2. `same_selector_base_replay_vs_shadow_current`
   - baseline：
     - 同样使用 `2026-05-15` selector
     - 但候选池仍是 explorer baseline 的 partial replay
   - shadow：
     - 同样使用 `2026-05-15` selector
     - 候选池切到当前 `debias v2 preview`
   - 这组口径更适合回答：
     - **candidate_generation 第二版本身相对 base 是否更优**

这轮受控 compare 的关键结果是：

1. **如果直接拿正式历史比当前 shadow，第二版表面上并不占优**
   - `shadow_5d_avg_return_better_days = 2/5`
   - `shadow_5d_hit_rate_better_days = 2/5`
   - `base_5d_avg_return_mean ≈ 0.0310`
   - `shadow_5d_avg_return_mean ≈ 0.0153`
   - 但这组结果混入了 selector 版本差异，不能直接归因 candidate_generation

2. **如果把 selector 固定到同一版，第二版相对 base replay 是正信号**
   - `shadow_5d_avg_return_better_days = 5/5`
   - `shadow_5d_hit_rate_better_days = 4/5`
   - `base_5d_avg_return_mean ≈ -0.0062`
   - `shadow_5d_avg_return_mean ≈ 0.0153`
   - `base_5d_hit_rate_mean ≈ 0.37`
   - `shadow_5d_hit_rate_mean ≈ 0.47`
   - 人话：
     - 把 selector 版本差异拿掉后，当前 `debias v2 preview` 对 explorer 候选池是有增益的

3. **第二版当前最合理的状态是：保留 shadow，不 formal promote**
   - 能保留的正面：
     - 它已经把第一版最明显的“低流动性 + 爆量轮动偏移”拉回
     - 且在受控 compare 下，相对 base replay 仍有近端正收益信号
   - 仍不能越过的边界：
     - 当前前段 stock pool 还是没有 `structure_*` 真字段
     - 所以它仍然只是：
       - **`explorer repair debias v2 preview`**
     - 还不是：
       - **真正的结构修复增强版**

当前执行结论收口为：

- **`candidate_generation_registry__global.json` 里的 explorer challenger 暂时保留 `cg_fix_fengge1_opportunistic_explorer_debias_v2_preview` 继续做 shadow 观察，不回退到第一版，也不 direct formal promote。**

#### 2026-05-18 补充：前段字段供给已补齐，`explorer` 已进入第三版 `structural_repair v3 preview`

在完成上面的 `v2 debias` 受控 compare 之后，又继续往前收了一步：不是先拍脑袋改权重，而是先把真正缺失的前段字段供给补齐，再基于这些新字段做第三版 preview。

这一步已经实际落地到正式 `stock_pool` 前段：

- 新增进入前段的 4 个字段：
  - `trend_persistence_10d`
  - `pullback_from_20d_high`
  - `structure_pullback_quality`
  - `structure_distribution_risk_score`
- 实现位置：
  - `trad_data/stock_pool_manager.py`
- 当前 Docker/app 实测覆盖率：
  - `trend_persistence_10d ≈ 0.9988`
  - `pullback_from_20d_high ≈ 0.9974`
  - `structure_pullback_quality ≈ 0.9936`
  - `structure_distribution_risk_score ≈ 0.9936`

人话：

- 现在 `candidate_generation` 前段已经不再只是“看得到 energy，看不到结构”；
- 至少 explorer 想要的第一批结构修复事实，已经能真实进前段送池了。

在补齐前段字段之后，先做了一轮静态画像对照：

- baseline `v1`
- `debias v2 preview`
- `structural_repair v3 probe`

静态只读结果显示：

1. **`v3 probe` 的结构画像比 `v2` 更接近“高质量修复”**
   - `structure_pullback_quality`
     - baseline `≈ 0.3937`
     - `v2 ≈ 0.4827`
     - `v3 ≈ 0.5586`
   - `structure_distribution_risk_score`
     - baseline `≈ 0.3252`
     - `v2 ≈ 0.3117`
     - `v3 ≈ 0.2466`
   - 说明：
     - `v3` 不只是继续去碰活跃票
     - 它确实把 explorer 前段往“回踩质量更高、派发风险更低”的方向推了一步

2. **`v3 probe` 没有重新掉回第一版那种极端低流动性偏移**
   - `avg_amount_60d`
     - baseline `≈ 1003 万`
     - `v2 ≈ 1037 万`
     - `v3 ≈ 1002 万`
   - `amount_ratio_10v10 / volume_ratio_10v10`
     - `v3` 也没有再回到第一版那种极端爆量主导

基于这轮静态结果，当前 explorer challenger 已继续推进到：

- **`cg_fix_fengge1_opportunistic_explorer_structural_repair_v3_preview`**

并实际跑完了和前面同样的 5 个样本日 partial replay：

- `2026-04-30`
- `2026-05-06`
- `2026-05-07`
- `2026-05-08`
- `2026-05-11`

新增产物：

- `runtime_data/tmp/explorer_shadow_structural_repair_v3_controlled_compare_20260518.json`

这轮最关键的还是看 `same_selector_base_replay_vs_shadow_current`：

1. **`v3 preview` 在同一 selector 下，继续保持对 base replay 的正信号**
   - `shadow_5d_avg_return_better_days = 5/5`
   - `shadow_5d_hit_rate_better_days = 4/5`
   - `base_5d_avg_return_mean ≈ -0.0062`
   - `shadow_5d_avg_return_mean ≈ 0.0159`
   - `base_5d_hit_rate_mean ≈ 0.37`
   - `shadow_5d_hit_rate_mean ≈ 0.48`

2. **`v3` 相对 `v2` 不是数量级飞跃，但方向继续更优**
   - `v2` 同口径：
     - `shadow_5d_avg_return_mean ≈ 0.0153`
     - `shadow_5d_hit_rate_mean ≈ 0.47`
   - `v3` 同口径：
     - `shadow_5d_avg_return_mean ≈ 0.0159`
     - `shadow_5d_hit_rate_mean ≈ 0.48`
   - 这说明：
     - 新补进来的结构字段没有把收益打坏
     - 且在“更像修复”的同时，近端收益并未退步

基于这 `5` 个样本日，当时的临时判断是：

- **不要回退到 `v2 debias`；当前应保留 `v3 structural_repair preview` 继续做 shadow。**
- **它已经比 `v2` 更接近“既赚钱、又更像修复”的方向。**
- **但证据仍然是近端 5 日、local snapshot replay only，所以还不能 formal promote。**

#### 2026-05-18 夜补：`v3 preview` 的 20 周受控 compare

为避免把前面的 `5` 个样本日误读成偶然近端信号，又继续沿同一口径补了 `20` 个分散样本周：

- `2025-12-08`
- `2025-12-22`
- `2026-01-05`
- `2026-01-12`
- `2026-01-19`
- `2026-01-26`
- `2026-02-02`
- `2026-02-09`
- `2026-02-24`
- `2026-03-02`
- `2026-03-09`
- `2026-03-16`
- `2026-03-23`
- `2026-03-30`
- `2026-04-07`
- `2026-04-13`
- `2026-04-20`
- `2026-04-27`
- `2026-05-06`
- `2026-05-11`

新增产物：

- `runtime_data/tmp/explorer_shadow_structural_repair_v3_controlled_compare_20w_20260518.json`

这轮仍然优先看 `same_selector_base_replay_vs_shadow_current`，因为它把 selector 固定在同一版，更适合回答：

- **`candidate_generation v3` 相对 explorer baseline 是否真的更赚钱。**

20 周主口径结果是：

1. **`v3 preview` 在 20 周 same-selector 口径下，整体均值仍优于 base replay**
   - `shadow_5d_avg_return_better_days = 8/20`
   - `shadow_5d_hit_rate_better_days = 6/20`
   - `base_5d_avg_return_mean ≈ -0.0032`
   - `shadow_5d_avg_return_mean ≈ 0.0098`
   - `base_5d_hit_rate_mean ≈ 0.466`
   - `shadow_5d_hit_rate_mean ≈ 0.615`
   - 人话：
     - 它不是“多数周都赢”
     - 但把 20 周放在一起看，当前 `v3` 的确把 explorer baseline 从小幅负均值拉成了正均值，命中率均值也更高

2. **这条正信号主要来自“关键窗口显著减亏/避开大亏”，而不是稳定的逐周碾压**
   - 典型减亏窗口：
     - `2026-03-16`：base `≈ -0.1902`，shadow `≈ -0.0940`
     - `2026-03-30`：base `≈ -0.0875`，shadow `≈ +0.0590`
     - `2026-04-20`：base `≈ -0.1849`，shadow `≈ 0.0000`
     - `2026-05-11`：base `≈ -0.0500`，shadow `≈ 0.0000`
   - 仍然存在明显回吐窗口：
     - `2026-01-19`：base `≈ +0.0828`，shadow `≈ +0.0038`
     - `2026-03-23`：base `≈ +0.1396`，shadow `≈ +0.0588`
     - `2026-04-07`：base `≈ +0.0963`，shadow `≈ 0.0000`
   - 这说明：
     - 当前 `v3` 更像是在一部分高风险窗口里，成功把 explorer baseline 的错误进攻降下来了
     - 但对另一部分顺风窗口，仍然存在“赚钱不够猛、进攻被压缩”的问题

3. **如果直接看 `official_history_vs_shadow_current`，20 周结果仍不能支持 formal promote**
   - `shadow_5d_avg_return_better_days = 4/20`
   - `shadow_5d_hit_rate_better_days = 4/20`
   - `base_5d_avg_return_mean ≈ 0.0502`
   - `shadow_5d_avg_return_mean ≈ 0.0098`
   - `base_5d_hit_rate_mean ≈ 0.579`
   - `shadow_5d_hit_rate_mean ≈ 0.615`
   - 但这组结果继续混入旧 selector vs 新 selector 的版本差异，所以：
   - 它只能说明“当前 shadow 还没有在真实历史落地口径上形成压倒性优势”
   - 不能直接推出“`candidate_generation v3` 本身无效”

4. **后续汇报不能只报 `8/20`，还要报“改善多少 / 压多少”**
   - 当前 `20` 周主证据里，能拿到完整 `future_5d avg_return + hit_rate` 的有效窗口是 `15` 个
   - 其中：
     - `positive_window_count = 8`
     - `negative_window_count = 7`
   - 改善窗口平均改善：
     - `positive_avg_delta_mean ≈ +4.41pp`
     - `positive_hit_delta_mean ≈ +25.83pp`
   - 压利润窗口平均压缩：
     - `negative_avg_delta_mean ≈ -4.25pp`
     - `negative_hit_delta_mean ≈ -8.74pp`
   - 人话：
     - 这 `20` 周主证据不是“多数窗口小赢一点”
     - 更像：
       - **赢的时候，往往能赢得比较明显**
       - **输的时候，也确实会压掉一部分利润**
     - 所以后续必须固定同时汇报：
       - 改善窗口平均改善多少
       - 压利润窗口平均压多少
     - 只报 `8/20` 或 `6/20`，信息量是不够的

因此，`explorer v3` 的阶段判断要从前面的“近端 5 日正信号”修订成更严格的版本：

- **保留 `cg_fix_fengge1_opportunistic_explorer_structural_repair_v3_preview` 继续做 shadow，不回退到 `v2`。**
- **但不能把它写成“20 周已稳定胜出”；更准确的说法是：**
  - **它已经是一个更高置信的 shadow 候选，因为 20 周 same-selector 口径下整体更赚钱、整体 hit 更高；**
  - **同时它的收益来源主要是“关键窗口减亏”，稳定性仍不够，暂不满足 formal promote。**
- **后续若继续推进 `explorer` 上游，不应回到“字段有没有进来”的讨论，而应直接拆：**
  - 哪些市场窗口里 `v3` 的减亏最值钱；
  - 哪些顺风窗口里 `v3` 压掉了 explorer 本该吃到的利润；
  - 是否存在一组更小的前段权重修正，能保留减亏优势，同时少丢顺风收益。

#### 2026-05-19 凌晨补：按正式四档 / 市场事实切片，`v3` 当前更像“减亏型生产候选”

为了避免把上面的 `20` 周结果继续停留在“总体均值转正”的粗口径，又补了一轮只读切片，新增产物：

- `runtime_data/tmp/explorer_shadow_structural_repair_v3_regime_slice_20w_20260519.json`
- `runtime_data/tmp/explorer_shadow_structural_repair_v3_raw_regime_slice_20w_20260519.json`

这轮切片有两个边界先说清楚：

1. `20` 周里只有 `15` 周能拿到完整 `future_5d avg_return + hit_rate`
   - 剩余 `5` 周不是策略自动失效
   - 而是样本日期已靠近当前本地行情尾部，或候选未来行情覆盖不足，导致 `eval_count=0` 或 `avg_return=null`
   - 所以后面的分层统计，必须只看这 `15` 周有效样本

2. 项目正式四档当前更像“正式风控读法”，不是为 selector 归因专门设计
   - 正式来源：
     - `market_index_risk_facts -> multi_index_read / position_cap_4_state_read`
   - 这意味着：
     - 它非常适合做正式上下文
     - 但对这轮 explorer 上游归因来说，分辨率偏粗

按正式四档 `strong / normal / short_risk / extreme_risk` 切，`20` 周样本出现的是：

- `normal = 18`
- `strong = 2`
- `short_risk = 0`
- `extreme_risk = 0`

在 `15` 周有效样本里：

1. **正式 `normal` 下，`v3` 仍是正贡献**
   - `valid_count = 14`
   - `avg_delta_mean ≈ +0.0060`
   - `hit_delta_mean ≈ +0.0986`
   - `shadow_avg_better_days = 8/14`
   - `shadow_hit_better_days = 5/14`

2. **正式 `strong` 下，当前只有 `1` 个有效样本，证据太少**
   - `avg_delta_mean ≈ -0.0280`
   - `hit_delta_mean ≈ +0.0750`
   - 只能先作为提示：
     - 在强势顺风盘里，`v3` 可能存在“少亏少炸，但进攻不足”的风险
   - 还不能把这 `1` 周直接放大成正式结论

这一步说明：

- 正式四档对这轮归因是有帮助的
- 但它没有把“减亏窗口”和“丢顺风窗口”真正拆开

所以又继续补了一层**同数据、同日期、但只读的 `raw_multi_index_read` 市场事实切片**。这层不是新的正式状态机，只是把正式四档背后的原始市场强弱读法摊开看：

- `raw normal = 17`
- `raw strong = 2`
- `raw short_risk = 1`

在有效样本里，关键发现是：

1. **最大的减亏收益，确实出现在 `raw short_risk`**
   - 典型日：
     - `2026-03-30`
   - 市场事实：
     - `raw_bucket = short_risk`
     - `ret3 ≈ -0.62%`
     - `ret10 ≈ -3.21%`
   - 结果：
     - base `≈ -8.75%`
     - shadow `≈ +5.90%`
     - `avg_delta ≈ +14.65pp`
   - 人话：
     - 当前 `v3` 最扎实的价值，首先不是顺风多赚
     - 而是在短线偏弱窗口里，把 explorer baseline 的错误进攻明显拉住了

2. **`raw strong` 当前更像“收益压缩提醒”，不是 `v3` 的优势区**
   - 当前唯一有效样本：
     - `2026-01-12`
   - 市场事实：
     - `raw_bucket = strong`
     - `ret20 ≈ +5.37%`
     - `ret60 ≈ +5.94%`
     - `ret20_strong_count = 3`
     - `ret60_strong_count = 2`
     - `ma60_positive_count = 3`
   - 结果：
     - base `≈ +6.25%`
     - shadow `≈ +3.45%`
   - 人话：
     - 当市场已经进入比较明确的强势顺风结构时，当前 `v3` 可能偏保守，容易少吃利润

3. **`raw normal` 不是单边结论，而是“混合盘里有减亏，也有丢顺风”**
   - `valid_count = 13`
   - `avg_delta_mean ≈ -0.0048`
   - `hit_delta_mean ≈ +0.0292`
   - 说明：
     - 在普通盘里，`v3` 不是稳定全面占优
     - 但也不是简单无效
     - 它更像把一部分大亏窗口拉回，同时会压掉一部分原本能吃到的顺风利润

4. **因此，这次 `v3` 的真实业务定位已经可以写得更准确：**
   - **它不是“全面更强的 explorer 新版本”**
   - **它更像“减亏型、回撤修复型、具备转生产潜力的上游改进”**
   - 如果后续转正式：
     - 正确的宣传口径应该是：
       - **先争取少犯大错、少吃大亏**
     - 而不是：
       - **它已经证明能在所有顺风盘里赚得更多**

基于这轮切片，当前执行结论先保留一半：

- **不要回退 `v3 structural_repair preview`，因为它确实证明了结构修复方向值得继续研究。**
- **但它还不能被写成“已经进入生产候选观察位、只差最后一段 promote 证据”。**
- 当前更准确的口径应是：
  - **继续保留 shadow / 研究价值**
  - **继续沿 rootcause 与前段权重微调收敛**
  - **暂不按近期可 promote 候选对待**

#### 2026-05-19 凌晨二补：把窗口扩到 `2024-2025` 后，`v3` 没有跨年直接塌掉，但远端证据仍是 stress probe

用户提出的担心是对的：

- 只看 `2026` 近端窗口，仍可能被质疑“是不是慢牛后段或近端局部结构才成立”；
- 所以又继续把窗口往前扩，补了一轮跨年的 stress probe。

先把边界写清楚：

1. 这轮 **不是** 严格历史 stock_pool 重建
   - 当前项目没有一套可直接复用的 `2024-2025` 按日 stock_pool 历史快照
   - 所以这轮只能按：
     - **current rules stress probe**
   - 更准确地说，是：
     - 用当前 `base v1` 与当前 `v3 preview`
     - 投到 `2024-2025` 的历史窗口里
     - 看这套前段偏好是否会跨年直接失真或塌掉

2. 因此，这轮证据定位必须低于 `2026` 近端 same-selector compare
   - `2026` 近端：
     - 仍然是当前更高置信主证据
   - `2024-2025` crossyear：
     - 只能作为：
       - **跨年压力测试 / stress probe**
     - 不能包装成：
       - 正式 promote 证据

这轮先从 `2024-2025` 里按市场事实挑了 `12` 个分散窗口，覆盖：

- `short_risk`
- `weak_normal`
- `strong_normal`
- `strong`

新增产物：

- `runtime_data/tmp/explorer_v3_expand_date_pool_202405_202512_20260519.json`
- `runtime_data/tmp/explorer_shadow_structural_repair_v3_crossyear_stress_probe_12d_20260519.json`
- `runtime_data/tmp/explorer_shadow_structural_repair_v3_20w_gain_vs_compression_20260519.json`

这 `12` 个窗口的总体结果是：

1. **crossyear stress probe 下，`v3` 没有跨年直接塌掉**
   - `shadow_5d_avg_return_better_days = 7/12`
   - `shadow_5d_hit_rate_better_days = 7/12`
   - `base_5d_avg_return_mean ≈ 0.0204`
   - `shadow_5d_avg_return_mean ≈ 0.0196`
   - `base_5d_hit_rate_mean ≈ 0.5376`
   - `shadow_5d_hit_rate_mean ≈ 0.5480`
   - 人话：
     - 把窗口扩到 `2024-2025`
     - 当前 `v3` 不是那种“一跨年就彻底失真”的候选
     - 但它也没有表现成“远端全面稳定占优”

2. **远端窗口里，`v3` 更像“hit 略强、收益均值接近持平”的候选**
   - 平均收益：
     - shadow 比 base 仅低约 `0.08pp`
   - 平均 hit：
     - shadow 比 base 高约 `1.04pp`
   - 说明：
     - 如果只拿这 `12` 个远端窗口看
     - 结论更像：
       - **没有塌**
       - 但也没有给出足够强的“跨年全面胜出”证据

3. **`strong` 桶在这轮远端 probe 里反而不差，和 `2026` 近端观察并不完全一致**
   - `raw strong`：
     - `count = 3`
     - `shadow_avg_better_days = 3/3`
     - `base_5d_avg_return_mean ≈ -0.0015`
     - `shadow_5d_avg_return_mean ≈ +0.0283`
   - 这说明：
     - 前面 `2026` 近端看到的“顺风压利润”现象
     - 当前更像：
       - **近端局部风险**
     - 还不能被放大成：
       - “所有强势顺风盘里都一定压利润”

4. **`short_risk` 桶在远端这轮 probe 里并没有稳定复制出强减亏**
   - `raw short_risk`：
     - `count = 3`
     - `shadow_avg_better_days = 1/3`
     - `base_5d_avg_return_mean ≈ +0.0035`
     - `shadow_5d_avg_return_mean ≈ -0.0010`
   - 说明：
     - `2026-03-30` 那类非常漂亮的减亏窗口
     - 在远端 stress probe 里并没有稳定复现成“弱盘必胜”
   - 当前更稳妥的说法是：
     - **`v3` 有减亏能力，但减亏强度与复现度仍依赖具体窗口，不是所有弱盘都无脑占优**

5. **`normal` 桶依旧最混合**
   - `raw normal`：
     - `count = 6`
     - `shadow_avg_better_days = 3/6`
     - `shadow_hit_better_days = 4/6`
     - `base_5d_avg_return_mean ≈ 0.0397`
     - `shadow_5d_avg_return_mean ≈ 0.0255`
   - 说明：
     - 普通盘里，它依旧不是“全面增强版”
     - 更像：
       - 一部分窗口改善节奏/容错
       - 一部分窗口压掉原本能吃到的利润

因此，这轮跨年扩窗之后，`explorer v3` 的结论应再收紧一层：

- **好消息：**
  - `v3` 不是那种只在 `2026` 近端偶然成立、拉回 `2024-2025` 就直接报废的候选；
  - 这使它更配得上“不可丢失的生产候选改进”。

- **坏消息：**
  - 远端窗口并没有把它抬升成“已经足够稳定可以直接 formal promote”的级别；
  - 尤其弱盘减亏这件事，当前还不能写成“跨年稳定规律”。

- **最准确的阶段判断应是：**
  - `2026` 近端 same-selector compare：
    - 仍然是主证据
  - `2024-2025` crossyear stress probe：
    - 只作为“不塌 + 不应丢掉”的补充证据
  - 当前仍建议：
    - **保留 `v3` 继续 shadow / 生产候选观察**
    - **但 promote 前，还需要更高置信、同口径、跨窗口的最后一段补证据**

#### 2026-05-19 三补：后续汇报必须同时给出“改善窗口改善多少 / 压利润窗口压多少”

为了避免后续只汇报“赢了几天”这种低信息量摘要，又补了一轮 `2026` 额外窗口的 current-rules probe，并把“改善幅度 / 压缩幅度”拆出来。

这轮边界仍然是：

- **current rules probe**
- **不是严格历史 stock_pool 重建**
- 但它仍然能回答一个很实用的问题：
  - 如果继续沿 `v3` 走下去
  - 它更像是在“用多大的利润压缩，去换多大的错误减亏”

新增产物：

- `runtime_data/tmp/explorer_shadow_structural_repair_v3_2026_extra_probe_12d_20260519.json`

样本覆盖：

- `short_risk`：`2026-03-05 / 03-24 / 03-25`
- `weak_normal`：`2026-02-03 / 02-04 / 03-03 / 03-04`
- `strong_normal`：`2026-01-20 / 01-22 / 02-26`
- `strong`：`2026-01-08 / 01-13`

这 `12` 个 `2026` 额外窗口的结果是：

1. **总体不是压倒性占优，但也不是“亏损换减亏”**
   - `shadow_5d_avg_return_better_days = 5/12`
   - `shadow_5d_hit_rate_better_days = 4/12`
   - `base_5d_avg_return_mean ≈ 0.0291`
   - `shadow_5d_avg_return_mean ≈ 0.0256`
   - `base_5d_hit_rate_mean ≈ 0.5779`
   - `shadow_5d_hit_rate_mean ≈ 0.5708`
   - 人话：
     - 这组窗口里，`v3` 没有全面赢
     - 但也不是那种“为了减亏，把收益整体砍废”的候选

2. **后续汇报必须同时给出“改善窗口平均改善多少 / 压利润窗口平均压多少”**
   - 正改善窗口：
     - `positive_window_count = 5`
     - `positive_avg_delta_mean ≈ +1.16pp`
     - `positive_hit_delta_mean ≈ +8.32pp`
   - 负改善窗口：
     - `negative_window_count = 7`
     - `negative_avg_delta_mean ≈ -1.42pp`
     - `negative_hit_delta_mean ≈ -7.14pp`
   - 这说明：
     - 当前 `v3` 在这组额外窗口里
     - “赢的时候赢得不小”
     - “输的时候压利润也不算很轻”
   - 所以后续不能只说：
     - `5/12` 或 `7/12`
   - 必须同时说：
     - **正窗口平均多赚多少**
     - **负窗口平均少赚多少**

3. **`short_risk` 当前最值得盯的是：有改善，但波动大**
   - `count = 3`
   - `shadow_avg_better_days = 2/3`
   - `base_5d_avg_return_mean ≈ 0.0227`
   - `shadow_5d_avg_return_mean ≈ 0.0180`
   - `positive_avg_delta_mean ≈ +1.07pp`
   - `negative_avg_delta_mean ≈ -3.55pp`
   - 说明：
     - 它不是“弱盘无脑必胜”
     - 但也确实存在能改善弱盘窗口的能力
     - 只是当前离“稳定弱盘减亏器”还有距离

4. **`normal` 当前更像“小幅混合改善”**
   - `count = 7`
   - `shadow_avg_better_days = 3/7`
   - `base_5d_avg_return_mean ≈ 0.0254`
   - `shadow_5d_avg_return_mean ≈ 0.0245`
   - `positive_avg_delta_mean ≈ +1.21pp`
   - `negative_avg_delta_mean ≈ -1.07pp`
   - 说明：
     - 普通盘里，它不是稳定增强
     - 但收益压缩和改善幅度大体是一个量级
     - 这类窗口更像后续可微调的重点区

5. **`strong` 当前不支持“顺风盘一定被严重压利润”的绝对说法**
   - `count = 2`
   - `shadow_avg_better_days = 0/2`
   - `base_5d_avg_return_mean ≈ 0.0516`
   - `shadow_5d_avg_return_mean ≈ 0.0410`
   - `negative_avg_delta_mean ≈ -1.07pp`
   - 说明：
     - 它确实压了利润
     - 但当前这组窗口里，压缩量级并不算特别夸张
     - 所以后续更准确的说法应该是：
       - **顺风盘存在利润压缩风险**
       - 而不是：
       - **顺风盘一定被大幅压坏**

因此，后续关于 `explorer v3` 的汇报格式必须固定成两层：

1. **覆盖层**
   - 赢了多少窗口
   - 输了多少窗口
   - 分 `raw_bucket` 的窗口分布

2. **幅度层**
   - 改善窗口平均改善多少
   - 压利润窗口平均压多少
   - 这样才能判断：
     - 当前是“小压利润换大减亏”
     - 还是“压利润太多，不值得”

#### 2026-05-19 四补：继续扩 `2026` 新窗口后，当前更像“方向对，但版本还不够稳”

为了避免上一轮 `2026 extra probe` 只覆盖了 `12` 个窗口、且仍可能偏向某一段局部结构，又继续补了一轮不与前序窗口重叠的 `2026 balanced probe`。

这轮边界仍然是：

- **current rules probe**
- **不是严格历史 stock_pool 重建**
- **目标是继续回答：当前版本到底是“小压利润换减亏”，还是已经“压利润太多，不值得近期转正式”**

新增产物：

- `runtime_data/tmp/explorer_shadow_structural_repair_v3_2026_balanced_probe_12d_20260519.json`

先把这轮样本边界写清楚：

1. 这轮并没有真的拿到满 `12` 个有效新窗口
   - 排除已用日期后，`2026-01-01 ~ 2026-05-11` 剩余可用池里：
     - `raw short_risk` 只剩 `1` 个
     - `raw strong` 只剩 `3` 个
     - `raw normal` 虽然还多，但为了保持分散与不重叠，最终只形成 `7` 个有效窗口
   - 有一个 `2026-05-07` 因 forward `5d` 不足被自动剔除

2. 因此这轮更准确的名字应理解为：
   - **`2026 balanced probe`**
   - 而不是“新增 `12` 个完整有效窗口”

这轮新增 `7` 个有效窗口的结果是：

1. **新增窗口整体明显偏负，不再支持“当前版本接近可 promote”**
   - `shadow_5d_avg_return_better_days = 0/7`
   - `shadow_5d_hit_rate_better_days = 1/7`
   - `base_5d_avg_return_mean ≈ 0.0417`
   - `shadow_5d_avg_return_mean ≈ 0.0242`
   - `base_5d_hit_rate_mean ≈ 0.5909`
   - `shadow_5d_hit_rate_mean ≈ 0.5321`
   - 人话：
     - 这轮不是“小幅正负混合”
     - 而是新增窗口整体都更偏向 base 更赚钱

2. **幅度层也偏负，不是“小压利润换大减亏”**
   - `positive_window_count = 0`
   - `negative_window_count = 7`
   - `negative_avg_delta_mean ≈ -1.75pp`
   - `negative_hit_delta_mean ≈ -5.88pp`
   - 说明：
     - 这轮窗口里，`v3` 不是靠少亏换回明显 hit 提升
     - 更像是直接把利润和 hit 一起压掉了一截

3. **`normal` 桶是这轮最需要警惕的区域**
   - `count = 3`
   - `base_5d_avg_return_mean ≈ 0.0581`
   - `shadow_5d_avg_return_mean ≈ 0.0283`
   - `negative_avg_delta_mean ≈ -2.99pp`
   - `negative_hit_delta_mean ≈ -8.33pp`
   - 特别是：
     - `2026-04-08`
     - `avg_delta ≈ -5.93pp`
     - `hit_delta = -25pp`
   - 这说明：
     - 当前 `v3` 在部分普通盘窗口里，不只是“压一点顺风利润”
     - 而是可能把原本已经能赚的窗口压得比较明显

4. **`strong` 桶这轮也没有重新证明自己**
   - `count = 3`
   - `shadow_avg_better_days = 0/3`
   - `base_5d_avg_return_mean ≈ 0.0257`
   - `shadow_5d_avg_return_mean ≈ 0.0160`
   - `negative_avg_delta_mean ≈ -0.97pp`
   - 说明：
     - 虽然压缩量级不算灾难性
     - 但它也没有像远端 `crossyear` 那样再次给出“strong 其实不差”的补强信号

5. **这轮唯一稍微没那么差的是 `short_risk`，但也只是“小幅少亏”，不是减亏器**
   - `count = 1`
   - `base_5d_avg_return_mean ≈ 0.0404`
   - `shadow_5d_avg_return_mean ≈ 0.0367`
   - `negative_avg_delta_mean ≈ -0.37pp`
   - `negative_hit_delta_mean ≈ -1.14pp`
   - 说明：
     - 它确实没有在这类窗口里大幅塌掉
     - 但也没有重新给出“弱盘里值得用压利润换减亏”的强证据

把这轮与上一轮 `2026 extra probe` 合并后，当前 `2026` 近端口径应更新为：

1. **两轮 `2026` 合并后，`v3` 已明显偏负**
   - `count = 19`
   - `shadow_5d_avg_return_better_days = 5/19`
   - `shadow_5d_hit_rate_better_days = 5/19`
   - `base_5d_avg_return_mean ≈ 0.0338`
   - `shadow_5d_avg_return_mean ≈ 0.0251`
   - `base_5d_hit_rate_mean ≈ 0.5827`
   - `shadow_5d_hit_rate_mean ≈ 0.5566`

2. **改善窗口与压利润窗口的量级对比，已经不支持“总体值得近期 promote”**
   - 正改善窗口：
     - `positive_window_count = 5`
     - `positive_avg_delta_mean ≈ +1.16pp`
   - 负改善窗口：
     - `negative_window_count = 14`
     - `negative_avg_delta_mean ≈ -1.59pp`
   - 人话：
     - 不只是负窗口更多
     - 而且负窗口平均压掉的利润，还比正窗口平均多赚的利润更大

3. **因此当前最准确的阶段判断必须收紧成：**
   - **这条方向不该丢**
   - **这个 `v3` 版本当前也不建议回退**
   - **但它已经不再是“只差最后一段证据就可小步 promote”的候选**
   - **后续应回到 rootcause / policy_weights 微调，而不是直接继续堆 promote 证据**

#### 2026-05-19 五补：rootcause 与 oracle 规律对齐后，下一步应从“全局裸调权重”切到“上下文门控”

为了避免后续继续靠拍脑袋调权重，又补了一轮只读 rootcause 对齐分析：

- `runtime_data/tmp/explorer_v3_rootcause_feature_alignment_20260519.json`

这轮不是再看“赢了几天”，而是把三类证据压到一起看：

1. `14.* / 15.*` 里 `explorer` 的 oracle 最强票规律
   - 真正赚钱的，不是乱试错
   - 而是“修复后能延续一段”的票
2. `2025-01-02 ~ 2026-05-15` 的候选池代理统计
   - `hit` 相比 `candidate_miss`
   - 更高的：
     - `amount_ratio_10v10`
     - `volume_ratio_10v10`
     - `energy_confirm_uptrend`
   - 更低的：
     - `energy_stall_risk`
   - `quiet_pullback_quality` 仍不适合裸正向加分
3. `2026` 已验证窗口里，`base top20` vs `shadow top20` 的历史特征对照

这轮高置信结论不是“某个字段完全没用”，而是：

1. **`v3` 在负窗口里并不是简单选错方向**
   - 负窗口里，`shadow top20` 相比 `base top20`
   - 仍然普遍具备：
     - 更高的 `return_20d`
     - 更高的 `amount_ratio_10v10 / volume_ratio_10v10`
     - 更高的 `energy_confirm_uptrend`
     - 更低的 `energy_stall_risk`
     - 略好的结构分
   - 说明：
     - 当前失败不是因为它把 explorer 拉回了“更弱、更差、更假修复”的票
     - 而是因为它在**本来已经很右侧、很强势的区间里，还继续加 repair bias**

2. **正负窗口的真正分界，更像“当前是不是已经处在右侧顺风区”**
   - 正窗口均值更像：
     - `return_20d ≈ -3.9%`
     - `energy_confirm_uptrend ≈ 0.068`
     - `amount_ratio_10v10 ≈ 0.97`
   - 负窗口均值更像：
     - `return_20d ≈ +5.4%`
     - `energy_confirm_uptrend ≈ 0.179`
     - `amount_ratio_10v10 ≈ 1.25`
   - 人话：
     - `v3` 真正有效的，不是“所有时候都更像修复”
     - 而是当底层票还处在**弱修复 / 待确认**区时，它有机会帮忙
     - 一旦票本身已经明显右侧转强，再继续加这套偏置，反而容易压利润

3. **这条分界已经足够强，能直接变成下一步设计约束**
   - 按 `2026` 已验证窗口看：
     - 当 `base top20` 已经同时满足：
       - `return_20d >= 3%`
       - `energy_confirm_uptrend >= 0.10`
     - 命中的窗口是 `9`
     - 结果是：
       - **`0/9` 为正**
       - **`9/9` 为负**
   - 反过来，当：
     - `return_20d <= 2%`
     - `energy_confirm_uptrend <= 0.10`
     - 命中的窗口是 `5`
     - 结果是：
       - **`4/5` 为正**
   - 这已经不是“感觉像”
   - 而是当前最值得先信的一条只读设计边界

因此，后续 `explorer` 上游不应再默认做下面这种事：

- 全局提高 `structure_pullback_quality`
- 全局提高 `trend_persistence_10d`
- 全局提高 `energy_confirm_uptrend`
- 再全局压低 `energy_stall_risk`

因为这样做，最容易在已经很强的右侧顺风区继续重排前排，最后把本来就能赚的钱压掉。

后续应改成这组更高性价比的设计约束：

1. **右侧顺风区：减弱或关闭 repair bias**
   - 当候选已明显满足：
     - `return_20d` 偏强
     - `energy_confirm_uptrend` 偏高
   - explorer 前段应更接近 baseline
   - 不再继续额外强化 repair/structure 偏置

2. **弱修复区：才允许放大 repair bias**
   - 更像：
     - `return_20d` 仍弱或刚转正
     - `energy_confirm_uptrend` 仍低到中等
     - 但 `energy_stall_risk` 不高
     - 结构分不差
   - 这时才值得让：
     - `structure_pullback_quality`
     - `trend_persistence_10d`
     - 相关 repair 代理
     真正前置

3. **`quiet_pullback_quality` 继续只做条件型辅助，不做裸主驱动**
   - 当前数据仍不支持把它当独立主加分项
   - 更适合：
     - 已有量能确认 / 修复确认后
     - 再小权重补充

4. **下一版 compare 前，优先先做“门控设计”而不是“再加大权重”**
   - 换句话说：
     - 当前最值得验证的不是：
       - `v3+更大 structure 权重`
     - 而是：
       - **有条件地只在弱修复区启用 repair bias**

#### 2026-05-19 六补：第一轮 `v4 gate preview` 只证明了方向，没有证明版本已经够好

为了把“上下文门控”从只读结论推进到最小可执行验证，本轮又做了一次只读 current-rules probe：

- `runtime_data/candidate_generation_registry__global.json`
  - challenger 已挂为：
    - `cg_fix_fengge1_opportunistic_explorer_structural_repair_v4_gate_preview`
  - 第一轮门控只做最小 zero-gate：
    - 当 `return_20d >= 3%`
    - 且 `energy_confirm_uptrend >= 0.10`
    - 将 `structure_pullback_quality / trend_persistence_10d` 权重置零
- 产物：
  - `runtime_data/tmp/explorer_shadow_structural_repair_v4_gate_minimal_probe_7d_20260519.json`

这轮边界必须先写清楚：

1. 仍然是：
   - **same-selector base replay vs current shadow**
   - **不是严格历史 stock_pool 重建**
   - 目标只是验证：
     - `右侧顺风区关闭部分 repair bias`
     - 是否能比 `v3` 少压利润

2. 样本固定为 `7` 个高敏感窗口：
   - `2026-01-06`
   - `2026-01-08`
   - `2026-01-13`
   - `2026-01-14`
   - `2026-01-15`
   - `2026-01-16`
   - `2026-04-08`

这轮结果是：

1. **第一轮门控还不足以把高敏感窗口拉回可接受**
   - `shadow_5d_avg_return_better_days = 0/7`
   - `shadow_5d_hit_rate_better_days = 0/7`
   - `base_5d_avg_return_mean ≈ 0.0398`
   - `shadow_5d_avg_return_mean ≈ 0.0241`
   - `negative_avg_delta_mean ≈ -1.57pp`
   - 说明：
     - 只 gate 掉 `structure_pullback_quality / trend_persistence_10d`
     - 还不足以解决当前 `v3` 在右侧顺风区的利润压缩

2. **但方向并非无效，和 `v3` 相比已有“小幅少压利润”迹象**
   - 可直接与 `v3` 对照的 `5` 个重叠窗口里：
     - `avg_delta_improved_vs_v3_days = 2/5`
     - `avg_delta_improvement_vs_v3_mean ≈ +0.19pp`
   - 其中最明显的是：
     - `2026-04-08`
       - `v3 avg_delta ≈ -5.93pp`
       - `v4 avg_delta ≈ -4.91pp`
       - 改善约 `+1.01pp`
     - `2026-01-14`
       - `v3 avg_delta ≈ -0.95pp`
       - `v4 avg_delta ≈ -0.82pp`
       - 改善约 `+0.13pp`
   - 说明：
     - rootcause 指向的“右侧顺风区应关闭 repair bias”
     - 不是错方向
     - 只是当前 gate 范围偏窄、力度偏弱

3. **因此这轮最准确的阶段判断是：**
   - **可以保留 `v4 gate preview` 继续 shadow**
   - **但不能把它误判成已经接近可 promote 的版本**
   - **下一步应继续扩大右侧顺风区的 repair bias 关闭范围，或改成“只在弱修复区正向激活 repair bias”**
   - **不建议回到全局裸调结构/energy 权重**

#### 2026-05-19 七补：先别急着扩窗重跑，`v5=0 变化` 的直接原因已经查清

为了避免继续做“窗口更多但信息增量极低”的 compare，本轮又补了一次更细的只读下钻：

- 产物：
  - `runtime_data/tmp/explorer_v4_v5_gate_hit_diagnosis_7d_docker_20260519.json`
- 边界：
  - 仍然是 `same-selector / same current-rules stock_pool boundary`
  - 但这次改成：
    - **`Docker/app` 正式 selector 口径**
  - 目标不是重做收益结论
  - 而是回答：
    - 为什么 `v5` 对 `v4` 完全零变化

这轮应先固定两个口径：

1. **`7` 个窗口不是总证据规模**
   - 它们只是：
     - `2026` 近端里专门挑出来的**高敏感过滤窗口**
   - 用途是：
     - 快速判断一个新 gate / 新偏置是否连最敏感样本都拉不动
   - 当前近端只读证据主盘面并不是 `7` 个窗口，而是：
     - **先前已做过的 `19` 个窗口网格/特征对齐分析**
   - 因此：
     - `7` 个窗口不足以做最终 promote 结论
     - 但足以先筛掉明显无效方向

2. **`v5` 不是“根本没改到前排候选”，而是“只改了 candidate_generation 前排排序，但没有改到最终会被 selector 消费的候选集合”**
   - 这次逐票下钻后，直接看到：
     - `days_with_v4_v5_same_candidate_top20 = 0/7`
     - `days_with_any_candidate_rank_change = 7/7`
     - `days_with_v5_extra_gate_hit = 7/7`
     - `days_with_v5_extra_gate_hit_in_top20 = 7/7`
     - 但同时：
       - `days_with_v4_v5_same_selected_top20 = 7/7`
   - 人话：
     - `v5` 放宽阈值、扩大 zero-gate 字段后，
     - **candidate_generation 前排已经被改动**
     - 但这些变化只发生在：
       - 同一批 `98` 只候选的内部重排
     - 当前 `v4 / v5` 在这 `7` 个窗口里满足：
       - `candidate_symbols_by_trader['explorer']` 都是 `98` 只
       - **两者候选集合完全相同（`set_same = True`, overlap=`98/98`）**
     - 而 scheduler / selector 当前真实消费方式是：
       - 先把 `candidate_generation` 产出的股票列表当作 `universe`
       - 再由 selector 自己重排
       - **不会消费 candidate_generation 自己的排序分数**
     - 所以：
       - 只要 `v4 -> v5` 还停留在“同一批票内部排序变化”
       - 最终 `selected_top20` 就天然可能完全不变
   - 更关键的是，这不是偶然：
     - 当前这批窗口下，`explorer` 经阈值过滤后实际只剩：
       - `98` 只候选
     - 而 compare 口径里的：
       - `max_candidates_by_trader['explorer'] = 200`
     - `candidate_generation_service` 的真实行为是：
       - 先做阈值过滤
       - 再排序
       - 最后只在 `head(limit)` 时才让排序影响集合
     - 这意味着：
       - **只要过滤后候选数一直小于 `200`**
       - 那么任何只改排序、不改阈值/不改硬过滤的 preview
       - 都只会改变 `98` 只股票的内部顺序
       - **不会改变真正传给 selector 的候选集合**
   - 因此当前更准确的结构性结论是：
     - **`v4 / v5 gate preview` 在现有 compare 口径下，属于“结构上天然难以传导”的方案**
   - 这就解释了为什么上一轮收益 compare 会出现：
     - `vs_v4.mean = 0.0`
     - `vs_v4.days = 0`

因此，当前最省时间的推进顺序应再收紧成：

1. **先不要直接把 `v5` 扩到更多窗口重跑**
   - 因为当前更高优先级的问题已经不是：
     - gate 阈值还不够好
   - 而是：
     - **这类改法根本没有改变 selector 实际消费的候选集合**

2. **下一步先做更高信息密度的只读设计判断**
   - 更像：
     - 若要让 `candidate_generation` 改动真正传导到最终结果，
       - 是不是必须先让它**改变候选集合本身**
     - 也就是：
       - 让高质量右侧顺风票被直接踢出 explorer 候选集
       - 或让弱修复区票真正顶替进去
     - 而不是继续停留在：
       - 同一批票的内部 rank 调整
     - 或者先从 compare 契约上确认：
       - `explorer` 是否应降低 `max_candidates_by_trader`
       - 让 candidate_generation 排序真的有资格影响传给 selector 的集合
   - 这一步若不先确认，
     - 继续调 zero-gate / repair 权重，大概率仍是低效工作

3. **只有当新设计先在高敏感窗口里真正改动了候选前排，再扩到 `19` 窗口**
   - 否则扩大窗口数量，
   - 只会更慢地重复“最终选股不变”这个结论

#### 2026-05-19 八补：`topk` 传导试验证明，当前 `98/200` 口径下继续调排序性价比很低

为了避免后续继续在“结构上天然不传导”的口径下浪费 compare，本轮又补了一个更轻的只读传导试验：

- 产物：
  - `runtime_data/tmp/explorer_v4_v5_topk_transmission_probe_2d_docker_20260519.json`
- 边界：
  - `Docker/app`
  - 代表窗口只取：
    - `2026-01-06`
    - `2026-04-08`
  - 不重算收益，只回答：
    - **candidate_generation 排序差异，在什么候选上限下才会真实传到最终 selected top20**

这轮直接得出 3 个高价值结论：

1. **当前 `98` 全量候选口径下，`v4 / v5` 最终选股完全一样**
   - `same_selected_days_by_topk['98'] = 2/2`
   - `mean_selected_overlap_by_topk['98'] = 20.0`
   - 人话：
     - 只要把全部 `98` 只候选都交给 selector，
     - candidate_generation 的内部排序差异会被 selector 自己的重排完全吃掉
   - 这里必须加一句边界：
     - **这条结论只适用于 `v4 / v5` 这种“候选集合相同、只改内部排序”的 compare**
     - **它不等于“任何 `topk=98` 方案最终都不会变”**

2. **一旦把候选上限压到 `80` 及以下，排序差异就开始稳定传导**
   - `same_selected_days_by_topk['80'] = 0/2`
   - `same_selected_days_by_topk['60'] = 0/2`
   - `same_selected_days_by_topk['40'] = 0/2`
   - `same_selected_days_by_topk['20'] = 0/2`
   - 说明：
     - 不是 gate 完全没价值
     - 而是**当前 compare 契约把 explorer 候选池放得太宽**
     - 宽到 candidate_generation 的排序信息无法进入最终裁决

3. **因此下一步最值得优先验证的，不再是“继续调同类 gate 权重”，而是“让 candidate_generation 真正控制进入 selector 的集合”**
   - 候选方向只剩两类真正高性价比：
     - **方向 A：收窄 explorer 候选上限**
       - 例如先在只读 compare 里试：
         - `top_k 80`
         - 或更激进的 `60`
       - 让 candidate_generation 的排序差异具备传导资格
     - **方向 B：改阈值/硬过滤，让候选集合本身发生变化**
       - 把高质量右侧顺风票直接排除出 explorer 候选集
       - 或把弱修复票真正替换进来
   - 相比之下：
     - **继续在 `98/200` 口径下微调 `v4/v5` 这类排序型 gate，当前性价比很低**

当前更推荐的下一步已经可以收口成一句话：

- **先做“传导型方案”验证，再做更多窗口；不要继续在当前 `98/200` 口径下调 explorer 的排序型 gate。**

#### 2026-05-19 九补：`base / v5` 的 `98/80/60/50` 业务对比，`7` 窗口先验偏向 `60`，但 `19` 窗口复核后应改成 `50/60` 双候选，当前 `50` 略优先

为了避免把上面的 `v4 / v5 transmission probe` 误读成“`topk=98` 一定完全无效”，本轮又单独补了一份 **业务价值 compare**：

- 产物：
  - `runtime_data/tmp/explorer_topk_4way_value_probe_7d_docker_20260519.json`
- 边界：
  - `Docker/app`
  - `same selector`
  - 对比对象不是 `v4 / v5`
  - 而是：
    - **`base / v5`**
  - 因此这里回答的问题也不同：
    - **当 challenger 本身已经会改变候选集合时，`98 / 80 / 60 / 50` 哪个挡位业务上更值得继续做**

先把和 `八补` 的关系说清楚：

1. `八补` 说明的是：
   - **如果两个版本候选集合完全一样，只改内部排序，那么 `98` 这种宽池口径很难传导**
2. 这份 `4way value probe` 说明的是：
   - **如果 challenger 已经让 `base / v5` 的候选集合本身不同，那么即使 `topk=98`，最终 selected top20 也会变化**
3. 两份结果并不冲突
   - 它们回答的是两个不同问题

这轮 `7` 个高敏感窗口先给出一版阶段性判断：

1. **`60` 在 `7` 窗口先验里最强**
   - `selected_changed_days = 7/7`
   - `avg_better_days = 6/7`
   - `hit_better_days = 5/7`
   - `avg_delta_mean ≈ +1.00pp`
   - `hit_delta_mean ≈ +10.00pp`
   - `positive_avg_delta_mean ≈ +1.35pp`
   - `negative_avg_delta_mean ≈ -1.07pp`
   - 人话：
     - 这不是“偶尔蒙对几天”
     - 而是在这批高敏感窗口里，
       - `60` 已经同时表现出：
         - 更高的平均收益
         - 更高的命中率
         - 且占优天数明显更多

2. **`50` 在 `7` 窗口里也成立，但当时优先级低于 `60`**
   - `selected_changed_days = 7/7`
   - `avg_better_days = 4/7`
   - `hit_better_days = 4/7`
   - `avg_delta_mean ≈ +0.37pp`
   - `hit_delta_mean ≈ +5.71pp`
   - `positive_avg_delta_mean ≈ +1.27pp`
   - `negative_avg_delta_mean ≈ -0.84pp`
   - 说明：
     - `50` 不是坏方向
     - 但当前优势明显弱于 `60`
     - 更像保守备选，而不是第一扩窗对象

3. **`80` 与 `98` 在 `7` 窗口里就已经不值得做主线扩窗**
   - `80`：
     - `avg_better_days = 2/7`
     - `hit_better_days = 5/7`
     - `avg_delta_mean ≈ -0.31pp`
   - `98`：
     - `avg_better_days = 3/7`
     - `hit_better_days = 2/7`
     - `avg_delta_mean ≈ -0.50pp`
   - 人话：
     - `80` 看起来能提一点 hit，
       - 但它平均收益还是负的
     - `98` 则更接近：
       - 候选池还是太宽，
       - challenger 虽然已经能改集合，
       - 但业务结果仍不够划算

4. **因此当时的阶段动作是：只扩 `60/50`，先不扩 `80/98`**

随后又按这版先验，补做了真正该看的复核：

- 产物：
  - `runtime_data/tmp/explorer_topk_2way_value_probe_19d_docker_20260519.json`
- 边界：
  - `Docker/app`
  - `same selector`
  - `base = cg_fix_fengge1_v1`
  - `v5 = cg_fix_fengge1_opportunistic_explorer_structural_repair_v5_gate_preview`
  - 只看 `explorer`
  - 只扩 `topk=60 / 50`
  - 样本来自：
    - `explorer_shadow_structural_repair_v3_2026_extra_probe_12d_20260519.json`
    - `explorer_shadow_structural_repair_v3_2026_balanced_probe_12d_20260519.json`
  - 取两份产物的有效日期并集，剔除无效窗口 `2026-05-07` 后，共 `19` 个 `2026` 窗口

这轮 `19` 窗口复核，把结论进一步收紧成下面 5 点：

1. **`50` 与 `60` 都已经不是偶然正样本，而是都能在更大样本里稳定跑出正增益**
   - `60`：
     - `selected_changed_days = 19/19`
     - `avg_better_days = 14/19`
     - `hit_better_days = 10/19`
     - `avg_delta_mean ≈ +0.76pp`
     - `hit_delta_mean ≈ +2.11pp`
     - `positive_avg_delta_mean ≈ +1.42pp`
     - `negative_avg_delta_mean ≈ -1.07pp`
   - `50`：
     - `selected_changed_days = 19/19`
     - `avg_better_days = 13/19`
     - `hit_better_days = 11/19`
     - `avg_delta_mean ≈ +0.93pp`
     - `hit_delta_mean ≈ +4.47pp`
     - `positive_avg_delta_mean ≈ +1.84pp`
     - `negative_avg_delta_mean ≈ -1.04pp`

2. **如果只看“更赚钱多少 + 命中率多改善多少”，当前 `50` 已经略微反超 `60`**
   - `50 - 60 avg_delta_mean ≈ +0.16pp`
   - 按窗口逐日配对：
     - `50` 在 `13` 天里优于 `60`
     - `60` 在 `6` 天里优于 `50`
   - 绝对均值也偏向 `50`：
     - `topk=50`：
       - base `5d avg_return mean ≈ 1.86%`
       - v5 `5d avg_return mean ≈ 2.79%`
       - base `hit mean ≈ 53.95%`
       - v5 `hit mean ≈ 58.42%`
     - `topk=60`：
       - base `5d avg_return mean ≈ 2.01%`
       - v5 `5d avg_return mean ≈ 2.78%`
       - base `hit mean ≈ 56.58%`
       - v5 `hit mean ≈ 58.68%`

3. **但如果更看重“少输几天、口径更稳”，`60` 仍保留一个轻微稳定性理由**
   - `60` 的负窗口更少：
     - `5` 个负 `avg_delta` 窗口
   - `50`：
     - `6` 个负 `avg_delta` 窗口
   - `60` 的最终绝对 `hit mean` 也略高：
     - `58.68%`
   - `50`：
     - `58.42%`

4. **按原始四档市场事实切片后，`50/60` 都不是只在单一行情里偶然有效**
   - `60`：
     - `normal`：`10` 窗口，`avg_delta_mean ≈ +0.78pp`
     - `short_risk`：`4` 窗口，`avg_delta_mean ≈ +1.12pp`
     - `strong`：`5` 窗口，`avg_delta_mean ≈ +0.46pp`
   - `50`：
     - `normal`：`10` 窗口，`avg_delta_mean ≈ +0.85pp`
     - `short_risk`：`4` 窗口，`avg_delta_mean ≈ +1.86pp`
     - `strong`：`5` 窗口，`avg_delta_mean ≈ +0.34pp`
   - 当前更像：
     - `50` 在 `normal / short_risk` 下的利润改善更积极
     - `60` 在 `strong` 下略稳一些

5. **因此这段文档的现行执行口径必须从“先扩 `60`”修正成“双候选影子对照，`50` 略优先，`60` 做稳定性控制”**
   - 推荐主线：
     - **`topk=50` 作为 explorer 候选池收窄的第一影子候选**
   - 推荐控制组：
     - **`topk=60` 作为稳定性对照挡位继续保留**
   - 当前不建议：
     - 再把 `80 / 98` 扩成大样本 compare
   - 当前也还不建议：
     - 直接把 `50` 或 `60` 当成 promote 证据推进正式链
   - 更准确的人话：
     - 先承认 `7` 窗口把 `60` 看成第一名，是一个有价值但不完整的先验
     - 真正扩到 `19` 窗口后，当前更合理的说法已经变成：
       - **`50` 是略偏收益/命中率的主候选**
       - **`60` 是略偏稳健的保留候选**

再把风险边界写清楚：

1. `19` 个窗口比 `7` 个窗口可靠得多
   - 但仍然属于 `2026` 只读 compare
   - 还不是最终 formal promote 证据
2. 但它已经足够回答：
   - **下一步该把时间花在 `50/60` 哪个挡位上**
3. 当前最省时间、最贴近 `fix-celue-1` 主线的做法应固定成：
   - **主跑 `topk=50`**
   - **保留 `topk=60` 作为稳定性对照**
   - **先不要再把 `80 / 98` 扩成大样本长跑**

再补一个必须纠正的正式口径事实：

4. **历史记录：当时 formal current 曾被 guardrail 自动抬到 `450`，但该口径现在已经失效**
   - 这段记录只保留“为什么当时会误把问题理解成 `450 -> 50`”：
     - 旧 scheduler 运行时会先按默认 `max_candidate_symbols = 200`
     - 再结合 `max_selections_by_trader`
     - 通过 contract guardrail 自动上调 explorer 候选上限
   - **当前正式口径已被 `0.6.2A / 0.6.2B` 与正式代码覆盖：**
     - daily / startup-gap 入口显式使用 `max_candidates_by_trader.explorer = 50`
     - 并通过 `candidate_generation_buffer_multiplier_by_trader.explorer = 2.5` 防止自动抬回 `60`
   - 因此后续开发和评审一律按当前正式口径理解：
     - **`explorer formal current = 50`**
     - 不再按这段历史记录继续推导 `450 -> 50`

5. **本轮已尝试对这件事做 focused Docker/app 直验，但当前性价比不够，应在这里设停止条件**
   - 已做的动作：
     - 先尝试 formal current 直验脚本
     - 再收缩到高信息密度 `8` 窗口
     - 再改成复用 baseline candidate_history 做截断 replay
   - 结果：
     - 当前 formal current 直验路线在 Docker/app 下仍然成本偏高
     - 且没有在本轮形成可复用产物
   - 因此这条线当前应停止在这里：
     - **不再为了把 `450 -> 50` 补成“完美直接证据”而继续无限验证**
   - 当前更准确的执行读法应是：
     - `50` 作为 explorer 候选池收窄的主研究候选，结论当时已经足够强
     - 而当前代码状态已经进一步前移为：
       - **`explorer formal current = 50` 已落地**
     - 因此这条线不再追问“50 能不能上正式”，而只追问：
       - `50/60` shadow 稳定性
       - 是否存在值得单开的状态路由或上下文门控

补一条只读边界，避免后续又把它误写成新主线：

4. 本轮顺手把 `19` 窗口结果又做了一次最小状态路由试算：
   - 规则只是假设：
     - **`strong` 用 `60`**
     - **其余状态用 `50`**
   - 结果相对固定 `50`：
     - `avg_delta_mean` 约从 `+0.93pp` 提到 `+0.96pp`
     - `negative_avg_delta_mean` 约从 `-1.04pp` 收到 `-0.94pp`
     - `hit_delta_mean` 基本不变，仍约 `+4.47pp`
   - 但这点改善几乎全部来自：
     - `strong` 桶的 `5` 个窗口
   - 其余 `normal / short_risk` 窗口并没有额外增益
   - 所以当前更准确的定位应是：
     - **这是一个可继续观察的最小状态假设**
     - **不是足以替代“固定 `50` 主跑、`60` 对照”口径的新主线结论**

### 21.4 这轮说明了什么，不说明什么

#### 已由数据支持的结论

1. `opportunistic / explorer` 的主损失先在候选池，不是先在排序
2. 这些漏失并不主要是某个市场状态或某个交易所天然导致
3. 漏掉的票里，本来就已经存在不少强量能/强修复迹象
4. 因此更像是：
   - **候选池偏好还不够贴近真正赚钱的画像**

#### 还不能直接得出的结论

1. 不能仅凭这轮就断言：
   - candidate_generation 代码逻辑本身一定错了
   - 或者某个固定字段阈值一定写反了
2. 当前更稳妥的说法是：
   - **上游偏好与 oracle 最赚钱画像之间，存在明显错配**

### 21.5 一个必须单独记录的风险：元数据签名和真实生效特征不一致

本轮顺手核对了正式 selector runtime：

1. **真实行为层是对的**
   - `stock_selection_history` 里的 `diagnostics.feature_cols`
   - 以及 manifest 里的 `effective_feature_cols`
   都显示：
   - `stable`
     - 实际用的是：
       - `relative_strength_20d`
       - `volume_ratio_10d`
       - 结构字段
   - `trend / opportunistic / explorer`
     - 实际用的是：
       - `amount_ratio_10v10`
       - `volume_ratio_10v10`
       - `energy_confirm_uptrend`
       - `energy_stall_risk`
       - `quiet_pullback_quality`
       - 结构字段

2. **但元数据文本留痕是反的**
   - `runtime_data/stock_selector_registry__global.json`
   - 以及本期 manifest 的 `training_parameter_snapshot.feature_scope_signature_by_trader`
   当前文本显示成：
   - `stable` 像是在吃 energy profile
   - `trend / opportunistic / explorer` 像是在吃 `relative_strength_20d / volume_ratio_10d`

3. 这两者不能混为一谈
   - 目前看到的是：
     - **真实运行列没反**
     - **元数据说明反了**

#### 这个风险为什么重要

它不一定直接造成当前行为错误，但会直接带来 3 个问题：

1. 后续 AI / 人工读板会误判“某个 trader 到底在用什么特征”
2. 后续修题可能会基于错误元数据做错误归因
3. 研究结论和正式说明书之间会出现脑裂

因此：

- 这是一个**高优先级解释层 / 元数据层风险**
- 但当前还**不能直接包装成“正式行为已经错了”**

### 21.6 这轮之后，修题建议进一步收紧

说明：

- 这一节是当前最接近执行口径的收紧版建议；
- 其排序已经被提炼并前置到 `0.1 / 0.3`；
- 后续若继续调研，优先更新这几处前置摘要，不再新增另一套优先级。

基于第一轮偏差对照 + 第二轮漏送池拆解 + downstream 分层归因，当前更精确的建议是：

1. **四个 trader 都先修上游**
   - `opportunistic`：
     - 爆发质量前置送池
     - 假爆发过滤
     - 真主升和纯高波动分开
   - `explorer`：
     - 高质量修复送池
     - 修复确认 vs 高波动乱试分开
   - `stable / trend`：
     - 同样不是后排问题
     - 要继续补利润保留型强票与真趋势延续识别

2. **downstream 改成分 trader / 分状态处理**
   - `trend / opportunistic`：
     - `strong / normal` 下优先研究减弱保护
   - `stable`：
     - 主要看 `extreme_risk` 下是否压得过重
   - `explorer`：
     - 不再默认视作 downstream 受害者

3. **held / reward 继续暂缓**
   - 当前仍主要承担研究证据和只读解释价值
   - 不应抢在上游与 downstream 分层之前

4. **元数据层**
   - 后续若要进实现阶段，必须单独核对并修正：
     - registry / manifest 中的 `feature_scope_signature_by_trader` 留痕
   - 否则后续所有修题材料都可能继续误导

### 21.7 下一步最值得做什么

说明：

- 这一节是第二轮根因拆解完成时的阶段性收口；
- 当前若继续推进，统一以 `0.6 / 0.6.1` 为执行入口；
- 这里保留作证据链，不再单独扩展成新主线。

如果继续按最省心、最接近赚钱主矛盾的顺序推进：

1. 先把这轮偏差结论转成 **selector 上游修题清单**
   - 特别是 `opportunistic / explorer`
2. 再决定是：
   - 继续补一轮只读 rootcause 证据
   - 还是开始写新的 fix 文档，把“要改什么”压成工程化任务单
3. RL / holding 的真实卖点归因，仍放在后手
   - 不是不做
   - 而是目前还不该抢主优先级

#### 21.7A `extreme_risk` 观察语义收口卡

这一卡只回答一个问题：

- `extreme_risk` 当前到底应该被读成“默认放松买入”，还是“默认观察，确认后再决定是否 tiny probe”。

当前收口结论固定为：

1. **正式默认语义：先观察，不放松**
   - 当前正式 `TradingPolicy` 已明确：
     - `extreme_risk_default_mode = observe_only_until_repair_evidence`
     - `formal_buy_acceleration_allowed = false`
     - `requires_repair_evidence_for_probe = true`
   - 人话：
     - `extreme_risk` 不是正式放权区；
     - 默认先观察，不应被读成“极弱市应该主动放松买入”。

2. **只读数据支持“不是完全不能做”，但不支持“默认可做”**
   - 历史与近端只读 probe 一致说明：
     - `extreme_risk` / 弱修复区里确实会长出高质量反抽 / 修复票；
     - 但现有证据不足以支持“弱市默认放松出手”。
   - 更准确的读法是：
     - 这里只值得继续研究“什么时候从 observe 切到 tiny probe”；
     - 不值得研究“如何把 `extreme_risk` 直接变成正式加速买入区”。

3. **若后续继续推进，只允许研究“确认后 tiny probe”的窄条件卡**
   - 允许的后续方向：
     - 修复证据更明确时，是否允许 very small probe；
     - 条件必须是：
       - 先观察；
       - 有修复证据；
       - 只做小仓试探；
       - 不改正式全局预算与默认门槛。
   - 当前明确禁止：
     - 把这条线包装成“极端弱市场正式放松买入”；
     - 直接做正式加速买入；
     - 用单轮只读 positive 样本把 `extreme_risk` 升级成正式放权规则。

4. **当前阶段定位**
   - 这条线保留研究价值；
   - 但当前不进入正式实现卡；
   - 也不抢在当前主线前面。
