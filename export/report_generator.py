"""
报告生成引擎：将项目分析结果导出为 PDF 或 Word 格式
"""
from __future__ import annotations
import io
import os
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import plotly.express as px

from db.database import get_project, get_sheets, get_indicators
from engine.calculator import recalculate_irr, sheet_to_dataframe

# ─── 中文字体注册（PDF 用）────────────────────────────────────────────────────

_FONT_REGISTERED = False
_CHINESE_FONT = "Helvetica"  # fallback


def _register_chinese_font():
    global _FONT_REGISTERED, _CHINESE_FONT
    if _FONT_REGISTERED:
        return
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        font_paths = [
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simsun.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/MSYH.TTC",
        ]
        for fp in font_paths:
            if os.path.exists(fp):
                pdfmetrics.registerFont(TTFont("ChineseFont", fp))
                _CHINESE_FONT = "ChineseFont"
                break
    except Exception:
        pass
    _FONT_REGISTERED = True


# ─── 图表辅助函数 ─────────────────────────────────────────────────────────────

def _extract_time_series(df: pd.DataFrame, keyword: str) -> tuple[list, list]:
    """从 DataFrame 中提取包含关键词的行的数值序列（复用自仪表盘）"""
    for r_idx in range(len(df)):
        row = df.iloc[r_idx]
        label = ""
        for c_idx in range(min(5, len(row))):
            v = row.iloc[c_idx]
            if v and isinstance(v, str) and keyword in v:
                label = v
                break
        if label:
            vals, years = [], []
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


def _fig_to_png(fig: go.Figure, width: int = 900, height: int = 400) -> bytes | None:
    """Plotly 图表转 PNG bytes（需要 kaleido）"""
    try:
        fig.update_layout(font=dict(family="Microsoft YaHei, SimHei, Arial"))
        return fig.to_image(format="png", width=width, height=height)
    except Exception:
        return None


