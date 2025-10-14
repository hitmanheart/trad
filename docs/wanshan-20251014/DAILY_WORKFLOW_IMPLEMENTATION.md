# 每日工作流程实施方案

**创建时间**: 2025-10-14 21:15
**状态**: 🔄 实施中
**需求**: 用户方案B（完整业务流程 + 任务依赖链）

---

## ✅ 已完成工作

### 1. 扩展DataUpdateScheduler支持任务依赖（DAG调度）

#### 新增数据结构
```python
class DataUpdateTaskType(Enum):
    # 数据采集
    STOCK_PRICE = "stock_price_update"

    # 业务流程（NEW）
    STOCK_POOL_UPDATE = "stock_pool_update"          # 股票池更新
    FUNDAMENTAL_ANALYSIS = "fundamental_analysis"     # 基本面分析
    OPPONENT_ANALYSIS = "opponent_analysis"           # 对手盘分析 ⭐
    STOCK_SELECTION = "stock_selection"               # 智能选股
    SIGNAL_GENERATION = "signal_generation"           # 信号生成

@dataclass
class DataUpdateTask:
    # 原有字段...

    # 新增（2025-10-14）
    depends_on: list[str] = field(default_factory=list)  # 依赖任务ID
    next_tasks: list[str] = field(default_factory=list)  # 下游任务ID
```

#### 新增方法
- `_trigger_dependent_tasks()` - 触发下游依赖任务
- `add_data_update_task()` - 支持`depends_on`参数
- 任务完成回调扩展 - 自动触发下游任务

#### 重试机制调整
```python
# 数据采集：30分钟重试，最多5次
if task.task_type == DataUpdateTaskType.STOCK_PRICE:
    retry_delay = 1800  # 30分钟

# 业务任务：指数退避（2分钟、4分钟、8分钟...）
else:
    retry_delay = 2**retry_count * 60
```

---

### 2. 创建配置文件

**文件**: `config/daily_workflow_config.json`

**内容**:
- 任务链配置（6个任务+依赖关系）
- 重试配置（数据30分钟/5次，业务2分钟/3次）
- 任务执行参数
- 性能目标

---

## 🔧 待实现部分

### 1. 业务任务执行逻辑

需要实现以下方法（在`data_update_scheduler.py`中）:

