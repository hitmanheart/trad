# 路径: zui/pages/trading_plan_page_modules/DOMAIN_BOUNDARIES.md
# 文件: DOMAIN_BOUNDARIES.md
# 职责: trading_plan_page 的内部模块“逻辑分包/领域边界”说明（不移动文件，稳定 import surface）。

## 目标

- 保持 `zui/pages/trading_plan_page.py` 为对外稳定入口（UI 调用侧不应直接依赖 internal modules）。
- 将渲染/视图模型/SSOT 加载等大段实现下沉到 `trading_plan_page_modules/`，避免主文件再次膨胀。
- 防止子模块互相依赖与静态绑定依赖（避免循环依赖与 UI 行为回归）。

## 领域分组（逻辑分包，不改变路径）

- SSOT loaders（读取落盘事实）
  - `trading_plan_page_ssot_loaders.py`

- View models（视图模型）
  - `trading_plan_page_view_models.py`

- Display adapters（展示适配/格式化）
  - `trading_plan_page_display_adapters.py`

- Evidence renderers（证据/诊断渲染）
  - `trading_plan_page_evidence_renderers.py`
  - `trading_plan_page_evidence_team_panel.py`：团队席位、仲裁贡献、同质化与 diagnostics 汇总；
    仅消费已生成的 plan diagnostics / trader evidence，必须通过显式参数接收展示 readout，
    不得读取服务、提交 scheduler request、改写计划或反向导入主页面。

- Interpretation renderers（解释性渲染）
  - `trading_plan_page_interpretation_renderers.py`

- Exporters（导出）
  - `trading_plan_page_exporters.py`

## 依赖方向与禁止事项（强约束）

- 对外稳定入口（唯一）：`zui/pages/trading_plan_page.py`
- internal-only 子模块：
  - 禁止：子模块之间互相 import（包括相对导入与绝对导入 modules 包）
  - 禁止：子模块在模块顶层导入 `zui.pages.trading_plan_page` 并静态绑定依赖
  - 允许：在函数体内 runtime-bind `import zui.pages.trading_plan_page as svc`
  - 允许：`if TYPE_CHECKING:` 内导入类型提示（仅类型，不参与运行期依赖）

## 工程护栏（tests）

- 边界护栏测试：`tests/unit/test_internal_modules_boundary_guards.py`
