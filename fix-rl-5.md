# 文件路径：fix-rl-5.md
# 文件名：fix-rl-5.md
# 文件职责：记录“RL 泛化增强 + 市场环境输入健康收口”的业务目标、关键事实、阶段计划、工作项状态、测试与清理要求，避免后续围绕 same_pool/new_pool、market_env、sector_env 再次脑裂推进。

创建日期：2026-03-23
状态：🟩 Phase 0~5 已完成；已完成代码实现、容器测试、market_env 正式重训与一轮 `new_pool` 轻量回归验证

约束（最高优先级：`DESIGN.md`）：
- 本文档只收口“RL 泛化增强主线”与其直接依赖的环境输入健康问题，不扩张到新的交易大脑、额外模型家族或新的评估体系大重构。
- 本文档优先解决“为什么换股票池后 repeat2 容易变差、怎样让 RL 在不同市场/股票池里也能赚钱”。
- 本文档必须区分两层语义，禁止混写：
  - `market_env 模型内部 19 维特征`（人话：市场环境模型自己训练时看的材料）
  - `RL 最终看到的 6 维市场环境 observation`（人话：真正送进 RL 训练状态里的市场环境简化信号）
- 本文档要求后续所有实现同步修订测试，避免测试把生产代码意外拉回旧设计；并持续检查废弃脚本/旧兼容代码是否应删除。

---

## 0）结论小结（先给可决策版本）

- 我们想做什么（目标）
  - 把当前 RL 训练从“same_pool 能学稳、new_pool 容易失真”的状态，推进成“换股票池、换行情切片后也更能赚钱”的泛化训练体系。
  - 同时补齐市场环境 / 板块环境输入的健康检查、版本留痕、报告展示，避免 RL 表面上“带了环境信息”，实际上吃到的是过时、弱化或静默降级的数据。

- 为什么要做（贴近炒股赚钱）
  - 真正能赚钱的交易员，不应该只会在一套固定教材里做题；换一批票、换一段行情，也应该比普通策略更会保命、更会抓机会。
  - 如果市场环境输入本身不准、版本不清、训练和推理口径不一致，RL 学到的就可能是“假规律”，一到新股票池就失灵。

- 做完如何判断有没有用（验收）
  - 训练前：能明确看到 `market_env / sector_env` 是否 ready、版本是什么、缓存最晚交易日是什么、有没有静默降级。
  - 训练后：`new_pool` 下的 repeat2 不再系统性恶化，至少比当前更稳。
  - 读板上：人和 AI 都能一眼看出“这轮训练到底有没有吃到正式环境输入、环境输入是否可信、这次结果更像输入问题还是算法问题”。

---

## 1）业务目标

- 目标 1：让 RL 持续进步时，不再被“股票池一换就失真”的泛化问题卡住。
- 目标 2：让市场环境 / 板块环境输入真正成为 RL 的有效帮助，而不是“看起来接通了，实际上信息质量不够”。
- 目标 3：把 same_pool/new_pool 诊断结论、环境输入健康、训练报告、测试约束写成统一口径，减少未来不同窗口、不同 AI、不同脚本的理解偏差。

---

## 2）当前关键事实（防脑裂，先讲清现状）

### 2.1 已确认的训练业务事实

- `same_pool` 诊断已证明：
  - repeat2 不是天然会把模型练坏；
  - 主矛盾更像是“换股票池/分布变化后的泛化能力不足”。
- 人话：
  - 固定教材下，模型大体还能继续学；
  - 换一批股票后，更容易失真。

### 2.2 RL 当前到底看什么环境输入

- RL 最终看到的市场环境字段，当前是 `6` 维：
  - `market_environment_code`
  - `market_env_confidence`
  - `market_risk_level_code`
  - `market_trend_direction_code`
  - `market_trend_strength`
  - `market_volatility_state_code`
- 人话：
  - RL 不是直接吃 market_env 模型内部那 `19` 维原始特征；
  - 它吃的是 market_env 输出后再编码的 `6` 个字段。

### 2.3 MarketEnv 模型内部当前事实

- 当前 active `market_env` 模型特征 profile 是 `expanded_v1`。
- 当前 active `market_env` 模型内部入模特征是 `19` 维，来自：
  - 技术指标
  - 波动率
  - 成交量
  - concept / 板块热度相关字段
- 当前正式日级缓存指针：
  - `runtime_data/market_env_daily_facts_last.json`
- RL 训练优先读取的是该正式缓存，而不是每次临时逐日重算。

### 2.4 当前环境输入是否已经真正接通

- 最新 `same_pool` 训练 manifest 事实显示：
  - 历史 manifest 中 `observation_schema_version = d1_observation_v3`
  - 按当前统一版本治理，这条正式主线现在记为 `d1_observation_v4`；旧 manifest 继续按历史兼容读取
  - `observation_builder_id = seat_portfolio_env_v1`
  - `feature_set_id` 已包含 `sector14 + cyq4 + market6`
