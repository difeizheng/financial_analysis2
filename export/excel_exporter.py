"""
Excel 导出引擎：将项目分析结果导出为格式化的 Excel 文件
"""
from __future__ import annotations
import io
from datetime import datetime
import pandas as pd
import xlsxwriter

from db.database import get_project, get_sheets, get_indicators
from engine.calculator import recalculate_irr, sheet_to_dataframe


def export_project_to_excel(project_id: int) -> bytes:
    """
    将项目数据导出为 Excel，包含：
    - 封面（项目信息 + 关键指标）
    - 各工作表数据（原始数据）
    - 关键指标汇总
    返回 bytes，供 Streamlit 下载。
    """
    output = io.BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})

    # ── 样式定义 ──
    fmt_title   = workbook.add_format({"bold": True, "font_size": 16, "align": "center", "valign": "vcenter", "bg_color": "#1565C0", "font_color": "white"})
    fmt_header  = workbook.add_format({"bold": True, "font_size": 11, "bg_color": "#1976D2", "font_color": "white", "border": 1, "align": "center"})
    fmt_label   = workbook.add_format({"bold": True, "font_size": 10, "bg_color": "#E3F2FD", "border": 1})
    fmt_value   = workbook.add_format({"font_size": 10, "border": 1, "num_format": "#,##0.00"})
    fmt_value_s = workbook.add_format({"font_size": 10, "border": 1})
    fmt_section = workbook.add_format({"bold": True, "font_size": 12, "bg_color": "#BBDEFB", "border": 1})

    proj = get_project(project_id)
    if not proj:
        workbook.close()
        return output.getvalue()

    # ── Sheet 1: 封面 ──
    ws_cover = workbook.add_worksheet("封面")
    ws_cover.set_column("A:A", 5)
    ws_cover.set_column("B:B", 25)
    ws_cover.set_column("C:C", 30)
    ws_cover.set_column("D:D", 20)

    ws_cover.merge_range("B2:D2", f"财务分析报告 — {proj.name}", fmt_title)
    ws_cover.set_row(1, 40)

    info_rows = [
        ("项目名称", proj.name),
        ("原始文件", proj.original_filename or ""),
        ("导入时间", str(proj.created_at)[:16]),
        ("导出时间", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("项目描述", proj.description or ""),
    ]
    for i, (label, val) in enumerate(info_rows, start=4):
        ws_cover.write(i, 1, label, fmt_label)
        ws_cover.write(i, 2, val, fmt_value_s)

    # 关键指标
    ws_cover.write(10, 1, "关键财务指标", fmt_section)
    calc = recalculate_irr(project_id)
    kpi_rows = [
        ("资本金 IRR",  f"{calc.get('irr', 'N/A')}%"),
        ("NPV @8%",     f"{calc.get('npv_at_8pct', 'N/A'):,.0f} 万元" if calc.get("npv_at_8pct") else "N/A"),
        ("静态回收期",  f"{calc.get('payback_period', 'N/A')} 年"),
        ("动态回收期",  f"{calc.get('dynamic_payback', 'N/A')} 年"),
    ]
    for i, (label, val) in enumerate(kpi_rows, start=11):
        ws_cover.write(i, 1, label, fmt_label)
        ws_cover.write(i, 2, val, fmt_value_s)

    # ── Sheet 2: 关键指标汇总 ──
    inds = get_indicators(project_id)
    if inds:
        ws_kpi = workbook.add_worksheet("关键指标")
        ws_kpi.set_column("A:A", 5)
        ws_kpi.set_column("B:B", 25)
        ws_kpi.set_column("C:C", 20)
        ws_kpi.set_column("D:D", 15)
        ws_kpi.set_column("E:E", 15)

        ws_kpi.write(0, 1, "指标名称", fmt_header)
        ws_kpi.write(0, 2, "数值",     fmt_header)
        ws_kpi.write(0, 3, "单位",     fmt_header)
        ws_kpi.write(0, 4, "分类",     fmt_header)

        for i, ind in enumerate(inds, start=1):
            ws_kpi.write(i, 1, ind.name,     fmt_value_s)
            ws_kpi.write(i, 2, ind.value,    fmt_value)
            ws_kpi.write(i, 3, ind.unit,     fmt_value_s)
            ws_kpi.write(i, 4, ind.category, fmt_value_s)

    # ── Sheet 3+: 各工作表原始数据 ──
    sheets = get_sheets(project_id)
    for sheet in sheets[:10]:  # 最多导出10个sheet
        safe_name = sheet.name[:31]  # Excel sheet名最长31字符
        ws = workbook.add_worksheet(safe_name)

        df = sheet_to_dataframe(sheet.id)
        if df.empty:
            continue

        # 写表头
        ws.write(0, 0, f"工作表：{sheet.name}  类型：{sheet.sheet_type}", fmt_section)

        # 写数据（最多200行×50列）
        max_r = min(len(df), 200)
        max_c = min(len(df.columns), 50)
        for r in range(max_r):
            for c in range(max_c):
                val = df.iloc[r, c]
                if val is None or val == "":
                    continue
                try:
                    ws.write(r + 2, c, float(str(val).replace(",", "")), fmt_value)
                except (ValueError, TypeError):
                    ws.write(r + 2, c, str(val) if val else "", fmt_value_s)

    workbook.close()
    return output.getvalue()


def export_comparison_to_excel(compare_result: dict) -> bytes:
    """将多项目对比结果导出为 Excel"""
    output = io.BytesIO()
    df = compare_result.get("df", pd.DataFrame())
    if df.empty:
        return output.getvalue()

    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name="多项目对比", index=False)
        workbook = writer.book
        worksheet = writer.sheets["多项目对比"]
        header_fmt = workbook.add_format({"bold": True, "bg_color": "#1976D2", "font_color": "white"})
        for col_num, col_name in enumerate(df.columns):
            worksheet.write(0, col_num, col_name, header_fmt)
            worksheet.set_column(col_num, col_num, max(15, len(str(col_name)) + 5))

    return output.getvalue()
