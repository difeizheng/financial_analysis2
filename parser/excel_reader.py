"""
Excel 文件读取与解析
支持：值提取、公式提取、合并单元格处理、类型识别
"""
from __future__ import annotations
import re
from pathlib import Path
from datetime import datetime, date

import openpyxl
import pandas as pd
from openpyxl.utils import get_column_letter


# ─── 内部工具函数 ──────────────────────────────────────────────────────────────

def _cell_type(value) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, (datetime, date)):
        return "datetime"
    return "str"


def _safe_str(value) -> str:
    """将单元格值转为字符串，保留 None 为空字符串"""
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return str(value)
    return str(value)


# ─── 主要解析类 ────────────────────────────────────────────────────────────────

class ExcelReader:
    """
    读取一个 Excel 文件，对每个 Sheet 提取：
    - DataFrame（含值）
    - 公式字典 {(row, col): formula_str}
    - 合并单元格信息
    - 原始 sheet 元信息
    """

    def __init__(self, file_path: str | Path):
        self.file_path = Path(file_path)
        # data_only=True 读取计算后的值
        self._wb_values = openpyxl.load_workbook(self.file_path, data_only=True, read_only=False)
        # data_only=False 读取公式
        self._wb_formulas = openpyxl.load_workbook(self.file_path, data_only=False, read_only=False)

    @property
    def sheet_names(self) -> list[str]:
        return self._wb_values.sheetnames

    def read_sheet(self, sheet_name: str) -> dict:
        """
        解析一个 Sheet，返回：
        {
            "name": str,
            "row_count": int,
            "col_count": int,
            "df": pd.DataFrame,          # 以值填充，列名为 A/B/C...
            "cells": list[dict],         # 每个非空格子的详细信息
            "formulas": dict,            # {(row,col): formula}
            "merged_ranges": list[str],  # 合并单元格区域字符串列表
            "preview_rows": list[list],  # 前 20 行数据（供 LLM 识别）
        }
        """
        ws_val = self._wb_values[sheet_name]
        ws_fml = self._wb_formulas[sheet_name]

        max_row = ws_val.max_row or 0
        max_col = ws_val.max_column or 0

        # ── 构建合并单元格映射：被合并的格子 → 主格子坐标 ──
        merged_map: dict[tuple, tuple] = {}  # (r,c) -> (master_r, master_c)
        merged_ranges = []
        for merged in ws_val.merged_cells.ranges:
            merged_ranges.append(str(merged))
            master_r = merged.min_row - 1   # 转 0-based
            master_c = merged.min_col - 1
            for r in range(merged.min_row - 1, merged.max_row):
                for c in range(merged.min_col - 1, merged.max_col):
                    if (r, c) != (master_r, master_c):
                        merged_map[(r, c)] = (master_r, master_c)

        # ── 读取所有单元格 ──
        # 先构建值矩阵和公式矩阵
        value_matrix: list[list] = []
        formula_dict: dict[tuple, str] = {}

        for r_idx in range(max_row):
            row_vals = []
            for c_idx in range(max_col):
                cell_val = ws_val.cell(row=r_idx + 1, column=c_idx + 1)
                cell_fml = ws_fml.cell(row=r_idx + 1, column=c_idx + 1)

                # 处理合并单元格：被合并格子取主格子的值
                actual_r, actual_c = merged_map.get((r_idx, c_idx), (r_idx, c_idx))
                if (actual_r, actual_c) != (r_idx, c_idx):
                    actual_cell = ws_val.cell(row=actual_r + 1, column=actual_c + 1)
                    val = actual_cell.value
                else:
                    val = cell_val.value

                row_vals.append(val)

                # 公式
                fml_val = cell_fml.value
                if isinstance(fml_val, str) and fml_val.startswith("="):
                    formula_dict[(r_idx, c_idx)] = fml_val

            value_matrix.append(row_vals)

        # ── 构建 DataFrame ──
        col_names = [get_column_letter(c + 1) for c in range(max_col)]
        df = pd.DataFrame(value_matrix, columns=col_names)

        # ── 构建 cells 列表（只保留有值的格子） ──
        cells = []
        for r_idx, row in enumerate(value_matrix):
            for c_idx, val in enumerate(row):
                if val is None and (r_idx, c_idx) not in formula_dict:
                    continue
                cells.append({
                    "row": r_idx,
                    "col": c_idx,
                    "value": _safe_str(val),
                    "raw_type": _cell_type(val),
                    "formula": formula_dict.get((r_idx, c_idx)),
                    "is_merged": (r_idx, c_idx) in merged_map,
                })

        # ── 预览行（供 LLM 识别） ──
        preview_rows = []
        for r_idx, row in enumerate(value_matrix[:20]):
            preview_rows.append([_safe_str(v) for v in row])

        return {
            "name": sheet_name,
            "row_count": max_row,
            "col_count": max_col,
            "df": df,
            "cells": cells,
            "formulas": formula_dict,
            "merged_ranges": merged_ranges,
            "preview_rows": preview_rows,
        }

    def read_all_sheets(self) -> list[dict]:
        """读取所有 Sheet，返回列表"""
        results = []
        for name in self.sheet_names:
            try:
                results.append(self.read_sheet(name))
            except Exception as e:
                results.append({
                    "name": name,
                    "error": str(e),
                    "row_count": 0,
                    "col_count": 0,
                    "df": pd.DataFrame(),
                    "cells": [],
                    "formulas": {},
                    "merged_ranges": [],
                    "preview_rows": [],
                })
        return results

    def get_sheet_preview_text(self, sheet_name: str, max_rows: int = 20) -> str:
        """
        将 Sheet 前 N 行转为易读的文本格式，供 LLM 识别。
        只保留有内容的列。
        """
        data = self.read_sheet(sheet_name)
        df = data["df"]
        if df.empty:
            return f"Sheet '{sheet_name}' 为空"

        preview = df.head(max_rows).fillna("")
        # 去除全空列
        non_empty_cols = [c for c in preview.columns if preview[c].astype(str).str.strip().any()]
        preview = preview[non_empty_cols]

        lines = [f"Sheet: {sheet_name}  ({data['row_count']}行 x {data['col_count']}列)"]
        lines.append(f"列标: {', '.join(non_empty_cols)}")
        lines.append("-" * 60)
        for r_idx, row in preview.iterrows():
            vals = [f"{col}:{str(v)[:30]}" for col, v in row.items() if str(v).strip()]
            if vals:
                lines.append(f"行{r_idx + 1}: " + " | ".join(vals))
        return "\n".join(lines)

    def get_all_sheets_summary(self) -> str:
        """返回所有 Sheet 的摘要文本，供 LLM 整体识别"""
        parts = []
        for name in self.sheet_names:
            parts.append(self.get_sheet_preview_text(name, max_rows=10))
        return "\n\n".join(parts)