- 板块特征覆盖率：
  - 关键非空比例约 `99%+`
- 市场环境特征覆盖率：
  - `confidence_nonnull_ratio = 1.0`
  - `active_model_version_ratio = 1.0`
- 结论：
  - 当前不是“环境输入没接进去”；
  - 当前更像“接进去了，但 market_env 自己内部仍有质量/一致性问题，需要治理”。

### 2.5 当前最容易脑裂的边界（必须写死）

- `market_env 模型 19 维` 有问题
  - 不等于 `RL 的 6 维环境 observation` 没接通。
- `sector_env calibration` 顶层快照目前不稳定/不完整
  - 不等于板块特征本身完全没数据。
- `same_pool` 结果更好
  - 不等于 RL 已经会泛化。
- `new_pool` 之前结果更差
  - 不等于继续训练机制本身一定错误。

---

## 3）对 `777.md` 的评估结论（属实 / 不完整 / 可借鉴点）

### 3.1 总体判断

- 结论
  - `777.md` **有较高参考价值**，尤其对 `market_env` 模块内部老问题的定位是有帮助的。
  - 但它**不完整**，且有一个关键混淆：
    - 它把 `market_env 内部 19 维问题`
    - 与 `RL 最终 6 维 observation 是否可用`
    - 部分混在了一起。

- 人话
  - 它指出了“市场环境模型自己学得不够好”的问题；
  - 但不能直接说成“RL 现在根本没市场环境输入可用”。

### 3.2 逐条评估

- 结论 1：**训练 / 推理特征不匹配**
  - 判断：**基本属实，且是高优先级问题**
  - 证据：
    - `zservices/market_env/training_runtime.py` 明确写的是 `MarketEnv index-only training`
    - `zcore/market_env/feature_engineering.py` 与 `zservices/market_env/model_feature_contract.py` 的 active 19 维里，仍包含多项 `concept_*` 特征
    - 训练时 `sector_daily_data` 没进入正式训练主链，这些 concept 特征大概率长期是空/零
  - 需要修正文案：
    - 这条问题主要是 **market_env 模型内部训练/推理不一致**
    - 不是 “RL 的 6 维 observation 直接有 7 维废掉”
  - 是否借鉴：**必须借鉴**

- 结论 2：**趋势判断只用 RSI**
  - 判断：**属实，且高优先级**
  - 证据：
    - `zservices/market_env/market_env_judge_service.py::_analyze_trend()`
    - 当前仅使用 RSI > 70 / < 30 判趋势，上下界之外默认 `SIDEWAYS`
  - 影响：
    - RL 最终看到的 `market_trend_direction_code / market_trend_strength`
    - 很可能长期过于稀疏、过于保守
  - 是否借鉴：**必须借鉴**

- 结论 3：**`realized_volatility` 与 `historical_volatility` 是同一个值**
  - 判断：**属实**
  - 证据：
    - `zcore/market_env/feature_engineering.py`
    - 当前 `realized_volatility = volatility_features.get("historical_volatility")`
  - 影响：
    - active 19 维里有一维重复，浪费模型表达空间
  - 是否借鉴：**可借鉴，应顺手修**

- 结论 4：**`volatility ratio` 键名 bug**
  - 判断：**部分属实，但当前主链已有兼容兜底**
  - 证据：
    - `feature_engineering.py` 生成的是 `"volatility ratio"`
    - 下游多个位置已兼容读取：
      - `volatility_ratio` 或 `"volatility ratio"`
  - 影响：
    - 当前更像“命名不统一、容易埋雷”
    - 不像已经造成主链完全失效
  - 是否借鉴：**可借鉴，建议收口统一命名**

- 结论 5：**fallback 预测路径失效**
  - 判断：**属实，但当前不是主链最高优先**
  - 证据：
    - `zservices/market_env/market_env_judge_service_heavy_mixin.py::_fallback_prediction()`
    - 它读取 `features.technical_indicators / features.volatility_metrics`
    - 但传进来的对象是 `MarketStateFeatures`，并不天然有这些 dict 字段
  - 影响：
    - 只要 market_env 模型没加载成功，fallback 很可能退成过于中性/失真
  - 是否借鉴：**可借鉴，建议纳入 P1/P2**

### 3.3 `777.md` 的不完整点

- 它没有强调：
  - RL 最终看的不是 market_env 的 19 维，而是映射后的 6 维。
- 它没有强调：
  - 当前 RL 训练已经确实读到了正式 `market_env_daily_facts` 缓存，问题不在“有没有接”，而在“里面的信息质量够不够好”。
- 它没有强调：
  - 当前还缺少 `market_env` 预检 / 版本留痕 / 报告健康摘要，导致后续读板不够一眼清楚。
