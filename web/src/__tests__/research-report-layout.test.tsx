import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ResearchReportLayout } from "../components/ResearchReportLayout";
import type { ProfessionalResearchRenderPayload } from "../types";

const payload: ProfessionalResearchRenderPayload = {
  chief_report_card: {
    card_type: "professional_research_chief_card",
    title: "比亚迪研报总览",
    company_name: "比亚迪",
    stock_code: "002594",
    signal_direction: "negative",
    signal_label: "偏空",
    report_title: "盈利收缩叠加销量失速，反转预期面临验证压力",
    executive_bullets: [
      "盈利规模收缩与现金流恶化同步出现，说明利润质量承压。",
      "一季度销量-30.01%挑战利润触底反转的定价假设。",
    ],
    core_debate: "核心争议是低估值能否抵消销量失速和现金流恶化。",
    summary: "盈利规模收缩与前瞻销量失速形成双重压力，估值低位仍需等待经营验证。",
    key_numbers_strip: [
      {
        metric_key: "net_profit",
        label: "归母净利",
        value: 326.19,
        unit: "亿元",
        value_display: "326.19亿元",
        period: "2025FY",
        comparison: {
          basis: "yoy",
          value: -18.97,
          value_display: "-18.97%",
          direction: "negative",
        },
        description: "低于预期",
        takeaway: "盈利规模继续收缩。",
        source_analyst_roles: ["基本面分析师"],
      },
      {
        metric_key: "cash_flow",
        label: "经营现金流",
        value: -55.69,
        unit: "%",
        value_display: "-55.69%",
        period: "2025FY",
        comparison: {
          basis: "yoy",
          value: -55.69,
          value_display: "-55.69%",
          direction: "negative",
        },
        description: "现金流承压",
        takeaway: "现金流承压明显。",
        source_analyst_roles: ["基本面分析师"],
      },
      {
        metric_key: "sales",
        label: "累计销量",
        value: -30.01,
        unit: "%",
        value_display: "-30.01%",
        period: "2026Q1",
        comparison: {
          basis: "yoy",
          value: -30.01,
          value_display: "-30.01%",
          direction: "negative",
        },
        description: "2026Q1",
        takeaway: "前瞻经营数据恶化。",
        source_analyst_roles: ["预期差/事件分析师"],
      },
      {
        metric_key: "pe_ttm",
        label: "PE",
        value: 29.01,
        unit: "倍",
        value_display: "29.01倍",
        period: "TTM",
        comparison: {
          basis: "vs_peer",
          value: 37.2,
          value_display: "+37.2%",
          direction: "negative",
        },
        description: "同业溢价",
        takeaway: "同业溢价仍存在。",
        source_analyst_roles: ["估值/同业分析师"],
      },
      {
        metric_key: "dividend",
        label: "现金分红",
        value: -73,
        unit: "%",
        value_display: "-73%",
        period: "2025FY",
        comparison: {
          basis: "yoy",
          value: -73,
          value_display: "-73%",
          direction: "negative",
        },
        takeaway: "资本配置转向保守。",
        source_analyst_roles: ["预期差/事件分析师"],
      },
    ],
  },
  chief_report_block: {
    card_type: "professional_research_chief_report",
    title: "总稿",
    report_title: "盈利收缩叠加销量失速，反转预期面临验证压力",
    executive_bullets: [
      "盈利规模收缩与现金流恶化同步出现，说明利润质量承压。",
      "一季度销量-30.01%挑战利润触底反转的定价假设。",
    ],
    core_debate: "核心争议是低估值能否抵消销量失速和现金流恶化。",
    sections: [
      {
        section_key: "valuation_positioning",
        display_order: 4,
        title: "估值定位",
        body: "历史分位偏低，但同业溢价与股本口径异常意味着低估值并不等于高安全边际。",
        source_analyst_roles: ["估值/同业分析师"],
        related_conflict_ids: ["C2"],
        evidence_items: [
          {
            evidence_id: "valuation_positioning-e1",
            text: "估值/同业分析师 evidence_items: PE为29.01倍且同业溢价+37.2%。",
            source: "section_reasoning",
            analyst_role: "估值/同业分析师",
            conflict_id: "C2",
          },
        ],
      },
      {
        section_key: "executive_conclusion",
        display_order: 1,
        title: "核心结论",
        body: "盈利承压与销量失速构成总判断，估值低位尚不足以证明基本面反转。",
        source_analyst_roles: ["基本面分析师", "预期差/事件分析师"],
        related_conflict_ids: ["C1"],
        evidence_items: [
          {
            evidence_id: "executive_conclusion-e1",
            text: "基本面分析师 evidence_items: 归母净利润同比-18.97%。",
            source: "section_reasoning",
            analyst_role: "基本面分析师",
            conflict_id: "C1",
          },
        ],
      },
      {
        section_key: "expectation_gap",
        display_order: 2,
        title: "预期差",
        body: "市场对利润触底与销量边际改善的假设，正被2026年一季度销量-30.01%的实际数据挑战。",
        source_analyst_roles: ["预期差/事件分析师"],
        related_conflict_ids: ["C2"],
        evidence_items: [
          {
            evidence_id: "expectation_gap-e1",
            text: "预期差/事件分析师 evidence_items: 一季度销量同比-30.01%。",
            source: "section_reasoning",
            analyst_role: "预期差/事件分析师",
            conflict_id: "C2",
          },
        ],
      },
      {
        section_key: "earnings_analysis",
        display_order: 3,
        title: "盈利分析",
        body: "净利润-18.97%与经营现金流-55.69%共同确认增收不增利，CFO/NP改善更像统计效应。",
        source_analyst_roles: ["基本面分析师"],
        related_conflict_ids: ["C1"],
        evidence_items: [
          {
            evidence_id: "earnings_analysis-e1",
            text: "基本面分析师 evidence_items: 经营现金流同比-55.69%。",
            source: "section_reasoning",
            analyst_role: "基本面分析师",
            conflict_id: "C1",
          },
        ],
      },
      {
        section_key: "trading_structure",
        display_order: 5,
        title: "交易结构",
        body: "量能背离与中期均线压制说明短线反弹并未验证基本面主线。",
        source_analyst_roles: ["交易面分析师"],
        related_conflict_ids: ["C4"],
        evidence_items: [],
      },
      {
        section_key: "risks_and_validation",
        display_order: 6,
        title: "风险与验证点",
        body: "若4月销量降幅不能收窄至15%以内，反转预期将继续下修；若连续两期销量与现金流同时改善，主线需重新评估。",
        source_analyst_roles: ["预期差/事件分析师", "基本面分析师"],
        related_conflict_ids: ["C1", "C2"],
        evidence_items: [],
      },
    ],
    report_text: "核心结论：盈利承压与销量失速构成总判断。",
  },
  analyst_cards: [
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "trading",
      display_order: 4,
      analyst_role: "交易面分析师",
      headline: "量能背离与中期压制并存",
      title: "交易面分析师",
      core_profile_sentence: "缩量反弹缺少量价共振，交易结构尚未确认基本面反转。",
      thesis: "反弹阶段量能不足，市场尚未用交易结构验证反转叙事。",
      body_paragraphs: ["交易面正文一。", "交易面正文二。"],
      evidence_items: ["上涨日均量低于下跌日均量。", "60日均线仍在下行。"],
      risk_notes: ["短线波动加剧。"],
      chief_analyst_memo: "交易结构只能作为验证层。",
    },
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "fundamental",
      display_order: 1,
      analyst_role: "基本面分析师",
      headline: "现金流覆盖比率改善但绝对规模恶化",
      title: "基本面分析师",
      core_profile_sentence: "现金流断崖使高杠杆从ROE放大器转为风险放大器。",
      thesis: "CFO/NP的被动改善掩盖不了净利润与经营现金流同步下滑的事实。",
      body_paragraphs: ["基本面正文一。", "基本面正文二。"],
      evidence_items: ["归母净利润同比-18.97%。", "经营现金流同比-55.69%。"],
      risk_notes: ["毛利率继续承压。"],
      chief_analyst_memo: "需在盈利分析中加入机制解释。",
    },
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "expectation_event",
      display_order: 3,
      analyst_role: "预期差/事件分析师",
      headline: "销量与分红双杀削弱反转叙事",
      title: "预期差/事件分析师",
      core_profile_sentence: "销量失速打破反转预期锚，分红收缩强化现金流谨慎信号。",
      thesis: "销量-30.01%与分红-73%意味着市场已定价的温和修复假设正在松动。",
      body_paragraphs: ["预期差正文一。", "预期差正文二。"],
      evidence_items: ["一季度销量同比-30.01%。", "现金分红同比-73%。"],
      risk_notes: ["后续月销量若回暖会削弱偏空结论。"],
      chief_analyst_memo: "预期差章节需要区分价格预期与经营现实。",
    },
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "valuation_peer",
      display_order: 2,
      analyst_role: "估值/同业分析师",
      headline: "历史分位低位与同业溢价并存",
      title: "估值/同业分析师",
      core_profile_sentence: "历史低分位只能解释估值回落，同业溢价仍要求利润修复兑现。",
      thesis: "低历史分位不能直接等同于低风险，37.2%的同业溢价仍要求更强的盈利修复证据。",
      body_paragraphs: ["估值正文一。", "估值正文二。"],
      evidence_items: ["PE为29.01倍。", "相对同业溢价+37.2%。"],
      risk_notes: ["估值压缩可能先于盈利改善。"],
      chief_analyst_memo: "估值定位需前置股本口径异常提示。",
    },
  ],
  conflict_adjudication_summary: [
    {
      conflict_id: "C1",
      severity: "high",
      adjudication_status: "resolved",
      decision: "CFO/NP改善被降级为统计效应解释。",
      impacted_analyst_roles: ["基本面分析师", "预期差/事件分析师"],
      impacted_section_keys: ["executive_conclusion", "earnings_analysis"],
      parties: [
        {
          role: "基本面分析师",
          dimension: "基本面分析师",
          signal: "现金流覆盖比率改善",
          evidence_items: ["基本面分析师 evidence_items: 经营现金流同比-55.69%。"],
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
        decision: "CFO/NP改善被降级为统计效应解释。",
        evidence_basis: ["基本面分析师 evidence_items: 经营现金流同比-55.69%。"],
        judgment: "现金流绝对规模恶化优先于比率改善。",
        conclusion: "盈利质量改善只能作为边界说明。",
        confidence_boundary: "若后续现金流恢复，需重新评估。",
      },
      impacted_sections: [
        { section_key: "executive_conclusion", title: "核心结论" },
        { section_key: "earnings_analysis", title: "盈利分析" },
      ],
    },
    {
      conflict_id: "C2",
      severity: "medium",
      adjudication_status: "resolved",
      decision: "估值框架保留，但需补充股本异常口径校准。",
      impacted_analyst_roles: ["估值/同业分析师", "预期差/事件分析师"],
      impacted_section_keys: ["expectation_gap", "valuation_positioning"],
      parties: [],
      resolution: {
        decision_type: "保留",
        decision: "估值框架保留，但需补充股本异常口径校准。",
        evidence_basis: ["估值/同业分析师 evidence_items: PE为29.01倍。"],
        judgment: "历史低分位和同业溢价需要同时呈现。",
        conclusion: "低估值不能直接等同于高安全边际。",
        confidence_boundary: "若盈利继续下修，估值分位解释力下降。",
      },
      impacted_sections: [
        { section_key: "expectation_gap", title: "预期差" },
        { section_key: "valuation_positioning", title: "估值定位" },
      ],
    },
  ],
  cards: [],
  display_blocks: [],
};

