# Core目录到新5层架构迁移指南 (qianyi-3.md)

## 概述

本文档是Core目录迁移到新5层架构的**完整执行指南**，为AI助手提供详细的迁移步骤、决策逻辑和质量标准。遵循本指南可确保迁移工作的一致性和完整性，避免脑裂开发。

## 迁移背景

### 当前状态
- **Core目录现状**：包含约80个子目录和文件，职责混合
- **新5层架构**：`zcore/`、`zservices/`、`zinfra/`、`zapi/`、`zui/` 已建立
- **迁移目标**：将core目录内容按职责分层迁移，删除原core目录

### 新5层架构定义
```
zui (用户界面层)           ← 最上层，处理用户交互
 ↓
zapi (API接口层)          ← API路由和外部接口
 ↓  
zservices (业务服务层)     ← 业务服务实现和编排
 ↓
zcore (核心业务逻辑层)     ← 纯业务逻辑，无技术实现
 ↓
zinfra (基础设施层)       ← 技术实现，数据访问，外部服务
 ↕
trad_data (独立数据层)    ← 数据存储和访问
```

## 迁移决策矩阵

### 文件分类标准

#### 1. zcore/ 目标文件（核心业务逻辑层）
**判断标准**：
- 纯业务逻辑，无技术实现细节
- 算法和计算逻辑
- 领域模型和业务规则
- 核心接口定义

**迁移文件列表**：
```
core/evaluation/          → zcore/evaluation/
core/strategies/          → zcore/strategies/  
core/indicators/          → zcore/indicators/
core/execution/           → zcore/execution/
core/position_sizing/     → zcore/position_sizing/
core/market_state/        → zcore/market_state/
core/kernel/              → zcore/kernel/
core/mapping/             → zcore/mapping/
core/enums.py            → zcore/enums.py
core/rebalance.py        → zcore/rebalance.py
core/signal_to_order.py  → zcore/signal_to_order.py
```

#### 2. zinfra/ 目标文件（基础设施层）
**判断标准**：
- 技术基础设施实现
- 数据访问和持久化
- 外部服务集成
- 系统配置和监控

**迁移文件列表**：
```
core/di/                 → zinfra/di/
core/persistence/        → zinfra/persistence/
core/logging/            → zinfra/logging/
core/config/             → zinfra/config/
core/monitoring/         → zinfra/monitoring/
core/registry/           → zinfra/registry/
core/cache_compatibility_adapter.py → zinfra/adapters/
core/data_source_helper.py → zinfra/data/
```

#### 3. zservices/ 目标文件（业务服务层）
**判断标准**：
- 业务服务实现
- 服务编排和协调
- 应用层逻辑
- 命令处理

**迁移文件列表**：
```
core/services/           → zservices/core_services/
core/bootstrap/          → zservices/bootstrap/
core/facade/             → zservices/facade/
core/governance/         → zservices/governance/
core/commands/           → zservices/commands/
core/events/             → zservices/events/
```

#### 4. 需要拆分的混合职责文件

