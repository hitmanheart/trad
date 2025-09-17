// MongoDB测试数据库初始化脚本

// 切换到测试数据库
db = db.getSiblingDB('trad_test');

// 创建测试用户
db.createUser({
  user: 'test_user',
  pwd: 'test_pass',
  roles: [
    {
      role: 'readWrite',
      db: 'trad_test'
    }
  ]
});

print('✓ 创建测试用户: test_user');

// 创建测试集合和索引

// 1. 数据状态集合
db.createCollection('data_status');
db.data_status.createIndex({ 'symbol': 1, 'data_type': 1, 'date': 1 }, { unique: true });
db.data_status.createIndex({ 'status': 1 });
db.data_status.createIndex({ 'last_updated': 1 });
db.data_status.createIndex({ 'data_type': 1 });
print('✓ 创建数据状态集合和索引');

// 2. 缺口分析集合
db.createCollection('gap_analysis');
db.gap_analysis.createIndex({ 'symbol': 1, 'data_type': 1 }, { unique: true });
db.gap_analysis.createIndex({ 'priority': 1 });
db.gap_analysis.createIndex({ 'status': 1 });
db.gap_analysis.createIndex({ 'created_at': 1 });
print('✓ 创建缺口分析集合和索引');

// 3. 错误日志集合
db.createCollection('error_logs');
db.error_logs.createIndex({ 'timestamp': 1 });
db.error_logs.createIndex({ 'error_type': 1 });
db.error_logs.createIndex({ 'severity': 1 });
db.error_logs.createIndex({ 'symbol': 1, 'data_type': 1 });
print('✓ 创建错误日志集合和索引');

// 4. 审计日志集合
db.createCollection('audit_logs');
db.audit_logs.createIndex({ 'timestamp': 1 });
db.audit_logs.createIndex({ 'stage': 1 });
db.audit_logs.createIndex({ 'trace_id': 1 });
db.audit_logs.createIndex({ 'operation': 1 });
print('✓ 创建审计日志集合和索引');

// 5. 数据质量指标集合
db.createCollection('data_quality_metrics');
db.data_quality_metrics.createIndex({ 'symbol': 1, 'data_type': 1, 'date': 1 }, { unique: true });
db.data_quality_metrics.createIndex({ 'quality_score': 1 });
db.data_quality_metrics.createIndex({ 'data_type': 1 });
print('✓ 创建数据质量指标集合和索引');

// 插入测试数据

// 测试股票数据状态
db.data_status.insertMany([
  {
    symbol: '000001',
    data_type: 'stock',
    status: 'OK',
    date: new Date('2024-01-15'),
    last_updated: new Date(),
    file_path: '/data/stock/000001/2024-01-15.csv',
    file_size: 1024,
    record_count: 100
  },
  {
    symbol: '000002',
    data_type: 'stock',
    status: 'ERROR',
    date: new Date('2024-01-15'),
    last_updated: new Date(),
    file_path: '/data/stock/000002/2024-01-15.csv',
    error_message: '文件损坏',
    file_size: 0,
    record_count: 0
  },
  {
    symbol: '000003',
    data_type: 'stock',
    status: 'MISSING',
    date: new Date('2024-01-15'),
    last_updated: new Date(),
    expected_file_path: '/data/stock/000003/2024-01-15.csv'
  }
]);
print('✓ 插入测试股票数据状态');

// 测试基金数据状态
db.data_status.insertMany([
  {
    symbol: '110001',
    data_type: 'fund',
    status: 'OK',
    date: new Date('2024-01-15'),
    last_updated: new Date(),
    file_path: '/data/fund/110001/2024-01-15.csv',
    file_size: 512,
    record_count: 50
  },
  {
    symbol: '110002',
    data_type: 'fund',
    status: 'WARNING',
    date: new Date('2024-01-15'),
    last_updated: new Date(),
    file_path: '/data/fund/110002/2024-01-15.csv',
    warning_message: '数据不完整',
    file_size: 256,
    record_count: 25
  }
]);
print('✓ 插入测试基金数据状态');

// 测试指数数据状态
db.data_status.insertMany([
  {
    symbol: '000300',
    data_type: 'index',
    status: 'OK',
    date: new Date('2024-01-15'),
    last_updated: new Date(),
    file_path: '/data/index/000300/2024-01-15.csv',
    file_size: 2048,
    record_count: 200
  }
]);
print('✓ 插入测试指数数据状态');

// 测试缺口分析数据
db.gap_analysis.insertMany([
  {
    symbol: '000001',
    data_type: 'stock',
    gaps: [
      {
        start_date: new Date('2024-01-10'),
        end_date: new Date('2024-01-12'),
        gap_days: 3,
        priority: 'HIGH',
        reason: 'MISSING_DATA'
      }
    ],
    total_gaps: 1,
    priority: 'HIGH',
    status: 'PENDING',
    created_at: new Date(),
    updated_at: new Date()
  },
  {
    symbol: '000002',
    data_type: 'stock',
    gaps: [
      {
        start_date: new Date('2024-01-15'),
        end_date: new Date('2024-01-15'),
        gap_days: 1,
        priority: 'CRITICAL',
        reason: 'ERROR_DATA'
      }
    ],
    total_gaps: 1,
    priority: 'CRITICAL',
    status: 'PENDING',
    created_at: new Date(),
    updated_at: new Date()
  }
]);
print('✓ 插入测试缺口分析数据');

