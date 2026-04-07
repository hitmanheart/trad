# 文件路径：docs/archive/FIX_HUICE_1_ARCHIVE.md
# 文件名：FIX_HUICE_1_ARCHIVE.md
# 文件职责：归档“生产对齐回放外壳”治理与实施结果，保留设计来路与最终收口结论，避免根目录长期堆放实施文档。

## 1. 业务目标

- 为项目补“生产对齐回放外壳”：
  - 对指定历史区间做交易日覆盖检查；
  - 必要时复用正式计划主链补齐缺失计划；
  - 再复用正式 `offline_eval` 口径输出最接近生产的历史验证结果。
- 让新人 / 新 AI 能明确区分：
  - `offline_eval`
  - `paper replay`
  - `RealDailyBacktestEngine`
  - `RL TradingEnv`
  - `production_aligned_replay`

## 2. 设计结论

- **推荐方案已落地**：新增“生产对齐回放外壳”，而不是继续往 `RealDailyBacktestEngine` 塞更多业务编排逻辑。
- **核心原因**：
  - 生产主链怎么变，回放壳就怎么跟；
  - 不复制第二份交易计划生成逻辑；
  - 更适合做上线前“真实赚钱能力”最终验收。
- **未采用方案**：
  - 不合并三套引擎；
  - 不把 `RL TradingEnv` 直接当正式赚钱结论；
  - 不再造第二套报告体系。

## 3. 已完成落地

- **正式服务入口**
  - `zservices/trading/production_aligned_replay_service.py`
- **正式 CLI 入口**
  - `tools/run_production_aligned_replay.py`
- **正式 Web 入口**
  - `zui/pages/production_replay_page.py`
- **入口文档收口**
  - `README.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/readme-tools.md`
- **测试保护**
  - `tests/unit/zservices/test_production_aligned_replay_service.py`
  - `tests/unit/test_production_aligned_replay_entry_docs.py`
  - 继续复用：`tests/unit/test_no_new_direct_backtest_entrypoints.py`
- **正式验证**
  - Docker 内测试已通过；
  - 真实数据 `dry-run`、`rebuild_all_with_current_incumbents` 小窗口正式回放、以及 resume 二次提速已完成烟测。

## 4. 当前固定口径

- **默认安全口径**
  - `historical_artifacts_only`
  - `window_sampling=latest_only`
  - `write_last=false`
- **缺工件模式**
  - `rebuild_missing_artifacts`
  - 只允许通过正式计划主链补缺口
- **当前边界**
  - 现已支持 `rebuild_all_with_current_incumbents` 明确模式；
  - 该模式会把重建计划写到独立回放目录，故意不覆盖真实历史计划证据；
  - 当前瓶颈仍主要在 `offline_eval` 本身，不在回放壳。

## 5. 归档原因

- 根目录不适合长期保留实施文档；
- 当前真正长期有效的正式入口已经收口到：
  - `README.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `tools/readme-tools.md`
- 本文档保留的价值主要是：
  - 设计来路；
  - 为什么选这条路线；
  - 当前已落地到什么程度；
  - 哪些后续增强项尚未继续展开。

## 6. 本轮补齐项（已完成）

- 最新 incumbents 全链重建模式
- 生产对齐回放 UI 页面 / 唯一进程状态
- 回放结果历史读板与 ETA
- 基于输入指纹的低风险 resume / 提速
