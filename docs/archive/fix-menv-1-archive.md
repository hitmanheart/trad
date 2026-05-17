# 文件路径：docs/archive/fix-menv-1-archive.md
# 文件名：fix-menv-1-archive.md
# 文件职责：压缩保留 MarketEnv / SectorEnv 旧状态分类路线的停止证据与防回流护栏；当前可执行主线看 `docs/archive/fix-menv-2-archive.md`。

# fix-menv-1-archive：MarketEnv / SectorEnv 旧路线停止证据（归档版）

## 结论小结（北京时间 2026-05-11 10:18）

- 本文件已压缩为历史归档，不再承担执行计划职责。
- 当前主线已切换到 `docs/archive/fix-menv-2-archive.md`：停止继续包装不可靠状态分类，改为把可追溯 raw facts 喂给 RL。
- 旧路线不得恢复为正式 RL observation、reward、action、label、serving、订单、仓位、Team Gate 或 selector registry 输入。
- 保留本文件的唯一目的：解释“为什么停、停在哪、以后怎么防止旧路线回流”。

## 旧路线为什么停止

- `MarketStateLayeredShadow v0`：解释性更像人话，但没有证明比正式 KM Top1 更能赚钱或更稳定。
- `P0.5` 趋势共振：代表读数 `formal_consensus_flip_count=2`、`resonance_consensus_flip_count=6`，共振反而更容易翻。
- `P0.6` raw score EMA：代表读数 `formal_consensus_flip_count=2`、`score_smoothed_consensus_flip_count=3`，平滑后仍未更稳。
- `P1` 草案：`jump_rate`、`multi_index_consensus` 未赢，触发硬退出。
- `SectorEnv governed-safe`：只能作为 tmp/no-write 研究样本，不能证明历史板块状态可直接接正式链路。

## 当前有效护栏

- 禁止恢复旧标签市场、旧 MarketEnv 五轴主链、第二套 SectorEnv 状态主链。
- 禁止把 `long_term_background / recent_tempo / trend_phase / resonance_level` 等分层字段改名后接入正式消费者。
- 禁止把 `score_ema3_ema5_raw_v1` 趋势 override 改名后接入 `_analyze_trend`、daily facts、active pointer 或 RL。
- `sector_heat_resonance_level_code / sector_heat_trend_phase_code` 只能历史诊断展示，不得作为 RL 输入、板块阶段答案或交易暗示。
- 删除或恢复任何旧路线代码前，必须先确认 Git 追踪状态、消费者引用、替代入口和 Docker 验证命令。

## 与 `docs/archive/fix-menv-2-archive.md` 的关系

- `fix-menv-1-archive.md`：只回答旧路线为什么停止。
- `docs/archive/fix-menv-2-archive.md`：回答 raw facts to RL 新路线、v10/v10.1/v10.2 observation、退役边界和防回流测试。
- 若未来继续治理 MarketEnv / SectorEnv，默认从 `docs/archive/fix-menv-2-archive.md` 和项目契约文档进入，不再扩写本文件。

## 删除/移动条件

- 当前不建议继续移动位置：`README.md`、`PROJECT_CONTRACTS.md`、`docs/archive/fix-menv-2-archive.md` 和部分 validation 文案仍引用本文件名。
- 若未来要移动到 `docs/archive/`，必须先同步更新所有 `fix-menv-1-archive` 引用，并跑相关文档/契约测试。
- 若某段内容既不影响回退、不影响删除、不影响防回流，就不再追加到本文件。
