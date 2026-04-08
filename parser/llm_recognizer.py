"""
LLM 智能识别 Excel 报表结构
支持 Anthropic Claude 和 OpenAI GPT
"""
from __future__ import annotations
import json
import re
from typing import Any

from config import LLM_PROVIDER, LLM_API_KEY, LLM_MODEL, LLM_BASE_URL, LLM_PREVIEW_ROWS

# 已知报表类型及其特征关键词（用于辅助 LLM）
KNOWN_SHEET_TYPES = {
    "参数输入表": ["参数", "输入", "边界", "建设期", "运营期", "装机", "电价"],
    "资金筹措表": ["资金筹措", "还本付息", "借款", "贷款", "资本金", "利息"],
    "折旧摊销表": ["折旧", "摊销", "固定资产", "无形资产"],
    "成本费用表": ["成本", "费用", "材料费", "维修费", "人工费"],
    "收入税金表": ["收入", "税金", "增值税", "销售收入", "电费"],
    "利润表": ["利润", "净利润", "营业收入", "营业成本", "所得税"],
    "现金流量表": ["现金流", "净现金流", "经营活动", "投资活动", "融资活动"],
    "资产负债表": ["资产", "负债", "所有者权益", "流动资产", "固定资产"],
    "时间序列": ["时间", "年份", "日期", "建设期", "运营期", "序列"],
    "投资概算": ["投资", "概算", "工程费", "建安", "设备"],
    "其他": [],
}

# LLM 识别提示词
SYSTEM_PROMPT = """你是一位专业的财务报表分析专家，熟悉电力/能源/基础设施项目的财务评价模型。
你的任务是识别 Excel 工作表的类型和关键财务字段位置。

请严格按照 JSON 格式返回结果，不要输出任何其他内容。"""

RECOGNITION_PROMPT_TEMPLATE = """请分析以下 Excel 工作表的内容，识别其类型和关键字段。

工作表数据（前{max_rows}行）：
{preview_text}

请返回如下 JSON 格式：
{{
  "sheet_type": "报表类型（从候选列表中选择或自定义）",
  "sheet_type_cn": "中文类型名称",
  "confidence": 0.95,
  "header_row": 0,
  "description": "对该表的简要描述",
  "key_fields": {{
    "字段名": "单元格地址或列标",
    ...
  }},
  "time_axis": {{
    "exists": true,
    "direction": "column",
    "start_col": "C",
    "unit": "年"
  }},
  "indicators": [
    {{"name": "关键指标名", "cell": "单元格地址", "unit": "单位"}}
  ]
}}

候选报表类型：参数输入表、资金筹措表、折旧摊销表、成本费用表、收入税金表、利润表、现金流量表、资产负债表、时间序列、投资概算、其他"""

BATCH_RECOGNITION_PROMPT = """请分析以下 Excel 文件中所有工作表的摘要信息，识别每个工作表的类型。

{all_sheets_text}

请返回如下 JSON 格式（数组，每个元素对应一个工作表）：
[
  {{
    "sheet_name": "工作表名称",
    "sheet_type": "报表类型",
    "sheet_type_cn": "中文类型名称",
    "confidence": 0.95,
    "description": "简要描述"
  }},
  ...
]

候选报表类型：参数输入表、资金筹措表、折旧摊销表、成本费用表、收入税金表、利润表、现金流量表、资产负债表、时间序列、投资概算、其他"""


def _call_llm(prompt: str, system: str = SYSTEM_PROMPT) -> str:
    """调用 LLM API，返回文本响应。支持 Anthropic 原生 SDK 和任意 OpenAI 兼容平台。"""
    if not LLM_API_KEY:
        raise ValueError("未配置 LLM_API_KEY，请在 .env 文件中设置。")

    if LLM_PROVIDER == "anthropic":
        import anthropic
        client = anthropic.Anthropic(api_key=LLM_API_KEY)
        msg = client.messages.create(
            model=LLM_MODEL,
            max_tokens=2048,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return msg.content[0].text
    else:
        # openai 兼容协议：OpenAI / DeepSeek / Qwen / Ollama 等
        from openai import OpenAI
        kwargs = {"api_key": LLM_API_KEY}
        if LLM_BASE_URL:
            kwargs["base_url"] = LLM_BASE_URL
        client = OpenAI(**kwargs)
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            max_tokens=2048,
        )
        return resp.choices[0].message.content


def _extract_json(text: str) -> Any:
    """从 LLM 输出中提取 JSON"""
    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 尝试提取 ```json ... ``` 块
    match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass
    # 尝试提取第一个 { } 或 [ ] 块
    for pattern in [r"(\{[\s\S]+\})", r"(\[[\s\S]+\])"]:
        match = re.search(pattern, text)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass
    raise ValueError(f"无法从 LLM 响应中提取 JSON：\n{text[:500]}")


def recognize_sheet(sheet_name: str, preview_text: str) -> dict:
    """
    识别单个 Sheet 的类型和关键字段。
    返回识别结果字典。
    """
    prompt = RECOGNITION_PROMPT_TEMPLATE.format(
        max_rows=LLM_PREVIEW_ROWS,
        preview_text=preview_text,
    )
    raw = _call_llm(prompt)
    result = _extract_json(raw)
    result["sheet_name"] = sheet_name
    return result


def recognize_all_sheets_batch(all_sheets_text: str) -> list[dict]:
    """
    批量识别所有 Sheet 的类型（使用一次 LLM 调用，节省 token）。
    返回列表，每项包含 sheet_name 和 sheet_type 等字段。
    """
    prompt = BATCH_RECOGNITION_PROMPT.format(all_sheets_text=all_sheets_text)
    raw = _call_llm(prompt)
    result = _extract_json(raw)
    if isinstance(result, dict) and "sheets" in result:
        return result["sheets"]
    if isinstance(result, list):
        return result
    return []


def rule_based_guess(sheet_name: str) -> str:
    """
    基于规则（关键词匹配）猜测 sheet 类型，作为 LLM 失败时的降级。
    """
    for type_name, keywords in KNOWN_SHEET_TYPES.items():
        if any(kw in sheet_name for kw in keywords):
            return type_name
    return "其他"


def extract_key_indicators_from_params(param_sheet_data: dict) -> list[dict]:
    """
    从参数输入表中提取关键财务指标（规则提取，无需 LLM）。
    返回 KeyIndicator 格式的列表。
    """
    indicators = []
    cells = param_sheet_data.get("cells", [])

    # 构建值映射 {(row, col): value}
    value_map = {(c["row"], c["col"]): c["value"] for c in cells}

    # 简单规则：查找特定关键词行，取同行 I 列（第8列=索引8）的值
    target_labels = {
        "资本金IRR": ("IRR", 8),
        "总投资": ("动态总投资", 8),
        "静态投资": ("静态投资", 8),
        "建设期利息": ("建设期利息", 8),
        "上网电价": ("上网电价", 8),
        "装机容量": ("装机容量", 8),
        "运营期": ("运营期", 8),
        "建设期": ("建设期", 3),
        "长期贷款利率": ("长期贷款利率", 8),
    }

    for c in cells:
        v = c.get("value", "")
        if not v:
            continue
        for ind_name, (keyword, val_col) in target_labels.items():
            if keyword in v:
                val = value_map.get((c["row"], val_col))
                if val and val != "":
                    try:
                        indicators.append({
                            "name": ind_name,
                            "value": float(val),
                            "unit": "",
                            "category": "关键指标",
                        })
                    except (ValueError, TypeError):
                        pass
                break

    return indicators
