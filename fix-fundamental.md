<!--
文件路径: fix-fundamental.md
文件名: fix-fundamental.md
文件职责: 规划 RL 基本面旧研究链收口与正式基本面接入方向，防止脑裂开发
-->

# fix-fundamental

## 1. 结论小结

- 我们想做什么（目标）
  - 把 `RL` 正式主链与“旧基本面研究链”明确分开，避免后续开发继续把 `FundamentalAnalyzer` 误当成正式 RL 输入入口。
  - 在不破坏当前 `v7` 正式训练口径的前提下，先完成第一批安全收口，再为后续“基本面 facts 直连 RL”预留干净入口。
- 为什么要做（贴近炒股赚钱）
  - 基本面当然重要，但如果把“旧规则打分器”当成“基础数据”直接塞进 RL，模型学到的可能是噪音和旧偏见，不是真正能赚钱的公司质量信息。
  - 先把研究链噪音收干净，能保证后续夜跑、冠军晋升、回测比较都更可信，避免把错误改动误判成策略进步。
- 做完如何判断有没有用（验收）
  - 新窗口 / 新 AI 能明确说清：当前正式 RL 主链不通过 `FundamentalAnalyzer` 吃基本面。
  - 旧研究链默认值不再主动开启 `enable_fundamental=true` 误导后续开发。
  - 有定向测试锁住这层默认值，避免后续回归。

## 2. 现状与关键事实（防脑裂）

- 当前正式 RL observation：
  - `d1_observation_v7_behavior5_market4`
  - 正式写死：`enable_fundamental=false`
- 当前正式 RL 契约位置：
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `share/contracts/model_version_contracts.py`
  - `zservices/training/rl_training_runtime_observation.py`
- 当前 `FundamentalAnalyzer` 的真实定位：
  - 不是纯“本地 facts 读取器”
  - 还包含：
    - 估值阈值打分
    - 盈利/成长/健康评分
    - 加权综合评分 `comprehensive_score`
    - 评级与推荐语义
  - 人话：它更像“旧研究分析器”，不是正式 RL 应直接依赖的基础数据层。
- 当前本地基本面事实情况：
  - 本地确有 `trad_data/unified/raw/stock/fundamental/daily/*_fundamental.csv`
  - 但当前更稳定的是 `daily_basic` 风格轻量字段，不等于完整财务分析字段已成熟可直接进 RL 主链。
- 当前旧噪音来源：
  - `strategies/ai_traders/trader_stable.py` 的部分历史自训练路径
  - `strategies/ai_traders/role_training/stable_engine.py`
  - `strategies/ai_traders/role_training/opportunistic_engine.py`
  - 这些路径历史上曾残留默认 `enable_fundamental=True` 的旧口径，容易误导新 AI；本轮继续把本体默认值与兼容入口一起收口到 `False`。

## 3. 架构判断

- 当前结构
  - 正式 RL 主链：`tools/run_rl_training_from_schedule.py` / `tools/run_rl_high_budget_training.py`
  - 旧研究链：`StableTrader` 自训练路径、`role_training/*Engine`、`TrainingManager/UnifiedTrainingCoordinator` 一系历史训练骨架
- 目标结构
  - 正式 RL 主链继续只认 `observation_schema_version`
  - 基本面若未来正式接入 RL，应优先走“本地落盘 facts → observation”路径
  - `FundamentalAnalyzer` 从 RL 正式主链退出，降级为研究/分析工具
- 迁移动线
  - 第 1 步：治理旧默认值和旧说明，先降噪
  - 第 2 步：标注/收口旧研究链，避免误认正式入口
  - 第 3 步：未来单列“基本面 facts 直连 RL”方案，不复用旧综合打分器

## 4. 技术军师判断

- 是否支持“直接把当前 `enable_fundamental=true` 改成正式默认”
  - 不支持
