import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import jieba
import pandas as pd

from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


@dataclass
class Entity:
    """实体类"""

    name: str
    entity_type: str  # 'company', 'industry', 'policy', 'event', 'person', 'location'
    confidence: float = 1.0
    aliases: list[str] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.aliases is None:
            self.aliases = []


@dataclass
class Relation:
    """关系类"""

    source: str
    target: str
    relation_type: str  # 'belongs_to', 'affects', 'triggers', 'correlates_with'
    weight: float = 1.0
    timestamp: datetime = None
    evidence: list[str] = None

    def __post_init__(self):
        if self.evidence is None:
            self.evidence = []
        if self.timestamp is None:
            self.timestamp = datetime.now()


class EntityRelationExtractor:
    """实体关系提取器"""

    def __init__(self, config_path: str = None):
        """初始化实体关系提取器
        :param config_path: 配置文件路径
        """
        self.entities_dict = {}  # 存储已识别的实体
        self.relations_list = []  # 存储已识别的关系

        # 预定义的实体词典
        self.predefined_entities = {
            "company": [
                "中国平安",
                "招商银行",
                "工商银行",
                "建设银行",
                "农业银行",
                "中国银行",
                "茅台",
                "五粮液",
                "腾讯",
                "阿里巴巴",
                "比亚迪",
                "宁德时代",
            ],
            "industry": [
                "银行",
                "保险",
                "证券",
                "房地产",
                "汽车",
                "钢铁",
                "煤炭",
                "有色金属",
                "石油石化",
                "电力",
                "公用事业",
                "交通运输",
                "电子",
                "计算机",
                "通信",
                "医药生物",
                "食品饮料",
                "纺织服装",
                "轻工制造",
                "机械设备",
                "电气设备",
                "国防军工",
                "化工",
                "建筑材料",
                "建筑装饰",
                "商业贸易",
                "休闲服务",
                "综合",
                "农林牧渔",
                "采掘",
                "家用电器",
                "传媒",
                "新能源",
                "环保",
                "互联网",
                "人工智能",
                "大数据",
                "云计算",
                "物联网",
                "区块链",
                "5G",
                "半导体",
                "芯片",
                "新材料",
                "生物技术",
            ],
            "policy": [
                "货币政策",
                "财政政策",
                "产业政策",
                "监管政策",
                "税收政策",
                "贸易政策",
                "环保政策",
                "房地产政策",
                "汽车政策",
                "医药政策",
                "教育政策",
                "科技政策",
                "金融政策",
                "保险政策",
                "证券政策",
                "银行政策",
                "基金政策",
                "信托政策",
                "期货政策",
                "外汇政策",
                "债券政策",
                "股票政策",
                "IPO政策",
                "并购重组政策",
                "退市政策",
                "分红政策",
                "回购政策",
                "减持政策",
                "质押政策",
                "解禁政策",
                "停复牌政策",
                "涨跌停政策",
                "熔断政策",
                "做市商政策",
                "量化交易政策",
                "程序化交易政策",
                "高频交易政策",
                "算法交易政策",
                "套利政策",
                "对冲政策",
                "衍生品政策",
                "商品期货政策",
                "金融期货政策",
                "股指期货政策",
                "国债期货政策",
                "利率政策",
                "汇率政策",
                "通胀政策",
                "就业政策",
                "收入分配政策",
                "社会保障政策",
                "医疗保障政策",
                "养老保障政策",
                "失业保障政策",
                "工伤保障政策",
                "生育保障政策",
                "住房保障政策",
                "教育保障政策",
                "扶贫政策",
                "乡村振兴政策",
                "城镇化政策",
                "区域发展政策",
                "一带一路政策",
                "粤港澳大湾区政策",
                "长三角政策",
                "京津冀政策",
                "成渝政策",
                "黄河流域政策",
                "长江经济带政策",
                "西部大开发政策",
                "东北振兴政策",
                "中部崛起政策",
                "自贸区政策",
                "雄安政策",
                "海南自贸港政策",
                "深圳先行示范区政策",
                "浦东新区政策",
                "临港新片区政策",
                "横琴粤澳深度合作区政策",
                "前海深港现代服务业合作区政策",
                "河套深港科技创新合作区政策",
                "南沙粤港澳全面合作示范区政策",
                "创新驱动政策",
                "科技创新政策",
                "人才政策",
                "知识产权政策",
                "专利政策",
                "商标政策",
                "版权政策",
                "商业秘密政策",
                "反垄断政策",
                "反不正当竞争政策",
                "消费者权益保护政策",
                "产品质量政策",
                "食品安全政策",
                "药品安全政策",
                "医疗器械政策",
                "化妆品政策",
                "特殊食品政策",
                "保健食品政策",
                "婴幼儿配方乳粉政策",
                "特医食品政策",
                "网络安全政策",
                "数据安全政策",
                "个人信息保护政策",
                "网络实名制政策",
                "网络内容管理政策",
                "互联网信息服务政策",
                "电子商务政策",
                "网络交易政策",
                "在线支付政策",
                "网络借贷政策",
                "众筹政策",
                "网络保险政策",
                "网络证券政策",
                "网络基金政策",
                "网络银行政策",
                "数字货币政策",
                "虚拟货币政策",
                "区块链政策",
                "人工智能政策",
                "大数据政策",
                "云计算政策",
                "物联网政策",
                "5G政策",
                "6G政策",
                "工业互联网政策",
                "智能制造政策",
                "机器人政策",
                "自动驾驶政策",
                "无人机政策",
                "卫星互联网政策",
                "量子通信政策",
                "量子计算政策",
                "生物技术政策",
                "基因技术政策",
                "细胞治疗政策",
                "免疫治疗政策",
                "精准医疗政策",
                "数字医疗政策",
                "远程医疗政策",
                "互联网医疗政策",
                "医疗大数据政策",
                "医疗人工智能政策",
                "新材料政策",
                "纳米材料政策",
                "石墨烯政策",
                "碳纤维政策",
                "稀土政策",
                "锂电池政策",
                "氢能政策",
                "燃料电池政策",
                "太阳能政策",
                "风能政策",
                "水能政策",
                "核能政策",
                "地热能政策",
                "生物质能政策",
                "储能政策",
                "智能电网政策",
                "特高压政策",
                "电力市场化政策",
                "碳达峰政策",
                "碳中和政策",
                "碳交易政策",
                "碳税政策",
                "绿色金融政策",
                "ESG政策",
                "可持续发展政策",
                "循环经济政策",
                "清洁生产政策",
                "节能减排政策",
                "污染防治政策",
                "生态保护政策",
                "环境治理政策",
                "水污染防治政策",
                "大气污染防治政策",
                "土壤污染防治政策",
                "固废处理政策",
                "危废处理政策",
                "核废料处理政策",
                "垃圾分类政策",
                "塑料污染治理政策",
                "白色污染治理政策",
                "噪声污染防治政策",
                "光污染防治政策",
                "电磁污染防治政策",
                "生物安全政策",
                "转基因政策",
                "外来物种入侵防治政策",
                "生物多样性保护政策",
                "野生动植物保护政策",
                "自然保护区政策",
                "国家公园政策",
                "湿地保护政策",
                "森林保护政策",
                "草原保护政策",
                "荒漠化防治政策",
                "水土保持政策",
                "地质灾害防治政策",
                "气象灾害防治政策",
                "地震灾害防治政策",
                "洪涝灾害防治政策",
                "干旱灾害防治政策",
                "台风灾害防治政策",
                "火灾防治政策",
                "森林火灾防治政策",
                "草原火灾防治政策",
                "城市火灾防治政策",
                "工业火灾防治政策",
                "交通事故防治政策",
                "生产安全事故防治政策",
                "食品安全事故防治政策",
                "药品安全事故防治政策",
                "医疗事故防治政策",
                "校园安全政策",
                "网络安全事件防治政策",
                "数据泄露防治政策",
                "个人信息泄露防治政策",
                "金融风险防控政策",
                "系统性金融风险防控政策",
                "银行风险防控政策",
                "保险风险防控政策",
                "证券风险防控政策",
                "基金风险防控政策",
                "信托风险防控政策",
                "期货风险防控政策",
                "外汇风险防控政策",
                "债券风险防控政策",
                "股票风险防控政策",
                "衍生品风险防控政策",
                "网络借贷风险防控政策",
                "众筹风险防控政策",
                "第三方支付风险防控政策",
                "数字货币风险防控政策",
                "虚拟货币风险防控政策",
                "洗钱防控政策",
                "恐怖主义融资防控政策",
                "逃税防控政策",
                "偷税防控政策",
                "骗税防控政策",
                "抗税防控政策",
                "欠税防控政策",
                "走私防控政策",
                "贩毒防控政策",
                "人口贩卖防控政策",
                "器官贩卖防控政策",
                "野生动物贩卖防控政策",
                "文物贩卖防控政策",
                "知识产权侵权防控政策",
                "商业秘密侵权防控政策",
                "网络侵权防控政策",
                "网络诈骗防控政策",
                "电信诈骗防控政策",
                "金融诈骗防控政策",
                "保险诈骗防控政策",
                "证券诈骗防控政策",
                "信用卡诈骗防控政策",
                "网络赌博防控政策",
                "地下钱庄防控政策",
                "非法集资防控政策",
                "传销防控政策",
                "网络传销防控政策",
                "虚假广告防控政策",
                "网络虚假信息防控政策",
                "网络谣言防控政策",
                "网络暴力防控政策",
                "网络欺凌防控政策",
                "网络色情防控政策",
                "网络赌博防控政策",
                "网络毒品防控政策",
                "网络恐怖主义防控政策",
                "网络分裂主义防控政策",
                "网络极端主义防控政策",
                "网络邪教防控政策",
                "网络迷信防控政策",
                "网络封建迷信防控政策",
                "网络低俗内容防控政策",
                "网络不良信息防控政策",
                "网络有害信息防控政策",
                "网络违法信息防控政策",
                "网络犯罪信息防控政策",
                "网络黑产防控政策",
                "网络灰产防控政策",
                "网络水军防控政策",
                "网络刷单防控政策",
                "网络刷量防控政策",
                "网络刷评防控政策",
                "网络刷粉防控政策",
                "网络刷赞防控政策",
                "网络刷阅读防控政策",
                "网络刷播放防控政策",
                "网络刷下载防控政策",
                "网络刷注册防控政策",
                "网络刷投票防控政策",
                "网络刷排名防控政策",
                "网络刷流量防控政策",
                "网络刷数据防控政策",
                "网络刷信用防控政策",
                "网络刷好评防控政策",
                "网络刷差评防控政策",
                "网络恶意差评防控政策",
                "网络恶意投诉防控政策",
                "网络恶意举报防控政策",
                "网络恶意竞争防控政策",
                "网络不正当竞争防控政策",
                "网络垄断防控政策",
                "网络平台垄断防控政策",
                "数据垄断防控政策",
                "算法垄断防控政策",
                "技术垄断防控政策",
                "标准垄断防控政策",
                "专利垄断防控政策",
                "商标垄断防控政策",
                "版权垄断防控政策",
                "商业秘密垄断防控政策",
            ],
            "event": [
                "IPO",
                "并购",
                "重组",
                "分拆",
                "退市",
                "停牌",
                "复牌",
                "涨停",
                "跌停",
                "熔断",
                "分红",
                "送股",
                "配股",
                "增发",
                "回购",
                "减持",
                "质押",
                "解禁",
                "业绩预告",
                "业绩快报",
                "年报",
                "半年报",
                "季报",
                "月报",
                "周报",
                "日报",
                "财报",
                "审计报告",
                "评级报告",
                "研究报告",
                "分析师报告",
                "机构调研",
                "股东大会",
                "董事会",
                "监事会",
                "高管变动",
                "董事长变动",
                "总经理变动",
                "财务总监变动",
                "董秘变动",
                "独立董事变动",
                "监事变动",
                "审计师变动",
                "会计师事务所变动",
                "律师事务所变动",
                "保荐机构变动",
                "主承销商变动",
                "财务顾问变动",
                "资产评估机构变动",
                "信用评级机构变动",
                "托管银行变动",
                "登记结算机构变动",
                "交易所变动",
                "监管机构变动",
                "政府部门变动",
                "行业协会变动",
                "自律组织变动",
                "第三方机构变动",
                "合作伙伴变动",
                "供应商变动",
                "客户变动",
                "经销商变动",
                "代理商变动",
                "分销商变动",
                "零售商变动",
                "批发商变动",
                "贸易商变动",
                "投资者变动",
                "股东变动",
                "控股股东变动",
                "实际控制人变动",
                "一致行动人变动",
                "关联方变动",
                "子公司变动",
                "分公司变动",
                "参股公司变动",
                "联营公司变动",
                "合营公司变动",
                "关联公司变动",
                "投资公司变动",
                "被投资公司变动",
                "基金公司变动",
                "管理公司变动",
                "服务公司变动",
                "咨询公司变动",
                "顾问公司变动",
                "中介机构变动",
                "专业机构变动",
                "技术机构变动",
                "研发机构变动",
                "生产机构变动",
                "销售机构变动",
                "采购机构变动",
                "物流机构变动",
                "仓储机构变动",
                "运输机构变动",
                "配送机构变动",
                "安装机构变动",
                "维修机构变动",
                "保养机构变动",
                "升级机构变动",
                "改造机构变动",
                "拆除机构变动",
                "回收机构变动",
                "处理机构变动",
                "销毁机构变动",
                "检测机构变动",
                "检验机构变动",
                "认证机构变动",
                "标准机构变动",
                "计量机构变动",
                "校准机构变动",
                "测试机构变动",
                "试验机构变动",
                "实验机构变动",
                "研究机构变动",
                "开发机构变动",
                "设计机构变动",
                "规划机构变动",
                "咨询机构变动",
                "顾问机构变动",
                "培训机构变动",
                "教育机构变动",
                "学习机构变动",
                "考试机构变动",
                "评估机构变动",
                "评价机构变动",
                "审核机构变动",
                "审查机构变动",
                "审批机构变动",
                "许可机构变动",
                "备案机构变动",
                "登记机构变动",
                "注册机构变动",
                "申报机构变动",
                "申请机构变动",
                "受理机构变动",
                "处理机构变动",
                "办理机构变动",
                "执行机构变动",
                "实施机构变动",
                "落实机构变动",
                "推进机构变动",
                "推动机构变动",
                "促进机构变动",
                "支持机构变动",
                "帮助机构变动",
                "协助机构变动",
                "配合机构变动",
                "合作机构变动",
                "联合机构变动",
                "共同机构变动",
                "统一机构变动",
                "整合机构变动",
                "融合机构变动",
                "并购机构变动",
                "重组机构变动",
                "分拆机构变动",
                "分离机构变动",
                "独立机构变动",
                "自主机构变动",
                "自立机构变动",
                "自强机构变动",
                "自律机构变动",
                "自治机构变动",
                "自管机构变动",
                "自营机构变动",
                "自建机构变动",
                "自制机构变动",
                "自产机构变动",
                "自销机构变动",
                "自用机构变动",
                "自有机构变动",
                "自持机构变动",
                "自控机构变动",
                "自主机构变动",
                "自由机构变动",
                "自然机构变动",
                "自发机构变动",
                "自觉机构变动",
                "自愿机构变动",
                "自动机构变动",
                "自助机构变动",
                "自服务机构变动",
                "自学习机构变动",
                "自适应机构变动",
                "自优化机构变动",
                "自调节机构变动",
                "自平衡机构变动",
                "自稳定机构变动",
                "自恢复机构变动",
                "自修复机构变动",
                "自愈合机构变动",
                "自更新机构变动",
                "自升级机构变动",
                "自进化机构变动",
                "自发展机构变动",
                "自成长机构变动",
                "自壮大机构变动",
                "自扩张机构变动",
                "自延伸机构变动",
                "自拓展机构变动",
                "自开拓机构变动",
                "自创新机构变动",
                "自革新机构变动",
                "自改革机构变动",
                "自变革机构变动",
                "自转型机构变动",
                "自升级机构变动",
                "自提升机构变动",
                "自改进机构变动",
                "自完善机构变动",
                "自优化机构变动",
                "自强化机构变动",
                "自增强机构变动",
                "自巩固机构变动",
                "自稳固机构变动",
                "自牢固机构变动",
                "自坚固机构变动",
                "自坚强机构变动",
                "自坚韧机构变动",
                "自坚持机构变动",
                "自坚守机构变动",
                "自坚定机构变动",
                "自坚决机构变动",
                "自坚毅机构变动",
                "自坚忍机构变动",
                "自坚韧不拔机构变动",
                "自坚持不懈机构变动",
                "自坚守初心机构变动",
                "自坚定信念机构变动",
                "自坚决执行机构变动",
                "自坚毅前行机构变动",
                "自坚忍不拔机构变动",
            ],
            "person": [
                "马云",
                "马化腾",
                "李彦宏",
                "刘强东",
                "张一鸣",
                "黄峥",
                "王兴",
                "程维",
                "柳青",
                "张勇",
                "井贤栋",
            ],
            "location": [
                "北京",
                "上海",
                "广州",
                "深圳",
                "杭州",
                "南京",
                "苏州",
                "成都",
                "重庆",
                "武汉",
                "西安",
                "天津",
                "青岛",
                "大连",
                "宁波",
                "厦门",
                "福州",
                "济南",
                "郑州",
                "长沙",
                "合肥",
                "南昌",
                "太原",
                "石家庄",
                "沈阳",
                "长春",
                "哈尔滨",
                "昆明",
                "贵阳",
                "南宁",
                "海口",
                "三亚",
                "拉萨",
                "西宁",
                "银川",
                "乌鲁木齐",
                "呼和浩特",
                "兰州",
                "中国",
                "美国",
                "日本",
                "韩国",
                "德国",
                "法国",
                "英国",
                "意大利",
                "西班牙",
                "荷兰",
                "比利时",
                "瑞士",
                "奥地利",
                "瑞典",
                "挪威",
                "丹麦",
                "芬兰",
                "俄罗斯",
                "印度",
                "巴西",
                "阿根廷",
                "墨西哥",
                "加拿大",
                "澳大利亚",
                "新西兰",
                "南非",
                "埃及",
                "土耳其",
                "伊朗",
                "沙特阿拉伯",
                "阿联酋",
                "以色列",
                "新加坡",
                "马来西亚",
                "泰国",
                "越南",
                "印尼",
                "菲律宾",
                "缅甸",
                "柬埔寨",
                "老挝",
                "文莱",
                "东帝汶",
            ],
        }

        # 关系模式
        self.relation_patterns = {
            "belongs_to": [
                r"(.+?)属于(.+)",
                r"(.+?)隶属于(.+)",
                r"(.+?)归属于(.+)",
                r"(.+?)是(.+?)的子公司",
                r"(.+?)是(.+?)旗下",
            ],
            "affects": [
                r"(.+?)影响(.+)",
                r"(.+?)冲击(.+)",
                r"(.+?)波及(.+)",
                r"(.+?)涉及(.+)",
                r"(.+?)关系到(.+)",
            ],
            "triggers": [
                r"(.+?)引发(.+)",
                r"(.+?)导致(.+)",
                r"(.+?)造成(.+)",
                r"(.+?)带来(.+)",
                r"(.+?)促使(.+)",
            ],
            "correlates_with": [
                r"(.+?)与(.+?)相关",
                r"(.+?)和(.+?)关联",
                r"(.+?)同(.+?)有关",
                r"(.+?)跟(.+?)相关联",
            ],
        }

        # 初始化分词器
        jieba.initialize()

        logger.info("实体关系提取器初始化完成")

    def extract_entities(self, text: str) -> list[Entity]:
        """从文本中提取实体
        :param text: 输入文本
        :return: 实体列表
        """
        entities = []

        # 使用预定义词典进行实体识别
        for entity_type, entity_list in self.predefined_entities.items():
            for entity_name in entity_list:
                if entity_name in text:
                    entity = Entity(
                        name=entity_name,
                        entity_type=entity_type,
                        confidence=1.0,
                        metadata={"source": "predefined_dict"},
                    )
                    entities.append(entity)
                    # 将实体添加到字典中
                    if entity_name not in self.entities_dict:
                        self.entities_dict[entity_name] = entity

        # 去重
        unique_entities = []
        seen_names = set()
        for entity in entities:
            if entity.name not in seen_names:
                unique_entities.append(entity)
                seen_names.add(entity.name)

        logger.info(f"从文本中提取到 {len(unique_entities)} 个实体")
        return unique_entities

    def extract_relations(self, text: str, entities: list[Entity]) -> list[Relation]:
        """从文本中提取关系
        :param text: 输入文本
        :param entities: 已识别的实体列表
        :return: 关系列表
        """
        relations = []
        entity_names = [entity.name for entity in entities]

        # 使用正则表达式匹配关系模式
        for relation_type, patterns in self.relation_patterns.items():
            for pattern in patterns:
                matches = re.finditer(pattern, text)
                for match in matches:
                    source = match.group(1).strip()
                    target = match.group(2).strip()

                    # 检查是否为已识别的实体
                    if source in entity_names and target in entity_names:
                        relation = Relation(
                            source=source,
                            target=target,
                            relation_type=relation_type,
                            weight=1.0,
                            evidence=[match.group(0)],
                        )
                        relations.append(relation)
                        self.relations_list.append(relation)

        logger.info(f"从文本中提取到 {len(relations)} 个关系")
        return relations

    def process_text(self, text: str) -> dict[str, Any]:
        """处理文本，提取实体和关系
        :param text: 输入文本
        :return: 包含实体和关系的字典
        """
        # 提取实体
        entities = self.extract_entities(text)

        # 提取关系
        relations = self.extract_relations(text, entities)

        return {
            "entities": entities,
            "relations": relations,
            "entity_count": len(entities),
            "relation_count": len(relations),
        }

    def get_entity_by_name(self, name: str) -> Entity | None:
        """根据名称获取实体
        :param name: 实体名称
        :return: 实体对象或None
        """
        return self.entities_dict.get(name)

    def get_relations_by_entity(self, entity_name: str) -> list[Relation]:
        """获取与指定实体相关的所有关系
        :param entity_name: 实体名称
        :return: 关系列表
        """
        related_relations = []
        for relation in self.relations_list:
            if relation.source == entity_name or relation.target == entity_name:
                related_relations.append(relation)
        return related_relations

    def get_entities_by_type(self, entity_type: str) -> list[Entity]:
        """根据类型获取实体列表
        :param entity_type: 实体类型
        :return: 实体列表
        """
        entities = []
        for entity in self.entities_dict.values():
            if entity.entity_type == entity_type:
                entities.append(entity)
        return entities

    def export_to_dataframe(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        """导出实体和关系到DataFrame
        :return: (实体DataFrame, 关系DataFrame)
        """
        # 实体DataFrame
        entity_data = []
        for entity in self.entities_dict.values():
            entity_data.append(
                {
                    "name": entity.name,
                    "type": entity.entity_type,
                    "confidence": entity.confidence,
                    "aliases": ",".join(entity.aliases) if entity.aliases else "",
                    "metadata": str(entity.metadata),
                },
            )
        entities_df = pd.DataFrame(entity_data)

        # 关系DataFrame
        relation_data = []
        for relation in self.relations_list:
            relation_data.append(
                {
                    "source": relation.source,
                    "target": relation.target,
                    "relation_type": relation.relation_type,
                    "weight": relation.weight,
                    "timestamp": relation.timestamp,
                    "evidence": ",".join(relation.evidence) if relation.evidence else "",
                },
            )
        relations_df = pd.DataFrame(relation_data)

        return entities_df, relations_df

    def clear_cache(self):
        """清空缓存的实体和关系"""
        self.entities_dict.clear()
        self.relations_list.clear()
        logger.info("已清空实体关系缓存")

    def get_statistics(self) -> dict[str, Any]:
        """获取统计信息
        :return: 统计信息字典
        """
        entity_type_counts = {}
        for entity in self.entities_dict.values():
            entity_type = entity.entity_type
            entity_type_counts[entity_type] = entity_type_counts.get(entity_type, 0) + 1

        relation_type_counts = {}
        for relation in self.relations_list:
            relation_type = relation.relation_type
            relation_type_counts[relation_type] = relation_type_counts.get(relation_type, 0) + 1

        return {
            "total_entities": len(self.entities_dict),
            "total_relations": len(self.relations_list),
            "entity_type_counts": entity_type_counts,
            "relation_type_counts": relation_type_counts,
        }


# 使用示例
if __name__ == "__main__":
    extractor = EntityRelationExtractor()

    # 示例文本
    text = "央行宣布降准0.5个百分点，预计将利好银行板块。工商银行、建设银行等银行股有望上涨。"

    # 处理文本
    result = extractor.process_text(text)

    print("识别到的实体:")
    for entity in result["entities"]:
        print(f"- {entity.name} ({entity.entity_type})")

    print("\n识别到的关系:")
    for relation in result["relations"]:
        print(f"- {relation.source} → {relation.target} ({relation.relation_type})")

    # 获取统计信息
    stats = extractor.get_statistics()
    print(f"\n统计信息: {stats}")
