# 文件路径：docs/architecture/LGBM_TRAINING_ROUTING_SPLIT_PLAN.md
# 文件名：LGBM_TRAINING_ROUTING_SPLIT_PLAN.md
# 文件职责：收口 LGBM 训练路由拆分立项，只保留当前结构、目标结构、边界与追溯说明。

# LGBM 训练路由拆分立项方案

## 1）当前状态

- 当前正式训练仍存在“前置写数据 + 后续纯训练”耦合。
- 本文描述的是两阶段路由的立项方案，不是当前已经完全落地的活跃施工单。
- 当前主要目标是减少半旧半新数据导致的证据失真。

## 2）目标结构

- 阶段 A：`scheduler` 负责正式派生数据与完整性检查。
- 阶段 B：只读快照确认可训练。
- 阶段 C：`scheduler_iofast` 负责纯训练。
- 阶段 D：训练成功后按现有门禁更新 manifest / history / registry。

## 3）冻结边界

- 不把 `scheduler_iofast` 改成正式可写数据容器。
- 不允许纯训练阶段补写正式派生层。
- 不允许缺少 preflight receipt 时继续宣称正式训练成功。
- 不允许训练失败清空上一版可用 registry。

## 4）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/TRAINING_CONTAINER_ROUTING.md`
- `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
- `zservices/training/lgbm_training_runtime.py`

## 5）追溯说明

- 本文只保留“为什么要拆路由”和“拆到哪一步”为止。
- 需要看实际执行时，请看训练 runtime、派生数据和 registry，而不是把本文继续扩写成施工总账。
