# 文件路径：fix-temp-3.md
# 文件名：fix-temp-3.md
# 文件职责：临时记录“RL 止盈止损弱引导”主线的业务目标、当前事实、边界、实施顺序与验收口径，避免把风险信号讨论成规则交易或脑裂开发。

创建日期：2026-03-19
状态：🟩 已收口为单一正式口径：`baseline/formal` 默认弱引导 + 固定风险响应报告

---

## 0）结论小结

- 我们想做什么（目标）
  - 让 RL 在训练里更快学会：当止损/止盈风险信号出现时，什么动作通常更差、什么动作通常更稳，但最终仍由 RL 自己决定是否减仓、扛住或继续加仓。

- 为什么要做（贴近炒股赚钱）
  - 如果 RL 长期感觉不到“止损信号来了还继续加仓通常会更伤”，模型会花很多轮训练去反复踩坑；真钱阶段更容易出现本来可以少亏的大错。

- 做完如何判断有没有用（验收）
  - 不能只看收益，要同时看：
    - `profitability_mean`（收益率均值）
    - `max_drawdown_mean`（最大回撤）
    - `risk_response_diagnostics`（风险信号出现后，模型是在降仓、硬扛，还是逆势加仓）
    - `stop_loss_adding_risk_rate / take_profit_adding_risk_rate`
    - `stop_loss_de_risk_rate / take_profit_de_risk_rate`

---

## 1）当前现状（防止脑裂）

- 当前不是“RL 完全看不到止盈止损”
  - 已进入 observation（观察输入）：
    - `slot_stop_loss_flag`
    - `slot_take_profit_flag`
    - `slot_stop_loss_progress_ratio`
    - `slot_take_profit_progress_ratio`
    - `seat_stop_loss_pressure_ratio`
    - `seat_take_profit_pressure_ratio`
  - 代码位置：
    - `zservices/training/rl_training_runtime.py`
    - `zservices/training/rl_training_runtime_observation.py`

