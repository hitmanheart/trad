# OpponentAnalyzer架构设计与关系规划

## 一、模块职责与关系

### 1.1 职责划分

```
┌─────────────────────────────────────────────────────────────┐
│                      StrategyArbiter                         │
│                      （策略仲裁官）                            │
│                  最终决策者 - 买/卖/持有                        │
└──────────────┬──────────────────────────────────────────────┘
               │ 消费所有分析结果
               │
    ┌──────────┴──────────┬────────────────┬────────────────┐
    │                     │                │                │
    ▼                     ▼                ▼                ▼
┌─────────┐       ┌──────────────┐   ┌─────────┐    ┌──────────┐
│ Trend   │       │ Opponent     │   │Momentum │    │  Risk    │
│Analyzer │       │ Analyzer     │   │Analyzer │    │ Manager  │
└─────────┘       └──────┬───────┘   └─────────┘    └──────────┘
                         │ 消费资金流数据
                         │
                         ▼
                  ┌──────────────┐
                  │FundBehavior  │
                  │Analyzer      │
                  │(资金流分析师) │
                  └──────┬───────┘
                         │ 消费原始数据
                         │
                  ┌──────┴───────┐
                  │              │
                  ▼              ▼
            ┌──────────┐   ┌──────────┐
            │龙虎榜数据 │   │资金流数据 │
            │大宗交易   │   │北向资金   │
            └──────────┘   └──────────┘
```

---

### 1.2 FundBehaviorAnalyzer（资金流分析师）

**角色定位**：数据层 - 资金行为识别专家

**输入（消费对象）**：
```python
{
    "原始数据源": [
        "龙虎榜数据",           # Tushare: top_list, top_inst
        "大宗交易数据",         # Tushare: block_trade
        "北向资金数据",         # Tushare: hsgt_top10, hk_hold
        "融资融券数据",         # Tushare: margin, margin_detail
        "主力资金流数据",       # Tushare: moneyflow
        "个股资金流数据"        # Tushare: moneyflow_hsgt
    ]
}
```

**输出（被谁消费）**：
```python
{
    "消费者": [
        "OpponentAnalyzer",      # 主要消费者
        "RiskManager",           # 风险评估需要资金流数据
        "PositionManager",       # 仓位调整参考
        "StrategyArbiter"        # 直接使用（低优先级）
    ],

    "输出格式": {
        "symbol": "000001.SZ",
        "date": "2025-01-15",
        "capital_flow": {
            "net_major_amount": 5000000,      # 主力净流入（元）
            "net_large_amount": 3000000,      # 大单净流入
            "net_medium_amount": 1000000,     # 中单净流入
            "net_small_amount": -9000000      # 散户净流出
        },
        "behavior_pattern": {
            "type": "accumulation",            # 吸筹模式
            "confidence": 0.85,
            "duration_days": 5,                # 持续天数
            "intensity": "strong"              # 强度：strong/medium/weak
        },
        "lhb_signals": {
            "hot_money_count": 3,              # 游资席位数
            "institution_count": 2,            # 机构席位数
            "hot_money_net_buy": 2000000,      # 游资净买入
            "institution_net_buy": 3000000     # 机构净买入
        },
        "northbound_flow": {
            "net_amount": 1500000,             # 北向净流入
            "持股变化": "+0.5%"
        }
    }
}
```

**核心职责**：
- ✅ 识别资金流向（流入/流出/横盘）
- ✅ 识别主体类型（主力/游资/机构/外资）
- ✅ 识别行为模式（吸筹/派发/横盘震仓）
- ❌ 不做战略意图推演（这是OpponentAnalyzer的工作）

---

### 1.3 OpponentAnalyzer（对手盘分析官）

**角色定位**：战略层 - 市场意图推演专家

**输入（消费对象）**：
```python
{
    "数据源": [
        "FundBehaviorAnalyzer的输出",     # 主要数据源 ⭐⭐⭐
        "TechnicalAnalyzer的技术形态",    # K线、成交量、支撑阻力
        "MarketRegimeAnalyzer的市场状态", # 牛市/熊市/震荡
        "NewsAnalyzer的舆情数据"          # 新闻情绪（可选）
    ]
}
```

