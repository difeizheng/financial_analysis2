"""
参数提取引擎：从参数输入表中提取可编辑参数，支持修改后重算现金流
"""
from __future__ import annotations
from dataclasses import dataclass
from db.database import get_sheets, get_cells
from engine.financial_formulas import irr, npv, payback_period, dynamic_payback_period


@dataclass
class EditableParam:
    key: str
    label: str
    value: float
    unit: str
    category: str
    row: int = 0
    col: int = 8
    min_val: float = 0.0
    max_val: float = 1e9
    step: float = 0.01
    fmt: str = "%.4f"


PARAM_RULES = [
    ("上网电价",     "electricity_price",  "上网电价",     "元/kWh", "收入", 0.1,  2.0,  0.01,  "%.4f"),
    ("容量电价",     "capacity_price",     "容量电价",     "元/kW",  "收入", 100,  2000, 10,    "%.2f"),
    ("长期贷款利率", "loan_rate",          "长期贷款利率", "%",      "融资", 0.01, 0.15, 0.001, "%.4f"),
    ("资本金比例",   "equity_ratio",       "资本金比例",   "%",      "融资", 0.1,  0.5,  0.01,  "%.4f"),
    ("运营期",       "operation_period",   "运营期",       "年",     "工程", 20,   50,   1,     "%.0f"),
    ("年利用小时数", "utilization_hours",  "年利用小时数", "h",      "生产", 500,  3000, 10,    "%.0f"),
    ("抽水电价",     "pump_price",         "抽水电价",     "元/kWh", "成本", 0.05, 1.0,  0.01,  "%.4f"),
    ("分红比例",     "dividend_ratio",     "分红比例",     "%",      "融资", 0.1,  1.0,  0.05,  "%.4f"),
    ("固定资产折旧年限", "depreciation_life", "折旧年限",  "年",     "成本", 10,   40,   1,     "%.0f"),
]


def extract_editable_params(project_id: int) -> list[EditableParam]:
    sheets = get_sheets(project_id)
    param_sheet = next(
        (s for s in sheets if s.sheet_type == "参数输入表" or "参数" in s.name), None
    )
    if not param_sheet:
        return []

    cells = get_cells(param_sheet.id)
    cell_map = {(c.row, c.col): c.value for c in cells}

    params, seen = [], set()
    for c in cells:
        val_str = c.value or ""
        if not isinstance(val_str, str):
            continue
        for (keyword, key, label, unit, category, mn, mx, step, fmt) in PARAM_RULES:
            if keyword in val_str and key not in seen:
                raw = cell_map.get((c.row, 8), "")
                try:
                    num = float(str(raw).replace(",", ""))
                    params.append(EditableParam(
                        key=key, label=label, value=num,
                        unit=unit, category=category,
                        row=c.row, col=8,
                        min_val=mn, max_val=mx, step=step, fmt=fmt,
                    ))
                    seen.add(key)
                except (ValueError, TypeError):
                    pass
                break
    return params


def build_cashflow_from_params(
    project_id: int,
    overrides: dict[str, float],
    discount_rate: float = 0.08,
) -> dict:
    """
    基于修改后的参数重算关键指标。
    收入类参数变动 → 正向现金流等比缩放
    成本类参数变动 → 负向现金流等比缩放
    """
    from engine.calculator import find_cashflow_sheet, sheet_to_dataframe, _extract_net_cashflows

    base_params = {p.key: p.value for p in extract_editable_params(project_id)}

    cf_sheet = find_cashflow_sheet(project_id)
    if not cf_sheet:
        return {"error": "未找到现金流量表"}

    df = sheet_to_dataframe(cf_sheet.id)
    base_cfs = _extract_net_cashflows(df)
    if not base_cfs:
        return {"error": "无法提取现金流数据"}

    revenue_scale = 1.0
    cost_scale = 1.0
    revenue_keys = {"electricity_price", "capacity_price", "utilization_hours"}
    cost_keys = {"pump_price", "loan_rate"}

    for key, new_val in overrides.items():
        base_val = base_params.get(key)
        if not base_val:
            continue
        ratio = new_val / base_val
        if key in revenue_keys:
            revenue_scale *= ratio
        elif key in cost_keys:
            cost_scale *= ratio

    adjusted = [cf * revenue_scale if cf >= 0 else cf * cost_scale for cf in base_cfs]

    irr_val = irr(adjusted)
    pb = payback_period(adjusted)
    dpb = dynamic_payback_period(adjusted, discount_rate)

    return {
        "cashflows": adjusted,
        "irr": round(irr_val * 100, 4) if irr_val is not None else None,
        "npv": round(npv(discount_rate, adjusted), 2),
        "npv_at_6pct": round(npv(0.06, adjusted), 2),
        "payback_period": round(pb, 2) if pb is not None else None,
        "dynamic_payback": round(dpb, 2) if dpb is not None else None,
        "revenue_scale": revenue_scale,
        "cost_scale": cost_scale,
    }
