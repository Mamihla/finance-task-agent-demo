from __future__ import annotations

import pytest

from agent_pre_router import route_query


def assert_decision(
    decision,
    *,
    route_status: str,
    primary_tool_name: str,
    online_policy: str,
    canonical_query: str,
    reason_code: str,
    preferred_local_tool_name: str = "",
    preferred_local_query: str = "",
    policy_tags: list[str] | None = None,
) -> None:
    assert decision.route_status == route_status
    assert decision.primary_tool_name == primary_tool_name
    assert decision.online_policy == online_policy
    assert decision.canonical_query == canonical_query
    assert decision.reason_code == reason_code
    assert decision.preferred_local_tool_name == preferred_local_tool_name
    assert decision.preferred_local_query == preferred_local_query
    if policy_tags is not None:
        assert decision.policy_tags == policy_tags


@pytest.mark.parametrize(
    ("user_query", "expected_reason"),
    [
        ("2025 年年报重点是什么？", "missing_company"),
        ("特斯拉 2025 年营业收入是多少？", "missing_company"),
        ("比亚迪和宁德时代 2025 年年报重点是什么？", "multiple_companies"),
    ],
)
def test_route_query_abstains_on_missing_company_or_multi_company(
    user_query: str,
    expected_reason: str,
) -> None:
    decision = route_query(user_query)

    assert_decision(
        decision,
        route_status="abstain",
        primary_tool_name="",
        online_policy="no_online",
        canonical_query="",
        reason_code=expected_reason,
        policy_tags=["abstain", expected_reason],
    )


def test_route_query_fresh_annual_query_goes_online_first() -> None:
    decision = route_query("请联网获取官方比亚迪 2025 年年报主要业务")

    assert_decision(
        decision,
        route_status="routable",
        primary_tool_name="online_annual_report_search",
        online_policy="online_first",
        canonical_query="比亚迪 2025 年年报",
        reason_code="fresh_annual_query",
        preferred_local_tool_name="finance_kb_search",
        preferred_local_query="比亚迪 2025 年报 主要业务",
        policy_tags=["annual", "online_first"],
    )


@pytest.mark.parametrize(
    ("user_query", "expected_canonical_query"),
    [
        ("比亚迪 2025 年营业收入和归母净利润是多少？", "比亚迪 2025 营业收入 归母净利润"),
        ("比亚迪 2025 年归母净利润和营业收入是多少？", "比亚迪 2025 归母净利润 营业收入"),
    ],
)
def test_route_query_direct_metric_queries_canonicalize_expected_metric_order(
    user_query: str,
    expected_canonical_query: str,
) -> None:
    decision = route_query(user_query)

    assert_decision(
        decision,
        route_status="routable",
        primary_tool_name="multi_metric_lookup",
        online_policy="local_first",
        canonical_query=expected_canonical_query,
        reason_code="multi_metric_query",
        preferred_local_tool_name="multi_metric_lookup",
        preferred_local_query=expected_canonical_query,
        policy_tags=["metric", "multi_metric"],
    )


def test_route_query_accepts_annual20x3_new_stock_for_annual_kb_search() -> None:
    decision = route_query("东方财富 2025 年年报经营重点是什么？")

    assert_decision(
        decision,
        route_status="routable",
        primary_tool_name="finance_kb_search",
        online_policy="local_first",
        canonical_query="东方财富 2025 年报重点",
        reason_code="annual_report_query",
        preferred_local_tool_name="finance_kb_search",
        preferred_local_query="东方财富 2025 年报重点",
        policy_tags=["annual"],
    )


def test_route_query_routes_new_stock_annual_metric_to_kb_not_structured_metric() -> None:
    decision = route_query("金山办公 2025 年年报的营业收入是多少？")

    assert_decision(
        decision,
        route_status="routable",
        primary_tool_name="finance_kb_search",
        online_policy="local_first",
        canonical_query="金山办公 2025 年报 营业收入",
        reason_code="annual_20x3_metric_query",
        preferred_local_tool_name="finance_kb_search",
        preferred_local_query="金山办公 2025 年报 营业收入",
        policy_tags=["annual_20x3", "metric", "kb"],
    )


def test_route_query_routes_new_stock_single_year_metric_to_annual_kb_even_without_annual_token() -> None:
    decision = route_query("金山办公 2025 年营业收入是多少？")

    assert_decision(
        decision,
        route_status="routable",
        primary_tool_name="finance_kb_search",
        online_policy="local_first",
        canonical_query="金山办公 2025 年报 营业收入",
        reason_code="annual_20x3_metric_query",
        preferred_local_tool_name="finance_kb_search",
        preferred_local_query="金山办公 2025 年报 营业收入",
        policy_tags=["annual_20x3", "metric", "kb"],
    )


