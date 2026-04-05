# 文件路径：fix-marketenv-gpt.md
# 文件名：fix-marketenv-gpt.md
# 文件职责：收口 MarketEnv 大盘环境判断验证与准确率提升方案，给后续实现/测试/清理提供单一执行入口，避免脑裂开发。

创建时间：2026-04-05  
当前状态：🟨 Phase 1 已落地最小验证闭环；Phase 2 已完成 `index_core_v4` 候选对照与“训练-推理特征一致性”修复，运行时继续保留 `index_core_v2`  
最高约束：`DESIGN.md > 用户当前指令 > AGENTS.md > 本文档`

---

## 0）结论小结

- 我们想做什么（目标）
  - 给当前项目补上一条 **MarketEnv 判断验证闭环 + 低风险准确率提升主线**，先证明“环境判断有没有用、哪里不准”，再做最值钱的增强。

- 为什么要做（贴近炒股赚钱）
  - 大盘环境判断是选股、交易计划、RL 训练的上游输入。若这层判断失真，系统会在错误盘面下放大错误动作，直接影响收益、回撤和训练方向。

- 做完如何判断有没有用（验收）
  - 至少看 4 件事：
    - 是否能稳定产出周度 `market_env_validation` 报告；
    - 是否能看清“环境标签 vs 后续收益/回撤/转折点”的分层效果；
    - 是否能看清多指数之间是否分歧严重；
    - 在不明显增加系统复杂度的前提下，环境判断对后续交易证据是否更有帮助。

---

## 1）Step 1：需求理解

- 业务目标
  - 先确认当前 `market_env` 判断到底是不是“可解释、可验证、对赚钱有帮助”的输入层能力；
  - 若当前能力存在高性价比改进空间，优先做 **低复杂度 / 高收益** 的增强，而不是直接重做架构；
  - 为后续 AI / 新人保留单一收口文档，避免各自发明第二套环境定义、验证口径或改进路线。

- 影响模块
  - 市场环境判断主链：
    - `zservices/market_env/market_env_judge_service.py`
    - `zservices/market_env/market_env_judge_service_heavy_mixin.py`
    - `zservices/market_env/training_runtime.py`
    - `zservices/market_env/daily_facts_runtime.py`
  - 环境解释/消费层：
    - `zservices/market_env/regime_similarity_service.py`
    - `runtime_data/market_env_daily_facts_last.json`
    - `runtime_data/market_env_regime_similarity_last.json`
  - RL / 调度配置层：
    - `config/training_schedule.json`
    - `README.md`

- 输入输出
  - 输入：本地指数日线 SSOT、当前 active `market_env` 模型、现有日级事实缓存。
  - 输出：
    - 当前正式判断：`market_environment / market_risk_level / market_trend_direction / market_trend_strength / market_volatility_state`
    - 新增目标：`market_env_validation_last.json`（建议）及 history。

- 与长期演化关系
  - 这项工作是 `market_env` 的 **验证/治理层增强**，不是重开“第二交易大脑”；
  - 当前主目标是先补证据闭环，再决定是否扩大模型/特征复杂度。

---

## 2）Step 2：方案对比

### 方案 A：先补验证闭环，再做高性价比增强（推荐）

- 方案定义
  - 保留现有 `market_env` 主链；
  - 先新增只读验证报告，确认当前判断的有效性与薄弱点；
  - 再只做少量高收益增强：多指数覆盖、少量多尺度趋势特征、低置信度治理。

- 为什么推荐
  - 最省心：不需要先推翻当前训练/推理结构；
  - 风险最低：先看清问题，再改模型；
  - 最贴近赚钱：验证直接面向“未来收益/回撤/转折点”，而不是只看文案是否像人眼。

- 代价
  - 需要补一个新的验证产物、对应测试与文档入口；
  - 第一阶段主要是“看清真相”，不会立刻神奇提高收益。

