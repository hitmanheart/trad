# 文件路径：docs/archive/fix-menv-2-archive.md
# 文件名：fix-menv-2-archive.md
# 文件职责：压缩归档 MarketEnv / SectorEnv 状态路线停止后，转向“原始准确事实喂给 RL”的新路线结论、已完成结果、防回流边界与少量后续待办。

# fix-menv-2-archive：RL Raw Facts 路线归档版

## 结论小结（北京时间 2026-05-17 18:31）

- 本文件已压缩为归档版，不再承担长流程执行计划职责。
- MarketEnv / SectorEnv 旧“状态分类/分层解释”主线已经停止；当前保留的正式方向是：把更可追溯的 raw facts 喂给 RL，而不是继续强化硬标签和阶段标签。
- `v10 / v10.1 / v10.2` 相关 observation 路线、上游数据接入、防回流测试和主读法降级工作已完成到可归档状态。
- 当前唯一值得长期保留的未完成项是：`sector 状态码安全退役`，但应按单点消费者小批次治理，不适合现在整组大删。

## 1. 为什么切路线

- 旧路线的问题不是“解释不够多”，而是状态结论本身不够可靠。
- 继续把噪声包装成更像答案的市场状态、板块阶段，只会把错误中间层继续喂给 RL、UI 和人工读板。
- 因此正式方向改为：
  - 保留原始指数事实、市场广度、板块行情、资金流、成分数量、组合/执行事实；
  - 保留概率分布、top1 强度、top2 margin、entropy 这类连续不确定性事实；
  - 停止把硬标签、五轴 candidate、板块阶段标签当作正式输入主链。

## 2. 当前归档后的有效结论

- RL 环境输入主线：
  - 继续走 raw facts to RL；
  - 不恢复旧状态分类为正式 observation、reward、action、label、serving、订单、仓位、Team Gate 或 selector registry 输入。
- observation 方向：
  - `v9` 保留兼容/回退价值；
  - `v10 / v10.1 / v10.2` 这条线的核心结论已沉淀，不再需要继续在本文件保留分阶段施工细节。
- UI 主读法：
  - 已降级旧 `market_environment / trend / risk / sector level / resonance level / trend phase` 的主标题角色；
  - 主读法应以 facts-only 口径展示概率、广度、不确定性和板块连续事实。
- 市场广度与 raw index facts：
  - 已经明确走 facts-only 注入边界；
  - 不允许 silent fallback 到“最新快照冒充历史序列”。

## 3. 当前仍有效的防回流边界

- 禁止恢复以下内容为正式 RL 主链输入：
  - `MarketStateLayeredShadow`
  - 趋势 override
  - 五轴 candidate 状态字段
  - `sector_heat_level_code`
  - `sector_heat_resonance_level_code`
  - `sector_heat_trend_phase_code`
  - 其他同类“规则状态答案”
- 概率分布和连续事实可以保留，但不能重新包装成人工状态答案。
- UI、诊断、历史解释层如果继续展示旧字段，必须明确是 `history-only / diagnostics-only`，不得重新形成交易暗示。

## 4. 已完成的关键工作

- 路线切换结论已定：停止继续强化旧状态分类主线。
- v10 observation 契约与注入层改造已完成到归档状态。
- `raw market facts` 与相关 reader / join 改造已完成。
- `raw breadth` 的事实边界与显式 deferred 策略已明确并落地到对应版本治理。
- `sector_heat_resonance_score` 已明确为“连续事实候选”，不是阶段标签回流入口。
- UI 主读法和系统摘要已完成 facts-only 降级。
- 防回流测试、契约说明、README / `PROJECT_CONTRACTS` 对齐已完成。

## 5. 仍需保留但不宜立刻大删的内容

- `sector` 状态码目前**没有整组可立即安全删除的确定性**。
- 原因不是方向反复，而是仍有残留消费者或兼容层：
  - 历史兼容特征 builder；
  - LGBM/选股链兼容读取；
  - RL observation 历史兼容 profile，以及当前 formal `sector13` 契约仍显式保留该字段；
  - validation / semantic report；
  - history-only 诊断展示；
  - 对应测试与契约护栏。
- 因此当前正确做法是：
  - 先维持“正式主链不消费”；
  - 代码退役后续按单消费者、小批次、可验证方式推进；
  - 不在本轮为了清关键词而做整组删除。

## 6. 唯一保留待办

### 6.1 `sector 状态码安全退役`

