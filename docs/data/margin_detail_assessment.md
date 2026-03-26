# 融资融券（margin_detail）数据：现状评估与落地路线

- 结论
  - 保留 `DataType.MARGIN` 的“每日下载”是合理的：体量小、成本低、未来可作为特征/风险证据。
  - 现阶段不应把它纳入交易计划强门禁：仓库内尚无稳定消费链路（属于“数据资产”，不是“收益确定性杠杆”）。

- 现状（事实）
  - 数据源：Tushare `pro.margin_detail(trade_date=YYYYMMDD)`（个股级别日快照）
  - 存储位置（SSOT）：`trad_data/unified/raw/stock/margin/daily/{YYYYMMDD}_margin.csv`
  - 下载配置：`config/data_download_config.py`
    - `DAILY_UPDATE_DATA_TYPES` 包含 `DataType.MARGIN`
    - `BATCH_API_CONFIG[DataType.MARGIN]["api"] == "margin_detail"`
  - 覆盖率审计：`zservices/preflight/raw_snapshot_coverage_audit_service.py` 包含 `margin_detail_snapshot`
  - 当前消费端：未发现 strategies/zservices 的“稳定特征/信号”链路使用该数据（仅下载与审计已接入）

- 风险与收益（面向“炒股赚钱”）
  - 潜在收益
    - 可用于构造“融资扩张/收缩”类行为特征（需做离线 ablation 回测证据后再接入策略）
    - 可用于风险侧证据（例如极端资金行为时的风控加权）
  - 潜在风险
    - 若过早接入策略，容易把“未验证特征”当作 alpha，导致离线收益虚高或不稳
    - 若下载不稳定，会造成下游误判（但目前不作为强门禁，影响可控）

- 下一步落地建议（可执行）
  - 离线实验优先：对同一策略/选股器做“有/无 margin 特征”的对照回测，形成证据后再接入 TradingPolicy
  - 若实验有效：再进入“特征契约 + 落盘证据 + 回归测试”的集成阶段（避免脑裂口径）
