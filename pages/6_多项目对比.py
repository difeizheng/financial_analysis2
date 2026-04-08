"""
页面6：多项目对比
多个项目关键指标并排对比 + 雷达图 + 柱状图
"""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px

from db.database import get_all_projects
from analysis.comparison import compare_projects

st.set_page_config(page_title="多项目对比", page_icon="🔄", layout="wide")
st.title("🔄 多项目对比")
st.caption("选择多个项目，对比关键财务指标，识别优劣势。")

# ─── 项目选择 ──────────────────────────────────────────────────────────────────

projects = get_all_projects()
if not projects:
    st.warning("暂无项目，请先上传 Excel 文件。")
    st.stop()
if len(projects) < 2:
    st.info("当前只有 1 个项目，请再上传至少 1 个项目后使用对比功能。")

project_options = {p.name: p.id for p in projects}
selected_names = st.multiselect(
    "选择对比项目（至少 2 个）",
    list(project_options.keys()),
    default=list(project_options.keys())[:min(3, len(project_options))],
)

if len(selected_names) < 1:
    st.info("请至少选择 1 个项目。")
    st.stop()

selected_ids = [project_options[n] for n in selected_names]

if st.button("开始对比", type="primary"):
    with st.spinner("加载并对比项目数据..."):
        result = compare_projects(selected_ids)
    st.session_state["compare_result"] = result

if "compare_result" not in st.session_state:
    st.info("点击「开始对比」加载数据。")
    st.stop()

result = st.session_state["compare_result"]
if "error" in result:
    st.error(result["error"])
    st.stop()

project_names = [p["name"] for p in result["projects"]]
df = result["df"]
metrics = result["metrics"]

st.divider()

# ─── 指标对比表 ────────────────────────────────────────────────────────────────

tab1, tab2, tab3 = st.tabs(["📊 指标对比表", "🕸️ 雷达图", "📉 柱状对比图"])

with tab1:
    st.subheader("关键指标对比")
    if not df.empty:
        # 高亮最优值
        def highlight_best(row):
            styles = [""] * len(row)
            # 找出数值列
            val_cols = [c for c in row.index if c != "指标"]
            vals = []
            for c in val_cols:
                try:
                    vals.append(float(row[c]))
                except (TypeError, ValueError):
                    vals.append(None)

            if all(v is None for v in vals):
                return styles

            valid_vals = [v for v in vals if v is not None]
            if not valid_vals:
                return styles

            # 判断该指标是否越大越好
            ind_name = row["指标"]
            from analysis.comparison import COMPARE_DIMENSIONS
            higher_better = next(
                (hb for _, dn, _, hb in COMPARE_DIMENSIONS if dn == ind_name),
                True
            )
            best_val = max(valid_vals) if higher_better else min(valid_vals)

            for i, (c, v) in enumerate(zip(val_cols, vals)):
                col_idx = list(row.index).index(c)
                if v == best_val:
                    styles[col_idx] = "background-color: #c8e6c9; font-weight: bold"
            return styles

        styled = df.style.apply(highlight_best, axis=1)
        st.dataframe(styled, use_container_width=True, hide_index=True)
    else:
        st.warning("无对比数据。")

with tab2:
    radar_data = result.get("radar_data", {})
    if not radar_data or not radar_data.get("dimensions"):
        st.info("数据不足，无法生成雷达图（需要多个项目有相同指标）。")
    else:
        dims = radar_data["dimensions"]
        fig = go.Figure()
        colors = px.colors.qualitative.Set2

        for i, pname in enumerate(project_names):
            vals = radar_data["projects"].get(pname, [])
            if vals:
                fig.add_trace(go.Scatterpolar(
                    r=vals + [vals[0]],  # 闭合
                    theta=dims + [dims[0]],
                    fill="toself",
                    name=pname,
                    line_color=colors[i % len(colors)],
                    opacity=0.7,
                ))

        fig.update_layout(
            polar=dict(radialaxis=dict(visible=True, range=[0, 1])),
            title="综合能力雷达图（归一化，越大越好）",
            height=500,
        )
        st.plotly_chart(fig, use_container_width=True)
        st.caption("注：所有指标已归一化处理，「越大越好」的指标（如IRR）直接归一化，「越小越好」的指标（如回收期）取反后归一化。")

with tab3:
    # 逐指标柱状对比图
    metric_names = list(metrics.keys())
    selected_metric = st.selectbox("选择指标", metric_names)

    if selected_metric in metrics:
        metric_vals = metrics[selected_metric]
        fig2 = go.Figure()
        colors = px.colors.qualitative.Set2

        for i, pname in enumerate(project_names):
            val = metric_vals.get(pname)
            if val is not None:
                fig2.add_trace(go.Bar(
                    x=[pname],
                    y=[val],
                    name=pname,
                    marker_color=colors[i % len(colors)],
                    text=[f"{val:.4g}"],
                    textposition="outside",
                ))

        fig2.update_layout(
            title=f"{selected_metric} 对比",
            yaxis_title=selected_metric,
            barmode="group",
            height=400,
            showlegend=False,
        )
        st.plotly_chart(fig2, use_container_width=True)
