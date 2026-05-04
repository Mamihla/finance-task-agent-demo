import type { JSX, ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type {
  AnswerBlock,
  PreviewBlock,
  ProfessionalResearchAnalystCardPayload,
  ProfessionalResearchChiefCardPayload,
  ProfessionalResearchChiefReportPayload,
  ProfessionalResearchConflictSummaryPayload,
  ProfessionalResearchRenderPayload,
  SelectedReference,
} from "../types";
import { AnalystCardList } from "./AnalystCardList";
import { ChiefReportBlock } from "./ChiefReportBlock";
import { ChiefReportCard } from "./ChiefReportCard";
import { ConflictSummary } from "./ConflictSummary";
import { EventCardList } from "./EventCardList";
import { FinancialTrendCard } from "./FinancialTrendCard";
import { MarketStateSummaryCard } from "./MarketStateSummaryCard";
import { ProfessionalResearchAnalystCard } from "./ProfessionalResearchAnalystCard";
import { ProfessionalResearchChiefCard } from "./ProfessionalResearchChiefCard";
import { ResearchReportLayout } from "./ResearchReportLayout";
import { TechnicalChartCard } from "./TechnicalChartCard";

type RenderableBlock = AnswerBlock | PreviewBlock;

interface AnswerBlocksProps {
  blocks: RenderableBlock[];
  currentMessageId?: number;
  selectedReference?: SelectedReference | null;
  onSelectReference?: (block: AnswerBlock) => void;
  trailingAdornment?: ReactNode;
}

function LinkIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" className="citation-icon">
      <path
        fill="currentColor"
        d="M6.6 10.5a.9.9 0 0 1 0-1.3l2.6-2.6a.9.9 0 0 1 1.3 1.3L7.9 10.5a.9.9 0 0 1-1.3 0Zm-2.8 2.8a3 3 0 0 1 0-4.3l1.8-1.8A3 3 0 0 1 9.8 11L8.5 12.3a.9.9 0 1 1-1.3-1.3L8.5 9.7a1.2 1.2 0 1 0-1.7-1.7L5 9.8a1.2 1.2 0 1 0 1.7 1.7.9.9 0 1 1 1.3 1.3 3 3 0 0 1-4.3 0Zm4.2-8.1A3 3 0 0 1 12.2 5l-1.2 1.3a.9.9 0 0 1-1.3-1.3L11 3.7a1.2 1.2 0 0 0-1.7-1.7L7.5 3.8a1.2 1.2 0 1 0 1.7 1.7.9.9 0 1 1 1.3 1.3 3 3 0 1 1-4.2-4.3L8 1.2a3 3 0 0 1 4.2 4.2l-1.8 1.8A3 3 0 0 1 6.1 3l1.2-1.2a.9.9 0 1 1 1.3 1.3L7.3 4.3A1.2 1.2 0 1 0 9 6l1.8-1.8a1.2 1.2 0 0 0-1.7-1.7.9.9 0 0 1-1.3-1.3Z"
      />
    </svg>
  );
}

function isAnswerBlock(block: RenderableBlock): block is AnswerBlock {
  return "markers" in block;
}

function hasSchemaV1ChiefCardPayload(
  payload: AnswerBlock["professional_research_chief_card_payload"],
): payload is ProfessionalResearchChiefCardPayload {
  return Boolean(
    payload &&
      typeof payload.company_name === "string" &&
      typeof payload.signal_direction === "string" &&
      typeof payload.signal_label === "string" &&
      Array.isArray(payload.key_numbers_strip),
  );
}

function hasSchemaV1ChiefReportPayload(
  payload: AnswerBlock["professional_research_chief_report_payload"],
): payload is ProfessionalResearchChiefReportPayload {
  return Boolean(
    payload &&
      Array.isArray(payload.sections) &&
      payload.sections.every(
        (section) =>
          typeof section.section_key === "string" &&
          typeof section.display_order === "number" &&
          Array.isArray(section.source_analyst_roles) &&
          Array.isArray(section.related_conflict_ids),
      ),
  );
}

function hasSchemaV1AnalystPayload(
  payload: AnswerBlock["professional_research_analyst_card_payload"],
): payload is ProfessionalResearchAnalystCardPayload {
  return Boolean(
    payload &&
      typeof payload.analyst_key === "string" &&
      typeof payload.display_order === "number" &&
      Array.isArray(payload.body_paragraphs) &&
      Array.isArray(payload.evidence_items) &&
      Array.isArray(payload.risk_notes),
  );
}

function hasConflictSummaryPayload(
  payload: AnswerBlock["professional_research_conflict_summary_payload"],
): payload is ProfessionalResearchConflictSummaryPayload {
  return Boolean(payload && Array.isArray(payload.items) && payload.items.length > 0);
}

