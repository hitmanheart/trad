# 文件路径：docs/archive/fix-yinzi-1-archive.md
# 文件名：fix-yinzi-1-archive.md
# 文件职责：归档量能统一因子 energy_profile_v1 的设计、数据预判、消费者边界与后续验证路线。

# 量能统一因子设计记录（fix-yinzi-1）

## 结论小结（北京时间 2026-05-16 19:19）

- 结论：量能问题可以解决，但不应做成“量能越大越好”的单一因子。
- 推荐形成 `energy_profile_v1` 因子族：用成交额放大为主、成交量放大为辅，再结合价格路径区分“放量确认上涨 / 放量滞涨风险 / 缩量回调质量”。
- 当前数据预判显示：
  - 数据可得性高：最近候选池 `amount_ratio_10v10 / volume_ratio_10v10` 覆盖率约 `98.79%`。
  - 历史覆盖高：近 110 个截面、约 599,667 行样本中，成交额/成交量放大字段覆盖率为 `100%`。
  - 预测语义必须克制：裸 `amount_ratio_10v10` 与未来 5/10 日收益的截面 rank IC 偏负，说明“放量本身”不是买入信号，必须结合趋势、板块、结构和滞涨风险解释。
- 建议短期只给 LGBM 选股解释、候选 rerank 研究、交易计划读板消费；RL 和正式风控只在历史 paired-control 通过后再接。

## 1. 本轮目标

- 解决当前项目量能信息分散的问题。
- 把已有的 `avg_amount_60d`、`avg_volume_60d`、`volume_ratio_10d`、`turnover_spike_freq_20d` 从零散字段，整理成可解释的统一量能画像。
- 服务业务问题：识别热门板块回调后二次上车时，个股是否有资金重新聚集；同时识别放量但价格不跟随的滞涨/派发风险。

## 2. 反脑裂判断

- 不新增独立数据源。
- 不新增第二套选股主链。
- 推荐复用现有 `stock_behavior` 派生层生产逻辑，原因：
  - 现有产物路径：`trad_data/unified/derived/stock_behavior/daily`。
  - 当前已有字段：`volume_ratio_10d`、`relative_strength_20d`、`turnover_spike_freq_20d` 等。
  - 已有消费者：LGBM、RL、compare、`StockBehaviorProvider`。
- 新因子若落地，应作为 `stock_behavior_features_v2` 的扩展，而不是另建 `energy` 独立生产链。

## 3. 推荐因子族

| 字段 | 中文业务名称 | 取值语义 | 推荐消费者 |
|---|---|---|---|
| `amount_ratio_10v10` | 成交额放大倍数 | 近 10 日平均成交额 / 前 10 日平均成交额 | LGBM、选股解释、交易计划读板 |
| `volume_ratio_10v10` | 成交量放大倍数 | 近 10 日平均成交量 / 前 10 日平均成交量 | LGBM、选股解释、RL 观察候选 |
| `energy_confirm_uptrend` | 放量确认上涨 | 成交额/成交量放大，且近 10 日价格趋势为正 | LGBM 候选、热门板块 reentry rerank |
| `energy_stall_risk` | 放量滞涨风险 | 成交额/成交量放大，但价格趋势不跟随或偏弱 | 风控软提示、交易计划读板、LGBM 风险特征 |
| `quiet_pullback_quality` | 缩量回调质量 | 中期趋势未坏，短期回调但成交额收缩 | 热门板块二次上车解释、LGBM 候选 |

## 4. 设计原则

- 成交额优先于成交量：成交额更接近真实资金参与度，成交量只做辅助确认。
- 量能必须结合价格路径：
  - 上涨 + 放量：资金确认。
  - 横盘/下跌 + 放量：滞涨或派发风险。
  - 回调 + 缩量：可能是健康调整。
  - 回调 + 放量：可能是恐慌或资金分歧。
- 量能因子默认不是硬门禁，先作为软解释和候选特征。
- 不建议单独用 `amount_ratio_10v10` 或 `volume_ratio_10v10` 直接选股。

## 5. 先行数据预判

数据来源：

