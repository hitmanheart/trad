#!/usr/bin/env python3
"""批量重构 Handler 文件，移除 DataDownloadAdapter 依赖"""

import re
from pathlib import Path

# 需要重构的Handler 文件列表
HANDLER_FILES = [
    "zservices/data/handlers/fund_data_handler.py",
    "zservices/data/handlers/index_data_handler.py",
    "zservices/data/handlers/dragon_tiger_handler.py",
    "zservices/data/handlers/institutional_flow_handler.py",
    "zservices/data/handlers/migrated_stock_data_handler.py",
    "zservices/data/handlers/migrated_fund_data_handler.py",
    "zservices/handlers/index_data_handler.py",
]

def refactor_handler(file_path: Path) -> bool:
    """重构单个 Handler 文件

    Args:
        file_path: Handler 文件路径

    Returns:
        bool: 是否成功重构
    """
    print(f"正在重构: {file_path}")

    # 读取文件
    content = file_path.read_text(encoding='utf-8')

    # 1. 替换导入语句
    content = re.sub(
        r'from zservices\.data\.data_download_adapter import DataDownloadAdapter',
        'from zservices.data.data_download_service_impl import UnifiedDataDownloadService',
        content
    )

    # 2. 替换构造函数（针对无参构造函数）
    # 查找 def __init__(self):
    old_init_pattern = r'def __init__\(self\):\s*\n\s*self\.logger = logging\.getLogger\(__name__\)\s*\n\s*# .*\n\s*self\.adapter = DataDownloadAdapter\(\)'
    new_init = '''def __init__(
        self,
        download_service: UnifiedDataDownloadService | None = None,
        gap_analysis_service: GapAnalysisService | None = None,
    ):
        self.logger = logging.getLogger(__name__)
        # Core component initialization - use dependency injection with fallback
        self.download_service = download_service or UnifiedDataDownloadService()
        self.gap_analysis_service = gap_analysis_service or GapAnalysisService()'''

    # 简化版本（因为每个文件的构造函数可能略有不同）
    # 只替换 self.adapter = DataDownloadAdapter()
    content = re.sub(
        r'self\.adapter = DataDownloadAdapter\(\)',
        'self.download_service = download_service or UnifiedDataDownloadService()',
        content
    )

    # 3. 在构造函数中添加参数（如果还没有）
    # 查找 def __init__(self): 并替换为 def __init__(self, download_service: UnifiedDataDownloadService | None = None):
    content = re.sub(
        r'def __init__\(self\):',
        'def __init__(self, download_service: UnifiedDataDownloadService | None = None, gap_analysis_service: GapAnalysisService | None = None):',
        content
    )

    # 4. 确保有 gap_analysis_service 初始化
    if 'self.gap_analysis_service = GapAnalysisService()' in content:
        content = re.sub(
            r'self\.gap_analysis_service = GapAnalysisService\(\)',
            'self.gap_analysis_service = gap_analysis_service or GapAnalysisService()',
            content
        )

    # 5. 替换方法中的 self.adapter 引用
    # 这个需要更复杂的逻辑，暂时跳过，稍后手动处理

    # 写回文件
    file_path.write_text(content, encoding='utf-8')
    print(f"✅ 完成: {file_path}")
    return True

def main():
    """主函数"""
    base_dir = Path(__file__).parent.parent
    success_count = 0
    fail_count = 0

    for handler_file in HANDLER_FILES:
        file_path = base_dir / handler_file
        if not file_path.exists():
            print(f"❌ 文件不存在: {file_path}")
            fail_count += 1
            continue

        try:
            if refactor_handler(file_path):
                success_count += 1
            else:
                fail_count += 1
        except Exception as e:
            print(f"❌ 重构失败 {file_path}: {e}")
            fail_count += 1

    print(f"\n重构完成: ✅ {success_count} 个成功, ❌ {fail_count} 个失败")

if __name__ == "__main__":
    main()
