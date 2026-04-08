"""
页面2：报表浏览
左侧选择项目和工作表，右侧展示表格数据
"""
import streamlit as st
import pandas as pd

from db.database import get_all_projects, get_sheets, get_cells

st.set_page_config(page_title="报表浏览", page_icon="📋", layout="wide")
st.title("📋 报表浏览")

# ─── 侧边栏：项目和 Sheet 选择 ──────────────────────────────────────────────────

with st.sidebar:
    projects = get_all_projects()
    if not projects:
        st.warning("暂无项目，请先上传 Excel 文件。")
        st.stop()

    project_options = {p.name: p.id for p in projects}
    selected_project_name = st.selectbox("选择项目", list(project_options.keys()))
    project_id = project_options[selected_project_name]

    sheets = get_sheets(project_id)
    if not sheets:
        st.warning("该项目无工作表数据。")
        st.stop()

    # 按类型过滤
    all_types = list(set(s.sheet_type for s in sheets))
    selected_types = st.multiselect(
        "按类型过滤",
        all_types,
        default=all_types,
    )

    filtered_sheets = [s for s in sheets if s.sheet_type in selected_types]
    sheet_options = {f"{s.name} [{s.sheet_type}]": s.id for s in filtered_sheets}

    if not sheet_options:
        st.info("没有匹配的工作表。")
        st.stop()

    selected_sheet_label = st.selectbox("选择工作表", list(sheet_options.keys()))
    sheet_id = sheet_options[selected_sheet_label]

    # 找到选中的 sheet 对象
    selected_sheet = next((s for s in sheets if s.id == sheet_id), None)

# ─── 主区域：表格展示 ──────────────────────────────────────────────────────────

if selected_sheet:
    st.subheader(f"{selected_sheet.name}")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("报表类型", selected_sheet.sheet_type)
    col2.metric("行数", selected_sheet.row_count)
    col3.metric("列数", selected_sheet.col_count)
    col4.metric("识别状态", "已确认" if selected_sheet.sheet_type_confirmed else "待确认")

    st.divider()

    # 读取单元格数据并还原为 DataFrame
    with st.spinner("加载数据..."):
        cells = get_cells(sheet_id)

    if not cells:
        st.warning("该工作表暂无数据。")
        st.stop()

    # 构建 DataFrame
    max_row = max(c.row for c in cells) + 1
    max_col = max(c.col for c in cells) + 1

    # 限制显示大小（防止超大表格拖慢浏览器）
    display_max_row = min(max_row, 200)
    display_max_col = min(max_col, 60)

    matrix = [[""] * display_max_col for _ in range(display_max_row)]
    for c in cells:
        if c.row < display_max_row and c.col < display_max_col:
            matrix[c.row][c.col] = c.value or ""

    # 生成列名（A, B, C...）
    from openpyxl.utils import get_column_letter
    col_names = [get_column_letter(c + 1) for c in range(display_max_col)]

    df = pd.DataFrame(matrix, columns=col_names)
    df.index = df.index + 1  # 行号从1开始

    # 显示控制
    col_search, col_rows = st.columns([3, 1])
    with col_search:
        search_text = st.text_input("搜索（高亮包含该关键词的行）", "")
    with col_rows:
        show_rows = st.number_input("显示行数", min_value=10, max_value=display_max_row, value=50, step=10)

    df_display = df.head(show_rows)

    # 高亮搜索关键词所在行
    if search_text:
        mask = df_display.apply(
            lambda row: row.astype(str).str.contains(search_text, case=False, na=False).any(),
            axis=1,
        )

        def highlight_row(row):
            return ["background-color: #fff3cd" if mask[row.name] else "" for _ in row]

        styled_df = df_display.style.apply(highlight_row, axis=1)
        st.dataframe(styled_df, use_container_width=True, height=600)
    else:
        st.dataframe(df_display, use_container_width=True, height=600)

    if max_row > display_max_row or max_col > display_max_col:
        st.caption(f"⚠️ 原始表格 {max_row} 行 × {max_col} 列，当前仅展示前 {display_max_row} 行 × {display_max_col} 列")

    # ── 字段映射展示 ──
    if selected_sheet.field_mapping:
        with st.expander("AI 识别的关键字段映射"):
            fm = selected_sheet.field_mapping
            if isinstance(fm, dict):
                for k, v in fm.items():
                    st.markdown(f"- **{k}**: `{v}`")
