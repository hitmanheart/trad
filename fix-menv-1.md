# 文件路径：fix-menv-1.md
# 文件名：fix-menv-1.md
# 文件职责：记录 MarketEnv / SectorEnv 旧路线的停止证据、历史结论与退役索引；当前主线已转入 `fix-menv-2.md`。

# fix-menv-1：MarketEnv / SectorEnv 准确性专项（压缩版）

## 1）结论小结（北京时间 2026-05-07）

- 本文件已压缩为“历史台账 + 停止证据 + 退役索引”，不再保留逐轮流水账。
- 当前可执行主线已切换到 `fix-menv-2.md`；`fix-menv-1.md` 只保留旧路线的失败原因、停止条件和少量关键读数。
- 旧路线核心结论不变：`MarketStateLayeredShadow v0` / P0.5 / P0.6 / P0.6b / P1 均已触发停止，不再继续推进为正式 MarketEnv 分层主线。
- 后续若要继续看历史，只看这里的索引和关键证据，不再回读大量重复 no-write 细节。

## 2）压缩方案设计

| 分类 | 处理方式 | 保留原因 |
|---|---|---|
| 保留 | 结论小结、停止条件、关键证据快照、路线切换说明 | 需要证明为什么旧路线停掉 |
| 合并 | P8-P17、P10-P17 等重复历史研究段 | 这些内容已形成固定结论，不必逐段重复 |
| 迁到附录 | 低波标签研究链、分层样例的逐轮 no-write 日志 | 只需索引，不需把全部过程反复写在主文档 |
| 删除 | 大量重复的“谁消费它 / 推荐方案 / 备选方案 / 命令 / 逐轮读数” | 这些信息已被 `fix-menv-2.md`、`README.md`、`PROJECT_CONTRACTS.md` 吸收 |

## 3）当前仍有效的结论

- `fix-menv-2.md` 是当前主线：raw facts to RL、v10 observation、UI facts-only、退役清理都已迁到新方案。
- `fix-menv-1.md` 的角色改为“历史停止证据库”，不再承担新设计职责。
- 仍然有效的护栏：旧标签、shadow 不得接正式 RL、交易、仓位、Team Gate；删除前必须确认消费者和 Git 追踪状态。
- 当前不再建议继续在本文件里追加新阶段流水，只保留与停线、回退、退役有关的最小证据。

## 4）历史阶段索引（压缩附录）

| 阶段 | 结论 | 关键原因 | 当前状态 |
|---|---|---|---|
| P0 `MarketStateLayeredShadow v0` | 只读分层样例可做，但不足以证明优于 KM Top1 | 只能看起来更像“人话”，不能证明更稳或更能赚钱 | 停止作为正式分层主线 |
| P0.5 趋势轴多周期共振 | 失败 | 共振翻转更多，不能替代正式趋势轴 | 仅保留 no-write 负例证据 |
| P1 前草案读板 | 失败 | `jump_rate`、`multi_index_consensus` 未胜出 | 触发硬退出 |
| P0.6 raw score EMA 平滑 | 失败 | 翻转未下降，`turn_capture` 还下降 | 不能作为正式替换 |
| P0.6b 组合平滑候选 | 未证明更优 | 仍不能证明比正式趋势轴更稳 | 只保留讨论证据 |
| P1 路线状态修订 | 已完成 | 旧分层路线按硬退出条件停止 | 转入新主线 |
| SectorEnv governed-safe v0 | 仅可做 tmp/no-write 样本积累 | 只能验证板块 resonance / phase / breadth 是否有历史分层价值 | 不接 RL、计划生成、订单、仓位、Team Gate |
| 低波标签研究链 P10-P17 | 已形成研究台账 | 证明边界不确定、修复上下文、年度反转等只适合研究，不适合正式接线 | 作为历史附录保留 |

## 5）关键证据快照

- `P0.5` 代表性读数：`formal_consensus_flip_count=2`，`resonance_consensus_flip_count=6`，`breadth_aligned_rate=0.6`，结论是共振趋势更容易翻。
- `P0.6` 代表性读数：`formal_consensus_flip_count=2`，`score_smoothed_consensus_flip_count=3`，`breadth_aligned_rate=0.4`，结论是 raw score EMA 平滑也未更好。
- `P1` 草案读板：`jump_rate` 和 `multi_index_consensus` 未赢，且整体只赢解释性，不足以进入正式 P1。
- `score_ema3_ema5_raw_v1` 候选：`turn_capture_rate_mean` 下降，不能作为正式 `_analyze_trend` 替换候选。
- `SectorEnv governed-safe` 数据供需：若 2026-03-01 前成分历史不可证明，必须降级 research-only。

## 6）路线切换说明

- 旧路线结论已经稳定：继续给 MarketEnv / SectorEnv 加分层读法，收益不确定，反而有放大噪声和脑裂的风险。
- 新路线结论已经写入 `fix-menv-2.md`：直接把原始事实喂给 RL，停止把不可靠中间状态包装成正式输入。
- 因此，`fix-menv-1.md` 以后只回答“为什么停、停在哪、历史证据是什么”，不再回答“下一步如何做”。

## 7）附录：压缩后保留的历史索引

### A. MarketStateLayeredShadow v0 相关

- 保留的核心信息：P0 样例、P0.5 共振失败、P0.6 raw score EMA 失败、P0.6b 组合平滑仍未证明更优、P1 硬退出。
- 迁移到附录的内容：逐轮 no-write 命令、逐窗口读数、重复的推荐方案/备选方案文本。
- 不再保留的内容：同一结论在多个章节里的重复描述。

### B. `fix-menv-1` 低波标签研究链

- 保留的核心信息：P10-P17 已证明低波标签治理更像研究台账，不适合作为正式接线方案。
- 迁移到附录的内容：P11/P12/P13/P14/P15/P16/P17 的逐轮展开、样本行、窗口验证、研究读板详细字段。
- 不再保留的内容：每一轮重复出现的“谁消费它 / 不消费它 / 推荐方案 / 备选方案”。

### C. SectorEnv governed-safe 样本积累

- 保留的核心信息：只允许 tmp/no-write；输入复用 `sector_env_validation`、`ths_daily`、`ths_member`、`SectorFeatureProvider`；输出只能写 `runtime_data/tmp/sector_env_governed_safe_samples/`。
- 迁移到附录的内容：逐日样本设计的重复阐述、历史样本读数和长篇验证叙述。
- 不再保留的内容：把样本积累写成正式消费者或新主链的所有描述。

## 8）停止条件

- 如果未来要恢复旧标签市场、旧 MarketEnv 五轴主链、或第二套 SectorEnv 状态主链，停止。
- 如果要把本文件重新写回正式执行方案，停止；正式方案应继续只看 `fix-menv-2.md`。
- 如果某段内容既不影响回退、也不影响删除、也不影响新主线，就不应再留在 `fix-menv-1.md`。
- 删除/压缩前必须确认消费者和 Git 追踪状态；不得为了关键词清零删除安全护栏。
