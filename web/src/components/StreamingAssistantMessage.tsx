import { AnswerBlocks } from "./AnswerBlocks";
import { TraceSummary } from "./TraceSummary";
import type { StreamingAssistantDraft } from "../types";

interface StreamingAssistantMessageProps {
  draft: StreamingAssistantDraft;
}

const STREAMABLE_PREVIEW_BLOCK_TYPES = new Set([
  "heading",
  "paragraph",
  "list_item",
  "table",
  "thematic_break",
]);

function isStreamablePreviewBlock(blockType: string) {
  return STREAMABLE_PREVIEW_BLOCK_TYPES.has(blockType);
}

export function StreamingAssistantMessage({ draft }: StreamingAssistantMessageProps) {
  const previewBlocks = draft.previewBlocks.filter((block) => isStreamablePreviewBlock(block.block_type));
  const showPreviewBlocks = previewBlocks.length > 0;

  return (
    <article className="message-bubble assistant-bubble streaming-bubble" data-testid="streaming-assistant">
      <div className="message-header">
        <span className="message-role">Agent</span>
        <span className="message-status">{draft.currentPhase}</span>
      </div>

      {showPreviewBlocks ? (
        <AnswerBlocks
          blocks={previewBlocks}
          trailingAdornment={<span className="streaming-caret" aria-hidden="true" />}
        />
      ) : (
        <p className={`streaming-answer ${draft.started ? "is-active" : ""}`}>
          {draft.content || "正在准备回答..."}
          <span className="streaming-caret" aria-hidden="true" />
        </p>
      )}

      <p className="processing-elapsed">已耗时 {draft.elapsedSeconds.toFixed(1)}s</p>
      <TraceSummary summary={draft.traceSummary} />
    </article>
  );
}
