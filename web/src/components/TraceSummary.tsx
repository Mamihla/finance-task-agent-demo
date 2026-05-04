import type { TraceSummary as TraceSummaryType } from "../types";

interface TraceSummaryProps {
  summary?: TraceSummaryType;
}

function formatFailureValue(value: string | number) {
  return `${value}`.trim() || "n/a";
}

export function TraceSummary({ summary }: TraceSummaryProps) {
  if (!summary) {
    return null;
  }

  return (
    <details className="trace-summary">
      <summary>{summary.summary_text}</summary>
      <ul>
        {summary.rows.map((row) => (
          <li key={row}>{row}</li>
        ))}
      </ul>
      {summary.failure_details ? (
        <div className="trace-failure-details" data-testid="trace-failure-details">
          <p className="trace-failure-title">Failure details</p>
          <ul>
            <li>{`Stage: ${formatFailureValue(summary.failure_details.stage)}`}</li>
            <li>{`Provider: ${formatFailureValue(summary.failure_details.provider)}`}</li>
            <li>{`Model: ${formatFailureValue(summary.failure_details.model)}`}</li>
            <li>{`Error kind: ${formatFailureValue(summary.failure_details.error_kind)}`}</li>
            <li>{`Retry count: ${summary.failure_details.retry_count}`}</li>
            <li>{`Timeout: ${summary.failure_details.timeout_seconds}s`}</li>
            <li>{`Latency: ${summary.failure_details.latency_seconds}s`}</li>
            <li>{`Error text: ${formatFailureValue(summary.failure_details.error_text)}`}</li>
          </ul>
        </div>
      ) : null}
    </details>
  );
}
