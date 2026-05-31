# 文件路径：fix-rl-5.md
# 文件名：fix-rl-5.md
# 文件职责：记录“指数 30 分钟低维事实特征是否值得进入 RL 候选 observation”的隔离研究方案、边界、阶段、验证与收口规则。

# 指数 30 分钟低维市场事实接入 RL 候选 observation 方案

## 0. 文档边界

- 本文档是 `INDEX_MINUTE_30M` 后续是否进入 RL 候选 observation 的专项方案。
- 本文档不替代：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - `docs/archive/fix-zhishu-1-archive.md`
- `docs/archive/fix-zhishu-1-archive.md` 负责保留“30 分钟指数数据如何接入、更新、只读消费”的历史实施收口信息。
- 本文档负责“这些数据是否值得变成 RL 候选输入，以及如何低风险验证”。
- 未通过本方案验证前：
  - 不得修改正式 RL observation；
  - 不得修改 reward / action / training label；
  - 不得修改正式 serving；
  - 不得写正式 `latest/history/manifest`；
  - 不得直接影响正式交易计划、订单、仓位、资金、Team Gate。

## 0.1 新人速读

- 先读顺序：
  - `DESIGN.md`
  - `AGENTS.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/archive/fix-zhishu-1-archive.md`
  - 本文档
- 当前已确认事实：
  - 指数 30 分钟数据已落地，数据类型为 `DataType.INDEX_MINUTE_30M`。
  - 当前 4 个固定指数为：
    - `000300.SH`
    - `000905.SH`
    - `000852.SH`
    - `399006.SZ`
  - 当前真实只读消费者只有：
    - `zservices/market_env/market_index_risk_facts_service.py`
    - `zservices/market_env/validation_report_service.py`
  - 当前允许的附加只读消费者边界还包括：
    - `validation_report_multi_index_axis`
    - `daily_facts_runtime` 的 shadow / facts-only 附加路径
  - 当前正式契约明确禁止它进入：
    - RL observation
    - reward
    - action
    - training label
    - serving
- 当前方案目标不是“强行接入”。
- 当前方案目标是：
  - 先验证这些低维市场事实是否真能提升 RL 的赚钱相关能力；
  - 能证明再另起正式接线；
  - 不能证明就归档停线，不留下半接线状态。

## 1. 结论

- 推荐单独新建 `fix-rl-5.md`，不继续把 RL 候选研究混入 30 分钟指数数据接入归档线。
- 原因：
  - `fix-zhishu-1` 这条线负责数据基础设施闭环；
  - 本文档是 RL 候选 observation 研究方案；
  - 两者目标、边界、验收、停止条件都不同。
- 当前 RL 输入确实已经有分类，不是一个无结构大向量。
- 本次准备研究的新数据，属于：
  - `大指数市场环境类数据`
  - 更具体说是：`market_env` 下的候选日内结构事实子类
  - 不是个股 alpha 特征
  - 不是板块事实
  - 不是 reward / label
- 推荐优先走“高置信稀疏事实”路线，不推荐直接把原始 30 分钟序列或普通连续聚合值喂给 RL。

## 2. 当前项目事实

### 2.1 30 分钟指数数据现状

- 数据路径：
  - `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`
- 当前固定 universe：
  - `000300.SH`
  - `000905.SH`
  - `000852.SH`
  - `399006.SZ`
- 当前关键只读字段来源：
  - `zservices/market_env/market_index_risk_facts_service.py`
- 当前已退役的 30 分钟连续日内事实包括：
  - `session_return_30m`
  - `late_session_return_30m`
  - `afternoon_return_30m`
  - `intraday_max_drawdown_30m`
  - `close_location_30m`
- 当前验证层曾衍生、现已退役：
  - `cyb_vs_hs300_late_return_spread`