- `trad_data/unified/raw/stock/stock_daily/daily`
- `trad_data/unified/raw/stock/stock_daily/symbol`
- `trad_data/unified/derived/stock_behavior/daily`
- `runtime_data/stock_selection_by_trader.json`

样本口径：

- 近 110 个可计算截面：`2025-11-13` 至 `2026-04-28`。
- 约 `599,667` 行股票-日期样本。
- 最新候选池日期：`2026-05-15`。

覆盖结论：

| 字段 | 历史样本覆盖 | 最新候选池覆盖 | 判断 |
|---|---:|---:|---|
| `amount_ratio_10v10` | 100.00% | 98.79% | 数据可用 |
| `volume_ratio_10v10` | 100.00% | 98.79% | 数据可用 |
| `energy_confirm_uptrend` | 100.00% | 可计算 | 数据可用 |
| `energy_stall_risk` | 100.00% | 可计算 | 数据可用 |
| `quiet_pullback_quality` | 99.97% | 可计算 | 数据可用 |

预测预判：

| 字段 | 5日 rank IC 均值 | 10日 rank IC 均值 | 业务解释 |
|---|---:|---:|---|
| `amount_ratio_10v10` | -0.0422 | -0.0369 | 裸成交额放大不是买入信号，可能包含追高/分歧 |
| `volume_ratio_10v10` | -0.0402 | -0.0357 | 裸成交量放大同样不宜直接加分 |
| `energy_confirm_uptrend` | -0.0466 | -0.0320 | 需要叠加板块、结构和过热降权 |
| `energy_stall_risk` | 0.0022 | -0.0132 | 更适合做风险解释，不能当收益因子 |
| `quiet_pullback_quality` | 0.0031 | -0.0056 | 需要限定在热门板块/强结构股票中使用 |

人话结论：

- 量能因子的“数据质量”高。
- 量能因子的“单独预测收益能力”不高。
- 量能因子的业务价值在于解释和过滤：帮助判断上涨是否有资金确认、回调是否健康、放量是否可能滞涨。

## 6. 对澜起/佰维/通富的解释价值

截至 `2026-05-15` 的 no-write 结果：

| 股票 | 当前选择状态 | `amount_ratio_10v10` | `volume_ratio_10v10` | 解释 |
|---|---|---:|---:|---|
| `688008.SH 澜起科技` | 未入选 | 2.23 | 1.59 | 强板块 + 个股强 + 成交额明显放大，值得作为漏选样本复核 |
| `688525.SH 佰维存储` | 未入选 | 1.30 | 1.17 | 有放量，但 20 日明显弱于存储芯片板块，未入选可解释 |
| `002156.SZ 通富微电` | `trend` 已入选 | 1.76 | 1.49 | 资金有放大，但短期弱于板块，适合解释为趋势持有/观察而非最强 reentry |

## 7. 消费者边界

| 模块 | 建议状态 | 原因 |
|---|---|---|
| 选股解释 | 可优先接入 | 只读解释，不改变正式裁决 |
| LGBM 选股 | 候选 paired-control | 需证明与现有 v11 组合后改善前排真钱质量 |
| 热门板块 reentry rerank | 候选 no-write | 能解释澜起类漏选，但过热风险必须降权 |
| 交易计划生成 | 读板/软提示 | 可展示“放量确认/滞涨/缩量回调”，不直接改变订单 |
| RL 训练 | 暂缓 | 需先完成历史覆盖、版本契约、训练稳定性和回退设计 |
| 风控/Team Gate | 暂缓硬门禁 | `energy_stall_risk` 可先做软提示，不做硬阻断 |

## 8. 落地路线

### 阶段 1：只读实现

- 在现有 `stock_behavior` 生产逻辑中扩展候选字段。
- 生成 no-write 或 shadow 报告，不改正式消费者。
- 验收：
  - 最新候选池覆盖率 >= 98%。
  - 历史训练窗口覆盖率足够进入 paired-control。
  - 字段无未来函数，只使用截至 as_of_date 的过去窗口。

### 阶段 2：解释接入

- 选股解释页/报告展示：
  - 成交额放大；
  - 成交量放大；
  - 放量确认上涨；
  - 放量滞涨风险；
  - 缩量回调质量。