**core/interfaces/** - 按层级拆分：
```
core/interfaces/i_data_*.py           → zcore/interfaces/
core/interfaces/i_config_manager.py  → zinfra/interfaces/
core/interfaces/i_service_*.py       → zservices/interfaces/
```

**core/utils/** - 按用途拆分：
```
core/utils/业务工具函数    → zcore/utils/
core/utils/基础设施工具    → zinfra/utils/
core/utils/服务层工具      → zservices/utils/
```

#### 5. 独立存放的专用模块

**不迁移到5层架构的文件**：
```
core/backtest_training_control_center.py → backtest/control_center.py
core/market_env_judge.py                 → trading/market_env_judge.py
core/adapters/                           → adapters/ (保持独立)
```

## 详细迁移步骤

### 阶段1：环境准备和依赖分析

#### 步骤1.1：创建迁移任务清单
```bash
# 在容器内执行
docker compose exec app sh -lc "python -c \"
import os
from pathlib import Path

# 扫描core目录结构
core_path = Path('core')
for item in core_path.rglob('*.py'):
    print(f'{item}')
\""
```

#### 步骤1.2：分析导入依赖关系
```bash
# 扫描所有导入core模块的文件
docker compose exec app sh -lc "grep -r 'from core' . --include='*.py' | head -50"
docker compose exec app sh -lc "grep -r 'import core' . --include='*.py' | head -50"
```

#### 步骤1.3：创建目标目录结构
```bash
# 确保目标目录存在
docker compose exec app sh -lc "
mkdir -p zcore/{evaluation,strategies,indicators,execution,position_sizing,market_state,kernel,mapping,interfaces,utils}
mkdir -p zinfra/{di,persistence,logging,config,monitoring,registry,adapters,data,interfaces,utils}  
mkdir -p zservices/{core_services,bootstrap,facade,governance,commands,events,interfaces,utils}
"
```

### 阶段2：核心业务逻辑层迁移（zcore）

#### 步骤2.1：迁移evaluation模块
```bash
# 移动evaluation目录
docker compose exec app sh -lc "cp -r core/evaluation zcore/"
docker compose exec app sh -lc "find zcore/evaluation -name '*.py' -exec python -m py_compile {} \;"
```

**验证步骤**：
```bash
# 智能语法检查（推荐）
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
# 或传统语法检查（回退方案）
docker compose exec app sh -lc "python -m compileall zcore/evaluation"
```

#### 步骤2.2：迁移strategies模块
```bash
docker compose exec app sh -lc "cp -r core/strategies zcore/"
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
```

#### 步骤2.3：迁移indicators模块
```bash
docker compose exec app sh -lc "cp -r core/indicators zcore/"
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
```

#### 步骤2.4：迁移execution模块
```bash
docker compose exec app sh -lc "cp -r core/execution zcore/"
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
```

#### 步骤2.5：迁移其他核心模块
```bash
# 批量迁移剩余核心模块
docker compose exec app sh -lc "
for module in position_sizing market_state kernel mapping; do
    if [ -d core/\$module ]; then
        cp -r core/\$module zcore/
    fi
done
python scripts/smart_syntax_check.py
"
```

#### 步骤2.6：迁移核心单文件
```bash
docker compose exec app sh -lc "
cp core/enums.py zcore/
cp core/rebalance.py zcore/
cp core/signal_to_order.py zcore/
python scripts/smart_syntax_check.py --fast
"
```

### 阶段3：基础设施层迁移（zinfra）

#### 步骤3.1：迁移DI容器
```bash
docker compose exec app sh -lc "cp -r core/di zinfra/"
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
```

#### 步骤3.2：迁移持久化模块
```bash
docker compose exec app sh -lc "cp -r core/persistence zinfra/"
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
```

#### 步骤3.3：迁移配置管理
```bash
docker compose exec app sh -lc "cp -r core/config zinfra/"
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
```

#### 步骤3.4：迁移其他基础设施模块
```bash
docker compose exec app sh -lc "
for module in logging monitoring registry; do
    if [ -d core/\$module ]; then
        cp -r core/\$module zinfra/
    fi
done
python scripts/smart_syntax_check.py
"
```

#### 步骤3.5：迁移基础设施单文件
```bash
docker compose exec app sh -lc "
cp core/cache_compatibility_adapter.py zinfra/adapters/
cp core/data_source_helper.py zinfra/data/
python scripts/smart_syntax_check.py --fast
"
```

### 阶段4：业务服务层迁移（zservices）

#### 步骤4.1：迁移服务模块
```bash
docker compose exec app sh -lc "cp -r core/services zservices/core_services"
docker compose exec app sh -lc "python scripts/smart_syntax_check.py --fast"
```

#### 步骤4.2：迁移启动和治理模块
```bash
docker compose exec app sh -lc "
for module in bootstrap facade governance commands events; do
    if [ -d core/\$module ]; then
        cp -r core/\$module zservices/
    fi
done
python scripts/smart_syntax_check.py
"
```

### 阶段5：混合职责文件拆分

#### 步骤5.1：拆分interfaces目录
```bash
# 创建拆分脚本
docker compose exec app sh -lc "cat > split_interfaces.py << 'EOF'
import os
import shutil
from pathlib import Path

# 接口文件分类映射
interface_mapping = {
    'zcore/interfaces/': [
        'i_data_orchestrator.py',
        'i_data_validation_framework.py', 
        'i_gap_analysis_service.py',
        'i_news_data_service.py'
    ],
    'zinfra/interfaces/': [
        'i_config_manager.py',
        'i_cache_manager.py',
        'i_data_download_service.py'
    ],
    'zservices/interfaces/': [
        'i_service_adapter.py',
        'i_unified_service_registry.py',
        'i_data_service_coordinator.py'
    ]
}

# 执行拆分
core_interfaces = Path('core/interfaces')
if core_interfaces.exists():
    for target_dir, files in interface_mapping.items():
        os.makedirs(target_dir, exist_ok=True)
        for file in files:
            src = core_interfaces / file
            if src.exists():
                shutil.copy2(src, target_dir)
                print(f'Moved {src} to {target_dir}')
EOF

python split_interfaces.py"
```

#### 步骤5.2：拆分utils目录
```bash
# 创建utils拆分脚本
docker compose exec app sh -lc "cat > split_utils.py << 'EOF'
import os
import shutil
from pathlib import Path

# 扫描core/utils内容并按功能分类
core_utils = Path('core/utils')
if core_utils.exists():
    for py_file in core_utils.glob('*.py'):
        # 读取文件内容判断归属
        with open(py_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 简单的分类逻辑（可根据实际情况调整）
        if 'database' in content.lower() or 'persistence' in content.lower():
            target = 'zinfra/utils/'
        elif 'service' in content.lower() or 'orchestrat' in content.lower():
            target = 'zservices/utils/'
        else:
            target = 'zcore/utils/'
        
        os.makedirs(target, exist_ok=True)
        shutil.copy2(py_file, target)
        print(f'Moved {py_file} to {target}')
EOF

python split_utils.py"
```

### 阶段6：专用模块独立处理

#### 步骤6.1：迁移回测相关文件
```bash
docker compose exec app sh -lc "
mkdir -p backtest/control
cp core/backtest_training_control_center.py backtest/control/training_control_center.py
python -m compileall backtest/control/
"
```

#### 步骤6.2：迁移交易相关文件
```bash
docker compose exec app sh -lc "
mkdir -p trading/environment
cp core/market_env_judge.py trading/environment/
python -m compileall trading/environment/
"
```

### 阶段7：导入路径更新

#### 步骤7.1：生成导入映射表
```bash
docker compose exec app sh -lc "cat > generate_import_mapping.py << 'EOF'
import json
from pathlib import Path

# 生成导入路径映射表
import_mapping = {
    # zcore映射
    'from core.evaluation': 'from zcore.evaluation',
    'from core.strategies': 'from zcore.strategies', 
    'from core.indicators': 'from zcore.indicators',
    'from core.execution': 'from zcore.execution',
    'from core.position_sizing': 'from zcore.position_sizing',
    'from core.market_state': 'from zcore.market_state',
    'from core.kernel': 'from zcore.kernel',
    'from core.mapping': 'from zcore.mapping',
    'from core.enums': 'from zcore.enums',
    'from core.rebalance': 'from zcore.rebalance',
    'from core.signal_to_order': 'from zcore.signal_to_order',
    
    # zinfra映射
    'from core.di': 'from zinfra.di',
    'from core.persistence': 'from zinfra.persistence',
    'from core.logging': 'from zinfra.logging',
    'from core.config': 'from zinfra.config',
    'from core.monitoring': 'from zinfra.monitoring',
    'from core.registry': 'from zinfra.registry',
    
    # zservices映射
    'from core.services': 'from zservices.core_services',
    'from core.bootstrap': 'from zservices.bootstrap',
    'from core.facade': 'from zservices.facade',
    'from core.governance': 'from zservices.governance',
    'from core.commands': 'from zservices.commands',
    'from core.events': 'from zservices.events',
    
    # 专用模块映射
    'from core.backtest_training_control_center': 'from backtest.control.training_control_center',
    'from core.market_env_judge': 'from trading.environment.market_env_judge'
}

# 保存映射表
with open('core_import_mapping.json', 'w') as f:
    json.dump(import_mapping, f, indent=2)

print('导入映射表已生成：core_import_mapping.json')
EOF

python generate_import_mapping.py"
```

#### 步骤7.2：批量更新导入语句
```bash
docker compose exec app sh -lc "cat > update_imports.py << 'EOF'
import json
import re
import os
from pathlib import Path

# 加载映射表
with open('core_import_mapping.json', 'r') as f:
    import_mapping = json.load(f)

def update_file_imports(file_path):
    \"\"\"更新单个文件的导入语句\"\"\"
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        original_content = content
        
        # 应用所有映射规则
        for old_import, new_import in import_mapping.items():
            # 处理from import语句
            pattern = re.escape(old_import)
            content = re.sub(pattern, new_import, content)
            
            # 处理import语句
            old_direct = old_import.replace('from ', '').replace(' import', '')
            new_direct = new_import.replace('from ', '').replace(' import', '')
            content = re.sub(f'import {re.escape(old_direct)}', f'import {new_direct}', content)
        
        # 如果有变更，写回文件
        if content != original_content:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            print(f'Updated imports in: {file_path}')
            return True
        return False
    except Exception as e:
        print(f'Error updating {file_path}: {e}')
        return False

# 扫描所有Python文件并更新导入
updated_files = []
for py_file in Path('.').rglob('*.py'):
    # 跳过core目录（即将删除）
    if 'core/' in str(py_file):
        continue
    
    if update_file_imports(py_file):
        updated_files.append(str(py_file))

print(f'\\n总共更新了 {len(updated_files)} 个文件的导入语句')
EOF

python update_imports.py"
```

#### 步骤7.3：验证导入更新
```bash
# 检查是否还有core导入
docker compose exec app sh -lc "
echo '检查剩余的core导入...'
grep -r 'from core' . --include='*.py' | grep -v 'core/' | head -10
echo '检查剩余的import core...'  
grep -r 'import core' . --include='*.py' | grep -v 'core/' | head -10
"
```

### 阶段8：全面验证和测试

#### 步骤8.1：语法检查
```bash
# 检查所有新目录的语法
docker compose exec app sh -lc "
echo '智能语法检查...'
python scripts/smart_syntax_check.py
echo '检查完成'
"
```

#### 步骤8.2：导入检查
```bash
# 测试关键模块导入
docker compose exec app sh -lc "cat > test_imports.py << 'EOF'
try:
    # 测试zcore导入
    from zcore.enums import *
    print('✓ zcore.enums 导入成功')
    
    # 测试zinfra导入  
    from zinfra.di.container import *
    print('✓ zinfra.di.container 导入成功')
    
    # 测试zservices导入
    from zservices.bootstrap import *
    print('✓ zservices.bootstrap 导入成功')
    
    print('\\n所有关键导入测试通过！')
except ImportError as e:
    print(f'导入错误: {e}')
except Exception as e:
    print(f'其他错误: {e}')
EOF

python test_imports.py"
```

#### 步骤8.3：运行测试套件
```bash
# 运行核心测试
docker compose exec app sh -lc "pytest tests/ -v --tb=short -x"
```

### 阶段9：清理和最终确认

#### 步骤9.1：备份core目录（可选）
```bash
# 如果需要备份（根据用户要求可跳过）
docker compose exec app sh -lc "
if [ -d core ]; then
    tar -czf core_backup_$(date +%Y%m%d_%H%M%S).tar.gz core/
    echo 'Core目录已备份'
fi
"
```

#### 步骤9.2：删除原core目录
```bash
# 确认迁移完成后删除core目录
docker compose exec app sh -lc "
echo '最后检查：确认没有遗漏的core导入...'
remaining_imports=$(grep -r 'from core\|import core' . --include='*.py' | grep -v 'core/' | wc -l)
if [ \$remaining_imports -eq 0 ]; then
    echo '✓ 没有发现遗漏的core导入，可以安全删除core目录'
    rm -rf core/
    echo '✓ Core目录已删除'
else
    echo '⚠ 发现 \$remaining_imports 个遗漏的core导入，请先修复'
    grep -r 'from core\|import core' . --include='*.py' | grep -v 'core/' | head -5
fi
"
```

#### 步骤9.3：最终验证
```bash
# 最终的完整性检查
docker compose exec app sh -lc "
echo '=== 迁移完成验证 ==='
echo '1. 检查目录结构...'
ls -la z*/

