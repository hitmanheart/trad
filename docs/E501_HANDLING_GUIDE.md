# E501 行长度处理指南

## 策略概述

本项目采用**分层处理**策略来管理E501（行长度超过100字符）问题：

### 1. 局部忽略策略

#### 自动忽略的文件类型
- **测试文件** (`tests/**/*.py`): 允许长行（mock路径、断言消息等）
- **配置文件** (`config/**/*.py`): 允许长行（URL、路径、配置字符串等）
- **数据处理** (`**/data/**/*.py`): 允许长行（SQL、数据源URL等）
- **生成代码** (`**/generated/**/*.py`): 允许长行

#### 手动忽略特殊情况
对于其他文件中真正不可避免的长行，使用行内忽略：

```python
# SQL语句
query = "SELECT very_long_column_name, another_very_long_column_name FROM very_long_table_name WHERE condition = 'value'"  # noqa: E501

# URL或路径
api_url = "https://api.example.com/v1/very/long/endpoint/path/with/many/parameters?param1=value1&param2=value2"  # noqa: E501

# 长字符串或模板
message = "这是一个很长的错误消息，包含了详细的上下文信息和用户指导，不适合拆分成多行"  # noqa: E501
```

### 2. 自动格式化工具

项目已配置以下自动格式化工具：

#### Pre-commit Hook
- **ruff-format**: 自动格式化代码
- **ruff**: 自动修复可修复的lint问题

#### 使用方法
```bash
# 安装pre-commit
pip install pre-commit
pre-commit install

# 手动运行格式化
pre-commit run --all-files
```

### 3. CI优先级分层

#### 关键问题（阻断构建）
- **F**: 语法错误、未定义变量等
- **B**: 潜在bug和安全问题
- **UP**: 现代化Python语法

#### 风格问题（非阻断）
- **E**: 代码风格问题（包括E501）
- 仅报告，不阻断合并

## 最佳实践

### 应该拆分的长行
```python
# ❌ 避免：复杂的函数调用
result = some_service.very_long_method_name(param1, param2, param3, param4, param5)

# ✅ 推荐：拆分参数
result = some_service.very_long_method_name(
    param1, param2, param3, 
    param4, param5
)
```

### 可以保持的长行
```python
# ✅ 可接受：SQL语句
query = "SELECT id, name, email FROM users WHERE status = 'active' AND created_at > '2024-01-01'"  # noqa: E501

# ✅ 可接受：URL
api_endpoint = "https://api.trading.com/v1/market/data/realtime?symbols=AAPL,GOOGL&fields=price,volume"  # noqa: E501
```

## 配置文件

### pyproject.toml
```toml
[tool.ruff.lint]
select = ["E", "F", "B", "I", "UP"]
ignore = ["F821"]

per-file-ignores = {
    "tests/**/*.py" = ["E501"],
    "config/**/*.py" = ["E501"],
    "**/data/**/*.py" = ["E501"],
    "**/generated/**/*.py" = ["E501"],
}
```

### CI配置
- 关键问题检查：阻断构建
- 风格问题检查：仅报告，不阻断

这种策略既保证了代码质量，又避免了过度严格的风格要求影响开发效率。