import sys
import os
import logging

# 将项目根目录添加到 Python 模块搜索路径，以便导入核心模块
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.evaluation.optimization_loop import OptimizationLoop
from core.evaluation.feedback_analyzer import FeedbackAnalyzer
from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster

# 配置日志记录
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [%(levelname)s] - %(name)s - %(message)s",
    stream=sys.stdout,
)

def main():
    """
    主函数，用于初始化并运行自优化循环。
    """
    log = logging.getLogger(__name__)
    log.info("开始执行自优化流程...")

    # 定义相关路径
    # 在实际部署中，这些路径应该通过配置文件或环境变量来管理
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    log_dir = os.path.join(project_root, "logs", "audit")
    rules_path = os.path.join(project_root, "config", "adjustment_rules.json")

    # 检查路径是否存在
    if not os.path.exists(log_dir):
        log.error(f"审计日志目录不存在: {log_dir}")
        return
    if not os.path.exists(rules_path):
        log.error(f"参数调整规则文件不存在: {rules_path}")
        return

    try:
        # 1. 初始化反馈分析器
        feedback_analyzer = FeedbackAnalyzer(log_dir=log_dir)

        # 2. 初始化动态参数调整器
        parameter_adjuster = DynamicParameterAdjuster(rules_path)

        # 3. 初始化优化循环
        optimization_loop = OptimizationLoop(
            feedback_analyzer=feedback_analyzer,
            parameter_adjuster=parameter_adjuster
        )

        # 4. 运行优化周期
        optimization_loop.run_cycle()

        log.info("自优化流程执行完毕。")

    except Exception as e:
        log.error(f"自优化流程执行失败: {e}", exc_info=True)

if __name__ == "__main__":
    main()