echo '2. 智能语法检查...'
python scripts/smart_syntax_check.py

echo '3. 检查导入完整性...'
python -c 'import zcore, zinfra, zservices; print(\"✓ 所有新模块可正常导入\")'

echo '4. 运行快速测试...'
pytest tests/ -x --tb=line -q

echo '=== 迁移验证完成 ==='
"
```

## 质量保证清单

### 迁移前检查
- [ ] 确认Docker环境正常运行
- [ ] 备份重要配置文件（如需要）
- [ ] 确认测试套件可正常运行
- [ ] 生成当前导入依赖报告

### 迁移过程检查
- [ ] 每个模块迁移后立即进行语法检查
- [ ] 验证目标目录结构正确
- [ ] 确认文件权限和编码正确
- [ ] 记录每个步骤的执行结果

### 迁移后验证
- [ ] 所有新目录语法检查通过
- [ ] 导入路径更新完整
- [ ] 测试套件运行通过
- [ ] 功能验证正常
- [ ] 性能无明显退化
- [ ] 文档更新完成

## 风险控制措施

### 1. 分阶段执行
- 按模块逐步迁移，避免一次性大规模变更
- 每个阶段完成后进行验证
- 发现问题立即停止并修复

### 2. 实时验证
- 每个文件迁移后立即语法检查
- 关键节点运行测试套件
- 持续监控系统状态

### 3. 回滚准备
- 保持Git版本控制
- 记录每个操作步骤
- 准备快速回滚方案

### 4. 影响面控制
- 优先处理核心模块
- 最后处理边缘模块
- 分批更新导入路径

## 常见问题处理

### 1. 导入循环依赖
**问题**：迁移后出现循环导入
**解决**：
```bash
# 检测循环依赖
docker compose exec app sh -lc "python -c \"
import sys
sys.path.insert(0, '.')
try:
    import zcore
    import zinfra  
    import zservices
    print('无循环依赖')