// 测试错误日志数据
db.error_logs.insertMany([
  {
    timestamp: new Date(),
    error_type: 'FILE_CORRUPTION',
    severity: 'HIGH',
    symbol: '000002',
    data_type: 'stock',
    message: '文件损坏，无法读取数据',
    file_path: '/data/stock/000002/2024-01-15.csv',
    stack_trace: 'Error reading file...',
    context: {
      file_size: 0,
      expected_size: 1024
    }
  },
  {
    timestamp: new Date(),
    error_type: 'DATA_INCOMPLETE',
    severity: 'MEDIUM',
    symbol: '110002',
    data_type: 'fund',
    message: '数据不完整，缺少部分字段',
    file_path: '/data/fund/110002/2024-01-15.csv',
    context: {
      missing_fields: ['close_price', 'volume'],
      record_count: 25,
      expected_count: 50
    }
  }
]);
print('✓ 插入测试错误日志数据');

// 测试审计日志数据
db.audit_logs.insertMany([
  {
    timestamp: new Date(),
    stage: 'gap_analysis',
    trace_id: 'test-trace-001',
    operation: 'analyze_gaps',
    details: {
      symbols_processed: ['000001', '000002', '000003'],
      gaps_found: 2,
      processing_time: 1.5
    },
    status: 'SUCCESS'
  },
  {
    timestamp: new Date(),
    stage: 'error_processing',
    trace_id: 'test-trace-002',
    operation: 'process_errors',
    details: {
      errors_processed: 2,
      suggestions_generated: 2,
      processing_time: 0.8
    },
    status: 'SUCCESS'
  }
]);
print('✓ 插入测试审计日志数据');

// 测试数据质量指标数据
db.data_quality_metrics.insertMany([
  {
    symbol: '000001',
    data_type: 'stock',
    date: new Date('2024-01-15'),
    quality_score: 0.95,
    completeness: 1.0,
    accuracy: 0.98,
    consistency: 0.92,
    timeliness: 0.90,
    issues: [],
    calculated_at: new Date()
  },
  {
    symbol: '000002',
    data_type: 'stock',
    date: new Date('2024-01-15'),
    quality_score: 0.0,
    completeness: 0.0,
    accuracy: 0.0,
    consistency: 0.0,
    timeliness: 0.0,
    issues: ['FILE_CORRUPTION', 'DATA_MISSING'],
    calculated_at: new Date()
  },
  {
    symbol: '110002',
    data_type: 'fund',
    date: new Date('2024-01-15'),
    quality_score: 0.75,
    completeness: 0.5,
    accuracy: 0.95,
    consistency: 0.85,
    timeliness: 0.90,
    issues: ['DATA_INCOMPLETE'],
    calculated_at: new Date()
  }
]);
print('✓ 插入测试数据质量指标数据');

// 创建视图（用于复杂查询测试）
db.createView(
  'data_status_summary',
  'data_status',
  [
    {
      $group: {
        _id: {
          data_type: '$data_type',
          status: '$status'
        },
        count: { $sum: 1 },
        total_size: { $sum: '$file_size' },
        total_records: { $sum: '$record_count' }
      }
    },
    {
      $sort: {
        '_id.data_type': 1,
        '_id.status': 1
      }
    }
  ]
);
print('✓ 创建数据状态汇总视图');

// 创建错误统计视图
db.createView(
  'error_statistics',
  'error_logs',
  [
    {
      $group: {
        _id: {
          error_type: '$error_type',
          severity: '$severity',
          data_type: '$data_type'
        },
        count: { $sum: 1 },
        latest_occurrence: { $max: '$timestamp' },
        symbols_affected: { $addToSet: '$symbol' }
      }
    },
    {
      $addFields: {
        symbols_count: { $size: '$symbols_affected' }
      }
    },
    {
      $sort: {
        count: -1,
        latest_occurrence: -1
      }
    }
  ]
);
print('✓ 创建错误统计视图');

print('\n🎉 MongoDB测试数据库初始化完成！');
print('📊 数据统计:');
print('  - 数据状态记录:', db.data_status.countDocuments());
print('  - 缺口分析记录:', db.gap_analysis.countDocuments());
print('  - 错误日志记录:', db.error_logs.countDocuments());
print('  - 审计日志记录:', db.audit_logs.countDocuments());
print('  - 数据质量指标记录:', db.data_quality_metrics.countDocuments());
print('  - 创建视图数量: 2');
print('\n✅ 测试环境准备就绪！');
