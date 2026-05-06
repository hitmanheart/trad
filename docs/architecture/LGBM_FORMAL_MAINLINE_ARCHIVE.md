<!--
文件路径：docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md
文件名：LGBM_FORMAL_MAINLINE_ARCHIVE.md
文件职责：归档 `fix-lgbm-2.md` 的阶段结论、正式主线边界、已落地能力与剩余治理项，替代根目录历史阶段文档。
-->

# LGBM 正式主线收口归档

## 0）文档使用说明（防脑裂必读）

- 当前文档状态
  - 状态：`已归档；18m 正式主线与自动晋级已落地；本文档保留阶段结论与少量后续治理提醒`
  - 当前阶段：`归档态：18m 正式主线收口完成`
  - 当前主目标：让后续 AI 和新人知道 `18m LGBM` 为什么成为正式主线、哪些能力已经落地、哪些治理项若要重开必须重新立项。
  - 当前版本锚点（实施前必须认清）
    - 当前正式候选设计版本：`stock_selection_lgbm_fix_lgbm_2_v1`
    - 当前正式候选特征版本：`stock_selection_features_v5`
    - 当前标签族版本：`label_v7`
    - 当前正式训练 profile：`stock_selection_lgbm_profile_18m_td84_msw_soft_v1`
    - 当前不是“一个模型服务全部 trader”，而是“共享一次历史扫描 + 每个 trader 单独训练一套 LGBM 模型”

- 本文档适用边界
  - 本文档只负责：
    - LGBM 第二阶段收口归档
    - 正式主线边界说明
    - 剩余治理项与冻结边界提示
  - 本文档不直接负责：
    - 改 RL 主线
    - 改仓位层
    - 再新增一条 `SL vs LGBM` 自动 compare 主链

- 实施规则
  - 任何人后续判断当前正式口径，必须先看：
    - `README.md`
    - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
    - `docs/architecture/MODEL_VERSION_REGISTRY.md`
    - 本文档
  - 若代码现状与本文档冲突：
    - 先补“现状事实/偏差说明”
    - 再改代码
    - 禁止一边改代码一边临时改口径

- 当前归档定位
  - 本文档不再作为根目录活跃施工清单
  - 若未来要重开更大 `LGBM` 方案，应以当前正式版本契约和新证据重新立项，不直接复活本归档原工作流

## 1）结论小结

- 我们想做什么（目标）
  - 不再把 `fix-lgbm-2` 当成“大包二期开工单”，而是把它收口成少量真正值得做的事项：
    - 补更直白的赚钱观测指标
    - 清掉旧 `SL baseline / compare / 24m` 误导入口
    - 删除确认无消费者的旧残留
  - 目标不是继续堆复杂度，而是让后续 AI 和新人更容易看明白“当前正式主线是什么、还有哪些事真的值得做”。

- 为什么要做（贴近炒股赚钱）
  - 现在真正影响判断的，不是“还能不能再想出更多增强点”，而是：
    - 报告能不能更直白告诉你未来 `5/10/20` 天有没有赚钱潜力；
    - 文档和入口会不会继续把人带回已经过时的 `SL baseline / 24m` 口径；
    - 项目里会不会继续留着旧分支，让后面的人重复做已经不值得做的事。
  - 如果这些口径不先收干净，后面即使继续优化模型，也容易把时间花在“重复解释旧误差”上，而不是把精力用在更接近赚钱的改进上。

- 做完如何判断有没有用（可执行验收）
  - 正式注册表、训练 manifest、UI、README 里都能稳定看到：
    - 当前正式主线=`18m LGBM`
    - 当前训练 profile=`stock_selection_lgbm_profile_18m_td84_msw_soft_v1`
    - 周训完成后自动把新 manifest 写入 `stock_selector_registry`
    - `runtime_data/stock_selector_auto_promotion_last.json` 会落下“已生效、待知悉”的通知
    - 旧 `SL baseline / compare` 不再被当成正式主链入口

- 本轮复核结论（北京时间 `2026-04-03`）
  - 自动晋级绑定与 `18m` 正式主线已经在 README 与当前运行口径里落地
  - 当前真正值得保留的，只剩“观测指标补强 + 旧入口清理 + 死分支删除”这类低风险治理提醒
  - 时间衰减样本权重、市场状态软加权、`18m/24m` 长链路对照、标签族再次大改，当前都不建议继续作为活跃主线推进

