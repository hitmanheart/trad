# 文件路径：docs/architecture/RL_TRADER_MAINLINE_ARCHIVE.md
# 文件名：RL_TRADER_MAINLINE_ARCHIVE.md
# 文件职责：归档“4 个 trader 正式主脑切到 RL incumbent、规则主脑退出正式主链”的收口结论、关键边界与历史来路，避免后续围绕 trader RL 主脑再次脑裂。

创建日期：2026-04-15
状态：🟩 已收口归档（根目录 `fix-traderrl.md` 已瘦身并并入本文；当前正式 trader 主脑迁移已完成，后续默认只保留完成态边界与追溯说明）

---

## 0）结论小结

- 我们想做什么（目标）
  - 把 `stable / trend / opportunistic / explorer` 这 4 个 trader 的正式交易主脑，统一收口到 `RL incumbent basket serving`，同时保留 `team fusion -> order builder -> offline_eval / promotion_evidence` 主链不变。

- 为什么要做（贴近炒股赚钱）
  - 如果训练系统已经很强，正式交易却还长期靠规则主脑出建议，就会出现“训练很先进、真钱主链还在用旧脑子”的脱节，RL 的投入难以真正转化成收益、回撤和仓位节奏改善。

- 做完如何判断有没有用（验收）
  - 当前正式 trader 建议来源必须能明确说明为 `RL incumbent`；
  - Docker 正式口径下，计划生成 / team fusion / order builder / offline_eval / promotion_evidence 相关测试通过；
  - 当前正式文档已把“规则主脑退出正式主链、RL incumbent 成为正式默认”写入 SSOT。

---

## 1）当前完成态（后续默认只看这几条）

- 当前正式结论
  - 4 个 trader 的正式主脑已切到 `RL incumbent basket serving`；
  - 正式 trader 计划生成主链不再保留 `shadow / learning_fields_only` 这类中间模式；
  - 正式链路只认 `incumbent`，不认“最新 run / candidate / 静默回退规则”。

- 当前仍保留的结构
  - `trader -> team fusion -> order builder -> trading_plan / offline_eval / promotion_evidence`
  - 人话：变的是“每个 trader 怎么想”，不是把团队融合层砍掉。

- 当前明确退出正式主链的内容
  - 旧时代规则 `generate_signals(...)` 作为 trader 正式主脑的角色；
  - 历史 RL adapter 旧入口；
  - “RL 出错后自动回规则继续出正式计划”的静默 fallback 语义。

---

## 2）必须保留的边界（后续实现不能回退）

- 边界 1：正式链路不能静默回退到规则
  - 一旦正式链路声明已切到 RL 主脑，缺模型、签名不兼容、推理失败，只允许显式报错或显式阻断；
  - 不允许再偷偷落回规则主脑继续出正式计划。

- 边界 2：team fusion 保留，规则主脑不保留
  - `team_signals` 仍是团队融合主入口；
  - 被替换的是 trader 的决策内核，不是团队结构。

- 边界 3：训练/推理 observation 必须同源
  - 推理 observation 必须复用正式训练契约与版本；
  - 禁止另写一套“看起来差不多”的 serving 特征拼装器。

- 边界 4：生产只认 incumbent
  - 正式生产只认 `runtime_data/trader_rl_incumbent_registry.json`；
  - 不认“最新 run / shadow best-effort / 手工 candidate”。

- 边界 5：规则比较不再是长期正式主线
  - 规则若还有残留，只能按历史迁移、研究诊断或待清理旧资产理解；
  - 不得再恢复成正式默认路径。

---

## 3）对后续了解项目最有用的信息

- 当前现状优先看哪里
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`

- 为什么本文仍保留
  - 不是为了继续指导新一轮主线实施；
  - 而是为了在需要追溯“为什么 trader 主脑切到 RL、哪些旧入口不能复活”时，给出最短的归档说明。

- 后续默认做法
  - 若只是了解当前正式 RL 主线，不需要回看根目录旧长文；
  - 若未来重开 trader 主脑级大迁移，必须基于新的正式证据重新立项，而不是继续执行历史阶段清单。
