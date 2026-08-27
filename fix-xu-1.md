# trad 研究输入与评估一致性地基治理方案

> 文件路径：`fix-xu-1.md`
>
> 文件职责：收口 selector、RL、回放评价和后续 F/R/A 研究的输入与执行身份，防止因不可比较证据反复返工。
>
> 编制时间：2026-08-27
>
> 文档状态：实施中；T1 selector replay 输入身份已基本完成，T2a 逐轨账户身份已完成定向验收，T2b request 级执行/市场/计划身份待闭合。
>
> 边界：本方案不改变正式 selector/RL 模型、registry、reward、订单、仓位、正式账户或正式 latest/history/manifest。

## 0. 结论小结

应先完成本方案，再继续扩大 `fix-jh-1.md` 的 AI 自动 shadow 和收益比较。原因不是 AI 方案本身错误，而是研究地基尚未完整证明“比较的是同一时点、同一输入、同一执行口径下的不同决策”。在这个前提不成立时，继续训练、调参或引入 AI 都可能把数据差异误判成策略增益。

用户指出的“selector/RL 输入数据一致性反复返工”是过去 35 天进展缓慢的主要直接原因之一，但不是唯一问题。当前证据还显示三个共同根因：

1. 旧正式历史只保存路径、版本或部分 lineage，无法事后还原当时实际读取的全部内容；重放只能读取当前可见输入，旧结论天然不可严格复现。
2. 研究曾跨 `app`、`scheduler`、`scheduler_iofast` 使用不同数据视图；同名版本不等于同一内容。
3. selector 输入闭合后，收益比较仍受账户 seed、逐轨连续状态、费用、执行规则、次日市场快照和实际计划集合影响；只修 selector 不能保证 F/R/A 盈利能力可比。

因此，本方案把问题定义为“研究证据身份不完整”，而不只定义为“缺少一个数据检查器”。最小修复由两个串行闭环组成：

- T1：selector replay 输入身份。当前已基本完成，保留并验收，不再反复重做。
- T2：收益回放执行身份。补齐 F/R/A lane、连续账户 seed、费用/执行/市场/计划内容身份和正式根隔离。

完成 T1+T2 后，旧历史继续标记 `DO_NOT_ATTRIBUTE`，不回写、不伪造；后续研究只使用新产生、身份完整的前瞻或冻结证据。`fix-jh` 的设计和未接线代码可以保留，但在 T2 通过前暂停扩大 scheduler、UI 和自动 shadow 接线。

## 1. 事实、判断与反例

### 1.1 已由当前证据支持的事实

- 2026-08-26 的同批重放先后暴露了 stale `scheduler_iofast` 数据卷、CandidateGeneration 层与 LGBM selector 层误比、score-return blend 分叉、PIT 标签成熟边界、execution-history gate 和缺失 lineage 等问题。
- 修复后 CandidateGeneration 已大体同源，但 Layer-2 Top20 仍无法从旧正式历史逐项重建；旧正式历史缺少完整价格/特征输入内容身份。
- 当前 selector replay 已具有 generation marker、冻结只读数据视图、reader lease、内容身份、运行前后复核、fingerprinted staging 和完成后发布等机制。
- 当前 production-aligned replay 的 request fingerprint 已绑定日期轴、selector/RL 内容身份和账户 seed 摘要，但尚未完整绑定费用、执行市场快照、生成计划内容和逐轨账户身份。
- 当前 rolling research account 的 epoch 仍使用 `research_formal_current_<day>`；resume 主要核对路径、现金、净值和 epoch，无法可靠拒绝 F/R/A 错轨或“现金净值相同但持仓/席位状态不同”的 seed。
- 当前两日 F/R/A fixture 证明不同目录会产生不同持仓，但没有证明共享根、错轨、旧 v1 seed、正式账户根或链接绕过一定失败。

### 1.2 需要纠正的过度结论

- 不能把“35 天全部没有进展”归因于单一代码缺陷。旧证据不足、研究边界反复变化和过早解释短窗结果也共同消耗了时间。
- 不能要求 replay 与旧正式历史 Top20 永久逐项一致。旧历史没有保存充分内容身份时，这个目标不可证明；正确做法是停止归因并转向新证据。
- 不能因为 selector T1 已完成，就宣称收益评价或 F/R/A 地基全部完成。
- 不能把身份完整性升级为正式每日交易硬门。它只阻断研究归因、训练晋级和 AI 收益宣称，不阻断每日正式计划。

