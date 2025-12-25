"""新闻分析器模块

提供新闻内容分析和影响评估功能
"""


# 延迟导入以避免循环依赖
def get_news_policy_analyzer():
    """延迟导入NewsPolicyAnalyzer以避免循环依赖"""
    from .news_policy_analyzer import NewsPolicyAnalyzer

    return NewsPolicyAnalyzer


__all__ = ["get_news_policy_analyzer"]
