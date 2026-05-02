# 文件路径：docs/archive/FIX_HUICE_1_ARCHIVE.md
# 文件名：FIX_HUICE_1_ARCHIVE.md
# 文件职责：归档“生产对齐回放外壳”治理与实施结果，保留设计来路与最终收口结论，避免根目录长期堆放实施文档。

## 1. 当前正式语义

- `production_aligned_replay` 是正式的生产对齐回放外壳。
- 它只做历史验证和证据补齐，不替代正式交易主链。
- 读板时要区分：
  - `offline_eval`
  - `paper replay`
  - `RealDailyBacktestEngine`
  - `RL TradingEnv`
  - `production_aligned_replay`

## 2. 设计结论

- 已落地的做法是独立回放外壳，不把更多编排塞进 `RealDailyBacktestEngine`。
- 保留边界：
  - 不合并三套引擎；
  - 不把 `RL TradingEnv` 当正式赚钱结论；
  - 不再造第二套报告体系。

## 3. 已完成落地

- 服务、CLI、Web、文档和测试都已收口到正式入口。
- Docker 内验证和小窗口烟测已完成。

## 4. 当前固定口径

- **默认安全口径**
  - `historical_artifacts_only`
  - `window_sampling=latest_only`
  - `write_last=false`
- **缺工件模式**
  - `rebuild_missing_artifacts`
  - 只允许通过正式计划主链补缺口
- **当前边界**
  - `rebuild_all_with_current_incumbents` 会写到独立回放目录，不覆盖真实历史计划证据。

## 5. 归档原因

- 根目录不适合长期保留实施文档。
- 当前正式入口已收口到：
  - `README.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/readme-tools.md`
- 本文档只保留设计来路和收口边界。

## 6. 只读历史背景

- 最新 incumbents 全链重建模式
- 生产对齐回放 UI 页面 / 唯一进程状态
- 回放结果历史读板与 ETA
- 基于输入指纹的 resume / 提速
