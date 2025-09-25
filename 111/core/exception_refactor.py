"""异常处理模式重构工具

用于识别和替换项目中重复的try-except模式，提供：
1. 常见异常处理模式的识别
2. 自动重构建议
3. 代码模式替换工具
"""

from __future__ import annotations

import ast
import re

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from core.exception_handlers import (
    ExceptionHandlingStrategy,
)


@dataclass
class ExceptionPattern:
    """异常处理模式数据类"""
    
    pattern_type: str  # 模式类型：init, data_access, config_load等
    file_path: str
    line_start: int
    line_end: int
    code_snippet: str
    exception_types: Set[str]  # 捕获的异常类型
    operation: str  # 操作描述
    suggested_handler: str  # 建议的处理器类型
    suggested_strategy: ExceptionHandlingStrategy
    complexity_score: int = 1  # 复杂度评分
    
    @property
    def line_number(self) -> int:
        """向后兼容属性"""
        return self.line_start
    

class ExceptionPatternAnalyzer:
    """异常处理模式分析器"""
    
    def __init__(self):
        self.patterns: List[ExceptionPattern] = []
        
        # 常见异常处理模式的正则表达式
        self.pattern_regexes = {
            "init_pattern": re.compile(
                r"try:\s*\n.*?(?:Cache|Manager|Client|Connection).*?\n.*?except.*?Exception.*?:\s*\n.*?(?:log|print).*?\n.*?(?:None|False|continue)",
                re.DOTALL | re.MULTILINE
            ),
            "data_loading_pattern": re.compile(
                r"try:\s*\n.*?(?:get|load|fetch|read).*?\n.*?except.*?(?:FileNotFoundError|KeyError|ValueError).*?:\s*\n.*?(?:log|print).*?\n.*?(?:return|continue)",
                re.DOTALL | re.MULTILINE
            ),
            "config_load_pattern": re.compile(
                r"try:\s*\n.*?(?:config|setting|parameter).*?\n.*?except.*?(?:KeyError|AttributeError|ConfigError).*?:\s*\n.*?(?:default|fallback)",
                re.DOTALL | re.MULTILINE
            ),
            "nested_exception_pattern": re.compile(
                r"try:\s*\n.*?try:\s*\n.*?except.*?:\s*\n.*?except.*?:\s*\n",
                re.DOTALL | re.MULTILINE
            ),
        }
        
    def analyze_file(self, file_path) -> List[ExceptionPattern]:
        """分析单个文件中的异常处理模式"""
        # 确保file_path是Path对象
        if isinstance(file_path, str):
            file_path = Path(file_path)
            
        if not file_path.exists() or file_path.suffix != '.py':
            return []
            
        try:
            content = file_path.read_text(encoding='utf-8')
            return self._analyze_content(content, str(file_path))
        except Exception as e:
            print(f"分析文件 {file_path} 时出错: {e}")
            return []
            
    def analyze_directory(self, directory_path: str) -> List[ExceptionPattern]:
        """分析目录中所有Python文件的异常处理模式"""
        directory = Path(directory_path)
        if not directory.exists() or not directory.is_dir():
            return []
            
        patterns = []
        for py_file in directory.rglob('*.py'):
            # 跳过项目tests目录下的文件和__pycache__
            py_file_str = str(py_file)
            if '__pycache__' in py_file_str or '/tests/' in py_file_str:
                continue
                
            file_patterns = self.analyze_file(py_file)
            patterns.extend(file_patterns)
            
        return patterns
            
    def _analyze_content(self, content: str, file_path: str) -> List[ExceptionPattern]:
        """分析文件内容中的异常处理模式"""
        patterns = []
        lines = content.split('\n')
        
        # 使用AST分析try-except块
        try:
            tree = ast.parse(content)
            patterns.extend(self._analyze_ast(tree, lines, file_path))
        except SyntaxError:
            # 如果AST解析失败，使用正则表达式分析
            patterns.extend(self._analyze_with_regex(content, file_path))
            
        return patterns
        
    def _analyze_ast(self, tree: ast.AST, lines: List[str], file_path: str) -> List[ExceptionPattern]:
        """使用AST分析异常处理模式"""
        patterns = []
        
        class TryExceptVisitor(ast.NodeVisitor):
            def __init__(self, analyzer):
                self.analyzer = analyzer
                
            def visit_Try(self, node: ast.Try) -> None:
                pattern = self.analyzer._analyze_try_node(node, lines, file_path)
                if pattern:
                    patterns.append(pattern)
                self.generic_visit(node)
                
        visitor = TryExceptVisitor(self)
        visitor.visit(tree)
        return patterns
        
    def _analyze_try_node(self, node: ast.Try, lines: List[str], file_path: str) -> Optional[ExceptionPattern]:
        """分析单个try节点"""
        if not node.handlers:
            return None
            
        line_start = node.lineno
        line_end = max(handler.end_lineno or handler.lineno for handler in node.handlers)
        
        # 提取代码片段
        code_snippet = '\n'.join(lines[line_start-1:line_end])
        
        # 分析异常类型
        exception_types = set()
        for handler in node.handlers:
            if handler.type:
                if isinstance(handler.type, ast.Name):
                    exception_types.add(handler.type.id)
                elif isinstance(handler.type, ast.Tuple):
                    for exc in handler.type.elts:
                        if isinstance(exc, ast.Name):
                            exception_types.add(exc.id)
                        elif isinstance(exc, ast.Attribute):
                            # 处理元组中的属性访问异常类型
                            parts = []
                            node_attr = exc
                            while isinstance(node_attr, ast.Attribute):
                                parts.append(node_attr.attr)
                                node_attr = node_attr.value
                            if isinstance(node_attr, ast.Name):
                                parts.append(node_attr.id)
                            exception_types.add('.'.join(reversed(parts)))
                elif isinstance(handler.type, ast.Attribute):
                    # 处理 requests.RequestException 这样的属性访问
                    parts = []
                    node_attr = handler.type
                    while isinstance(node_attr, ast.Attribute):
                        parts.append(node_attr.attr)
                        node_attr = node_attr.value
                    if isinstance(node_attr, ast.Name):
                        parts.append(node_attr.id)
                    exception_types.add('.'.join(reversed(parts)))
            else:
                # 裸except子句
                exception_types.add("Exception")
                            
        # 分析操作类型和建议的处理器
        operation, handler_type, strategy = self._infer_operation_and_handler(
            code_snippet, exception_types, file_path
        )
        
        pattern_type = self._classify_pattern(code_snippet, exception_types)
        complexity_score = self._calculate_complexity_score(code_snippet, list(exception_types))
        
        return ExceptionPattern(
            pattern_type=pattern_type,
            file_path=file_path,
            line_start=line_start,
            line_end=line_end,
            code_snippet=code_snippet,
            exception_types=exception_types,
            operation=operation,
            suggested_handler=handler_type,
            suggested_strategy=strategy,
            complexity_score=complexity_score,
        )
        
    def _analyze_with_regex(self, content: str, file_path: str) -> List[ExceptionPattern]:
        """使用正则表达式分析异常处理模式"""
        patterns = []
        
        for pattern_name, regex in self.pattern_regexes.items():
            for match in regex.finditer(content):
                # 计算行号
                line_start = content[:match.start()].count('\n') + 1
                line_end = content[:match.end()].count('\n') + 1
                
                code_snippet = match.group(0)
                exception_types = self._extract_exception_types(code_snippet)
                
                operation, handler_type, strategy = self._infer_operation_and_handler(
                    code_snippet, exception_types, file_path
                )
                
                complexity_score = self._calculate_complexity_score(code_snippet, list(exception_types))
                
                patterns.append(ExceptionPattern(
                    pattern_type=pattern_name,
                    file_path=file_path,
                    line_start=line_start,
                    line_end=line_end,
                    code_snippet=code_snippet,
                    exception_types=exception_types,
                    operation=operation,
                    suggested_handler=handler_type,
                    suggested_strategy=strategy,
                    complexity_score=complexity_score,
                ))
                
        return patterns
        
    def _extract_exception_types(self, code_snippet: str) -> Set[str]:
        """从代码片段中提取异常类型"""
        exception_types = set()
        
        # 查找except子句中的异常类型
        except_pattern = re.compile(r'except\s+([\w\s,]+):')
        for match in except_pattern.finditer(code_snippet):
            exc_str = match.group(1).strip()
            # 处理多个异常类型
            for exc_type in exc_str.split(','):
                exc_type = exc_type.strip().split()[0]  # 取第一个词作为异常类型
                if exc_type:  # 移除对Exception的过滤，所有异常类型都应该被计入
                    exception_types.add(exc_type)
                    
        return exception_types
        
    def _classify_pattern(self, code_snippet: str, exception_types: Set[str]) -> str:
        """分类异常处理模式"""
        code_lower = code_snippet.lower()
        
        # 优先检查特定的异常类型和操作模式
        if 'connectionerror' in code_lower or 'connection' in code_lower:
            return 'init_pattern'
        elif 'jsondecode' in code_lower or 'json.load' in code_lower:
            return 'data_loading_pattern'
        elif ('requestexception' in code_lower or 'requests.get' in code_lower or
              'requests.requestexception' in str(exception_types).lower()):
            return 'api_call_pattern'
        elif any(keyword in code_lower for keyword in ['cache', 'redis', 'mongo']):
            return 'cache_pattern'
        elif any(keyword in code_lower for keyword in ['config', 'setting', 'parameter']):
            return 'config_pattern'
        elif any(keyword in code_lower for keyword in ['load', 'fetch', 'get', 'read']):
            return 'data_access_pattern'
        elif any(keyword in code_lower for keyword in ['init', 'initialize', 'setup']):
            return 'init_pattern'
        elif any(keyword in code_lower for keyword in ['strategy', 'signal', 'trade']):
            return 'strategy_pattern'
        elif any(keyword in code_lower for keyword in ['api', 'request', 'http']):
            return 'api_pattern'
        else:
            return 'generic_pattern'
            
    def _infer_operation_and_handler(
        self,
        code_snippet: str,
        exception_types: Set[str],
        file_path: str
    ) -> Tuple[str, str, ExceptionHandlingStrategy]:
        """推断操作类型和建议的处理器"""
        code_lower = code_snippet.lower()
        
        # 根据文件路径推断模块
        if 'cache' in file_path.lower():
            return 'cache_operation', 'cache', ExceptionHandlingStrategy.FALLBACK
        elif any(keyword in file_path.lower() for keyword in ['data', 'loader']):
            return 'data_operation', 'data', ExceptionHandlingStrategy.FAIL_FAST
        elif 'strategy' in file_path.lower():
            return 'strategy_operation', 'strategy', ExceptionHandlingStrategy.FAIL_FAST
        elif 'api' in file_path.lower():
            return 'api_operation', 'api', ExceptionHandlingStrategy.RETRY
            
        # 根据代码内容推断
        if any(keyword in code_lower for keyword in ['cache', 'redis', 'mongo']):
            return 'cache_operation', 'cache', ExceptionHandlingStrategy.FALLBACK
        elif any(keyword in code_lower for keyword in ['load', 'fetch', 'get', 'read']):
            return 'data_operation', 'data', ExceptionHandlingStrategy.FAIL_FAST
        elif any(keyword in code_lower for keyword in ['strategy', 'signal', 'trade']):
            return 'strategy_operation', 'strategy', ExceptionHandlingStrategy.FAIL_FAST
        elif any(keyword in code_lower for keyword in ['api', 'request', 'http']):
            return 'api_operation', 'api', ExceptionHandlingStrategy.RETRY
        else:
            return 'generic_operation', 'default', ExceptionHandlingStrategy.FAIL_FAST
            
    def _calculate_complexity_score(self, code_snippet: str, exception_types: List[str]) -> int:
        """计算异常处理复杂度评分"""
        score = 1  # 基础分数
        
        # 异常类型数量影响复杂度
        score += len(exception_types)
        
        # 代码行数影响复杂度
        lines = code_snippet.strip().split('\n')
        if len(lines) > 5:
            score += 1
        if len(lines) > 10:
            score += 1
            
        # 嵌套结构影响复杂度
        if 'try:' in code_snippet and code_snippet.count('try:') > 1:
            score += 2
            
        # 复杂的异常处理逻辑
        if any(keyword in code_snippet.lower() for keyword in ['logger', 'log', 'raise', 'finally']):
            score += 1
            
        return min(score, 10)  # 最大评分为10


