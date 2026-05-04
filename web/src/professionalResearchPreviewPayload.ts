import type { ProfessionalResearchRenderPayload } from "./types";

const STOCK_CODE_BY_COMPANY: Record<string, string> = {
  BYD: "002594",
  比亚迪: "002594",
  宁德时代: "300750",
};

function stockCodeFor(companyName: string) {
  return STOCK_CODE_BY_COMPANY[companyName] ?? "";
}

function adaptCompany(text: string, companyName: string) {
  return text.split("比亚迪").join(companyName);
}

export function buildProfessionalResearchPreviewPayload(companyName: string = "比亚迪"): ProfessionalResearchRenderPayload {
  const stockCode = stockCodeFor(companyName);
  const previewReportMarkdown = adaptCompany(
    `# 盈利收缩叠加销量失速，反转预期面临验证压力

## 核心结论

比亚迪当前处于**盈利收缩、销量失速与估值反转预期相互拉扯**的阶段。利润端已经确认压力，销量端给出更前瞻的负面信号，而估值仍保留龙头溢价。

## 预期锚的崩塌：从利润韧性到盈利弹性塌陷

2025年归母净利润同比下滑18.97%，经营现金流降幅更大，说明市场此前对利润韧性的判断需要下修。若后续销量不能修复，盈利弹性会继续被价格竞争和产能利用率压力压缩。

## 高杠杆的致命转换：从引擎到放大器

高权益乘数在利润率上行期可以放大ROE，但在现金流走弱和利润率下行时，会把盈利收缩转化为更明显的财务脆弱性。现金流断崖使高杠杆从ROE放大器转为风险放大器。

## 估值定价的悬空状态：为未验证的修复支付预付款

PE处于历史低分位，但相对同业仍有溢价。低分位只能说明市场已经下修预期，不能单独证明安全边际；同业溢价意味着市场仍在为利润触底反转支付预付款。

## 交易结构的临界状态：方向选择待触发

近20日弱反弹没有得到量能配合，交易结构尚未确认基本面反转。若后续不能放量突破前高，价格更可能回到下方支撑区间重新验证。

## 风险验证与投资策略

| 验证维度 | 确认条件 | 证伪条件 |
| --- | --- | --- |
| 销量修复 | 月度销量降幅持续收窄 | 降幅维持高位或扩大 |
| 现金流恢复 | CFO/NP回到与利润匹配水平 | 现金流继续显著弱于利润 |
| 估值溢价 | 同业溢价获得盈利修复支撑 | 溢价维持但利润继续下修 |
| 交易确认 | 放量突破近期反弹高点 | 缩量反弹后再次跌回支撑位 |`,
    companyName,
  );

  return {
    chief_report_card: {
      card_type: "professional_research_chief_card",
      title: `${companyName}专业研报`,
      company_name: companyName,
      stock_code: stockCode || undefined,
      signal_direction: "negative",
      signal_label: "偏空",
      summary: "盈利收缩、销量失速和分红收缩构成同向压力；历史估值低位尚不足以证明反转已经成立。",
      key_numbers_strip: [
        {
          metric_key: "net_profit_yoy",
          label: "归母净利同比",
          value: -18.97,
          unit: "%",
          value_display: "-18.97%",
          period: "2025FY",
          comparison: { basis: "yoy", value: -18.97, value_display: "-18.97%", direction: "negative" },
          description: "低于预期",
          takeaway: "盈利收缩已被年报确认。",
          source_analyst_roles: ["基本面分析师"],
        },
        {
          metric_key: "pe_ttm",
          label: "PE TTM",
          value: 29.01,
          unit: "倍",
          value_display: "29.01x",
          period: "TTM",
          comparison: { basis: "vs_peer", value: 37.2, value_display: "+37.2%", direction: "negative" },
          description: "历史分位2%",
          takeaway: "历史低位但同业仍溢价。",
          source_analyst_roles: ["估值/同业分析师"],
        },
        {
          metric_key: "sales_q1",
          label: "销量累计同比",
          value: -30.01,
          unit: "%",
          value_display: "-30.01%",
          period: "2026Q1",
          comparison: { basis: "yoy", value: -30.01, value_display: "-30.01%", direction: "negative" },
          description: "2026Q1",
          takeaway: "反转预期被前瞻数据挑战。",
          source_analyst_roles: ["预期差/事件分析师"],
        },
        {
          metric_key: "twenty_day",
          label: "近20日涨幅",
          value: 2.6,
          unit: "%",
          value_display: "+2.60%",
          period: "20D",
          comparison: { basis: "absolute", value: 2.6, value_display: "+2.60%", direction: "neutral" },
          description: "弱反弹",
          takeaway: "弱反弹，仍需量能确认。",
          source_analyst_roles: ["交易面分析师"],
        },
      ],
    },
    chief_report_block: {
      card_type: "professional_research_chief_report",
      title: "总稿",
      report_title: "盈利收缩叠加销量失速，反转预期面临验证压力",
      executive_bullets: [
        "利润下滑、现金流恶化与销量失速构成同向压力，反转预期仍需验证。",
        "历史估值低分位不能单独证明安全边际，仍要观察销量和现金流修复。",
      ],
      core_debate: "核心争议是低估值能否抵消销量失速和现金流恶化。",
      report_markdown: previewReportMarkdown,
      report_text: previewReportMarkdown,
      sections: [
        {
          section_key: "executive_conclusion",
          display_order: 1,
          title: "核心判断",
          body:
            "三组数据构成递进链条：利润下滑确认盈利收缩，销量下滑预警增长失速，分红收缩反映现金流前景趋谨慎。当前估值的核心矛盾不是绝对便宜，而是同业溢价仍在要求利润触底反转。",
          source_analyst_roles: ["基本面分析师", "估值/同业分析师", "预期差/事件分析师"],
          related_conflict_ids: ["C1", "C2"],
        },
        {
          section_key: "earnings",
          display_order: 2,
          title: "业绩与现金流",
          body: "营收小幅增长但利润显著下滑，说明价格竞争对利润率的侵蚀已快于规模扩张的对冲。经营现金流降幅大于净利润降幅，是利润质量恶化的更强信号。",
          source_analyst_roles: ["基本面分析师"],
          related_conflict_ids: ["C1"],
        },
        {
          section_key: "forward_signal",
          display_order: 3,
          title: "前瞻信号",
          body: "2026Q1累计销量同比下滑30.01%，比年报利润更直接指向未来经营压力。若后续月度销量不能明显收窄，全年盈利修复假设需要重新定价。",
          source_analyst_roles: ["预期差/事件分析师"],
          related_conflict_ids: ["C2"],
        },
        {
          section_key: "valuation",
          display_order: 4,
          title: "估值定位",
          body: "PE处于历史低分位，但相对同业仍有明显溢价。低分位只能说明市场已经下修预期，不能单独证明安全边际充分。",
          source_analyst_roles: ["估值/同业分析师"],
          related_conflict_ids: ["C3"],
        },
        {
          section_key: "trading",
          display_order: 5,
          title: "交易结构",
          body: "近20日弱反弹没有得到成交量配合，上涨日量能不占优，说明资金并未充分确认基本面反转叙事。",
          source_analyst_roles: ["交易面分析师"],
          related_conflict_ids: ["C4"],
        },
        {
          section_key: "validation",
          display_order: 6,
          title: "验证点",
          body: "后续重点看月度销量降幅是否持续收窄、经营现金流是否回到与利润相匹配的水平，以及同业溢价能否获得更强盈利修复证据支撑。",
          source_analyst_roles: ["基本面分析师", "预期差/事件分析师", "估值/同业分析师"],
          related_conflict_ids: ["C1", "C2", "C3"],
        },
      ],
    },
    analyst_cards: [
      {
        card_type: "professional_research_analyst_card",
        analyst_key: "fundamental",
        display_order: 1,
        analyst_role: "基本面分析师",
        headline: "增收不增利，现金流更早暴露压力",
        title: "基本面分析师",
        thesis: "利润端与现金流端同时走弱，说明本轮压力不是单一费用扰动，而是盈利模型的质量下降。",
        body_paragraphs: [
          "净利润下滑与经营现金流下滑方向一致，经营现金流降幅更大，因此CFO/NP的局部变化不能被单独解释为盈利质量改善。",
          "如果价格战继续压低毛利率，高权益乘数会放大ROE的下行弹性。",
        ],
        evidence_items: ["归母净利润同比-18.97%。", "经营现金流同比-55.69%。"],
        risk_notes: ["季度间利润率边际变化较小，不能过度外推为反转。"],
        chief_analyst_memo: "总稿需要把现金流作为利润质量的核心验证，而不是附属指标。",
      },
      {
        card_type: "professional_research_analyst_card",
        analyst_key: "valuation_peer",
        display_order: 2,
        analyst_role: "估值/同业分析师",
        headline: "低历史分位与同业溢价同时存在",
        title: "估值/同业分析师",
        thesis: adaptCompany("市场已经下修比亚迪估值，但尚未把它压到同业中位水平，说明价格仍隐含反转预期。", companyName),
        body_paragraphs: [
          "历史分位低需要结合新能源高景气期估值中枢被抬高的背景理解。",
          "同业溢价要求公司拿出更强的盈利修复证据，否则低分位会转化为估值陷阱而非安全边际。",
        ],
        evidence_items: ["PE TTM为29.01倍。", "相对同业PE中位数溢价约37.2%。"],
        risk_notes: ["股本口径变化可能影响跨期估值分位的可比性。"],
        chief_analyst_memo: "估值章节应避免把历史低分位直接写成低估。",
      },
      {
        card_type: "professional_research_analyst_card",
        analyst_key: "expectation_event",
        display_order: 3,
        analyst_role: "预期差/事件分析师",
        headline: "销量与分红同时削弱反转叙事",
        title: "预期差/事件分析师",
        thesis: "市场交易的是2026年的修复，而一季度销量数据直接挑战这个修复假设。",
        body_paragraphs: [
          "销量累计同比-30.01%比年报利润更前瞻，应该在总判断中获得更高权重。",
          "分红大幅下降不一定完全来自主观谨慎，但对股东回报资金的信号一致偏负。",
        ],
        evidence_items: ["2026Q1累计销量同比-30.01%。", "现金分红总额同比下降约73%。"],
        risk_notes: ["若后续月度销量快速修复，偏空主线需要降权。"],
        chief_analyst_memo: "核心结论要把销量作为估值反转预期的验证点。",
      },
      {
        card_type: "professional_research_analyst_card",
        analyst_key: "trading",
        display_order: 4,
        analyst_role: "交易面分析师",
        headline: "缩量弱反弹，资金确认不足",
        title: "交易面分析师",
        thesis: "交易层面没有给基本面反转提供强确认，当前更像等待验证的弱平衡。",
        body_paragraphs: [
          "反弹阶段成交量中枢低于前期放量日，说明资金追高意愿不足。",
          "若不能放量突破前高，价格更可能回到下方支撑区间重新确认。",
        ],
        evidence_items: ["上涨日均量不高于下跌日均量。", "近20日涨幅为+2.60%。"],
        risk_notes: ["短线技术信号只能作为验证层，不能替代基本面主线。"],
        chief_analyst_memo: "交易结构章节要服务于主线验证，不要反客为主。",
      },
    ],
    conflict_adjudication_summary: [
      {
        conflict_id: "C1",
        severity: "high",
        adjudication_status: "resolved",
        decision: "CFO/NP的局部改善被降级为统计效应，不作为盈利质量改善的独立证据。",
        impacted_analyst_roles: ["基本面分析师"],
        impacted_section_keys: ["executive_conclusion", "earnings"],
      },
      {
        conflict_id: "C2",
        severity: "high",
        adjudication_status: "resolved",
        decision: "前瞻销量数据优先级高于历史利润数据，核心结论采用偏空主线。",
        impacted_analyst_roles: ["预期差/事件分析师", "估值/同业分析师"],
        impacted_section_keys: ["executive_conclusion", "forward_signal"],
      },
      {
        conflict_id: "C3",
        severity: "medium",
        adjudication_status: "resolved",
        decision: "历史低分位保留，但必须同步提示同业溢价与反转预期。",
        impacted_analyst_roles: ["估值/同业分析师"],
        impacted_section_keys: ["valuation"],
      },
    ],
    cards: [],
    display_blocks: [],
  };
}
