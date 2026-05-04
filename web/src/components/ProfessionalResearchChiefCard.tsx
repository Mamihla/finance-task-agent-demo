import type {
  ProfessionalResearchChiefCardPayload,
  ProfessionalResearchChiefReportPayload,
} from "../types";

type ProfessionalResearchChiefPayload =
  | ProfessionalResearchChiefCardPayload
  | ProfessionalResearchChiefReportPayload;

interface ProfessionalResearchChiefCardProps {
  payload: ProfessionalResearchChiefPayload;
}

export function ProfessionalResearchChiefCard({ payload }: ProfessionalResearchChiefCardProps) {
  const isReport = payload.card_type === "professional_research_chief_report";
  const testId = isReport ? "professional-research-chief-report" : "professional-research-chief-card";

  return (
    <section className="professional-research-chief-card" data-testid={testId} data-mode={payload.card_type}>
      <div className="professional-research-chief-header">
        <div>
          <p className="professional-research-kicker">Professional Research</p>
          <h3>{payload.title}</h3>
          <p className="professional-research-subtitle">
            {isReport ? "章节式总览，强调同业比较、预期差与核心驱动。" : "执行摘要，聚焦核心判断与主线结论。"}
          </p>
        </div>
        <div className="professional-research-badge">{isReport ? `${payload.sections.length} sections` : "summary"}</div>
      </div>

      {!isReport ? (
        <div className="professional-research-summary-panel">
          <span className="professional-research-section-title">核心摘要</span>
          <p>{payload.summary}</p>
        </div>
      ) : null}

      {isReport ? (
        <div className="professional-research-section-grid">
          {payload.sections.map((section, index) => (
            <article key={`${section.title}-${index}`} className="professional-research-section-card">
              <h4>{section.title}</h4>
              <p>{section.body}</p>
            </article>
          ))}
        </div>
      ) : null}
    </section>
  );
}
