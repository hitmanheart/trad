# zservices 职责收口专题索引

## 文件职责

- 文件路径：`docs/tech_debt/zservices_governance.md`
- 文件名：`zservices_governance.md`
- 文件职责：记录 zservices 过度膨胀问题的当前判断、五域职责边界、canonical 收口规则和高风险暂停区。

## 结论小结

- `zservices` 过度膨胀问题真实存在，但治理目标不是机械降行数。
- 正确目标是让消费者按 `canonical service / readout diagnostics / research sandbox / CLI-scheduler adapter` 读到明确入口，避免服务层继续变成万能桶。
- 本专题仅整理架构治理状态，不改业务代码、不迁移目录、不接入正式交易、训练、资金、订单、仓位或调度主链。

## SSOT 与验证入口

- 五域职责地图：`docs/architecture/zservices_three_layer_map.md`
- 完整历史归档：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 主技术债入口：`docs/tech_debt_governance.md`
- import-linter：`lint-imports --config pyproject.toml`

## 当前五域读法

- `trading`：正式交易计划、Team Signals、Position Sizing、replay、只读 diagnostics 混杂，必须继续区分正式主链和 readout/research 壳。
- `preflight`：readout、offline eval compare、research replay sandbox、asset manifest、governance inventory 已有多个 canonical index 入口，是当前最适合继续做消费者收口的区域。
- `training`：训练 runtime、metadata、shadow/readout、模型产物和 registry 高度耦合，不能为降行数触碰 reward/observation/action/latest/history/manifest。
- `data`：下载 core、gap analysis、asset index、web adapter/readout 混在同域，后续只能先收只读 readout 和 canonical import surface。
- `jobs`：正式 scheduler request、handler、readout、offline eval task 混杂，不能改正式 request 消费者和调度入口。

## 已完成状态

- 已补 `docs/architecture/zservices_three_layer_map.md` 作为五域职责地图。
- preflight 已完成多批 canonical consumer 收口与防回流护栏。
- 2026-06-21 追加：`redis_readout_cache_service` 已纳入 `zservices.preflight.readout.index_service` canonical 导出；`zui/services/catalog_cache.py` 与 `tools/diagnostics/read_redis_readout_cache_status.py` 已迁移到 canonical 入口。`zui/pages/system_overview_page.py` 仍保留可选模块级降级导入，原因是页面层依赖 Redis 不可用时的 None 降级语义，后续若迁移必须单独验证 UI fallback。
- data/jobs/trading replay 已完成部分 canonical import surface 收口或 guard。
- trading plan 生成链已锁定暂停区，防止为了降行数继续拆正式语义。

## 继续治理规则

- 每次只选一个低风险边界。
- 优先迁移 facts-only diagnostics、readout helper、artifact 组装壳、CLI report/progress helper。
- 只迁 import surface 或薄壳时，必须保持参数、返回值、输出路径、schema、写盘语义不变。
- 迁移后补消费者 guard 或 AST 防回流测试。

## 高风险暂停区

- 订单、资金、仓位、risk hard limits。
- Team Signals 正常融合路径。
- Position Sizing 正常 apply 路径。
- TradingPolicy、market regime cap、posterior shrink、Bayes calibration。
- 训练 reward、observation、action、训练参数、registry、manifest/latest/history、模型产物。
- data core、schema、缓存/数据库写入。
- jobs 正式 request 消费者和调度入口。

## 业务不受影响边界

- 不做跨域大搬迁。
- 不做目录结构重排来追求行数下降。
- 不把 research/diagnostics 接入正式交易、训练、资金、订单、仓位或调度主链。
- 所有 canonical 收口必须先证明只是入口收口，不改变业务输出。

## 后续建议

- 优先继续 preflight/readout/research sandbox 的消费者收口。
- trading/training/jobs/data 的核心路径先冻结，只补读板、guard 和文档边界。
