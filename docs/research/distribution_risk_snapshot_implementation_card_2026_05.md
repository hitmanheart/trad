# 文件路径：docs/research/distribution_risk_snapshot_implementation_card_2026_05.md
# 文件名：distribution_risk_snapshot_implementation_card_2026_05.md
# 文件职责：作为 `fix-yj-1 -> P0-M4` 的独立实施卡，定义 `distribution_risk_daily_snapshot` 前置 producer 的边界、实施顺序、验证口径与停止条件。

# 出货风险快照 Producer 实施卡（P0-M4）

## 结论小结（北京时间 2026-05-31 00:39）

1. 本卡只解决一个问题：把 `structure_distribution_risk_score` 从 selector 内部特征映射，抽成可长期复用的逐票逐日快照。
2. 本卡必须单独开，因为它会新增前置 producer，并决定 `A链` 后续所有研究轨能否共用同一份稳定 SSOT。
3. 本卡完成后，当前活跃的 `T轨` 必须优先读取这里的快照，不得重算结构派发分；`S/R/D轨` 已退役或冻结为历史来路追溯。

## 0. 文档关系

- 总方案：
  - `docs/archive/fix-yj-1-summary-archive.md`
- 对应工作项：
  - `P0-M4`
- 下游依赖：
  - `distribution_risk_fact`
  - 当前活跃：`T轨`
  - 历史追溯：`S轨 / R轨 / D轨`
  - `S轨` 历史卡已归档到 `docs/archive/distribution_risk_s_track_implementation_card_2026_05.md`

## 1. 目标

- 新增一个只读前置 producer：
  - `distribution_risk_daily_snapshot`
- 它只负责：
  - 把逐票逐日的结构派发风险快照落成稳定 SSOT；
  - 保留来源日期、评分值、必要诊断字段。
- 它不负责：
  - 直接改 selector 排序；
  - 直接改交易计划；
  - 直接改 RL 输入；
  - 直接改下游卖出执行。

## 2. 为什么必须单独开卡

- 这是 `A链` 的共同上游，不是单页读法修正。
- 若这里口径不稳，后面四条轨道会各自重算，直接脑裂。
- 它属于“新增 producer + 新增 SSOT + 多消费者复用”的高风险边界项。

## 3. 当前已确认事实

- `structure_distribution_risk_score` 目前不是独立 SSOT。
- 当前已知来源在：
  - `share/utils/stock_selection_feature_builders.py`
  - `strategies/stock_selector_lgbm_ranker.py`
- `P0-M4.1A` 已完成的前置收口：
  - 当前不存在可直接复用的独立 `L0` 防前视窗口 helper；
  - 已抽取 `share/utils/asof_window_utils.py`；
  - 已提供公共 `slice_history_df_until_as_of(df, as_of_date)`；
  - 已接入：
    - `share/utils/stock_selection_feature_builders.py`
    - `share/utils/stock_selection_feature_builders_archive.py`
    - `share/utils/stock_selection_supervised_features.py`
  - 已补 helper 自测与调用方不前视回归测试，并通过 Docker/app 定向验证。
- `P0-M4.2` 已完成的最小 producer：
  - 已新增 `zservices/preflight/distribution_risk_daily_snapshot_service.py`；
  - 当前 source 优先级固定为：
    - `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + history`
    - 仅当 `trade_date < 2026-05-15` 时，才允许回退 `runtime_data/tmp/structure_intent_report_last.json + history`
    - `2026-05-15` 及之后的窗口若缺 `fullscope`，当前固定 fail-closed 为缺失窗口，不再静默吃 legacy latest/history
  - 已落 latest + history：
    - `runtime_data/distribution_risk_daily_snapshot_last.json`
    - `runtime_data/distribution_risk_daily_snapshot_history/*.json`
  - 当前只抽取：
    - `symbol_readout_map[*].structure_scores.distribution_risk_score`
  - 当前量纲已统一输出为 `0-100`，并补 `structure_distribution_risk_level`。
- 当前已确认的实现纪律：
  - 若源分数涉及历史窗口、分位、延续失败、放量转弱等结构判断；
  - 必须沿用现有 `backtest` 的防前视 / `T+1` 口径；
  - 不允许为快照 producer 重新发明第二套窗口聚合逻辑。
- 当前风险：
  - 若研究轨直接读取 selector 内部特征字段，会把 selector 中间态误当稳定事实层。

## 4. 实施边界

- 允许：
  - 新增只读快照 producer；
  - 新增 latest + history 产物；
  - 补只读测试、抽样检查、契约文档。
- 禁止：
  - 修改 selector 正式排序语义；
  - 修改交易计划正式输出；
  - 修改 RL 正式 `observation / reward / action / label / serving`；
  - 修改 `latest/history/manifest` 的模型行为。

## 5. 推荐实施顺序

1. 先反脑裂梳理 `structure_distribution_risk_score` 的唯一可复用来源。
2. 确认该来源沿用的历史窗口与防前视口径，不新增第二套结构计算。
   - 当前状态：`已具备 share 层公共 helper，可直接复用`
3. 定义 `distribution_risk_daily_snapshot` 最小字段契约。
   - 当前状态：`已随 service 最小落地`
4. 新增 producer 与落盘 latest + history。
   - 当前状态：`已实施`
5. 给 `distribution_risk_fact` 接这份快照，不再重复计算。
   - 当前状态：`已由 P1-M1 落地最小 research-only fact producer；结构分继续来自本快照，并已保守补接 L1/L2 事实`
6. 补 Docker/app 静态验证与定向测试。
   - 当前状态：`已覆盖 snapshot producer 定向验证`

## 6. 最小字段契约

- `as_of_date`
- `ts_code`
- `structure_distribution_risk_score`
- `structure_distribution_risk_level`
- `source_trade_date`
- `producer_version`
- `diagnostics`

## 7. 验收标准

- 能稳定回答：
  - 某日某票结构派发风险是多少；
  - 分数来自哪一日；
  - 是否存在缺失或降级。
- `T/S/R/D` 四条轨可共用此快照；
- 不再需要从 selector 内部特征映射回推结构派发分。

## 8. 验证口径

- Docker/app：
  - `ruff check <files>`
  - `python -m py_compile <files>`
  - `pytest <targeted tests>`
  - `git diff --check -- <files>`
- 抽样核对：
  - 随机抽若干交易日与股票，确认快照分数与原始来源一致；
  - 缺数场景显式落成缺失，不得静默补默认高分或低分。

## 9. 停止条件

- 若无法明确唯一来源；
- 若新增快照必须反向依赖 selector 正式排序结果；
- 若会改变现有正式交易行为；
- 则暂停，不进入代码实施。

## 10. 完成后回写

- 回写 `docs/archive/fix-yj-1-summary-archive.md` 的：
  - `P0-M4`
  - `Phase 0`
  - `当前工作项状态总表`