## 2）Step 1：需求理解

- 业务目标
  - 让 LGBM 更像一个“给不同 trader 提供更合适股票”的选股官，而不是只会给统一分数的黑箱排序器。

- 影响模块
  - 训练入口：`zservices/training/lgbm_training_runtime.py`
  - 数据集构建：`zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
  - 标签定义：`share/utils/stock_selection_supervised_features.py`
  - 生产评分：`strategies/stock_selector_lgbm_ranker.py`
  - 训练工具入口：`tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
  - 版本/契约：`share/contracts/model_version_contracts.py`、`docs/architecture/MODEL_VERSION_REGISTRY.md`

- 输入输出
  - 输入：本地 SSOT 日线、基本面、行业、margin、财务 PIT、market_env、stock_behavior
  - 输出：每个 trader 单独一套 LGBM 模型，以及能解释“为什么这版是当前正式主链”的版本/绑定证据

- 与系统长期演化关系
  - 本次属于“扩展现有 per-trader LGBM 主线”
  - 不另起新的模型框架
  - 不把选股层和仓位层混在一起

## 3）Step 2：方案对比

- 推荐方案（最省心）
  - 保持“每个 trader 单独训练一套 LGBM 模型”的现结构
  - 先做三件事：
    - 补多 horizon 收益/超额收益评估口径
    - 引入时间衰减样本权重
    - 只把市场状态相似度加权作为第二阶段软增强

- 备选方案（更强但更复杂）
  - 改成一个多任务/多头模型，同时服务 `stable / trend / opportunistic / explorer`
  - 同时引入多 horizon 联合目标、市场状态条件化和 trader 风格条件编码

- 为什么当前不推荐备选方案
  - 当前项目已经形成：
    - 共享一次历史扫描
    - 每个 trader 各训一套模型
  - 这是一个很好的“低复杂度 + 可解释 + 易比较”结构。
  - 现在直接改成一个总模型，会让你很难回答“到底是 trader 差异消失了，还是标签变坏了，还是共享模型在互相拖累”。

## 3.1）Step 3：关键确认点（本轮设计结论）

- 确认点 1
  - 当前项目已经不是“一个 LGBM 模型兼顾所有 trader”
  - 真实现状是：`每个 trader 一套模型`
  - 共享的只是历史扫描和特征构建最重的一层

- 确认点 2
  - `future_5d / 10d / 20d` 收益指标应该有
  - 但第一阶段建议先把它们做成：
    - 训练报告指标
    - compare 指标
    - 样本分析指标
  - 不建议第一步就把 3 个 horizon 一起硬塞成训练主标签
  - 超额收益基线先固定为：
    - `equal_weight_candidate_pool`
  - 人话：先回答“有没有跑赢同一批候选票等权乱拿”，不要一开始就把超额收益基线写成好几套，避免后续报告难读

- 确认点 3
  - 时间衰减样本权重值得做，且优先级高于“市场状态相似度加权”
  - 因为时间衰减更稳、更容易解释、也更符合“最近市场更有参考价值”

- 确认点 4
  - 市场状态相似度加权可做，但必须是软加权，不应做硬门禁
  - 因为 `market_env` 虽然已有 daily facts 和 confidence，但它本质上仍是一个会随日变化的状态识别层，不能过度信任

- 确认点 5
  - 当前正式训练窗口固定为 `18 个月`
  - 保留训练窗口参数化能力，但不再保留 `24 个月` 正式口径
  - 不建议继续默认吃过长历史，避免早期市场环境把模型拖偏

## 4）Step 4：反脑裂调研摘要

- 使用的检索关键词
  - `TRADER_HORIZON`
  - `label_family`
  - `LGBMRanker`
  - `model.fit`
  - `sample_weight`
  - `market_env`
  - `stock_selector_lgbm_ranker`
  - `stock_selection_lgbm_profile_18m_td84_msw_soft_v1`
  - `MODEL_VERSION_REGISTRY`

