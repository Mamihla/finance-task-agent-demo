from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance.a_share_mcp_client import build_professional_research_report


class TraceCaptureError(RuntimeError):
    pass


CHIEF_STEPS = (
    ("conflict_detection", "step1_input", "step1_output", "step1_trace"),
    ("resolution", "step2_input", "step2_output", "step2_trace"),
    ("drafting", "step3_input", "step3_output", "step3_trace"),
)
ENV_PATH_KEYS = {"A_SHARE_MCP_SERVER_ROOT", "A_SHARE_MCP_SERVER_PYTHON"}
API_KEY_ASSIGNMENT_PATTERN = re.compile(
    r"\b([A-Z0-9_]*(?:API_)?KEY)\s*[:=]\s*([^\s,;]+)",
    re.IGNORECASE,
)
BEARER_SECRET_PATTERNS = (
    re.compile(r"\b(Authorization\s*:\s*Bearer)\s+([^\s,;]+)", re.IGNORECASE),
    re.compile(r"\b(Bearer)\s+([A-Za-z0-9._~+/=-]{8,})", re.IGNORECASE),
)


def _redact_sensitive_text(value: Any) -> str:
    text = str(value or "")
    text = API_KEY_ASSIGNMENT_PATTERN.sub(r"\1=<redacted>", text)
    for pattern in BEARER_SECRET_PATTERNS:
        text = pattern.sub(r"\1 <redacted>", text)
    text = re.sub(
        r"(\bapi[_-]?key\b[\"']?\s*[:=]\s*[\"']?)([^\"'\s,;]+)",
        r"\1<redacted>",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\b(sk-[A-Za-z0-9._-]{6,})\b", "<redacted>", text)
    return text


def _require_dict(value: Any, field_name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TraceCaptureError("{} must be a JSON object".format(field_name))
    return value


def _require_non_empty_text(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise TraceCaptureError("{} must be a non-empty string".format(field_name))
    return text


def _is_kimi_or_chief_llm_config_error(debug_payload: dict[str, Any]) -> bool:
    chief_chain = dict(debug_payload.get("chief_chain") or {})
    step_name = str(chief_chain.get("step_name", "")).strip().lower()
    error_text = str(chief_chain.get("error_text", "")).strip().lower()
    if step_name not in {"resolution", "drafting", "unknown"}:
        return False
    tokens = ("kimi", "moonshot", "kimi_api_key", "moonshot_api_key", "主稿", "chief")
    return any(token in error_text for token in tokens)


def _format_incomplete_chief_error(debug_payload: dict[str, Any], missing_fields: list[str]) -> str:
    chief_chain = dict(debug_payload.get("chief_chain") or {})
    step_name = str(chief_chain.get("step_name", "")).strip() or "unknown"
    error_text = str(chief_chain.get("error_text", "")).strip()
    if _is_kimi_or_chief_llm_config_error(debug_payload):
        detail = error_text or "chief report chain stopped before all three calls were captured"
        return (
            "professional_research_debug is missing complete chief_calls; "
            "missing Kimi/chief-report LLM configuration while running step '{}': {}".format(step_name, detail)
        )
    if error_text:
        return "professional_research_debug has incomplete chief_calls at step '{}': {}".format(
            step_name,
            _redact_sensitive_text(error_text),
        )
    return "professional_research_debug is missing complete chief_calls fields: {}".format(", ".join(missing_fields))


def _build_analyst_calls(debug_payload: dict[str, Any]) -> list[dict[str, Any]]:
    analyst_runs = debug_payload.get("analyst_runs")
    if not isinstance(analyst_runs, list):
        raise TraceCaptureError("professional_research_debug.analyst_runs must be a JSON array")
    if len(analyst_runs) != 4:
        raise TraceCaptureError("expected 4 analyst debug runs, got {}".format(len(analyst_runs)))

    analyst_calls: list[dict[str, Any]] = []
    for index, item in enumerate(analyst_runs):
        run = _require_dict(item, "professional_research_debug.analyst_runs[{}]".format(index))
        role = _require_non_empty_text(
            run.get("analyst_role") or run.get("role"),
            "professional_research_debug.analyst_runs[{}].analyst_role".format(index),
        )
        briefing = _require_dict(run.get("briefing"), "professional_research_debug.analyst_runs[{}].briefing".format(index))
        prompt = _require_non_empty_text(run.get("prompt"), "professional_research_debug.analyst_runs[{}].prompt".format(index))
        output = _require_dict(
            run.get("normalized_output") or run.get("output"),
            "professional_research_debug.analyst_runs[{}].normalized_output".format(index),
        )
        raw_llm_text = str(run.get("raw_llm_text", ""))
        quality_judgment = _require_dict(
            run.get("quality_judgment"),
            "professional_research_debug.analyst_runs[{}].quality_judgment".format(index),
        )
        writer_mode = _require_non_empty_text(
            run.get("writer_mode"),
            "professional_research_debug.analyst_runs[{}].writer_mode".format(index),
        )
        analyst_calls.append(
            {
                "role": role,
                "input": briefing,
                "briefing": briefing,
                "prompt": prompt,
                "output": output,
                "raw_llm_text": raw_llm_text,
                "quality_judgment": quality_judgment,
                "writer_mode": writer_mode,
            }
        )
    return analyst_calls


def _build_chief_calls(debug_payload: dict[str, Any]) -> list[dict[str, Any]]:
    chief_chain = _require_dict(debug_payload.get("chief_chain"), "professional_research_debug.chief_chain")
    missing_fields = [
        field_name
        for _, input_key, output_key, trace_key in CHIEF_STEPS
        for field_name in (input_key, output_key, trace_key)
        if field_name not in chief_chain
    ]
    if missing_fields:
        raise TraceCaptureError(_format_incomplete_chief_error(debug_payload, missing_fields))

    chief_calls: list[dict[str, Any]] = []
    for step_name, input_key, output_key, trace_key in CHIEF_STEPS:
        trace = _require_dict(chief_chain.get(trace_key), "professional_research_debug.chief_chain.{}".format(trace_key))
        chief_calls.append(
            {
                "step_name": step_name,
                "input": _require_dict(chief_chain.get(input_key), "professional_research_debug.chief_chain.{}".format(input_key)),
                "output": _require_dict(chief_chain.get(output_key), "professional_research_debug.chief_chain.{}".format(output_key)),
                "prompt": _require_non_empty_text(
                    trace.get("prompt"),
                    "professional_research_debug.chief_chain.{}.prompt".format(trace_key),
                ),
                "raw_llm_text": str(trace.get("raw_llm_text", "")),
                "trace": trace,
            }
        )
    return chief_calls


def _validate_analyst_quality_loop(analyst_calls: list[dict[str, Any]]) -> None:
    failed_roles: list[str] = []
    for call in analyst_calls:
        role = str(call.get("role", "")).strip() or "unknown"
        writer_mode = str(call.get("writer_mode", "")).strip()
        quality_judgment = dict(call.get("quality_judgment") or {})
        if writer_mode != "llm" or quality_judgment.get("passed") is not True:
            failed_roles.append(role)
    if failed_roles:
        raise TraceCaptureError(
            "analyst quality loop incomplete; non-LLM or failed analyst runs: {}".format(
                ", ".join(failed_roles)
            )
        )


def _extract_final_report(report_payload: dict[str, Any], debug_payload: dict[str, Any]) -> Any:
    debug_chief_report = debug_payload.get("chief_report")
    chief_report = debug_chief_report if isinstance(debug_chief_report, dict) else report_payload.get("chief_report")
    chief_report = _require_dict(chief_report, "chief_report")
    report_text = str(chief_report.get("report_text", "")).strip()
    if report_text:
        return report_text
    sections = chief_report.get("sections")
    if isinstance(sections, list) and sections:
        return sections
    summary = str(chief_report.get("summary", "")).strip()
    if summary:
        return summary
    raise TraceCaptureError("chief_report must include report_text, sections, or summary")


def _build_render_payload_summary(render_payload: Any) -> dict[str, Any]:
    payload = _require_dict(render_payload, "render_payload")
    return {
        "keys": sorted(str(key) for key in payload.keys()),
        "analyst_card_count": len(payload.get("analyst_cards") or []),
        "chief_report_block_section_count": len(dict(payload.get("chief_report_block") or {}).get("sections") or []),
        "conflict_summary_count": len(payload.get("conflict_adjudication_summary") or []),
        "card_count": len(payload.get("cards") or []),
        "display_block_count": len(payload.get("display_blocks") or []),
    }


def build_trace_payload(company_name: str, stock_code: str) -> dict[str, Any]:
    try:
        report_payload = build_professional_research_report(company_name, stock_code)
    except Exception as exc:
        error_text = _redact_sensitive_text(str(exc).strip() or repr(exc))
        raise TraceCaptureError("build_professional_research_report failed: {}".format(error_text)) from exc

    report = _require_dict(report_payload, "build_professional_research_report result")
    debug_payload = _require_dict(report.get("professional_research_debug"), "professional_research_debug")
    status = str(report.get("status", "")).strip()
    if status and status not in {"ok", "partial"}:
        error_text = str(report.get("error_text", "") or debug_payload.get("error_text", "")).strip()
        detail = ": {}".format(error_text) if error_text else ""
        raise TraceCaptureError("professional research backend returned status '{}'{}".format(status, detail))

    analyst_calls = _build_analyst_calls(debug_payload)
    _validate_analyst_quality_loop(analyst_calls)
    chief_calls = _build_chief_calls(debug_payload)

    return {
        "company_name": _require_non_empty_text(report.get("company_name") or company_name, "company_name"),
        "stock_code": _require_non_empty_text(report.get("stock_code") or stock_code, "stock_code"),
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "analyst_calls": analyst_calls,
        "chief_calls": chief_calls,
        "final_report": _extract_final_report(report, debug_payload),
        "render_payload_summary": _build_render_payload_summary(report.get("render_payload")),
    }


def load_env_file(env_file: Path) -> None:
    existed_before = {key for key in ENV_PATH_KEYS if key in os.environ}
    load_dotenv(env_file, override=False)
    values = dotenv_values(env_file)
    env_dir = env_file.resolve().parent
    for key in ENV_PATH_KEYS:
        if key in existed_before:
            continue
        raw_value = str(values.get(key) or "").strip()
        if not raw_value:
            continue
        raw_path = Path(raw_value)
        if raw_path.is_absolute():
            continue
        os.environ[key] = str((env_dir / raw_path).resolve())


def validate_live_capture_env() -> None:
    missing: list[str] = []
    if not os.environ.get("DEEPSEEK_API_KEY", "").strip():
        missing.append("DEEPSEEK_API_KEY")
    if not (os.environ.get("KIMI_API_KEY", "").strip() or os.environ.get("MOONSHOT_API_KEY", "").strip()):
        missing.append("KIMI_API_KEY or MOONSHOT_API_KEY")
    if str(os.environ.get("A_SHARE_MCP_ENABLED", "")).strip() not in {"1", "true", "True", "TRUE", "yes", "on"}:
        missing.append("A_SHARE_MCP_ENABLED=1")
    server_root = Path(str(os.environ.get("A_SHARE_MCP_SERVER_ROOT", "")).strip())
    server_python = Path(str(os.environ.get("A_SHARE_MCP_SERVER_PYTHON", "")).strip())
    if not server_root.exists():
        missing.append("A_SHARE_MCP_SERVER_ROOT existing path")
    if not server_python.exists():
        missing.append("A_SHARE_MCP_SERVER_PYTHON existing Python executable")
    if missing:
        raise TraceCaptureError("live trace capture is missing required configuration: {}".format(", ".join(missing)))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Capture a professional_research debug trace as JSON.")
    parser.add_argument("--company", required=True, help="Company name, for example: 比亚迪")
    parser.add_argument("--stock-code", required=True, help="Stock code, for example: sz.002594")
    parser.add_argument("--output", required=True, type=Path, help="Output JSON path")
    parser.add_argument("--env-file", type=Path, default=None, help="Optional .env path loaded before running the backend")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.env_file is not None:
        load_env_file(args.env_file)
        try:
            validate_live_capture_env()
        except TraceCaptureError as exc:
            print("error: {}".format(_redact_sensitive_text(str(exc).strip())), file=sys.stderr)
            return 1
    try:
        trace_payload = build_trace_payload(args.company, args.stock_code)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(trace_payload, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    except TraceCaptureError as exc:
        print("error: {}".format(_redact_sensitive_text(str(exc).strip())), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
