# fix-pytest-notes: Pytest 口径/现状/告警治理笔记（非 SSOT）

> 重要声明：本文件为工作笔记（非 SSOT）。项目级 SSOT/契约以 README 与 docs/architecture/PROJECT_CONTRACTS.md 为准。

## 结论小结（以 2026-01-26 为准）
- 当前全量 pytest（pytest.safe.ini 口径）未达“全绿”：在 collection 阶段中断。
- 因此任何历史的 “xxx passed / 0 warnings / coverage%” 只能作为历史参考，不可视为当前现状。
- 若要继续覆盖率/告警治理，必须先修复 collection 阶段阻塞（否则无法获得稳定基线）。

## 0) 当前现状（2026-01-26）
### 0.1 复现命令（容器内）
- docker compose exec -T app sh -lc 'cd /app && TS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q -ra'

### 0.2 结果摘要（事实）
- collected 2598 items / 4 errors（collection 阶段中断）
- 关键阻塞（Top）：
  - zcore/kernel/exceptions.py:488：NameError: TradingSystemError is not defined
  - tests/zservices/jobs/test_opponent_validator_service.py：import file mismatch（同名测试模块冲突）

## 1) 后续如果要继续（建议动作清单）
- P0：修复 collection 阶段阻塞：处理 zcore/kernel/exceptions.py 的注解求值问题；处理同名测试模块冲突。
- P1：P0 修复后重新跑 0.1 命令，得到稳定基线，再谈 coverage/warnings。

## 2) 说明（关于“之前全绿”）
- “之前全绿”更可能是历史版本或子集口径（例如只跑 tests/zservices），不代表当前全量口径。
