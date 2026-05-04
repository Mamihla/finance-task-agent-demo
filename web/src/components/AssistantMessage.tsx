import type { AnswerBlock, ChatMessage, SelectedReference } from "../types";
import { AnswerBlocks } from "./AnswerBlocks";
import { TraceSummary } from "./TraceSummary";

interface AssistantMessageProps {
  message: ChatMessage;
  selectedReference: SelectedReference | null;
  onSelectReference: (block: AnswerBlock) => void;
}

export function AssistantMessage({ message, selectedReference, onSelectReference }: AssistantMessageProps) {
  const blocks = message.answer_blocks ?? [];
  const failureDetails = !message.error_text ? message.metadata?.failure_details ?? null : null;
  let statusLabel: string | null = null;
  let statusClassName = "message-status";

  if (message.error_text) {
    statusLabel = "本轮失败";
    statusClassName = "message-status error";
  } else if (message.metadata?.partial_success) {
    statusLabel = "部分成功";
    statusClassName = "message-status warning";
  } else if (message.metadata?.degraded_answer) {
    statusLabel = "降级回答";
    statusClassName = "message-status warning";
  }

  return (
    <article className="message-bubble assistant-bubble" data-message-id={message.message_id}>
      <div className="message-header">
        <span className="message-role">Agent</span>
        {statusLabel ? <span className={statusClassName}>{statusLabel}</span> : null}
      </div>

      {blocks.length > 0 ? (
        <AnswerBlocks
          blocks={blocks}
          currentMessageId={message.message_id}
          selectedReference={selectedReference}
          onSelectReference={onSelectReference}
        />
      ) : (
        <p className="assistant-answer-plain">{message.content}</p>
      )}

      {failureDetails ? (
        <section className="failure-diagnostic-card" data-testid="assistant-failure-details">
          <p className="failure-diagnostic-title">LLM failure details</p>
          <p>{`Stage: ${failureDetails.stage || "n/a"}`}</p>
          <p>{`Provider: ${failureDetails.provider || "n/a"} / ${failureDetails.model || "n/a"}`}</p>
          <p>{`Error kind: ${failureDetails.error_kind || "n/a"}`}</p>
          <p>{`Retry count: ${failureDetails.retry_count}`}</p>
          <p>{`Error text: ${failureDetails.error_text || "n/a"}`}</p>
        </section>
      ) : null}

      <TraceSummary summary={message.trace_summary} />
    </article>
  );
}
