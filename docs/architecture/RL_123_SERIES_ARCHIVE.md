# 文件路径：docs/architecture/RL_123_SERIES_ARCHIVE.md
# 文件名：RL_123_SERIES_ARCHIVE.md
# 文件职责：作为 `123-*` 系列阶段性工作单的统一归档入口，记录每份文档的最终结论、已迁移去向、保留理由与删除条件，避免直接删除后丢失关键历史判断。

# RL 123 系列归档入口

## 结论小结（北京时间 2026-05-13）

- `123-*` 系列的角色，已经从“活动工作单”全部转为“阶段性收口与追溯材料”。
- 当前处理原则：
  - `123-1`、`123-2`、`123-3`、`123-4`、`123-6`、`123-7` 已完成迁移并删除；
  - `123-8` 的有效结论也已迁入正式治理文档与本归档入口，不再保留单独工作单；
  - 历史追溯统一收口到本文件与 `docs/architecture/RL_TRAINING_GOVERNANCE.md`。
- 做完如何判断有没有用：
  - 后续任何 AI 只看本文件，就能知道：
    - 哪些 `123-*` 已完成历史使命；
    - 关键结论已经迁到哪里；
    - 不会再把旧工作单误读成当前正式入口。

## 一、我们想做什么

- 目标：
  - 给 `123-*` 系列做一个统一入口；
  - 防止删除单个工作单后，后续 AI 不知道关键结论去哪了；
  - 让删除动作建立在“已有正式去向”基础上，而不是直接清空历史。

## 二、文档状态总表

- `123-1`
  - 原职责：冠军高原问题审计与实施排序起点
  - 当前状态：已删除
  - 关键结论去向：
    - 混合训练制度与统一冠军替换门：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
    - 正式治理：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - 删除原因：
    - 其“高原问题”制度性结论已被后续文档和正式治理文档吸收

- `123-2`
  - 原职责：RL observation 输入覆盖、缺口、重复与可靠性审计
  - 当前状态：已删除
  - 关键结论去向：
    - Observation 输入治理：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
    - 版本治理与统一正式 observation：`docs/architecture/MODEL_VERSION_REGISTRY.md`
  - 删除原因：
    - observation 输入边界、候选扩展优先级、高加工风险红线已迁入正式治理文档

- `123-3`
  - 原职责：reward / 自举续训 / 收敛判停三类治理问题现状审计
  - 当前状态：已删除
  - 关键结论去向：
    - 收敛判停与正式训练治理：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
    - 统一冠军替换门与 challenger：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - 删除原因：
    - 文档自身已明确只是阶段性治理审计单，不再是长期实施主线

- `123-4`
  - 原职责：RL 训练关键问题与最小实施清单
  - 当前状态：已删除
  - 关键结论去向：
    - 训练治理与代码边界：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - 删除原因：
    - `early stop / convergence stop`、风险塑形默认口径、大文件治理边界已迁入正式治理文档

- `123-5`
  - 原职责：激进零起步/周期替换思路草案
  - 当前状态：已删除
  - 去向：
    - 已被混合制度与统一冠军替换门吸收或否决

- `123-6`
  - 原职责：更强 AI 能力候选方向评估
  - 当前状态：已删除
  - 关键结论去向：
    - 候选研究方向边界：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - 删除原因：
    - 市场状态感知、时序模型、reward 候选实验边界已迁入正式治理文档

- `123-7`
  - 原职责：混合训练制度正式实施工作单
  - 当前状态：已删除
  - 关键结论去向：
    - RL 训练家族清单、统一冠军替换门、时间排班与资源冲突：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - 删除原因：
    - 混合制度、统一冠军替换门、scratch challenger 调度与容器纪律已迁入正式治理文档并完成调度接线

- `123-8`
  - 原职责：RL 长训练阶段唯一入口
  - 当前状态：已删除
  - 关键结论去向：
    - 风险塑形正式口径与后续准入边界：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
    - 历史追溯与删除原因：本文件
  - 删除原因：
    - 工作项 `1-4` 已完成并被正式治理文档吸收；
    - 工作项 `5` 仅属后续候选研究项，不再保留为独立入口；
    - 继续保留会让过时工作单被误读为当前正式执行入口。

## 三、当前正式去向

- RL 训练治理与长训练执行入口：
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
- RL 正式治理母文档：
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
- 版本治理与同步面：
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
- 项目正式契约：
  - `docs/architecture/PROJECT_CONTRACTS.md`

## 四、推荐删除顺序

- 当前状态：
  - `123-*` 原始工作单已全部完成迁移与删除；
  - 后续不再新增新的 `123-*` 作为正式治理入口。

## 五、后续继续删除的判断标准

- 当前剩余判断：
  - `123-*` 的历史追溯统一由本文件承担；
  - 后续若再出现阶段性工作单，应优先直接迁入正式治理文档或临时修复单，不再沉淀为长期入口文档。
