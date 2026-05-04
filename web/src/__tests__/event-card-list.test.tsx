import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { EventCardList } from "../components/EventCardList";
import type { EventCardListPayload } from "../types";

const payload: EventCardListPayload = {
  card_type: "event_card_list",
  title: "宁德时代 关联交易公告",
  subtitle: "默认展示最近 2 条关联交易公告",
  company_name: "宁德时代",
  event_type: "关联交易",
  query: "宁德时代最近有没有关联交易公告？",
  total_hits: 2,
  display_count: 2,
  cards: [
    {
      event_id: "notice-2_related_party",
      event_type: "关联交易",
      announcement_title: "宁德时代关于关联交易的公告",
      announcement_date: "2026-04-10",
      summary: "公司与关联方签署采购框架协议。",
      risk_tips: ["关注交易定价公允性。", "净资产占比未披露，暂无法据此判断重大性。"],
      source_ref: {
        announcement_title: "宁德时代关于关联交易的公告",
        announcement_date: "2026-04-10",
        page_number: 5,
        unit_id: "notice-2_p5_paragraph_2",
        content_preview: "公司与关联方签署采购框架协议。",
      },
      detail_items: [
        { field_key: "counterparty", label: "交易方", value: "香港瑞华投资有限公司", is_missing: false },
        { field_key: "amount", label: "金额", value: "1亿元", is_missing: false },
        { field_key: "net_asset_ratio", label: "占净资产比例", value: "未披露", is_missing: true },
        { field_key: "announcement_date", label: "公告日期", value: "2026-04-10", is_missing: false },
      ],
    },
    {
      event_id: "notice-1_related_party",
      event_type: "关联交易",
      announcement_title: "宁德时代关于关联交易的公告",
      announcement_date: "2026-04-08",
      summary: "公司与关联方签署采购框架协议。",
      risk_tips: ["关注交易定价公允性。"],
      source_ref: {
        announcement_title: "宁德时代关于关联交易的公告",
        announcement_date: "2026-04-08",
        page_number: 4,
        unit_id: "notice-1_p4_paragraph_1",
        content_preview: "公司与关联方签署采购框架协议。",
      },
      detail_items: [
        { field_key: "counterparty", label: "交易方", value: "瑞华投资", is_missing: false },
        { field_key: "amount", label: "金额", value: "未披露", is_missing: true },
        { field_key: "net_asset_ratio", label: "占净资产比例", value: "未披露", is_missing: true },
        { field_key: "announcement_date", label: "公告日期", value: "2026-04-08", is_missing: false },
      ],
    },
  ],
};

afterEach(() => {
  cleanup();
});

describe("event card list", () => {
  it("renders event cards, source metadata, and missing-field placeholders", () => {
    render(<EventCardList payload={payload} />);

    expect(screen.getByTestId("event-card-list")).toBeInTheDocument();
    expect(screen.getAllByTestId("event-card-item")).toHaveLength(2);
    expect(screen.getByText("宁德时代 关联交易公告")).toBeInTheDocument();
    expect(screen.getAllByText("未披露").length).toBeGreaterThan(1);
    expect(screen.getAllByText("风险提示")).toHaveLength(2);
    expect(screen.getAllByText("来源")).toHaveLength(2);
  });
});