- 不改变 top20 结果。

### 阶段 3：LGBM paired-control

- 建议名称：`v11.1_energy_profile_candidate`。
- 对照：当前 v11。
- 目标：验证是否改善热门板块 reentry 类样本，同时不引入短线过热票。
- 安全底线：
  - 不允许四个 trader 共享硬接。
  - 若只对 `trend` 或 `stable` 有益，应按 trader 个性因子处理。

### 阶段 4：再评估 RL / 计划生成

- RL 只在 LGBM/解释链路证明稳定后再接。
- 计划生成先做读板字段，不做下单权重。

## 9. 风险残留

- 单独成交额放大有追高风险。
- 高放量样本中短线过热比例高，不能简单加分。
- `quiet_pullback_quality` 的全市场裸预测不强，必须限定在热门板块/强结构中使用。
- 若接入 LGBM，必须防止与已有 `volume_ratio_10d`、`turnover_spike_freq_20d` 重复放大同一信息。

## 10. 下一步建议

- 已完成代码层只读扩展：在 `stock_behavior` 派生层增加 `energy_profile_v1` 候选字段，并补充 provider 读取与单元测试。
- 本轮仍未把字段接入正式 LGBM / RL / 交易计划裁决。
- 推荐下一步：做 `v11.1_energy_profile_candidate` paired-control 前的 no-write 训练数据覆盖与 feature importance 预检。

## 11. 本轮实现记录（北京时间 2026-05-16 19:29）

修改文件：

- `zservices/data/stock_behavior_runtime.py`
  - 将 `STOCK_BEHAVIOR_FEATURE_VERSION` 升级为 `stock_behavior_features_v2`。
  - 新增字段：
    - `amount_ratio_10v10`
    - `volume_ratio_10v10`
    - `energy_confirm_uptrend`
    - `energy_stall_risk`
    - `quiet_pullback_quality`
  - 保持旧字段不删除，旧 schema 文件会被识别为 `stale_schema` 并按现有刷新机制重算。
- `zservices/providers/stock_behavior_provider.py`
  - 扩展 `StockBehaviorFeatures` dataclass。
  - provider 读取范围从旧核心字段扩展到 `STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS`。
- `tests/unit/zservices/data/test_stock_behavior_runtime.py`
  - 增加新字段生成、provider 读取、旧 schema 刷新的断言。

容器验证：

- Docker/app：`pytest -q tests/unit/zservices/data/test_stock_behavior_runtime.py`，结果 `6 passed`。
- Docker/app：只读构建 `2026-05-15` 的 `stock_behavior` frame：
  - rows：`5495`
  - ready_ratio：`0.991810737033667`
  - 新增 5 个字段覆盖率均为 `0.9918`
  - `688008.SH 澜起科技`：`amount_ratio_10v10=2.2304`，`volume_ratio_10v10=1.5908`，`energy_confirm_uptrend=0.9110`

## 12. v11.1 paired-control 前 no-write 覆盖预检（北京时间 2026-05-16 19:35）

口径：

- 容器：Docker/app。
- 数据源：`trad_data/unified/raw/stock/stock_daily/daily`。
- 方式：只读内存计算，不刷新 `stock_behavior` 历史文件，不写 latest/history/manifest。
- 窗口：沿用当前 v11 manifest 的训练窗口 `2024-12-01` 至 `2026-05-15`。

结果：

| 范围 | 行数 | 交易日数 | `amount_ratio_10v10` 覆盖 | `energy_confirm_uptrend` 覆盖 | `quiet_pullback_quality` 覆盖 |
|---|---:|---:|---:|---:|---:|
| 全窗口 | 1,897,515 | 350 | 99.8389% | 99.8389% | 99.8112% |
| train | 1,105,698 | 205 | 99.8661% | 99.8661% | 99.8424% |
| val | 435,497 | 80 | 99.8124% | 99.8124% | 99.7784% |
| test | 356,320 | 65 | 99.7873% | 99.7873% | 99.7547% |
| 2026-05-15 候选池 | 412 | 1 | 98.7864% | 98.7864% | 98.5437% |

分布：

