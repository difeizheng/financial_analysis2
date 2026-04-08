"""
Streamlit 多页面应用入口
"""
import streamlit as st
from config import APP_TITLE, APP_ICON
from db.database import init_db

# 初始化数据库
init_db()

st.set_page_config(
    page_title=APP_TITLE,
    page_icon=APP_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title(f"{APP_ICON} {APP_TITLE}")

st.markdown("""
欢迎使用**财务报表分析系统**。

请在左侧菜单选择功能：

| 页面 | 功能 |
|------|------|
| 📤 上传与解析 | 上传 Excel 财务报表，AI 智能识别表格结构 |
| 📋 报表浏览 | 浏览解析后的各工作表数据 |
| 📊 仪表盘 | 关键指标卡片与可视化图表 |
| 🔢 参数重算 | 修改关键参数，重新计算财务指标（即将上线）|
| 📈 敏感性分析 | 单因素/多因素敏感性分析（即将上线）|
| 🔄 多项目对比 | 多个项目关键指标并排对比（即将上线）|
| 📄 报告导出 | 导出 PDF/Word/Excel 报告（即将上线）|
""")

st.divider()

# 侧边栏：全局项目选择
with st.sidebar:
    st.header("当前项目")
    from db.database import get_all_projects
    projects = get_all_projects()
    if projects:
        options = {p.name: p.id for p in projects}
        selected = st.selectbox("选择项目", list(options.keys()))
        st.session_state["current_project_id"] = options[selected]
        st.session_state["current_project_name"] = selected
    else:
        st.info("暂无项目，请先上传 Excel 文件。")
        st.session_state["current_project_id"] = None
        st.session_state["current_project_name"] = None