### 1.3 必须覆盖的反例

- 同一路径、同一版本名，但文件内容不同。
- 同一 selector 和 RL，使用不同容器数据 generation。
- 同一 26/25 日窗口，费用、滑点或 T+1 执行语义不同。
- F/R/A 从同一 seed 起跑后错误共享账户根，第二日 RAW 读取其他轨持仓。
- seed 现金和总资产相同，但持仓、席位现金或 purchase lots 不同。
- 路径看似在研究目录，解析 symlink/junction 后落入正式 `runtime_data/accounting`。
- 旧产物缺 identity，却因目录非空或 `status=completed` 被当成可复用证据。
- 运行开始后输入发生变化，半成品仍被发布为完整快照。

## 2. 工作原则与长期规则

### R1：先定义研究主张，再决定需要什么身份

身份强度按主张分层，不建立全仓统一身份平台：

- 只复用 canonical selector snapshot 做下游比较：需要 T1 canonical 内容身份。
- 解释 selector 内部因果：额外需要 T2 actual-read manifest；缺失时只能 `DO_NOT_ATTRIBUTE`。
- 比较收益、回撤或晋级：还需要执行、账户和计划身份；缺一项就不能宣称可比。

### R2：身份必须在计算前冻结

request identity 和 fingerprint 必须在昂贵重放、训练或 AI 调用前生成。报告结束后补字段不能把一次未绑定运行变成可信证据。

### R3：内容身份优先于路径、版本名和修改时间

路径和版本用于定位，内容摘要用于证明。会影响结果的配置、模型、数据 generation、账户 seed 和执行契约必须绑定内容或稳定语义摘要；不得用“文件名相同”代替同源。

### R4：共享实验条件与合法 lane 差异分开记录

F/R/A 必须共享 decision clock、候选事实、selector/RL serving 身份、费用和执行语义；每轨必须独立绑定自身 account/state 和计划内容。账户、目标和动作的分叉是实验对象，不是身份错误。

### R5：生产者统一，消费者不猜别名

正式与研究复用同一个业务生产者或纯 resolver。不同边界可使用不同字段名，但归一化只能在一个明确入口完成；业务层禁止散落 fallback、plain key/前缀键猜测和复制算法。

### R6：冻结、租约、staging、发布构成一个原子闭环

读取冻结 generation 时，reader lease 必须覆盖配置解析、运行、运行后复核和发布。运行中变化、缺日、任一席失败或身份不一致时，只保留失败回执，不发布部分完成产物。

### R7：旧历史不可修复时停止解释，不回写历史

缺少足够 identity 的旧正式/研究产物保留审计价值，但固定为 legacy / `DO_NOT_ATTRIBUTE`。禁止用当前文件补写旧摘要、用重放结果覆盖旧正式 history，或无限追加核验企图证明不可证明的事实。

### R8：问题只在所属层阻断

- T1 失败：阻断 selector 同源复用及其下游研究。
- T2 selector actual-read 缺失：只阻断 selector 内部因果归因。
- 执行/账户身份失败：阻断收益、回撤、晋级和 F/R/A 比较。
- 上述失败均不阻断每日正式计划，除非正式链自身已有独立安全错误。

### R9：一次验收后按 fingerprint 复用

同 fingerprint 完成且产物集合摘要一致时直接复用。只有代码、输入、配置、模型、窗口或执行契约发生变化才产生新 fingerprint；禁止因为“不放心”对同一不可变证据重复跑六种近义核验。

### R10：不以治理名义扩建平台

复用现有 selector replay、production-aligned replay、AccountLedger、AccountSnapshotService 和 named-seat 执行语义。不得新建第二套账本、收益算法、数据目录体系或通用 lineage 平台。

## 3. 目标结构

```text
冻结数据 generation + selector/RL/config 内容身份
                    |
                    v
        canonical selector snapshot (T1)
                    |
          +---------+---------+
          |                   |
   selector 因果归因       收益/F-R-A 比较
   需要 actual-read       需要 execution package
   manifest (按需)        + lane account identity
          |                   |
          v                   v
   DO_NOT_ATTRIBUTE     immutable result package
   或可归因结论          + qualification verdict
```

这里只增加“完整身份后才允许对应主张”的边界，不增加新的研究审批流。资格判断应由代码和测试自动给出；用户只对高风险发布或正式接线作决策。