- 关键命中摘要
  - `zservices/training/lgbm_training_runtime.py`
    - 当前 `TRADER_HORIZON={"stable":12,"trend":10,"opportunistic":5,"explorer":5}`
    - 当前已经按 trader 循环分别训练
    - 当前 `model.fit(...)` 没有传 `sample_weight`
    - 当前训练窗口固定为：
      - train：`202211 -> 202410`
      - val：`202411 -> 202510`
      - test：`202511 -> 当前本地最大月份`
  - `share/utils/stock_selection_supervised_features.py`
    - 当前已经按 trader 固定不同 `label_family`
    - 已有 `quality_guard_v2 / trend_retention_v2 / asymmetric_offense_v2 / discovery_balance_v2`
  - `strategies/stock_selector_lgbm_ranker.py`
    - 生产侧会按 `trader_type` 读取对应模型文件
    - 这说明当前不是“一个模型服务所有 trader”
  - `market_env`
    - 当前已有 daily facts、confidence、risk_level、trend_strength 等正式字段
    - 更适合先做软权重，不适合直接做硬过滤

## 5）当前结构 → 目标结构

- 当前结构
  - 共享一次历史扫描
  - 4 个 trader 分别训练 4 个 `LGBMRanker`
  - 每个 trader 使用不同标签族和 horizon
  - 当前训练不使用样本时间权重
  - 当前训练不使用市场状态相似度样本权重

- 目标结构
  - 保持“共享扫描 + per-trader 单模”不变
  - 新增：
    - 多 horizon 评估指标
    - 时间衰减样本权重
    - 市场状态相似度软权重
    - 参数化的 `18 个月主训练窗口`
    - 参数化的 `24 个月对照窗口`

- 迁移动线
  - 第 1 段：先补版本与评估契约
  - 第 2 段：引入时间衰减权重
  - 第 3 段：引入市场状态相似度权重
  - 第 4 段：做 18m vs 24m compare
  - 第 5 段：只在证据稳定后才讨论是否继续更复杂的多目标标签
  - 强约束：`18m / 24m` 必须通过**同一训练入口 + 不同参数**实现，禁止再新增第二套长期并行训练脚本

## 6）对你 1–4 点建议的逐条评估

### 6.1）关于“未来 5/10/20 天收益、超额收益指标”

- 结论
  - **采纳，但第一阶段先采纳为评估指标，不直接全部采纳为训练主标签。**

- 支持点
  - 你说的方向是对的：只看单一排序分，太难回答“短中期到底会不会赚钱”。
  - 当前每个 trader 其实已经有自己的持有 horizon，但报告口径还不够直白。

- 推荐落地方式
  - 先新增以下评估指标：
    - `future_return_5d`
    - `future_return_10d`
    - `future_return_20d`
    - `future_excess_return_vs_equal_weight_5d`
    - `future_excess_return_vs_equal_weight_10d`
    - `future_excess_return_vs_equal_weight_20d`
  - 第一阶段只用于：
    - 训练 manifest
    - compare 报告
    - 数据集诊断报告
  - 第二阶段再决定是否把其中一部分转成新的标签族

- 为什么先不直接做多标签训练
  - 现在主线是 `LGBMRanker`
  - 它最擅长的是“同一天截面里谁更值得排前面”
  - 如果一下子让它同时背太多 horizon 目标，后面会更难判断收益变好到底是标签真改善，还是只是噪声碰巧更大

### 6.2）关于“一个模型能否兼顾不同 trader”

- 结论
  - **当前项目已经不是一个模型兼顾所有 trader，而是每个 trader 一套模型；这个设计我建议保留。**

- 当前真实现状
  - 训练时：按 trader 分别训练
  - 生产时：按 trader_type 分别加载对应模型
  - 共用的只是“最重的那层历史扫描和特征准备”

- 为什么这个设计更适合当前项目
  - `stable`、`trend`、`opportunistic`、`explorer` 的赚钱节奏本来就不同
  - 如果强行让一个模型同时服务 4 个风格，很容易把稳健和进攻的选股逻辑搅在一起
  - 当前“分模型 + 共享扫描”的结构，已经是兼顾效率和风格差异的较优解

- 结论延伸
  - 不建议改成“一个统一大模型”
  - 建议继续沿用：
    - 共享一次 dataset build
    - 每个 trader 单独标签
    - 每个 trader 单独训练一套模型

### 6.3）关于“时间衰减样本权重 + 训练窗口不超过 2 年”

- 结论
  - **强烈建议采纳。**

- 当前问题
  - 现在训练窗口从 `2022-11` 拉到现在，跨度偏长
  - A 股市场风格切换明显，太老的样本容易把模型拉向过时经验
  - 当前 `fit()` 没有 `sample_weight`，说明“最近样本更重要”这件事还没进模型