### 方案 B：直接做多尺度投票 / 大改模型（备选）

- 方案定义
  - 直接做 `日线/周线/月线` 三套环境判断，再做加权投票或矛盾状态。

- 不推荐原因
  - 当前没有证据表明“现有主链已经因为缺投票机制而失败”；
  - 复杂度高、维护成本高、容易把环境层做成第二大脑；
  - 可能在没有验证收益前，先引入更多不稳定性。

### 当前结论

- 推荐方案：`方案 A`
- 备选方案：`方案 B`
- 停止条件
  - 若某增强项需要大范围改 observation / 多模块联动 / 重写模型解释链，且没有验证证据支撑，则默认不推进。

---

## 3）Step 3：关键确认点（当前已确认）

- 已确认方向
  - 接纳：
    - 推荐验证方案（长期 K 线语义验证 + 转折点检测 + 下游收益归因）
    - 全部准确率改进建议，但要按“高必要 / 高性价比”筛选后实施
  - 当前优先：
    - 先补验证报告
    - 再补小而强的改进
    - 暂不直接做重型多尺度投票系统

- 本轮不做
  - 不恢复 `accuracy_monitor.py / auto_rollback.py` 为正式主线；
  - 不把 `market_env` 变成买卖建议器；
  - 不新造第二套 regime 定义；
  - 不一开始就把所有“看起来合理”的长周期特征一口气塞满。

---

## 4）Step 4：反脑裂调研

- 检索关键词（不超过 10 个）
  - `market_env`
  - `daily_facts`
  - `regime_similarity`
  - `training_runtime`
  - `current_market_window_days`
  - `label_mapping`
  - `accuracy_monitor`
  - `000001.SH`
  - `000300.SH`
  - `KMeansTransformer`

- 关键命中摘要（不超过 10 条）
  - `zservices/market_env/daily_facts_runtime.py`：当前日级事实按 `lookback_days` 滚动重算，最新正式指针显示为 `120` 天。
  - `zcore/market_env/feature_engineering.py`：当前 12 个正式入模特征主要由 `14/20/26` 日级滚动指标构成。
  - `config/training_schedule.json`：4 个 trader 当前统一 `current_market_window_days=120`。
  - `zservices/market_env/training_runtime.py::_derive_label_mapping`：聚类标签按 `20d` 收益中位数 / `20d` 波动中位数映射成 `TREND_UP / TREND_DOWN / NEUTRAL / HIGH_VOL / LOW_VOL`。
  - `runtime_data/market_env_daily_facts_last.json`：当前最新正式指针只见 `000001.SH`，说明当前事实消费偏单指数视角。
  - `zservices/market_env/regime_similarity_service.py`：当前“今天像历史谁”已复用正式 12 维特征链，不应另造第二套。
  - `zservices/market_env/accuracy_monitor.py`：已明确冻结，不属于当前正式主线。
  - `zcore/market_env/ml_models.py`：当前模型是 `KMeans + Transformer`，不是直接监督未来收益标签的分类器。
  - `fix-marketenv-claude.md`：提出“验证闭环、转折点检测、多尺度特征增强”等方向，值得吸收，但部分表述过于绝对，需要修订。

- 本次结论
  - 类型：`扩展 + 收口`
  - 不是：重写 `market_env` 主链
  - 不是：恢复冻结监控链做正式入口
  - 不是：新建第二套 market regime 体系

---

## 5）对 `fix-marketenv-claude.md` 的吸收与修订

### 5.1 可直接吸收的点

- 要做 **事后验证闭环**
  - 这个判断正确，且优先级高。

- 要做 **转折点捕获验证**
  - 这个判断正确，且对交易业务比“整体平均准确率”更重要。

- 要做 **下游收益归因**
  - 这个判断正确，最贴近“炒股赚钱”。

- 要补 **多尺度趋势特征**
  - 方向正确，但要控制数量，先做最值钱的 4~6 个，不要一口气加满。