```python
def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行股票池更新

    输入: 最新K线数据
    输出: 2000-3000只非垃圾股
    """
    try:
        from trad_data.stock_pool_manager import StockPoolManager

        manager = StockPoolManager()
        manager.update_stock_pool()

        pool = manager.get_stock_pool()
        task.metadata["stock_count"] = len(pool)

        logger.info(f"股票池更新完成: {len(pool)}只股票")
        return len(pool) >= 2000  # 至少2000只
    except Exception as e:
        logger.error(f"股票池更新失败: {e}")
        task.error_message = str(e)
        return False

def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行基本面分析

    输入: 股票池（2000-3000只）
    输出: 候选股列表（100-450只）+ 评分
    """
    try:
        from strategies.fundamental_analyzer import FundamentalAnalyzer
        from trad_data.stock_pool_manager import StockPoolManager

        # 获取股票池
        manager = StockPoolManager()
        stock_pool = manager.get_stock_pool()

        # 基本面分析
        analyzer = FundamentalAnalyzer()
        candidates = []

        for symbol in stock_pool["symbol"]:
            analysis = analyzer.comprehensive_analysis(symbol)
            score = analysis.get("overall_score", 0)

            # 稳健型：评分≥70
            if score >= 70:
                candidates.append({
                    "symbol": symbol,
                    "score": score,
                    "rating": analysis.get("overall_rating")
                })

        # 保存候选股到任务元数据
        task.metadata["candidates"] = candidates
        task.metadata["candidate_count"] = len(candidates)

        logger.info(f"基本面分析完成: {len(candidates)}只候选股")
        return len(candidates) >= 100  # 至少100只
    except Exception as e:
        logger.error(f"基本面分析失败: {e}")
        task.error_message = str(e)
        return False

def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行对手盘分析 ⭐ 核心任务

    输入: 候选股列表（100-450只）
    输出: 对手盘评级 + MongoDB存储
    """
    try:
        from strategies.opponent_analyzer import OpponentAnalyzer

        # 从前置任务获取候选股
        candidates = task.metadata.get("candidates", [])
        if not candidates:
            # 如果元数据没有，从前置任务读取
            prev_task_id = task.depends_on[0]
            prev_task = self.completed_tasks.get(prev_task_id)
            if prev_task:
                candidates = prev_task.metadata.get("candidates", [])

        if not candidates:
            logger.error("未找到候选股列表")
            return False

        # 对手盘分析
        analyzer = OpponentAnalyzer()
        analyzed_count = 0

        for candidate in candidates:
            symbol = candidate["symbol"]
            result = analyzer.analyze_opponent_intent(symbol)

            if result.get("analysis_status") == "success":
                analyzed_count += 1
                # 将对手盘评级添加到候选股
                candidate["opponent_rating"] = result.get("opponent_intent", {})

        task.metadata["analyzed_count"] = analyzed_count
        task.metadata["candidates_with_opponent"] = candidates

        logger.info(f"对手盘分析完成: {analyzed_count}/{len(candidates)}只")
        return analyzed_count >= len(candidates) * 0.8  # 至少80%成功
    except Exception as e:
        logger.error(f"对手盘分析失败: {e}")
        task.error_message = str(e)
        return False

def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行智能选股

    输入: 候选股（含基本面+对手盘评分）
    输出: Top 20只股票
    """
    try:
        from strategies.stock_selector_moe import StockSelector
        from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

        # 获取候选股
        candidates = task.metadata.get("candidates_with_opponent", [])
        if not candidates:
            prev_task_id = task.depends_on[0]
            prev_task = self.completed_tasks.get(prev_task_id)
            if prev_task:
                candidates = prev_task.metadata.get("candidates_with_opponent", [])

        # 判断市场环境
        market_judge = MarketEnvJudgeService()
        # ... 市场环境判断逻辑

        # 综合选股（基本面 + 对手盘）
        # 按综合评分排序
        sorted_candidates = sorted(
            candidates,
            key=lambda x: x["score"] + x.get("opponent_rating", {}).get("score_boost", 0),
            reverse=True
        )

        top_20 = sorted_candidates[:20]

        task.metadata["selected_stocks"] = top_20
        task.metadata["selection_count"] = len(top_20)

        logger.info(f"智能选股完成: {len(top_20)}只股票")
        return len(top_20) == 20
    except Exception as e:
        logger.error(f"智能选股失败: {e}")
        task.error_message = str(e)
        return False

def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
    """生成交易信号

    输入: Top 20只股票
    输出: 交易信号文件
    """
    try:
        import json
        from pathlib import Path

        selected_stocks = task.metadata.get("selected_stocks", [])
        if not selected_stocks:
            prev_task_id = task.depends_on[0]
            prev_task = self.completed_tasks.get(prev_task_id)
            if prev_task:
                selected_stocks = prev_task.metadata.get("selected_stocks", [])

        # 生成信号
        signals = {
            "date": datetime.datetime.now().strftime("%Y-%m-%d"),
            "stocks": selected_stocks,
            "count": len(selected_stocks),
            "generated_at": datetime.datetime.now().isoformat(),
            "trace_id": trace_id
        }

        # 保存到文件
        output_dir = Path("runtime_data/daily_signals")
        output_dir.mkdir(parents=True, exist_ok=True)

        output_file = output_dir / f"signals_{datetime.datetime.now().strftime('%Y%m%d')}.json"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(signals, f, indent=2, ensure_ascii=False)

        logger.info(f"交易信号已生成: {output_file}")
        return True
    except Exception as e:
        logger.error(f"信号生成失败: {e}")
        task.error_message = str(e)
        return False
```

---

### 2. 创建每日工作流程启动方法

