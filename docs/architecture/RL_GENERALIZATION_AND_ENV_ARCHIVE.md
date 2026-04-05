# 文件路径：docs/architecture/RL_GENERALIZATION_AND_ENV_ARCHIVE.md
# 文件名：RL_GENERALIZATION_AND_ENV_ARCHIVE.md
# 文件职责：归档 RL 泛化增强与市场环境输入健康收口的阶段结论、证据入口与冻结边界，替代根目录阶段性长文。

# RL 泛化与环境输入归档

## 1）结论小结

- 我们想做什么（目标）
  - 把“same_pool / new_pool 诊断 + market_env / sector_env 输入健康收口”压成一份阶段归档，让未来 AI 能快速知道这条线已经验证了什么。
- 为什么要做（贴近炒股赚钱）
  - 真正会赚钱的 RL，不应该只会在一套固定股票池里做题；同时，环境输入如果不稳定，模型学到的更可能是假规律。
- 做完如何判断有没有用（验收）
  - 只看 3 件事：
    - `same_pool` 与 `new_pool` 的结论是否已明确
    - RL 最终看到的是哪组环境字段是否写清
    - 环境输入健康护栏、训练留痕、轻量回归是否都已做过

## 2）最终结论

- 阶段结论
  - `same_pool` 结果证明：repeat2 不是天然会练坏
  - 主矛盾更像“换股票池后的泛化不足”
  - RL 最终正式消费的是 `market6` 环境 observation，不是 market_env 内部训练特征全量
- 已完成事项
  - 环境输入健康护栏
  - `market_env` 内部一批高优先级一致性修复
  - 训练报告 / 工作台增强
  - 一轮 `new_pool` 轻量回归验证
- 当前边界
  - 这条线已完成阶段收口
  - 后续若继续推进，应回到 `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md` 或当前 RL 主线文档，不再恢复为独立根目录长文

## 3）应记住的正式事实

- RL 正式环境输入
  - 最终看的是 `market6` 编码字段
- 最容易误读的点
  - `market_env` 内部特征有问题，不等于 RL 没接到环境输入
  - `same_pool` 好于 `new_pool`，不等于继续训练机制本身一定错
- 当前业务意义
  - 这份归档主要回答“为什么换股票池后更容易失真，以及环境输入如何避免静默失效”

## 4）证据入口

- 当前环境输入主线归档
  - `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md`
- 当前 RL 主线
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
- 正式契约
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`

## 5）冻结边界

- 冻结，不再重复开旧路线
  - 不再围绕同一批 `same_pool/new_pool` 旧问题重复写新长文
  - 不把 `market_env` 内部问题和 RL 最终 observation 混成一件事
- 若未来重开
  - 必须以新的对照验证或新的环境输入问题为起点
  - 不直接复制本阶段清单重做一遍
