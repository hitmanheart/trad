#!/usr/bin/env python3
"""
获取国家数据局政策信息的示例脚本
"""

import os
import sys

# 添加项目根目录到Python路径
# 使用相对路径而不是硬编码的绝对路径
project_path = "/app" if os.path.exists("/app") else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_path)


def get_sample_nda_policies():
    """返回示例的国家数据局政策数据"""
    sample_policies = [
        {
            "date": "2025-08-25",
            "title": "关于进一步促进数字经济高质量发展的指导意见",
            "content": "为深入贯彻落实国家关于发展数字经济的战略部署，推动数字经济高质量发展，现提出以下指导意见。一、总体要求；二、重点任务；三、保障措施。",
            "source": "国家数据局",
            "url": "https://www.nda.gov.cn/policy/20250825001",
            "policy_id": "NDA-20250825001",
            "category": "政策解读",
        },
        {
            "date": "2025-08-20",
            "title": "国家数据局就《数据安全法》实施情况答记者问",
            "content": "近日，国家数据局相关负责人就《数据安全法》实施情况回答了记者提问。负责人表示，自《数据安全法》实施以来，我国数据安全治理体系建设取得显著成效。",
            "source": "国家数据局",
            "url": "https://www.nda.gov.cn/policy/20250820001",
            "policy_id": "NDA-20250820001",
            "category": "政策解读",
        },
        {
            "date": "2025-08-15",
            "title": "关于推进数据要素市场化配置改革的若干措施",
            "content": "为加快培育数据要素市场，推进数据要素市场化配置改革，充分发挥数据要素对经济社会发展的推动作用，制定以下措施。一、总体思路；二、主要措施；三、组织实施。",
            "source": "国家数据局",
            "url": "https://www.nda.gov.cn/policy/20250815001",
            "policy_id": "NDA-20250815001",
            "category": "政策解读",
        },
    ]
    return sample_policies


def main():
    """主函数"""
    print("=== 国家数据局政策信息示例 ===\n")

    # 获取示例政策数据
    policies = get_sample_nda_policies()

    print(f"共获取到 {len(policies)} 条政策信息：\n")

    for i, policy in enumerate(policies, 1):
        print(f"政策 {i}:")
        print(f"  标题: {policy['title']}")
        print(f"  发布日期: {policy['date']}")
        print(f"  来源: {policy['source']}")
        print(f"  政策ID: {policy['policy_id']}")
        print(f"  分类: {policy['category']}")
        print(f"  URL: {policy['url']}")
        print(f"  内容摘要: {policy['content'][:100]}...")
        print()


if __name__ == "__main__":
    main()
