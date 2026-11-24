<!--
文件路径：docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md
文件名：MODEL_FEATURE_INTEGRATION_GUIDE.md
文件职责：固化 LGBM / RL / 未来模型的特征接入纪律，约束"共享数据共享读取、版本同步、测试门槛、耗时预算"，避免后续新增特征再次把训练/推理时长放大到不可控。
-->

# 模型特征接入总指南

## 1. 文档目标

- 我们想做什么（目标）
  - 为 `LGBM`、`RL observation`、未来其他训练型模型建立统一的特征接入纪律。
  - 以后只要新增模型输入，就先看本文件，再改代码和测试。

- 为什么要做（贴近炒股赚钱）
  - 模型输入越贴近真实交易语义，越可能帮助模型找到更会赚钱、且更能少踩大亏的股票。
  - 但如果接入方式错误，把共享数据放进按票循环反复重读，训练会从"分钟级验证"变成"小时级阻塞"，直接拖慢模型迭代。

- 做完如何判断有没有用（可执行验收）
  - 新增特征后，训练/推理耗时仍在预算内。
  - 版本号、字段、README 入口、测试都能同步更新。
  - `compare / 训练报告 / RL 报告` 中，不再出现"输入来源不清楚、版本混乱、共享数据重复重读"的问题。

## 2. 适用范围

- 覆盖模型
  - `stock_selection_lgbm_ranker`
  - `RL observation schema`
  - 后续新增的训练型模型

- 不覆盖内容
  - 单次实验临时调参记录
  - 一次性 fix 文档
  - 与模型输入无关的 UI / 调度器纯展示逻辑

## 3. 新窗口 / 新 AI 的阅读顺序

- 必读顺序
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - 本文件
  - 对应阶段文档（如 `docs/architecture/LGBM_MAINLINE_ARCHIVE.md`、`docs/architecture/RL_MAINLINE_GUIDE.md`）

- 执行原则
  - 先确认"模型版本和特征纪律"
  - 再看当前阶段目标
  - 最后才改训练代码或推理代码

## 4. 特征分层规则（最高优先级）

- 训练区间级（range-level，共享范围数据）
  - 定义：一轮训练里，同一模型、同一时间窗口只需要加载一次的数据。
  - 示例：
    - `market_env` 日级事实整段范围
    - `sector_summary` 整段范围汇总
  - 强约束：
    - 只能在训练开始时加载/构建一次
    - 禁止放入"按日循环"或"按票循环"中重复构建

- 日级（day-level，当天共享数据）
  - 定义：某个交易日里所有股票共用，当天读一次即可。
  - 示例：
    - `stock_behavior` 某日文件
    - `sector_provider.warmup_day(...)`
    - 当天的 `fundamental / margin / suspend / stk_limit`
  - 强约束：
    - 允许在"按日循环"中加载一次
    - 禁止在"按票循环"中重新读取全表

- 票级（symbol-level，单票历史窗口计算）
  - 定义：必须依赖个股自己的滚动历史窗口，无法完全共享。
  - 示例：
    - `avg_amount_60d`
    - `avg_volume_60d`
    - `volatility_20d`
    - `ma_spread_5_20`
    - `trend_persistence_10d`
    - `mfe_5d / mae_5d`
  - 强约束：
    - 只允许使用当前内存状态或已预读数据增量更新
    - 禁止在票级计算里临时触发大范围文件扫描

## 5. 共享数据共享读取纪律

- 禁止事项
  - 禁止把全市场共享数据放进 `for symbol in ...`
  - 禁止在按票循环里做：
    - 全范围 `DataFrame` 构建
    - 全文件夹扫描
    - 全市场汇总计算
    - 重型 provider 初始化

- 允许事项
  - 训练区间级共享数据：训练开始时准备一次
  - 日级共享数据：按日准备一次
  - 票级数据：只做基于内存状态的轻量拼装

- 人话解释
  - 同一天"大盘环境是什么""板块今天热不热"，不该对几千只股票各算一遍。

## 6. 供给方式优先级

- 推荐顺序（最省心）
  - 第一优先：正式派生层 / 事实层直接读取
  - 第二优先：训练内共享缓存
  - 第三优先：票级现算

