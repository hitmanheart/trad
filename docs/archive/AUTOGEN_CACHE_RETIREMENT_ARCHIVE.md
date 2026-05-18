# 文件路径：docs/archive/AUTOGEN_CACHE_RETIREMENT_ARCHIVE.md
# 文件名：AUTOGEN_CACHE_RETIREMENT_ARCHIVE.md
# 文件职责：归档旧 AutoGen 回测/训练缓存加速方案的有效结论、已落地优化与冻结边界，替代根目录历史文档。

# 旧 AutoGen 缓存加速归档

## 1）当前正式语义

- 旧 AutoGen 缓存加速路线已归档，不是当前正式 RL / LGBM 训练主线。
- 本文档只保留能复用的缓存原则和冻结边界，不能作为当前执行入口。

## 2）有效结论

- 可参考的低风险提速思路：
  - 单次评估内预计算指标
  - 进程内缓存热点数据
  - 复用已有回测引擎实例，减少重复初始化
- 可复用原则：
  - 提速优先选择“不改业务语义”的缓存。
  - 缓存只改变“算得更快”，不改变“算什么”。
  - 可删缓存不能冒充 SSOT。

## 3）只读历史背景

- 历史上已落地过的优化：
  - 热路径减少 `data.copy()`
  - 尽量提前固化指标输出列
  - 指标日志降噪
  - 交易日快照 loader 进程内缓存
  - 评估器内 backtest engine 复用

## 4）冻结边界

- 不再作为当前主线推进：
  - 旧 AutoGen 命令
  - 旧 AutoGen 诊断脚本
  - 旧 AutoGen 进度文件口径
- 若未来重开类似提速，必须基于当前正式训练 / 回测主链重新评估，不直接复制旧 AutoGen 方案。

## 5）证据入口

- 当前正式训练主链
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
- 当前正式加速规范
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