## 4. 当前状态与差距

| 工作项 | 当前状态 | 结论 |
| --- | --- | --- |
| 冻结 `trad_data` generation、schema readiness | 已完成 | 保留；不重复建设 |
| `research_iofast` 只读卷与 reader lease | 已完成 | 保留；正式长重放统一使用 |
| selector/config/model/runtime 内容身份 | 已完成 | T1 可作为 canonical snapshot 资格 |
| staging 后发布、resume fingerprint 保护 | 已完成 | 保留；补完整产物集合摘要即可 |
| execution-history gate 单一实现 | 基本完成 | scheduler/replay 已复用 `stock_selection_service`，补消费者回归后关闭 |
| 旧正式 selector 历史逐项复现 | 不可完成 | 明确 legacy / `DO_NOT_ATTRIBUTE`，不再投入 |
| production replay 执行身份 | 部分完成 | named-seat 已输出费用、执行规则、市场快照和计划集合 identity；request 级预绑定与跨轨共享快照资格仍待闭合 |
| F/R/A 逐轨连续账户身份 | 已完成定向验收 | lane、seed digest、正式根/链接保护、错轨和旧 v1 拒绝已落地 |
| 两日 F/R/A 反例 fixture | 部分完成 | 已证明账户分叉、共享根/错轨/正式根/旧 seed 拒绝；跨轨标准计划与共享执行快照仍待补 |
| 20/60 日前瞻收益证据 | 尚不存在 | 只能在 T2 和 AI 自动 shadow 后积累 |

## 5. 分阶段实施

### T0：冻结错误主张与当前工作面

1. 暂停新增 RL 长训、selector 调参和 AI scheduler/UI 自动接线。
2. 保留当前未接线的 AI P0/P1 代码和契约，不回退用户已有改动；不继续扩功能。
3. 把 `fix-jh-1.md` 的地基状态改为“T1 已完成，T2 待闭合”，避免新人误判。
4. 把旧缺身份产物统一按既有读板解释为 `DO_NOT_ATTRIBUTE`，不新增第二张清单。

验收：文档不再宣称全链完成；没有训练、registry、正式计划或账户写入。

### T1：验收 selector replay 输入身份

只验收现有实现，不继续添加字段：

1. generation 覆盖请求窗口，核心数据族和 schema ready。
2. formal-current 只在 `research_iofast` 冻结视图构造 identity。
3. identity 绑定 selector、四席模型、CandidateGeneration、MarketEnv 和 score-return runtime 输入内容。
4. reader lease 覆盖前置检查、重放、后置检查和 staging 发布。
5. 不同 fingerprint 不能 resume/overwrite 同一非空研究根；失败不得发布部分四席快照。

验收：现有 focused tests 全绿；同 fingerprint 幂等复用，任一内容变化产生新 fingerprint 或 fail-closed。T1 通过后不再以“再核 selector 一遍”为默认下一步。

### T2：闭合收益回放执行身份

在现有 `production_aligned_replay` 内完成，不新建 replay：

1. request identity 绑定同一 26/25 日轴、费用/滑点、named-seat T+1 open 执行版本、次日价格/涨跌停/停牌内容摘要和有效计划集合摘要。
2. 账户 timeline 增加显式 `lane_id`；F/R/A 使用 `F`、`R`、`A`，其他研究可使用非空稳定 lane。
3. seed digest 至少覆盖日期、现金/净值、全局持仓、四席持仓、席位现金/冻结/可部署资金、purchase lots 和源 epoch/events 身份；不得把路径或说明文字混入状态摘要。
4. epoch 同时写入 `lane_id`、`seed_state_digest`、`research_only=true`；resume 必须核对 source v2、lane、seed digest、epoch、初始状态和 seats。
5. 三个账户公开入口都拒绝正式 `runtime_data/accounting` 本身、其子目录及解析后落入正式根的 symlink/junction。
6. 旧 v1 rolling seed 不静默兼容；使用新研究根重建，旧根保留审计或按既有清理授权单独处理。

验收：同 lane+同 seed 幂等；F 根不能以 R/A 读取或 resume；seed 持仓变化必改 digest；正式根和链接绕过均失败；成交、T+1、席位所有权和 append 幂等测试继续通过。

### T3：可比性 fixture 与资格输出