### 5.2 需要修订的点

- “是否仅用当日数据？”
  - 原文说法：`不是，但接近`
  - 修订口径：**不是只看当日，但当前正式 12 维特征更多是“滚动窗口后的当日截面快照”，缺少显式多尺度结构特征。**

- “是否有多周/多月趋势参与？”
  - 原文说法：`没有`
  - 修订口径：**已有多周滚动统计参与（例如 14/20/26 天），但没有足够显式的 60/120/250 日长周期趋势结构特征。**

- “accuracy_monitor / auto_rollback 可作为当前能力”
  - 原文倾向：可作为现有主链能力的一部分
  - 修订口径：**这两块当前是冻结残留能力，不应误当成正式验证主线。**

- “回看窗口最长只有 20 天”
  - 原文说法：`最长只有 20 天`
  - 修订口径：**日级事实生成窗口当前是 120 天，但大多数正式入模特征本身主要基于 14/20/26 天滚动统计。**

### 5.3 当前不直接采纳的点

- 多尺度投票机制
  - 先冻结为备选，不进入第一批高性价比项。

- 大规模特征扩容（一次性加很多）
  - 先做少量强特征，避免边际效益下降太快。

---

## 6）现状关键事实（防误判）

### 6.1 当前判断不是“只看当天”

- 证据
  - `runtime_data/market_env_daily_facts_last.json` 当前写明：
    - `lookback_days = 120`
  - `zservices/market_env/daily_facts_runtime.py::build_market_env_daily_facts_frame`
    - 每个交易日都取滚动窗口重算当天环境事实。

- 人话
  - 当前系统不是拿“今天一根 K 线”直接拍脑袋，而是会看前面一段时间再给今天下判断。

### 6.2 当前最大问题不是“没历史”，而是“历史被压缩得太像快照”

- 当前正式 12 维入模特征
  - `rsi`
  - `macd`
  - `bollinger_position`
  - `historical_volatility`
  - `parkinson_volatility`
  - `realized_volatility`
  - `volume_ratio`
  - `volume_trend`
  - `volatility_ratio`
  - `volatility_trend`
  - `volatility_percentile`
  - `price_volume_correlation`

- 人话
  - 它们不是完全没历史，但大多把“过去一段走势”压缩成了“今天的一个统计值”；
  - 这会让系统较难区分：
    - 刚转弱 vs 已跌深
    - 牛市回调 vs 熊市反弹
    - 短期反弹 vs 中长期趋势反转

### 6.3 当前多指数覆盖不足

- 现状
  - 训练 runtime 支持 `index_universe`
  - 但最新正式 `market_env_daily_facts_last.json` 当前仅看到 `000001.SH`

- 后果
  - 在“大票弱、小票强”或“上证一般、中证1000很强”的阶段，单指数判断容易偏。

### 6.4 当前环境标签有解释规则，但还缺正式验证

- 现状
  - 训练时会把 5 个 cluster 映射到：
    - `HIGH_VOLATILITY`
    - `LOW_VOLATILITY`
    - `TREND_UP`
    - `TREND_DOWN`
    - `NEUTRAL`
  - 映射依据是 `20d` 收益 / `20d` 波动中位数。

- 人话
  - 这比随机命名强很多，但还不等于“已经证明这些标签对未来交易最有用”。

---

## 7）分阶段实施方案（含状态）

### Phase 0：方案收口与基线冻结

- 状态：`已完成`

- 工作项
  - `[completed]` 核对当前 `market_env` 主链、缓存、相似盘面链和训练标签解释链
  - `[completed]` 审核 `fix-marketenv-claude.md`，吸收有效项并修正过度绝对表述
  - `[completed]` 形成本总方案文档 `fix-marketenv-gpt.md`

### Phase 1：验证闭环（最高必要 / 最高性价比）

