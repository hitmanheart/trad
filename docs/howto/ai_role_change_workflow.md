# AI Role Change Workflow

## 0. 结论小结

- 新增或修改 AI 角色时，不再去历史草稿目录补长文。
- 当前正确做法是：
  - 先补正式契约
  - 再补当前 howto / architecture 文档
  - 然后实现代码与测试

## 1. 新增 AI 角色

1. 先定义业务目标与角色边界  
2. 明确上下游输入输出契约  
3. 在 `share/contracts` 或 `share/interfaces` 补契约  
4. 在当前正式文档中补充角色职责与边界  
5. 再做实现、测试、回放与评估

## 2. 修改既有 AI 角色

1. 记录变更动机  
2. 说明是否影响赚钱主链或下游契约  
3. 全局搜索现有实现与消费者，避免双实现  
4. 补测试  
5. 用当前正式 docs 更新变更说明

## 3. 当前不再允许的做法

- 不再把任何历史阶段长文当作角色改动入口
- 不再先写历史长文、后找代码事实
- 不再把阶段性草稿当正式契约

## 4. 相关正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/ai_roles/ai_collaboration_guide.md`