**输出（被谁消费）**：
```python
{
    "唯一消费者": "StrategyArbiter",  # 只有仲裁官使用

    "输出格式": {
        "symbol": "000001.SZ",
        "date": "2025-01-15",
        "opponent_intent": {
            "pattern": "false_breakout",       # 对手盘操作模式
            "confidence": 0.82,                # 置信度
            "stage": "distribution",           # 当前阶段：accumulation/markup/distribution/decline
            "risk_level": "high",              # 风险等级
            "next_move_prob": {                # 下一步动作概率
                "继续拉升": 0.15,
                "高位震荡": 0.25,
                "开始出货": 0.60
            }
        },
        "evidence_chain": {                    # 证据链（可解释性）
            "资金行为": "主力连续3日净流出，但股价横盘",
            "技术形态": "放量突破前高，但次日缩量回落",
            "龙虎榜": "游资席位大量卖出，机构未买入",
            "市场环境": "大盘震荡，板块轮动加快"
        },
        "strategic_suggestion": {              # 战略建议
            "for_aggressive_trader": "建议降低仓位或离场",
            "for_conservative_trader": "继续观望，不参与",
            "reasoning": "主力出货迹象明显，短期下跌风险高"
        }
    }
}
```

**核心职责**：
- ✅ 战略意图推演（吸筹/洗盘/拉升/出货）
- ✅ 对手盘下一步动作预测
- ✅ 风险警示（诱多/诱空识别）
- ✅ 提供战略建议（不是买卖信号，是风险提示）

---

## 二、数据流与调用链

### 2.1 完整数据流图

```
时间线 T0（今日）
─────────────────────────────────────────────────────────────

1. 原始数据获取（SmartDataScheduler，每日17:30）
   ├─ Tushare API → 龙虎榜、大宗交易、资金流
   ├─ 存储到 MongoDB
   └─ 触发下游分析

2. FundBehaviorAnalyzer分析（每日18:00）
   ├─ 读取原始数据
   ├─ 识别资金流模式
   ├─ 输出结构化分析结果
   └─ 存储到 fund_behavior_analysis 集合

3. OpponentAnalyzer分析（每日18:30）
   ├─ 读取 FundBehaviorAnalyzer 的结果
   ├─ 读取技术指标
   ├─ 推演对手盘意图
   ├─ 输出战略分析结果
   └─ 存储到 opponent_analysis 集合

4. StrategyArbiter决策（每日19:00或实时）
   ├─ 读取所有分析结果（包括OpponentAnalyzer）
   ├─ 综合决策
   └─ 输出最终交易信号

5. 验证与反馈（T+3日）
   ├─ OpponentAnalyzer验证3日前的预测
   ├─ 计算准确率
   ├─ 更新规则权重（自动调整）⭐
   └─ 更新准确率统计
```

---

### 2.2 调用关系示例

**场景：判断某股票是否存在"诱多"风险**

```python
# Step 1: StrategyArbiter 发起调用
arbiter = StrategyArbiter()
decision = arbiter.make_decision("000001.SZ")

# Step 2: 内部调用 OpponentAnalyzer
opponent_result = self.opponent_analyzer.analyze("000001.SZ")

# Step 3: OpponentAnalyzer 调用 FundBehaviorAnalyzer
class OpponentAnalyzer:
    def analyze(self, symbol):
        # 获取资金流数据
        fund_data = self.fund_analyzer.get_fund_data_and_analyze(
            symbol=symbol,
            trigger_date=today
        )

        # 获取技术形态
        tech_data = self.tech_analyzer.get_pattern(symbol)

        # 复合规则引擎
        result = self._detect_false_breakout(
            symbol=symbol,
            fund_data=fund_data,    # 来自 FundBehaviorAnalyzer
            tech_data=tech_data
        )

        return result

# Step 4: FundBehaviorAnalyzer 从数据库读取原始数据
class FundBehaviorAnalyzer:
    def get_fund_data_and_analyze(self, symbol, trigger_date):
        # 从MongoDB读取龙虎榜数据
        lhb_data = self.mongo_client.query("lhb_data", {"symbol": symbol})

        # 从MongoDB读取资金流数据
        flow_data = self.mongo_client.query("moneyflow", {"symbol": symbol})

        # 分析
        result = self.identify_capital_flow(lhb_data, flow_data)
        return result
```

---

## 三、规则引擎自动调优机制（无需人工）

### 3.1 核心问题：用户不会调参数怎么办？

