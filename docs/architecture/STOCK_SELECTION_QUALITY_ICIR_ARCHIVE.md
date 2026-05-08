<!--
文件路径：docs/architecture/STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md
文件名：STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md
文件职责：归档 ICIR 选股质量能力的收口结论，只保留当前落地范围、冻结边界、正式入口与追溯说明，避免继续充当活跃实施文档。
-->

# 选股质量 ICIR 收口归档

## 1）当前状态

- ICIR 相关能力已完成当前阶段收口。
- 本文不再承担实施清单职责，只保留：
  - ICIR 为什么进入正式证据层；
  - 当前正式页面和入口是什么；
  - 哪些增强项仍属于后续阶段，不应误读成当前待做主线。

## 2）冻结边界

- ICIR 是选股质量证据层，不是直接放行真钱行为的单一法官。
- 不得把本文重新扩写成新的评估中心或新的 factor 治理总文档。
- 不得把阶段性实验、长流水、单次指标快照继续堆回本文。
- 若未来要重开增强项，必须先明确：
  - 是否改变正式读板口径；
  - 是否改变 selector 正式消费者；
  - 是否需要更新 `README.md` 与 `PROJECT_CONTRACTS.md`。

## 3）正式入口

- 文档 / 页面入口：
  - `README.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/readme-tools.md`
  - `zui/pages/stock_selection_quality_page.py`
- 契约入口：
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 当前只读证据以正式 runtime 读板和页面为准。

## 4）追溯说明

- 本文保留的意义，是防止后续协作者再把 `fix-ICIR-gpt.md` 一类历史施工稿误读成当前正式主线。
- 今天如果只想判断“当前选股排序有没有信息含量”，优先看正式页面和当前 runtime 证据，不要先翻历史归档。