const markdownFirstReport = `# 高杠杆拐点确认：比亚迪2026Q1盈利质量与现金回收双杀

## 核心结论

比亚迪当前处于**风险确认与定价完成之间的过渡阶段**。**三重下行的递进结构揭示问题本质**，营收、利润与现金流同步承压。

## 预期锚的崩塌：从利润韧性到盈利弹性塌陷

利润韧性叙事被一季报打破，半年报成为关键验证窗口。

## 高杠杆的致命转换：从引擎到放大器

经营现金流/净利润降至0.70倍，杠杆从ROE放大器转为风险放大器。

## 估值定价的悬空状态：为未验证的修复支付预付款

PE与PB溢价仍在定价利润修复，但隐含利润与年化利润存在缺口。

## 交易结构的临界状态：方向选择待触发

量能脉冲失败，价格仍在103元多空分水岭附近。

## 风险验证与投资策略

| 验证维度 | 确认条件 | 证伪条件 |
| --- | --- | --- |
| 盈利修复 | 半年报降幅收窄 | 降幅维持高位 |
| 现金流恢复 | CFO/NP回升至1倍以上 | CFO/NP低于0.8倍 |`;

const compressedOverviewReport = `# 高杠杆拐点确认：比亚迪2026Q1盈利质量与现金回收双杀

## 核心结论

概述版：盈利、销量、现金流三线承压。

## 预期锚的崩塌：从利润韧性到盈利弹性塌陷

概述版：一季报打破利润韧性叙事。

## 高杠杆的致命转换：从引擎到放大器

概述版：高杠杆正在放大利润质量风险。

## 估值定价的悬空状态：为未验证的修复支付预付款

概述版：估值仍在预付修复预期。

## 交易结构的临界状态：方向选择待触发

概述版：交易结构尚未确认反转。

## 风险验证与投资策略

概述版：后续验证聚焦盈利修复与现金流恢复。`;