- 预生成（正式派生层）
  - 适合：
    - 计算成本高
    - 多模型共用
    - 训练和推理都要用
  - 当前典型：
    - `stock_behavior`
    - `market_env daily facts`
  - 要求：
    - 必须有刷新机制
    - 必须有 readiness gate（就绪门禁，人话：训练前先确认数据已准备好）

- 缓存（训练内或 provider 内）
  - 适合：
    - 一轮训练里重复消费
    - 数据本身不需要永久落盘成新派生层
  - 当前典型：
    - `sector_summary` 整段范围缓存
    - `SectorFeatureProvider` 实例复用
    - `StockBehaviorProvider` 日缓存
    - `fina_indicator PIT` 训练内增量 provider（人话：整轮训练只把季报原表读进来一次，后面按日期递增复用，不再每天全量重扫季度文件）

- 训练输入身份
  - 使用季度 `fina_indicator` 的训练，必须在同一 provider 中记录被解析的季度文件名、文件字节数和 SHA-256；摘要必须对应实际交给 CSV parser 的字节。
  - 该身份进入现有 shared-scan checkpoint 和 LGBM training manifest。季度源变化时旧断点不得续用；仅补充来源可追溯性，不改变 PIT 选行、缺失特征语义、训练或晋级规则。
  - 文件缺失、空文件或读取失败继续沿既有可选特征语义处理，但身份必须明确记录 missing/empty/partial，不能把“不知道来源”伪装成完整身份。

- 现算（票级内存状态）
  - 适合：
    - 仅依赖当前单票滚动历史
    - 不值得单独落盘
  - 当前典型：
    - `v2/v5` 的量价、趋势结构、风险收益比特征

## 6.1 特征供给注册机制（必须执行）

- 我们想做什么（目标）
  - 给 `LGBM/RL` 的模型输入建立统一"供给注册表"，明确每个特征到底走：
    - `derived`（提前派生落盘）
    - `shared_scan`（共享历史数据构建）
    - `on_the_fly`（训练时临时现算）

- 为什么要做（贴近赚钱）
  - 以后继续加特征时，如果不知道"该提前准备还是训练里现场算"，训练就会再次变慢，甚至像这次一样跑完才发现数据没准备好，直接拖慢验证"哪版更会赚钱"的节奏。

- 做完如何判断有没有用（可执行验收）
  - 新开窗口 AI 只看 `README.md`、本文件、`share/contracts/stock_selection_feature_supply_registry.py`，就能回答：
    - 这个特征该怎么供给
    - 现在本地数据是否 ready
    - 该不该进入正式训练门禁

- 注册表路径
  - `share/contracts/stock_selection_feature_supply_registry.py`

- 每个特征必须登记的字段
  - `feature_name`
  - `feature_set_version`
  - `supply_mode`
  - `owner_layer`
  - `source_provider`
  - `readiness_status`
  - `status`
  - `enabled_by_default`
  - `coverage_gate_required`
  - `refresh_requirement`
  - `consumers`
  - `local_source_hint`

- 状态语义（强约束）
  - `active`
    - 正式主链特征；默认启用；满足条件时应进入 coverage gate
  - `candidate`
    - 有业务价值，但当前本地源覆盖不够或供给链未稳定；不应直接阻断正式训练
  - `deprecated`
    - 准备退出；必须写明替代特征
  - `disabled`
    - 当前不参与训练/推理

- 就绪语义（强约束）
  - `ready`
    - 本地数据源和派生层都满足正式消费
  - `partial`
    - 有部分数据，但覆盖不足，不能直接宣称正式可用
  - `missing`
    - 本地关键源或派生层当前不存在

- 注册/退出机制
  - 新增特征时，必须先登记，再接代码
  - 某特征如果本地数据源缺失或覆盖不足，优先改：
    - `readiness_status`
    - `status`
  - 禁止直接把 feature 从训练列里"静默删掉"却不留登记说明

