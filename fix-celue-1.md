# 文件路径：fix-celue-1.md
# 文件名：fix-celue-1.md
# 文件职责：沉淀 2024-2026 oracle-first 只读马后炮研究，并作为当前总入口，收口选股、downstream、持股修题的统一优先级与实施入口。

# 2024-2026 oracle-first 选股与持股研究

## 结论小结（北京时间 2026-05-18 10:01）

1. 本文当前唯一主线已经收口为：**`oracle-first + 正式 4 档 + 先修上游选股`**。
2. 当前最重要的高置信结论不是“统一止盈止损怎么改”，而是：
   - **系统主要损失先发生在上游选股**
   - **四个 trader 都是上游高优先修题对象**
   - 其中：
     - `opportunistic / explorer` 的候选池漏失尤其重
     - `stable / trend` 除了送池不足，排序问题也明显
3. 当前最该执行的优先级已经明确：
   - **第一优先：candidate_generation / selector 上游送池**
   - **第二优先：selector 排序**
   - **第三优先：分 trader / 分状态处理 downstream**
   - **第四优先：holding / reward / 卖点节奏**
4. 当前 downstream 不能按“整体过保守”去处理，而应收口为：
   - `trend / opportunistic`：
     - `strong / normal` 下优先研究减弱保护或放权
   - `stable`：
     - 主要是 `extreme_risk` 下保护过重，不宜全局放松
   - `explorer`：
     - 多数状态下 formal 并不是拖累，不能简单跟着放权
5. `held / holding` 当前仍不是第一主矛盾：
   - 继续保留研究和只读证据价值
   - 但不应抢在上游选股和 downstream 分层修题之前
6. 项目正式市场状态只认：
   - `strong / normal / short_risk / extreme_risk`
   - 来源：`market_index_risk_facts -> position_cap_4_state_read`
   - 本文早期出现的 `普涨主升 / 指数偏强但分化 / 震荡轮动 / 退潮防守`，当前只保留为**历史探索标签/复盘语言**，不再作为本文主线结论。
7. 后文若和本结论小结冲突，以这里和 `14.* / 20.* / 21.*` 的最新结论为准。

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

1. `opportunistic`
   - 重点：
     - 量能爆发
     - 右侧确认
     - 真爆发 vs 假爆发
2. `explorer`
   - 重点：
     - 修复成功
     - 回踩质量
     - 二次确认
3. `stable`
   - 重点：
     - 利润保留型强票
     - 续航质量
4. `trend`
   - 重点：
     - 真趋势延续
     - 假突破过滤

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
     - 强化修复成功、缩量回踩质量、修复后二次放量确认
     - 先用现有结构/energy 代理逼近，不直接写“修复成功真值”
   - 先验证什么：
     - 补强后是否能把“高质量修复”和“高波动乱试”明显拉开
     - `oracle top` 修复样本覆盖率和前排命中率是否改善
   - 暂不做什么：
     - 不把 `explorer` 简化成 downstream 受害者
     - 不先做统一放权
3. **`stable` 上游送池 + 排序补强**
   - 先补什么：
     - 把“利润保留型强票”当成研究目标
     - 用当前可实时字段先逼近：
       - 结构质量
       - 回撤可控性
       - 续航质量代理
   - 先验证什么：
     - 补强后是否能提高历史 oracle 强票的送池率与排序前置率
     - `strong / normal` 下是否明显改善，且不恶化 `extreme_risk`
   - 暂不做什么：
     - 不直接把 `retention_20d / retention_60d / mae_20d / retrace_from_mfe` 这类未来路径字段塞进实时主链
     - 不先改 held / reward
4. **`trend` 上游送池 + 排序补强**
   - 先补什么：
     - 强化真趋势延续识别
     - 降低假突破、拥挤末端、冲高回吐样本权重
     - 优先收敛“假突破代理字段”
   - 先验证什么：
     - 补强后是否减少“看起来强但留不住利润”的趋势票
     - `strong / normal` 下送池率、排序前置率和真钱层 tail 是否改善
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
   - 先验证什么：
     - 必须先有持有链证据
     - 必须确认不是在让 RL 偷偷替代 selector 职责
   - 暂不做什么：
     - 不直接上正式 reward
     - 不因为 `opportunistic` 的短持有结论就立刻改全局 held 逻辑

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

