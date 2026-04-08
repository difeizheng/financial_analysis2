"""
页面5：敏感性分析
单因素敏感性分析 + 龙卷风图 + 蜘蛛图
"""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px

from db.database import get_all_projects
from engine.param_engine import extract_editable_params as extract_params_from_sheet
from analysis.sensitivity import run_sensitivity, build_tornado_df, DEFAULT_VARIATIONS

st.set_page_config(page_title="敏感性分析", page_icon="📈", layout="wide")
st.title("📈 敏感性分析")
st.caption("分析关键参数变动对 IRR 的影响程度，识别项目最敏感的风险因素。")

# ─── 项目选择 ──────────────────────────────────────────────────────────────────

projects = get_all_projects()
if not projects:
    st.warning("暂无项目，请先上传 Excel 文件。")
    st.stop()

project_options = {p.name: p.id for p in projects}
selected_name = st.selectbox("选择项目", list(project_options.keys()))
project_id = project_options[selected_name]

# ─── 参数选择 ──────────────────────────────────────────────────────────────────

params = extract_params_from_sheet(project_id)
# 对现金流有直接影响的参数（收入类 + 成本类）
CF_KEYS = {"electricity_price", "capacity_price", "utilization_hours", "pump_price", "loan_rate"}
sensitive_params = [p for p in params if p.key in CF_KEYS] or params
all_keys = [p.key for p in sensitive_params]
all_labels = {p.key: f"{p.label}（{p.unit}）" for p in sensitive_params}

col1, col2 = st.columns([2, 1])
with col1:
    selected_keys = st.multiselect(
        "选择分析参数",
        options=all_keys,
        default=all_keys[:5],
        format_func=lambda k: all_labels.get(k, k),
    )
with col2:
    discount_rate = st.slider("折现率", 0.04, 0.15, 0.08, 0.005, format="%.3f")
    variation_range = st.slider("变动范围（±%）", 5, 30, 20, 5) / 100

if not selected_keys:
    st.info("请至少选择一个参数。")
    st.stop()

# 生成变动区间
import numpy as np
variations = sorted(set(
    [round(v, 3) for v in np.linspace(-variation_range, variation_range, 9)]
))

# ─── 运行分析 ──────────────────────────────────────────────────────────────────

if st.button("运行敏感性分析", type="primary"):
    with st.spinner("分析中，请稍候..."):
        result = run_sensitivity(project_id, selected_keys, variations, discount_rate)

    if "error" in result:
        st.error(result["error"])
        st.stop()

    st.session_state["sensitivity_result"] = result
    st.session_state["sensitivity_variations"] = variations

# 从 session_state 读取结果（避免重复计算）
if "sensitivity_result" not in st.session_state:
    st.info("点击「运行敏感性分析」开始计算。")
    st.stop()

result = st.session_state["sensitivity_result"]
variations = st.session_state.get("sensitivity_variations", DEFAULT_VARIATIONS)
base_irr = result["base"]["irr"]
base_npv = result["base"]["npv"]

st.divider()

# ─── 基准指标 ─────────────────────────────────────────────────────────────────

c1, c2 = st.columns(2)
c1.metric("基准 IRR", f"{base_irr}%" if base_irr else "N/A")
c2.metric(f"基准 NPV @{discount_rate:.1%}", f"{base_npv:,.0f} 万元" if base_npv else "N/A")

st.divider()

# ─── 龙卷风图 ─────────────────────────────────────────────────────────────────

tab1, tab2, tab3 = st.tabs(["🌪️ 龙卷风图", "📉 敏感性曲线", "📊 数据明细"])

with tab1:
    tornado_data = result.get("tornado", [])
    if not tornado_data:
        st.warning("无龙卷风图数据。")
    else:
        df_tornado = build_tornado_df(tornado_data, base_irr)

        fig = go.Figure()
        # 负向影响（左侧，红色）
        fig.add_trace(go.Bar(
            y=df_tornado["参数"],
            x=df_tornado["负向影响"],
            orientation="h",
            name="负向影响",
            marker_color="#F44336",
            text=df_tornado["IRR最小值"].apply(lambda v: f"{v:.2f}%"),
            textposition="outside",
        ))
        # 正向影响（右侧，绿色）
        fig.add_trace(go.Bar(
            y=df_tornado["参数"],
            x=df_tornado["正向影响"],
            orientation="h",
            name="正向影响",
            marker_color="#4CAF50",
            text=df_tornado["IRR最大值"].apply(lambda v: f"{v:.2f}%"),
            textposition="outside",
        ))
        # 基准线
        fig.add_vline(x=0, line_dash="dash", line_color="gray", line_width=1)

        fig.update_layout(
            title=f"龙卷风图 — 各参数对 IRR 的影响（基准 IRR = {base_irr}%）",
            xaxis_title="IRR 变动量（百分点）",
            barmode="overlay",
            height=max(300, len(tornado_data) * 50 + 100),
            yaxis=dict(categoryorder="total ascending"),
            legend=dict(orientation="h", y=1.05),
        )
        st.plotly_chart(fig, use_container_width=True)

        # 影响排名表
        st.subheader("参数影响排名")
        rank_df = df_tornado[["参数", "IRR最小值", "IRR最大值", "IRR范围"]].copy()
        rank_df.columns = ["参数", "最低IRR(%)", "最高IRR(%)", "影响范围(pp)"]
        rank_df = rank_df.sort_values("影响范围(pp)", ascending=False)
        st.dataframe(rank_df, use_container_width=True, hide_index=True)

with tab2:
    # 敏感性曲线（蜘蛛图）
    param_map = result.get("param_map", {})
    fig2 = go.Figure()

    for key, rows in result["results"].items():
        label = param_map.get(key, key)
        x_vals = [r["variation"] * 100 for r in rows]
        y_vals = [r["irr"] for r in rows]
        if any(v is not None for v in y_vals):
            fig2.add_trace(go.Scatter(
                x=x_vals,
                y=y_vals,
                mode="lines+markers",
                name=label,
            ))

    if base_irr:
        fig2.add_hline(y=base_irr, line_dash="dash", line_color="gray",
                       annotation_text=f"基准 IRR={base_irr}%")

    fig2.update_layout(
        title="敏感性曲线（参数变动 vs IRR）",
        xaxis_title="参数变动幅度（%）",
        yaxis_title="IRR（%）",
        hovermode="x unified",
        height=450,
    )
    st.plotly_chart(fig2, use_container_width=True)

with tab3:
    # 数据明细表
    param_map = result.get("param_map", {})
    all_rows = []
    for key, rows in result["results"].items():
        label = param_map.get(key, key)
        for r in rows:
            all_rows.append({
                "参数":       label,
                "变动幅度":   r["variation_pct"],
                "IRR(%)":     r["irr"],
                "IRR变动(pp)": r["irr_delta"],
                "NPV(万元)":  r["npv"],
            })
    if all_rows:
        st.dataframe(pd.DataFrame(all_rows), use_container_width=True, hide_index=True)