- 它没有强调：
  - `sector_env` 顶层 calibration 快照也应纳入训练留痕，否则板块热度/强弱的刻度来源不够透明。

---

## 4）推荐目标结构

### 4.1 当前结构 → 目标结构

- 当前结构
  - same_pool / new_pool 已能帮助诊断泛化问题；
  - RL 已接通 `market6 + sector14` 输入；
  - 但 `market_env` 内部特征契约、训练/推理一致性、预检与留痕还不够完善。

- 目标结构
  - 泛化训练、环境输入、读板报告三层统一：
    - 训练前：知道环境输入是否 ready、版本是什么、是否降级；
    - 训练中：确保 market_env 内部口径不再“训练一套、推理一套”；
    - 训练后：报告能明确区分“泛化问题”还是“环境输入问题”。

### 4.2 迁移动线

- 先做文档契约与事实收口
- 再做 `market_env` 输入健康与版本留痕
- 再修 `market_env` 内部几个确定属实的问题
- 然后把结果补进训练报告/系统工作台
- 最后再用 `new_pool` 做回归验收，而不是现在重复做旧诊断

---

## 5）工作阶段

### Phase 0：方案文档与事实收口

- 状态：已完成
- 目标
  - 把 same_pool/new_pool 诊断结论、环境输入事实、`777.md` 评审结果、下一步优先级统一收进一份方案文档。
- 工作项
  - [x] 创建 `fix-rl-5.md`
  - [x] 写清 RL 的 6 维环境输入与 market_env 19 维内部特征的边界
  - [x] 写清 `777.md` 哪些属实、哪些不完整、哪些建议可采纳
  - [x] 写清测试同步与废弃代码清理要求

### Phase 1：环境输入健康护栏（P1）

- 状态：已完成
- 目标
  - 在训练前和 manifest/报告里，明确知道环境输入是否可信，避免静默降级。
- 工作项
  - [x] 给 RL 训练补 `market_env` 预检摘要：
    - `ready`
    - `model_version_id`
    - `schema_version`
    - `cache_trade_date_max`
    - `feature_profile`
    - `feature_count`
  - [x] 若请求启用 `market_env`，但缓存缺失 / 版本异常 / 日期过旧：
    - 正式训练至少明确标红
    - 必要时阻断正式训练
  - [x] 给 manifest 顶层补稳定字段：
    - `market_env_model_version_id`
    - `market_env_daily_facts_path`
    - `market_env_daily_facts_trade_date_max`
  - [x] 给板块输入补稳定字段：
    - `sector_env_model_version_id`
    - `sector_env_calibration_ready`
    - `sector_env_calibration_source`
  - [x] 补对应测试，防止后续测试把预检与留痕再删回去

### Phase 2：`market_env` 内部一致性修复（P1 主体）

- 状态：已完成
- 目标
  - 修掉当前已经证实的 `market_env` 内部口径问题，让 RL 最终看到的 6 维环境信号更可信。
- 工作项
  - [x] 修复训练 / 推理特征不匹配
    - 已采用方案 A：active profile 收缩到 `index_core_v2`，只保留 index-only 训练主链里稳定存在、数值语义一致的 12 维特征
  - [x] 修复趋势判断只用 RSI
    - 升级 `_analyze_trend()`，综合 MACD / MA / 多周期收益
  - [x] 去掉 `realized_volatility` 与 `historical_volatility` 重复问题
  - [x] 统一 `volatility_ratio` 命名，删除 `"volatility ratio"` 旧歧义
  - [x] 修复 fallback 预测路径使用错误字段的问题
  - [x] 补充对应单测 / 回归测试
  - [x] 用新契约重训 `market_env` 正式模型，并刷新 `000001.SH / 000300.SH / 000905.SH` daily facts 正式缓存

### Phase 3：训练报告与工作台增强（P2）

- 状态：已完成
- 目标
  - 让人和 AI 读训练报告时，能立刻判断“这次差，是环境输入差，还是泛化能力差”。
- 工作项
  - [x] 在固定报告补“环境输入健康摘要”
  - [x] 在系统工作台补：
    - 当前 active `market_env` 版本
    - 当前 daily facts 指针
    - 最新 trade_date
    - `sector_env` calibration 状态
  - [x] 在 RL batch summary / handoff 里加环境输入摘要
  - [x] 测试同步修订，避免 UI / 报告测试继续按旧字段断言

### Phase 4：泛化回归验证（P3）

- 状态：已完成（轻量 `new_pool` 回归）
- 目标
  - 在修完输入健康与 market_env 一致性问题后，再做一轮 `new_pool` 回归验证。
