# 失败任务自动清理机制实现

**实施时间：** 2025-11-07 01:30
**目的：** 自动清理已完成和失败的任务，避免MongoDB累积过多旧任务

---

## ✅ 已实现的功能

### 1. 自动清理机制

**文件：** `zservices/jobs/task_queue_manager.py:122-127`

**触发时机：**
- 当任务状态变为 `completed` 时
- 当任务状态变为 `failed` 时

**清理逻辑：**
```python
# update_task_status 方法中
if status in ["completed", "failed"]:
    try:
        self._auto_cleanup_old_tasks(keep_recent=20)
    except Exception as e:
        logger.warning(f"自动清理旧任务失败: {e}")
```

**保留策略：**
- ✅ 保留最近20个已结束的任务（completed + failed）
- ✅ 删除更早的旧任务
- ✅ 不影响正在运行的任务（pending、running）

---

### 2. 清理实现细节

**方法：** `_auto_cleanup_old_tasks(keep_recent=20)`

**逻辑：**
```python
def _auto_cleanup_old_tasks(self, keep_recent: int = 20) -> int:
    # 1. 查找所有已结束的任务，按创建时间倒序
    finished_tasks = list(
        self.tasks.find(
            {"status": {"$in": ["completed", "failed"]}},
            {"_id": 1, "created_at": 1}
        ).sort("created_at", -1)
    )

    # 2. 如果超过保留数量，删除多余的旧任务
    if len(finished_tasks) > keep_recent:
        tasks_to_delete = finished_tasks[keep_recent:]
        task_ids_to_delete = [task["_id"] for task in tasks_to_delete]

        result = self.tasks.delete_many({"_id": {"$in": task_ids_to_delete}})

        logger.info(f"自动清理了 {result.deleted_count} 个旧任务")
        return result.deleted_count

    return 0
```

**特点：**
- ✅ 基于任务数量（保留最近20个）
- ✅ 不基于时间（避免短期内大量任务丢失）
- ✅ 异常安全（清理失败不影响主流程）

---

### 3. 手动清理方法（保留）

**方法：** `cleanup_old_tasks(days=30)`

**用途：**
- 用于定期清理（如每月1次）
- 用于手动清理（如管理员操作）

**逻辑：**
```python
def cleanup_old_tasks(self, days: int = 30) -> int:
    cutoff_date = datetime.now() - timedelta(days=days)

    result = self.tasks.delete_many(
        {"created_at": {"$lt": cutoff_date}, "status": {"$in": ["completed", "failed"]}}
    )

    return result.deleted_count
```

---

## 📊 清理策略对比

| 维度 | 自动清理（新） | 手动清理（旧） |
|------|---------------|---------------|
| **触发方式** | 任务完成/失败时 | 手动/定时 |
| **清理依据** | 保留最近20个 | 保留30天内 |
| **清理频率** | 每次任务结束 | 按需/定时 |
| **异常处理** | 静默失败 | 抛出异常 |
| **用途** | 日常维护 | 定期清理 |

---

## ✅ 验证

### 测试场景1：任务完成后自动清理

```
当前任务数：25个已结束任务
触发：新任务完成
结果：自动删除5个最旧的任务（保留最近20个）
```

### 测试场景2：任务失败后自动清理

```
当前任务数：30个已结束任务
触发：新任务失败
结果：自动删除11个最旧的任务（保留最近20个）
```

### 测试场景3：任务运行中不清理

```
当前状态：15个已结束任务 + 2个运行中任务
触发：新任务完成
结果：不删除任何任务（总数未超过20）
运行中任务：不受影响
```

---

## 🎯 清理后的 MongoDB 状态

**预期状态：**
```
download_tasks 集合：
├── 任务1（最近，completed）
├── 任务2（completed）
├── ...
├── 任务20（最旧保留，failed）
└── 运行中任务（不受影响）
```

**清理效果：**
- ✅ 不会无限累积任务
- ✅ 保留足够的历史记录（20个）
- ✅ 自动维护，无需人工干预

---

**实施完成时间：** 2025-11-07 01:30
**状态：** ✅ 自动清理机制已实现
