"""
多项目对比引擎：提取多个项目的关键指标，生成对比数据
"""
from __future__ import annotations
import pandas as pd
from db.database import get_indicators, get_sheets, get_project
from engine.calculator import recalculate_irr

# 对比维度定义：(指标名关键词, 显示名, 单位, 越大越好)
COMPARE_DIMENSIONS = [
    ("IRR",       "资本金IRR",   "%",   True),
    ("NPV",       "NPV",         "万元", True),
    ("总投资",    "总投资",      "亿元", False),
    ("静态投资",  "静态投资",    "亿元", False),
    ("回收期",    "静态回收期",  "年",   False),
    ("装机容量",  "装机容量",    "MW",   True),
    ("上网电价",  "上网电价",    "元/kWh", False),
    ("利用小时",  "年利用小时",  "h",   True),
]


def compare_projects(project_ids: list[int]) -> dict:
    """
    对比多个项目的关键财务指标。
    返回：
    {
      "projects": [{"id": 1, "name": "项目A"}, ...],
      "metrics": {
        "资本金IRR": {"项目A": 6.76, "项目B": 7.12, ...},
        ...
      },
      "df": pd.DataFrame,   # 宽表，行=指标，列=项目
      "radar_data": {...},  # 雷达图数据
    }
    """
    project_infos = []
    metrics: dict[str, dict] = {}

    for pid in project_ids:
        proj = get_project(pid)
        if not proj:
            continue
        name = proj.name
        project_infos.append({"id": pid, "name": name})

        # 从数据库读取已提取的指标
        inds = get_indicators(pid)
        ind_map = {i.name: i.value for i in inds if i.value is not None and i.year is None}

        # 尝试从现金流量表重算 IRR（更准确）
        calc = recalculate_irr(pid)
        if "error" not in calc:
            if calc.get("irr"):
                ind_map["资本金IRR"] = calc["irr"]
            if calc.get("payback_period"):
                ind_map["静态回收期"] = calc["payback_period"]
            if calc.get("dynamic_payback"):
                ind_map["动态回收期"] = calc["dynamic_payback"]

        # 按对比维度归集
        for keyword, display_name, unit, higher_better in COMPARE_DIMENSIONS:
            if display_name not in metrics:
                metrics[display_name] = {}
            # 模糊匹配
            val = next(
                (v for k, v in ind_map.items() if keyword in k or k in keyword),
                None
            )
            if val is not None:
                # 总投资/静态投资转换为亿元
                if unit == "亿元" and val > 10000:
                    val = round(val / 10000, 2)
                metrics[display_name][name] = val

    if not project_infos:
        return {"error": "未找到有效项目"}

    # 构建宽表 DataFrame
    project_names = [p["name"] for p in project_infos]
    rows = []
    for dim_name, proj_vals in metrics.items():
        row = {"指标": dim_name}
        for pname in project_names:
            row[pname] = proj_vals.get(pname)
        rows.append(row)
    df = pd.DataFrame(rows)

    # 雷达图数据（归一化到 0-1）
    radar_data = _build_radar_data(metrics, project_names)

    return {
        "projects": project_infos,
        "metrics": metrics,
        "df": df,
        "radar_data": radar_data,
    }


def _build_radar_data(metrics: dict, project_names: list[str]) -> dict:
    """将指标归一化为雷达图数据（0-1 范围）"""
    # 只取有完整数据的维度
    valid_dims = [
        (dim, vals) for dim, vals in metrics.items()
        if len(vals) == len(project_names) and all(v is not None for v in vals.values())
    ]
    if not valid_dims:
        return {}

    radar = {"dimensions": [], "projects": {p: [] for p in project_names}}

    for dim_name, vals in valid_dims:
        radar["dimensions"].append(dim_name)
        all_vals = list(vals.values())
        v_min, v_max = min(all_vals), max(all_vals)
        span = v_max - v_min if v_max != v_min else 1

        # 找该维度是否越大越好
        higher_better = next(
            (hb for _, dn, _, hb in COMPARE_DIMENSIONS if dn == dim_name),
            True
        )
        for pname in project_names:
            raw = vals.get(pname, 0)
            normalized = (raw - v_min) / span
            if not higher_better:
                normalized = 1 - normalized
            radar["projects"][pname].append(round(normalized, 4))

    return radar
