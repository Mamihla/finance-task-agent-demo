"""Common helpers for explicit online-fetch tools."""

from __future__ import annotations

import json
from typing import Any, Dict


def build_online_tool_payload(
    *,
    tool_name: str,
    success: bool,
    tool_status: str,
    planner_observation: str,
    answer_text: str = "",
    company_name: str = "",
    query_year: str = "",
    cache_hit: bool = False,
    selected_pages: list[Any] | None = None,
    selected_document_title: str = "",
    retry_hint: str = "",
    online_fetch_reason: str = "",
    extra_fields: Dict[str, Any] | None = None,
) -> str:
    observation_text = str(planner_observation or "").strip()
    final_answer_text = str(answer_text or "").strip() or observation_text
    payload = {
        "tool_name": str(tool_name or "").strip(),
        "success": bool(success),
        "tool_status": str(tool_status or "").strip() or ("ok" if success else "invalid_query"),
        "planner_observation": observation_text,
        "evidence_payload": {
            "tool_name": str(tool_name or "").strip(),
            "answer_text": final_answer_text,
            "key_facts": [observation_text] if observation_text else [],
            "citations": [],
        },
        "company_name": str(company_name or "").strip(),
        "query_year": str(query_year or "").strip(),
        "cache_hit": bool(cache_hit),
        "selected_pages": list(selected_pages or []),
        "selected_document_title": str(selected_document_title or "").strip(),
        "retry_hint": str(retry_hint or "").strip(),
        "online_fetch_reason": str(online_fetch_reason or "").strip(),
    }
    if extra_fields:
        payload.update(dict(extra_fields))
    return json.dumps(payload, ensure_ascii=False)
