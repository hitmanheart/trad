# 文件路径：docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md
# 文件名：DATA_STORAGE_AND_METADATA_GOVERNANCE.md
# 文件职责：统一收口数据类型分类、统一存储布局、元数据设计、缺口检测与相关修复结论，作为数据存储与元数据治理的唯一母文档。

# 数据存储与元数据治理

## 结论小结

- 目标：把`数据怎么分类、怎么存、怎么留元数据、怎么补缺口、哪些修复已完成`收口成一个正式治理入口。
- 为什么要做：如果数据类型分类、目录布局、元数据、缺口检测和修复总结分散在多篇文档，最直接的后果就是改下载链、补历史或做训练前检查时读错口径，影响数据真相和后续赚钱证据。
- 做完如何判断有没有用：后续协作者只看本文，就能回答`数据放哪、元数据怎么看、缺口怎么判、哪些是已完成修复、哪些还只是边界约束`。

## 1）当前正式范围

- 数据类型与下载口径
  - 数据类型分类、事件驱动 / 日期驱动差异、无数据语义都以本文为准。
- 存储布局
  - 统一存储与目录分层以本文为总入口，代码事实仍以正式契约和实现为准。
- 元数据
  - 元数据的职责、格式约束、修复边界和重建原则统一收口在本文。
- 缺口治理
  - 缺口检测、事件驱动数据的缺口口径、修复总结统一在本文说明。

## 2）正式入口

- 项目入口
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 代码与契约入口
  - `share/contracts/unified_storage_layout.py`
  - 相关数据下载、元数据管理、GapAnalysis 与下载核心实现
- 运行与修复入口
  - 正式下载 / 元数据重建 / 缺口分析工具链

## 3）固定边界

- 不再维护第二套`数据类型解释文档`、`元数据修复总结文档`、`缺口设计长文`。
- 不得把一次性修复报告重新当作当前正式设计入口。
- 数据目录、元数据、缺口检测若未来要变，必须先更新本文与正式契约，再改代码。

## 4）吸收范围

- 本文吸收并替代以下文档的正式入口职责：
  - `docs/DATA_TYPE_CLASSIFICATION_AND_DOWNLOAD_STRATEGY.md`
  - `docs/DATA_CHARACTERISTICS_ANALYSIS.md`
  - `docs/UNIFIED_STORAGE_STRATEGY_DESIGN.md`
  - `docs/METADATA_DESIGN.md`
  - `docs/METADATA_FIX_SUMMARY.md`
  - `docs/GAP_DETECTION_DESIGN.md`
  - `docs/GAP_ANALYSIS_FIX_SUMMARY.md`
  - `docs/EVENT_DRIVEN_DATA_GAP_STRATEGY.md`
  - `docs/STOCK_BASIC_INFO_FIX_SUMMARY.md`
  - `docs/symbol_writer_operations.md`
  - `docs/NO_DATA_TYPES_ANALYSIS.md`
  - `docs/data/margin_detail_assessment.md`

## 5）追溯说明

- 上述文档中的历史设计推导、阶段修复过程和单次问题背景，不再分别保留为入口。
- 后续若需要追溯历史实现阶段，以 Git 历史和运行期证据为准，不再回到多篇旧文档分头查找。