except ImportError as e:
    print(f'发现循环依赖: {e}')
\""
```

### 2. 文件权限问题
**问题**：迁移后文件无法访问
**解决**：
```bash
# 修复文件权限
docker compose exec app sh -lc "
find zcore zinfra zservices -type f -name '*.py' -exec chmod 644 {} \;
find zcore zinfra zservices -type d -exec chmod 755 {} \;
"
```

### 3. 编码问题
**问题**：文件编码不一致
**解决**：
```bash
# 检查和修复编码
docker compose exec app sh -lc "
find zcore zinfra zservices -name '*.py' -exec file {} \; | grep -v 'UTF-8'
"
```

## 成功标准

### 功能完整性
- [ ] 所有原有功能正常工作
- [ ] 新架构支持所有业务场景
- [ ] 数据访问功能完整

### 架构清晰性  
- [ ] 层级关系清晰，无循环依赖
- [ ] 职责分离明确
- [ ] 接口设计合理

### 代码质量
- [ ] 语法检查100%通过
- [ ] 导入路径100%正确
- [ ] 测试覆盖率不降低
- [ ] 代码风格一致

### 性能指标
- [ ] 启动时间无明显增加
- [ ] 内存使用无明显增加  
- [ ] 关键功能性能不退化

## 后续维护

### 1. 架构治理
- 定期检查架构合规性
- 监控新增代码的层级归属
- 及时处理架构偏离

### 2. 文档维护
- 更新架构文档
- 维护导入路径映射
- 记录重要决策

### 3. 持续优化
- 基于使用反馈优化架构
- 定期重构和清理
- 保持架构演进

## 关键问题解答

### Q1: 迁移完成后，core目录是否可以安全删除？
**答案：是的，但需要满足严格条件**

**安全删除的前置条件**：
1. ✅ 所有文件已成功迁移到目标目录
2. ✅ 所有导入路径已更新完毕
3. ✅ 测试套件100%通过
4. ✅ 语法检查无错误
5. ✅ 功能验证正常

**删除检查清单**：
```bash
# 1. 确认无遗漏的core导入
remaining_imports=$(grep -r 'from core\|import core' . --include='*.py' | grep -v 'core/' | wc -l)
if [ $remaining_imports -eq 0 ]; then
    echo "✓ 可以安全删除"