- 主要反对点
  - 当前 `FundamentalAnalyzer` 带有明显规则打分与评级，不是纯事实输入
  - 旧链存在接口错位与历史默认值冲突，不适合作为正式 RL 主链
  - 直接默认开启会让训练结果掺入旧规则噪音，影响赚钱判断
- 支持点
  - 基本面必须进入系统，也值得未来进入 RL
  - 但应通过本地落盘事实字段，而不是通过旧综合打分器
- 替代方案
  - 第一阶段：旧研究链退役/降噪
  - 第二阶段：设计正式基本面 facts observation 接入

## 5. 工作阶段

### Phase A：旧研究链降噪（当前实施）

- [x] 调研 `FundamentalAnalyzer` / `StableTrader` / `role_training` 调用面
- [x] 确认正式 RL 主链不经由 `FundamentalAnalyzer`
- [x] 确认旧 `enable_fundamental=true` 默认值主要存在于历史研究路径
- [x] 设计第一批安全收口项
- [x] 改写旧默认值，避免继续误导
- [x] 增加最小测试护栏
- [x] README / 文档补充正式边界说明
- [x] 通过兼容入口包装历史 `role_training` 引擎默认值，防止后续回归
- [x] 直接改写 `role_training` 子目录本体默认值，消除“根代码仍写 True”的误导

### Phase B：旧研究链显式边界（后续）

- [x] 盘点 `TrainingManager / UnifiedTrainingCoordinator / role_training` 是否仍有真实生产消费者
- [x] 盘点历史训练骨架真实调用方：当时非测试代码侧仅见 `training_evaluator_selector.py` 与骨架内部互相引用，未发现正式 `RL` 夜跑主链消费者
- [x] 对仍需保留的历史入口加“非正式主链”标识
- [x] 对无价值入口做安全退役（当前 `docs/` 目录不可删文件，因此以“退役说明替换内容”方式收口）
- [x] 同步清理无意义文档描述与测试（已补充总览文档的历史说明）
- [x] 退役 `training_evaluator_selector.py`：无正式主链消费者，仅残留测试与分析索引后已清理
- [x] 退役 `TrainingManager / UnifiedTrainingCoordinator`：无正式主链消费者，仅残留测试、自执行入口与分析索引后已清理
- [x] 退役 `TrainingOrchestrator / role_training / role_training_engines`：无正式主链消费者，仅残留测试、文档与日志借口后已清理
- [x] 收口旧共享/包级导出面：删除 `share/contracts/training_orchestrator_schema.py`，并取消 `share.contracts`、`zservices.training` 对历史 orchestrator 名称的继续导出
- [x] 补充历史文档退役口径，避免把旧编排器路径继续当成当前正式训练入口

### Phase C：正式基本面 facts 接入 RL（后续独立阶段）

- [ ] 固化“哪些本地基本面字段可稳定进入 observation”
- [ ] 明确缺失值语义，不允许“没数据=差公司”
- [ ] 与 `feature_set_id / observation_schema_version` 一起治理
- [ ] 增加回测/训练/解释读板的共同留痕

## 6. 本阶段实施边界

- 本阶段只做：
  - 旧研究链降噪
  - 旧默认值对齐
  - 文档/测试收口
- 本阶段不做：
  - 把 `FundamentalAnalyzer` 直接接回正式 RL 主链
  - 新增正式 observation 基本面维度
  - 删除仍被历史协调器和测试引用的大块训练骨架
  - 删除 `fix-fundamental.md` 这类仍有审计价值的收口记录；但不再把它当 README 主导航入口

## 7. 验收方式

- 定向测试
  - 锁住旧 `role_training` 引擎默认不再主动开启 `enable_fundamental`
  - 锁住 `StableTrader` 历史自训练路径默认不再主动开启 `enable_fundamental`
- 文档验收
  - README / 本文档能明确区分“正式 RL 主链”和“旧基本面研究链”
- 行为验收
  - 新窗口 AI 不应再把 `FundamentalAnalyzer` 误认为正式 RL 默认输入器
