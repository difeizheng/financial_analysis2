"""
页面7：报告导出
生成并下载 PDF / Word / Excel 格式的财务分析报告
"""
import streamlit as st

from db.database import get_all_projects
from export.excel_exporter import export_project_to_excel
from export.report_generator import export_project_to_pdf, export_project_to_word

st.set_page_config(page_title="报告导出", page_icon="📄", layout="wide")
st.title("📄 报告导出")
st.caption("选择报告内容和格式，生成并下载财务分析报告。")

# ─── 项目选择 ──────────────────────────────────────────────────────────────────

projects = get_all_projects()
if not projects:
    st.warning("暂无项目，请先前往「上传与解析」页面上传 Excel 文件。")
    st.stop()

project_options = {p.name: p.id for p in projects}
selected_name = st.selectbox("选择项目", list(project_options.keys()))
project_id = project_options[selected_name]

st.divider()

# ─── 报告内容选择 ──────────────────────────────────────────────────────────────

st.subheader("报告内容")
col1, col2 = st.columns(2)
with col1:
    inc_overview   = st.checkbox("项目概览",       value=True)
    inc_indicators = st.checkbox("关键财务指标",   value=True)
    inc_income     = st.checkbox("收入与利润趋势图", value=True)
with col2:
    inc_cashflow   = st.checkbox("现金流量图",     value=True)
    inc_cost       = st.checkbox("成本结构图",     value=True)
    inc_balance    = st.checkbox("资产负债图",     value=True)

inc_sensitivity = st.checkbox(
    "敏感性分析",
    value=False,
    help="需要先在「敏感性分析」页面运行分析，结果会自动读取。",
)

sections = []
if inc_overview:    sections.append("overview")
if inc_indicators:  sections.append("indicators")
if inc_income:      sections.append("income_chart")
if inc_cashflow:    sections.append("cashflow_chart")
if inc_cost:        sections.append("cost_chart")
if inc_balance:     sections.append("balance_chart")
if inc_sensitivity: sections.append("sensitivity")

sensitivity_result = None
if inc_sensitivity:
    sensitivity_result = st.session_state.get("sensitivity_result")
    if not sensitivity_result:
        st.warning("未找到敏感性分析结果，请先在「敏感性分析」页面运行分析，再返回此页生成报告。")

st.divider()

# ─── 导出格式与生成 ────────────────────────────────────────────────────────────

st.subheader("导出格式")
format_option = st.radio("选择格式", ["PDF", "Word (.docx)", "Excel (.xlsx)"], horizontal=True)

if st.button("生成报告", type="primary"):
    if not sections:
        st.warning("请至少勾选一项报告内容。")
        st.stop()

    with st.spinner("正在生成报告，请稍候..."):
        try:
            if format_option == "PDF":
                data = export_project_to_pdf(project_id, sections, sensitivity_result)
                filename = f"{selected_name}_财务分析报告.pdf"
                mime = "application/pdf"
            elif format_option.startswith("Word"):
                data = export_project_to_word(project_id, sections, sensitivity_result)
                filename = f"{selected_name}_财务分析报告.docx"
                mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            else:
                data = export_project_to_excel(project_id)
                filename = f"{selected_name}_财务分析报告.xlsx"
                mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

            st.session_state["report_data"]     = data
            st.session_state["report_filename"] = filename
            st.session_state["report_mime"]     = mime
            st.success(f"报告已生成：{filename}")
        except Exception as e:
            st.error(f"报告生成失败：{e}")

# ─── 下载按钮（持久化，避免重新生成）─────────────────────────────────────────

if "report_data" in st.session_state:
    st.download_button(
        label=f"⬇️ 下载 {st.session_state['report_filename']}",
        data=st.session_state["report_data"],
        file_name=st.session_state["report_filename"],
        mime=st.session_state["report_mime"],
        type="primary",
    )