- 推荐方案（最省心）
  - 主训练窗口：`18 个月`
  - 对照训练窗口：`24 个月`
  - 采用指数衰减（半衰期，人话：过一段时间样本重要性减半）
    - 公式：`w_t = clip(w_min, w_max, exp(-ln(2) * age_days / half_life_days) * scale)`
  - 推荐参数
    - `half_life_days = 84`（约 4 个月）
    - `scale = 2.0`
    - `w_min = 0.35`
    - `w_max = 2.00`

- 对应的大致权重感觉
  - 最近 `1` 个月：约 `1.7 ~ 2.0`
  - 最近 `1–3` 个月：约 `1.2 ~ 1.7`
  - 最近 `3–6` 个月：约 `0.8 ~ 1.2`
  - 最近 `6–12` 个月：约 `0.5 ~ 0.8`
  - 更早：逐步压到 `0.35` 下限

- 为什么我不建议你最开始给到 `3.0`
  - 3.0 会让最近一个月样本话语权过重
  - 一旦这个月刚好碰上短期风格异常，模型容易被拉偏
  - 对当前项目最稳的是“明显偏向近期，但不要极端”

### 6.4）关于“市场状态相似度加权”

- 结论
  - **建议采纳，但排在时间衰减之后，作为第二阶段软增强。**

- 当前基础是否具备
  - 当前 `market_env` 已经不是空想法
  - 已有 daily facts、state code、confidence、risk_level、trend_strength 等正式字段
  - 说明技术上可以做

- 风险点
  - `market_env` 属于状态识别层，不是绝对真相
  - 状态可以日级变化
  - 如果一上来给太重权重，可能把“识别误差”放大成训练偏差

- 推荐方案（最省心）
  - 只做软权重，不做 hard filter
  - 推荐权重范围：
    - 高相似：`1.20 ~ 1.25`
    - 中相似：`1.05 ~ 1.10`
    - 明显不同：`0.88 ~ 0.95`
  - 不建议上来就 `1.5 / 0.8`

- 推荐计算方法
  - 先比较概率市场描述：
    - `market_env_probability_top1`
    - `market_env_probability_top2_margin`
    - `market_env_prob_trend_up / market_env_prob_trend_down / market_env_prob_neutral`
  - 再乘以：
    - `min(sample_confidence, current_confidence)`
  - 人话：状态像不像，不只看类别相同，还要看这次判断自己有没有把握

- 推荐顺序
  - 先做时间衰减
  - 再做市场状态软加权
  - 不建议两者第一次同时大改，否则很难知道到底哪一个起作用

## 7）推荐实施方案（最终建议）

- 我的支持结论
  - **支持你的 1–4 点方向**
  - 但实施顺序必须调整成：
    - 先补评估指标
    - 再补时间衰减
    - 再补市场状态软加权
    - 最后再评估是否要改标签族
  - 训练窗口 `18m / 24m` 不应做成两套脚本
  - 应该只是在现有训练入口上新增参数，例如：
    - `--train-window-months 18`
    - `--train-window-months 24`

- 不支持的点
  - 不支持把当前架构理解成“一个 LGBM 同时兼顾全部 trader”
  - 因为项目现状不是这样
  - 也不支持现在改成“一套统一总模型”

## 8）Step 5：契约优先（Contract First）

- 需要新增/修订的关键契约
  - 训练 manifest 必须新增
    - `train_window_months`
    - `sample_time_decay_enabled`
    - `sample_time_decay_half_life_days`
    - `sample_time_decay_weight_min`
    - `sample_time_decay_weight_max`
    - `market_state_weight_enabled`
    - `market_state_weight_profile`
    - `dataset_weight_summary`
  - compare 报告必须新增
    - `future_return_5d/10d/20d`
    - `future_excess_return_vs_equal_weight_5d/10d/20d`
  - 版本规则建议
    - 只改训练权重，不改特征：优先升级 `design_version`
    - 改标签公式：升级 `label_family_version`
    - 改输入列：升级 `feature_set_version`

- 目标版本建议（实施时采用，不在本轮直接改代码）
  - 若仅加入时间衰减/市场状态权重：
    - `design_version -> stock_selection_lgbm_fix_lgbm_2_v1`
    - `feature_set_version -> stock_selection_features_v5`（保持）
    - `label_family_version -> label_v6`（保持）
  - 若后续标签族也改：
    - `label_family_version -> label_v7`