- 退役原因：
  - 基于本地历史数据 `2023-05-23` 至 `2026-05-21` 的只读统计，这些连续值对次日风险、5 日继续回撤的 precision 不足或样本稳定性不足；
  - `late_session_return_30m / afternoon_return_30m / close_location_30m` 与当日行情结构高度重叠，容易让后续研究采矿；
  - `intraday_max_drawdown_30m` 单独作为连续值不够稳定，只允许未来在极端阈值下形成稀疏 binary flag；
  - 因此不再计算、存储或展示这些连续值，只保留数据完整性状态与退役说明。

### 2.2 当前 RL observation 现状

- 当前统一正式 observation：
  - `d1_observation_v10_3_raw_env_sector_facts`
- 当前已存在 candidate observation：
  - `d1_observation_v10_raw_env_facts`
  - `d1_observation_v10_1_raw_env_facts`
  - `d1_observation_v10_2_raw_env_sector_raw`
- 当前 lifecycle：
  - `formal`：`d1_observation_v10_3_raw_env_sector_facts`
  - `candidate`：`v10 / v10.1 / v10.2`
- 当前 observation freeze 约束：
  - 除非高必要性 + 高业务价值 + 不替 RL 决策，否则不默认继续加维度。

### 2.3 当前 RL 输入分类

- 从 `zservices/training/rl_training_runtime_observation.py` 的 observation contract 看，当前 RL 输入有明确分类。
- 主要分类为：
  - `market_env`：市场环境类输入
  - `sector`：板块环境类输入
  - `stock_behavior`：个股行为统计类输入
  - `cyq`：筹码类输入
  - `seat_position_context`：席位级持仓上下文
  - `seat_summary`：席位级汇总状态
- 其中本方案新增候选，应该归到：
  - `market_env` 大类
  - 更细可记为：`market_env_intraday_index_facts_candidate`

## 3. 业务目标

- 验证以下问题：
  - 指数 30 分钟低维事实，是否能帮助 RL 更好理解“当天市场强弱结构”和“最近几天的风险演变”。
  - 这种理解能否转化为更好的交易结果，而不只是更好看解释。
- 重点关注的真实业务收益：
  - 弱市少犯错；
  - 尾盘转弱后次日少做错误暴露；
  - 成长/小盘退潮阶段少做错误追击；
  - 风险切换阶段更少误加仓；
  - 在不明显恶化换手和成本的前提下，提升收益质量或降低回撤。

## 4. 不做什么

- 不直接把原始 30 分钟序列塞进 observation。
- 不把 `INDEX_MINUTE_30M` 直接接到正式 RL observation。
- 不修改正式 observation schema 常量。
- 不修改正式 serving 默认输入。
- 不修改 reward。
- 不修改 action。
- 不修改 training label。
- 不新增第二套 RL 主链。
- 不把 research-only 结论包装成正式赚钱结论。
- 不为了“看起来完整”新增长期无消费者字段。

## 5. 为什么优先高置信稀疏事实，不直接喂原始 30 分钟序列或普通连续值

- 当前项目是收盘后日级决策，不是盘中高频决策。
- 直接喂原始 30 分钟序列的主要问题：
  - 维度膨胀快；
  - 样本有效密度更低；
  - 更容易过拟合局部行情形态；
  - observation freeze 风险更高；
  - 训练、serving、manifest、回滚复杂度明显上升。
- 高置信稀疏事实更适合当前项目，因为它：
  - 与日级决策粒度一致；
  - 便于解释；
  - 便于离线消融；
  - 便于 fail-fast 回滚；
  - 更符合现有 `market_env raw facts` 的输入哲学。
- 普通连续聚合值当前不适合继续保留，因为它：
  - 历史 precision 不足，不能证明是高置信输入；
  - 覆盖更高但噪音也更高，不符合“宁可少抓，也要准确”的目标；
  - 容易在 RL 或研究里被反复调阈值采矿；
  - 会增加 observation 维度、schema 维护和误接入风险。

## 6. 候选特征范围

