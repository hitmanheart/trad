<!--
文件路径：docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md
文件名：LGBM_FORMAL_MAINLINE_ARCHIVE.md
文件职责：归档 LGBM 正式主线收口结论，只保留当前状态、冻结边界、正式入口与追溯说明，避免历史长文继续充当主说明书。
-->

# LGBM 正式主线收口归档

## 1）当前状态

- 本文档已归档，不再承担活跃施工单职责。
- 当前正式阅读顺序：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
- 本文只回答 4 件事：
  - LGBM 为什么成为正式选股主线；
  - 当前正式主线已经收口到什么边界；
  - 哪些历史方案已经冻结；
  - 后续若要重开，应先看哪些正式入口。

## 2）冻结边界

- 当前正式 LGBM 主线已完成收口，默认不再把早期阶段方案当作继续开发清单。
- 不得把本文重新扩写成第二套训练总文档。
- 不得绕开正式入口，直接从历史候选方案、旧实验记录或长阶段总结推导当前生产口径。
- 若未来需要重开以下事项，必须先更新 `README.md` 与项目契约，再改代码：
  - 正式训练 profile 语义；
  - 自动晋级边界；
  - trader 共享底座与个性特征边界；
  - manifest / registry / latest-history 读法。

## 3）正式入口

- 当前正式主线与契约：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
- 训练与产物追踪：
  - `runtime_data/stock_selector_registry__global.json`
  - 相关 manifest / history / promotion 证据
- 若要看“训练怎么路由、容器怎么分工”，优先看：
  - `docs/architecture/LGBM_TRAINING_ROUTING_SPLIT_PLAN.md`

## 4）追溯说明

- 本文保留的唯一价值，是告诉后续协作者：
  - LGBM 正式主线已经成立；
  - 历史候选阶段已经结束；
  - 今天不该再把早期“能不能上主线”的讨论重跑一遍。
- 若需要追溯更早阶段，请看：
  - `docs/architecture/LGBM_MAINLINE_CANDIDATE_ARCHIVE.md`
