文件路径：fix-moe-1.md
文件名：fix-moe-1.md
文件职责：规划 MoE 研究链退役与边界收口，避免影响正式选股主链与后续 RL 对比训练。

# fix-moe-1

## 0. 业务目标

- 我们想做什么：
  - 把 `MoE` 从“容易被误认为正式主链”的状态，收口成“明确的研究链/影子链/历史兼容链”。
- 为什么要做：
  - 这样能避免后续开发把资源花错地方，保护真正影响炒股赚钱的正式主链（当前是 `LGBM Ranker`）不被旧研究链干扰。
- 做完如何判断有没有用：
  - 正式文档不再把 MoE 写成正式主链；
  - 今晚 RL 对比训练与后续高预算训练不再混入 MoE 噪音；
  - 后续新窗口 AI 能一眼分清“正式链”和“研究链”。

## 1. 现状关键事实

- 正式选股主链：
  - `scheduler_stock_selection.py` → `stock_selector_registry__global.json` → `StockSelector` → `LGBM Ranker`
- `MoE` 当前状态：
  - 代码在
  - 研究链在
  - 影子链在
  - 正式注册表主链不在
- 风险点：
  - `use_moe=true` 一旦被误开，容易把研究链噪音带回正式分析口径。
- 对 RL 训练的关系：
  - 当前不是 RL 训练主链的一部分；
  - 主要风险是资源竞争与分析口径混淆，不是训练算法被它直接污染。

## 2. 架构判断

### 当前结构

- 正式主链：
  - `LGBM Ranker`
- 研究链：
  - `stock_selection_moe_weekly_compare_service`
  - `moe_shadow_history`
  - `replay_weekly_stock_selection_history`
- 守护链：
  - `moe_canary_release_service`（stub）

### 目标结构

- 正式主链：
  - 保持 `LGBM Ranker`
- 研究链：
  - 显式标记为手工/临时工具
- 守护链：
  - 保留最小可解释占位，避免调度炸裂

### 迁移动线

- Phase 1：文档纠偏与边界澄清
- Phase 2：自动入口降权/停用，只保留手工研究入口
- Phase 3：确认零消费者后，清理废弃代码、测试、文档

## 3. 方案对比

### 推荐方案（最省心）

- 先做 Phase 1 + Phase 2
- 暂不马上删代码
- 先确保：
  - 不干扰正式主链
  - 不干扰 RL 对比训练
  - 不让新 AI 误判

### 备选方案（更强但更复杂）

- 一次性做到 Phase 3
- 直接推动大清理
- 风险：
  - 研究/回放/历史分析工具可能被误删
  - 需要更大范围测试

## 4. 工作阶段与工作项

### Phase 1：文档纠偏

- [已完成] 清理 `MOE` 退役过程审计文档口径，并将仍需保留的正式说明迁入 `docs/architecture/`
- [待做] 在 `README.md` 或 `docs/` 增加一句“正式选股主链=LGBM，MoE=研究链”

### Phase 2：入口收口

- [待做] 盘点 `MoE` 自动任务入口，区分正式入口与研究入口
- [待做] 关闭或降级自动研究入口，改成手工触发
- [待做] 明确 `use_moe=true` 只能用于研究/影子环境，不允许正式主链误开

### Phase 3：消费者清理

- [待做] 列出 `MoE` 研究链消费者清单
- [待做] 删除无消费者脚本/测试
- [待做] 删除过时文档描述
- [待做] 复核回放工具是否仍有保留价值

## 5. 契约优先

- 正式主链契约：
  - `stock_selector_registry__global.json` 指向的版本，才算正式选股主链
- 研究链契约：
  - 允许手工运行
  - 不允许静默影响正式主链
- 守护链契约：
  - 可以返回 `SKIP`
  - 但不能冒充“真实治理已上线”

## 6. 集成设计

- 预计涉及文件：
  - `README.md` 或 `docs/architecture/PROJECT_CONTRACTS.md`
  - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`
  - `zservices/trading/stock_selection_moe_weekly_compare_service.py`
  - `tools/replay_weekly_stock_selection_history.py`
  - 相关 `tests/zservices/trading/*weekly_compare*`
- 依赖注入方式：
  - 延续当前 `stock_selector_registry` 正式主链，不新增平行配置中心
- 清理原则：
  - 先停自动入口
  - 再删无消费者实现
  - 禁止跳过消费者盘点直接删

## 7. 风险清单

### 短期风险

- 若误删研究链，会损失历史回放与对比能力。
- 若不澄清文档，新窗口 AI 仍会误把 MoE 当正式主链。

### 长期风险

- 研究链长期不退役，会持续制造“系统到底谁说了算”的混乱。
- 正式链和研究链混口径，会误导后续调参、选股分析和训练复盘。

## 8. 与今晚 RL 对比训练的关系

- 当前建议：
  - 今晚训练前**不动 RL 主链代码**
  - 也**不启用 MoE 研究链**
- 这样做的直接收益：
  - 今晚对比结果更干净，更能反映 `V4 / V5 / V6` RL 输入差异
- 今晚验收重点：
  - 训练耗时
  - 晋升结果
  - 训练质量指标
  - 不看 MoE 研究链输出

## 9. 停止条件

- 当以下条件同时满足时，才允许继续删除阶段：
  - 正式主链文档已澄清
  - 自动研究入口已收口
  - 消费者盘点完成
  - 相关测试已同步修订
