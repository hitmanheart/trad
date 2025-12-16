"""每日工作流DAG方法 - 添加到DataUpdateScheduler类中

此文件包含完整的每日工作流创建和执行方法。
将这些方法复制到data_update_scheduler.py的DataUpdateScheduler类中。
"""

def _create_daily_workflow(self):
    """创建每日工作流DAG任务链

    工作流：
    17:30 数据采集 → 股票池更新 → 基本面分析 → 对手盘分析 → 智能选股 → 信号生成

    特点：
    - DAG依赖链：前序任务成功后自动触发后续任务
    - 差异化重试：数据采集30分钟×5次，业务任务2分钟起步×3次
    - 失败隔离：某个任务失败不影响其他独立任务
    """
    import uuid
    from datetime import datetime

    logger.info("=" * 60)
    logger.info("创建每日工作流DAG任务链")
    logger.info("=" * 60)

    # 生成工作流ID（用于关联所有任务）
    workflow_id = f"daily_workflow_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    # 任务1: 数据采集（17:30）- 工作流起点
    task_data_collection = DataUpdateTask(
        task_id=f"{workflow_id}_data_collection",
        task_type=DataUpdateTaskType.STOCK_PRICE,  # 复用现有类型（调用统一更新）
        priority=TaskPriority.HIGH,
        max_retries=5,  # 数据采集任务：5次重试
        metadata={
            "workflow_id": workflow_id,
            "step": 1,
            "step_name": "数据采集",
            "estimated_duration_minutes": 10,
        },
        depends_on=[],  # 无依赖，作为起点
        dependent_tasks=[],  # 将在下面设置
    )

    # 任务2: 股票池更新（17:40）
    task_stock_pool = DataUpdateTask(
        task_id=f"{workflow_id}_stock_pool",
        task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
        priority=TaskPriority.HIGH,
        max_retries=3,  # 业务任务：3次重试
        metadata={
            "workflow_id": workflow_id,
            "step": 2,
            "step_name": "股票池更新",
            "estimated_duration_minutes": 5,
            "min_stock_count": 2000,
        },
        depends_on=[task_data_collection.task_id],
        dependent_tasks=[],
    )

    # 任务3: 基本面分析（17:45）
    task_fundamental = DataUpdateTask(
        task_id=f"{workflow_id}_fundamental",
        task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
        priority=TaskPriority.HIGH,
        max_retries=3,
        metadata={
            "workflow_id": workflow_id,
            "step": 3,
            "step_name": "基本面分析",
            "estimated_duration_minutes": 10,
            "trader_types": ["stable", "trend", "opportunistic"],
        },
        depends_on=[task_stock_pool.task_id],
        dependent_tasks=[],
    )

    # 任务4: 对手盘分析（17:55）⭐ 核心
    task_opponent = DataUpdateTask(
        task_id=f"{workflow_id}_opponent",
        task_type=DataUpdateTaskType.OPPONENT_ANALYSIS,
        priority=TaskPriority.HIGH,
        max_retries=3,
        metadata={
            "workflow_id": workflow_id,
            "step": 4,
            "step_name": "对手盘分析",
            "estimated_duration_minutes": 15,
            "min_confidence": 0.6,
        },
        depends_on=[task_fundamental.task_id],
        dependent_tasks=[],
    )

    # 任务5: 智能选股（18:10）
    task_selection = DataUpdateTask(
        task_id=f"{workflow_id}_selection",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        max_retries=3,
        metadata={
            "workflow_id": workflow_id,
            "step": 5,
            "step_name": "智能选股",
            "estimated_duration_minutes": 5,
            "max_selections": 20,
        },
        depends_on=[task_opponent.task_id],
        dependent_tasks=[],
    )

    # 任务6: 信号生成（18:15）
    task_signal = DataUpdateTask(
        task_id=f"{workflow_id}_signal",
        task_type=DataUpdateTaskType.SIGNAL_GENERATION,
        priority=TaskPriority.NORMAL,
        max_retries=3,
        metadata={
            "workflow_id": workflow_id,
            "step": 6,
            "step_name": "交易信号生成",
            "estimated_duration_minutes": 5,
            "output_path": "runtime_data/daily_signals",
        },
        depends_on=[task_selection.task_id],
        dependent_tasks=[],
    )

    # 设置下游任务依赖（反向链接）
    task_data_collection.dependent_tasks = [task_stock_pool.task_id]
    task_stock_pool.dependent_tasks = [task_fundamental.task_id]
    task_fundamental.dependent_tasks = [task_opponent.task_id]
    task_opponent.dependent_tasks = [task_selection.task_id]
    task_selection.dependent_tasks = [task_signal.task_id]

    # 将所有任务添加到队列（只添加起点任务，其他任务由DAG自动触发）
    self._queue_task(task_data_collection)

    # 将其他任务存储到待触发队列（等待前序任务完成）
    with self.lock:
        if not hasattr(self, 'pending_workflow_tasks'):
            self.pending_workflow_tasks = {}

        self.pending_workflow_tasks[task_stock_pool.task_id] = task_stock_pool
        self.pending_workflow_tasks[task_fundamental.task_id] = task_fundamental
        self.pending_workflow_tasks[task_opponent.task_id] = task_opponent
        self.pending_workflow_tasks[task_selection.task_id] = task_selection
        self.pending_workflow_tasks[task_signal.task_id] = task_signal

    logger.info(f"每日工作流已创建: {workflow_id}")
    logger.info(f"  - 任务1: 数据采集（起点）")
    logger.info(f"  - 任务2: 股票池更新 [依赖: 数据采集]")
    logger.info(f"  - 任务3: 基本面分析 [依赖: 股票池更新]")
    logger.info(f"  - 任务4: 对手盘分析 [依赖: 基本面分析]")
    logger.info(f"  - 任务5: 智能选股 [依赖: 对手盘分析]")
    logger.info(f"  - 任务6: 信号生成 [依赖: 智能选股]")
    logger.info("=" * 60)