- 状态：`in_progress`
- 目标
  - 先证明当前环境判断“哪里准、哪里不准、哪里没用”。

- 工作项
  - `[completed]` 新增只读验证产物：`runtime_data/market_env_validation_last.json`
  - `[completed]` 新增历史目录：`runtime_data/market_env_validation_history/`
  - `[completed]` 新增构建脚本/服务，默认周度生成验证报告
  - `[completed]` 验证指标至少包括：
    - 长期 K 线语义一致率（proxy，不当最终真理）
    - 转折点捕获率 / 误报率
    - 未来 `5/10/20` 日收益、最大回撤、波动的环境分层效果
    - 标签稳定性（连续天数、翻转率）
    - 低置信度占比与低置信度命中情况
    - 多指数分歧率
  - `[completed]` 明确“真值代理”规则写进文档或代码常量，禁止拍脑袋定义
  - `[completed]` 补最小单元测试与 Docker 定向验证，防止后续代码回归
  - `[completed]` 把 daily workflow 的 `market_env_daily_facts` 默认刷新范围对齐到 4 指数（`000300.SH / 000905.SH / 000001.SH / 000852.SH`）
  - `[completed]` 把 `market_env_validation` 正式接入 `weekly_governance_review_last.json`
  - `[completed]` 给验证报告补齐 `feature_profile / feature_names / model_feature_count / scaler_source / feature_source_version`
  - `[completed]` 补充对应测试：daily workflow / validation report / weekly governance review
  - `[completed]` 评估废弃代码/脚本删除项：本轮无安全可删项，冻结残留模块不硬删
  - `[pending]` UI 先不重做页面，只在现有合适页面加简版摘要入口（后续再决定）

- 为什么先做
  - 复杂度低，收益高；
  - 不改主链业务语义；
  - 能直接告诉我们后续该补“多指数”还是“长周期特征”。

### Phase 2：低风险准确率提升（只做小而强）

- 状态：`in_progress`
- 前置条件
  - 必须先有 Phase 1 报告，明确当前薄弱点。

- 工作项
  - `[completed]` 把正式默认覆盖扩到 4 个主指数：
    - `000001.SH`
    - `000300.SH`
    - `000905.SH`
    - `000852.SH`
  - `[completed]` 在不改架构前提下，新增首批 4~6 个高性价比特征：
    - `ma20_ma60_cross`
    - `ma60_slope_20d`
    - `drawdown_from_60d_high`
    - `rally_from_60d_low`
    - `rsi_5d_change`
    - 当前实施策略：新增候选 profile `index_core_v3`，保留 `index_core_v2` 兼容，不直接复写旧 profile 语义。
  - `[in_progress]` 补“环境持续天数 / 最近切换距离”类派生特征：
  - `[completed]` 补“环境持续天数 / 最近切换距离”类派生特征：
    - `ma20_ma60_persistence_days`
    - `ma20_ma60_cross_recency`
    - 当前实施策略：新增候选 profile `index_core_v4`，保留 `index_core_v2 / index_core_v3` 证据，不复写旧 profile 语义。
  - `[completed]` 让验证报告建议语按当前 feature profile 自适应，避免 `v4` 场景下继续提示“补已经补过的特征”
  - `[completed]` 重新训练并生成新一轮验证报告，与旧模型对比
  - `[completed]` 若新特征没有明显提升验证结果，则回退，不继续堆特征

