"""
页面1：上传与解析
用户上传 Excel → 解析 → LLM 识别 → 用户确认 → 存库
"""
import streamlit as st
import tempfile
import shutil
from pathlib import Path

from config import UPLOAD_DIR
from parser.excel_reader import ExcelReader
from parser.llm_recognizer import recognize_all_sheets_batch, rule_based_guess
from db.database import (
    create_project, upsert_sheets, bulk_insert_cells,
    upsert_indicators, get_all_projects
)
from parser.llm_recognizer import extract_key_indicators_from_params

st.set_page_config(page_title="上传与解析", page_icon="📤", layout="wide")
st.title("📤 上传与解析")

# ─── 上传文件区 ────────────────────────────────────────────────────────────────

uploaded = st.file_uploader(
    "上传 Excel 财务报表（.xlsx / .xls）",
    type=["xlsx", "xls"],
    help="支持各类财务模型，系统将自动识别报表结构",
)

if uploaded is None:
    st.info("请上传 Excel 文件开始分析。")
    st.stop()

# ─── 项目名称 ──────────────────────────────────────────────────────────────────

col1, col2 = st.columns([2, 1])
with col1:
    project_name = st.text_input(
        "项目名称",
        value=Path(uploaded.name).stem,
        help="可自定义项目名称，用于后续检索和对比",
    )
with col2:
    description = st.text_input("项目描述（可选）", value="")

# ─── 解析按钮 ──────────────────────────────────────────────────────────────────

use_llm = st.checkbox(
    "使用 AI 智能识别报表结构（需配置 API Key）",
    value=True,
    help="AI 识别更准确，但需要网络请求。关闭则使用规则识别。",
)

if st.button("开始解析", type="primary"):
    # 保存文件到磁盘
    save_path = UPLOAD_DIR / uploaded.name
    save_path.write_bytes(uploaded.getvalue())

    with st.spinner("正在读取 Excel 文件..."):
        try:
            reader = ExcelReader(save_path)
            sheet_names = reader.sheet_names
        except Exception as e:
            st.error(f"读取 Excel 失败：{e}")
            st.stop()

    st.success(f"读取成功，共 {len(sheet_names)} 个工作表：{', '.join(sheet_names)}")

    # ── LLM 批量识别 ──
    sheet_recognitions = {}
    if use_llm:
        with st.spinner("AI 正在识别报表结构（可能需要10-30秒）..."):
            try:
                summary_text = reader.get_all_sheets_summary()
                batch_result = recognize_all_sheets_batch(summary_text)
                for item in batch_result:
                    sheet_recognitions[item.get("sheet_name", "")] = item
            except Exception as e:
                st.warning(f"AI 识别失败（{e}），将使用规则识别。")

    # ── 规则补充/降级 ──
    for name in sheet_names:
        if name not in sheet_recognitions:
            sheet_recognitions[name] = {
                "sheet_name": name,
                "sheet_type": rule_based_guess(name),
                "sheet_type_cn": rule_based_guess(name),
                "confidence": 0.5,
                "description": "规则识别",
            }

    # 存入 session_state 供确认
    st.session_state["pending_upload"] = {
        "project_name": project_name,
        "description": description,
        "save_path": str(save_path),
        "original_filename": uploaded.name,
        "sheet_names": sheet_names,
        "sheet_recognitions": sheet_recognitions,
        "reader": reader,
    }

# ─── 用户确认识别结果 ──────────────────────────────────────────────────────────

if "pending_upload" not in st.session_state:
    st.stop()

pending = st.session_state["pending_upload"]
st.divider()
st.subheader("识别结果确认")
st.markdown("请核对 AI 识别的报表类型，如有偏差可手动修改后点击**确认入库**。")

SHEET_TYPE_OPTIONS = [
    "参数输入表", "资金筹措表", "折旧摊销表", "成本费用表",
    "收入税金表", "利润表", "现金流量表", "资产负债表",
    "时间序列", "投资概算", "其他"
]

confirmed_types = {}
for name in pending["sheet_names"]:
    rec = pending["sheet_recognitions"].get(name, {})
    guessed = rec.get("sheet_type", "其他")
    confidence = rec.get("confidence", 0.5)
    description_llm = rec.get("description", "")

    col1, col2, col3 = st.columns([2, 2, 3])
    with col1:
        st.markdown(f"**{name}**")
    with col2:
        options = SHEET_TYPE_OPTIONS
        default_idx = options.index(guessed) if guessed in options else len(options) - 1
        confirmed_types[name] = st.selectbox(
            f"类型",
            options,
            index=default_idx,
            key=f"type_{name}",
            label_visibility="collapsed",
        )
    with col3:
        conf_str = f"置信度 {confidence:.0%}" if confidence < 1 else ""
        st.caption(f"{conf_str}  {description_llm[:60]}")

st.divider()

if st.button("确认入库", type="primary"):
    with st.spinner("正在写入数据库..."):
        # 创建项目
        project = create_project(
            name=pending["project_name"],
            file_path=pending["save_path"],
            original_filename=pending["original_filename"],
            description=pending["description"],
        )

        reader: ExcelReader = pending["reader"]
        param_sheet_data = None

        for name in pending["sheet_names"]:
            try:
                sheet_data = reader.read_sheet(name)
            except Exception as e:
                st.warning(f"读取 '{name}' 失败：{e}")
                continue

            # 保存 sheet 记录
            sheets = upsert_sheets(project.id, [{
                "name": name,
                "sheet_type": confirmed_types[name],
                "confirmed": True,
                "row_count": sheet_data["row_count"],
                "col_count": sheet_data["col_count"],
                "field_mapping": pending["sheet_recognitions"].get(name, {}).get("key_fields", {}),
            }])
            sheet_obj = sheets[0]

            # 写入单元格（批量，限制数量防止过大）
            cells_to_insert = sheet_data["cells"][:50000]  # 最多5万格
            if cells_to_insert:
                bulk_insert_cells(sheet_obj.id, cells_to_insert)

            # 记录参数表数据供后续提取指标
            if confirmed_types[name] == "参数输入表":
                param_sheet_data = sheet_data

        # 提取关键指标
        if param_sheet_data:
            indicators = extract_key_indicators_from_params(param_sheet_data)
            if indicators:
                upsert_indicators(project.id, indicators)

    st.success(f"项目「{pending['project_name']}」已成功入库！")
    st.session_state.pop("pending_upload", None)
    st.session_state["current_project_id"] = project.id
    st.session_state["current_project_name"] = pending["project_name"]
    st.balloons()

    st.markdown("**下一步：** 前往 [报表浏览](/报表浏览) 或 [仪表盘](/仪表盘) 查看分析结果。")

# ─── 已有项目列表 ──────────────────────────────────────────────────────────────

st.divider()
st.subheader("已解析的项目")
projects = get_all_projects()
if projects:
    for p in projects:
        col1, col2, col3 = st.columns([3, 2, 1])
        col1.markdown(f"**{p.name}**")
        col2.caption(str(p.created_at)[:16])
        if col3.button("删除", key=f"del_{p.id}"):
            from db.database import delete_project
            delete_project(p.id)
            st.rerun()
else:
    st.info("暂无项目。")