**解决方案：自动调优系统** ⭐⭐⭐

```python
class AutoTuningRuleEngine:
    """自动调优的规则引擎 - 无需人工干预"""

    def __init__(self):
        # 规则的初始参数（专家经验值）
        self.rule_params = {
            "false_breakout": {
                "volume_multiplier": 1.5,      # 放量倍数
                "retreat_threshold": 0.98,      # 回撤阈值
                "confidence_base": 0.7,         # 基础置信度
                "fund_outflow_threshold": -1000000  # 主力流出阈值
            },
            "washout": {
                "drop_threshold": -0.05,        # 下跌幅度
                "recovery_days": 5,             # 恢复天数
                "fund_hold_threshold": -500000  # 主力持有阈值
            }
        }

        # 自动调优器
        self.auto_tuner = RuleParameterOptimizer(
            initial_params=self.rule_params
        )

    def detect_false_breakout(self, symbol, fund_data, tech_data):
        """诱多检测 - 使用当前最优参数"""
        # 获取当前最优参数（自动调优后的）
        params = self.auto_tuner.get_current_params("false_breakout")

        # 规则1：技术形态
        breakout = (
            tech_data["price"] > tech_data["resistance"] and
            tech_data["volume"] > tech_data["avg_volume"] * params["volume_multiplier"]
        )

        # 规则2：资金行为
        fund_outflow = (
            fund_data["capital_flow"]["net_major_amount"] < params["fund_outflow_threshold"]
        )

        # 规则3：次日验证
        next_day_retreat = (
            tech_data["next_price"] < tech_data["breakout_price"] * params["retreat_threshold"]
        )

        # 复合判断
        if breakout and fund_outflow and next_day_retreat:
            confidence = self._calculate_confidence(params, fund_data, tech_data)

            # 记录预测（用于后续验证）
            prediction_id = self._record_prediction(
                symbol=symbol,
                pattern="false_breakout",
                confidence=confidence,
                params_used=params  # 记录使用的参数
            )

            return {
                "pattern": "false_breakout",
                "confidence": confidence,
                "prediction_id": prediction_id
            }

        return None

    def verify_and_tune(self, prediction_id, actual_outcome):
        """验证预测结果并自动调优参数 - 每天自动执行"""
        # 1. 获取历史预测记录
        prediction = self._get_prediction(prediction_id)

        # 2. 计算预测准确性
        is_correct = self._evaluate_prediction(prediction, actual_outcome)

        # 3. 自动调优参数
        if is_correct:
            # 预测正确 → 保持或微调参数以提升置信度
            self.auto_tuner.update(
                rule_name="false_breakout",
                result="success",
                params_used=prediction["params_used"]
            )
        else:
            # 预测错误 → 调整参数降低误报
            self.auto_tuner.update(
                rule_name="false_breakout",
                result="failure",
                params_used=prediction["params_used"]
            )

        # 4. 更新统计信息
        self._update_accuracy_stats(prediction["pattern"], is_correct)
```

---

### 3.2 自动调优算法（Bayesian Optimization）

```python
class RuleParameterOptimizer:
    """基于贝叶斯优化的参数自动调优器"""

    def __init__(self, initial_params):
        self.params = initial_params
        self.history = []  # 历史试验记录
        self.optimizer = BayesianOptimizer()

    def update(self, rule_name, result, params_used):
        """根据验证结果自动调整参数"""
        # 记录试验结果
        self.history.append({
            "rule": rule_name,
            "params": params_used,
            "result": result,  # "success" or "failure"
            "timestamp": datetime.now()
        })

        # 每积累10次验证结果，触发一次参数优化
        if len(self.history) % 10 == 0:
            self._optimize_params(rule_name)

    def _optimize_params(self, rule_name):
        """贝叶斯优化参数"""
        # 1. 获取最近100次历史记录
        recent_history = [
            h for h in self.history[-100:]
            if h["rule"] == rule_name
        ]

        # 2. 计算当前参数的准确率
        current_accuracy = sum(
            1 for h in recent_history if h["result"] == "success"
        ) / len(recent_history)

        # 3. 使用贝叶斯优化搜索更好的参数
        best_params = self.optimizer.search(
            objective_function=self._accuracy_function,
            param_space=self._get_param_space(rule_name),
            n_trials=20  # 虚拟试验20次
        )

        # 4. 如果新参数更好，则采用
        if best_params["expected_accuracy"] > current_accuracy + 0.05:
            logger.info(f"[自动调优] {rule_name} 参数更新:")
            logger.info(f"  旧参数: {self.params[rule_name]}")
            logger.info(f"  新参数: {best_params['params']}")
            logger.info(f"  准确率提升: {current_accuracy:.2%} → {best_params['expected_accuracy']:.2%}")

            self.params[rule_name] = best_params["params"]
        else:
            logger.info(f"[自动调优] {rule_name} 参数保持不变（当前已是最优）")

    def _accuracy_function(self, params):
        """根据历史数据预测参数的准确率（目标函数）"""
        # 统计：如果历史上使用类似参数，准确率如何
        similar_trials = [
            h for h in self.history
            if self._is_similar_params(h["params"], params, threshold=0.1)
        ]

        if not similar_trials:
            return 0.5  # 未知参数，返回中性值

        accuracy = sum(
            1 for h in similar_trials if h["result"] == "success"
        ) / len(similar_trials)

        return accuracy
```