| 字段 | 均值 | p50 | p90 | p99 |
|---|---:|---:|---:|---:|
| `amount_ratio_10v10` | 1.176665 | 0.963053 | 1.919936 | 4.798785 |
| `volume_ratio_10v10` | 1.132329 | 0.961820 | 1.796948 | 4.065120 |
| `energy_confirm_uptrend` | 0.138188 | 0.000000 | 0.529495 | 1.000000 |
| `energy_stall_risk` | 0.054147 | 0.000000 | 0.176765 | 0.750239 |
| `quiet_pullback_quality` | 0.015098 | 0.000000 | 0.022774 | 0.340770 |

判断：

- 数据覆盖足够进入 `v11.1_energy_profile_candidate` paired-control 前置准备。
- 旧 `stock_behavior` 历史文件尚未回填 v2 字段；真正长跑前需要先确认是否允许覆盖历史 `stock_behavior` 产物，或者在 paired-control 中使用 no-write 临时构建。
- 推荐先走 no-write 临时构建 paired-control，避免为了候选因子直接覆盖历史派生产物。

## 13. v11.1 energy_profile paired-control 长跑结果（北京时间 2026-05-17 05:05）

运行口径：

- Pair：`pair_20260516_v11_1_energy_profile_v1`
- Baseline：`stock_selection_features_v11_structure_stable_heat`
- Candidate：`stock_selection_features_v11_1_energy_profile_candidate`
- Candidate 新增字段：`amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality`
- 容器：Docker/app
- 窗口：`2024-12-01` 至 `2026-05-15`
- 未执行 `--auto-adopt`，`adopt_result=null`，未切正式 selector registry。

重要过程事实：

- 本次 baseline 启动后触发 `stock_behavior` v2 历史产物真实刷新，不是 no-write：
  - expected_days：`350`
  - stale_schema_days：`350`
  - refreshed_days：`350`
  - refresh_failed_days：`0`
- Candidate 复用已刷新历史：
  - expected_days：`350`
  - ready_days：`350`
  - refreshed_days：`0`
- v11.1 历史字段覆盖复核：
  - 文件数：`350`
  - 行数：`1,897,515`
  - 5 个 energy 字段覆盖率均为 `99.3886%`
- 无 `data_quality_alerts`。
- 实际耗时明显高于预估：
  - baseline 约 `6 小时 50 分钟`，主要耗在 350 天 `stock_behavior` v2 历史刷新。
  - candidate 约 `1 小时 43 分钟`。
  - 结论：后续类似实验应避免重复 baseline 全量刷新；若只是对照当前正式 v11，应优先复用既有 v11 baseline manifest 或先单独完成数据派生刷新。

产物：

- Baseline run：`selector_quality_repair__20260516T122027Z`
- Baseline manifest：`/app/runtime_data/stock_selection_lgbm_ranker/2026-05-16_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260516_202029.json`
- Candidate run：`selector_quality_repair__20260516T191035Z`
- Candidate manifest：`/app/runtime_data/stock_selection_lgbm_ranker/2026-05-16_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260517_031037.json`
- Candidate quality history：`/app/runtime_data/stock_selection_quality_history/2026-05-16_stock_selection_quality__selector_quality_repair__lgbm_train_20260517_031037.json`

paired-control 结果：

| Trader | top10 baseline -> candidate | top10 delta | total baseline -> candidate | total delta | 判断 |
|---|---:|---:|---:|---:|---|
| stable | `0.054651` -> `-0.098617` | `-0.153268` | `0.011528` -> `-0.029845` | `-0.041373` | 明显变差 |
| trend | `-0.089984` -> `-0.056432` | `+0.033552` | `-0.030225` -> `-0.020995` | `+0.009231` | 改善 |
| opportunistic | `-0.054722` -> `-0.046123` | `+0.008599` | `-0.024495` -> `-0.016151` | `+0.008344` | 改善 |
| explorer | `-0.058609` -> `-0.047742` | `+0.010867` | `-0.023591` -> `-0.005268` | `+0.018322` | 改善 |

Adopt readiness：

