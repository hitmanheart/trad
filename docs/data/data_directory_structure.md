# 📁 统一数据目录结构规范

## 🎯 设计目标
- **统一性**: 所有数据集中管理，避免分散
- **清晰性**: 按数据类型和来源分类存储
- **扩展性**: 支持未来数据类型扩展
- **可维护性**: 目录结构清晰，易于理解和维护

## 📊 目录结构详解

### `/app/trad_data/unified/` - 统一数据根目录

#### 1. `/raw/` - 原始数据
```
raw/
├── stock/                    # 股票相关数据
│   ├── daily/               # 日线数据
│   ├── minute/              # 分钟线数据
│   ├── fundamental/         # 基本面数据
│   └── technical/           # 技术指标数据
├── news/                    # 新闻数据
│   ├── company/             # 公司新闻
│   ├── industry/            # 行业新闻
│   ├── policy/              # 政策新闻
│   └── macro/               # 宏观新闻
└── policy/                  # 政策数据
    ├── gov/                 # 政府政策
    ├── regulatory/           # 监管政策
    └── industry/            # 行业政策
```

#### 2. `/processed/` - 处理后的数据
```
processed/
├── features/                # 特征工程数据
│   ├── technical/          # 技术特征
│   ├── fundamental/        # 基本面特征
│   └── news_sentiment/     # 新闻情感特征
├── signals/                # 交易信号
└── labels/                 # 标签数据
```

#### 3. `/cache/` - 缓存数据
```
cache/
├── l0_memory/              # L0 内存缓存
├── l1_redis/               # L1 Redis缓存
└── l2_mongodb/             # L2 MongoDB缓存
```

#### 4. `/archive/` - 归档数据
```
archive/
├── yearly/                 # 按年归档
└── monthly/                # 按月归档
```

## 📋 数据迁移计划

### 阶段1: 数据迁移
- [x] 创建统一目录结构
- [ ] 迁移股票数据到 `/raw/stock/daily/`
- [ ] 迁移新闻政策数据到对应目录
- [ ] 更新数据加载配置

### 阶段2: 配置更新
- [ ] 更新数据加载器配置
- [ ] 更新缓存配置
- [ ] 更新数据处理器配置

### 阶段3: 验证测试
- [ ] 验证数据完整性
- [ ] 测试数据加载功能
- [ ] 更新文档说明

## 🔧 文件命名规范

### 股票数据
```
{symbol}_{start_date}_{end_date}_{type}.{ext}
示例: 000001.SZ_2023-01-01_2023-12-31_daily.csv
```

### 新闻数据
```
{source}_{date}_{category}_{hash}.{ext}
示例: sina_2023-12-31_company_news_abc123.json
```

### 政策数据
```
{source}_{date}_{type}_{title_hash}.{ext}
示例: gov_2023-12-31_regulatory_policy_xyz789.json
```

## 📊 当前状态

### 已存在数据
- **股票日线数据**: 48个文件，时间范围2020-2024年
- **存储位置**: 已迁移到 `/app/trad_data/unified/raw/stock/daily/`

### 待获取数据
- **新闻数据**: 需要启动新闻采集器
- **政策数据**: 需要启动政策采集器
- **财务数据**: 需要启动财务数据采集

## 🚀 下一步行动

1. **立即执行**: 迁移现有股票数据
2. **配置更新**: 更新数据加载器配置
3. **数据采集**: 启动新闻政策数据采集
4. **验证测试**: 确保数据完整性

## 📈 扩展规划

### 未来支持的数据类型
- **期权数据**: `/raw/options/`
- **期货数据**: `/raw/futures/`
- **外汇数据**: `/raw/forex/`
- **加密货币**: `/raw/crypto/`
- **经济数据**: `/raw/economic/`

### 数据版本控制
- 使用Git LFS管理大文件
- 数据变更记录
- 回滚机制支持