---

### 3.3 自动调优的工作流程

```
T0日：OpponentAnalyzer 预测 000001.SZ "诱多"（confidence=0.82）
      ├─ 使用参数：volume_multiplier=1.5, retreat_threshold=0.98
      └─ 记录到数据库：prediction_id=12345

T+3日：自动验证脚本运行
      ├─ 获取 000001.SZ 的3日涨跌幅：-5.2%
      ├─ 判断预测正确（预测诱多，实际下跌）
      ├─ 调用 auto_tuner.update(result="success", params_used={...})
      └─ 更新统计：false_breakout 准确率 +1

每10次验证后：自动调优器运行
      ├─ 分析最近100次预测记录
      ├─ 当前准确率：72%
      ├─ 贝叶斯优化搜索新参数
      ├─ 发现更优参数组合：volume_multiplier=1.6, retreat_threshold=0.97
      ├─ 预期准确率：78%
      └─ 自动更新参数（无需人工）⭐
```

**用户完全不需要手工调整参数！** ✅

---

### 3.4 自动调优的监控与报告

```python
class AutoTuneMonitor:
    """自动调优监控面板 - Streamlit UI"""

    def render_page(self):
        st.title("🔧 OpponentAnalyzer 自动调优监控")

        # 1. 准确率趋势
        st.subheader("准确率变化趋势")
        accuracy_history = self.get_accuracy_history()
        st.line_chart(accuracy_history)  # 显示准确率曲线

        # 2. 当前参数
        st.subheader("当前规则参数")
        current_params = self.auto_tuner.params
        st.json(current_params)

        # 3. 最近10次调优记录
        st.subheader("最近调优历史")
        tune_history = self.get_tune_history(limit=10)
        for record in tune_history:
            with st.expander(f"{record['date']} - {record['rule_name']}"):
                st.write(f"参数变化: {record['param_changes']}")
                st.write(f"准确率提升: {record['accuracy_improvement']:.2%}")

        # 4. 实时验证结果
        st.subheader("最近验证结果（T+3验证）")
        recent_verifications = self.get_recent_verifications(limit=20)
        df = pd.DataFrame(recent_verifications)
        st.dataframe(df)
```

**用户只需查看监控面板，了解系统状态即可！** ✅

---

## 四、实施计划与验收标准

### 4.1 P1阶段：增强FundBehaviorAnalyzer（16小时）

**目标**：为OpponentAnalyzer提供高质量数据源

**子任务**：
1. ✅ 增强资金流模式识别（4小时）
   - 添加"连续吸筹"检测
   - 添加"震仓洗盘"检测
   - 添加"出货信号"检测

2. ✅ 龙虎榜深度分析（4小时）
   - 识别游资席位vs机构席位
   - 统计席位的买卖方向
   - 判断主力类型（游资/机构/混合）

3. ✅ 输出格式标准化（4小时）
   - 定义标准输出Schema
   - 存储到MongoDB指定集合
   - 提供统一查询接口

4. ✅ 单元测试与验证（4小时）
   - 测试各种资金流模式
   - 验证输出格式正确性

**验收标准**：
- ✅ 输出格式符合Schema定义
- ✅ 单元测试覆盖率 > 80%
- ✅ 手工验证10个样本，识别准确率 > 80%

---

