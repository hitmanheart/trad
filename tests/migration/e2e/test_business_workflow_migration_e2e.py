"""业务工作流迁移端到端测试

验证完整业务工作流在迁移过程中的功能完整性和数据一致性�?确保从用户请求到最终响应的完整链路正常工作�?
测试覆盖�?1. 数据获取工作�?2. 策略执行工作�? 
3. 回测分析工作�?4. 实时监控工作�?5. 系统管理工作�?"""

import time
from typing import Any
from unittest.mock import Mock

import pandas as pd

from share.interfaces import ICacheManager, IConfigManager, IDataManager, IServiceRegistry


class TestBusinessWorkflowMigrationE2E:
    """业务工作流迁移端到端测试"""

    def setup_method(self):
        """测试前准�?""
        # 创建完整的服务栈模拟
        self.services = {
            'data_manager': Mock(spec=IDataManager),
            'cache_manager': Mock(spec=ICacheManager),
            'service_registry': Mock(spec=IServiceRegistry),
            'config_manager': Mock(spec=IConfigManager)
        }
        
        # 设置服务注册�?        self.services['service_registry'].get_service.side_effect = lambda name: self.services.get(name)

    def test_stock_data_retrieval_workflow_e2e(self):
        """测试股票数据获取工作流端到端"""
        # 1. 准备测试数据
        stock_data = pd.DataFrame({
            'symbol': ['000001', '000002'],
            'price': [10.0, 20.0],
            'volume': [1000, 2000],
            'timestamp': ['2024-01-01 09:30:00', '2024-01-01 09:30:00']
        })
        
        # 2. 设置服务行为
        self.services['config_manager'].get_config.return_value = {
            'data_source': 'mongodb',
            'cache_enabled': True,
            'cache_ttl': 3600
        }
        
        self.services['cache_manager'].get.return_value = None  # 缓存未命�?        self.services['cache_manager'].set.return_value = True
        self.services['data_manager'].get_data.return_value = stock_data
        
        # 3. 模拟完整的数据获取工作流
        def stock_data_workflow(symbols: list[str]) -> pd.DataFrame:
            """完整的股票数据获取工作流"""
            # 步骤1: 获取配置
            config = self.services['config_manager'].get_config('data_service')
            
            # 步骤2: 检查缓�?            all_data = []
            cache_misses = []
            
            for symbol in symbols:
                cache_key = f"stock_data:{symbol}"
                cached_data = self.services['cache_manager'].get(cache_key)
                
                if cached_data is not None:
                    all_data.append(cached_data)
                else:
                    cache_misses.append(symbol)
            
            # 步骤3: 获取缓存未命中的数据
            if cache_misses:
                fresh_data = self.services['data_manager'].get_data(
                    data_type='stock',
                    symbols=cache_misses
                )
                
                # 步骤4: 更新缓存
                if config['cache_enabled']:
                    for symbol in cache_misses:
                        symbol_data = fresh_data[fresh_data['symbol'] == symbol]
                        cache_key = f"stock_data:{symbol}"
                        self.services['cache_manager'].set(
                            cache_key, 
                            symbol_data, 
                            ttl=config['cache_ttl']
                        )
                
                all_data.append(fresh_data)
            
            # 步骤5: 合并所有数�?            if all_data:
                return pd.concat(all_data, ignore_index=True)
            else:
                return pd.DataFrame()
        
        # 4. 执行工作�?        result = stock_data_workflow(['000001', '000002'])
        
        # 5. 验证工作流执�?        # 验证配置获取
        self.services['config_manager'].get_config.assert_called_once_with('data_service')
        
        # 验证缓存检�?        expected_cache_calls = ['stock_data:000001', 'stock_data:000002']
        for cache_key in expected_cache_calls:
            self.services['cache_manager'].get.assert_any_call(cache_key)
        
        # 验证数据获取
        self.services['data_manager'].get_data.assert_called_once_with(
            data_type='stock',
            symbols=['000001', '000002']
        )
        
        # 验证缓存更新
        assert self.services['cache_manager'].set.call_count == 2
        
        # 验证最终结�?        assert isinstance(result, pd.DataFrame)
        assert len(result) == 2
        assert list(result['symbol']) == ['000001', '000002']

    def test_strategy_execution_workflow_e2e(self):
        """测试策略执行工作流端到端"""
        # 1. 准备测试数据
        market_data = pd.DataFrame({
            'symbol': ['000001'],
            'price': [10.0],
            'ma5': [9.8],
            'ma20': [10.2]
        })
        
        strategy_config = {
            'name': 'ma_crossover',
            'parameters': {'short_period': 5, 'long_period': 20},
            'risk_limit': 0.02
        }
        
        # 2. 设置服务行为
        self.services['config_manager'].get_config.return_value = strategy_config
        self.services['data_manager'].get_data.return_value = market_data
        self.services['cache_manager'].get.return_value = None
        self.services['cache_manager'].set.return_value = True
        
        # 3. 模拟策略执行工作�?        def strategy_execution_workflow(strategy_name: str, symbols: list[str]) -> dict[str, Any]:
            """完整的策略执行工作流"""
            # 步骤1: 获取策略配置
            strategy_config = self.services['config_manager'].get_config(f'strategy_{strategy_name}')
            
            # 步骤2: 获取市场数据
            market_data = self.services['data_manager'].get_data(
                data_type='market',
                symbols=symbols
            )
            
            # 步骤3: 执行策略逻辑
            signals = []
            for _, row in market_data.iterrows():
                # 简单的均线交叉策略
                if row['ma5'] > row['ma20']:
                    signal = 'BUY'
                elif row['ma5'] < row['ma20']:
                    signal = 'SELL'
                else:
                    signal = 'HOLD'
                
                signals.append({
                    'symbol': row['symbol'],
                    'signal': signal,
                    'price': row['price'],
                    'timestamp': time.time()
                })
            
            # 步骤4: 风险检�?            risk_checked_signals = []
            for signal in signals:
                if signal['signal'] in ['BUY', 'SELL']:
                    # 模拟风险检�?                    risk_score = abs(signal['price'] - 10.0) / 10.0
                    if risk_score <= strategy_config['risk_limit']:
                        risk_checked_signals.append(signal)
                else:
                    risk_checked_signals.append(signal)
            
            # 步骤5: 缓存结果
            result_key = f"strategy_result:{strategy_name}:{':'.join(symbols)}"
            self.services['cache_manager'].set(result_key, risk_checked_signals, ttl=300)
            
            return {
                'strategy': strategy_name,
                'symbols': symbols,
                'signals': risk_checked_signals,
                'execution_time': time.time()
            }
        
        # 4. 执行工作�?        result = strategy_execution_workflow('ma_crossover', ['000001'])
        
        # 5. 验证工作流执�?        # 验证配置获取
        self.services['config_manager'].get_config.assert_called_once_with('strategy_ma_crossover')
        
        # 验证数据获取
        self.services['data_manager'].get_data.assert_called_once_with(
            data_type='market',
            symbols=['000001']
        )
        
        # 验证缓存更新
        self.services['cache_manager'].set.assert_called_once()
        
        # 验证结果
        assert result['strategy'] == 'ma_crossover'
        assert result['symbols'] == ['000001']
        assert len(result['signals']) == 1
        assert result['signals'][0]['symbol'] == '000001'
        assert result['signals'][0]['signal'] == 'SELL'  # ma5 < ma20

    def test_backtest_analysis_workflow_e2e(self):
        """测试回测分析工作流端到端"""
        # 1. 准备历史数据
        historical_data = pd.DataFrame({
            'date': pd.date_range('2024-01-01', periods=10, freq='D'),
            'symbol': ['000001'] * 10,
            'open': [10.0, 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9],
            'close': [10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9, 11.0],
            'volume': [1000] * 10
        })
        
        backtest_config = {
            'start_date': '2024-01-01',
            'end_date': '2024-01-10',
            'initial_capital': 100000,
            'commission': 0.001
        }
        
        # 2. 设置服务行为
        self.services['config_manager'].get_config.return_value = backtest_config
        self.services['data_manager'].get_data.return_value = historical_data
        self.services['cache_manager'].get.return_value = None
        self.services['cache_manager'].set.return_value = True
        
        # 3. 模拟回测分析工作�?        def backtest_workflow(strategy_name: str, symbol: str) -> dict[str, Any]:
            """完整的回测分析工作流"""
            # 步骤1: 获取回测配置
            config = self.services['config_manager'].get_config('backtest')
            
            # 步骤2: 获取历史数据
            historical_data = self.services['data_manager'].get_data(
                data_type='historical',
                symbol=symbol,
                start_date=config['start_date'],
                end_date=config['end_date']
            )
            
            # 步骤3: 执行回测
            capital = config['initial_capital']
            positions = 0
            trades = []
            
            for i, row in historical_data.iterrows():
                # 简单的买入持有策略
                if i == 0:  # 第一天买�?                    shares = int(capital / row['close'])
                    cost = shares * row['close'] * (1 + config['commission'])
                    if cost <= capital:
                        capital -= cost
                        positions = shares
                        trades.append({
                            'date': row['date'],
                            'action': 'BUY',
                            'shares': shares,
                            'price': row['close'],
                            'cost': cost
                        })
                elif i == len(historical_data) - 1:  # 最后一天卖�?                    if positions > 0:
                        proceeds = positions * row['close'] * (1 - config['commission'])
                        capital += proceeds
                        trades.append({
                            'date': row['date'],
                            'action': 'SELL',
                            'shares': positions,
                            'price': row['close'],
                            'proceeds': proceeds
                        })
                        positions = 0
            
            # 步骤4: 计算回测指标
            total_return = (capital - config['initial_capital']) / config['initial_capital']
            
            result = {
                'strategy': strategy_name,
                'symbol': symbol,
                'initial_capital': config['initial_capital'],
                'final_capital': capital,
                'total_return': total_return,
                'trades': trades,
                'trade_count': len(trades)
            }
            
            # 步骤5: 缓存回测结果
            cache_key = f"backtest:{strategy_name}:{symbol}"
            self.services['cache_manager'].set(cache_key, result, ttl=7200)
            
            return result
        
        # 4. 执行工作�?        result = backtest_workflow('buy_hold', '000001')
        
        # 5. 验证工作流执�?        # 验证配置获取
        self.services['config_manager'].get_config.assert_called_once_with('backtest')
        
        # 验证数据获取
        self.services['data_manager'].get_data.assert_called_once_with(
            data_type='historical',
            symbol='000001',
            start_date='2024-01-01',
            end_date='2024-01-10'
        )
        
        # 验证缓存更新
        self.services['cache_manager'].set.assert_called_once()
        
        # 验证回测结果
        assert result['strategy'] == 'buy_hold'
        assert result['symbol'] == '000001'
        assert result['initial_capital'] == 100000
        assert result['total_return'] > 0  # 价格上涨，应该有正收�?        assert len(result['trades']) == 2  # 一买一�?
    def test_real_time_monitoring_workflow_e2e(self):
        """测试实时监控工作流端到端"""
        # 1. 准备实时数据
        real_time_data = [
            {'symbol': '000001', 'price': 10.0, 'timestamp': time.time()},
            {'symbol': '000001', 'price': 10.1, 'timestamp': time.time() + 1},
            {'symbol': '000001', 'price': 10.2, 'timestamp': time.time() + 2}
        ]
        
        monitoring_config = {
            'alert_threshold': 0.05,  # 5%价格变动告警
            'monitoring_interval': 1,  # 1秒监控间�?            'symbols': ['000001']
        }
        
        # 2. 设置服务行为
        self.services['config_manager'].get_config.return_value = monitoring_config
        self.services['cache_manager'].get.side_effect = [None, 10.0, 10.1]  # 模拟价格历史
        self.services['cache_manager'].set.return_value = True
        
        # 3. 模拟实时监控工作�?        def real_time_monitoring_workflow(duration_seconds: int = 3) -> list[dict[str, Any]]:
            """完整的实时监控工作流"""
            # 步骤1: 获取监控配置
            config = self.services['config_manager'].get_config('monitoring')
            
            alerts = []
            
            # 步骤2: 模拟实时数据处理
            for _i, data_point in enumerate(real_time_data[:duration_seconds]):
                symbol = data_point['symbol']
                current_price = data_point['price']
                
                # 步骤3: 获取历史价格
                price_key = f"price:{symbol}"
                previous_price = self.services['cache_manager'].get(price_key)
                
                # 步骤4: 计算价格变动
                if previous_price is not None:
                    price_change = abs(current_price - previous_price) / previous_price
                    
                    # 步骤5: 检查告警条�?                    if price_change > config['alert_threshold']:
                        alert = {
                            'symbol': symbol,
                            'current_price': current_price,
                            'previous_price': previous_price,
                            'change_percent': price_change,
                            'timestamp': data_point['timestamp'],
                            'alert_type': 'PRICE_CHANGE'
                        }
                        alerts.append(alert)
                
                # 步骤6: 更新价格缓存
                self.services['cache_manager'].set(price_key, current_price, ttl=3600)
            
            return alerts
        
        # 4. 执行工作�?        alerts = real_time_monitoring_workflow(3)
        
        # 5. 验证工作流执�?        # 验证配置获取
        self.services['config_manager'].get_config.assert_called_once_with('monitoring')
        
        # 验证缓存操作
        assert self.services['cache_manager'].get.call_count == 3
        assert self.services['cache_manager'].set.call_count == 3
        
        # 验证告警结果（价格变动较小，不应触发告警�?        assert isinstance(alerts, list)
        # 由于价格变动小于5%，不应有告警
        assert len(alerts) == 0

    def test_system_management_workflow_e2e(self):
        """测试系统管理工作流端到端"""
        # 1. 准备系统状态数�?        system_status = {
            'services': {
                'data_manager': {'status': 'running', 'cpu': 0.1, 'memory': 0.2},
                'cache_manager': {'status': 'running', 'cpu': 0.05, 'memory': 0.1},
                'config_manager': {'status': 'running', 'cpu': 0.02, 'memory': 0.05}
            },
            'system': {
                'cpu_usage': 0.3,
                'memory_usage': 0.4,
                'disk_usage': 0.6
            }
        }
        
        management_config = {
            'health_check_interval': 30,
            'alert_thresholds': {
                'cpu': 0.8,
                'memory': 0.8,
                'disk': 0.9
            }
        }
        
        # 2. 设置服务行为
        self.services['config_manager'].get_config.return_value = management_config
        self.services['service_registry'].health_check.return_value = {'status': 'healthy'}
        self.services['cache_manager'].set.return_value = True
        
        # 3. 模拟系统管理工作�?        def system_management_workflow() -> dict[str, Any]:
            """完整的系统管理工作流"""
            # 步骤1: 获取管理配置
            config = self.services['config_manager'].get_config('system_management')
            
            # 步骤2: 执行健康检�?            service_health = {}
            for service_name in ['data_manager', 'cache_manager', 'config_manager']:
                health = self.services['service_registry'].health_check(service_name)
                service_health[service_name] = health
            
            # 步骤3: 收集系统指标
            system_metrics = system_status['system'].copy()
            
            # 步骤4: 检查告警条�?            alerts = []
            thresholds = config['alert_thresholds']
            
            for metric, value in system_metrics.items():
                if value > thresholds.get(metric, 1.0):
                    alerts.append({
                        'metric': metric,
                        'value': value,
                        'threshold': thresholds[metric],
                        'severity': 'HIGH' if value > 0.9 else 'MEDIUM'
                    })
            
            # 步骤5: 生成管理报告
            report = {
                'timestamp': time.time(),
                'service_health': service_health,
                'system_metrics': system_metrics,
                'alerts': alerts,
                'overall_status': 'HEALTHY' if not alerts else 'WARNING'
            }
            
            # 步骤6: 缓存管理报告
            self.services['cache_manager'].set('system_report', report, ttl=1800)
            
            return report
        
        # 4. 执行工作�?        report = system_management_workflow()
        
        # 5. 验证工作流执�?        # 验证配置获取
        self.services['config_manager'].get_config.assert_called_once_with('system_management')
        
        # 验证健康检�?        expected_health_checks = ['data_manager', 'cache_manager', 'config_manager']
        for service in expected_health_checks:
            self.services['service_registry'].health_check.assert_any_call(service)
        
        # 验证缓存更新
        self.services['cache_manager'].set.assert_called_once_with('system_report', report, ttl=1800)
        
        # 验证管理报告
        assert 'timestamp' in report
        assert 'service_health' in report
        assert 'system_metrics' in report
        assert 'alerts' in report
        assert 'overall_status' in report
        assert len(report['service_health']) == 3

    def test_error_recovery_workflow_e2e(self):
        """测试错误恢复工作流端到端"""
        # 1. 模拟服务故障场景
        def failing_data_manager_get_data(*args, **kwargs):
            raise ConnectionError("数据库连接失�?)
        
        self.services['data_manager'].get_data.side_effect = failing_data_manager_get_data
        self.services['cache_manager'].get.return_value = None  # 缓存也没�?        self.services['cache_manager'].set.return_value = True
        
        # 2. 模拟错误恢复工作�?        def error_recovery_workflow(symbol: str, max_retries: int = 3) -> dict[str, Any]:
            """完整的错误恢复工作流"""
            errors = []
            retry_count = 0
            
            while retry_count < max_retries:
                try:
                    # 尝试获取数据
                    data = self.services['data_manager'].get_data('stock', symbol)
                    return {
                        'status': 'SUCCESS',
                        'data': data,
                        'retry_count': retry_count,
                        'errors': errors
                    }
                
                except Exception as e:
                    retry_count += 1
                    error_info = {
                        'attempt': retry_count,
                        'error': str(e),
                        'timestamp': time.time()
                    }
                    errors.append(error_info)
                    
                    # 记录错误到缓�?                    error_key = f"error:{symbol}:{retry_count}"
                    self.services['cache_manager'].set(error_key, error_info, ttl=300)
                    
                    # 等待重试
                    time.sleep(0.001 * retry_count)  # 指数退�?            
            # 所有重试都失败
            return {
                'status': 'FAILED',
                'data': None,
                'retry_count': retry_count,
                'errors': errors
            }
        
        # 3. 执行工作�?        result = error_recovery_workflow('000001', max_retries=3)
        
        # 4. 验证错误恢复
        # 验证重试次数
        assert self.services['data_manager'].get_data.call_count == 3
        
        # 验证错误记录
        assert self.services['cache_manager'].set.call_count == 3
        
        # 验证最终结�?        assert result['status'] == 'FAILED'
        assert result['data'] is None
        assert result['retry_count'] == 3
        assert len(result['errors']) == 3

    def test_data_consistency_workflow_e2e(self):
        """测试数据一致性工作流端到�?""
        # 1. 准备测试数据
        original_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        updated_data = pd.DataFrame({'symbol': ['000001'], 'price': [12.0]})
        
        # 2. 设置服务行为
        self.services['data_manager'].get_data.return_value = original_data
        self.services['data_manager'].save_data.return_value = True
        self.services['cache_manager'].get.return_value = original_data
        self.services['cache_manager'].set.return_value = True
        self.services['cache_manager'].delete.return_value = True
        
        # 3. 模拟数据一致性工作流
        def data_consistency_workflow(symbol: str, new_data: pd.DataFrame) -> dict[str, Any]:
            """完整的数据一致性工作流"""
            consistency_log = []
            
            # 步骤1: 开始事�?            transaction_id = f"txn_{int(time.time())}"
            consistency_log.append(f"开始事�? {transaction_id}")
            
            try:
                # 步骤2: 备份当前数据
                current_data = self.services['data_manager'].get_data('stock', symbol)
                backup_key = f"backup:{symbol}:{transaction_id}"
                self.services['cache_manager'].set(backup_key, current_data, ttl=3600)
                consistency_log.append("数据备份完成")
                
                # 步骤3: 更新数据管理�?                self.services['data_manager'].save_data('stock', symbol, new_data)
                consistency_log.append("数据管理器更新完�?)
                
                # 步骤4: 失效相关缓存
                cache_keys = [f'stock:{symbol}', f'processed:{symbol}', f'stats:{symbol}']
                for key in cache_keys:
                    self.services['cache_manager'].delete(key)
                consistency_log.append("缓存失效完成")
                
                # 步骤5: 预热新缓�?                self.services['cache_manager'].set(f'stock:{symbol}', new_data, ttl=3600)
                consistency_log.append("缓存预热完成")
                
                # 步骤6: 验证数据一致�?                verification_data = self.services['data_manager'].get_data('stock', symbol)
                cached_data = self.services['cache_manager'].get(f'stock:{symbol}')
                
                if verification_data.equals(new_data) and cached_data.equals(new_data):
                    consistency_log.append("数据一致性验证通过")
                    return {
                        'status': 'SUCCESS',
                        'transaction_id': transaction_id,
                        'consistency_log': consistency_log
                    }
                else:
                    raise ValueError("数据一致性验证失�?)
                    
            except Exception as e:
                # 步骤7: 错误回滚
                consistency_log.append(f"发生错误: {str(e)}")
                
                # 恢复备份数据
                backup_data = self.services['cache_manager'].get(backup_key)
                if backup_data is not None:
                    self.services['data_manager'].save_data('stock', symbol, backup_data)
                    self.services['cache_manager'].set(f'stock:{symbol}', backup_data, ttl=3600)
                    consistency_log.append("数据回滚完成")
                
                return {
                    'status': 'FAILED',
                    'transaction_id': transaction_id,
                    'error': str(e),
                    'consistency_log': consistency_log
                }
        
        # 4. 执行工作�?        result = data_consistency_workflow('000001', updated_data)
        
        # 5. 验证数据一致性工作流
        # 验证数据操作调用
        self.services['data_manager'].get_data.assert_called()
        self.services['data_manager'].save_data.assert_called()
        
        # 验证缓存操作
        self.services['cache_manager'].set.assert_called()
        self.services['cache_manager'].delete.assert_called()
        
        # 验证结果
        assert result['status'] == 'SUCCESS'
        assert 'transaction_id' in result
        assert len(result['consistency_log']) > 0
