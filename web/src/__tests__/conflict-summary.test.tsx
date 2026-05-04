import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ConflictSummary } from "../components/ConflictSummary";
import type { ProfessionalResearchConflictAdjudicationSummaryItem } from "../types";

const items: ProfessionalResearchConflictAdjudicationSummaryItem[] = [
  {
    conflict_id: "C1",
    severity: "high",
    adjudication_status: "resolved",
    decision: "保留偏空主线，盈利质量改善信号仅作为补充。",
    impacted_analyst_roles: ["基本面分析师", "预期差/事件分析师"],
    impacted_section_keys: ["executive_conclusion", "earnings_analysis"],
    parties: [
      {
        role: "基本面分析师",
        dimension: "基本面分析师",
        signal: "现金流覆盖比率改善",
        evidence_items: ["基本面分析师 evidence_items: CFO/NP 环比改善。"],
      },
      {
        role: "预期差/事件分析师",
        dimension: "预期差/事件分析师",
        signal: "销量失速削弱反转叙事",
        evidence_items: ["预期差/事件分析师 evidence_items: 一季度销量同比-30.01%。"],
      },
    ],
    resolution: {
      decision_type: "降级",
      decision: "保留偏空主线，盈利质量改善信号仅作为补充。",
      evidence_basis: ["预期差/事件分析师 evidence_items: 一季度销量同比-30.01%。"],
      judgment: "前瞻销量下滑权重高于比率改善。",
      conclusion: "盈利质量改善只能作为边界说明。",
      confidence_boundary: "若后续销量修复，则重新评估。",
    },
    impacted_sections: [
      { section_key: "executive_conclusion", title: "核心结论" },
      { section_key: "earnings_analysis", title: "盈利分析" },
    ],
  },
  {
    conflict_id: "C2",
    severity: "medium",
    adjudication_status: "partially_resolved",
    decision: "估值低位成立，但需补充历史分位的口径校准。",
    impacted_analyst_roles: ["估值/同业分析师"],
    impacted_section_keys: ["valuation_positioning"],
  },
];

describe("ConflictSummary", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders conflict items and toggles impacted analyst and section details", () => {
    render(<ConflictSummary items={items} />);

    expect(screen.getByTestId("conflict-summary")).toBeInTheDocument();
    expect(screen.getByText("冲突裁决")).toBeInTheDocument();
    expect(screen.getByText("C1")).toBeInTheDocument();
    expect(screen.getByText("resolved")).toBeInTheDocument();
    expect(screen.getByText("保留偏空主线，盈利质量改善信号仅作为补充。")).toBeInTheDocument();

    const severityBadges = screen.getAllByTestId("conflict-summary-severity");
    expect(severityBadges[0]).toHaveClass("is-high");
    expect(severityBadges[1]).toHaveClass("is-medium");

    expect(screen.queryByText("基本面分析师")).not.toBeInTheDocument();
    expect(screen.queryByText("executive_conclusion")).not.toBeInTheDocument();

    const toggleButton = screen.getAllByRole("button", { name: /展开|收起/ })[0];
    expect(toggleButton).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(toggleButton);

    expect(screen.getByText("基本面分析师")).toBeInTheDocument();
    expect(screen.getByText("预期差/事件分析师")).toBeInTheDocument();
    expect(screen.getByText("现金流覆盖比率改善")).toBeInTheDocument();
    expect(screen.getByText(/一季度销量同比-30.01%。/)).toBeInTheDocument();
    expect(screen.getByText("前瞻销量下滑权重高于比率改善。")).toBeInTheDocument();
    expect(screen.getByText("盈利质量改善只能作为边界说明。")).toBeInTheDocument();
    expect(screen.getByText("核心结论")).toBeInTheDocument();
    expect(screen.getByText("盈利分析")).toBeInTheDocument();
    expect(screen.getByText(/executive_conclusion/)).toBeInTheDocument();
    expect(screen.getByText(/earnings_analysis/)).toBeInTheDocument();
    expect(toggleButton).toHaveAttribute("aria-expanded", "true");
  });
});