- 当前结果（2026-04-05）
  - `index_core_v3 / 17维` 候选验证结果：
    - `semantic_agreement_rate_mean = 0.1202`（低于旧版 `0.1518`）
    - `turn_capture_rate_mean = 0.1525`（高于旧版 `0.1361`）
    - `multi_index_divergence_rate_mean = 0.1637`（优于旧版 `0.2030`，越低越一致）
  - 结论：
    - 候选 `v3` 对“转折点捕获 / 多指数一致性”有改善；
    - 但“长期 K 线语义一致率”明显下降，证据不够稳；
    - 因此当前**代码保留 `v3` 能力，但运行时 latest model 回退保留 `index_core_v2`**，不做自动晋升。
  - `index_core_v4 / 19维` 当前目标：
    - 只新增“趋势持续 / 切换新鲜度”两条低复杂度证据；
    - 已完成 `v2 / v3 / v4` Docker 对照；
    - 结果：
      - `semantic_agreement_rate_mean = 0.1162`（低于 `v2=0.1518`，也低于 `v3=0.1202`）
      - `turn_capture_rate_mean = 0.1525`（高于 `v2=0.1361`，与 `v3=0.1525` 持平）
      - `multi_index_divergence_rate_mean = 0.1582`（优于 `v2=0.2030`，略优于 `v3=0.1637`，越低越一致）
    - 当前结论：
    - `v4` 进一步改善了多指数一致性；
    - 但没有挽回长期 K 线语义一致率，且转折点捕获也未明显继续提升；
    - 因此当前**代码保留 `v4` 能力，但运行时 latest model 继续保留 `index_core_v2`**，不做自动晋升。

- 重要更正（2026-04-06）
  - 已确认旧一轮 `V2 / V4` 对照存在高必要实现缺口：
    - `extract_market_features(...)` 的 unified 路径没有完整复用正式模型特征转换；
    - 导致推理侧漏掉：
      - `macd`
      - `bollinger_position`
      - `ma20_ma60_cross`
      - `ma60_slope_20d`
      - `drawdown_from_60d_high`
      - `rally_from_60d_low`
      - `rsi_5d_change`
      - `ma20_ma60_persistence_days`
      - `ma20_ma60_cross_recency`
  - 本轮已修复：
    - unified 路径改为复用正式 `_convert_features_for_model(...)`
    - `_convert_features_for_model(...)` 补齐：
      - `macd <- macd_line`
      - `bollinger_position <- ma_divergence`
  - 已新增回归测试：
    - 同一窗口下，traditional `extract_all_features(...)` 与 unified `extract_market_features(...)` 的 `index_core_v4` 19 维模型特征必须逐项一致
  - 修复后重新对照（Docker 正式口径）：
    - `index_core_v2 / 12维`
      - `semantic_agreement_rate_mean = 0.1521`
      - `turn_capture_rate_mean = 0.0605`
      - `multi_index_divergence_rate_mean = 0.2043`
    - `index_core_v4 / 19维`
      - `semantic_agreement_rate_mean = 0.1396`
      - `turn_capture_rate_mean = 0.0605`
      - `multi_index_divergence_rate_mean = 0.1624`
  - 当前结论更新：
    - 修复特征一致性后，`V4` 不再是“未真正用上特征”的假对照；
    - 在更可信的对照口径下，`V4` 仍未超过 `V2`：
      - 语义一致率更差；
      - 转折点捕获没有改善；
      - 仅多指数一致性更好；
    - 因此当前**仍不晋升 `V4`**，正式 latest model 继续保留 `index_core_v2`。
  - 高必要后续治理：
    - 已确认旧 `low_confidence_threshold=0.55` 与当前 5 类聚类真实概率分布不匹配，几乎会把全部样本判成低置信度；
    - 当前默认口径改为 `0.35`，并在报告中补 `confidence_summary`
    - 已确认 `rally_from_60d_low` 会被历史异常低点放大到 `400+`
    - 当前在特征工程里增加稳健上限裁剪，避免少数异常点主导聚类

- 为什么这样做
  - 这些项改动集中、收益直观、不会把系统一下改成新架构。

### Phase 3：条件触发增强（默认冻结）

- 状态：`pending_frozen`
- 只有在以下条件满足时才考虑推进
  - Phase 1 报告明确显示：
    - 当前标签经常在日/周/月尺度冲突；
    - 少量特征增强后仍然分层差；
    - 多指数分歧明显且难以由简单融合解决。

