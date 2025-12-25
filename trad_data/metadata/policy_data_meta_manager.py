"""政策数据元信息管理器

专门处理政策数据的元信息管理，包括：
- 扫描政策数据目录
- 从CSV/JSON文件中提取日期范围
- 支持增量更新检测
- 支持政策文档和法规质量检查
"""

import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from .data_meta_manager import DataMetaManager
from .metadata_config import DATA_TYPE_CONFIGS


class PolicyDataMetaManager(DataMetaManager):
    """政策数据元信息管理器

    专门处理政策数据的元信息管理功能。
    """

    def _initialize(self, **kwargs) -> None:
        """初始化政策数据元信息管理器"""
        super()._initialize(data_type="policy", **kwargs)

        # 获取政策数据配置
        config = DATA_TYPE_CONFIGS.get("policy", {})

        # 政策数据特定配置
        self.data_root = Path(config.get("data_directory", "/app/trad_data/unified/raw/policy"))

        # 支持的文件模式
        self.file_patterns = config.get(
            "file_patterns",
            ["*.csv", "*.json", "*policy*.csv", "*regulation*.csv"],
        )

        # 日期列名候选
        self.date_columns = config.get(
            "date_columns",
            [
                "date",
                "Date",
                "DATE",
                "publish_date",
                "effective_date",
                "日期",
                "发布日期",
                "生效日期",
            ],
        )

        self.logger.info("政策数据元信息管理器初始化完成")

    def get_data_directory(self) -> Path:
        """获取政策数据目录路径

        Returns:
            政策数据目录路径

        """
        return self.data_root

    def scan_data_files(self) -> list[Path]:
        """扫描政策数据文件

        Returns:
            政策数据文件路径列表

        """
        data_files = []

        if not self.data_root.exists():
            self.logger.warning(f"政策数据目录不存在: {self.data_root}")
            return data_files

        # 扫描所有支持的文件模式
        for pattern in self.file_patterns:
            files = list(self.data_root.rglob(pattern))
            data_files.extend(files)

        # 去重并排序
        data_files = list(set(data_files))
        data_files.sort()

        self.logger.info(f"扫描到{len(data_files)}个政策数据文件")
        return data_files

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从政策数据文件中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None（如果无法提取）

        """
        try:
            # 首先尝试从文件名中提取日期
            date_range = self._extract_date_from_filename(file_path)
            if date_range:
                return date_range

            # 根据文件类型从内容中提取日期
            if file_path.suffix.lower() == ".json":
                return self._extract_date_from_json(file_path)
            return self._extract_date_from_csv(file_path)

        except Exception as e:
            self.logger.warning(f"从文件{file_path}提取日期失败: {e}")
            return None

    def _extract_date_from_filename(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件名中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None

        """
        filename = file_path.stem

        # 常见的政策数据文件名模式
        patterns = [
            # 格式: policy_YYYYMMDD.csv 或 YYYYMMDD_policy.csv
            r"(\d{8})",
            # 格式: policy_YYYY-MM-DD.csv
            r"(\d{4}-\d{2}-\d{2})",
            # 格式: policy_YYYY_MM_DD.csv
            r"(\d{4}_\d{2}_\d{2})",
            # 格式: policy_20240101_20241231.csv (日期范围)
            r"(\d{8})_(\d{8})",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, filename)
            if matches:
                try:
                    if len(matches[0]) == 2:  # 日期范围格式
                        start_str, end_str = matches[0]
                        start_date = datetime.strptime(start_str, "%Y%m%d")
                        end_date = datetime.strptime(end_str, "%Y%m%d")
                        return (start_date, end_date)
                    # 单个日期
                    date_str = matches[0] if isinstance(matches[0], str) else matches[0][0]
                    if "-" in date_str:
                        date = datetime.strptime(date_str, "%Y-%m-%d")
                    elif "_" in date_str:
                        date = datetime.strptime(date_str, "%Y_%m_%d")
                    else:
                        date = datetime.strptime(date_str, "%Y%m%d")
                    return (date, date)
                except ValueError:
                    continue

        return None

    def _extract_date_from_csv(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从CSV文件内容中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None

        """
        try:
            # 读取CSV文件的前几行来确定结构
            df_head = pd.read_csv(file_path, nrows=10)

            # 查找日期列
            date_column = None
            for col in self.date_columns:
                if col in df_head.columns:
                    date_column = col
                    break

            if not date_column:
                # 尝试自动识别日期列
                for col in df_head.columns:
                    if df_head[col].dtype == "object":
                        try:
                            pd.to_datetime(df_head[col].iloc[0])
                            date_column = col
                            break
                        except Exception:
                            continue

            if not date_column:
                self.logger.warning(f"文件{file_path}中未找到日期列")
                return None

            # 读取完整文件以获取日期范围
            df = pd.read_csv(file_path)
            dates = pd.to_datetime(df[date_column])

            start_date = dates.min().to_pydatetime()
            end_date = dates.max().to_pydatetime()

            return (start_date, end_date)

        except Exception as e:
            self.logger.warning(f"从CSV文件内容提取日期失败: {e}")
            return None

    def _extract_date_from_json(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从JSON文件内容中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None

        """
        try:
            with open(file_path, encoding="utf-8") as f:
                # 尝试读取JSON文件
                content = f.read().strip()

                # 处理JSONL格式（每行一个JSON对象）
                if "\n" in content and not content.startswith("["):
                    lines = content.split("\n")
                    dates = []

                    for line in lines[:100]:  # 只检查前100行以提高性能
                        if line.strip():
                            try:
                                obj = json.loads(line)
                                date_str = self._extract_date_from_json_object(obj)
                                if date_str:
                                    dates.append(pd.to_datetime(date_str))
                            except Exception:
                                continue
                else:
                    # 标准JSON格式
                    data = json.loads(content)
                    dates = []

                    if isinstance(data, list):
                        for item in data[:100]:  # 只检查前100项
                            date_str = self._extract_date_from_json_object(item)
                            if date_str:
                                dates.append(pd.to_datetime(date_str))
                    else:
                        date_str = self._extract_date_from_json_object(data)
                        if date_str:
                            dates.append(pd.to_datetime(date_str))

                if dates:
                    start_date = min(dates).to_pydatetime()
                    end_date = max(dates).to_pydatetime()
                    return (start_date, end_date)

        except Exception as e:
            self.logger.warning(f"从JSON文件内容提取日期失败: {e}")

        return None

    def _extract_date_from_json_object(self, obj: dict) -> str | None:
        """从JSON对象中提取日期字符串

        Args:
            obj: JSON对象

        Returns:
            日期字符串或None

        """
        if not isinstance(obj, dict):
            return None

        # 查找日期字段
        for date_field in self.date_columns:
            if date_field in obj:
                return str(obj[date_field])

        # 尝试其他可能的日期字段
        for key, value in obj.items():
            if any(
                date_word in key.lower()
                for date_word in ["date", "time", "publish", "effective", "create"]
            ):
                return str(value)

        return None

    def _validate_policy_data_quality(self, file_path: Path) -> list[str]:
        """验证政策数据质量

        Args:
            file_path: 文件路径

        Returns:
            质量问题列表

        """
        issues = []

        try:
            # 检查文件编码
            try:
                with open(file_path, encoding="utf-8") as f:
                    f.read(1000)  # 读取前1000个字符测试编码
            except UnicodeDecodeError:
                issues.append("文件编码不是UTF-8")

            # 根据文件类型进行不同的质量检查
            if file_path.suffix.lower() == ".json":
                issues.extend(self._validate_json_quality(file_path))
            else:
                issues.extend(self._validate_csv_quality(file_path))

        except Exception as e:
            issues.append(f"数据质量检查失败: {e!s}")

        return issues

    def _validate_json_quality(self, file_path: Path) -> list[str]:
        """验证JSON政策数据质量"""
        issues = []

        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            # 检查JSON格式
            try:
                if "\n" in content and not content.startswith("["):
                    # JSONL格式
                    lines = content.split("\n")
                    for _i, line in enumerate(lines[:10]):
                        if line.strip():
                            json.loads(line)
                else:
                    # 标准JSON格式
                    json.loads(content)
            except json.JSONDecodeError as e:
                issues.append(f"JSON格式错误: {e!s}")

            # 检查内容完整性
            if len(content.strip()) == 0:
                issues.append("文件内容为空")

        except Exception as e:
            issues.append(f"JSON质量检查失败: {e!s}")

        return issues

    def _validate_csv_quality(self, file_path: Path) -> list[str]:
        """验证CSV政策数据质量"""
        issues = []

        try:
            df = pd.read_csv(file_path, nrows=100)  # 只检查前100行

            # 检查必要的政策数据列
            required_columns = ["title", "content", "type", "authority"]
            missing_columns = []

            for col in required_columns:
                # 尝试不同的列名变体
                variants = [col, col.upper(), col.capitalize(), f"policy_{col}", f"{col}_name"]
                if not any(variant in df.columns for variant in variants):
                    missing_columns.append(col)

            if missing_columns:
                issues.append(f"建议包含列: {', '.join(missing_columns)}")

            # 检查政策类型字段
            type_columns = [
                col
                for col in df.columns
                if any(
                    type_col in col.lower() for type_col in ["type", "category", "classification"]
                )
            ]
            for col in type_columns:
                if col in df.columns:
                    unique_types = df[col].nunique()
                    if unique_types > 50:  # 类型过多可能表示数据不规范
                        issues.append(f"列{col}类型过多: {unique_types}个不同值")

            # 检查文本内容质量
            text_columns = [
                col
                for col in df.columns
                if any(
                    text_col in col.lower()
                    for text_col in ["title", "content", "text", "summary", "description"]
                )
            ]
            for col in text_columns:
                if col in df.columns:
                    if df[col].isnull().sum() > len(df) * 0.2:  # 超过20%的空值
                        issues.append(f"列{col}空值过多: {df[col].isnull().sum()}/{len(df)}")

                    # 检查文本长度
                    text_lengths = df[col].dropna().astype(str).str.len()
                    if text_lengths.mean() < 20:  # 政策文本通常较长
                        issues.append(f"列{col}文本内容过短，平均长度: {text_lengths.mean():.1f}")

            # 检查权威机构字段
            authority_columns = [
                col
                for col in df.columns
                if any(
                    auth_col in col.lower()
                    for auth_col in ["authority", "issuer", "department", "ministry"]
                )
            ]
            for col in authority_columns:
                if col in df.columns:
                    if df[col].isnull().sum() > len(df) * 0.3:  # 超过30%的空值
                        issues.append(
                            f"列{col}（权威机构）空值过多: {df[col].isnull().sum()}/{len(df)}",
                        )

        except Exception as e:
            issues.append(f"CSV质量检查失败: {e!s}")

        return issues

    def get_data_coverage_summary(self) -> dict:
        """获取政策数据覆盖范围摘要

        Returns:
            数据覆盖摘要字典

        """
        metadata = self.get_metadata()

        summary = {
            "data_type": "政策数据",
            "file_count": metadata.get("file_count", 0),
            "total_size_mb": round(metadata.get("total_size_mb", 0.0), 2),
            "date_range": metadata.get("date_range", {}),
            "quality_score": metadata.get("summary", {}).get("quality_score", 0.0),
            "status": metadata.get("summary", {}).get("status", "unknown"),
            "last_update": metadata.get("updated_at"),
        }

        return summary

    def get_summary_statistics(self) -> dict:
        """获取政策数据统一摘要统计信息

        Returns:
            统一格式的摘要统计字典，包含政策数据特定信息

        """
        # 调用基类方法获取标准统计信息
        statistics = super().get_summary_statistics()

        # 添加政策数据特定的统计信息
        metadata = self.get_metadata()
        summary = metadata.get("summary", {})

        # 覆盖数据类型为中文描述
        statistics["data_type"] = "政策数据"

        # 添加政策特定的质量评分
        statistics["quality_score"] = summary.get("quality_score", 0.0)

        # 添加政策数据特有的统计信息
        if "files" in metadata:
            # 计算平均文件大小
            file_count = statistics["file_count"]
            if file_count > 0:
                statistics["avg_file_size_mb"] = round(statistics["total_size_mb"] / file_count, 2)
            else:
                statistics["avg_file_size_mb"] = 0.0

        return statistics

    # ========== UnifiedBaseManager 抽象方法实现 ==========