function collectSchemaV1AnalystCards(blocks: RenderableBlock[], startIndex: number) {
  const cards: ProfessionalResearchAnalystCardPayload[] = [];
  let lastIndex = startIndex;

  for (let cursor = startIndex; cursor < blocks.length; cursor += 1) {
    const candidateBlock = blocks[cursor];
    if (!isAnswerBlock(candidateBlock) || candidateBlock.block_type !== "professional_research_analyst_card") {
      break;
    }
    if (!hasSchemaV1AnalystPayload(candidateBlock.professional_research_analyst_card_payload)) {
      break;
    }

    cards.push(candidateBlock.professional_research_analyst_card_payload);
    lastIndex = cursor;
  }

  return { cards, lastIndex };
}

function buildProfessionalResearchRenderPayload(blocks: RenderableBlock[]): ProfessionalResearchRenderPayload | null {
  let chiefReportCard: ProfessionalResearchChiefCardPayload | null = null;
  let chiefReportBlock: ProfessionalResearchChiefReportPayload | null = null;
  let conflictSummaryPayload: ProfessionalResearchConflictSummaryPayload | null = null;
  const analystCards: ProfessionalResearchAnalystCardPayload[] = [];

  for (const block of blocks) {
    if (!isAnswerBlock(block)) {
      continue;
    }

    if (
      block.block_type === "professional_research_chief_card" &&
      hasSchemaV1ChiefCardPayload(block.professional_research_chief_card_payload)
    ) {
      chiefReportCard = block.professional_research_chief_card_payload;
      continue;
    }

    if (
      block.block_type === "professional_research_chief_report" &&
      hasSchemaV1ChiefReportPayload(block.professional_research_chief_report_payload)
    ) {
      chiefReportBlock = block.professional_research_chief_report_payload;
      continue;
    }

    if (
      block.block_type === "professional_research_analyst_card" &&
      hasSchemaV1AnalystPayload(block.professional_research_analyst_card_payload)
    ) {
      analystCards.push(block.professional_research_analyst_card_payload);
      continue;
    }

    if (
      block.block_type === "professional_research_conflict_summary" &&
      hasConflictSummaryPayload(block.professional_research_conflict_summary_payload)
    ) {
      conflictSummaryPayload = block.professional_research_conflict_summary_payload;
    }
  }

  if (!chiefReportCard || !chiefReportBlock || analystCards.length <= 0) {
    return null;
  }

  return {
    chief_report_card: chiefReportCard,
    chief_report_block: chiefReportBlock,
    analyst_cards: analystCards,
    conflict_adjudication_summary: conflictSummaryPayload?.items ?? [],
    cards: [],
    display_blocks: [],
  };
}

function parseHeading(markdown: string) {
  const match = markdown.match(/^(#{1,6})\s+([\s\S]+)$/);
  if (!match) {
    return { level: 3, content: markdown };
  }
  return {
    level: Math.min(6, match[1].length),
    content: match[2].trim(),
  };
}

function parseListItem(markdown: string) {
  const orderedMatch = markdown.match(/^(\d+[.)])\s+([\s\S]+)$/);
  if (orderedMatch) {
    return {
      marker: orderedMatch[1],
      content: orderedMatch[2].trim(),
    };
  }

  const unorderedMatch = markdown.match(/^([-*+])\s+([\s\S]+)$/);
  if (unorderedMatch) {
    return {
      marker: unorderedMatch[1] === "+" ? "•" : unorderedMatch[1],
      content: unorderedMatch[2].trim(),
    };
  }

  return {
    marker: "•",
    content: markdown,
  };
}

function InlineMarkdown({ markdown }: { markdown: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        p: ({ children }) => <>{children}</>,
      }}
    >
      {markdown}
    </ReactMarkdown>
  );
}

function CitationButton({
  block,
  currentMessageId,
  selectedReference,
  onSelectReference,
  variant = "inline",
}: {
  block: AnswerBlock;
  currentMessageId?: number;
  selectedReference?: SelectedReference | null;
  onSelectReference?: (block: AnswerBlock) => void;
  variant?: "inline" | "block";
}) {
  const markerCount = block.markers.length;
  const extraCount = Math.max(0, markerCount - 1);
  const isSelected =
    selectedReference?.block.block_index === block.block_index &&
    selectedReference?.messageId === currentMessageId;

  if (markerCount <= 0) {
    return null;
  }

  return (
    <button
      type="button"
      className={`citation-pill citation-pill-${variant} ${isSelected ? "selected" : ""}`.trim()}
      onClick={() => onSelectReference?.(block)}
      aria-label={`查看 ${markerCount} 条资料`}
      title={`查看 ${markerCount} 条资料`}
    >
      <LinkIcon />
      {extraCount > 0 ? <span className="citation-count">+{extraCount}</span> : null}
    </button>
  );
}