def _trigger_dependent_tasks(self, completed_task: DataUpdateTask):
    """触发已完成任务的下游依赖任务

    Args:
        completed_task: 已完成的任务
    """
    if not completed_task.dependent_tasks:
        logger.debug(f"任务 {completed_task.task_id} 无下游依赖任务")
        return

    if completed_task.status != TaskStatus.COMPLETED:
        logger.warning(
            f"任务 {completed_task.task_id} 未成功完成（状态: {completed_task.status}），"
            f"下游任务将不会触发"
        )
        return

    with self.lock:
        if not hasattr(self, 'pending_workflow_tasks'):
            logger.warning("未找到待触发任务队列")
            return

        for dependent_task_id in completed_task.dependent_tasks:
            if dependent_task_id in self.pending_workflow_tasks:
                dependent_task = self.pending_workflow_tasks[dependent_task_id]

                # 检查所有依赖是否都已完成
                all_deps_completed = all(
                    self._is_task_completed(dep_id)
                    for dep_id in dependent_task.depends_on
                )

                if all_deps_completed:
                    logger.info(
                        f"✅ 触发下游任务: {dependent_task.metadata.get('step_name', dependent_task.task_type.value)} "
                        f"(所有依赖已完成)"
                    )
                    # 移除并加入执行队列
                    del self.pending_workflow_tasks[dependent_task_id]
                    self._queue_task(dependent_task)
                else:
                    logger.debug(
                        f"下游任务 {dependent_task_id} 仍有未完成的依赖，暂不触发"
                    )
            else:
                logger.warning(f"下游任务 {dependent_task_id} 未在待触发队列中")


def _is_task_completed(self, task_id: str) -> bool:
    """检查任务是否已成功完成

    Args:
        task_id: 任务ID

    Returns:
        bool: 是否已完成
    """
    # 检查已完成任务列表
    if task_id in self.completed_tasks:
        return self.completed_tasks[task_id].status == TaskStatus.COMPLETED

    # 检查运行中任务（不应该在这里）
    if task_id in self.running_tasks:
        return False

    # 检查队列中的任务（不应该在这里）
    for queue in self.task_queues.values():
        for task in queue:
            if task.task_id == task_id:
                return False

    return False


# ===== 业务任务执行方法 =====

def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行股票池更新任务

    Args:
        task: 任务对象
        trace_id: 追踪ID

    Returns:
        bool: 是否成功
    """
    try:
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        logger.info(f"[{trace_id}] 开始股票池更新...")

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)

        # 确保初始化
        if not spm.is_initialized:
            spm.initialize()

        # 获取股票池（非轻量级模式）
        use_lightweight = task.metadata.get("use_lightweight_mode", False)
        stock_pool = spm.get_stock_pool(lightweight=use_lightweight)

        if stock_pool is None or stock_pool.empty:
            task.error_message = "股票池为空"
            logger.error(f"[{trace_id}] 股票池更新失败: 股票池为空")
            return False

        # 检查最小股票数
        min_count = task.metadata.get("min_stock_count", 2000)
        if len(stock_pool) < min_count:
            logger.warning(
                f"[{trace_id}] 股票池数量({len(stock_pool)})低于预期({min_count})"
            )

        logger.info(f"[{trace_id}] 股票池更新成功: {len(stock_pool)}只股票")
        return True

    except Exception as e:
        logger.error(f"[{trace_id}] 股票池更新失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False


def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行基本面分析任务（暂时返回成功，后续实现）

    Args:
        task: 任务对象
        trace_id: 追踪ID

    Returns:
        bool: 是否成功
    """
    logger.info(f"[{trace_id}] 基本面分析任务执行（占位实现）")
    logger.warning(f"[{trace_id}] 基本面分析功能待实现")
    return True


def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行对手盘分析任务（暂时返回成功，后续实现）

    Args:
        task: 任务对象
        trace_id: 追踪ID

    Returns:
        bool: 是否成功
    """
    logger.info(f"[{trace_id}] 对手盘分析任务执行（占位实现）")
    logger.warning(f"[{trace_id}] 对手盘分析功能待实现")
    return True


def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行智能选股任务（暂时返回成功，后续实现）

    Args:
        task: 任务对象
        trace_id: 追踪ID

    Returns:
        bool: 是否成功
    """
    logger.info(f"[{trace_id}] 智能选股任务执行（占位实现）")
    logger.warning(f"[{trace_id}] 智能选股功能待实现")
    return True


def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行交易信号生成任务（暂时返回成功，后续实现）

    Args:
        task: 任务对象
        trace_id: 追踪ID

    Returns:
        bool: 是否成功
    """
    logger.info(f"[{trace_id}] 交易信号生成任务执行（占位实现）")
    logger.warning(f"[{trace_id}] 交易信号生成功能待实现")
    return True