function readBlobText(blob: Blob) {
  if (typeof blob.text === "function") {
    return blob.text();
  }
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => resolve(String(reader.result ?? "")));
    reader.addEventListener("error", () => reject(reader.error));
    reader.readAsText(blob);
  });
}

describe("ResearchReportLayout", () => {
  beforeEach(() => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: vi.fn().mockResolvedValue(undefined),
      },
    });
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn().mockReturnValue("blob:professional-report"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    });
    Object.defineProperty(document, "execCommand", {
      configurable: true,
      value: vi.fn().mockReturnValue(true),
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    cleanup();
  });

  it("builds the report outline from free-form markdown headings, defaults to full overview, and slices section tabs", async () => {
    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            sections: [],
            report_markdown: markdownFirstReport,
            report_text: markdownFirstReport,
            source_report_markdown: markdownFirstReport,
          },
        }}
      />,
    );

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((node) => node.textContent)).toEqual([
      "主稿概览",
      "核心结论",
      "预期锚的崩塌：从利润韧性到盈利弹性塌陷",
      "高杠杆的致命转换：从引擎到放大器",
      "估值定价的悬空状态：为未验证的修复支付预付款",
      "交易结构的临界状态：方向选择待触发",
      "风险验证与投资策略",
    ]);
    expect(screen.queryByRole("tab", { name: "完整终稿" })).not.toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "盈利分析" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "盈利收缩叠加销量失速，反转预期面临验证压力" }),
    ).not.toBeInTheDocument();

    expect(screen.getByRole("tab", { name: "主稿概览" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("高杠杆的致命转换：从引擎到放大器");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("风险验证与投资策略");
    expect(screen.getByText("风险确认与定价完成之间的过渡阶段")).toBeInTheDocument();
    expect(screen.getByText("风险确认与定价完成之间的过渡阶段").tagName).toBe("STRONG");
    expect(screen.getByText("三重下行的递进结构揭示问题本质").tagName).toBe("STRONG");
    expect(screen.getByRole("table")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "高杠杆的致命转换：从引擎到放大器" }));
    expect(screen.getByRole("tab", { name: "高杠杆的致命转换：从引擎到放大器" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    const leveragePanel = screen.getByRole("tabpanel");
    expect(within(leveragePanel).getByRole("heading", { name: "高杠杆的致命转换：从引擎到放大器" })).toHaveAttribute(
      "data-active",
      "true",
    );
    expect(leveragePanel).toHaveTextContent("经营现金流/净利润降至0.70倍，杠杆从ROE放大器转为风险放大器。");
    expect(leveragePanel).not.toHaveTextContent("比亚迪当前处于");
    expect(leveragePanel).not.toHaveTextContent("核心结论");
    expect(leveragePanel).not.toHaveTextContent("风险验证与投资策略");
    expect(within(leveragePanel).queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByTestId("research-report-evidence-sidebar")).toHaveTextContent("经营现金流同比-55.69%");

    fireEvent.click(screen.getByRole("tab", { name: "风险验证与投资策略" }));
    const riskPanel = screen.getByRole("tabpanel");
    expect(within(riskPanel).getByRole("heading", { name: "风险验证与投资策略" })).toHaveAttribute(
      "data-active",
      "true",
    );
    expect(within(riskPanel).getByRole("table")).toBeInTheDocument();
    expect(within(riskPanel).getByText("验证维度")).toBeInTheDocument();
    expect(within(riskPanel).queryByText("| --- | --- | --- |")).not.toBeInTheDocument();
    expect(riskPanel).not.toHaveTextContent("比亚迪当前处于");
    expect(riskPanel).not.toHaveTextContent("经营现金流/净利润降至0.70倍");
    expect(screen.getByTestId("research-report-evidence-sidebar")).toHaveTextContent("一季度销量同比-30.01%");

    fireEvent.click(screen.getByRole("button", { name: "复制终稿" }));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(markdownFirstReport);

    fireEvent.click(screen.getByRole("button", { name: "导出 Markdown" }));
    expect(URL.createObjectURL).toHaveBeenCalled();
    const exportedBlob = vi.mocked(URL.createObjectURL).mock.calls[0]?.[0] as Blob;
    await expect(readBlobText(exportedBlob)).resolves.toBe(markdownFirstReport);
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled();
  });

  it("disables copy and export when source markdown is missing and keeps report markdown as overview only", () => {
    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            sections: [],
            report_markdown: compressedOverviewReport,
            report_text: compressedOverviewReport,
            source_report_markdown: undefined,
          },
        }}
      />,
    );

    expect(screen.getByRole("tab", { name: "主稿概览" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("概述版：盈利、销量、现金流三线承压。");
    expect(screen.queryByRole("tab", { name: "核心结论" })).not.toBeInTheDocument();
    expect(screen.getByText("原始终稿未生成")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "复制终稿" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "导出 Markdown" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "复制终稿" }));
    fireEvent.click(screen.getByRole("button", { name: "导出 Markdown" }));
    expect(navigator.clipboard.writeText).not.toHaveBeenCalled();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("copies and exports the uncompressed source markdown even when the overview markdown is compressed", async () => {
    const rawSourceMarkdown = `\n${markdownFirstReport}\n\n`;

    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            sections: [],
            report_markdown: compressedOverviewReport,
            report_text: compressedOverviewReport,
            source_report_markdown: rawSourceMarkdown,
          } as ProfessionalResearchRenderPayload["chief_report_block"] & { source_report_markdown: string },
        }}
      />,
    );

    expect(screen.getByRole("tab", { name: "主稿概览" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("概述版：盈利、销量、现金流三线承压。");
    expect(screen.getByRole("tabpanel")).not.toHaveTextContent("营收、利润与现金流同步承压。");

    fireEvent.click(screen.getByRole("button", { name: "复制终稿" }));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(rawSourceMarkdown);
    expect(navigator.clipboard.writeText).not.toHaveBeenCalledWith(compressedOverviewReport);

    fireEvent.click(screen.getByRole("button", { name: "导出 Markdown" }));
    const exportedBlob = vi.mocked(URL.createObjectURL).mock.calls[0]?.[0] as Blob;
    await expect(readBlobText(exportedBlob)).resolves.toBe(rawSourceMarkdown);
  });

  it("falls back to textarea copy when clipboard write permission is denied", async () => {
    vi.mocked(navigator.clipboard.writeText).mockRejectedValueOnce(new Error("permission denied"));

    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            report_markdown: compressedOverviewReport,
            source_report_markdown: markdownFirstReport,
          },
        }}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "复制终稿" }));

    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(markdownFirstReport);
    await waitFor(() => expect(document.execCommand).toHaveBeenCalledWith("copy"));
    expect(document.querySelector("textarea")).not.toBeInTheDocument();
  });

  it("does not use report markdown headings as section tabs when source markdown is missing", () => {
    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            report_markdown: "# 单章深度报告\n\n## 单一判断\n\n单章 Markdown 仍是主稿权威来源。",
          },
        }}
      />,
    );

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((node) => node.textContent)).toEqual([
      "主稿概览",
      "核心结论",
      "预期差",
      "盈利分析",
      "估值定位",
      "交易结构",
      "风险与验证点",
    ]);
    expect(screen.getByRole("tab", { name: "主稿概览" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("tab", { name: "完整终稿" })).not.toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "单一判断" })).not.toBeInTheDocument();

    expect(screen.getByRole("tabpanel")).toHaveTextContent("单章 Markdown 仍是主稿权威来源。");
    fireEvent.click(screen.getByRole("tab", { name: "预期差" }));
    expect(screen.getByTestId("research-report-section-body")).toHaveTextContent(
      "市场对利润触底与销量边际改善的假设，正被2026年一季度销量-30.01%的实际数据挑战。",
    );
  });

  it("keeps repeated source markdown headings on distinct anchors and active states", () => {
    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            sections: [],
            report_markdown: "# 概览\n\n## 核心结论\n\n压缩概览。",
            source_report_markdown: "# 重复标题测试\n\n## 核心结论\n\n第一段。\n\n## 核心结论\n\n第二段。",
          },
        }}
      />,
    );

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((node) => node.textContent)).toEqual(["主稿概览", "核心结论", "核心结论"]);
    expect(screen.getByRole("tab", { name: "主稿概览" })).toHaveAttribute("aria-selected", "true");

    const repeatedTabs = screen.getAllByRole("tab", { name: "核心结论" });
    expect(repeatedTabs).toHaveLength(2);
    expect(screen.getAllByRole("heading", { name: "核心结论" })).toHaveLength(1);

    fireEvent.click(repeatedTabs[0]);
    const firstRepeatedHeading = screen.getByRole("heading", { name: "核心结论" });
    expect(firstRepeatedHeading).toHaveAttribute("id", "research-report-markdown-核心结论");
    expect(firstRepeatedHeading).toHaveAttribute("data-active", "true");
    expect(screen.getByText("第一段。")).toBeInTheDocument();
    expect(screen.queryByText("第二段。")).not.toBeInTheDocument();

    fireEvent.click(repeatedTabs[1]);
    expect(repeatedTabs[1]).toHaveAttribute("aria-selected", "true");
    const updatedRepeatedHeading = screen.getByRole("heading", { name: "核心结论" });
    expect(updatedRepeatedHeading).toHaveAttribute("id", "research-report-markdown-核心结论-2");
    expect(updatedRepeatedHeading).toHaveAttribute("data-active", "true");
    expect(screen.queryByText("第一段。")).not.toBeInTheDocument();
    expect(screen.getByText("第二段。")).toBeInTheDocument();
  });

  it("renders the split research layout, sorts sections and analysts, and switches tabs and analyst disclosures", () => {
    render(<ResearchReportLayout renderPayload={payload} />);

    expect(screen.getByTestId("research-report-layout")).toBeInTheDocument();
    expect(screen.getByText("比亚迪")).toBeInTheDocument();
    expect(screen.getByText("002594")).toBeInTheDocument();
    expect(screen.getByText("偏空")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "盈利收缩叠加销量失速，反转预期面临验证压力" }).length).toBeGreaterThan(0);
    expect(screen.getByText("盈利规模收缩与现金流恶化同步出现，说明利润质量承压。")).toBeInTheDocument();
    expect(screen.getByText("一季度销量-30.01%挑战利润触底反转的定价假设。")).toBeInTheDocument();
    expect(screen.getByText("核心争议是低估值能否抵消销量失速和现金流恶化。")).toBeInTheDocument();
    expect(screen.queryByText("盈利规模收缩与前瞻销量失速形成双重压力，估值低位仍需等待经营验证。")).not.toBeInTheDocument();

    const metrics = screen.getAllByTestId("research-report-metric");
    expect(metrics).toHaveLength(4);
    expect(screen.getByText("326.19亿元")).toBeInTheDocument();
    expect(within(metrics[0]).getByText("低于预期")).toBeInTheDocument();
    expect(within(metrics[0]).queryByText("-18.97%")).not.toBeInTheDocument();
    expect(within(metrics[1]).getByText("-55.69%")).toBeInTheDocument();
    expect(within(metrics[1]).getAllByText("-55.69%")).toHaveLength(1);
    expect(within(metrics[1]).getByText("现金流承压")).toBeInTheDocument();
    expect(within(metrics[1]).queryByText("现金流承压明显。")).not.toBeInTheDocument();
    expect(within(metrics[3]).getByText("29.01倍")).toBeInTheDocument();
    expect(within(metrics[3]).getByText("同业溢价")).toBeInTheDocument();
    expect(within(metrics[3]).queryByText("+37.2%")).not.toBeInTheDocument();
    expect(metrics[3].querySelector(".research-report-layout-metric-change")).toBeNull();
    expect(screen.queryByText("现金分红")).not.toBeInTheDocument();
    expect(screen.getByText("CFO/NP的被动改善掩盖不了净利润与经营现金流同步下滑的事实。")).toBeInTheDocument();
    expect(screen.getByText("归母净利润同比-18.97%。")).toBeInTheDocument();
    expect(screen.getByText("基本面正文一。")).toBeInTheDocument();

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((node) => node.textContent)).toEqual([
      "主稿概览",
      "核心结论",
      "预期差",
      "盈利分析",
      "估值定位",
      "交易结构",
      "风险与验证点",
    ]);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("research-report-full-markdown")).toHaveTextContent("盈利承压与销量失速构成总判断");
    expect(screen.getByText("原始终稿未生成")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "复制终稿" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "导出 Markdown" })).toBeDisabled();

    fireEvent.click(screen.getByRole("tab", { name: "核心结论" }));
    expect(screen.getByRole("tabpanel")).toHaveTextContent("来源：基本面分析师、预期差/事件分析师");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("冲突：C1");
    expect(screen.getByTestId("research-report-section-body")).toHaveTextContent(
      "盈利承压与销量失速构成总判断，估值低位尚不足以证明基本面反转。",
    );

    fireEvent.keyDown(screen.getByRole("tab", { name: "核心结论" }), { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "预期差" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("research-report-section-body")).toHaveTextContent(
      "市场对利润触底与销量边际改善的假设，正被2026年一季度销量-30.01%的实际数据挑战。",
    );

    fireEvent.keyDown(screen.getByRole("tab", { name: "预期差" }), { key: "Home" });
    expect(screen.getByRole("tab", { name: "主稿概览" })).toHaveAttribute("aria-selected", "true");

    fireEvent.click(screen.getByRole("tab", { name: "估值定位" }));
    expect(screen.getByTestId("research-report-section-body")).toHaveTextContent(
      "历史分位偏低，但同业溢价与股本口径异常意味着低估值并不等于高安全边际。",
    );

    const analystButtons = screen.getAllByTestId("research-report-analyst-toggle");
    expect(analystButtons).toHaveLength(4);
    expect(within(analystButtons[0]).getByText("基本面分析师")).toBeInTheDocument();
    expect(within(analystButtons[0]).getByText("现金流覆盖比率改善但绝对规模恶化")).toBeInTheDocument();
    expect(within(analystButtons[0]).getByText("2 证据 · 1 风险")).toBeInTheDocument();
    expect(within(analystButtons[1]).getByText("估值/同业分析师")).toBeInTheDocument();
    expect(within(analystButtons[2]).getByText("预期差/事件分析师")).toBeInTheDocument();
    expect(within(analystButtons[3]).getByText("交易面分析师")).toBeInTheDocument();
    expect(analystButtons[0]).toHaveAttribute("aria-expanded", "true");
    expect(analystButtons[0].getAttribute("aria-controls")).toMatch(/research-report-r\d+-analyst-panel-fundamental/);

    const valuationButton = screen.getByRole("button", { name: /估值\/同业分析师\s+历史分位低位与同业溢价并存/ });
    const fundamentalButton = screen.getByRole("button", { name: /基本面分析师\s+现金流覆盖比率改善但绝对规模恶化/ });

    fireEvent.click(valuationButton);
    expect(valuationButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("低历史分位不能直接等同于低风险，37.2%的同业溢价仍要求更强的盈利修复证据。")).toBeInTheDocument();
    expect(screen.getByText("估值正文一。")).toBeInTheDocument();
    expect(screen.getByText("估值正文二。")).toBeInTheDocument();
    expect(screen.getByText("PE为29.01倍。")).toBeInTheDocument();
    expect(screen.getByText("相对同业溢价+37.2%。")).toBeInTheDocument();
    expect(screen.getByText("估值压缩可能先于盈利改善。")).toBeInTheDocument();
    expect(screen.getByText("估值定位需前置股本口径异常提示。")).toBeInTheDocument();
    expect(screen.getByText("CFO/NP的被动改善掩盖不了净利润与经营现金流同步下滑的事实。")).toBeInTheDocument();
    expect(screen.queryByText("历史分位偏低与同业溢价并存，市场仍在押注利润修复。")).not.toBeInTheDocument();
    expect(fundamentalButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("基本面正文二。")).toBeInTheDocument();
    expect(screen.getByText("经营现金流同比-55.69%。")).toBeInTheDocument();
    expect(screen.getByText("毛利率继续承压。")).toBeInTheDocument();
    expect(screen.getByText("需在盈利分析中加入机制解释。")).toBeInTheDocument();

    fireEvent.click(valuationButton);
    expect(valuationButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("估值正文一。")).not.toBeInTheDocument();
    expect(screen.getByText("基本面正文一。")).toBeInTheDocument();

    fireEvent.click(fundamentalButton);
    expect(fundamentalButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("基本面正文一。")).not.toBeInTheDocument();
    expect(screen.queryByText("CFO/NP的被动改善掩盖不了净利润与经营现金流同步下滑的事实。")).not.toBeInTheDocument();

    expect(screen.getByText("C1 高优先级")).toBeInTheDocument();
    expect(screen.getByText("C2 中优先级")).toBeInTheDocument();
    expect(screen.getAllByText("已裁决")).toHaveLength(2);
    expect(screen.getByText("CFO/NP改善被降级为统计效应解释。")).toBeInTheDocument();
    expect(screen.getByText("现金流覆盖比率改善")).toBeInTheDocument();
    expect(screen.getByText("现金流绝对规模恶化优先于比率改善。")).toBeInTheDocument();
    expect(screen.getByText("影响：核心结论、盈利分析")).toBeInTheDocument();
    expect(screen.getByText("估值框架保留，但需补充股本异常口径校准。")).toBeInTheDocument();
  });

  it("shows section evidence and supports copy and markdown export from the source report", () => {
    const sourceMarkdownFromSections = `# 盈利收缩叠加销量失速，反转预期面临验证压力

## 核心结论

盈利承压与销量失速构成总判断。

## 预期差

一季度销量-30.01%挑战利润触底反转的定价假设。`;

    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            source_report_markdown: sourceMarkdownFromSections,
          },
        }}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "核心结论" }));
    const evidenceSidebar = screen.getByTestId("research-report-evidence-sidebar");
    expect(evidenceSidebar).toHaveTextContent("归母净利润同比-18.97%");

    fireEvent.click(screen.getByRole("tab", { name: "预期差" }));
    expect(evidenceSidebar).toHaveTextContent("一季度销量同比-30.01%");

    fireEvent.click(screen.getByRole("button", { name: "复制终稿" }));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringContaining("## 核心结论"));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringContaining("## 预期差"));

    fireEvent.click(screen.getByRole("button", { name: "导出 Markdown" }));
    expect(URL.createObjectURL).toHaveBeenCalled();
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled();
  });

  it("disables copy and markdown export when source and report markdown are missing", () => {
    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_block: {
            ...payload.chief_report_block,
            report_markdown: undefined,
            report_text: "核心结论：短摘要不应覆盖完整导出。",
          },
        }}
      />,
    );

    expect(screen.getByRole("button", { name: "复制终稿" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "导出 Markdown" })).toBeDisabled();
    expect(screen.getByText("原始终稿未生成")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "复制终稿" }));
    fireEvent.click(screen.getByRole("button", { name: "导出 Markdown" }));
    expect(navigator.clipboard.writeText).not.toHaveBeenCalled();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("does not repeat summary when it matches the first executive bullet", () => {
    const duplicatedSummary = payload.chief_report_block.executive_bullets?.[0] ?? "";

    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_card: {
            ...payload.chief_report_card,
            summary: duplicatedSummary,
          },
        }}
      />,
    );

    expect(screen.getAllByText(duplicatedSummary)).toHaveLength(1);
  });

  it("hides the conflict summary area when there are no conflict items", () => {
    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          conflict_adjudication_summary: [],
        }}
      />,
    );

    expect(screen.queryByTestId("research-report-conflict-summary")).not.toBeInTheDocument();
  });

  it("uses comparison direction only as metric signal styling without rendering comparison values", () => {
    render(
      <ResearchReportLayout
        renderPayload={{
          ...payload,
          chief_report_card: {
            ...payload.chief_report_card,
            key_numbers_strip: payload.chief_report_card.key_numbers_strip.map((metric, index) => ({
              ...metric,
              comparison: {
                ...metric.comparison,
                direction: (["positive", "negative", "neutral", "mixed"] as const)[index] ?? metric.comparison.direction,
              },
            })),
          },
        }}
      />,
    );

    const metrics = screen.getAllByTestId("research-report-metric");

    expect(metrics[0]).toHaveClass("is-positive");
    expect(metrics[1]).toHaveClass("is-negative");
    expect(metrics[2]).toHaveClass("is-neutral");
    expect(metrics[3]).toHaveClass("is-mixed");
    expect(within(metrics[0]).getByText("正向信号")).toHaveClass("research-report-layout-visually-hidden");
    expect(within(metrics[1]).getByText("负向信号")).toHaveClass("research-report-layout-visually-hidden");
    expect(within(metrics[3]).getByText("分化信号")).toHaveClass("research-report-layout-visually-hidden");
    expect(within(metrics[0]).getByTestId("research-report-metric-reading")).toHaveTextContent("326.19亿元低于预期");
    expect(within(metrics[0]).getByText("326.19亿元")).toBeInTheDocument();
    expect(within(metrics[0]).getByText("低于预期")).toBeInTheDocument();
    expect(within(metrics[0]).queryByText("-18.97%")).not.toBeInTheDocument();
    expect(within(metrics[3]).queryByText("+37.2%")).not.toBeInTheDocument();
  });

  it("moves between conflicts and impacted sections with real buttons and focus targets", () => {
    render(<ResearchReportLayout renderPayload={payload} />);

    const conflictTwoButton = screen.getByRole("button", { name: /C2 中优先级/ });
    fireEvent.click(conflictTwoButton);

    const expectationTab = screen.getByRole("tab", { name: "预期差" });
    expect(expectationTab).toHaveAttribute("aria-selected", "true");
    expect(expectationTab).toHaveFocus();
    expect(screen.getByTestId("research-report-section-body")).toHaveTextContent(
      "市场对利润触底与销量边际改善的假设，正被2026年一季度销量-30.01%的实际数据挑战。",
    );

    const sectionConflictButton = within(screen.getByRole("tabpanel")).getByRole("button", { name: "C2" });
    fireEvent.click(sectionConflictButton);

    expect(conflictTwoButton).toHaveFocus();
  });

  it("scopes conflict focus ids per report instance", () => {
    render(
      <>
        <ResearchReportLayout renderPayload={payload} />
        <ResearchReportLayout
          renderPayload={{
            ...payload,
            chief_report_card: {
              ...payload.chief_report_card,
              company_name: "第二份研报",
            },
          }}
        />
      </>,
    );

    const secondReport = screen.getByText("第二份研报").closest(".research-report-layout");
    expect(secondReport).not.toBeNull();

    const secondConflictTwoButton = within(secondReport as HTMLElement).getByRole("button", { name: /C2 中优先级/ });
    fireEvent.click(secondConflictTwoButton);
    expect(within(secondReport as HTMLElement).getByRole("tab", { name: "预期差" })).toHaveFocus();

    const secondSectionConflictButton = within(secondReport as HTMLElement).getByRole("button", { name: "C2" });
    fireEvent.click(secondSectionConflictButton);
    expect(secondConflictTwoButton).toHaveFocus();
  });

  it("renders analyst cards as compact research workpaper grids", () => {
    render(<ResearchReportLayout renderPayload={payload} />);

    const fundamentalPanel = screen.getByRole("region", {
      name: /基本面分析师\s+现金流覆盖比率改善但绝对规模恶化/,
    });
    const workpaperGrid = within(fundamentalPanel).getByTestId("research-report-analyst-workpaper-grid");
    const workpaperSections = within(workpaperGrid).getAllByTestId("research-report-analyst-workpaper-section");

    expect(within(fundamentalPanel).getByText("现金流断崖使高杠杆从ROE放大器转为风险放大器。")).toBeInTheDocument();
    expect(workpaperSections).toHaveLength(3);
    expect(within(workpaperSections[0]).getByText("证据")).toBeInTheDocument();
    expect(within(workpaperSections[1]).getByText("风险")).toBeInTheDocument();
    expect(within(workpaperSections[2]).getByText("总稿处理")).toBeInTheDocument();
    expect(within(workpaperGrid).getByText("归母净利润同比-18.97%。")).toBeInTheDocument();
    expect(within(workpaperGrid).getByText("毛利率继续承压。")).toBeInTheDocument();
    expect(within(workpaperGrid).getByText("需在盈利分析中加入机制解释。")).toBeInTheDocument();
  });
});
