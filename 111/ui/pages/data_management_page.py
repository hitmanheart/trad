import os
import time

from datetime import datetime
from typing import Any, Dict

import pandas as pd
import streamlit as st

from services.unified_data_downloader import UnifiedDataDownloader
from trad_data.metadata.manager_factory import MetaManagerFactory
from ui.base_page import BasePage


class DataManagementPage(BasePage):
    """数据管理页面 - 统一的多数据类型元数据管理界面"""
    
    def __init__(self):
        super().__init__(title="🗃️ 数据管理", page_id="data_management")
        self.meta_managers = self._initialize_meta_managers()
        # 初始化股票数据下载器
        self.stock_downloader = None
        self._init_downloader()
        
        # 初始化配置管理器和系统状态
        try:
            from config.unified_config import UnifiedConfigManager
            self.config_manager = UnifiedConfigManager()
            self.data_dir = self.config_manager.get_config().get('data_dir', '/app/data')
        except Exception:
            self.config_manager = None
            self.data_dir = '/app/data'
        
        # 初始化系统状态和数据状态检查器
        try:
            from core.system_status import SystemStatus
            self.system_status = SystemStatus()
        except Exception:
            self.system_status = None
            
        try:
            from ui.utils.data_status_checker import DataStatusChecker
            self.data_status_checker = DataStatusChecker()
        except Exception:
            self.data_status_checker = None
    
    def _initialize_meta_managers(self) -> Dict[str, Any]:
        """初始化所有数据类型的元数据管理器"""
        managers = {}
        data_types = ['stock', 'news', 'policy', 'fund', 'share_capital']
        
        for data_type in data_types:
            try:
                manager = MetaManagerFactory.create_manager(data_type)
                if manager and hasattr(manager, 'is_implemented') and manager.is_implemented():
                    managers[data_type] = manager
                else:
                    managers[data_type] = None
            except Exception as e:
                st.warning(f"初始化{data_type}数据管理器失败: {str(e)}")
                managers[data_type] = None
        
        return managers
    
    def render(self):
        """渲染数据管理页面"""
        st.title("📊 数据管理中心")
        st.markdown("统一管理股票、新闻、政策、基金等多类型数据的元数据信息")
        
        # 创建标签页
        tabs = st.tabs(["📈 数据概览", "🔧 数据操作", "📊 统计分析"])
        
        with tabs[0]:
            self._render_data_overview()
        
        with tabs[1]:
            self._render_data_operations()
        
        with tabs[2]:
            self._render_data_statistics()
    
    def _render_data_overview(self):
        """渲染数据概览"""
        st.subheader("🔍 数据质量概览")
        
        # 检查数据目录是否存在
        import os
        if not os.path.exists(self.data_dir):
            st.warning(f"数据目录不存在: {self.data_dir}")
        
        # 创建指标卡片
        cols = st.columns(4)
        
        for i, (data_type, manager) in enumerate(self.meta_managers.items()):
            with cols[i % 4]:
                if manager:
                    try:
                        summary = manager.get_data_coverage_summary()
                        st.metric(
                            label=f"{data_type.upper()}数据",
                            value=f"{summary.get('file_count', 0)}个文件",
                            delta=f"{summary.get('total_size_mb', 0):.1f}MB"
                        )
                        
                        # 质量评分
                        quality_score = summary.get('quality_score', 0)
                        if quality_score > 0.8:
                            st.success(f"质量评分: {quality_score:.1%}")
                        elif quality_score > 0.6:
                            st.warning(f"质量评分: {quality_score:.1%}")
                        else:
                            st.error(f"质量评分: {quality_score:.1%}")
                    except Exception as e:
                        st.error(f"{data_type}数据获取失败: {str(e)[:30]}...")
                else:
                    st.info(f"{data_type.upper()}数据\n管理器未实现")
        
        # 数据质量表格
        self._render_data_quality_table()
    
    def _render_data_quality_table(self):
        """渲染数据质量表格"""
        st.subheader("📋 数据质量详情")
        
        quality_data = []
        
        for data_type, manager in self.meta_managers.items():
            if manager:
                try:
                    summary = manager.get_data_coverage_summary()
                    
                    # 为股本数据添加额外的质量信息
                    if data_type == 'share_capital' and hasattr(manager, 'get_data_quality_details'):
                        # 获取最新文件的质量详情
                        data_root = getattr(manager, 'data_root', None)
                        if data_root and data_root.exists():
                            latest_file = None
                            for file_path in data_root.rglob('*.csv'):
                                if latest_file is None or file_path.stat().st_mtime > latest_file.stat().st_mtime:
                                    latest_file = file_path
                            
                            if latest_file:
                                quality_details = manager.get_data_quality_details(latest_file)
                                issues_count = len(quality_details.get('issues', []))
                                warnings_count = len(quality_details.get('warnings', []))
                                status_text = summary.get('status', 'unknown')
                                if issues_count > 0:
                                    status_text += f" ({issues_count}个问题)"
                                elif warnings_count > 0:
                                    status_text += f" ({warnings_count}个警告)"
                                
                                quality_data.append({
                                    "数据类型": data_type.upper(),
                                    "文件数量": summary.get('file_count', 0),
                                    "数据大小(MB)": round(summary.get('total_size_mb', 0), 2),
                                    "质量评分": f"{quality_details.get('quality_score', 0):.1%}",
                                    "状态": status_text,
                                    "最后更新": summary.get('last_update', 'N/A')
                                })
                            else:
                                quality_data.append({
                                    "数据类型": data_type.upper(),
                                    "文件数量": summary.get('file_count', 0),
                                    "数据大小(MB)": round(summary.get('total_size_mb', 0), 2),
                                    "质量评分": f"{summary.get('quality_score', 0):.1%}",
                                    "状态": "无数据文件",
                                    "最后更新": summary.get('last_update', 'N/A')
                                })
                        else:
                            quality_data.append({
                                "数据类型": data_type.upper(),
                                "文件数量": summary.get('file_count', 0),
                                "数据大小(MB)": round(summary.get('total_size_mb', 0), 2),
                                "质量评分": f"{summary.get('quality_score', 0):.1%}",
                                "状态": "数据目录不存在",
                                "最后更新": summary.get('last_update', 'N/A')
                            })
                    else:
                        # 其他数据类型使用原有逻辑
                        quality_data.append({
                            "数据类型": data_type.upper(),
                            "文件数量": summary.get('file_count', 0),
                            "数据大小(MB)": round(summary.get('total_size_mb', 0), 2),
                            "质量评分": f"{summary.get('quality_score', 0):.1%}",
                            "状态": summary.get('status', 'unknown'),
                            "最后更新": summary.get('last_update', 'N/A')
                        })
                        
                except Exception as e:
                    quality_data.append({
                        "数据类型": data_type.upper(),
                        "文件数量": "N/A",
                        "数据大小(MB)": "N/A",
                        "质量评分": "N/A",
                        "状态": "错误",
                        "最后更新": f"获取失败: {str(e)[:30]}..."
                    })
            else:
                quality_data.append({
                    "数据类型": data_type.upper(),
                    "文件数量": "N/A",
                    "数据大小(MB)": "N/A",
                    "质量评分": "N/A",
                    "状态": "未实现",
                    "最后更新": "N/A"
                })
        
        if quality_data:
            df = pd.DataFrame(quality_data)
            st.dataframe(df, use_container_width=True)
        else:
            st.info("暂无可用的数据质量信息")
    

    
    def _render_data_operations(self):
        """渲染数据操作"""
        st.subheader("🔧 数据操作")
        
        # 创建子标签页
        tabs = st.tabs(["📈 股票数据", "📰 新闻数据", "📜 政策数据"])
        
        with tabs[0]:
            self._render_stock_data_operations()
        
        with tabs[1]:
            self._render_news_data_operations()
        
        with tabs[2]:
            self._render_policy_data_operations()
        
        # 数据下载区域
        st.subheader("📥 数据下载")
        col1, col2 = st.columns(2)
        
        with col1:
            if st.button("获取近3年股票数据", type="primary", help="下载近3年的股票价格数据"):
                self._download_stock_data()
        
        with col2:
            if st.button("获取近3年资金数据", type="primary", help="下载近3年的资金流向数据"):
                self._download_fund_data()
        
        # 缓存管理和数据验证区域
        st.subheader("🔧 系统操作")
        col3, col4 = st.columns(2)
        
        with col3:
            st.subheader("缓存管理")
            if st.button("刷新所有缓存"):
                self._refresh_all_caches()
            
            if st.button("清理过期缓存"):
                self._clean_expired_caches()
        
        with col4:
            st.subheader("数据验证")
            if st.button("验证数据完整性"):
                self._validate_data_integrity()
            
            if st.button("检查数据质量"):
                self._check_data_quality()
    

    
    def _render_stock_data_operations(self):
        """渲染股票数据操作"""
        st.subheader("📈 股票数据操作")
        
        # 操作选项
        operation = st.radio(
            "选择操作类型",
            ["🔍 查询单只股票", "📦 批量更新", "🧹 数据清理"],
            key="stock_operation"
        )
        
        if operation == "🔍 查询单只股票":
            self._render_single_stock_query()
        elif operation == "📦 批量更新":
            self._render_batch_update()
        else:
            st.info("数据清理功能开发中...")
    
    def _render_news_data_operations(self):
        """渲染新闻数据操作"""
        st.subheader("📰 新闻数据操作")
        
        # 数据源状态显示
        st.write("**可用数据源状态：**")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.success("✅ 百度经济热点 (历史数据)")
        with col2:
            st.warning("⚠️ 东方财富 (需修复)")
        with col3:
            st.warning("⚠️ 权威新闻源 (需修复)")
        
        st.divider()
        
        # 新闻数据抓取操作
        st.write("**新闻数据抓取**")
        
        col1, col2 = st.columns([2, 1])
        
        with col1:
            # 抓取参数设置
            news_limit = st.slider("抓取数量", min_value=5, max_value=100, value=20, step=5)
            data_source = st.selectbox(
                "选择数据源",
                ["百度经济hotspot", "所有可用源"],
                help="目前仅百度经济热点完全可用"
            )
        
        with col2:
            st.write("")
            st.write("")
            # 抓取按钮
            if st.button("🚀 开始抓取新闻", type="primary", use_container_width=True):
                self._start_news_download(news_limit, data_source)
        
        # 进度显示区域
        if 'news_download_progress' in st.session_state:
            self._render_news_download_progress()
        
        st.divider()
        
        # 历史抓取记录
        st.write("**最近抓取记录**")
        if 'news_download_history' in st.session_state and st.session_state.news_download_history:
            for record in st.session_state.news_download_history[-3:]:
                with st.expander(f"📅 {record['time']} - {record['source']} ({record['count']}条)"):
                    st.write(f"**状态**: {record['status']}")
                    if 'error' in record:
                        st.error(f"错误: {record['error']}")
                    else:
                        st.success(f"成功抓取 {record['count']} 条新闻")
        else:
            st.info("暂无抓取记录")
    
    def _render_policy_data_operations(self):
        """渲染政策数据操作"""
        st.subheader("📜 政策数据操作")
        st.info("政策数据操作功能开发中...")
    
    def _render_data_statistics(self):
        """渲染数据统计"""
        st.subheader("📊 数据统计")
        
        # 基本统计信息
        col1, col2 = st.columns(2)
        
        with col1:
            # 统计各类数据文件数量
            data_dir = getattr(self, 'data_dir', '/app/data')
            
            stock_count = self._count_files_in_subdirs(os.path.join(data_dir, 'stock'))
            news_count = self._count_files_in_subdirs(os.path.join(data_dir, 'news'))
            policy_count = self._count_files_in_subdirs(os.path.join(data_dir, 'policy'))
            fund_count = self._count_files_in_subdirs(os.path.join(data_dir, 'fund'))
            
            st.metric("股票数据文件", stock_count)
            st.metric("新闻数据文件", news_count)
        
        with col2:
            st.metric("政策数据文件", policy_count)
            st.metric("基金数据文件", fund_count)
        
        # 刷新统计按钮
        if st.button("刷新统计", key="refresh_statistics"):
            st.success("统计信息已刷新")
            st.rerun()
    
    def _refresh_all_caches(self):
        """刷新所有缓存"""
        success_count = 0
        total_count = len([m for m in self.meta_managers.values() if m is not None])
        
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        for i, (data_type, manager) in enumerate(self.meta_managers.items()):
            if manager:
                try:
                    status_text.text(f"正在刷新 {data_type} 缓存...")
                    if hasattr(manager, 'refresh_cache'):
                        manager.refresh_cache()
                    success_count += 1
                except Exception as e:
                    st.error(f"刷新{data_type}缓存失败: {str(e)}")
                
                progress_bar.progress((i + 1) / len(self.meta_managers))
        
        status_text.text("缓存刷新完成")
        st.success(f"成功刷新 {success_count}/{total_count} 个缓存")
    
    def _clean_expired_caches(self):
        """清理过期缓存"""
        st.info("清理过期缓存功能开发中...")
    
    def _validate_data_integrity(self):
        """验证数据完整性"""
        st.info("数据完整性验证功能开发中...")
    
    def _check_data_quality(self):
        """检查数据质量"""
        st.info("数据质量检查功能开发中...")
    
    def _start_news_download(self, limit: int, source: str):
        """开始新闻数据下载"""
        try:
            from services.news_data_downloader import NewsDataDownloader
            
            # 初始化下载器
            downloader = NewsDataDownloader()
            
            # 准备数据源列表
            if source == "所有可用源":
                sources = None  # 使用所有可用数据源
            elif source == "百度经济hotspot":
                sources = ["baidu_economic"]
            else:
                sources = [source.lower().replace(" ", "_")]
            
            # 先进行dry-run分析
            analysis = downloader.trigger_unified_download(sources=sources, days_back=1095, dry_run=True)
            
            if 'error' in analysis:
                st.error(f"分析失败: {analysis['error']}")
                return
            
            # 初始化进度状态
            st.session_state.news_download_progress = {
                'status': 'running',
                'progress': 0,
                'total': limit,
                'current_step': '初始化下载任务...',
                'downloaded': 0,
                'errors': [],
                'analysis': analysis,
                'downloader': downloader
            }
            
            # 初始化历史记录
            if 'news_download_history' not in st.session_state:
                st.session_state.news_download_history = []
            
            # 显示分析结果
            st.info(f"分析完成: {analysis.get('message', '准备开始下载')}")
            if analysis.get('gap_analysis', {}).get('total_gaps', 0) > 0:
                st.info(f"预计时间: {analysis.get('estimated_time', 'N/A')}, 数据量: {analysis.get('data_volume', 'N/A')}")
            
            # 执行下载
            self._execute_news_download(limit, source)
            
        except Exception as e:
            st.error(f"启动新闻下载失败: {str(e)}")
            import traceback
            st.error(f"详细错误: {traceback.format_exc()}")
            if 'news_download_progress' in st.session_state:
                st.session_state.news_download_progress['status'] = 'error'
                st.session_state.news_download_progress['current_step'] = f'错误: {str(e)}'
    
    def _execute_news_download(self, limit: int, source: str):
        """执行新闻数据下载"""
        try:
            if 'news_download_progress' not in st.session_state:
                st.error("下载状态未初始化")
                return
            
            downloader = st.session_state.news_download_progress.get('downloader')
            if not downloader:
                st.error("下载器未初始化")
                return
            
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            # 准备数据源列表
            if source == "所有可用源":
                sources = None  # 使用所有可用数据源
            elif source == "百度经济hotspot":
                sources = ["baidu_economic"]
            else:
                sources = [source.lower().replace(" ", "_")]
            
            status_text.text("正在启动下载任务...")
            
            # 执行实际下载
            success = downloader.trigger_unified_download(sources=sources, days_back=1095)  # 3年数据
            
            if success:
                # 监控下载进度
                max_wait_time = 300  # 最大等待5分钟
                start_time = time.time()
                
                while time.time() - start_time < max_wait_time:
                    task_status = downloader.get_task_status()
                    
                    if 'error' in task_status:
                        st.error(f"获取状态失败: {task_status['error']}")
                        break
                    
                    progress = task_status.get('progress', 0)
                    current_source = task_status.get('current_source', 'N/A')
                    completed = task_status.get('completed_sources', 0)
                    total = task_status.get('total_sources', 1)
                    
                    progress_bar.progress(progress / 100)
                    status_text.text(f"正在处理: {current_source} ({completed}/{total})")
                    
                    # 更新会话状态
                    st.session_state.news_download_progress.update({
                        'progress': progress,
                        'current_step': f"处理数据源: {current_source}",
                        'downloaded': completed
                    })
                    
                    if task_status.get('status') == 'completed':
                        total_news = task_status.get('total_news', 0)
                        st.session_state.news_download_progress['status'] = 'completed'
                        st.session_state.news_download_progress['current_step'] = '下载完成'
                        
                        # 添加到历史记录
                        download_record = {
                            'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                            'source': source,
                            'count': total_news,
                            'status': '成功'
                        }
                        st.session_state.news_download_history.append(download_record)
                        
                        # 保持最近10条记录
                        if len(st.session_state.news_download_history) > 10:
                            st.session_state.news_download_history = st.session_state.news_download_history[-10:]
                        
                        st.success(f"成功下载 {total_news} 条新闻数据")
                        break
                    
                    time.sleep(2)  # 每2秒检查一次状态
                else:
                    st.warning("下载任务超时，请检查任务状态")
            else:
                st.error("下载任务启动失败")
                st.session_state.news_download_progress['status'] = 'error'
            
        except Exception as e:
            st.error(f"下载过程中出错: {e}")
            import traceback
            st.error(f"详细错误: {traceback.format_exc()}")
            if 'news_download_progress' in st.session_state:
                st.session_state.news_download_progress['status'] = 'error'
                st.session_state.news_download_progress['errors'].append(str(e))
                
                # 记录错误
                download_record = {
                    'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'source': source,
                    'count': 0,
                    'status': '失败',
                    'error': str(e)
                }
                st.session_state.news_download_history.append(download_record)
    
    def _render_news_download_progress(self):
        """渲染新闻下载进度"""
        progress_data = st.session_state.news_download_progress
        
        st.write("**下载进度**")
        
        # 进度条
        _progress_bar = st.progress(progress_data['progress'] / 100)
        
        # 状态信息
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if progress_data['status'] == 'running':
                st.info(f"🔄 进行中: {progress_data['progress']}%")
            elif progress_data['status'] == 'completed':
                st.success(f"✅ 已完成: {progress_data['progress']}%")
            else:
                st.error(f"❌ 失败: {progress_data['progress']}%")
        
        with col2:
            st.write(f"**已下载**: {progress_data.get('downloaded', 0)} 条")
        
        with col3:
            if st.button("清除进度", key="clear_news_progress"):
                del st.session_state.news_download_progress
                st.rerun()
        
        # 当前步骤
        st.write(f"**当前步骤**: {progress_data['current_step']}")
        
        # 如果完成，自动清除进度（延迟5秒）
        if progress_data['status'] in ['completed', 'error']:
            import time
            time.sleep(2)  # 显示结果2秒后自动清除
    
    def _render_single_stock_query(self):
        """渲染单只股票查询功能"""
        st.subheader("🔍 单只股票查询")
        
        # 数据类型选择
        data_type = st.selectbox(
            "选择数据类型",
            ["股票日线数据", "股票分钟数据", "指数数据"],
            key="single_stock_data_type"
        )
        
        # 股票代码输入
        stock_code = st.text_input("请输入股票代码", placeholder="例如: 000001", key="single_stock_code")
        
        if stock_code:
            try:
                import os

                import pandas as pd
                
                # 构建数据文件路径
                if data_type == "股票日线数据":
                    data_dir = os.path.join(self.data_dir, "stock", "daily")
                    filename = f"{stock_code}_daily.csv"
                elif data_type == "股票分钟数据":
                    data_dir = os.path.join(self.data_dir, "stock", "minute")
                    filename = f"{stock_code}_minute.csv"
                else:
                    data_dir = os.path.join(self.data_dir, "index")
                    filename = f"{stock_code}_index.csv"
                
                file_path = os.path.join(data_dir, filename)
                
                # 检查文件是否存在
                if os.path.exists(data_dir) and filename in os.listdir(data_dir):
                    # 读取数据
                    df = pd.read_csv(file_path)
                    
                    if not df.empty:
                        st.success(f"查询股票: {stock_code}")
                        
                        # 显示基本统计信息
                        col1, col2, col3 = st.columns(3)
                        
                        with col1:
                            st.metric("数据条数", len(df))
                        
                        with col2:
                            if 'date' in df.columns:
                                date_range = f"{df['date'].min()} ~ {df['date'].max()}"
                                st.metric("日期范围", date_range)
                        
                        with col3:
                            if 'close' in df.columns:
                                avg_price = df['close'].mean()
                                st.metric("平均价格", f"{avg_price:.2f}")
                        
                        # 显示数据表格
                        st.subheader("数据预览")
                        st.dataframe(df.head(10), use_container_width=True)
                        
                        # 提供下载按钮
                        csv_data = df.to_csv(index=False)
                        st.download_button(
                            label="下载完整数据",
                            data=csv_data,
                            file_name=filename,
                            mime="text/csv"
                        )
                    else:
                        st.warning(f"股票 {stock_code} 的数据文件为空")
                else:
                    st.warning(f"未找到股票 {stock_code} 的{data_type}")
                    
            except Exception as e:
                st.error(f"查询股票数据时出错: {str(e)}")
    
    def _trigger_full_load_async(self) -> bool:
        """触发异步全量数据加载"""
        try:
            if self.stock_downloader:
                result = self.stock_downloader.trigger_unified_download()
                return bool(result)
            return False
        except Exception as e:
            st.error(f"触发全量加载失败: {str(e)}")
            return False
    
    def _render_task_status(self):
        """渲染任务状态"""
        st.subheader("📊 任务状态")
        
        if hasattr(self, 'system_status') and self.system_status:
            try:
                status = self.system_status.get_data_loading_status()
                
                if status and status.get('status') != 'idle':
                    # 显示进度条
                    progress = status.get('progress', 0)
                    st.progress(progress / 100.0 if progress <= 100 else 1.0)
                    
                    # 显示详细信息
                    col1, col2, col3 = st.columns(3)
                    
                    with col1:
                        st.metric("进度", f"{progress}%")
                    
                    with col2:
                        completed = status.get('completed_stocks', 0)
                        total = status.get('total_stocks', 0)
                        st.metric("完成数量", f"{completed}/{total}")
                    
                    with col3:
                        current = status.get('current_stock', 'N/A')
                        st.metric("当前处理", current)
                    
                    st.info(f"任务状态: {status.get('status', 'unknown')}")
                else:
                    st.info("当前没有运行中的任务")
            except Exception as e:
                st.error(f"获取任务状态失败: {str(e)}")
        else:
             st.info("系统状态服务未初始化")
    
    def _render_batch_update(self):
        """渲染批量更新功能"""
        st.subheader("📦 批量更新")
        
        if self.data_status_checker:
            try:
                status = self.data_status_checker.check()
                st.info(status.get('message', '数据状态检查完成'))
            except Exception as e:
                st.error(f"数据状态检查失败: {str(e)}")
        
        # 更新选项
        update_option = st.radio(
            "选择更新方式",
            ["更新所有股票", "增量更新", "自定义更新"],
            key="batch_update_option"
        )
        
        if st.button("开始批量更新", key="start_batch_update"):
            st.info(f"开始{update_option}...")
        
        # 总是渲染任务状态
        self._render_task_status()
    
    def _render_index_info(self):
        """渲染指数信息"""
        st.subheader("📊 指数信息")
        
        # 模拟索引数据文件路径
        index_file_path = os.path.join(self.data_dir, "index_info.json")
        
        if os.path.exists(index_file_path):
            try:
                import json
                with open(index_file_path, encoding='utf-8') as f:
                    index_data = json.load(f)
                
                # 创建三列布局显示指标
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    symbols_count = len(index_data.get('symbols', {}))
                    st.metric("股票数量", f"{symbols_count}只")
                
                with col2:
                    date_ranges_count = len(index_data.get('date_ranges', {}))
                    st.metric("数据年份", f"{date_ranges_count}年")
                
                with col3:
                    last_updated = index_data.get('last_updated', 'N/A')
                    st.metric("最后更新", last_updated)
                
                # 可折叠的详细信息
                with st.expander("🔍 查看详细索引信息", expanded=False):
                    st.json(index_data)
                    
            except Exception as e:
                st.error(f"读取索引信息失败: {str(e)}")
        else:
            st.info("索引信息文件不存在，请先生成索引数据。")
    
    def _trigger_full_load_async(self) -> bool:
        """触发全量数据加载（异步）"""
        try:
            if hasattr(self, 'stock_downloader') and self.stock_downloader:
                return self.stock_downloader.trigger_unified_download()
            return False
        except Exception as e:
            st.error(f"触发数据下载失败: {str(e)}")
            return False
    
    def _count_files_in_subdirs(self, directory: str) -> int:
        """统计子目录中的文件数量"""
        try:
            import os
            count = 0
            if os.path.exists(directory):
                for _root, _dirs, files in os.walk(directory):
                    count += len(files)
            return count
        except Exception:
            return 0
    
    def _init_downloader(self):
         """初始化数据下载器"""
         try:
             from config.config_manager import ConfigManager
             config_manager = ConfigManager()
             self.stock_downloader = UnifiedDataDownloader(config_manager)
         except Exception as e:
             st.error(f"初始化数据下载器失败: {str(e)}")
    
    def _download_stock_data(self):
         """下载股票数据"""
         if not self.stock_downloader:
             st.error("数据下载器未初始化")
             return
         
         try:
             # 先进行dry-run分析
             with st.spinner("正在分析数据需求..."):
                 dry_run_result = self.stock_downloader.trigger_unified_download(dry_run=True)
             
             if isinstance(dry_run_result, dict) and 'error' in dry_run_result:
                 st.error(f"分析失败: {dry_run_result['error']}")
                 return
             
             # 显示分析结果
             if isinstance(dry_run_result, dict):
                 st.info(f"预计下载时间: {dry_run_result.get('estimated_time', 'N/A')}")
                 st.info(f"预计数据量: {dry_run_result.get('estimated_volume', 'N/A')} MB")
             
             # 检查是否有正在运行的任务
             task_status = self.stock_downloader.get_task_status()
             is_running = task_status.get('status') == 'running' if 'status' in task_status else False
             
             # 确认下载按钮
             if is_running:
                 st.button("正在下载中...", key="confirm_stock_download", disabled=True)
                 
                 # 显示实时进度
                 progress = task_status.get('progress', 0)
                 completed = task_status.get('completed_stocks', 0)
                 total = task_status.get('total_stocks', 0)
                 current = task_status.get('current_stock', 'N/A')
                 
                 st.progress(progress / 100.0 if progress <= 100 else 1.0)
                 st.text(f"进度: {progress}% ({completed}/{total})")
                 st.text(f"当前处理: {current}")
                 
                 # 自动刷新页面以更新进度
                 time.sleep(2)
                 st.rerun()
                 
             else:
                 if st.button("确认开始下载", key="confirm_stock_download"):
                     # 异步启动下载任务
                     import threading
                     
                     def start_download():
                         try:
                             # 初始化股票下载进度状态
                             st.session_state['stock_download_progress'] = {
                                 'status': 'running',
                                 'progress': 0,
                                 'current_step': '正在启动股票数据下载...',
                                 'downloaded': 0,
                                 'total': 0
                             }
                             
                             result = self.stock_downloader.trigger_unified_download(use_full_market=True, data_type="stock")
                             if result:
                                 st.session_state['stock_download_progress']['status'] = 'completed'
                                 st.session_state['stock_download_progress']['progress'] = 100
                                 st.session_state['stock_download_progress']['current_step'] = '股票数据下载完成'
                             else:
                                 st.session_state['stock_download_progress']['status'] = 'error'
                                 st.session_state['stock_download_progress']['current_step'] = '股票数据下载失败'
                         except Exception as e:
                             st.session_state['stock_download_progress']['status'] = 'error'
                             st.session_state['stock_download_progress']['current_step'] = f'错误: {str(e)}'
                     
                     # 启动后台下载
                     download_thread = threading.Thread(target=start_download)
                     download_thread.daemon = True
                     download_thread.start()
                     
                     st.success("股票数据下载已启动，请稍等片刻查看进度...")
                     time.sleep(1)
                     st.rerun()
             
             # 显示股票下载进度（如果有）
             if 'stock_download_progress' in st.session_state:
                 self._render_download_progress('stock')
                 
                 # 如果正在下载，自动刷新页面
                 if st.session_state['stock_download_progress'].get('status') == 'running':
                     time.sleep(1)
                     st.rerun()
                 
         except Exception as e:
             st.error(f"下载股票数据失败: {str(e)}")
             # 显示详细错误信息
             with st.expander("查看详细错误信息"):
                 st.code(str(e))
    
    def _download_fund_data(self):
         """下载资金数据"""
         if not self.stock_downloader:
             st.error("数据下载器未初始化")
             return
         
         try:
             # 先进行dry-run分析（使用全量市场数据，资金数据类型）
             with st.spinner("正在分析资金数据需求..."):
                 dry_run_result = self.stock_downloader.trigger_unified_download(dry_run=True, use_full_market=True, data_type="fund")
             
             if isinstance(dry_run_result, dict) and 'error' in dry_run_result:
                 st.error(f"分析失败: {dry_run_result['error']}")
                 return
             
             # 显示分析结果
             if isinstance(dry_run_result, dict):
                 st.info(f"股票数量: {dry_run_result.get('stock_count', 0)}")
                 st.info(f"预计下载时间: {dry_run_result.get('estimated_time', 'N/A')}")
                 st.info(f"预计数据量: {dry_run_result.get('data_volume', 'N/A')}")
                 st.info(f"状态: {dry_run_result.get('message', 'N/A')}")
                 
                 # 从gap_analysis中提取日期范围
                 gap_analysis = dry_run_result.get('gap_analysis', {})
                 gaps = gap_analysis.get('gaps', [])
                 if gaps:
                     # 计算所有缺口的日期范围
                     start_dates = []
                     end_dates = []
                     for gap in gaps:
                         date_range = gap.get('date_range', {})
                         if date_range.get('start'):
                             start_dates.append(date_range['start'])
                         if date_range.get('end'):
                             end_dates.append(date_range['end'])
                     
                     if start_dates and end_dates:
                         overall_start = min(start_dates)
                         overall_end = max(end_dates)
                         st.info(f"日期范围: {overall_start} 到 {overall_end}")
                     else:
                         st.info("日期范围: 数据完整，无需下载")
                 else:
                     st.info("日期范围: 数据完整，无需下载")
             
             # 检查是否有正在运行的任务
             task_status = self.stock_downloader.get_task_status()
             is_running = task_status.get('status') == 'running' if 'status' in task_status else False
             
             # 确认下载按钮
             if is_running:
                 st.button("正在下载中...", key="confirm_fund_download", disabled=True)
                 
                 # 显示实时进度
                 progress = task_status.get('progress', 0)
                 completed = task_status.get('completed_stocks', 0)
                 total = task_status.get('total_stocks', 0)
                 current = task_status.get('current_stock', 'N/A')
                 
                 st.progress(progress / 100.0 if progress <= 100 else 1.0)
                 st.text(f"进度: {progress}% ({completed}/{total})")
                 st.text(f"当前处理: {current}")
                 
                 # 自动刷新页面以更新进度
                 time.sleep(2)
                 st.rerun()
                 
             else:
                 if st.button("确认开始下载", key="confirm_fund_download"):
                     # 异步启动下载任务
                     import threading
                     
                     def start_download():
                         """在后台线程中启动下载"""
                         try:
                             # 初始化资金下载进度状态
                             st.session_state['fund_download_progress'] = {
                                 'status': 'running',
                                 'progress': 0,
                                 'current_step': '正在启动资金数据下载...',
                                 'downloaded': 0,
                                 'total': 0
                             }
                             
                             result = self.stock_downloader.trigger_fund_data_download(dry_run=False, use_full_market=True)
                             if result:
                                 st.session_state['fund_download_progress']['status'] = 'completed'
                                 st.session_state['fund_download_progress']['progress'] = 100
                                 st.session_state['fund_download_progress']['current_step'] = '资金数据下载完成'
                             else:
                                 st.session_state['fund_download_progress']['status'] = 'error'
                                 st.session_state['fund_download_progress']['current_step'] = '资金数据下载失败'
                         except Exception as e:
                             st.session_state['fund_download_progress']['status'] = 'error'
                             st.session_state['fund_download_progress']['current_step'] = f'错误: {str(e)}'
                     
                     # 启动后台下载
                     download_thread = threading.Thread(target=start_download)
                     download_thread.daemon = True
                     download_thread.start()
                     
                     st.success("资金数据下载已启动，请稍等片刻查看进度...")
                     time.sleep(1)
                     st.rerun()
             
             # 显示资金下载进度（如果有）
             if 'fund_download_progress' in st.session_state:
                 self._render_download_progress('fund')
                 
                 # 如果正在下载，自动刷新页面
                 if st.session_state['fund_download_progress'].get('status') == 'running':
                     time.sleep(1)
                     st.rerun()
                 
         except Exception as e:
             st.error(f"下载资金数据失败: {str(e)}")
             # 显示详细错误信息
             with st.expander("查看详细错误信息"):
                 st.code(str(e))

    def _render_download_progress(self, data_type: str):
        """统一的下载进度显示方法"""
        progress_key = f'{data_type}_download_progress'
        
        if progress_key not in st.session_state:
            return
        
        progress_data = st.session_state[progress_key]
        
        st.write(f"**{data_type.upper()}数据下载进度**")
        
        # 进度条
        progress_value = progress_data.get('progress', 0) / 100.0
        st.progress(progress_value if progress_value <= 1.0 else 1.0)
        
        # 状态信息
        col1, col2, col3 = st.columns(3)
        
        with col1:
            status = progress_data.get('status', 'unknown')
            if status == 'running':
                st.info(f"🔄 进行中: {progress_data.get('progress', 0)}%")
            elif status == 'completed':
                st.success(f"✅ 已完成: {progress_data.get('progress', 0)}%")
            else:
                st.error(f"❌ 失败: {progress_data.get('progress', 0)}%")
        
        with col2:
            downloaded = progress_data.get('downloaded', 0)
            total = progress_data.get('total', 0)
            st.write(f"**已处理**: {downloaded}/{total}")
        
        with col3:
            if st.button("清除进度", key=f"clear_{data_type}_progress"):
                del st.session_state[progress_key]
                st.rerun()
        
        # 当前步骤
        current_step = progress_data.get('current_step', 'N/A')
        st.write(f"**当前步骤**: {current_step}")
        
        # 如果完成或出错，不自动清除，让用户手动清除
         # 这样用户可以看到最终结果

def render_data_management_page():
    """渲染数据管理页面的入口函数"""
    page = DataManagementPage()
    page.render()