```python
def create_daily_workflow(self) -> dict[str, str]:
    """创建每日工作流程（任务依赖链）

    Returns:
        任务ID字典 {task_type: task_id}
    """
    task_ids = {}

    # 任务1: 数据采集（17:30开始）
    data_task_id = self.add_data_update_task(
        task_type=DataUpdateTaskType.STOCK_PRICE,
        priority=TaskPriority.HIGH,
        scheduled_at=None,  # 立即执行或定时调度
        max_retries=5,  # 最多重试5次
        metadata={"workflow": "daily"}
    )
    task_ids["data_collection"] = data_task_id

    # 任务2: 股票池更新（依赖数据采集）
    pool_task_id = self.add_data_update_task(
        task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
        priority=TaskPriority.HIGH,
        depends_on=[data_task_id],  # ⭐ 依赖数据采集
        max_retries=3
    )
    task_ids["stock_pool"] = pool_task_id

    # 任务3: 基本面分析（依赖股票池）
    fundamental_task_id = self.add_data_update_task(
        task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
        priority=TaskPriority.HIGH,
        depends_on=[pool_task_id],  # ⭐ 依赖股票池
        max_retries=3
    )
    task_ids["fundamental"] = fundamental_task_id

    # 任务4: 对手盘分析（依赖基本面） ⭐ 核心
    opponent_task_id = self.add_data_update_task(
        task_type=DataUpdateTaskType.OPPONENT_ANALYSIS,
        priority=TaskPriority.HIGH,
        depends_on=[fundamental_task_id],  # ⭐ 依赖基本面
        max_retries=3
    )
    task_ids["opponent"] = opponent_task_id

    # 任务5: 智能选股（依赖对手盘）
    selection_task_id = self.add_data_update_task(
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.HIGH,
        depends_on=[opponent_task_id],  # ⭐ 依赖对手盘
        max_retries=3
    )
    task_ids["selection"] = selection_task_id

    # 任务6: 信号生成（依赖选股）
    signal_task_id = self.add_data_update_task(
        task_type=DataUpdateTaskType.SIGNAL_GENERATION,
        priority=TaskPriority.NORMAL,
        depends_on=[selection_task_id],  # ⭐ 依赖选股
        max_retries=3
    )
    task_ids["signal"] = signal_task_id

    logger.info(f"每日工作流程已创建，共{len(task_ids)}个任务")
    return task_ids

def schedule_daily_workflow(self):
    """配置每日工作流程的定时启动（每天17:30）"""
    self.scheduler.add_job(
        self.create_daily_workflow,
        CronTrigger(hour=17, minute=30),  # 工作日17:30
        id="daily_workflow_trigger",
        replace_existing=True
    )
    logger.info("每日工作流程已配置：每天17:30启动")
```

---

### 3. 启动配置

在`start_scheduler()`方法中添加：

```python
def start_scheduler(self):
    """启动调度器"""
    # 现有定时任务...

    # 添加每日工作流程（2025-10-14新增）
    self.schedule_daily_workflow()

    # 启动调度器
    self.scheduler.start()
    logger.info("数据更新调度器已启动（含每日工作流程）")
```

---

## 📊 任务执行流程图

```
17:30 每日触发
    ↓
[数据采集] STOCK_PRICE (17:30-17:40)
    max_retries=5, interval=30分钟
    ↓ 成功后触发
[股票池更新] STOCK_POOL_UPDATE (约17:40-17:45)
    输出: 2000-3000只股票
    ↓ 成功后触发
[基本面分析] FUNDAMENTAL_ANALYSIS (约17:45-17:55)
    输出: 100-450只候选股 + 评分
    ↓ 成功后触发
[对手盘分析] OPPONENT_ANALYSIS (约17:55-18:10) ⭐
    输出: 对手盘评级 + MongoDB存储
    ↓ 成功后触发
[智能选股] STOCK_SELECTION (约18:10-18:15)
    输出: Top 20只股票
    ↓ 成功后触发
[信号生成] SIGNAL_GENERATION (约18:15-18:20)
    输出: 交易信号文件
    ↓
完成（预计18:20）
```

**预估总时长**: 40-50分钟
**最晚完成时间**: 19:00（含重试）

---

## 🎯 下一步行动

### 立即（需确认）:
1. **实现业务任务方法** - 在`data_update_scheduler.py`中添加上述6个方法
2. **添加工作流程创建方法** - `create_daily_workflow()`和`schedule_daily_workflow()`
3. **测试任务依赖链** - 手动创建工作流程，验证依赖触发
4. **配置定时启动** - 确认17:30启动时间

### 短期（1-2天）:
1. **Web监控界面** - 可视化查看工作流程进度
2. **告警机制** - 任务失败/超时通知
3. **性能优化** - 并行分析、缓存优化

### 中期（1周）:
1. **历史回溯** - 查看历史工作流程执行记录
2. **参数调优** - 根据实际运行调整重试间隔、超时设置
3. **文档完善** - 操作手册、故障排查指南

---

## ❓ 待确认问题

1. **是否立即实现上述业务逻辑**？还是先测试框架？
2. **候选股如何传递**？通过任务元数据还是MongoDB？
3. **是否需要人工审核环节**？选股结果是否需要人工确认才生成信号？
4. **失败处理策略**？某个任务失败是否终止整个流程？还是跳过并记录？

---

## 📝 文件清单

已修改/创建的文件：

1. ✅ `zservices/jobs/data_update_scheduler.py` - 扩展支持任务依赖
2. ✅ `config/daily_workflow_config.json` - 工作流程配置
3. ✅ `docs/wanshan-20251014/DAILY_WORKFLOW_IMPLEMENTATION.md` - 本文档
4. ⏳ 待添加：6个业务任务执行方法
5. ⏳ 待添加：工作流程创建和调度方法

---

**当前状态**: 框架已完成，等待用户确认后继续实施业务逻辑。
