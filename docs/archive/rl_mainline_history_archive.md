# RL Mainline History Archive

## 来源文档

- `my/fix-RL-1.md`
- `my/fix-rl-2.md`
- `my/fix-shuli-5.md`

## 保留的关键信息

- RL 早中期主线曾重点处理三类问题：
  - position sizing / exit policy / learned fields 的最小闭环
  - 连续动作与席位语义切主链
  - RL 训练与统一评估主线对齐
- 当时的核心长期判断仍然有价值：
  - 不能新建第二套 RL 主脑
  - 训练、评估、promotion 证据必须同口径
  - 历史 shadow / adapter / 探针结果不应误当当前正式入口

## 今天应该怎么读

- 想看当前正式 RL 主线：读
  - `README.md`
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 想追历史设计来路：再看本归档