### 4.2 P2阶段：OpponentAnalyzer基础版（40小时）

**目标**：实现复合规则引擎 + 自动调优

**子任务**：
1. ✅ 复合规则引擎（16小时）
   - 诱多检测（4种规则）
   - 洗盘识别（3种规则）
   - 吸筹识别（3种规则）
   - 出货识别（4种规则）

2. ✅ 自动调优系统（12小时）
   - 贝叶斯优化器实现
   - 参数自动调整逻辑
   - T+3自动验证脚本
   - 准确率统计模块

3. ✅ 风险控制机制（4小时）
   - 置信度阈值过滤
   - 实时准确率跟踪
   - StrategyArbiter动态权重接口

4. ✅ 监控面板（4小时）
   - Streamlit UI实现
   - 准确率趋势图
   - 调优历史记录

5. ✅ 回测验证（4小时）
   - 对历史数据回测
   - 计算准确率、误报率、漏报率

**验收标准**：
- ✅ 回测准确率 > 70%（必须达到，否则不上线）
- ✅ 置信度 > 0.7 的预测准确率 > 80%
- ✅ 自动调优器运行10次迭代后，准确率提升 > 3%
- ✅ 监控面板正常显示所有指标

**关键决策点**：如果准确率 < 70%，停止开发，不上线！

---

### 4.3 P3阶段：RL权重增强（可选，+20小时）

**前提条件**：P2阶段验收通过（准确率 > 70%）

**目标**：准确率提升到75-80%

**子任务**：
1. ✅ RL权重学习Agent（10小时）
2. ✅ 奖励函数设计（4小时）
3. ✅ 训练与评估（4小时）
4. ✅ A/B测试对比（2小时）

---

## 五、用户需要做什么？

### ✅ 用户需要做的（最少化人工干预）

1. **审批开发计划**（现在）
   - 确认P1、P2、P3的实施计划

2. **查看监控面板**（每周1次，5分钟）
   - 访问 Streamlit UI
   - 查看准确率趋势
   - 确认系统运行正常

3. **重大决策审批**（仅在关键节点）
   - P2完成后，查看回测报告
   - 决定是否上线（如果准确率 < 70%，系统会自动建议不上线）

### ❌ 用户不需要做的（全部自动化）

1. ❌ 调整规则参数（自动调优器处理）
2. ❌ 手工验证预测结果（T+3自动验证）
3. ❌ 分析哪些参数需要优化（贝叶斯优化器处理）
4. ❌ 编写规则逻辑（我们实现）
5. ❌ 监控准确率（自动统计并可视化）

---

## 六、风险与应对

| 风险 | 概率 | 影响 | 应对措施 |
|------|------|------|----------|
| P2准确率 < 70% | 中 | 高 | ✅ 不上线，重新优化规则或放弃 |
| 自动调优器失效 | 低 | 中 | ✅ 回滚到初始参数（专家经验值） |
| FundBehaviorAnalyzer数据质量差 | 低 | 高 | ✅ P1阶段充分测试和验证 |
| StrategyArbiter不会正确使用信号 | 中 | 中 | ✅ 提供详细集成文档和示例代码 |
| 市场环境突变导致规则失效 | 中 | 中 | ✅ 自动调优器会自适应调整 |

---

## 七、总结与确认

### 核心设计亮点

1. ✅ **职责清晰**
   - FundBehaviorAnalyzer：数据层（识别资金行为）
   - OpponentAnalyzer：战略层（推演对手意图）
   - StrategyArbiter：决策层（综合决策）

2. ✅ **数据流清晰**
   - 原始数据 → FundBehaviorAnalyzer → OpponentAnalyzer → StrategyArbiter

3. ✅ **无需人工调参**
   - 自动调优系统（贝叶斯优化）
   - T+3自动验证
   - 参数自动更新

4. ✅ **风险可控**
   - 置信度阈值过滤
   - 动态权重调整
   - 准确率实时监控

5. ✅ **可视化监控**
   - Streamlit监控面板
   - 准确率趋势图
   - 调优历史记录

---

### 请确认

1. ✅ **职责划分是否清晰？**
2. ✅ **数据流是否合理？**
3. ✅ **自动调优机制是否可接受？**（无需手工调参）
4. ✅ **验收标准是否合理？**（准确率 > 70%）

**如果同意，我们开始P1阶段实施！** 🚀