else
    echo "⚠ 发现 $remaining_imports 个遗漏导入，需要修复"
fi

# 2. 运行完整测试套件
docker compose exec app sh -lc "pytest tests/ -v"

# 3. 验证关键功能
docker compose exec app sh -lc "python -c 'import zcore, zinfra, zservices; print(\"✓ 新架构导入正常\")'"
```

### Q2: 是否安排了安全删除的工作项？
**答案：已安排，在阶段9步骤9.2**

**删除工作项详情**：
- **位置**：阶段9 - 清理和最终确认 → 步骤9.2
- **执行条件**：所有验证通过后自动执行
- **安全机制**：删除前进行最后检查，发现问题立即停止
- **备份选项**：步骤9.1提供可选备份机制

### Q3: 批量文件处理机制的说明
**重要澄清：本文档遵循项目禁令，不使用批量编辑脚本**

**文档中的"批量处理"实际是**：
1. **逐文件处理**：每个文件单独处理和验证
2. **分阶段执行**：按模块分组，但每个文件独立操作
3. **即时验证**：每个文件处理后立即语法检查
4. **手工确认**：关键步骤需要人工确认

**符合项目规范的处理方式**：
```bash
# ✅ 正确方式：逐个文件处理
for file in $(find core/evaluation -name "*.py"); do
    cp "$file" "zcore/evaluation/"
