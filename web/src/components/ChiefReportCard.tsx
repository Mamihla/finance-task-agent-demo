import type { ProfessionalResearchChiefCardPayload, ProfessionalResearchSignalDirection } from "../types";

interface ChiefReportCardProps {
  payload: ProfessionalResearchChiefCardPayload;
}

function directionClassName(direction: ProfessionalResearchSignalDirection): string {
  switch (direction) {
    case "positive":
      return "is-positive";
    case "negative":
      return "is-negative";
    case "neutral":
      return "is-neutral";
    default:
      return "is-mixed";
  }
}

export function ChiefReportCard({ payload }: ChiefReportCardProps) {
  const stockCode = String(payload.stock_code || "").trim();
  const signalClassName = directionClassName(payload.signal_direction);

  return (
    <section className="chief-report-card professional-research-chief-card" data-testid="chief-report-card">
      <div className="chief-report-card-header">
        <div className="chief-report-card-title-group">
          <p className="professional-research-kicker">Chief Report</p>
          <div className="chief-report-card-identity">
            <h3>{payload.company_name}</h3>
            {stockCode ? <span className="chief-report-card-stock-code">{stockCode}</span> : null}
          </div>
          <p className="chief-report-card-summary">{payload.summary}</p>
        </div>
        <div
          className={`chief-report-signal professional-research-badge ${signalClassName}`.trim()}
          data-testid="chief-report-signal"
        >
          {payload.signal_label}
        </div>
      </div>

      <div className="chief-report-metrics-grid">
        {payload.key_numbers_strip.map((metric) => (
          <article
            key={`${metric.metric_key}-${metric.period}`}
            className="chief-report-metric-card"
            data-testid="chief-report-metric-card"
          >
            <span className="chief-report-metric-label">{metric.label}</span>
            <strong className="chief-report-metric-value">{metric.value_display}</strong>
            <span className={`chief-report-metric-comparison ${directionClassName(metric.comparison.direction)}`.trim()}>
              {metric.comparison.value_display}
            </span>
          </article>
        ))}
      </div>
    </section>
  );
}
