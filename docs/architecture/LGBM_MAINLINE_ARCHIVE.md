# 文件路径：docs/architecture/LGBM_MAINLINE_ARCHIVE.md
# 文件名：LGBM_MAINLINE_ARCHIVE.md
# 文件职责：统一归档 LGBM 从早期候选、正式主线收口到训练路由拆分的历史结论，作为 LGBM 主线历史的唯一追溯入口。

# LGBM 主线归档

## 结论小结

- 目标：把 LGBM 从`能不能上主线`到`正式主线收口`再到`训练路由拆分`的历史线，合并成一个归档入口。
- 为什么要做：如果候选文档、正式收口文档、训练路由立项分开存在，后续协作者容易把历史阶段误读成当前待办。
- 做完如何判断有没有用：后续协作者只看本文，就能知道 LGBM 现在处于什么正式状态、哪些历史阶段已经结束、训练路由拆分是什么边界问题。

## 1）当前正式范围

- LGBM 正式主线已成立。
- 候选阶段已结束，不再是当前活跃待办。
- 训练路由拆分是当前历史边界说明的一部分，不再独立占一个入口。

## 2）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/MODEL_VERSION_REGISTRY.md`
- `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`

## 3）固定边界

- 不恢复早期候选文档为主线施工单。
- 不把训练路由拆分文档继续扩写成独立治理总账。
- 若未来 LGBM 主线或训练路由有大改，先更新本文和正式契约，再改代码。

## 4）吸收范围

- 本文已吸收并替代：
  - LGBM 早期候选归档
  - LGBM 正式主线收口归档
  - LGBM 训练路由拆分立项

## 5）追溯说明

- 真要追历史，优先看 Git 历史和 runtime 训练 / registry 证据，不再回到三篇分散文档分别查找。