export function AnswerBlocks({
  blocks,
  currentMessageId,
  selectedReference,
  onSelectReference,
  trailingAdornment,
}: AnswerBlocksProps) {
  if (blocks.length <= 0) {
    return null;
  }

  const professionalResearchRenderPayload = buildProfessionalResearchRenderPayload(blocks);
  const shouldHidePlainTextBlocks = Boolean(professionalResearchRenderPayload);
  const visibleBlocks = shouldHidePlainTextBlocks
    ? blocks.filter((block) => block.block_type !== "paragraph" && block.block_type !== "list_item")
    : blocks;
  const firstResearchChiefCardIndex = professionalResearchRenderPayload
    ? visibleBlocks.findIndex(
        (block) =>
          isAnswerBlock(block) &&
          block.block_type === "professional_research_chief_card" &&
          hasSchemaV1ChiefCardPayload(block.professional_research_chief_card_payload),
      )
    : -1;

  return (
    <div className="assistant-answer">
      {visibleBlocks.map((block, index) => {
        const citationBlock = isAnswerBlock(block) ? block : null;
        const isLastBlock = index === visibleBlocks.length - 1;
        const isProfessionalResearchBlock =
          block.block_type === "professional_research_chief_card" ||
          block.block_type === "professional_research_chief_report" ||
          block.block_type === "professional_research_analyst_card" ||
          block.block_type === "professional_research_conflict_summary";

        if (professionalResearchRenderPayload) {
          if (
            index === firstResearchChiefCardIndex &&
            citationBlock?.professional_research_chief_card_payload &&
            hasSchemaV1ChiefCardPayload(citationBlock.professional_research_chief_card_payload)
          ) {
            const isLayoutLastBlock = visibleBlocks
              .slice(index + 1)
              .every((candidate) => candidate.block_type === "paragraph" || candidate.block_type === "list_item" || (isAnswerBlock(candidate) && (candidate.block_type === "professional_research_chief_card" || candidate.block_type === "professional_research_chief_report" || candidate.block_type === "professional_research_analyst_card" || candidate.block_type === "professional_research_conflict_summary")));

            return (
              <div
                key={block.block_index}
                className="answer-block answer-block-professional-research answer-block-professional-research-layout"
                data-block-type={block.block_type}
              >
                <ResearchReportLayout renderPayload={professionalResearchRenderPayload} />
                {isLayoutLastBlock ? trailingAdornment : null}
              </div>
            );
          }

          if (isProfessionalResearchBlock || block.block_type === "paragraph" || block.block_type === "list_item") {
            return null;
          }
        }

        if (block.block_type === "thematic_break") {
          return (
            <div key={block.block_index} className="answer-block answer-block-break">
              <hr className="answer-divider" />
              {isLastBlock ? trailingAdornment : null}
            </div>
          );
        }

        if (block.block_type === "table") {
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-table"
              data-block-type={block.block_type}
            >
              <div className="answer-markdown answer-markdown-table">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{block.markdown}</ReactMarkdown>
              </div>
              <div className="answer-block-footer">
                {citationBlock ? (
                  <CitationButton
                    block={citationBlock}
                    currentMessageId={currentMessageId}
                    selectedReference={selectedReference}
                    onSelectReference={onSelectReference}
                    variant="block"
                  />
                ) : null}
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (block.block_type === "chart" && citationBlock?.chart_payload) {
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-chart"
              data-block-type={block.block_type}
            >
              <FinancialTrendCard payload={citationBlock.chart_payload} />
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (block.block_type === "event_cards" && citationBlock?.event_cards_payload) {
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-event-cards"
              data-block-type={block.block_type}
            >
              <EventCardList payload={citationBlock.event_cards_payload} />
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (block.block_type === "market_state" && citationBlock?.market_state_payload) {
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-market-state"
              data-block-type={block.block_type}
            >
              <MarketStateSummaryCard payload={citationBlock.market_state_payload} />
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (block.block_type === "technical_chart" && citationBlock?.technical_chart_payload) {
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-technical-chart"
              data-block-type={block.block_type}
            >
              <TechnicalChartCard payload={citationBlock.technical_chart_payload} />
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (
          block.block_type === "professional_research_chief_card" &&
          citationBlock?.professional_research_chief_card_payload
        ) {
          const chiefCardPayload = citationBlock.professional_research_chief_card_payload;
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-professional-research"
              data-block-type={block.block_type}
            >
              {hasSchemaV1ChiefCardPayload(chiefCardPayload) ? (
                <ChiefReportCard payload={chiefCardPayload} />
              ) : (
                <ProfessionalResearchChiefCard payload={chiefCardPayload} />
              )}
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (
          block.block_type === "professional_research_chief_report" &&
          citationBlock?.professional_research_chief_report_payload
        ) {
          const chiefReportPayload = citationBlock.professional_research_chief_report_payload;
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-professional-research"
              data-block-type={block.block_type}
            >
              {hasSchemaV1ChiefReportPayload(chiefReportPayload) ? (
                <ChiefReportBlock payload={chiefReportPayload} />
              ) : (
                <ProfessionalResearchChiefCard payload={chiefReportPayload} />
              )}
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (
          block.block_type === "professional_research_analyst_card" &&
          citationBlock?.professional_research_analyst_card_payload
        ) {
          const analystCardPayload = citationBlock.professional_research_analyst_card_payload;
          if (hasSchemaV1AnalystPayload(analystCardPayload)) {
            const previousBlock = index > 0 ? visibleBlocks[index - 1] : null;
            if (
              previousBlock &&
              isAnswerBlock(previousBlock) &&
              previousBlock.block_type === "professional_research_analyst_card" &&
              hasSchemaV1AnalystPayload(previousBlock.professional_research_analyst_card_payload)
            ) {
              return null;
            }

            const analystCardGroup = collectSchemaV1AnalystCards(visibleBlocks, index);
            const isGroupedLastBlock = analystCardGroup.lastIndex === visibleBlocks.length - 1;

            return (
              <div
                key={block.block_index}
                className="answer-block answer-block-professional-research"
                data-block-type={block.block_type}
              >
                <AnalystCardList cards={analystCardGroup.cards} />
                <div className="answer-block-footer">
                  <CitationButton
                    block={citationBlock}
                    currentMessageId={currentMessageId}
                    selectedReference={selectedReference}
                    onSelectReference={onSelectReference}
                    variant="block"
                  />
                  {isGroupedLastBlock ? trailingAdornment : null}
                </div>
              </div>
            );
          }

          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-professional-research"
              data-block-type={block.block_type}
            >
              <ProfessionalResearchAnalystCard payload={citationBlock.professional_research_analyst_card_payload} />
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (
          block.block_type === "professional_research_conflict_summary" &&
          citationBlock?.professional_research_conflict_summary_payload &&
          hasConflictSummaryPayload(citationBlock.professional_research_conflict_summary_payload)
        ) {
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-professional-research"
              data-block-type={block.block_type}
            >
              <ConflictSummary items={citationBlock.professional_research_conflict_summary_payload.items} />
              <div className="answer-block-footer">
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                  variant="block"
                />
                {isLastBlock ? trailingAdornment : null}
              </div>
            </div>
          );
        }

        if (block.block_type === "list_item") {
          const listItem = parseListItem(block.markdown);
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-inline answer-block-list-item"
              data-block-type={block.block_type}
            >
              <div className="answer-list-item">
                <span className="answer-list-marker">{listItem.marker}</span>
                <div className="answer-list-content">
                  <InlineMarkdown markdown={listItem.content} />
                </div>
              </div>
              {citationBlock ? (
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                />
              ) : null}
              {isLastBlock ? trailingAdornment : null}
            </div>
          );
        }

        if (block.block_type === "heading") {
          const heading = parseHeading(block.markdown);
          const HeadingTag = `h${heading.level}` as keyof JSX.IntrinsicElements;
          return (
            <div
              key={block.block_index}
              className="answer-block answer-block-inline answer-block-heading"
              data-block-type={block.block_type}
            >
              <HeadingTag className={`answer-heading answer-heading-h${heading.level}`}>
                <InlineMarkdown markdown={heading.content} />
              </HeadingTag>
              {citationBlock ? (
                <CitationButton
                  block={citationBlock}
                  currentMessageId={currentMessageId}
                  selectedReference={selectedReference}
                  onSelectReference={onSelectReference}
                />
              ) : null}
              {isLastBlock ? trailingAdornment : null}
            </div>
          );
        }

        return (
          <div
            key={block.block_index}
            className="answer-block answer-block-inline answer-block-paragraph"
            data-block-type={block.block_type}
          >
            <p className="answer-paragraph">
              <InlineMarkdown markdown={block.markdown} />
            </p>
            {citationBlock ? (
              <CitationButton
                block={citationBlock}
                currentMessageId={currentMessageId}
                selectedReference={selectedReference}
                onSelectReference={onSelectReference}
              />
            ) : null}
            {isLastBlock ? trailingAdornment : null}
          </div>
        );
      })}
    </div>
  );
}
