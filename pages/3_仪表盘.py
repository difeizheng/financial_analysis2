"""
页面3：仪表盘
关键指标卡片 + 可视化图表 + LLM 自然语言查询
"""
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px

from db.database import get_all_projects, get_sheets, get_cells, get_indicators
from engine.calculator import sheet_to_dataframe, recalculate_irr

st.set_page_config(page_title="仪表盘", page_icon="📊", layout="wide")

# ─── 辅助函数（必须在调用前定义）────────────────────────────────────────────────

def _extract_time_series(df: pd.DataFrame, keyword: str) -> tuple[list, list]:
    """从 DataFrame 中提取包含关键词的行的数值序列"""
    for r_idx in range(len(df)):
        row = df.iloc[r_idx]
        label = ""
        for c_idx in range(min(5, len(row))):
            v = row.iloc[c_idx]
            if v and isinstance(v, str) and keyword in v:
                label = v
                break
        if label:
            vals = []
            years = []
            for c_idx in range(len(row)):
                v = row.iloc[c_idx]
                try:
                    num = float(str(v).replace(",", ""))
                    vals.append(num)
                    years.append(c_idx)
                except (ValueError, TypeError):
                    pass
            if len(vals) > 3:
                return years, vals
    return [], []


def _render_income_chart(df: pd.DataFrame, title: str):
    if df.empty:
        st.info("数据为空")
        return
    fig = go.Figure()
    for keyword, color, name in [
        ("营业收入", "#2196F3", "营业收入"),
        ("净利润", "#4CAF50", "净利润"),
        ("营业利润", "#FF9800", "营业利润"),
    ]:
        years, vals = _extract_time_series(df, keyword)
        if vals:
            fig.add_trace(go.Scatter(
                x=list(range(1, len(vals) + 1)),
                y=vals,
                name=name,
                line=dict(color=color),
                mode="lines+markers",
            ))
    if not fig.data:
        st.warning("无法从利润表提取时序数据，请检查报表格式。")
        st.dataframe(df.head(30), use_container_width=True)
        return
    fig.update_layout(
        title=f"{title} - 趋势",
        xaxis_title="运营年度",
        yaxis_title="金额（万元）",
        hovermode="x unified",
        height=400,
    )
    st.plotly_chart(fig, use_container_width=True)


def _render_cashflow_chart(df: pd.DataFrame, title: str):
    if df.empty:
        st.info("数据为空")
        return
    fig = go.Figure()
    for keyword, color, name in [
        ("净现金流", "#2196F3", "净现金流"),
        ("经营活动", "#4CAF50", "经营活动现金流"),
        ("投资活动", "#F44336", "投资活动现金流"),
    ]:
        years, vals = _extract_time_series(df, keyword)
        if vals:
            colors_bar = ["#4CAF50" if v >= 0 else "#F44336" for v in vals]
            fig.add_trace(go.Bar(
                x=list(range(1, len(vals) + 1)),
                y=vals,
                name=name,
                marker_color=colors_bar,
            ))
    if not fig.data:
        st.warning("无法从现金流量表提取数据。")
        st.dataframe(df.head(30), use_container_width=True)
        return
    fig.update_layout(
        title=f"{title}",
        xaxis_title="运营年度",
        yaxis_title="金额（万元）",
        barmode="group",
        height=400,
    )
    st.plotly_chart(fig, use_container_width=True)


def _render_cost_chart(df: pd.DataFrame, title: str):
    if df.empty:
        st.info("数据为空")
        return
    cost_items = []
    cost_labels = ["材料费", "维修费", "人工费", "折旧", "摊销", "财务费用", "管理费用", "抽水电费"]
    for keyword in cost_labels:
        _, vals = _extract_time_series(df, keyword)
        if vals and max(abs(v) for v in vals) > 0:
            first_nonzero = next((v for v in vals if v != 0), None)
            if first_nonzero:
                cost_items.append({"name": keyword, "value": abs(first_nonzero)})
    if cost_items:
        fig = px.pie(
            cost_items,
            values="value",
            names="name",
            title=f"{title} - 成本构成",
            hole=0.4,
        )
        fig.update_layout(height=400)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("无法从成本费用表提取成本构成数据。")
        st.dataframe(df.head(30), use_container_width=True)


def _render_balance_sheet_chart(df: pd.DataFrame, title: str):
    if df.empty:
        st.info("数据为空")
        return
    fig = go.Figure()
    for keyword, color, name in [
        ("资产合计", "#2196F3", "资产总计"),
        ("负债合计", "#F44336", "负债合计"),
        ("所有者权益", "#4CAF50", "所有者权益"),
    ]:
        years, vals = _extract_time_series(df, keyword)
        if vals:
            fig.add_trace(go.Scatter(
                x=list(range(1, len(vals) + 1)),
                y=vals,
                name=name,
                line=dict(color=color),
            ))
    if not fig.data:
        st.warning("无法从资产负债表提取数据。")
        st.dataframe(df.head(30), use_container_width=True)
        return
    fig.update_layout(
        title=f"{title}",
        xaxis_title="运营年度",
        yaxis_title="金额（万元）",
        height=400,
    )
    st.plotly_chart(fig, use_container_width=True)


