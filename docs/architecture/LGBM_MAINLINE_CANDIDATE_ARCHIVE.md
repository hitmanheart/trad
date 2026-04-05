# 文件路径：docs/architecture/LGBM_MAINLINE_CANDIDATE_ARCHIVE.md
# 文件名：LGBM_MAINLINE_CANDIDATE_ARCHIVE.md
# 文件职责：归档 `fix-lgbm-1.MD` 的阶段结论、关键背景与冻结边界，替代根目录早期 LGBM 主链候选长文。

# LGBM 早期主链候选归档

## 1）结论小结

- 我们想做什么（目标）
  - 归档 `fix-lgbm-1.MD` 这份早期 LGBM 主链候选长文，让未来 AI 和新人知道：它解决的是“LGBM 能不能从候选走向正式主链”这一阶段问题，而不是今天还要继续整包实施的现役待办。
- 为什么要做（贴近炒股赚钱）
  - 如果早期候选文档继续停在根目录，后面的人很容易把“历史阶段方案”误当成“今天还要继续开发的主线”，这会分散本来应该用来提升选股赚钱能力的精力。
- 做完如何判断有没有用（验收）
  - 根目录不再保留 `fix-lgbm-1.MD`
  - README 能指向新的归档位置
  - 后续查 LGBM 主线时，优先看到当前正式口径与当前活跃文档，而不是早期候选长文

## 2）阶段结论

- 这份文档当时解决的问题
  - 明确 LGBM 值得作为正式选股主链候选继续推进
  - 强调要把“训练环境是否跑通”和“实际赚钱能力是否胜出”分开判断
  - 提出要补更公平的 compare（对照，人话：更公平地比较新旧路线）

- 这份文档今天的定位
  - 已经不适合作为根目录活跃主线文档
  - 其中“LGBM 值得继续做、但不能只看训练成功”这类原则仍有价值
  - 具体实施口径已被后续文档与当前正式版本治理吸收

## 3）当前应记住的正式事实

- 当前 LGBM 主线不再看本归档
  - 当前正式入口：`README.md`
  - 当前版本契约：`docs/architecture/MODEL_VERSION_REGISTRY.md`
  - 当前阶段归档：`docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md`

- 当前业务理解
  - LGBM 不该再按“早期候选试点”理解
  - 重点应放在当前正式主线是否稳定、是否真的更接近赚钱、以及旧误导入口是否清干净

## 4）这份归档保留什么

- 保留
  - 早期“LGBM 值得成为正式主链候选”的业务论证
  - “训练正确性”和“赚钱能力”要分开判断的提醒
  - 早期 compare 升级思路的历史背景

- 不再保留为活跃待办
  - 根目录主线地位
  - 整份阶段任务清单
  - 需要继续整包实施的含义

## 5）证据入口

- 当前项目入口
  - `README.md`
- 当前版本与契约
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
 - 当前阶段归档
  - `docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md`

## 6）冻结边界

- 冻结，不再恢复到根目录作为活跃主线
- 后续若要重开更大 LGBM 方案
  - 必须基于当前正式版本与当前主线证据重新立项
  - 不直接复活 `fix-lgbm-1.MD` 原文