- 性质：长期小批次降复杂度治理。
- 当前目标：
  - 继续确认哪些消费者只是历史解释、哪些还有兼容价值、哪些已纯冗余。
- 推荐方式：
  - 每次只退役一类消费者；
  - 先做引用审计，再做小改，再跑对应 Docker 验证；
  - 不做“一次删干净”的大扫除。
- 2026-05-17 RL 审计补充结论：
  - `sector_heat_level_code` 已退出新 raw-sector 候选链与部分只读/测试输出；
  - 但 RL formal `sector13` observation 仍包含它，历史 `v5 / v7 / market4 probe` profile 也仍依赖兼容开关；
  - 因此下一步不应直接改 `D1_SECTOR_FEATURE_NAMES`，而应继续按“只读输出/测试夹具/历史兼容链”小批次收口。
- 2026-05-17 只读聚合/UI 收口补充结论：
  - `stable_env_shadow_summary`、`weekly_governance_review`、`trading_plan_brief`、`weekly_s1_s3_readonly_probe` 与交易计划页当前正式读法，已基本收敛到只读 `sector_heat_resonance_score` 连续分；
  - 本轮已清理这条链上的多余测试夹具与冗余提示词，稳定摘要/UI 展示默认不再透传 `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code`；
  - 因此这条只读展示链可以阶段性停止，不需要继续为清关键词而深挖。
- 2026-05-17 当前剩余消费者分层：
  - `正式/兼容生产者`：
    - `zservices/sector/sector_feature_provider.py`
  - `RL 历史兼容与 formal 契约`：
    - `strategies/ai_traders/trader_stable_observation.py`
    - `tests/unit/zservices/training/test_rl_training_env_enable_fundamental.py`
  - `LGBM/选股历史兼容链`：
    - `share/utils/stock_selection_feature_builders.py`
    - `strategies/stock_selector_lgbm_ranker.py`
    - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
    - 对应 v5/history-only 测试与 supply registry
  - `validation / semantic report / history-only 诊断`：
    - `zservices/sector/sector_validation_service.py`
    - `zservices/market_env/validation_report_semantic.py`
    - 少量 contract / diagnostic-only 测试
- 推荐下一批顺序：
  - 第一优先：继续审 `validation_report_semantic.py` 这一类只读诊断输出，优先找能像 `sector_validation` 一样安全收掉的旧状态字段透传；
  - 第二优先：LGBM history-only 兼容链，继续按 `v7 -> v5/v6 history-only` 的顺序处理；
  - 最后再碰：`SectorFeatureProvider` 生产者与 RL formal `sector13` 契约，这两层当前都不适合为了减关键词而硬删。
- 2026-05-17 LGBM history-only 收口补充结论：
  - `v7` candidate 链已完成当前可做的小收口：candidate 输出和对应测试样例默认不再携带 `sector_heat_level_code`；
  - `tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py` 这类 `v5` history-only 测试夹具中的冗余 `sector_heat_level_code` 样例，已完成一轮减噪清理；
  - 但继续往下到 `share/utils/stock_selection_feature_builders.py` / `test_stock_selection_feature_builders.py` 时，已碰到 `v5/v6` history-only 真实兼容语义：实现当前确实仍会保留 `sector_heat_level_code`，不再属于“只删测试噪音”的低风险边界。
- 因此对 LGBM history-only 的当前建议：
  - 暂停继续为了清关键词而修改 `v5/v6` 兼容实现；
  - 后续若要再动，必须把它当作兼容语义调整单独评审，而不是延续本轮的轻量减噪手法。
- 完成标准：
  - 不影响正式 RL、选股、诊断、UI、报告和契约护栏；
  - 删除后没有形成第二套兼容补丁或隐式回流。

## 7. 与 `docs/archive/fix-menv-1-archive.md` 的关系

- `docs/archive/fix-menv-1-archive.md`：
  - 只解释旧路线为什么停止；
  - 保留停止证据和防回流护栏；
  - 当前不建议移动或删除。
- `docs/archive/fix-menv-2-archive.md`：
  - 记录新路线最终结论、已完成结果、边界和少量长期待办；
  - 现在也已归档，不再继续扩写成长流程文档。

## 8. 后续进入点

- 若以后继续做 MarketEnv / SectorEnv 治理：
  - 先看 `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md`；
  - 再按实际消费者进入相关模块；
  - 不再把 `docs/archive/fix-menv-2-archive.md` 当执行计划使用。