def _build_income_chart(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    fig = go.Figure()
    for keyword, color, name in [
        ("营业收入", "#2196F3", "营业收入"),
        ("净利润",   "#4CAF50", "净利润"),
        ("营业利润", "#FF9800", "营业利润"),
    ]:
        _, vals = _extract_time_series(df, keyword)
        if vals:
            fig.add_trace(go.Scatter(
                x=list(range(1, len(vals) + 1)), y=vals,
                name=name, line=dict(color=color), mode="lines+markers",
            ))
    if not fig.data:
        return None
    fig.update_layout(title="收入与利润趋势", xaxis_title="运营年度",
                      yaxis_title="金额（万元）", hovermode="x unified", height=400)
    return fig


def _build_cashflow_chart(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    fig = go.Figure()
    for keyword, color, name in [
        ("净现金流", "#2196F3", "净现金流"),
        ("经营活动", "#4CAF50", "经营活动现金流"),
        ("投资活动", "#F44336", "投资活动现金流"),
    ]:
        _, vals = _extract_time_series(df, keyword)
        if vals:
            bar_colors = ["#4CAF50" if v >= 0 else "#F44336" for v in vals]
            fig.add_trace(go.Bar(
                x=list(range(1, len(vals) + 1)), y=vals,
                name=name, marker_color=bar_colors,
            ))
    if not fig.data:
        return None
    fig.update_layout(title="现金流量", xaxis_title="运营年度",
                      yaxis_title="金额（万元）", barmode="group", height=400)
    return fig


def _build_cost_chart(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    cost_labels = ["材料费", "维修费", "人工费", "折旧", "摊销", "财务费用", "管理费用", "抽水电费"]
    cost_items = []
    for keyword in cost_labels:
        _, vals = _extract_time_series(df, keyword)
        if vals and max(abs(v) for v in vals) > 0:
            first_nonzero = next((v for v in vals if v != 0), None)
            if first_nonzero:
                cost_items.append({"name": keyword, "value": abs(first_nonzero)})
    if not cost_items:
        return None
    fig = px.pie(cost_items, values="value", names="name", title="成本构成", hole=0.4)
    fig.update_layout(height=400)
    return fig


def _build_balance_chart(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    fig = go.Figure()
    for keyword, color, name in [
        ("资产合计",   "#2196F3", "资产总计"),
        ("负债合计",   "#F44336", "负债合计"),
        ("所有者权益", "#4CAF50", "所有者权益"),
    ]:
        _, vals = _extract_time_series(df, keyword)
        if vals:
            fig.add_trace(go.Scatter(
                x=list(range(1, len(vals) + 1)), y=vals,
                name=name, line=dict(color=color),
            ))
    if not fig.data:
        return None
    fig.update_layout(title="资产负债趋势", xaxis_title="运营年度",
                      yaxis_title="金额（万元）", height=400)
    return fig


def _build_tornado_chart(tornado_data: list[dict], base_irr: float) -> go.Figure | None:
    if not tornado_data:
        return None
    params = [d["param"] for d in tornado_data]
    neg = [d["irr_min"] - base_irr for d in tornado_data]
    pos = [d["irr_max"] - base_irr for d in tornado_data]
    fig = go.Figure()
    fig.add_trace(go.Bar(y=params, x=neg, orientation="h", name="负向影响",
                         marker_color="#F44336"))
    fig.add_trace(go.Bar(y=params, x=pos, orientation="h", name="正向影响",
                         marker_color="#4CAF50"))
    fig.add_vline(x=0, line_dash="dash", line_color="gray", line_width=1)
    fig.update_layout(
        title=f"龙卷风图（基准 IRR = {base_irr}%）",
        xaxis_title="IRR 变动量（百分点）",
        barmode="overlay",
        height=max(300, len(tornado_data) * 50 + 100),
        yaxis=dict(categoryorder="total ascending"),
    )
    return fig


# ─── 数据收集 ─────────────────────────────────────────────────────────────────

def _collect_report_data(project_id: int) -> dict:
    """收集报告所需的所有数据"""
    proj = get_project(project_id)
    calc = recalculate_irr(project_id)
    indicators = get_indicators(project_id)
    sheets = get_sheets(project_id)

    def find_sheet(keywords: list[str]):
        for s in sheets:
            if s.sheet_type in keywords or any(t in s.name for t in keywords):
                return s
        return None

    sheet_dfs = {}
    for key, kws in [
        ("income",   ["利润表", "收入税金表"]),
        ("cashflow", ["现金流量表"]),
        ("cost",     ["成本费用表"]),
        ("balance",  ["资产负债表"]),
    ]:
        s = find_sheet(kws)
        sheet_dfs[key] = (s.name if s else "", sheet_to_dataframe(s.id) if s else pd.DataFrame())

    return {"project": proj, "calc": calc, "indicators": indicators,
            "sheets": sheets, "sheet_dfs": sheet_dfs}


# ─── PDF 导出 ─────────────────────────────────────────────────────────────────

def export_project_to_pdf(
    project_id: int,
    sections: list[str],
    sensitivity_result: dict | None = None,
) -> bytes:
    """
    生成 PDF 报告，返回 bytes 供 st.download_button 使用。
    sections 可选值：overview, indicators, income_chart, cashflow_chart,
                     cost_chart, balance_chart, sensitivity
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak,
    )

    _register_chinese_font()
    data = _collect_report_data(project_id)
    proj = data["project"]
    calc = data["calc"]
    indicators = data["indicators"]
    sheet_dfs = data["sheet_dfs"]

    output = io.BytesIO()
    doc = SimpleDocTemplate(
        output, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
    )

    styles = getSampleStyleSheet()
    cf = _CHINESE_FONT
    style_title   = ParagraphStyle("title",   fontName=cf, fontSize=20, spaceAfter=12,
                                   alignment=1, textColor=colors.HexColor("#1565C0"))
    style_h1      = ParagraphStyle("h1",      fontName=cf, fontSize=14, spaceAfter=8,
                                   spaceBefore=16, textColor=colors.HexColor("#1976D2"))
    style_body    = ParagraphStyle("body",    fontName=cf, fontSize=10, spaceAfter=6)
    style_caption = ParagraphStyle("caption", fontName=cf, fontSize=9, spaceAfter=4,
                                   textColor=colors.grey)

    story = []
    page_w = A4[0] - 4 * cm  # usable width

    # ── 标题页 ──
    story.append(Spacer(1, 3 * cm))
    story.append(Paragraph(f"财务分析报告", style_title))
    story.append(Paragraph(proj.name if proj else "", style_title))
    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}", style_caption))
    story.append(PageBreak())

    # ── 项目概览 ──
    if "overview" in sections and proj:
        story.append(Paragraph("项目概览", style_h1))
        info_data = [
            ["项目名称", proj.name or ""],
            ["原始文件", proj.original_filename or ""],
            ["导入时间", str(proj.created_at)[:16]],
            ["项目描述", proj.description or ""],
        ]
        t = Table(info_data, colWidths=[4 * cm, page_w - 4 * cm])
        t.setStyle(TableStyle([
            ("FONTNAME",    (0, 0), (-1, -1), cf),
            ("FONTSIZE",    (0, 0), (-1, -1), 10),
            ("BACKGROUND",  (0, 0), (0, -1), colors.HexColor("#E3F2FD")),
            ("FONTNAME",    (0, 0), (0, -1), cf),
            ("FONTSIZE",    (0, 0), (0, -1), 10),
            ("GRID",        (0, 0), (-1, -1), 0.5, colors.lightgrey),
            ("VALIGN",      (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING",  (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.5 * cm))

        # 计算结果摘要
        if "error" not in calc:
            kpi_data = [["指标", "数值"]]
            kpi_data += [
                ["资本金 IRR",  f"{calc.get('irr', 'N/A')}%"],
                ["NPV @8%",     f"{calc.get('npv_at_8pct', 'N/A'):,.0f} 万元" if calc.get("npv_at_8pct") else "N/A"],
                ["静态回收期",  f"{calc.get('payback_period', 'N/A')} 年"],
                ["动态回收期",  f"{calc.get('dynamic_payback', 'N/A')} 年"],
            ]
            kt = Table(kpi_data, colWidths=[5 * cm, page_w - 5 * cm])
            kt.setStyle(TableStyle([
                ("FONTNAME",   (0, 0), (-1, -1), cf),
                ("FONTSIZE",   (0, 0), (-1, -1), 10),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1976D2")),
                ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
                ("GRID",       (0, 0), (-1, -1), 0.5, colors.lightgrey),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(kt)

    # ── 关键财务指标 ──
    if "indicators" in sections and indicators:
        story.append(Paragraph("关键财务指标", style_h1))
        ind_data = [["指标名称", "数值", "单位", "分类"]]
        for ind in indicators:
            val_str = f"{ind.value:.4f}" if ind.value is not None else ""
            ind_data.append([ind.name or "", val_str, ind.unit or "", ind.category or ""])
        it = Table(ind_data, colWidths=[5 * cm, 3 * cm, 2.5 * cm, page_w - 10.5 * cm])
        it.setStyle(TableStyle([
            ("FONTNAME",   (0, 0), (-1, -1), cf),
            ("FONTSIZE",   (0, 0), (-1, -1), 9),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1976D2")),
            ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F5F5")]),
            ("GRID",       (0, 0), (-1, -1), 0.5, colors.lightgrey),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(it)

    # ── 图表章节 ──
    chart_sections = [
        ("income_chart",   "income",   "收入与利润趋势",  _build_income_chart),
        ("cashflow_chart", "cashflow", "现金流量",        _build_cashflow_chart),
        ("cost_chart",     "cost",     "成本结构",        _build_cost_chart),
        ("balance_chart",  "balance",  "资产负债趋势",    _build_balance_chart),
    ]
    for sec_key, df_key, title, builder in chart_sections:
        if sec_key not in sections:
            continue
        _, df = sheet_dfs.get(df_key, ("", pd.DataFrame()))
        if df.empty:
            continue
        fig = builder(df)
        if fig is None:
            continue
        png = _fig_to_png(fig)
        if png:
            story.append(Paragraph(title, style_h1))
            img_h = page_w * 400 / 900
            story.append(Image(io.BytesIO(png), width=page_w, height=img_h))
        else:
            story.append(Paragraph(title, style_h1))
            story.append(Paragraph("[图表生成失败，请确认已安装 kaleido]", style_caption))

    # ── 敏感性分析 ──
    if "sensitivity" in sections and sensitivity_result:
        story.append(Paragraph("敏感性分析", style_h1))
        base_irr = sensitivity_result.get("base", {}).get("irr")
        tornado_data = sensitivity_result.get("tornado", [])
        fig_t = _build_tornado_chart(tornado_data, base_irr) if tornado_data else None
        if fig_t:
            png = _fig_to_png(fig_t, height=max(300, len(tornado_data) * 50 + 100))
            if png:
                img_h = page_w * max(300, len(tornado_data) * 50 + 100) / 900
                story.append(Image(io.BytesIO(png), width=page_w, height=img_h))

        # 影响排名表
        if tornado_data:
            story.append(Spacer(1, 0.3 * cm))
            story.append(Paragraph("参数影响排名", style_body))
            rank_data = [["参数", "最低IRR(%)", "最高IRR(%)", "影响范围(pp)"]]
            for d in sorted(tornado_data, key=lambda x: x.get("irr_range", 0), reverse=True):
                rank_data.append([
                    d.get("param", ""),
                    f"{d.get('irr_min', 0):.2f}",
                    f"{d.get('irr_max', 0):.2f}",
                    f"{d.get('irr_range', 0):.2f}",
                ])
            rt = Table(rank_data, colWidths=[5 * cm, 3 * cm, 3 * cm, page_w - 11 * cm])
            rt.setStyle(TableStyle([
                ("FONTNAME",   (0, 0), (-1, -1), cf),
                ("FONTSIZE",   (0, 0), (-1, -1), 9),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1976D2")),
                ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
                ("GRID",       (0, 0), (-1, -1), 0.5, colors.lightgrey),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            story.append(rt)

    doc.build(story)
    return output.getvalue()


# ─── Word 导出 ────────────────────────────────────────────────────────────────

def export_project_to_word(
    project_id: int,
    sections: list[str],
    sensitivity_result: dict | None = None,
) -> bytes:
    """
    生成 Word (.docx) 报告，返回 bytes 供 st.download_button 使用。
    sections 同 export_project_to_pdf。
    """
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor, Cm
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    data = _collect_report_data(project_id)
    proj = data["project"]
    calc = data["calc"]
    indicators = data["indicators"]
    sheet_dfs = data["sheet_dfs"]

    doc = Document()

    # 页边距
    for section in doc.sections:
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(2.5)
        section.top_margin = Cm(2.5)
        section.bottom_margin = Cm(2.5)

    def set_cell_bg(cell, hex_color: str):
        tc = cell._tc
        tcPr = tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_color)
        tcPr.append(shd)

    # ── 标题 ──
    title_p = doc.add_heading("财务分析报告", level=0)
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if proj:
        sub_p = doc.add_heading(proj.name, level=1)
        sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
    doc.add_page_break()

    # ── 项目概览 ──
    if "overview" in sections and proj:
        doc.add_heading("项目概览", level=1)
        info_rows = [
            ("项目名称", proj.name or ""),
            ("原始文件", proj.original_filename or ""),
            ("导入时间", str(proj.created_at)[:16]),
            ("项目描述", proj.description or ""),
        ]
        t = doc.add_table(rows=len(info_rows), cols=2)
        t.style = "Table Grid"
        for i, (label, val) in enumerate(info_rows):
            t.cell(i, 0).text = label
            t.cell(i, 1).text = val
            set_cell_bg(t.cell(i, 0), "E3F2FD")
            for para in t.cell(i, 0).paragraphs:
                for run in para.runs:
                    run.bold = True

        if "error" not in calc:
            doc.add_paragraph()
            doc.add_heading("核心财务指标", level=2)
            kpi_rows = [
                ("资本金 IRR",  f"{calc.get('irr', 'N/A')}%"),
                ("NPV @8%",     f"{calc.get('npv_at_8pct', 'N/A'):,.0f} 万元" if calc.get("npv_at_8pct") else "N/A"),
                ("静态回收期",  f"{calc.get('payback_period', 'N/A')} 年"),
                ("动态回收期",  f"{calc.get('dynamic_payback', 'N/A')} 年"),
            ]
            kt = doc.add_table(rows=len(kpi_rows) + 1, cols=2)
            kt.style = "Table Grid"
            for j, hdr in enumerate(["指标", "数值"]):
                kt.cell(0, j).text = hdr
                set_cell_bg(kt.cell(0, j), "1976D2")
                for para in kt.cell(0, j).paragraphs:
                    for run in para.runs:
                        run.bold = True
                        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            for i, (label, val) in enumerate(kpi_rows, start=1):
                kt.cell(i, 0).text = label
                kt.cell(i, 1).text = val

    # ── 关键财务指标 ──
    if "indicators" in sections and indicators:
        doc.add_heading("关键财务指标", level=1)
        it = doc.add_table(rows=len(indicators) + 1, cols=4)
        it.style = "Table Grid"
        for j, hdr in enumerate(["指标名称", "数值", "单位", "分类"]):
            it.cell(0, j).text = hdr
            set_cell_bg(it.cell(0, j), "1976D2")
            for para in it.cell(0, j).paragraphs:
                for run in para.runs:
                    run.bold = True
                    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        for i, ind in enumerate(indicators, start=1):
            val_str = f"{ind.value:.4f}" if ind.value is not None else ""
            it.cell(i, 0).text = ind.name or ""
            it.cell(i, 1).text = val_str
            it.cell(i, 2).text = ind.unit or ""
            it.cell(i, 3).text = ind.category or ""

    # ── 图表章节 ──
    chart_sections = [
        ("income_chart",   "income",   "收入与利润趋势",  _build_income_chart),
        ("cashflow_chart", "cashflow", "现金流量",        _build_cashflow_chart),
        ("cost_chart",     "cost",     "成本结构",        _build_cost_chart),
        ("balance_chart",  "balance",  "资产负债趋势",    _build_balance_chart),
    ]
    for sec_key, df_key, title, builder in chart_sections:
        if sec_key not in sections:
            continue
        _, df = sheet_dfs.get(df_key, ("", pd.DataFrame()))
        if df.empty:
            continue
        fig = builder(df)
        if fig is None:
            continue
        png = _fig_to_png(fig)
        doc.add_heading(title, level=1)
        if png:
            doc.add_picture(io.BytesIO(png), width=Inches(6.0))
        else:
            doc.add_paragraph("[图表生成失败，请确认已安装 kaleido]")

    # ── 敏感性分析 ──
    if "sensitivity" in sections and sensitivity_result:
        doc.add_heading("敏感性分析", level=1)
        base_irr = sensitivity_result.get("base", {}).get("irr")
        tornado_data = sensitivity_result.get("tornado", [])
        fig_t = _build_tornado_chart(tornado_data, base_irr) if tornado_data else None
        if fig_t:
            png = _fig_to_png(fig_t, height=max(300, len(tornado_data) * 50 + 100))
            if png:
                doc.add_picture(io.BytesIO(png), width=Inches(6.0))

        if tornado_data:
            doc.add_heading("参数影响排名", level=2)
            rt = doc.add_table(rows=len(tornado_data) + 1, cols=4)
            rt.style = "Table Grid"
            for j, hdr in enumerate(["参数", "最低IRR(%)", "最高IRR(%)", "影响范围(pp)"]):
                rt.cell(0, j).text = hdr
                set_cell_bg(rt.cell(0, j), "1976D2")
                for para in rt.cell(0, j).paragraphs:
                    for run in para.runs:
                        run.bold = True
                        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            for i, d in enumerate(
                sorted(tornado_data, key=lambda x: x.get("irr_range", 0), reverse=True),
                start=1,
            ):
                rt.cell(i, 0).text = d.get("param", "")
                rt.cell(i, 1).text = f"{d.get('irr_min', 0):.2f}"
                rt.cell(i, 2).text = f"{d.get('irr_max', 0):.2f}"
                rt.cell(i, 3).text = f"{d.get('irr_range', 0):.2f}"

    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()