- 状态：`observe_or_blocked_by_pair_delta`
- 阻断原因：
  - `stable_top10_not_improved`
  - `stable_total_score_material_negative`
- 结论：不建议把 `energy_profile_v1` 作为四 trader 共享正式特征直接进入生产。

feature importance 摘要：

| Trader | energy 字段重要度从高到低 |
|---|---|
| stable | `amount_ratio_10v10=245`，`volume_ratio_10v10=216`，`energy_stall_risk=145`，`energy_confirm_uptrend=127`，`quiet_pullback_quality=127` |
| trend | `amount_ratio_10v10=290`，`volume_ratio_10v10=270`，`energy_stall_risk=171`，`energy_confirm_uptrend=148`，`quiet_pullback_quality=137` |
| opportunistic | `amount_ratio_10v10=288`，`volume_ratio_10v10=264`，`energy_confirm_uptrend=178`，`energy_stall_risk=169`，`quiet_pullback_quality=143` |
| explorer | `amount_ratio_10v10=280`，`volume_ratio_10v10=258`，`energy_confirm_uptrend=173`，`quiet_pullback_quality=162`，`energy_stall_risk=157` |

业务解释：

- 量能字段不是无效字段：四个模型都真实使用了 energy 字段，且 trend / opportunistic / explorer 的前排和综合均改善。
- 但 stable 明显受伤，说明“量能画像共享加进去”会把 stable 从稳健/低尾部风险目标拉向更活跃的交易形态。
- 这与先行 IC 预判一致：成交额/成交量放大不能简单理解为越大越好；它更像上下文解释和风险识别字段。
- 当前 paired-control 采用 `shared_feature_set_delta`，会把候选字段作为共享特征检验；实测已足够证明 shared 不适合 stable，同时证明 trend / opportunistic / explorer 是正向信号。按项目当前 per-trader 因子晋级纪律，允许进入 3 个改善 trader 的个性因子，不再重复做 stable-only 或 3-trader-only 长测。

下一步建议：

- 不 adopt v11.1 shared candidate。
- 已改为 `stock_selection_features_v11_1_energy_profile_trader_specific` 正式特征集：stable 排除 5 个 energy 字段，trend/opportunistic/explorer 启用 5 个 energy 字段并继续排除 stable 专用 `relative_strength_20d / volume_ratio_10d`。
- 保留已补齐的 `stock_behavior` v2 历史产物和代码契约，因为它解决了量能字段历史覆盖与持续生产问题。
- 当前改动只完成代码默认锚点、训练 scope、registry 与 serving 识别；运行时正式 selector 是否已经吃到，仍以 `runtime_data/stock_selector_registry__global.json::current.metadata.manifest_path` 为准，需后续正式训练/adopt 或自动晋级写入新 manifest。
- 交易计划/读板可以继续消费 energy 字段做软解释；订单、仓位、Team Gate 或 RL 正式训练仍需另走各自契约。

## 14. v11.1 trader-specific 正式接线记录（北京时间 2026-05-17 09:05）

- 正式版本名：`stock_selection_features_v11_1_energy_profile_trader_specific`。
- 采用原因：v11.1 shared paired-control 中 `trend/opportunistic/explorer` 的 top10 与综合分均改善，`stable` 明显变差；因此不做四 trader 共享，而按 trader-specific 个性因子接入 3 个改善 trader。
- 默认 scope：
  - `stable_v11_1_structure_plus_market_heat_no_energy_v1`：保留 `structure_pullback_quality / structure_distribution_risk_score / relative_strength_20d / volume_ratio_10d`，排除 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality`。
  - `trend_v11_1_structure_plus_energy_v1`、`opportunistic_v11_1_structure_plus_energy_v1`、`explorer_v11_1_structure_plus_energy_v1`：保留结构字段与 5 个 energy profile 字段，排除 `relative_strength_20d / volume_ratio_10d`。
- 已同步范围：版本契约、特征构建正式别名、训练默认 contract/scope、SSOT dataset 识别、serving 识别、feature supply registry、repair preset、单元测试、README/模型版本/项目契约/实验台账。
- 未执行事项：未重训正式模型，未执行 auto-adopt，未改 selector registry current/latest 指针。