def test_route_query_does_not_route_expanded_stock_to_stage1_research_tools() -> None:
    decision = route_query("金山办公当前市场状况怎么看？")

    assert_decision(
        decision,
        route_status="abstain",
        primary_tool_name="",
        online_policy="no_online",
        canonical_query="",
        reason_code="unclassified_query",
        policy_tags=["abstain", "unclassified_query"],
    )


@pytest.mark.parametrize(
    (
        "user_query",
        "expected_tool_name",
        "expected_reason_code",
        "expected_policy_tags",
    ),
    [
        (
            "帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。",
            "market_state_research",
            "market_state_query",
            ["market_state"],
        ),
        (
            "帮我看下宁德时代当前市场状况，从基本面、公告和技术面综合研判。",
            "market_state_research",
            "market_state_query",
            ["market_state"],
        ),
        (
            "请给我做一份比亚迪专业研报分析，重点做同业比较、预期差和核心驱动拆解。",
            "professional_research",
            "professional_research_query",
            ["professional_research"],
        ),
        (
            "基于 A 股 MCP / Baostock 专业分析一下比亚迪当前情况。",
            "a_share_mcp_research",
            "a_share_mcp_query",
            ["a_share_mcp"],
        ),
    ],
)
def test_route_query_routes_integrated_research_entrypoints_before_abstain_rules(
    user_query: str,
    expected_tool_name: str,
    expected_reason_code: str,
    expected_policy_tags: list[str],
) -> None:
    decision = route_query(user_query)

    assert_decision(
        decision,
        route_status="routable",
        primary_tool_name=expected_tool_name,
        online_policy="local_first",
        canonical_query=user_query,
        reason_code=expected_reason_code,
        preferred_local_tool_name=expected_tool_name,
        preferred_local_query=user_query,
        policy_tags=expected_policy_tags,
    )


@pytest.mark.parametrize(
    "user_query",
    [
        "请给我做一份比亚迪专业研报分析，顺便判断股价涨跌和目标价。",
        "帮我看下比亚迪当前市场状况和股价涨跌，从基本面、公告和技术面综合研判。",
        "基于 A 股 MCP / Baostock 专业分析一下比亚迪股价走势。",
    ],
)
def test_route_query_keeps_research_entrypoints_inside_product_boundary(user_query: str) -> None:
    decision = route_query(user_query)

    assert_decision(
        decision,
        route_status="abstain",
        primary_tool_name="",
        online_policy="no_online",
        canonical_query="",
        reason_code="non_announcement_query",
        policy_tags=["abstain", "non_announcement_query"],
    )


@pytest.mark.parametrize(
    (
        "user_query",
        "expected_tool_name",
        "expected_canonical_query",
        "expected_reason_code",
        "expected_local_tool_name",
        "expected_online_policy",
    ),
    [
        (
            "比亚迪年报里本公司、公司、比亚迪分别指什么？",
            "glossary_lookup",
            "比亚迪年报里本公司、公司、比亚迪分别指什么？",
            "glossary_query",
            "glossary_lookup",
            "no_online",
        ),
        (
            "比亚迪 2025 年营业收入是多少？",
            "metric_lookup",
            "比亚迪 2025 营业收入",
            "single_metric_query",
            "metric_lookup",
            "local_first",
        ),
        (
            "比亚迪 2025 年年报趋势怎么看？",
            "metric_trend_lookup",
            "比亚迪 2025 年年报趋势怎么看？",
            "trend_query",
            "metric_trend_lookup",
            "local_first",
        ),
        (
            "比亚迪 2025 年年报主要业务",
            "finance_kb_search",
            "比亚迪 2025 年报 主要业务",
            "annual_report_query",
            "finance_kb_search",
            "local_first",
        ),
    ],
)
def test_route_query_routes_glossary_table_trend_and_semantic_boundary(
    user_query: str,
    expected_tool_name: str,
    expected_canonical_query: str,
    expected_reason_code: str,
    expected_local_tool_name: str,
    expected_online_policy: str,
) -> None:
    decision = route_query(user_query)

    assert_decision(
        decision,
        route_status="routable",
        primary_tool_name=expected_tool_name,
        online_policy=expected_online_policy,
        canonical_query=expected_canonical_query,
        reason_code=expected_reason_code,
        preferred_local_tool_name=expected_local_tool_name,
        preferred_local_query=expected_canonical_query,
    )