### 6.1 第一批最小候选特征

- 推荐第一批只保留一个候选方向：
  - `index_30m_facts_intraday_panic_flush_rebound_candidate_flag`
- 含义：
  - 创业板 / 中证1000 出现极端日内恐慌下杀后，未来 5 日 broad 指数修复概率明显高于平时。
- 允许输出形态：
  - `flag`：是否触发；
  - `confidence`：基于冻结阈值回测得到的命中率口径；
  - `coverage`：历史触发覆盖率；
  - `sample_count`：触发样本数；
  - `threshold_version`：阈值版本。
- 不允许输出形态：
  - 连续的尾盘收益、午后收益、日内回撤、收盘位置；
  - 手工调参后的多阈值打分；
  - 买入、仓位、订单或 Team Gate 暗示字段。

### 6.2 第二层滚动聚合候选

- 当前不开放第二层滚动聚合候选。
- 只有 `index_30m_facts_intraday_panic_flush_rebound_candidate_flag` 通过固定阈值跨期验证后，才允许重新讨论是否需要滚动统计。

### 6.3 当前不推荐纳入

- 不推荐纳入原始每根 30 分钟 OHLCV 序列。
- 不推荐纳入个股级 30 分钟特征。
- 不推荐纳入人工状态码。
- 不推荐纳入未来函数衍生统计。
- 不推荐纳入 `late_session_return_30m / afternoon_return_30m / close_location_30m` 连续值。
- 不推荐纳入普通阈值下的 `intraday_max_drawdown_30m` 连续值。
- 不推荐纳入 `cyb_vs_hs300_late_return_spread` 连续值。

### 6.4 本地历史验证结论

- 数据来源：
  - `trad_data/unified/raw/index/minute_30m`
  - `trad_data/unified/raw/index/daily`
- 覆盖范围：
  - `2023-05-23` 至 `2026-05-21`
  - 样本约 720 个交易日
  - 4 个指数每日 9 根 30 分钟 bar
- 普通连续事实结论：
  - 尾盘弱、午后弱、低收盘位置对次日风险 precision 不够高；
  - 连续日内回撤单独使用不稳定；
  - 普通连续事实不满足高置信、低噪音要求，因此退役。
- 极端恐慌修复候选结论：
  - 全样本极端恐慌规则对 `broad_5d_rebound_ge_2pct` 有较高 precision，但覆盖率约 `2%-3%`，recall 低；
  - 用 `2023-2024` 冻结阈值、`2025-2026` 样本外复核时，测试期触发次数只有 `2-3` 次，不足以证明稳定；
  - 当前只能保留为待验证方向，不得实现为正式或 research-only 稳定导出字段。
- 固定阈值复核摘要：
  - `panic_flush_cyb_q03_csi1000_q05`：全样本 `7/12`，precision `0.583`，低于 `0.60`；
  - `panic_flush_mean_q03`：全样本 `10/15`，precision `0.667`，但训练期 `7/12`，precision `0.583`；
  - `small_spread_q02_csi1000_dd_q10`：全样本 `7/9`，precision `0.778`，但样本数低于最小 `10`。
- 停止条件：
  - precision 低于 `0.60` 不喂；
  - 触发样本少于 `10` 不喂；
  - 样本外触发少于 `10` 不宣称稳定；
  - 若只解释当天行情，不进入 RL；
  - 若需要反复调阈值才有效，视为采矿，停止推进。

## 7. 数据分类与命名建议

- 业务归类：
  - `大指数市场环境类数据`
- observation 归类建议：
  - `market_env`
- feature set 内部命名建议：
  - `market_env_intraday_index_facts_candidate_v1`
- 候选导出字段命名建议：
  - 统一使用 `index_30m_facts_` 前缀。
  - 不使用 `buy_signal / position_cap / team_gate_decision` 等易被误读为正式执行信号的命名。
