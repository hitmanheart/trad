# 文件路径：docs/architecture/TRADER_STYLE_REFACTOR_BACKLOG.md
# 文件名：TRADER_STYLE_REFACTOR_BACKLOG.md
# 文件职责：沉淀 4-trader 风格再定义、候选池边界调整与配套 LGBM/RL 对齐的 backlog，替代根目录历史方案文档。

# 4-Trader 风格重构 Backlog

## 1）结论小结

- 我们想做什么（目标）
  - 把 `stable / trend / opportunistic / explorer` 的赚钱定位重新拉开，减少“名义多风格、实际重复下注”。
- 为什么要做（贴近炒股赚钱）
  - 如果多个 trader 实际抓的是同一种钱，就等于花了更多训练成本，却没有换来更多样的赚钱机会来源。
- 做完如何判断有没有用（验收）
  - 至少看 3 件事：
    - README / 候选池 / LGBM / RL 的风格描述是否一致
    - 候选池前排重叠是否不再恶化
    - 最终训练与交易行为是否更符合各自风格定位

## 2）当前结论

- 已确认的业务判断
  - 不追求“股票池差异越大越好”
  - 真正目标是：风格有业务意义、最终能赚钱、资源成本可控
- 当前复核结论
  - 部分风格治理结果已被当前主线吸收
  - 剩余条目不应再被误读成“按旧清单整包继续开工”
- 当前更适合保留的内容
  - 风格定义
  - 候选池边界
  - 文档与契约对齐需求

## 3）应记住的重点

- 当前观察事实
  - `trend` 与 `opportunistic` 候选池重叠偏高
  - 但最终 LGBM 下发池重叠更低，说明系统并非完全失控
- 关键业务判断
  - `explorer` 不应简单等于“更躁动的 opportunistic”
  - 只改配额、不改风格定义 / LGBM 标签 / RL 配套，会导致系统表面变了，实际假设没变

## 4）未来若重开

- 推荐优先顺序
  - 先统一风格定义
  - 再看候选池前排差异
  - 再看 LGBM / RL 配套是否需要微调
- 不建议直接做的事
  - 不先验证就硬切大规模配额
  - 不把候选池层整体替换成新框架
  - 不为了“看起来更不同”而牺牲最终赚钱能力

## 5）证据入口

- 当前主线
  - `docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md`
  - `docs/architecture/LGBM_MAINLINE_CANDIDATE_ARCHIVE.md`
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
- 相关阶段归档
  - `docs/architecture/RL_REPEAT_POOL_AND_CANDIDATE_ARCHIVE.md`
