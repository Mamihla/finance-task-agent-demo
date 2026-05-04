"""Sell-side writer prompt builders."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from finance.a_share_mcp.contracts import *

def _build_sell_side_writer_prompt(research_facts: Dict[str, List[str]]) -> str:
    return (
        "请基于给定 facts 撰写一份中文卖方研报风格的研究摘要。\n"
        "硬性要求：\n"
        "1. 只能用输入 facts，不得补充外部背景或编造数据。\n"
        "2. 金额统一按亿元、保留一位小数；ROE / CFOToOR 用百分比，CFOToNP 用倍数。\n"
        "3. 严格返回 JSON，不要使用 Markdown 代码块。\n"
        "4. 返回 schema 为 {{\"summary\": str, \"sections\": [{{\"title\": str, \"body\": str}}, ...]}}。\n"
        "5. sections 必须且只能包含以下标题，并按该顺序输出：{}。\n"
        "6. 每节先给研判，再给 1-3 条 '- ' 事实。\n"
        "7. 如果某类 facts 不足，请明确写“当前可用信息有限”，不要猜测。\n"
        "8. 禁止 Meta / 表头 / 重复概览 / 原始列名，也不要输出原始 markdown 表头或表格。\n\n"
        "事实如下：\n{}"
    ).format(
        "、".join(SELL_SIDE_SECTION_TITLES),
        json.dumps(research_facts, ensure_ascii=False, indent=2),
    )

__all__ = [
    '_build_sell_side_writer_prompt',
]