- 当前不是“系统没有记录 RL 对风险信号的反应”
  - 已进入 diagnostics（诊断输出）：
    - `manifest.metrics.eval.risk_response_diagnostics`
    - `info.risk_response_summary`
    - `episode_metrics.risk_response_summary`
  - README / 项目契约已正式说明：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`

- 当前也不是“完全没有 reward shaping 代码”
  - 已存在一套很轻的 raw shaping（原始微奖惩）逻辑：
    - 止损信号下主动降仓：小正奖励
    - 止损信号下继续持有：小负奖励
    - 止损信号下继续加仓：更大一点负奖励
    - 止盈信号下也有对应但更弱的轻奖惩
  - 代码位置：
    - `zservices/training/rl_training_runtime.py::_build_risk_pressure_summary(...)`

- 但当前正式训练里，这套 shaping 默认不生效
  - 原因：
    - `formal` 模式下，`risk_pressure_reward_scale` 被强制压成 `0.0`
    - 护栏原因：`formal_training_disallows_runtime_reward_shaping`
  - 人话：
    - 现在正式训练是“能看见风险信号，也能统计模型怎么反应，但不靠额外分数直接推它”

---

## 2）对当前问题的直接回答

### 问题 1：`-5%` 止损、`+10%` 止盈是不是硬性规范，是否合适

- 当前事实
  - 默认阈值来自 `strategies/risk/risk_manager.py`
    - `stop_loss_threshold = 0.05`
    - `take_profit_threshold = 0.10`
  - 这是一套当前默认信号阈值，不等于“永远正确的终极策略”

- 业务判断
  - 作为“风险信号基线”，它是可以接受的起点
  - 但作为“所有 trader / 所有市场 / 所有波动票都必须永远服从的硬真理”，并不合适

- 当前建议
  - 先把它定义为：
    - `弱教师信号`（人话：给 RL 一个大方向提醒）
  - 不把它定义为：
    - `正式训练里的强制买卖规则`

### 问题 2：是否应该直接加一个 `0.001` 级别的小奖惩

- 结论
  - 不建议重新发明一套“统一固定 0.001”新规则
  - 更推荐复用当前已经存在的 raw shaping 逻辑，直接在正式默认训练里给一个很小的缩放系数

- 原因
  - 当前 raw shaping 已经区分了：
    - 止损 vs 止盈
    - 卖出降仓 vs 持有硬扛 vs 继续加仓
    - 降仓幅度大小
  - 如果直接改成统一 `0.001`
    - 会把“止损时加仓”和“止盈时轻微持有”这类行为打成差不多力度
    - 太粗，会更像拍脑袋规则

- 推荐值（已并入 `formal / baseline` 默认）
  - `risk_pressure_reward_scale = 0.25`
  - 人话：
    - 不是直接奖励 `0.001`
    - 而是把现有轻奖惩整体乘 `0.25`
  - 这样大致会变成：
    - 止损时主动降仓：约 `+0.00010 ~ +0.00038`
    - 止损时继续持有：约 `-0.00030`
    - 止损时继续加仓：约 `-0.00045`
    - 止盈时主动降仓：约 `+0.00003 ~ +0.00011`
    - 止盈时继续加仓：约 `-0.00009`

- 推荐原因
  - 足够小，不容易把 RL 教成规则按钮机
  - 但又不是完全没感觉，能稍微加快“别在风险信号前做明显错误动作”的学习速度

### 问题 3：有没有比 reward shaping 更好的非硬编码引导

- 有，且优先级不低
  - 第一类：先强化验收，不先强化奖励
    - 让模型选择时更重视 `risk_response_diagnostics`
    - 人话：先挑“风险来了更会保命”的模型，不急着先改训练
  - 第二类：训练样本覆盖增强
    - 多喂高波动 / 大回撤 / 快速反转阶段
    - 人话：让 RL 多见几次“该止损和该止盈”的真实场景
  - 第三类：后续把固定 `-5% / +10%` 升级成更贴近波动的信号
    - 例如按 trader 风格或波动强度做动态阈值
    - 但这一步不建议现在直接上

---

## 3）关键边界（必须遵守）

- 允许做的
  - 继续保留止盈止损信号在 observation / diagnostics 中
  - 在正式默认训练里保留极轻的风险响应弱引导，并继续用护栏限制上限
  - 用固定报告验证“风险来了时 RL 的动作是否更合理”

- 不允许做的
  - 不把止盈止损变成 RL 训练里的硬性卖出规则
  - 不在 `formal` 默认训练里直接打开强 shaping
  - 不让风险信号替代 RL 自主决策

---

## 4）推荐实施顺序

### A：先确认当前事实，不重复发明

- 内容
  - 明确当前已经有：
    - observation 风险信号
    - diagnostics 风险响应统计
    - raw shaping 逻辑
    - formal 禁强 shaping 护栏

- 状态
  - ✅ 已完成

### B：把弱 shaping 直接并入正式默认训练

- 内容
  - `formal / baseline` 默认启用：
    - `risk_pressure_reward_scale = 0.25`
  - 训练 runtime 在 `formal` 下继续保留强护栏：
    - 允许弱引导
    - 但强制限制在 `0.25` 上限内

- 状态
  - ✅ 已完成

### C：固定验收报告，不凭感觉判断

- 内容
  - 每次实验必须固定输出：
    - 收益 / 回撤
    - `stop_loss_de_risk_rate`
    - `stop_loss_adding_risk_rate`
    - `take_profit_de_risk_rate`
    - `take_profit_adding_risk_rate`

- 状态
  - ✅ 已完成

- 已落地事实
  - `tools/run_rl_training_from_schedule.py`
    - 当前固定报告已纳入：
      - `stop_loss_de_risk_rate`
      - `stop_loss_adding_risk_rate`
      - `take_profit_de_risk_rate`
      - `take_profit_adding_risk_rate`
    - 并可继续与收益 / 回撤 / 换手 / 仓位差异一起读板

### D：改成正式主链后，后续只评估强度是否需要微调

- 内容
  - 后续只需要评估：
    - `0.25` 是否太轻
    - 风险响应是否改善
    - 收益 / 回撤是否受损
  - 不再为这条能力保留双训练口径

- 状态
  - ✅ 当前方案已收口，后续只做参数评估

---

## 5）当前推荐结论

- 对 `fix-temp-3` 主线的推荐
  - 推荐保留为临时方案文档
  - 当前已直接并入正式训练主链，不再保留双口径

- 对止盈止损弱引导的推荐
  - 推荐：
    - `formal / baseline` 直接使用 `risk_pressure_reward_scale = 0.25`
    - 保留 formal 强护栏上限 `0.25`
  - 不推荐：
    - 新增统一固定 `0.001` 奖惩规则
    - 为这条能力继续拆“实验口径 / 正式口径”两套训练记忆

- 原因
  - 当前系统已经具备“让 RL 看见 + 统计表现 + 小额 shaping 代码”的基础
  - 最省心、最不容易技术债的做法，是直接复用现有正式主链做弱引导收口，而不是再造一套实验/正式双配置系统