- 工作项
  - [x] 重新跑一轮正式 `new_pool` 验证
  - [x] 比较 repeat1 / repeat2 是否比旧结果更稳
  - [x] 结合行为同质化与环境输入健康摘要，判断下一步是：
    - 继续加大泛化训练
    - 还是转去 reward / 搜索空间 / 股票池差异化层
  - 结果摘要
    - 轻量 batch：`runtime_data/tmp/rl_training_batch/78adad48fd01.json`
    - `stable` 的 `repeat1=new_pool`、`repeat2=new_pool` 均通过质量门与证据门
    - 最佳轮次仍是 `repeat1`，但 `repeat2` 没有出现“明显崩坏/直接失效”
    - 环境输入摘要已明确显示：`market_env=ready`、`profile=index_core_v2/12`、`src=daily_facts`

### Phase 5：废弃代码 / 脚本清理（贯穿式）

- 状态：已完成（本轮范围内）
- 目标
  - 减少“旧逻辑看起来还在、未来又被误用”的风险。
- 工作项
  - [x] 盘点 `market_env` 相关旧兼容路径是否仍需要
  - [x] 盘点旧 `baseline_v1 / expanded_v1` 注释、脚本、howto 是否存在误导文案
  - [x] 对已不再需要的诊断脚本/兼容函数建立删除清单
  - [x] 删除前同步修订测试，确保不是“测试还 patch 旧路径，所以不敢删”
  - 当前收口结果
    - active feature profile 只剩正式 `index_core_v2`
    - 旧 profile 名仅保留输入归一化兼容，不再作为正式运行口径对外传播

---

## 6）推荐方案与备选方案

### 推荐方案（最省心）

- 先不扩训练主链复杂度；
- 先补 `market_env / sector_env` 健康护栏与版本留痕；
- 再修 `market_env` 内部已证实的几个问题；
- 最后用一轮 `new_pool` 做回归验收。

- 优点
  - 风险小
  - 路径清楚
  - 更容易定位“修完到底有没有帮助 RL 赚钱”

- 缺点
  - 不能立刻得到更强 market_env 模型，只能先把基础打稳

### 备选方案（更强但更复杂）

- 直接把 `sector_daily_data` 正式接入 market_env 训练主链，并同步重训 market_env 模型
- 同时升级 trend analyzer、fallback、报告系统

- 优点
  - 理论上一步到位，market_env 内外一致性会更好

- 缺点
  - 改动面大
  - 验证链更长
  - 如果一次改太多，不利于判断哪项修复真正帮助了 RL 泛化

---

## 7）关键接口 / 契约说明

- `market_env` 正式缓存路径
  - `runtime_data/market_env_daily_facts_last.json`
  - `runtime_data/market_env_daily_facts/*.csv`

- RL manifest 后续应明确留痕的字段
  - `market_env_model_version_id`
  - `market_env_daily_facts_path`
  - `market_env_daily_facts_trade_date_max`
  - `market_env_feature_profile`
  - `sector_env_model_version_id`
  - `sector_env_calibration_ready`
  - `sector_env_calibration_source`

- 人话
  - 以后不只知道“训练开跑了”
  - 还要知道“训练到底是拿哪一版环境信息在学”

---

## 8）测试与回归要求（必须同步）

- 原则
  - 任何涉及 `market_env / sector_env / manifest / 报告 / 工作台` 的改动，必须同步修订测试。
  - 禁止为了让旧测试通过，继续保留错误业务语义。

- 最小测试清单
  - [ ] `market_env` 预检与版本留痕测试
  - [ ] `sector_env` calibration 留痕测试
  - [ ] `rl_training_runtime` manifest 字段测试
  - [ ] `show_rl_training_batch_summary` / handoff / workbench 报告字段测试
  - [ ] 若删除旧兼容逻辑，同步删/改 patch 旧路径的测试

- 容器口径
  - 所有正式验证默认使用 Docker 容器命令执行
  - 禁止用宿主机临时直跑结果代替正式验收

---

## 9）停止条件（做到什么算这一轮完成）

- 停止条件 1
  - `fix-rl-5.md` 内 Phase 1 / 2 / 3 完成
  - 报告与 manifest 已能清楚展示环境输入健康状态

- 停止条件 2
  - 修复后的 `market_env` 不再存在当前已证实的关键一致性问题：
    - 训练 / 推理特征不匹配
    - 趋势只看 RSI
    - fallback 读错字段

- 停止条件 3
  - 之后再跑一轮 `new_pool` 回归时，能够明确判断：
    - 泛化是否已有改善
    - 后续该继续加训练量，还是转向 reward / 搜索空间 / 股票池层

---

## 10）本轮明确不做的事（避免误解）

- 不在本轮直接重构整个 RL 训练主链
- 不把 `market_env` 的 19 维问题误写成“RL 的 6 维 observation 根本没接通”
- 不在未补健康护栏前就重复跑同口径 `new_pool` 诊断
- 不因为 `777.md` 提得多，就一次性把所有建议无差别全上
