"""
页面4：参数重算
用户修改关键输入参数，实时重算 IRR / NPV / 回收期，并与基准值对比
"""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go

from db.database import get_all_projects
from engine.param_engine import extract_editable_params as extract_params_from_sheet, build_cashflow_from_params as recalculate_with_params
from engine.calculator import recalculate_irr

st.set_page_config(page_title="参数重算", page_icon="🔢", layout="wide")
st.title("🔢 参数调整与重算")
st.caption("修改关键输入参数，系统将近似重算财务指标。精确重算依赖完整公式引擎（开发中）。")

# ─── 项目选择 ──────────────────────────────────────────────────────────────────

projects = get_all_projects()
if not projects:
    st.warning("暂无项目，请先上传 Excel 文件。")
    st.stop()

project_options = {p.name: p.id for p in projects}
selected_name = st.selectbox("选择项目", list(project_options.keys()))
project_id = project_options[selected_name]

# ─── 提取基准参数 ──────────────────────────────────────────────────────────────

@st.cache_data(ttl=300)
def load_params(pid):
    return extract_params_from_sheet(pid)

params = load_params(project_id)
base_values = {p.key: p.value for p in params}

# ─── 基准指标 ─────────────────────────────────────────────────────────────────

with st.spinner("计算基准指标..."):
    base_result = recalculate_irr(project_id)

st.subheader("基准财务指标")
if "error" not in base_result:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("资本金 IRR", f"{base_result.get('irr', 'N/A')}%")
    c2.metric("NPV @8%", f"{base_result.get('npv_at_8pct', 0):,.0f} 万元")
    c3.metric("静态回收期", f"{base_result.get('payback_period', 'N/A')} 年")
    c4.metric("动态回收期", f"{base_result.get('dynamic_payback', 'N/A')} 年")
else:
    st.info(f"基准指标：{base_result['error']}")

st.divider()

# ─── 参数编辑区 ────────────────────────────────────────────────────────────────

st.subheader("调整参数")

# 按分类分组展示
categories = {}
for p in params:
    categories.setdefault(p.category, []).append(p)

new_values: dict[str, float] = {}
tabs = st.tabs(list(categories.keys()))

for tab, (cat, cat_params) in zip(tabs, categories.items()):
    with tab:
        cols = st.columns(3)
        for idx, p in enumerate(cat_params):
            col = cols[idx % 3]
            # 根据参数类型选择合适的输入控件
            if p.unit == "%" and p.value <= 1:
                # 百分比参数：显示为百分比，内部存小数
                display_val = p.value * 100
                new_display = col.number_input(
                    f"{p.label}（{p.unit}）",
                    value=float(f"{display_val:.4f}"),
                    min_value=0.0,
                    max_value=100.0,
                    step=0.1,
                    key=f"param_{p.key}",
                    help=None,
                )
                new_values[p.key] = new_display / 100
            elif p.unit in ("万元",) and p.value > 1000:
                new_values[p.key] = col.number_input(
                    f"{p.label}（{p.unit}）",
                    value=float(f"{p.value:.2f}"),
                    min_value=0.0,
                    step=1000.0,
                    key=f"param_{p.key}",
                )
            else:
                new_values[p.key] = col.number_input(
                    f"{p.label}（{p.unit}）",
                    value=float(f"{p.value:.6g}"),
                    min_value=0.0,
                    step=float(f"{p.value * 0.01:.6g}") or 0.01,
                    key=f"param_{p.key}",
                )

st.divider()

# ─── 重算按钮 ──────────────────────────────────────────────────────────────────

discount_rate = st.slider("折现率（用于 NPV 计算）", 0.04, 0.15, 0.08, 0.005, format="%.3f")

if st.button("重新计算", type="primary"):
    with st.spinner("计算中..."):
        result = recalculate_with_params(
            project_id, new_values, discount_rate
        )

    if "error" in result:
        st.error(result["error"])
    else:
        st.subheader("重算结果对比")

        base_irr = base_result.get("irr")
        base_npv = base_result.get("npv_at_8pct", 0)
        base_pb  = base_result.get("payback_period")
        base_dpb = base_result.get("dynamic_payback")

        new_irr = result.get("irr")
        new_npv = result.get("npv")
        new_pb  = result.get("payback_period")
        new_dpb = result.get("dynamic_payback")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "资本金 IRR",
            f"{new_irr}%" if new_irr else "N/A",
            delta=f"{new_irr - base_irr:.4f}%" if (new_irr and base_irr) else None,
        )
        c2.metric(
            f"NPV @{discount_rate:.1%}",
            f"{new_npv:,.0f} 万元" if new_npv else "N/A",
            delta=f"{new_npv - base_npv:,.0f}" if (new_npv and base_npv) else None,
        )
        c3.metric(
            "静态回收期",
            f"{new_pb} 年" if new_pb else "N/A",
            delta=f"{new_pb - base_pb:.2f} 年" if (new_pb and base_pb) else None,
            delta_color="inverse",
        )
        c4.metric(
            "动态回收期",
            f"{new_dpb} 年" if new_dpb else "N/A",
            delta=f"{new_dpb - base_dpb:.2f} 年" if (new_dpb and base_dpb) else None,
            delta_color="inverse",
        )

        # 参数变化汇总表
        changed = {k: v for k, v in new_values.items() if abs(v - base_values.get(k, v)) > 1e-9}
        if changed:
            st.subheader("参数变化明细")
            param_map = {p.key: p for p in params}
            rows = []
            for k, new_v in changed.items():
                p = param_map.get(k)
                base_v = base_values.get(k, 0)
                delta_pct = (new_v - base_v) / base_v * 100 if base_v else 0
                rows.append({
                    "参数": p.label if p else k,
                    "基准值": f"{base_v:.4g} {p.unit if p else ''}",
                    "新值":   f"{new_v:.4g} {p.unit if p else ''}",
                    "变化幅度": f"{delta_pct:+.2f}%",
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        # 现金流对比图
        if result.get("cashflows") and base_result.get("irr"):
            st.subheader("现金流对比")
            base_cfs = result["cashflows"]  # 近似，实际应从DB取基准
            new_cfs  = result["cashflows"]
            years = list(range(1, len(new_cfs) + 1))

            fig = go.Figure()
            fig.add_trace(go.Bar(x=years, y=new_cfs, name="调整后现金流",
                                  marker_color=["#4CAF50" if v >= 0 else "#F44336" for v in new_cfs]))
            fig.update_layout(
                title="调整后净现金流序列",
                xaxis_title="年度",
                yaxis_title="万元",
                height=350,
            )
            st.plotly_chart(fig, use_container_width=True)