- 文档中统一人话解释：
  - 这组特征回答的是“今天市场在日内怎么走完，以及这种走法对明天风险偏好意味着什么”。

## 8. 阶段设计

## 8.1 P0 现状盘点与防脑裂锁定

- 状态：`已完成`
- 目标：
  - 明确 30 分钟指数数据当前只在 facts-only / validation 使用；
  - 明确 RL 当前正式 observation 与 candidate observation 边界；
  - 明确不能直接越过契约接入正式主链。
- 已完成事实：
  - 正式 observation 当前是 `d1_observation_v10_3_raw_env_sector_facts`
  - `INDEX_MINUTE_30M` 当前契约禁止进入 RL 主链
  - 当前 30 分钟数据已有只读事实生产者与验证消费者

## 8.2 P1 候选 observation 设计草案

- 状态：`已完成（本文档首版已落地）`
- 目标：
  - 只定义候选输入设计，不改正式 observation。
- 工作项：
  - 定义第一批最小候选特征集合。
  - 明确这些特征归属 `market_env` 大类。
  - 明确 `feature_set_id` 候选命名。
  - 明确不改变 reward / action / label。
  - 明确训练、serving、plan export 全部保持 research-only。
- 验收：
  - 有清晰候选特征表；
  - 有明确消费者边界；
  - 有失败回退读法；
  - 新人不会误以为已经进入正式 observation。

## 8.3 P2 候选特征导出与隔离契约

- 状态：`待执行`
- 目标：
  - 用最小代码把候选特征导出成 research-only 输入，不碰正式 observation 常量。
- 工作项：
  - 复用现有 `market_index_risk_facts_service` 或相邻只读链路生成候选日级事实快照。
  - 产物只允许落 research-only / tmp 路径。
  - 候选导出字段统一使用 `index_30m_facts_` 前缀，避免和正式执行字段混名。
  - 保留来源日期、来源 symbol、覆盖率、缺失说明。
  - 为后续训练脚本提供只读导出入口。
- 同步测试要求：
  - 补最小 contract test，锁定字段名、字段数量、缺失处理和来源元信息。
  - 测试必须防止未来误把该导出接成正式主链。

### 8.3.1 候选导出产物建议路径

- 首轮 research-only 导出建议固定落在：
  - `runtime_data/tmp/rl_intraday_index_facts_candidate/`
- 该路径只允许放：
  - 候选事实快照；
  - compare 输入样本；
  - 字段/覆盖率检查产物。
- 该路径明确禁止：
  - 写正式 `latest/history/manifest`；
  - 写正式 observation cache；
  - 写正式 plan export。
- 建议最小留痕字段：
  - `as_of_date`
  - `feature_set_id`
  - `source_symbols`
  - `coverage_summary`
  - `missing_summary`
  - `generated_at`

## 8.4 P3 隔离训练与离线消融

- 状态：`待执行`
- 目标：
  - 比较“现有 candidate / formal observation”与“加上 30 分钟低维事实”的差异。
- 工作项：
  - 固定 baseline：
    - `d1_observation_v10_3_raw_env_sector_facts`
    - 或必要时用现有 raw-env candidate 做并行对照
  - 构建最小 candidate：
    - baseline + intraday index facts
  - 跑隔离训练，不写正式 registry/current。
  - 输出统一 compare 报告。
- 必看指标：
  - 收益
  - 最大回撤
  - 收益回撤比
  - 换手
  - 费用后表现
  - 弱市误加仓次数
  - 尾盘转弱后次日继续暴露的错误次数
- 禁止：
  - 禁止只看单个收益指标就宣称有效。

### 8.4.1 P3 最小 compare 范围

- 首轮 compare 默认先跑：
  - `stable`
  - `trend`
- 推荐原因：
  - 风格差异足够大，先看日内市场结构事实是否具备普适价值；
  - 能把首轮复杂度压在最小可读范围；
  - 避免一开始扩大成四 trader 全量长跑。
