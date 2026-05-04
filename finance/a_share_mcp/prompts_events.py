"""Event extraction prompt builders."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from finance.a_share_mcp.contracts import *

def _build_event_notice_extraction_prompt(
    announcement_title: str,
    announcement_date: str,
    announcement_type_raw: str,
    notice_content: str,
) -> str:
    return (
        "你是上市公司公告事件提取助手。请只基于给定公告正文做信息提取，严格返回 JSON，不要使用 Markdown 代码块。\n"
        "返回 schema:\n"
        "{{\"announcement_type\": str, \"key_metrics\": [str, ...], \"expectation_signal\": str, \"signal_reason\": str, \"key_events\": [str, ...]}}\n"
        "字段要求：\n"
        "1. announcement_type: 用中文概括公告类型。\n"
        "2. key_metrics: 提取公告里的核心数字、同比、环比、规模数据，保留原始口径。\n"
        "3. expectation_signal: 只能是 超预期 / 符合预期 / 低于预期 / 无法判断。\n"
        "4. signal_reason: 用一句话说明判断依据。\n"
        "5. key_events: 提取关键亮点、风险或经营变化。\n"
        "6. 不要求公告里显式写明市场预期，请基于以下行业常识主动判断 expectation_signal：\n"
        "   - 产销快报：同比增速 > 行业增速 → 超预期；同比大幅负增长 → 低于预期。\n"
        "   - 利润分配：分红率大幅低于往年 → 负面信号；高于往年 → 正面信号。\n"
        "   - 业绩数据：利润/营收同比负增长且幅度超过10% → 低于预期。\n"
        "   - 重大融资/增发：视规模和用途判断。\n"
        "   - 战略性公告（技术发布、市场扩张）：通常为中性偏正面。\n"
        "7. 只有纯程序性公告或正文信息确实不足时，才输出 expectation_signal=\"无法判断\"。\n"
        "8. signal_reason 必须直接解释你为何将该公告判断为超预期、符合预期、低于预期或无法判断，不要写成缺少市场预期数据。\n"
        "9. 如果真的完全无法判断（如纯程序性公告），才输出“无法判断”。\n"
        "10. 当公告同时包含运营亮点和财务下滑数据时，expectation_signal 应以财务结果为主要判断依据，"
        "运营亮点作为缓释因素在 key_events 里体现，不得因运营亮点而将整体判断标注为“超预期”。\n"
        "11. 对年度报告全文、年度报告摘要、业绩类公告，先通读并优先抽取财务结果（如营收、净利润、扣非净利润、经营现金流、ROE 的同比变化）。"
        "只要同一公告中出现明显财务下滑数据，尤其是利润/现金流同比负增长且幅度超过10%，expectation_signal 就不得标注为“超预期”。\n\n"
        "公告标题：{title}\n"
        "公告日期：{date}\n"
        "公告类型：{notice_type}\n"
        "公告正文：\n{content}"
    ).format(
        title=announcement_title,
        date=announcement_date,
        notice_type=announcement_type_raw,
        content=notice_content,
    )

__all__ = [
    '_build_event_notice_extraction_prompt',
]
