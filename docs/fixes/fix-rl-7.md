文件路径：docs/fixes/fix-rl-7.md
文件名：fix-rl-7.md
文件职责：fix-rl-7 的已关闭归档文档，用于保留 RL 训练 env 向量化加速路线的最终结论、冻结边界与证据入口，避免后续重复探索。

# fix-rl-7：RL 训练 env 向量化加速归档

## 1）当前结论

- 状态：已关闭，不作为当前活跃 fix。
- 当前项目结论：不采纳 `fix-rl-7` 作为正式 RL 提速方案。
- 原因：该路线不是完全不可行，而是综合复杂度、维护成本、工作量与真实收益后，性价比不高。

## 2）保留边界

- `zservices/training/rl_training_runtime.py` 仍是正式训练主链。
- 正式默认训练语义仍以 `seat_portfolio_v1`、`continuous_target_position`、`baseline` 和当前 `RL_MAINLINE_GUIDE.md` 为准。
- 不恢复旧 AutoGen 训练入口。
- 不把回测、纸面交易或正式生产交易主链并入通用向量化加速方案。
- 不默认开启向量化训练，历史向量化分支也不作为待办。

## 3）历史背景

- 该路线曾评估过“最小入侵向量化实验”和“长期训练层重构”两类方向。
- 评估结论是：当前更应优先收稳正式训练主链、验收契约、证据链和失败阻断边界。
- 若未来重新评估 RL 训练加速，必须以新的 fix、新的正式指标和新的 Docker 验证结论重新立项。

## 4）证据入口

- 当前 RL 正式主线：`docs/architecture/RL_MAINLINE_GUIDE.md`
- RL 长期契约：`docs/architecture/PROJECT_CONTRACTS.md`
- 当前训练加速规范：`docs/howto/rl_core_training_acceleration_norms.md`