| 工作项 | 所属文档 / 入口 | 状态 | 当前判断 | 下一步入口 |
|---|---|---|---|---|
| `fix-celue-1` 总主线收口与优先级维护 | 本文 `0.* / 11.*` | 进行中 | 当前总顺序、总入口、回写关系已明确，后续继续作为唯一总追踪入口 | 持续回写本文 |
| `opportunistic` 上游送池补强 | 本文 `0.6` | 进行中 | 第一轮只读对照已确认主损失先在候选池漏失，不是先在排序；进一步核对 `candidate_history` 后，前段前排还存在“少数高流动性常驻票长期占坑”的现象；本轮已修正 `candidate_generation` 前段实现口径：配置声明的数值字段现在会真实进入 `_policy_score`，`used_fields` 也已改成只报告实际参与打分的字段，从机制上避免后续新字段“看起来生效、其实没进分数”；修正后重跑历史窗口又确认：当前 challenger 已从“轻微换位”变成“大幅换票”，但跨窗口收益/回撤分裂明显，暂不能 formal promote | 本文 `0.6 / 0.7 / 0.9` |
| `explorer` 上游送池补强 | 本文 `0.6` | 未实施 | 当前第一优先，需继续按修复成功/二次确认路线推进 | 本文 `0.6 / 0.7` |
| `stable` 上游送池 + 排序补强 | 本文 `0.6` | 未实施 | 当前第一优先，重点是利润保留型强票的送池率与前排率 | 本文 `0.6 / 0.7` |
| `trend` 上游送池 + 排序补强 | 本文 `0.6` | 未实施 | 当前第一优先，重点是真趋势延续与假突破区分 | 本文 `0.6 / 0.7` |
| 分 trader / 分状态 `downstream` 正式小步实施 | `fix-jiaqiang-1` | 未实施 | 当前只完成研究收口与实施边界定义，正式小步改动尚未开启 | `fix-celue-1 0.3` 第三阶段后转 `fix-jiaqiang-1` |
| 非 downstream 能力线队列（selector / Team Gate / RL / posterior） | `fix-jiaqiang-2` | 进行中 | selector / observation / calibration 等 lane 已进入方案收口或证据累积，正式改动仍服从总顺序 | 本文 `0.3 / 0.6`，需要时转 `fix-jiaqiang-2` |
| 解释层元数据留痕修正 | 本文 `0.6` | 进行中 | 已发现 `opportunistic` 的 `feature_scope_signature_by_trader` 与实际 `effective_feature_cols` 留痕不一致；应先修正解释层，避免按错口径推进 | 本文 `0.6` |
| 真实持有链归因补证据 | 本文 `0.6` | 进行中 | 已有 held / shadow / replay 证据；本轮再补 `opportunistic front-row top10` 的 `5d/10d/20d/60d` 逐票只读统计后，已确认不支持“统一更早止盈”，但仍不足以直接升格为第一主线实现 | 本文 `0.6` |
| `RL / reward` 正式修题 | 本文 `0.6` + `fix-jiaqiang-2` | 未实施 | 当前排位靠后，必须等上游与持有链证据更充分后再开 | 本文 `0.6`，后续转 `fix-jiaqiang-2` |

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
- 当前改动触碰了正式主链安全边界，必须补最小 compare / rollback 验证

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
- 数据验收指标：
  - 修复型 `oracle top` 样本覆盖率提升
  - 命中后平均排名前移
  - `strong / normal / short_risk / extreme_risk` 分层下覆盖率不出现明显单侧恶化
  - 不把高波动乱试样本错误抬成前排核心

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
- 数据验收指标：
  - `oracle top` 覆盖率提升
  - 排序前置率提升
  - `strong / normal` 下真钱层 tail 改善
  - “看起来强但留不住利润”的样本占比下降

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
  - 当前最合理的收口是：
    - 不直接推进 candidate A
    - 也不直接删除
    - 先把下一轮窗口切到更长区间，优先验证 `held_days>=5` 样本充足时 A 是否真的能改善赚钱/回撤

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

## 12. 风险与局限（早期阶段）

- 这是马后炮分析，不是正式资金级回测。
- 样本是分散周抽样，不是全量全日遍历。
- 板块标签有些是动态概念、情绪索引或事件榜单，不一定适合直接固化成正式特征。
- 2024 早期 `stock_behavior` 字段较少，跨年对比已做中性兼容，但仍比 2025/2026 粗。

## 13. 下一步建议（已完成阶段记录）

说明：