- 当前已确认的真实状态（2026-03-26）
  - `stock_behavior` 8 维
    - 业务定位：正式主链 `active`
    - 当前就绪状态：`partial`
    - 人话：原始 `stock_daily` 足够；当前正式口径是"每日股价更新后刷新当天股性 + 周六周训前补最近窗口缺口"，全历史补齐可独立推进，但不再阻塞正式周训
  - `sector` 热度 / 资金流 13 维
    - 业务定位：先降为 `candidate`
    - 当前就绪状态：`partial / missing`
    - 人话：Tushare 接口能力在，但本地历史源基本没落下来，先别让它继续卡死正式训练

- 当前推荐执行顺序
  - 第一优先：先把 `stock_behavior` 纳入"每日刷新 + 周六补缺 + 训练前 preflight"
  - 第二优先：把 `sector` 特征标成 `candidate/partial`
  - 第三优先：后续单独补 `ths_daily / moneyflow_ind_ths / moneyflow_cnt_ths` 全历史
  - 第四优先：正式训练门禁只读取注册表里 `active + coverage_gate_required=true` 的特征；`candidate` 特征允许继续观察，但不准再直接卡死正式训练

## 7. LGBM 专章

- 当前正式特征口径
  - `design_version=stock_selection_lgbm_fix_lgbm_2_v1`
  - `feature_set_version=stock_selection_features_v11_1_energy_profile_trader_specific`
  - `label_family_version=label_v7`
  - `training_profile_id=stock_selection_lgbm_profile_6m_td42_msw_soft_v2`
  - 共享正式字段：`structure_pullback_quality / structure_distribution_risk_score`
  - `stable` 保留 v11 边界并排除 energy profile 字段
  - `trend / opportunistic / explorer` 启用 trader-specific energy profile 字段