class ExceptionRefactorSuggester:
    """异常处理重构建议器"""
    
    def __init__(self):
        self.analyzer = ExceptionPatternAnalyzer()
        
    def analyze_project(self, project_root: Path) -> Dict[str, List[ExceptionPattern]]:
        """分析整个项目的异常处理模式"""
        patterns_by_type = {}
        
        # 如果是单个文件，直接分析该文件
        if project_root.is_file() and project_root.suffix == '.py':
            patterns = self.analyzer.analyze_file(project_root)
            for pattern in patterns:
                pattern_type = pattern.pattern_type
                if pattern_type not in patterns_by_type:
                    patterns_by_type[pattern_type] = []
                patterns_by_type[pattern_type].append(pattern)
        else:
            # 遍历Python文件
            for py_file in project_root.rglob('*.py'):
                # 跳过项目tests目录下的文件和缓存文件
                py_file_str = str(py_file)
                if '__pycache__' in py_file_str or '/tests/' in py_file_str:
                    continue
                    
                patterns = self.analyzer.analyze_file(py_file)
                for pattern in patterns:
                    pattern_type = pattern.pattern_type
                    if pattern_type not in patterns_by_type:
                        patterns_by_type[pattern_type] = []
                    patterns_by_type[pattern_type].append(pattern)
                
        return patterns_by_type
        
    def generate_refactor_suggestions(
        self,
        patterns_by_type: Dict[str, List[ExceptionPattern]]
    ) -> List[str]:
        """生成重构建议"""
        suggestions = []
        
        for pattern_type, patterns in patterns_by_type.items():
            if len(patterns) < 2:  # 只有一个实例，不需要重构
                continue
                
            suggestions.append(f"\n## {pattern_type} 重构建议 ({len(patterns)}个实例)")
            
            # 按文件分组
            files = {}
            for pattern in patterns:
                file_path = pattern.file_path
                if file_path not in files:
                    files[file_path] = []
                files[file_path].append(pattern)
                
            for file_path, file_patterns in files.items():
                suggestions.append(f"\n### 文件: {file_path}")
                
                for pattern in file_patterns:
                    suggestions.append(f"\n**行 {pattern.line_start}-{pattern.line_end}:**")
                    suggestions.append(f"操作: {pattern.operation}")
                    suggestions.append(f"建议处理器: {pattern.suggested_handler}")
                    suggestions.append(f"建议策略: {pattern.suggested_strategy.value}")
                    
                    # 生成重构代码示例
                    refactor_code = self._generate_refactor_code(pattern)
                    if refactor_code:
                        suggestions.append("\n**重构建议:**")
                        suggestions.append(f"```python\n{refactor_code}\n```")
                        
        return suggestions
    
    def suggest_refactoring(self, patterns: List[ExceptionPattern]) -> List[Dict]:
        """为给定的异常处理模式生成重构建议"""
        suggestions = []
        
        for pattern in patterns:
            refactor_code = self._generate_refactor_code(pattern)
            explanation = self._generate_explanation(pattern)
            
            suggestion = {
                "pattern": pattern,
                "refactored_code": refactor_code,
                "explanation": explanation
            }
            suggestions.append(suggestion)
            
        return suggestions
    
    def _generate_explanation(self, pattern: ExceptionPattern) -> str:
        """生成重构说明"""
        if pattern.suggested_strategy == ExceptionHandlingStrategy.RETRY:
            return "使用重试机制提高操作成功率"
        elif pattern.suggested_strategy == ExceptionHandlingStrategy.FALLBACK:
            return "使用降级处理确保系统稳定性"
        elif pattern.suggested_strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE:
            return "记录异常信息但继续执行"
        elif pattern.suggested_strategy == ExceptionHandlingStrategy.SILENT:
            return "静默处理异常，仅记录日志"
        else:
            return "使用统一的异常处理策略"
        
    def _generate_refactor_code(self, pattern: ExceptionPattern) -> str:
        """生成重构代码示例"""
        handler_type = pattern.suggested_handler
        operation = pattern.operation
        strategy = pattern.suggested_strategy
        
        if handler_type == 'cache':
            return f"""@cache_exception_handler("{operation}", fallback_value=None)
def your_function():
    # 原有的业务逻辑，移除try-except块
    pass"""
        elif handler_type == 'data':
            fallback = "pd.DataFrame()" if "dataframe" in pattern.code_snippet.lower() else "None"
            return f"""@data_exception_handler("{operation}", 
                        strategy=ExceptionHandlingStrategy.{strategy.name},
                        fallback_value={fallback})
def your_function():
    # 原有的业务逻辑，移除try-except块
    pass"""
        elif handler_type == 'strategy':
            return f"""@strategy_exception_handler("{operation}",
                           strategy=ExceptionHandlingStrategy.{strategy.name})
def your_function():
    # 原有的业务逻辑，移除try-except块
    pass"""
        elif handler_type == 'api':
            return f"""@api_exception_handler("{operation}", max_retries=3, retry_delay=2.0)
def your_function():
    # 原有的业务逻辑，移除try-except块
    pass"""
        else:
            return f"""# 使用上下文管理器
with exception_context("{operation}", "your_module", "{handler_type}") as ctx:
    ctx.add_context("key", "value")
    # 原有的业务逻辑，移除try-except块
    pass"""


def analyze_and_suggest_refactoring(project_root: str = ".") -> str:
    """分析项目并生成重构建议"""
    suggester = ExceptionRefactorSuggester()
    patterns_by_type = suggester.analyze_project(Path(project_root))
    suggestions = suggester.generate_refactor_suggestions(patterns_by_type)
    
    # 生成统计信息
    total_patterns = sum(len(patterns) for patterns in patterns_by_type.values())
    
    report = ["# 异常处理重构分析报告\n"]
    
    if total_patterns == 0:
        report.append("未发现异常处理模式")
        return "\n".join(report)
    
    report.append(f"总共发现 {total_patterns} 个异常处理模式实例")
    report.append(f"涉及 {len(patterns_by_type)} 种不同的模式类型\n")
    
    # 按模式类型统计
    report.append("## 模式类型统计")
    for pattern_type, patterns in sorted(patterns_by_type.items(), key=lambda x: len(x[1]), reverse=True):
        report.append(f"- {pattern_type}: {len(patterns)} 个实例")
        
    report.extend(suggestions)
    
    return "\n".join(report)
