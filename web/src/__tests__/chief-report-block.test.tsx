import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ChiefReportBlock } from "../components/ChiefReportBlock";
import type { ProfessionalResearchChiefReportPayload } from "../types";

const payload: ProfessionalResearchChiefReportPayload = {
  card_type: "professional_research_chief_report",
  title: "总稿",
  report_text: "核心结论：主线偏空。\n\n预期差：市场仍在等待销量验证。",
  sections: [
    {
      section_key: "valuation_positioning",
      display_order: 4,
      title: "估值定位",
      body: "估值已压缩至历史低位，但同业溢价仍然存在。",
      source_analyst_roles: ["估值/同业分析师"],
      related_conflict_ids: ["C2"],
    },
    {
      section_key: "executive_conclusion",
      display_order: 1,
      title: "核心结论",
      body: "盈利承压与销量失速构成主线判断。",
      source_analyst_roles: ["基本面分析师", "预期差/事件分析师"],
      related_conflict_ids: ["C1"],
    },
    {
      section_key: "trading_structure",
      display_order: 5,
      title: "交易结构",
      body: "量能不足，反弹未能验证基本面反转。",
      source_analyst_roles: ["交易面分析师"],
      related_conflict_ids: ["C3"],
    },
  ],
};

describe("ChiefReportBlock", () => {
  afterEach(() => {
    cleanup();
  });

  it("sorts sections by display_order and toggles body visibility", () => {
    render(<ChiefReportBlock payload={payload} />);

    expect(screen.getByTestId("chief-report-block")).toBeInTheDocument();

    const sectionButtons = screen.getAllByRole("button", { name: /收起|展开/ });
    expect(sectionButtons).toHaveLength(3);

    const headings = screen.getAllByTestId("chief-report-section-title");
    expect(headings.map((node) => node.textContent)).toEqual(["核心结论", "估值定位", "交易结构"]);

    expect(screen.getByText("盈利承压与销量失速构成主线判断。")).toBeInTheDocument();
    const firstToggle = sectionButtons[0];
    fireEvent.click(firstToggle);
    expect(screen.queryByText("盈利承压与销量失速构成主线判断。")).not.toBeInTheDocument();
    expect(firstToggle).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(firstToggle);
    expect(screen.getByText("盈利承压与销量失速构成主线判断。")).toBeInTheDocument();
    expect(firstToggle).toHaveAttribute("aria-expanded", "true");
  });
});
