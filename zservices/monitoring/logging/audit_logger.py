#!/usr/bin/env python3
"""
审计日志记录�?
提供统一的审计日志接�?
"""

import json
import logging
import os
from datetime import datetime
from typing import Any


class AuditLogger:
    """审计日志记录�?""

    def __init__(self):
        self.logger = logging.getLogger("audit")
        if not self.logger.handlers:
            # 创建控制台处理器
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logging.INFO)

            # 创建格式化器
            formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
            console_handler.setFormatter(formatter)

            # 添加处理�?
            self.logger.addHandler(console_handler)
            self.logger.setLevel(logging.INFO)

    def log(
        self,
        stage: str,
        event: str,
        data: dict[str, Any] | None = None,
        trace_id: str | None = None,
        level: str = "INFO",
    ) -> str:
        """记录审计日志

        Args:
            stage: 阶段名称
            event: 事件名称
            data: 附加数据
            trace_id: 跟踪ID
            level: 日志级别

        Returns:
            trace_id: 跟踪ID
        """
        if trace_id is None:
            trace_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{id(self)}"

        log_data = {"trace_id": trace_id, "stage": stage, "event": event, "data": data or {}}

        # 记录日志
        log_method = getattr(self.logger, level.lower(), self.logger.info)
        log_method(f"Audit: {log_data}")

        return trace_id

    def query_moe_decisions(
        self,
        trace_id: str = None,
        start_time: datetime = None,
        end_time: datetime = None,
        decision_type: str = None
    ) -> list[dict]:
        """查询MoE决策历史
        
        Args:
            trace_id: 追踪ID
            start_time: 开始时�?
            end_time: 结束时间  
            decision_type: 决策类型
            
        Returns:
            决策记录列表
        """
        decisions = []
        
        # 获取日志文件路径
        log_files = self._get_log_files()
        
        for log_file in log_files:
            try:
                with open(log_file, encoding='utf-8') as f:
                    for line in f:
                        try:
                            # 解析日志�?
                            if 'Audit:' in line and 'moe_decision' in line:
                                # 提取JSON部分
                                json_start = line.find('{')
                                if json_start != -1:
                                    json_str = line[json_start:]
                                    log_entry = json.loads(json_str)
                                    
                                    # 应用过滤条件
                                    if self._matches_filters(
                                        log_entry, trace_id, start_time, 
                                        end_time, decision_type
                                    ):
                                        decisions.append(log_entry)
                                        
                        except (json.JSONDecodeError, KeyError):
                            # 跳过无法解析的行
                            continue
                            
            except (FileNotFoundError, PermissionError):
                # 跳过无法访问的文�?
                continue
        
        # 按时间戳排序
        decisions.sort(key=lambda x: x.get('data', {}).get('timestamp', ''))
        
        return decisions

    def _get_log_files(self) -> list[str]:
        """获取日志文件列表"""
        log_files = []
        
        # 检查常见的日志目录
        log_dirs = [
            'logs',
            'log',
            os.path.join(os.getcwd(), 'logs'),
            os.path.join(os.getcwd(), 'log'),
            '/tmp/logs',
            '/var/log'
        ]
        
        for log_dir in log_dirs:
            if os.path.exists(log_dir) and os.path.isdir(log_dir):
                try:
                    for file in os.listdir(log_dir):
                        file_path = os.path.join(log_dir, file)
                        # 确保是文件而不是目�?
                        if (os.path.isfile(file_path) and 
                            (file.endswith('.log') or 'audit' in file.lower())):
                            log_files.append(file_path)
                except (PermissionError, OSError):
                    # 忽略无法访问的目�?
                    continue
        
        # 如果没有找到日志文件，返回空列表
        return log_files

    def _matches_filters(
        self,
        log_entry: dict,
        trace_id: str = None,
        start_time: datetime = None,
        end_time: datetime = None,
        decision_type: str = None
    ) -> bool:
        """检查日志条目是否匹配过滤条�?""
        
        # 检查trace_id
        if trace_id and log_entry.get('trace_id') != trace_id:
            return False
        
        # 检查决策类�?
        if decision_type:
            entry_decision_type = log_entry.get('data', {}).get('decision_type')
            if entry_decision_type != decision_type:
                return False
        
        # 检查时间范�?
        if start_time or end_time:
            timestamp_str = log_entry.get('data', {}).get('timestamp')
            if timestamp_str:
                try:
                    timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                    
                    if start_time and timestamp < start_time:
                        return False
                    
                    if end_time and timestamp > end_time:
                        return False
                        
                except ValueError:
                    # 无法解析时间戳，跳过时间过滤
                    pass
        
        return True


# 创建全局审计日志记录器实�?
audit_logger = AuditLogger()


__all__ = ["AuditLogger", "audit_logger"]
