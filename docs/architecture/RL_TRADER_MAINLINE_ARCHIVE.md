# 文件路径：docs/architecture/RL_TRADER_MAINLINE_ARCHIVE.md
# 文件名：RL_TRADER_MAINLINE_ARCHIVE.md
# 文件职责：归档“4 个 trader 正式主脑切到 RL incumbent、规则主脑退出正式主链”的收口结论、关键边界与历史来路，避免后续围绕 trader RL 主脑再次脑裂。

创建日期：2026-04-15
状态：🟩 已收口归档（根目录 `fix-traderrl.md` 已瘦身并并入本文；当前正式 trader 主脑迁移已完成，后续默认只保留完成态边界与追溯说明）

---

## 0）结论小结

- 当前正式语义：`stable / trend / opportunistic / explorer` 的正式主脑已统一收口到 `RL incumbent basket serving`，主链仍是 `team fusion -> order builder -> offline_eval / promotion_evidence`。
- 历史背景：这份归档只保留“规则主脑已退出正式主链、RL incumbent 成为正式默认”的追溯说明。

---

## 1）当前完成态

- 4 个 trader 的正式主脑已切到 `RL incumbent basket serving`。
- 正式链路只认 `incumbent`，不认 `shadow / learning_fields_only`、最新 run 或静默规则回退。
- 仍保留的结构只有 `trader -> team fusion -> order builder -> trading_plan / offline_eval / promotion_evidence`。
- 已退出正式主链的内容：旧规则 `generate_signals(...)`、历史 RL adapter 旧入口、RL 出错后自动回规则的静默 fallback。

---

## 2）必须保留的边界

- 正式链路不能静默回退到规则；缺模型、签名不兼容、推理失败只能显式报错或阻断。
- `team_signals` 仍是团队融合主入口，替换的是 trader 决策内核，不是团队结构。
- 推理 observation 必须复用正式训练契约与版本，不能另写一套拼装器。
- 正式生产只认 `runtime_data/trader_rl_incumbent_registry.json`。
- 规则比较只算历史迁移或研究诊断，不再是正式默认路径。

---

## 3）后续理解

- 现状优先看 `README.md`、`PROJECT_CONTRACTS.md`、`RL_MAINLINE_GUIDE.md`、`MODEL_VERSION_REGISTRY.md`。
- 本文只用于追溯“为什么 trader 主脑切到 RL、哪些旧入口不能复活”。
- 若未来重开 trader 主脑级大迁移，必须基于新的正式证据重新立项。