- 共享扫描能力（必须知道它存在）
  - 当前核心函数
    - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py::build_ssot_ranker_datasets_shared_scan`
  - 它解决什么问题
    - 4 个 `trader` 如果各自重扫 `2022-11` 以来的全历史快照，会把同一份市场、板块、财务、股性数据重复读 4 遍。
    - 共享扫描把"最重的一层历史读取和滚动特征拼装"合并成一次，再按不同 `trader` 分别产出标签和分桶结果。
  - 什么时候优先用
    - 同一轮训练里，多个 `trader` 共享同一份 `feature_set_version`
    - 同一段历史窗口
    - 差异主要在标签、持有期、相关性编码
  - 什么时候不要硬用
    - 不同 `trader` 需要完全不同的特征列
  - 当前 v11.1 口径
    - 共享扫描仍构建 `v6 + B + A` 的宽特征底座。
    - 训练运行时按 `feature_scope_by_trader` 投影：`stable` 保留 v11 边界，其他 trader 启用各自 energy profile 字段。

- 训练前置纪律（2026-03-26 起正式收口）
  - `stock_behavior` 不再允许"等 provider 读取时才发现没文件"
    - 正式入口会先做 `stock_behavior` 区间 preflight
    - 范围：按本轮训练 `start_yyyymmdd -> end_yyyymmdd`
    - 行为：仅补缺失的派生日文件，不重刷已存在日期
    - 人话：先把股性日文件备好，再训练，避免模型因为缺股性文件被大量 `NaN` 拖慢或直接被门禁挡住
  - 周度排程纪律（2026-03-26 起正式收口）
    - 周六 `01:30` 只负责 kick off：`stock_selection_lgbm_weekly_workflow`
    - 串行步骤：
      - `stock_behavior_weekly_prepare`
      - `lgbm_weekly_training`
    - 不设置硬截止时间
    - 人话：先补最近窗口股性，再训练；前一步没完，后一步不抢跑，避免周度资源打架
  - `coverage gate` 不再简单把"所有 v2 之后的新列"一刀切硬卡
    - 现在只 gate：注册表中 `active + coverage_gate_required=true` 的特征
    - 当前 `sector` 热度/资金流已标为 `candidate/partial`，因此不会再因为这批历史缺口直接拦住正式训练
    - 人话：把"正式特征必须齐"和"候选特征还在补数中"分开，避免赚钱主链被试验特征拖住
    - 不同 `trader` 需要不同历史时间窗
    - 模型不是"按日截面 ranker"这类组织方式
  - 人话解释
    - 该共享的只算一次，省下来的时间就能更快迭代选股模型，更快验证"这版是否更会赚钱、是否更能躲大亏"。

- LGBM 新特征接入纪律
  - 新增字段前，必须先标注它属于：
    - `range-level`
    - `day-level`
    - `symbol-level`
  - 新增字段后，必须同步：
    - `share/contracts/model_version_contracts.py`
    - `share/contracts/stock_selection_feature_supply_registry.py`
    - `docs/architecture/MODEL_VERSION_REGISTRY.md`
    - `README.md`
    - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
    - 对应训练/推理/compare 脚本
    - 对应测试

- 共享扫描扩展纪律
  - 新增 `LGBM` 输入字段时，必须先判断：
    - 这是 `range-level / day-level / symbol-level` 哪一层
    - 是否属于 4 个 `trader` 共用的数据
    - 是否应该接到 `build_ssot_ranker_datasets_shared_scan(...)`
  - 判断规则
    - 共享层数据：优先接入共享扫描
    - 票级独有轻量计算：保留在单票状态里增量计算
    - 如果未来出现第二套 ranker 数据组织，再单独写第二个共享函数，不要把不兼容语义硬塞进当前函数
  - 扩展要求
    - 新参数要通过 `SharedTraderDatasetRequest` 或 `SSOTRankerDatasetConfig` 显式传入
    - 禁止在函数内部偷读"某个 trader 私有全局变量"
    - 新增后必须补一个测试，至少证明"多 trader 仍然只做一次共享读取"
  - 可扩展性结论
    - 当前函数扩展性是"中高"：适合未来继续扩 `LGBM ranker` 的共享特征，不适合拿去硬套完全不同模型。

- 当前覆盖率事故复盘（2026-03-26）
  - 结论
    - 本次 `V5` 初次训练失败，不是老特征坏了，而是两类新增特征的供给状态不同：
      - `stock_behavior`：原始数据够，但当时还没形成"日更 + 周六补缺 + 训练前 preflight"的正式供给链
      - `sector` 热度/资金流：本地历史源只有部分覆盖，不足以支撑全历史正式训练
  - 直接后果
    - 初次失败时，`stock_behavior` 8 维训练覆盖率一度为 `0`
    - `sector` 热度/资金流 13 维覆盖率大多低于 `0.5`
    - 截至 `2026-03-26` 当天补数前的本地真实覆盖：
      - `ths_daily`：已有 `518` 个交易日文件（`20240125 -> 20260323`）
      - `moneyflow_ind_ths / moneyflow_cnt_ths`：各有 `365` 个交易日文件（`20240910 -> 20260323`，中间仍有零星缺口）
      - `ths_index / ths_member`：当时只有 `20260301`、`20260308` 两份全量快照，不能当成完整历史链
  - 当天补数实测结论（2026-03-26，必须记住）
    - `ths_daily`
      - 当时通过现已弃用的 `tools/diagnostics/backfill_missing_date_snapshots.py` 补齐 `20221116 -> 20260323` 全部缺口
      - 实测结果：`292/292` 成功，当前窗口内缺口为 `0`
    - `moneyflow_ind_ths / moneyflow_cnt_ths`
      - 当时用同一脚本尝试补齐 `20221116 -> 20260323` 全窗口缺口
      - 实测结果：两类都出现 `445/445` 的 `empty provider result`
      - 人话：当前缺的这段历史，不是本地存储路径错了，而是上游接口在这些日期直接不给数据
      - 当前可确认口径：
        - 本地最早有效文件仍是 `20240910`
        - `20241104`、`20250120` 这两个零星缺口也同样返回空结果，说明不是"少补了一次"这么简单
    - `ths_index / ths_member`
      - 已通过现有 `download_initial_data(..., data_types=[ths_index, ths_member])` 链路刷新最新快照
      - 当前最新快照已更新到 `20260326`
      - 人话：这两类不是完全没机制，而是之前本地快照停留在 `20260308`，现在已恢复到"能拿到最新快照"的状态
  - 防再发要求
    - 训练前必须先检查 `derived/stock_behavior` 是否 ready
    - `sector` 相关特征在本地历史源补齐前，不得继续作为 formal gate 硬依赖

- Compare 纪律
  - 正式 compare 必须绑定同批 manifest
  - 不得把不同批次模型混成同一份 compare 证据

## 8. RL 专章

- 当前 observation 版本口径
  - `历史兼容 = d1_observation_v3`
  - `历史基础 = d1_observation_v4`
  - `股性中间候选 = d1_observation_v5`
  - `缺陷历史 probe = d1_observation_v6_market4_probe（缺少 v5 的股性 5 维）`
  - `当前正式 = d1_observation_v11_global_market_env_candidate`；`d1_observation_v10_3_raw_env_sector_facts` 仅用于历史 artifact 解释

- RL 新输入接入纪律
  - 只要新增 observation 字段，就必须同步：
    - observation schema 版本
    - README / 版本总表 / 测试
    - 训练入口与推理消费者
  - 能复用正式派生层的，优先复用，不得再单独临时算一套
  - 共享读取纪律同样适用
    - 如果未来 `RL` 也出现"多 trader / 多 seat / 多策略共享同一份重数据扫描"，必须优先抽共享 provider 或共享派生层。
    - 但当前 `RL observation` 与 `LGBM ranker` 数据组织不同，先不要为了"统一而统一"强行共用同一个共享扫描函数。
    - 推荐方案（最省心）：复用同一份正式派生层、各自保留独立组装入口。
    - 备选方案（更强但更复杂）：未来如果 `RL` 也出现同构批量扫描，再单独抽 `RL shared observation builder`。

- RL 特别注意事项
  - `RL observation` 比 `LGBM` 更怕字段漂移
  - 字段新增如果不做版本升级和同步清单，训练与线上推理会错位

## 9. 新增特征的强制清单

- 每次新增特征，必须写清楚
  - 特征名
  - 业务目的（它帮助模型解决什么赚钱问题 / 风险问题）
  - 数据来源
  - 分层归属：`range/day/symbol`
  - 供给方式：`预生成 / 缓存 / 现算`
  - 同步修改文件
  - 新增或更新的测试

- 禁止描述
  - "先加进去再看"
  - "应该不影响训练"
  - "先不写版本号"

## 10. 性能与复杂度门槛

- 性能门槛
  - 新增特征后，必须观察训练总耗时是否明显超预算
  - 若出现"从分钟级变成小时级"的退化，优先排查读取层级是否错误

- 低复杂度原则
  - 优先复用现有正式派生层
  - 优先做共享缓存
  - 非必要，不新增第二套派生口径

- 低风险原则
  - 不为了提速而偷偷删掉关键业务特征
  - 不为了通过测试而改变真实业务语义

## 11. 测试纪律

- 至少要补的测试
  - 功能测试：字段是否进入训练/推理
  - 调用次数测试：共享数据是否被重复读取
  - 版本测试：版本号和文档是否同步

- 推荐保护
  - 锁定以下行为不回归：
    - `market_env` 范围加载次数
    - `sector_summary` 构建次数
    - provider 初始化次数
    - `fina_indicator PIT` 不得退回"按训练日全量重建季度快照"

## 12. 文档更新纪律

- 未来模型相关工作，AI 必须优先参考并按需更新本文件
  - 触发条件：
    - 新增模型输入
    - 模型 observation / feature set 版本升级
    - 共享读取方式变化
    - 测试门槛变化

- 若发生以下变化，必须同步更新本文件
  - `LGBM feature_set_version` 变化
  - `RL observation schema version` 变化
  - 共享派生层新增/删除
  - 特征接入纪律变化

- README 入口要求
  - `README.md` 必须保留本文件入口
  - 新窗口 / 新 AI 应能在仓库首页附近看到该入口

## 13. 当前建议的执行口径（2026-03-26）

- 建议保留的高价值特征族
  - `market_env`
  - `sector heat / sector summary`
  - `stock_behavior`
  - `fina PIT`
  - 量价趋势 / 风险收益结构

- 建议优先提速而不削弱能力的方式
  - 共享数据提前生成或整段缓存
  - 日级数据按日一次读取
  - 票级只做轻量现算

- 当前不建议的做法
  - 为了提速直接砍掉关键业务特征
  - 在训练主循环里临时做全市场汇总或全范围重读
