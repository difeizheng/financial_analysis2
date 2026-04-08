"""
敏感性分析引擎：单因素敏感性分析，生成龙卷风图数据
"""
from __future__ import annotations
import pandas as pd
from engine.financial_formulas import irr, npv
from engine.calculator import find_cashflow_sheet, sheet_to_dataframe, _extract_net_cashflows
from engine.param_engine import extract_editable_params as extract_params_from_sheet, build_cashflow_from_params


# 默认敏感性分析变动区间
DEFAULT_VARIATIONS = [-0.20, -0.15, -0.10, -0.05, 0.0, 0.05, 0.10, 0.15, 0.20]


def run_sensitivity(
    project_id: int,
    param_keys: list[str],
    variations: list[float] = None,
    discount_rate: float = 0.08,
) -> dict:
    """
    对指定参数列表逐一做单因素敏感性分析。

    返回：
    {
      "base": {"irr": 6.76, "npv": 12345},
      "results": {
        "electricity_price": [
          {"variation": -0.2, "irr": 5.1, "npv": -3000, "irr_delta": -1.66},
          ...
        ],
        ...
      },
      "tornado": [
        {"param": "上网电价", "irr_min": 5.1, "irr_max": 8.2, "irr_range": 3.1},
        ...
      ]
    }
    """
    if variations is None:
        variations = DEFAULT_VARIATIONS

    params = extract_params_from_sheet(project_id)
    base_values = {p.key: p.value for p in params}
    param_map   = {p.key: p for p in params}

    # 基准现金流
    cf_sheet = find_cashflow_sheet(project_id)
    if not cf_sheet:
        return {"error": "未找到现金流量表"}
    df = sheet_to_dataframe(cf_sheet.id)
    base_cfs = _extract_net_cashflows(df)
    if not base_cfs:
        return {"error": "无法提取现金流数据"}

    base_irr_val = irr(base_cfs)
    base_npv_val = npv(discount_rate, base_cfs)
    base_irr = round(base_irr_val * 100, 4) if base_irr_val else None
    base_npv = round(base_npv_val, 2)

    results: dict[str, list[dict]] = {}
    tornado_rows: list[dict] = []

    for key in param_keys:
        if key not in base_values:
            continue
        p = param_map[key]
        rows = []
        irr_vals = []

        for delta in variations:
            new_params = dict(base_values)
            new_params[key] = base_values[key] * (1 + delta)

            calc = build_cashflow_from_params(
                project_id, new_params, discount_rate
            )
            new_irr = calc.get("irr")
            new_npv = calc.get("npv")
            rows.append({
                "variation":   delta,
                "variation_pct": f"{delta:+.0%}",
                "param_value": new_params[key],
                "irr":         new_irr,
                "npv":         new_npv,
                "irr_delta":   round(new_irr - base_irr, 4) if (new_irr and base_irr) else None,
                "npv_delta":   round(new_npv - base_npv, 2) if new_npv else None,
            })
            if new_irr is not None:
                irr_vals.append(new_irr)

        results[key] = rows

        # 龙卷风图数据：取 ±20% 时的 IRR 范围
        extreme = [r for r in rows if abs(r["variation"]) == max(abs(v) for v in variations)]
        if len(extreme) >= 2 and irr_vals:
            irr_min = min(irr_vals)
            irr_max = max(irr_vals)
            tornado_rows.append({
                "param":     p.label,
                "key":       key,
                "irr_min":   irr_min,
                "irr_max":   irr_max,
                "irr_range": round(irr_max - irr_min, 4),
                "base_irr":  base_irr,
            })

    # 按影响范围降序排列（龙卷风图从大到小）
    tornado_rows.sort(key=lambda x: x["irr_range"], reverse=True)

    return {
        "base": {"irr": base_irr, "npv": base_npv},
        "results": results,
        "tornado": tornado_rows,
        "param_map": {k: param_map[k].label for k in param_keys if k in param_map},
    }


def build_tornado_df(tornado_data: list[dict], base_irr: float) -> pd.DataFrame:
    """将龙卷风图数据转为 DataFrame，方便 Plotly 绘图"""
    rows = []
    for item in tornado_data:
        rows.append({
            "参数":     item["param"],
            "IRR最小值": item["irr_min"],
            "IRR最大值": item["irr_max"],
            "IRR范围":   item["irr_range"],
            "基准IRR":   base_irr,
            "负向影响":  item["irr_min"] - base_irr,
            "正向影响":  item["irr_max"] - base_irr,
        })
    return pd.DataFrame(rows)
