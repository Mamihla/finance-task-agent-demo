import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ChiefReportCard } from "../components/ChiefReportCard";
import type { ProfessionalResearchChiefCardPayload } from "../types";

const payload: ProfessionalResearchChiefCardPayload & { stock_code: string } = {
  card_type: "professional_research_chief_card",
  title: "比亚迪研报总览",
  company_name: "比亚迪",
  stock_code: "002594",
  signal_direction: "positive",
  signal_label: "偏多",
  summary: "盈利承压与估值低位并存，市场正在等待销量修复验证。",
  key_numbers_strip: [
    {
      metric_key: "roe_avg",
      label: "ROE",
      value: 15.12,
      unit: "%",
      value_display: "15.12%",
      period: "2025Q4",
      comparison: {
        basis: "absolute",
        value: 0,
        value_display: "绝对值口径",
        direction: "positive",
      },
      takeaway: "盈利能力仍是主线支撑。",
      source_analyst_roles: ["基本面分析师"],
    },
    {
      metric_key: "pe_ttm",
      label: "PE(TTM)",
      value: 29.01,
      unit: "倍",
      value_display: "29.01倍",
      period: "最新",
      comparison: {
        basis: "vs_peer",
        value: 37.2,
        value_display: "+37.2% vs 同业",
        direction: "negative",
      },
      takeaway: "估值仍有同业溢价。",
      source_analyst_roles: ["估值/同业分析师"],
    },
    {
      metric_key: "sales_yoy",
      label: "销量同比",
      value: -30.01,
      unit: "%",
      value_display: "-30.01%",
      period: "2026Q1",
      comparison: {
        basis: "yoy",
        value: -30.01,
        value_display: "-30.01% YoY",
        direction: "negative",
      },
      takeaway: "前瞻经营压力显性化。",
      source_analyst_roles: ["预期差/事件分析师"],
    },
    {
      metric_key: "avg_volume",
      label: "上涨日均量",
      value: 5923,
      unit: "万股",
      value_display: "5923万股",
      period: "近20日",
      comparison: {
        basis: "vs_expectation",
        value: -2.3,
        value_display: "低于下跌日 2.3%",
        direction: "mixed",
      },
      takeaway: "反弹量能不足。",
      source_analyst_roles: ["交易面分析师"],
    },
  ],
};

describe("ChiefReportCard", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders company summary, signal badge, and key number cards", () => {
    render(<ChiefReportCard payload={payload} />);

    expect(screen.getByTestId("chief-report-card")).toBeInTheDocument();
    expect(screen.getByText("比亚迪")).toBeInTheDocument();
    expect(screen.getByText("002594")).toBeInTheDocument();
    expect(screen.getByText("偏多")).toBeInTheDocument();
    expect(screen.getByText("盈利承压与估值低位并存，市场正在等待销量修复验证。")).toBeInTheDocument();

    const signalBadge = screen.getByTestId("chief-report-signal");
    expect(signalBadge).toHaveClass("is-positive");

    const metricCards = screen.getAllByTestId("chief-report-metric-card");
    expect(metricCards).toHaveLength(4);
    expect(screen.getByText("ROE")).toBeInTheDocument();
    expect(screen.getByText("15.12%")).toBeInTheDocument();
    expect(screen.getByText("绝对值口径")).toBeInTheDocument();
    expect(screen.getByText("+37.2% vs 同业")).toBeInTheDocument();
    expect(screen.getByText("-30.01% YoY")).toBeInTheDocument();
    expect(screen.getByText("低于下跌日 2.3%")).toBeInTheDocument();
  });
});