def _ask_llm_about_project(project_id: int, question: str) -> str:
    from config import LLM_PROVIDER, LLM_API_KEY, LLM_MODEL, LLM_BASE_URL
    inds = get_indicators(project_id)
    ind_text = "\n".join([f"- {i.name}: {i.value} {i.unit}" for i in inds[:20]])
    sheets_info = get_sheets(project_id)
    sheets_text = "\n".join([f"- {s.name}（{s.sheet_type}）" for s in sheets_info])
    context = f"""项目财务报表包含以下工作表：
{sheets_text}

已提取的关键财务指标：
{ind_text}

用户问题：{question}

请基于以上信息回答，如果数据不足请说明。"""
    if not LLM_API_KEY:
        return "未配置 LLM_API_KEY，无法回答。请在 .env 文件中设置。"
    if LLM_PROVIDER == "anthropic":
        import anthropic
        client = anthropic.Anthropic(api_key=LLM_API_KEY)
        msg = client.messages.create(
            model=LLM_MODEL,
            max_tokens=1024,
            system="你是一位专业的财务分析师，请基于提供的财务数据简洁准确地回答问题。",
            messages=[{"role": "user", "content": context}],
        )
        return msg.content[0].text
    else:
        from openai import OpenAI
        kwargs = {"api_key": LLM_API_KEY}
        if LLM_BASE_URL:
            kwargs["base_url"] = LLM_BASE_URL
        client = OpenAI(**kwargs)
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": "你是一位专业的财务分析师。"},
                {"role": "user", "content": context},
            ],
        )
        return resp.choices[0].message.content


# ─── 页面主体 ──────────────────────────────────────────────────────────────────

st.title("📊 财务分析仪表盘")

projects = get_all_projects()
if not projects:
    st.warning("暂无项目，请先前往「上传与解析」页面上传 Excel 文件。")
    st.stop()

project_options = {p.name: p.id for p in projects}
selected_name = st.selectbox("选择项目", list(project_options.keys()))
project_id = project_options[selected_name]

st.divider()

# ─── 关键指标卡片 ──────────────────────────────────────────────────────────────

indicators = get_indicators(project_id)
st.subheader("关键财务指标")

if indicators:
    scalar_inds = [i for i in indicators if i.year is None and i.value is not None]
    if scalar_inds:
        cols = st.columns(min(len(scalar_inds), 4))
        for idx, ind in enumerate(scalar_inds[:8]):
            col = cols[idx % 4]
            val = ind.value
            if ind.unit == "%" or "率" in ind.name or "IRR" in ind.name:
                val_str = f"{val * 100:.2f}%" if abs(val) < 1 else f"{val:.2f}%"
            elif abs(val) > 10000:
                val_str = f"{val/10000:.2f} 亿元"
            elif abs(val) > 100:
                val_str = f"{val:.2f} 万元"
            else:
                val_str = f"{val:.4f}"
            col.metric(ind.name, val_str)
else:
    st.info("暂无关键指标数据，尝试从现金流量表计算...")
    with st.spinner("计算中..."):
        calc_result = recalculate_irr(project_id)
    if "error" not in calc_result:
        cols = st.columns(4)
        cols[0].metric("资本金IRR", f"{calc_result.get('irr', 'N/A')}%")
        cols[1].metric("NPV@8%", f"{calc_result.get('npv_at_8pct', 'N/A'):,.0f} 万元")
        cols[2].metric("静态回收期", f"{calc_result.get('payback_period', 'N/A')} 年")
        cols[3].metric("动态回收期", f"{calc_result.get('dynamic_payback', 'N/A')} 年")
    else:
        st.caption(f"指标计算说明：{calc_result['error']}")

st.divider()

# ─── 图表区 ────────────────────────────────────────────────────────────────────

sheets = get_sheets(project_id)


def find_sheet_by_type(type_keywords: list[str]):
    for s in sheets:
        if s.sheet_type in type_keywords or any(t in s.name for t in type_keywords):
            return s
    return None


tab1, tab2, tab3, tab4 = st.tabs(["收入与利润趋势", "现金流量", "成本结构", "资产负债"])

with tab1:
    income_sheet = find_sheet_by_type(["利润表", "收入税金表"])
    if income_sheet:
        df = sheet_to_dataframe(income_sheet.id)
        _render_income_chart(df, income_sheet.name)
    else:
        st.info("未找到利润表或收入税金表数据。")

with tab2:
    cf_sheet = find_sheet_by_type(["现金流量表"])
    if cf_sheet:
        df = sheet_to_dataframe(cf_sheet.id)
        _render_cashflow_chart(df, cf_sheet.name)
    else:
        st.info("未找到现金流量表数据。")

with tab3:
    cost_sheet = find_sheet_by_type(["成本费用表"])
    if cost_sheet:
        df = sheet_to_dataframe(cost_sheet.id)
        _render_cost_chart(df, cost_sheet.name)
    else:
        st.info("未找到成本费用表数据。")

with tab4:
    bs_sheet = find_sheet_by_type(["资产负债表"])
    if bs_sheet:
        df = sheet_to_dataframe(bs_sheet.id)
        _render_balance_sheet_chart(df, bs_sheet.name)
    else:
        st.info("未找到资产负债表数据。")

st.divider()

# ─── LLM 自然语言查询 ─────────────────────────────────────────────────────────

st.subheader("🤖 AI 智能问答")
st.caption("可以向 AI 提问关于本项目财务数据的问题，例如：「第10年到第20年的利润是多少？」")

user_question = st.text_input("输入问题", placeholder="例如：这个项目的 IRR 是多少？建设期多长？")

if user_question and st.button("提问"):
    with st.spinner("AI 分析中..."):
        try:
            answer = _ask_llm_about_project(project_id, user_question)
            st.markdown(f"**回答：** {answer}")
        except Exception as e:
            st.error(f"AI 查询失败：{e}")
