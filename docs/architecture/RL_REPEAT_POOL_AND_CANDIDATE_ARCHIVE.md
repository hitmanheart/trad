# 文件路径：docs/architecture/RL_REPEAT_POOL_AND_CANDIDATE_ARCHIVE.md
# 文件名：RL_REPEAT_POOL_AND_CANDIDATE_ARCHIVE.md
# 文件职责：归档 RL repeat2 same_pool/new_pool 诊断、训练池/生产池边界与候选池差异化治理的阶段结论，替代根目录阶段长文。

# RL Repeat/股票池诊断归档

## 1）结论小结

- 我们想做什么（目标）
  - 归档 `repeat2 same_pool / new_pool` 诊断、训练池 / 生产池边界、候选池差异化治理这条阶段路线。
- 为什么要做（贴近炒股赚钱）
  - 如果分不清“是续训机制问题，还是股票池分布变化问题”，就容易盲目加训练量，结果把本来有潜力的模型练坏。
- 做完如何判断有没有用（验收）
  - 只看 3 件事：
    - `same_pool / new_pool` 的业务含义是否已经写清
    - 训练池 / 生产池分层是否已经固定
    - 候选池差异化与行为同质化是否不再混成一团

## 2）最终结论

- 阶段结论
  - `repeat2` 回落问题已经通过 `same_pool / new_pool` 诊断思路完成收口
  - 训练池更大、生产池更精选的分层口径已经明确
  - 候选池差异化增强与读板指标已经进入正式阶段能力
- 当前边界
  - 这条线已完成阶段归档
  - 后续若继续推进，应回到当前 RL 主线文档或角色治理文档，不再恢复为根目录长文

## 3）应记住的正式事实

- 训练池 / 生产池边界
  - 训练读取 `runtime_data/candidate_symbols_by_trader.json`
  - 真实交易计划读取 `runtime_data/stock_selection_by_trader.json`
- `same_pool / new_pool` 的人话含义
  - `same_pool` 更像精修验证
  - `new_pool` 更像泛化验证
- 最容易误读的点
  - 候选池有差异，不等于最终交易行为就一定分化
  - 行为同质化不能只把锅甩给选股层

## 4）证据入口

- 当前 RL 主线
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
- 当前风格治理
  - `docs/architecture/TRADER_STYLE_REFACTOR_BACKLOG.md`
- 当前环境输入与泛化归档
  - `docs/architecture/RL_GENERALIZATION_AND_ENV_ARCHIVE.md`

## 5）冻结边界

- 冻结，不再继续保留根目录长文
- 若未来重开
  - 必须基于新的 repeat 证据或新的候选池问题
  - 不直接把旧清单整包再跑一遍