- 本节记录的是当时阶段的“下一步”；
- 当前已经被后续章节替代；
- 现在实际下一步，以 `20.10` 和 `21.7` 为准。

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
- 若只关心“现在最该怎么做”，优先看 `0.1 / 20.8 / 21.6`。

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
- 当前执行顺序只认 `0.3`。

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
3. `20.* / 21.*` 的偏差与根因证据

### 17.6 落地跟踪总表

这一节把前面已经得到的规律，再压成后续可持续跟踪的一张表。

目的不是增加新流程，而是防止后面继续调研时：

- 只记得“这类票以前赚过”
- 但忘了应该改 `selector`、`RL / reward`，还是 `业务读板`

#### stable

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 强化“利润保留型强票”识别，补 `retention_20d / retention_60d / mae_20d / retrace_from_mfe`，降低中途大颠簸票 | 中 | 现有 stable 候选池是否漏掉历史 oracle 强票；若漏掉，主要漏在“续航质量”还是“回撤质量” |
| `RL / reward` | 增加过早止盈惩罚，奖励“利润保留良好时延缓卖出” | 中 | 命中强票后，当前持仓管理是否系统性卖早 |
| `业务读板` | 增加 `stable_continuation_hint` 与“当前卖出是否过早”解释 | 低 | 是否能明显帮助区分“该继续拿”和“只是账面浮盈” |

#### trend

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 强化趋势保留而不是瞬时热度，补“假突破后回吐风险”与 `retention / retrace` 类特征 | 中 | 当前 trend 是否把拥挤末端假趋势误当成主升段 |
| `RL / reward` | 奖励趋势延续且利润保留，惩罚冲高回落和终点收益转差 | 中 | 命中趋势票后，当前规则是“卖早”更多，还是“回吐后才卖”更多 |
| `业务读板` | 增加 `trend_retention_hint`、真趋势/假趋势解释、回吐风险提示 | 低 | 是否能帮助人工快速识别“还能拿”还是“已进入高回吐风险” |

#### opportunistic

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 这是当前第一优先修题对象。强化 `amount_ratio_10v10 / volume_ratio_10d / volume_ratio_10v10 / energy_confirm_uptrend`，补右侧确认和短期收益拉开能力，降低假爆发票 | 高 | 现有 opportunistic 是否根本选不到历史最强爆发票；若选不到，缺的是量能确认、题材强度，还是右侧确认 |
| `RL / reward` | 强化 `5-10` 天兑现奖励，惩罚长持回吐；放行长持必须基于高置信续航证据 | 中 | 命中强票后，当前持仓规则是否把短爆发拖成回吐 |
| `业务读板` | 增加 `opportunistic_take_profit_hurry_hint`，提示更适合 `5 / 10 / 20` 天哪一种节奏，并在正式 4 档下提示是否降权 | 低 | 是否能帮助把短跑票和可续航票区分开 |

#### explorer

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 这是当前第二优先修题对象。强化修复成功而不是乱试，补止跌质量、缩量回踩质量、修复后二次放量确认，降低深跌飞刀与纯追热 | 高 | 当前 explorer 是否把“高波动乱试”误当成“修复确认” |
| `RL / reward` | 奖励修复后续航，不鼓励太早卖出，更适合 `10-20` 天验证 | 中 | 命中修复强票后，当前是否普遍给的耐心不够 |
| `业务读板` | 增加 `explorer_repair_quality_hint`，显示修复启动/确认/失败风险，以及 explorer 是否适合主导 | 低 | 是否能帮助区分“可试修复”和“危险反抽” |

#### 跨 trader 总表

| 层 | 已明确的优化方向 | 当前优先级 | 下一阶段应验证什么 |
|---|---|---|---|
| `selector` | 先把票选对。把“利润能否留下来”“会不会洗掉真实持有者”“单日放量 vs 持续确认放量”做成显式候选质量特征 | 高 | 现有 4 个 trader 对历史 oracle 强票的命中率、排序位置、状态分层命中率 |
| `RL / reward` | 先管拿法。把利润回吐、续航确认、高回吐风险拆开建模，不让 RL 偷偷替代 selector | 中 | 命中 oracle 强票后，收益损失主要来自卖早、卖晚，还是止损位置不对 |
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
- 当前正式读法直接看 `0.1 / 0.3` 即可。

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
- 现在已并入 `0.4 当前可执行总表`；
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

结论：

- `explorer` 当前第一修题方向仍然应该是：
  - 止跌质量
  - 回踩质量
  - 修复后二次确认
  - 降低深跌飞刀和纯追热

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
- 当前若继续推进，以 `0.4` 为执行入口；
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
