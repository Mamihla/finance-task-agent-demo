import type { AnswerBlock, ChatMessage, ProfessionalResearchRenderPayload } from "./types";
import { buildProfessionalResearchPreviewPayload } from "./professionalResearchPreviewPayload";
import { buildProfessionalResearchPrompt } from "./professionalResearchPrompt";

function createResearchBlock(
  blockIndex: number,
  blockType: AnswerBlock["block_type"],
  text: string,
  payload: Partial<AnswerBlock>,
): AnswerBlock {
  return {
    block_index: blockIndex,
    text,
    markdown: text,
    block_type: blockType,
    group_index: 0,
    markers: [],
    button_label: "",
    reference_count: 0,
    reference_items: [],
    tool_names: ["professional_research_preview"],
    key_facts: [],
    is_heading: false,
    ...payload,
  };
}

function buildAnswerBlocks(renderPayload: ProfessionalResearchRenderPayload): AnswerBlock[] {
  return [
    createResearchBlock(0, "professional_research_chief_card", renderPayload.chief_report_card.title, {
      key_facts: [renderPayload.chief_report_card.summary],
      professional_research_chief_card_payload: renderPayload.chief_report_card,
    }),
    createResearchBlock(1, "professional_research_chief_report", renderPayload.chief_report_block.title, {
      key_facts: [renderPayload.chief_report_block.report_text ?? renderPayload.chief_report_block.title],
      professional_research_chief_report_payload: renderPayload.chief_report_block,
    }),
    ...renderPayload.analyst_cards.map((card, index) =>
      createResearchBlock(index + 2, "professional_research_analyst_card", card.title, {
        key_facts: [card.thesis],
        professional_research_analyst_card_payload: card,
      }),
    ),
    createResearchBlock(renderPayload.analyst_cards.length + 2, "professional_research_conflict_summary", "冲突裁决", {
      key_facts: renderPayload.conflict_adjudication_summary.map((item) => item.decision),
      professional_research_conflict_summary_payload: {
        card_type: "professional_research_conflict_summary",
        title: "冲突裁决",
        items: renderPayload.conflict_adjudication_summary,
      },
    }),
  ];
}

export function buildProfessionalResearchDemoMessages(companyName: string, startMessageId: number): ChatMessage[] {
  const renderPayload = buildProfessionalResearchPreviewPayload(companyName);

  return [
    {
      message_id: startMessageId,
      role: "user",
      content: buildProfessionalResearchPrompt(companyName),
    },
    {
      message_id: startMessageId + 1,
      role: "assistant",
      content: renderPayload.chief_report_card.summary,
      error_text: null,
      reference_items: [],
      trace_summary: {
        summary_text: "已加载 research-layout-preview.html 同款研报布局。",
        rows: ["Step 1 - completed - professional_research_preview"],
        tool_count: 0,
      },
      answer_blocks: buildAnswerBlocks(renderPayload),
    },
  ];
}
