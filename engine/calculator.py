"""
计算引擎：基于从 Excel 读取的数据，支持关键参数调整后重算关键指标
MVP 阶段：读取现金流量表数据，重算 IRR/NPV/回收期
"""
from __future__ import annotations
import pandas as pd
import numpy as np
from engine.financial_formulas import irr, npv, payback_period, dynamic_payback_period
from db.database import get_cells, get_sheets
from db.models import Sheet


def _get_numeric_series(cells: list, col_idx: int) -> list[float]:
    """从单元格列表中提取指定列的数值序列"""
    values = []
    col_cells = sorted(
        [c for c in cells if c.col == col_idx and c.value],
        key=lambda c: c.row
    )
    for c in col_cells:
        try:
            values.append(float(c.value))
        except (ValueError, TypeError):
            pass
    return values


def sheet_to_dataframe(sheet_id: int) -> pd.DataFrame:
    """将数据库中的 CellData 还原为 DataFrame"""
    cells = get_cells(sheet_id)
    if not cells:
        return pd.DataFrame()

    max_row = max(c.row for c in cells) + 1
    max_col = max(c.col for c in cells) + 1

    matrix = [[None] * max_col for _ in range(max_row)]
    for c in cells:
        matrix[c.row][c.col] = c.value

    return pd.DataFrame(matrix)


def find_cashflow_sheet(project_id: int) -> Sheet | None:
    """查找项目的资本金现金流量表"""
    sheets = get_sheets(project_id)
    for s in sheets:
        if "现金流量" in s.name and "资本金" in s.name:
            return s
        if s.sheet_type in ("现金流量表", "资本金现金流量表"):
            return s
    # 退而求其次：任何现金流量表
    for s in sheets:
        if "现金流量" in s.name or s.sheet_type == "现金流量表":
            return s
    return None


def recalculate_irr(project_id: int, override_params: dict = None) -> dict:
    """
    重算项目 IRR。
    override_params 示例：
    {
        "electricity_price": 0.40,   # 修改电价
        "interest_rate": 0.045,      # 修改贷款利率
    }
    返回 {"irr": 0.0676, "npv": 12345.6, "payback": 18.5}
    """
    sheet = find_cashflow_sheet(project_id)
    if not sheet:
        return {"error": "未找到现金流量表"}

    df = sheet_to_dataframe(sheet.id)
    if df.empty:
        return {"error": "现金流量表数据为空"}

    # 尝试从 DataFrame 中提取净现金流序列
    # 通常净现金流在最后几行，值列从第3列开始
    cashflows = _extract_net_cashflows(df)
    if not cashflows:
        return {"error": "无法提取现金流数据"}

    result = {}
    irr_val = irr(cashflows)
    result["irr"] = round(irr_val * 100, 4) if irr_val is not None else None
    result["npv_at_8pct"] = round(npv(0.08, cashflows), 2)
    result["npv_at_6pct"] = round(npv(0.06, cashflows), 2)
    pb = payback_period(cashflows)
    result["payback_period"] = round(pb, 2) if pb is not None else None
    dpb = dynamic_payback_period(cashflows, 0.08)
    result["dynamic_payback"] = round(dpb, 2) if dpb is not None else None

    return result


def _extract_net_cashflows(df: pd.DataFrame) -> list[float]:
    """
    从现金流量表 DataFrame 中提取净现金流序列。
    策略：找包含"净"或"合计"且数值最多的行。
    """
    cashflows = []

    for r_idx in range(len(df)):
        row = df.iloc[r_idx]
        # 找标签列（前几列是文字）
        label = ""
        for c_idx in range(min(5, len(row))):
            v = row.iloc[c_idx]
            if v and isinstance(v, str):
                label = v
                break

        if not label:
            continue

        keywords = ["净现金流", "净流量", "税后净", "净收益"]
        if any(kw in label for kw in keywords):
            # 提取该行的数值
            vals = []
            for c_idx in range(len(row)):
                v = row.iloc[c_idx]
                try:
                    num = float(str(v).replace(",", ""))
                    vals.append(num)
                except (ValueError, TypeError):
                    pass
            if len(vals) > 5:
                cashflows = vals
                break

    return cashflows


def sensitivity_analysis(
    cashflows: list[float],
    param_name: str,
    base_value: float,
    variations: list[float],
    cashflow_modifier,
) -> list[dict]:
    """
    单因素敏感性分析。
    cashflow_modifier: 函数(cashflows, base_value, new_value) -> new_cashflows
    variations: 变动比例列表，如 [-0.2, -0.1, 0, 0.1, 0.2]
    """
    results = []
    for delta in variations:
        new_value = base_value * (1 + delta)
        new_cf = cashflow_modifier(cashflows, base_value, new_value)
        irr_val = irr(new_cf)
        results.append({
            "param": param_name,
            "variation": delta,
            "new_value": new_value,
            "irr": round(irr_val * 100, 4) if irr_val else None,
            "npv": round(npv(0.08, new_cf), 2),
        })
    return results
