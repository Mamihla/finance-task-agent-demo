import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { AnalystCard } from "../components/AnalystCard";
import { AnalystCardList } from "../components/AnalystCardList";
import type { ProfessionalResearchAnalystCardPayload } from "../types";

const cards: ProfessionalResearchAnalystCardPayload[] = [
  {
    card_type: "professional_research_analyst_card",
    analyst_key: "trading",
    display_order: 4,
    analyst_role: "交易面分析师",
    headline: "反弹量能不足，交易结构仍偏弱",
    title: "交易卡片",
    thesis: "量价背离意味着市场对基本面反转仍未形成一致预期。",
    body_paragraphs: ["第一段正文。", "第二段正文。"],
    evidence_items: ["证据一", "证据二", "证据三"],
    risk_notes: ["若放量突破关键阻力位，弱势判断可能被修正。", "若行业情绪继续走弱，支撑位失守风险上升。"],
    chief_analyst_memo: "继续观察量价共振。",
  },
  {
    card_type: "professional_research_analyst_card",
    analyst_key: "fundamental",
    display_order: 1,
    analyst_role: "基本面分析师",
    headline: "盈利质量承压但核心现金流仍有韧性",
    title: "基本面卡片",
    thesis: "利润收缩与现金回收错位并存，核心矛盾在于绝对现金流下滑快于市场预期。",
    body_paragraphs: ["基本面第一段。", "基本面第二段。"],
    evidence_items: ["ROE 维持高位。", "经营现金流同比下降。", "利润率收窄。"],
    risk_notes: ["若价格战延续，盈利压力可能继续放大。", "若销量恢复慢于预期，现金流修复会延后。"],
    chief_analyst_memo: "主线仍要围绕盈利兑现。 ",
  },
  {
    card_type: "professional_research_analyst_card",
    analyst_key: "valuation_peer",
    display_order: 3,
    analyst_role: "估值/同业分析师",
    headline: "估值溢价仍在，但收敛速度开始放慢",
    title: "估值卡片",
    thesis: "同业估值修复后，公司的相对溢价缺少进一步扩张的催化。",
    body_paragraphs: ["估值第一段。", "估值第二段。"],
    evidence_items: ["PE(TTM) 仍高于主要同业。", "PEG 修复斜率弱于历史均值。"],
    risk_notes: ["若高端化兑现超预期，溢价可能重新扩张。"],
    chief_analyst_memo: "估值部分需要和基本面兑现一起看。",
  },
];

describe("AnalystCard", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders role, headline, thesis, evidence, and risks while keeping body paragraphs collapsed until expanded", () => {
    render(<AnalystCard payload={cards[0]} />);

    expect(screen.getByTestId("analyst-card")).toBeInTheDocument();
    expect(screen.getByText("交易面分析师")).toBeInTheDocument();
    expect(screen.getByText("反弹量能不足，交易结构仍偏弱")).toBeInTheDocument();
    expect(screen.getByText("量价背离意味着市场对基本面反转仍未形成一致预期。")).toBeInTheDocument();

    expect(screen.getByText("证据一")).toBeInTheDocument();
    expect(screen.getByText("证据二")).toBeInTheDocument();
    expect(screen.getByText("证据三")).toBeInTheDocument();
    expect(screen.getByText("若放量突破关键阻力位，弱势判断可能被修正。")).toBeInTheDocument();
    expect(screen.getByText("若行业情绪继续走弱，支撑位失守风险上升。")).toBeInTheDocument();
    expect(screen.queryByTestId("analyst-card-body")).not.toBeInTheDocument();

    const toggleButton = screen.getByRole("button", { name: "展开" });
    expect(toggleButton).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(toggleButton);

    expect(screen.getByText("证据一")).toBeInTheDocument();
    expect(screen.getByText("证据二")).toBeInTheDocument();
    expect(screen.getByText("证据三")).toBeInTheDocument();
    const riskItems = screen.getAllByTestId("analyst-card-risk-item");
    expect(riskItems).toHaveLength(2);
    expect(riskItems[0]).toHaveClass("is-caution");
    expect(riskItems[1]).toHaveClass("is-alert");
    expect(screen.getByTestId("analyst-card-body")).toBeInTheDocument();
    expect(screen.getByText("第一段正文。")).toBeInTheDocument();
    expect(screen.getByText("第二段正文。")).toBeInTheDocument();
    expect(toggleButton).toHaveAttribute("aria-expanded", "true");
  });
});

describe("AnalystCardList", () => {
  afterEach(() => {
    cleanup();
  });

  it("sorts cards by display_order and renders every card", () => {
    render(<AnalystCardList cards={cards} />);

    expect(screen.getByTestId("analyst-card-list")).toBeInTheDocument();
    expect(screen.getAllByTestId("analyst-card")).toHaveLength(3);

    const renderedRoles = screen.getAllByText(/分析师$/).map((node) => node.textContent);
    expect(renderedRoles).toEqual(["基本面分析师", "估值/同业分析师", "交易面分析师"]);
    expect(screen.getByText("盈利质量承压但核心现金流仍有韧性")).toBeInTheDocument();
    expect(screen.getByText("估值溢价仍在，但收敛速度开始放慢")).toBeInTheDocument();
    expect(screen.getByText("反弹量能不足，交易结构仍偏弱")).toBeInTheDocument();
  });
});