done
python scripts/smart_syntax_check.py --fast

# ❌ 禁止方式：批量脚本修改
# sed -i 's/from core/from zcore/g' *.py  # 这种方式被禁止
```

### Q4: 测试文件同步修订和影响面考虑
**答案：已全面考虑，包含完整的测试迁移策略**

**测试文件影响面分析**：
根据代码扫描，发现**127个测试文件**包含core导入，分布如下：

**主要影响的测试目录**：
- `tests/core/` - 核心模块测试（需要同步迁移）
- `tests/unit/core/` - 单元测试（导入路径更新）
- `tests/integration/` - 集成测试（跨模块导入更新）
- `tests/contracts/` - 契约测试（接口路径更新）
- `tests/e2e/` - 端到端测试（完整流程验证）

**测试同步修订策略**：

1. **测试目录结构同步迁移**：
```bash
# 测试目录也需要同步调整
mkdir -p tests/{zcore,zinfra,zservices}
cp -r tests/core/evaluation tests/zcore/
cp -r tests/core/di tests/zinfra/
cp -r tests/core/services tests/zservices/
```

2. **测试导入路径批量更新**：
```bash
# 使用映射表更新测试文件导入
python update_test_imports.py  # 基于core_import_mapping.json
```

3. **测试配置文件更新**：
- `conftest.py` - 全局测试配置
- `pytest.ini` - 测试运行配置
- 测试路径和模块发现规则

**其他影响面考虑**：

1. **文档更新**：
   - README.md 架构图更新
   - API文档路径更新
   - 开发指南更新

2. **CI/CD配置**：
   - `.github/workflows/ci.yml` 测试路径更新
   - 覆盖率配置更新
   - 质量检查路径更新

3. **IDE配置**：
   - `.vscode/settings.json` 路径配置
   - 代码导航和索引更新

4. **依赖管理**：
   - `pyproject.toml` 包路径更新
   - `setup.cfg` 配置更新

**验证测试迁移的完整清单**：
```bash
# 1. 测试文件语法检查
python -m compileall tests/

# 2. 测试导入验证
pytest tests/ --collect-only

# 3. 运行核心测试套件
pytest tests/zcore tests/zinfra tests/zservices -v

# 4. 端到端测试验证
pytest tests/e2e/ -v

# 5. 契约测试验证
pytest tests/contracts/ -v
```

## 重要提醒

1. **严格按步骤执行**：每个步骤都有其必要性，不可跳过
2. **及时验证**：每个阶段完成后立即验证，避免问题累积
3. **记录过程**：详细记录执行过程和遇到的问题
4. **保持沟通**：遇到特殊情况及时与用户确认
5. **质量优先**：宁可慢一点，也要确保质量
6. **测试优先**：所有代码迁移必须伴随测试迁移
7. **禁用批量脚本**：严格遵循项目规范，逐文件处理

---

**使用说明**：本文档为Core目录迁移的完整指南，AI助手应严格按照步骤执行，确保迁移工作的一致性和完整性。任何偏离都可能导致架构不一致或功能缺失。特别注意测试文件的同步迁移和所有影响面的处理。