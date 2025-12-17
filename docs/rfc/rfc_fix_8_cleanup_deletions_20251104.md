# RFC: fix-8 清理删除计划（脚本/重复映射器/遗留服务）

## 目标
- 清理未使用与重复实现，消除脑裂与维护负担；确保唯一下载路径与统一映射入口。
- 保持向后兼容，分批执行，提供明确回滚与审计。

## 删除候选（经确认）
1. 重复映射器（保留唯一实现 zcore/mapping/data_field_mapper.py）：
   - zservices/utils/mapping/data_field_mapper.py（重复，候选删除）
   - trad_data/data_mapper.py（旧版，候选删除）
   - trad_data/unified/field_mapper.py（未使用，候选删除）
2. 遗留服务/路径：
   - unified_download_core.py（仓库内不存在 → 文档更新为“已不存在”，不执行删除）
3. 保留薄桥，暂不删除：
   - zcore/mapping/unified_mapper.py（作为 re-export 薄桥，待全仓导入统一后再进入删除窗口）

## 影响分析矩阵
| 模块 | 现状 | 直接引用 | 替代/保留路径 | 风险 | 回退方案 |
|---|---|---|---|---|---|
| zservices/utils/mapping/data_field_mapper.py | 与 zcore 重复 | 未发现直接 import（统一通过 UnifiedMapper 使用 zcore 实现） | zcore/mapping/data_field_mapper.py | 低 | 若出现遗漏引用，临时恢复文件并通知统一到 zcore |
| trad_data/data_mapper.py | 旧版映射 | 可能存在历史脚本引用 | 统一由 TushareLoader + UnifiedMapper 完成映射 | 中 | 若有遗留脚本失败，调整为统一入口或保留桥接 1 周 |
| trad_data/unified/field_mapper.py | 未使用 | 无 | 统一由 UnifiedMapper | 低 | 如触发异常，恢复文件并标注迁移说明 |
| unified_download_core.py | 不存在 | 文档有引用 | 无需替代 | 无 | 更新文档为“已不存在” |
| zcore/mapping/unified_mapper.py | 薄桥（re-export） | 有大量 import | 保留至全仓统一完成 | 高（删除会破坏） | 保留，后续仅在全仓统一后删除 |

## 执行策略（分批/可回滚）
1. 前置：生成备份压缩包 backups/fix_syntax_20251104_XXXX_RUFF.zip（包含待删文件与相关模块）。
2. 阶段一（试点删除）：
   - 批次 1：删除 trad_data/unified/field_mapper.py；运行 ruff/mypy/pytest；观察 48 小时。
   - 批次 2：删除 trad_data/data_mapper.py；运行 ruff/mypy/pytest；观察 48 小时。
3. 阶段二（核心重复删除）：
   - 批次 3：删除 zservices/utils/mapping/data_field_mapper.py；运行 ruff/mypy/pytest；观察 72 小时。
4. 保留 zcore/mapping/unified_mapper.py 薄桥，待“统一导入到 zservices.utils.mapping.unified_mapper 或唯一入口”完成后再提交独立 RFC 删除。

## 质量闸门与验证
- Lint：docker compose exec app sh -lc "ruff check --select E,F,B,I,UP"
- 类型：docker compose exec app sh -lc "mypy --strict ."
- 测试：docker compose exec app sh -lc "pytest -q --cov=. --cov-branch"
- CI 必须为绿；覆盖率 ≥85%，分支 ≥70%，变异击杀 ≥60%（现阶段按模块范围执行，逐批推进）。

## 契约与字段
- 不改动生产契约；仅删除未使用/重复实现。
- 字段映射唯一入口：zcore/mapping/data_field_mapper.py 经 UnifiedMapper 使用；TushareLoader 已输出标准字段。

## 风险与回滚
- 风险：遗留脚本或测试仍直接引用被删文件。
- 回滚：
  - 立即恢复被删文件（从备份包）；
  - 文档标注延期删除；
  - 通知调用方统一改造到唯一入口。

## 审计
- stage=rebalance_signals；记录 before/after + 参数 + trace_id。
- 删除动作与验证输出落盘（ruff.out、mypy.out、pytest.out）。

## 时间窗口
- 每批删除后观察期 48–72 小时；完成 3 批无问题后进入 zcore 薄桥删除的独立 RFC 准备。

## 结论
- 按上述分批策略与质量闸门推进删除；不破坏向后兼容；统一导入入口，消除重复与脑裂；任何异常立即回滚并调整计划。
