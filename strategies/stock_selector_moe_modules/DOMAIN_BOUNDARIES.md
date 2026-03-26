# 路径: strategies/stock_selector_moe_modules/DOMAIN_BOUNDARIES.md
# 文件: DOMAIN_BOUNDARIES.md
# 职责: stock_selector_moe 的内部模块“逻辑分包/领域边界”说明（不移动文件，稳定 import surface）。

## 目标

- 保持 `strategies/stock_selector_moe.py` 为唯一对外稳定入口（调用方/测试应只依赖该文件）。
- 将大段实现下沉到 `stock_selector_moe_modules/`，避免主文件再次膨胀。
- 防止子模块互相依赖与静态绑定依赖（避免 monkeypatch drift / 循环依赖）。

## 领域分组（逻辑分包，不改变路径）

- Trader lane selectors（按 trader_lane 选择/融合相关逻辑）
  - `stock_selector_moe_trader_lane_selectors.py`

- Fundamental filters（基本面过滤/约束相关逻辑）
  - `stock_selector_moe_fundamental_filters.py`

## 依赖方向与禁止事项（强约束）

- 对外稳定入口（唯一）：`strategies/stock_selector_moe.py`
- internal-only 子模块：
  - 禁止：子模块之间互相 import（包括相对导入与绝对导入 modules 包）
  - 禁止：子模块在模块顶层导入 `strategies.stock_selector_moe` 并静态绑定依赖
  - 允许：在函数体内 runtime-bind `import strategies.stock_selector_moe as svc`
  - 允许：`if TYPE_CHECKING:` 内导入类型提示（仅类型，不参与运行期依赖）

## 工程护栏（tests）

- 边界护栏测试：`tests/unit/test_internal_modules_boundary_guards.py`