- 候选工作项
  - `[pending_frozen]` 多尺度投票机制
  - `[pending_frozen]` 冲突状态标签（例如“短强长弱”）
  - `[pending_frozen]` 更复杂的监督标签体系

- 当前结论
  - 默认不做，避免过度设计。

---

## 8）高必要 / 高性价比清单（实施优先级）

### P0 级（必须先做）

- `market_env_validation` 验证闭环
  - 复杂度：低~中
  - 收益：高
  - 原因：先补证据，后谈优化。

- 多指数分歧验证
  - 复杂度：低
  - 收益：高
  - 原因：当前单指数偏差风险明显。

### P1 级（验证后优先做）

- 扩默认指数覆盖到 4 指数
  - 复杂度：低
  - 收益：高

- 补 4~6 个长周期/多尺度趋势特征
  - 复杂度：中
  - 收益：中~高

- 低置信度治理
  - 复杂度：低
  - 收益：中
  - 说明：先做“可见化与门槛提示”，不急着让它直接改交易规则。

### P2 级（暂缓）

- 多尺度投票系统
  - 复杂度：高
  - 收益：未证实

- 重启冻结的 `accuracy_monitor / auto_rollback`
  - 复杂度：中~高
  - 收益：当前不明确
  - 结论：不优先。

---

## 9）测试与验证清单（必须纳入实施）

- 单元测试
  - `[pending]` 验证报告构建逻辑：真值代理、收益分层、转折点统计、多指数分歧率
  - `[pending]` 新特征计算：窗口不足、NaN、边界日期
  - `[pending]` 多指数默认覆盖：pointer / facts CSV / report 一致性

- 关键路径测试
  - `[pending]` Docker 内生成 `market_env_validation_last.json`
  - `[pending]` Docker 内验证 `market_env_regime_similarity` 仍复用同一套正式特征
  - `[pending]` Docker 内验证 RL / trading_plan 相关现有口径不被破坏

- 验证方式
  - 正式命令一律走 Docker；
  - 长跑 / 重 I/O 优先 `scheduler_iofast`；
  - 先跑最小定向测试，再看是否需要补更大范围 smoke。

---

## 10）清理与删除纪律

- 当前不删除
  - `accuracy_monitor.py`
  - `auto_rollback.py`
  - 原因：虽冻结，但仍可能承担审计/历史兼容作用；当前先不扩大影响面。

- 后续可评估清理
  - 若验证闭环新主线稳定替代旧冻结能力，再评估是否归档或删减旧残留模块。

- 强约束
  - 任何删除必须：
    - 先确认无正式入口引用；
    - 先补/修订测试；
    - 保证 Git 跟踪状态正确；
    - 不留下孤立文档或失效 README 入口。

---

## 11）实施时的关键边界

- 禁止为了“让准确率好看”而发明主观标签
  - 真值代理必须可回放、可复算、可解释。

- 禁止在验证前先堆复杂模型
  - 先看清问题，再决定是否值得复杂化。

- 禁止新造第二套环境定义
  - 当前正式消费仍以 `market_env_daily_facts` 为 SSOT。

- 禁止把环境层重新做成建议交易层
  - `facts-only` 原则继续有效。

---

## 12）当前执行建议（给后续实现者）

- 推荐先做顺序
  - 第一步：落 `market_env_validation` 报告
  - 第二步：把默认覆盖扩成 4 指数
  - 第三步：基于报告结果，补 4~6 个多尺度特征
  - 第四步：重新训练 + 报告对比
  - 第五步：只有当证据显示仍明显不足时，才讨论多尺度投票

- 当前最重要的人话
  - 现在最大的缺口，不是“完全没有历史”，而是“没有被正式证明这套环境判断到底值不值信”。
  - 所以最该先做的是补验证闭环，而不是马上大改模型。