- 首轮 compare 固定要求：
  - 同一窗口；
  - 同一训练/评估口径；
  - baseline 与 candidate 只差 `index_30m_facts_*` 候选输入；
  - 结果按 trader 分开看，不先做混合总分。
- 只有当 `stable + trend` 方向都不明显反对时，才建议扩大到：
  - `opportunistic`
  - `explorer`

## 8.5 P4 结果判读与去留决策

- 状态：`待执行`
- 目标：
  - 决定继续、冻结还是归档。
- 放行条件：
  - 多窗口结果方向不反对；
  - 不只是偶然单窗口改善；
  - 不明显恶化成本、回撤、换手；
  - 业务解释与结果方向一致。
- 冻结条件：
  - 样本不足；
  - 方向经常相反；
  - 收益改善接近噪音；
  - 需要太多复杂度才能维持微弱优势。
- 归档条件：
  - 多轮消融后仍无稳定收益；
  - 只能带来解释价值，不能带来可交易收益价值；
  - 复杂度明显大于收益。

## 8.6 P5 正式接线前置卡

- 状态：`待执行，且只有 P4 通过后才允许启动`
- 目标：
  - 若研究链证明有价值，再另起正式 observation 契约专项。
- 必须补齐：
  - observation schema / `feature_set_id`
  - manifest 留痕
  - serving 契约
  - plan export 契约
  - rollback 设计
  - Docker 契约测试
- 当前明确禁止：
  - 在 P5 前直接碰正式 observation 常量；
  - 在 P5 前直接碰 incumbent registry；
  - 在 P5 前直接碰 serving default。

## 9. 测试与防回归要求

- 本方案后续代码实施时，至少要补以下测试：
  - 候选特征导出 contract test
  - 缺失数据 / 覆盖率处理 test
  - feature count / feature_set_id 留痕 test
  - research-only 输出路径 test
  - 禁止写正式 registry/current 的 guard test
- 若未来进入正式 observation 契约，还必须补：
  - training manifest test
  - serving signature test
  - plan export / live observation contract test
  - rollback test

## 10. 废弃代码与清理纪律

- 当前阶段不删除任何正式 RL 主链代码。
- 当前阶段只允许清理：
  - 明确无引用的 research-only 临时脚本
  - 被新测试覆盖且无消费者的临时导出脚本
- 删除前必须满足：
  - 已确认无正式消费者；
  - 已确认无研究链当前消费者；
  - 已确认有替代入口；
  - 已征得用户确认。
- 若本方案最终失败：
  - 可以归档方案文档；
  - 可以删除对应 research-only 候选脚本与 tmp 产物说明；
  - 不得留下“看起来像会继续接入正式主链”的半成品入口。

## 11. 当前推荐推进顺序

1. 先完成 P1：把候选特征和边界写死。
2. 再做 P2：只做 research-only 特征导出。
3. 再做 P3：隔离训练与离线消融。
4. 再做 P4：判断继续还是停线。
5. 只有 P4 明确通过，才允许另起 P5。

## 12. 当前状态总表

- P0 现状盘点与防脑裂锁定：`已完成`
- P1 候选 observation 设计草案：`已完成（本文档首版）`
- P2 候选特征导出与隔离契约：`未开始`
- P3 隔离训练与离线消融：`未开始`
- P4 结果判读与去留决策：`未开始`
- P5 正式接线前置卡：`冻结，依赖 P4 通过`

## 13. 最终判断标准

- 本方案成功，不是“把字段接进去”。
- 本方案成功，必须至少满足：
  - 有稳定可复现的离线收益证据，或稳定降低明显错误风险；
  - 复杂度没有失控；
  - 没有破坏正式 RL 主链；
  - 能说清谁生产、谁消费、谁回滚、怎么验证。
- 本方案失败，也不是坏事。
- 如果验证后发现它对赚钱能力帮助不大，应明确归档停线，保持项目长期干净。