## 9）Step 6：集成设计

- 当前阅读说明
  - 本节已按“真正还值得做”重写
  - 当前只保留 `R1-R3` 三类低风险收口项；其余增强项一律视为冻结候选，不再作为当前活跃待办

- R1：补更直白的赚钱观测指标
  - 状态：`建议保留`
  - 工作项 R1-1：补 `future_return_5d/10d/20d`
    - 价值：让报告直接回答“短中期有没有赚钱潜力”
  - 工作项 R1-2：补 `future_excess_return_vs_equal_weight_5d/10d/20d`
    - 价值：避免只看绝对收益，看不清是否真的优于同池子乱拿
  - 工作项 R1-3：把上述指标写入 compare / manifest / 数据集诊断产物
    - 价值：后续 AI 复盘时更容易定位“赚钱弱”到底弱在哪个 horizon（持有期，人话：持股多久）上

- R2：清理旧口径与旧入口
  - 状态：`建议保留`
  - 工作项 R2-1：清掉 `SL baseline / compare / 24m 正式口径` 的误导文案
    - 价值：防止后续新人或 AI 继续把旧路线当成当前正式主线
  - 工作项 R2-2：统一 README / guide / registry 说明
    - 价值：降低后续维护时的脑裂概率

- R3：删除确认无消费者的旧残留
  - 状态：`建议保留`
  - 工作项 R3-1：核对旧脚本、旧参数分支、旧 compare 入口是否仍有正式消费者
    - 价值：减少后续重复调试无效分支
  - 工作项 R3-2：仅删除“已搜索命中、已确认替代路径、已完成 Docker 验证”的旧残留
    - 价值：在不误删主线的前提下，逐步净化项目

- 冻结项（当前不建议继续推进）
  - `时间衰减样本权重`
    - 当前判断：`已进入当前正式训练 profile，不应再作为独立二期开工项重开`
    - 原因：当前更需要的是保持正式参数稳定，而不是再次围绕它单独立项扩写
  - `市场状态软加权`
    - 当前判断：`已进入当前正式训练 profile，不应再作为独立二期开工项重开`
    - 原因：它对 `market_env` 质量敏感，若后续重开大改，容易把排查链条拉长
  - `18m / 24m` 长链路正式对照
    - 当前判断：`不再进入未来工作计划`
    - 原因：当前正式口径已收口到 `18m`，继续保留双窗口主线意义不大，也会让后续 AI 误以为 `24m` 仍是待推进方向
  - `标签族再次大改（仅指 LGBM 标签体系再次大改）`
    - 当前判断：`默认冻结`
    - 原因：复杂度高、牵动面大，当前应让主线先保持干净稳定；除非后续正式证据明确指向“主要瓶颈就是标签定义”，否则不建议重开

## 10）Step 7：验证与提交

- 单元测试（若后续继续实施 R1-R3，必须按需补）
  - `compare` 指标测试
    - 验证 `future_5d/10d/20d` 与超额收益字段存在
  - `manifest` / `registry` 留痕测试
    - 验证当前正式主线仍指向 `18m LGBM`
  - 清理前搜索与替代路径检查
    - 验证拟删除旧入口已无正式消费者

- 关键路径测试（必须走 Docker）
  - `LGBM` 正式训练（`18m` 主方案）仍可正常运行
  - 正式注册表继续绑定到 `18m manifest`
  - 生产选股 smoke test 不因清理旧入口而退化

- 业务验收标准
  - 报告里能直接看见未来 `5/10/20` 天收益与超额收益
  - README / guide / registry 不再把旧 `SL baseline / 24m` 说成当前正式主线
  - 清理后 Docker 验证仍通过，且没有误删当前 `18m LGBM` 活跃链路

## 11）停止条件（必须写清）

- 若 `R1-R3` 已完成，且 Docker 内主链验证正常
  - 本文档进入“可归档”状态，不再继续往里堆新的增强脑洞

- 若某个候选项需要引入新训练权重、新标签族或双窗口长期并行
  - 默认不在本文件继续实施
  - 必须先重新立项并给出独立证据

- 若某些旧脚本/旧参数确认已无消费者
  - 必须先补：
    - 搜索命中
    - 替代路径
    - Docker 验证命令
  - 再删除
