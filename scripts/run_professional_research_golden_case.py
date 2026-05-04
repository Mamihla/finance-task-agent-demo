from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.professional_research_tool import professional_research


GOLDEN_CASE_QUERY = "请给我做一份比亚迪专业研报分析，重点做同业比较、预期差和核心驱动拆解。"


def _is_success(payload: Dict[str, Any]) -> bool:
    analysis_payload = dict(payload.get("analysis_payload") or {})
    chief_report = dict(analysis_payload.get("chief_report") or {})
    analyst_outputs = list(analysis_payload.get("analyst_outputs") or [])
    valuation_package = dict(dict(analysis_payload.get("analyst_data_packages") or {}).get("估值/同业分析师") or {})
    return bool(
        str(payload.get("tool_status", "")).strip() == "ok"
        and str(chief_report.get("writer_mode", "")).strip() == "llm"
        and analyst_outputs
        and all(str(item.get("writer_mode", "")).strip() == "llm" for item in analyst_outputs)
        and str(valuation_package.get("comparable_depth_status", "")).strip() == "ok"
    )


def _build_run_summary(payload: Dict[str, Any]) -> Dict[str, Any]:
    analysis_payload = dict(payload.get("analysis_payload") or {})
    chief_report = dict(analysis_payload.get("chief_report") or {})
    analyst_outputs = list(analysis_payload.get("analyst_outputs") or [])
    valuation_package = dict(dict(analysis_payload.get("analyst_data_packages") or {}).get("估值/同业分析师") or {})
    debug_payload = dict(analysis_payload.get("professional_research_debug") or {})
    return {
        "tool_status": str(payload.get("tool_status", "")).strip(),
        "company_name": str(analysis_payload.get("company_name", "")).strip(),
        "chief_writer_mode": str(chief_report.get("writer_mode", "")).strip(),
        "analyst_writer_modes": {
            str(item.get("analyst_role", "")).strip(): str(item.get("writer_mode", "")).strip()
            for item in analyst_outputs
        },
        "comparable_depth_status": str(valuation_package.get("comparable_depth_status", "")).strip(),
        "peer_names": [
            str(peer.get("name", "")).strip()
            for peer in list(valuation_package.get("comparable_companies") or [])
            if str(peer.get("name", "")).strip()
        ],
        "runtime_status": dict(debug_payload.get("runtime_status") or {}),
        "error_text": str(payload.get("planner_observation", "")).strip() if str(payload.get("tool_status", "")).strip() != "ok" else "",
        "passed": _is_success(payload),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the BYD professional research golden case repeatedly.")
    parser.add_argument("--runs", type=int, default=5, help="Number of runs. Default: 5")
    parser.add_argument(
        "--dump-dir",
        type=Path,
        default=Path("tmp") / "professional_research_golden_case",
        help="Directory to write raw payload dumps.",
    )
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    dump_dir = Path(args.dump_dir)
    dump_dir.mkdir(parents=True, exist_ok=True)

    summaries = []
    for run_index in range(1, max(1, args.runs) + 1):
        raw_payload = professional_research(GOLDEN_CASE_QUERY)
        payload = json.loads(raw_payload)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        run_file = dump_dir / "run-{:02d}-{}.json".format(run_index, timestamp)
        run_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        summaries.append(_build_run_summary(payload))

    summary_payload = {
        "query": GOLDEN_CASE_QUERY,
        "runs": len(summaries),
        "success_count": sum(1 for item in summaries if item["passed"]),
        "temporary_failure_count": sum(1 for item in summaries if item["tool_status"] == "temporary_failure"),
        "chief_llm_count": sum(1 for item in summaries if item["chief_writer_mode"] == "llm"),
        "all_analysts_llm_count": sum(
            1 for item in summaries if item["analyst_writer_modes"] and all(mode == "llm" for mode in item["analyst_writer_modes"].values())
        ),
        "peer_depth_ok_count": sum(1 for item in summaries if item["comparable_depth_status"] == "ok"),
        "runs_detail": summaries,
    }
    (dump_dir / "summary.json").write_text(json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary_payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