1. 扩充现有两日 F/R/A fixture，不新建完整回测平台。
2. 第一天从同一 seed 合法分叉；第二天 RAW 分别读取本轨账户。
3. 三轨计划使用同一标准计划投影和同一执行函数；F 的总账户仓位与 R/A 的席位内仓位在比较前统一单位。
4. 资格输出只给 `comparable / not_comparable + reasons`，不新增赚钱硬门。

验收：改变任一共享条件必须使资格失败；只改变 lane 决策/账户状态仍保持实验可比较；测试不得读取或写入正式账户。

### T4：清理与恢复 AI 主线

1. 删除仅在消费者清零、Git 状态和回滚方式已确认的失败临时产物；保留能解释历史误判的最小回执。
2. 修正 `fix-jh-1.md` 的 Phase 0/1/2 顺序：T2 先通过，真实 AI 调用和自动 shadow 后续恢复。
3. 不修改 `AGENTS.md`。现有数据先行、反脑裂、反臃肿和反停滞规则已足够；本次问题是执行和代码护栏未闭合，不是再加原则能解决。

验收：T1/T2/T3 全绿后，`fix-xu` 状态改为完成；AI 主线只从 canonical snapshot 和逐轨账户边界读取，不重新实现身份或账本。

## 6. 文件影响面

### 直接影响

- `zservices/trading/stock_selection_snapshot_replay_service.py`：T1 身份、租约、staging；当前以验收为主。
- `zservices/trading/stock_selection_service.py`：共享 execution-history gate；不再复制。
- `zservices/trading/production_aligned_replay_service.py`：T2 request/执行/计划身份与 lane 参数传递。
- `zservices/trading/production_aligned_replay_account_timeline.py`：逐轨账户身份、seed digest、正式根保护。
- 对应 focused tests 和现有 F/R/A 两日 fixture。
- `docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/repo_entrypoints.md`：只在真实行为落地时同步既有小节。
- `fix-jh-1.md`：只修前置状态和实施顺序，不重写 AI 方案。

### 明确不受影响

- 正式 selector/RL registry、训练目标、reward、action 和 serving。
- Team Gate、PositionSizing、正式计划 writer、订单、资金和正式账户账本。
- `trading_system` 项目、no-event-message / Polymarket 边界。
- UI 和 scheduler 的 AI 自动接线；T2 完成前保持暂停。

## 7. 验证、回滚与完成定义

### Docker 验证

- `Docker/app`：selector replay identity focused pytest。
- `Docker/app`：production replay、rolling account 和 F/R/A fixture focused pytest。
- `Docker/app`：改动 Python 文件 Ruff；涉及接口边界时执行定向 mypy。
- 宿主机只执行 `git diff --check` 和静态差异检查，不把宿主测试当正式验收。

### 回滚

- 文档：回退 `fix-xu-1.md` 和 `fix-jh-1.md` 的本轮差异。
- 代码：按 T1/T2 文件边界逐批回退；新 lane v2 研究根不迁移到 v1。
- runtime：本方案不写正式状态；测试仅使用 tmp/test root。任何真实研究重放必须另行预告运行窗口、容器、时长和产物根。

### 完成定义

以下条件必须同时满足，才允许宣称地基完成：

1. T1 selector replay 输入身份定向测试全绿。
2. T2 账户 lane、seed digest、执行/费用/市场/计划身份定向测试全绿。
3. 两日 F/R/A 反例 fixture 证明分叉与隔离，不只证明 happy path。
4. 旧缺身份历史保持 `DO_NOT_ATTRIBUTE`，没有被回写成新证据。
5. 正式计划、registry、账户和 latest/history/manifest 无变化。
6. `fix-jh` 不再自行实现第二套 identity、replay、账本或收益算法。

## 8. 最终工作顺序

推荐顺序固定为：

1. 完成本方案 T1 验收和 T2/T3 最小代码闭环。
2. 修正 `fix-jh` 状态并冻结一个 AI `policy_version`。
3. 先跑一个真实日的 no-write A 目标，再接自动 shadow。
4. 从同日起跑 F/R/A，积累前瞻 20/60 日证据。
5. 只有新证据指出 selector、RL 或 AI 的具体瓶颈，才启动单变量优化。

这会让项目先拥有“不会因数据身份变化而推翻结论”的最小地基，再利用 AI 做业务判断。它不会保证模型盈利，但能确保后续的盈利、回撤和归因结论值得相信，也能在某条路线无效时及时停止，而不是继续重复核验。
