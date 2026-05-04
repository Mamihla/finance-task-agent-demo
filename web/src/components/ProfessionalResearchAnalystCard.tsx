import type { ProfessionalResearchAnalystCardPayload } from "../types";

interface ProfessionalResearchAnalystCardProps {
  payload: ProfessionalResearchAnalystCardPayload;
}

function SimpleList({ items, emptyText }: { items: string[]; emptyText: string }) {
  if (items.length <= 0) {
    return <p className="professional-research-empty">{emptyText}</p>;
  }

  return (
    <ul className="professional-research-list">
      {items.map((item, index) => (
        <li key={`${item}-${index}`}>{item}</li>
      ))}
    </ul>
  );
}

export function ProfessionalResearchAnalystCard({ payload }: ProfessionalResearchAnalystCardProps) {
  return (
    <section className="professional-research-analyst-card" data-testid="professional-research-analyst-card">
      <div className="professional-research-analyst-header">
        <div>
          <p className="professional-research-kicker">Analyst View</p>
          <h3>{payload.title}</h3>
          <p className="professional-research-subtitle">{payload.headline}</p>
        </div>
        <div className="professional-research-analyst-meta">
          <span className="professional-research-badge">{payload.analyst_role}</span>
        </div>
      </div>

      <div className="professional-research-thesis-panel">
        <span className="professional-research-section-title">Thesis</span>
        <p>{payload.thesis}</p>
      </div>

      <div className="professional-research-body">
        {payload.body_paragraphs.map((paragraph, index) => (
          <p key={`${paragraph}-${index}`}>{paragraph}</p>
        ))}
      </div>

      <div className="professional-research-evidence-grid">
        <section className="professional-research-mini-panel">
          <span className="professional-research-section-title">Evidence</span>
          <SimpleList items={payload.evidence_items} emptyText="暂无证据项。" />
        </section>
        <section className="professional-research-mini-panel">
          <span className="professional-research-section-title">Risk Notes</span>
          <SimpleList items={payload.risk_notes} emptyText="暂无风险提示。" />
        </section>
      </div>

      <div className="professional-research-memo-panel">
        <span className="professional-research-section-title">Chief Memo</span>
        <p>{payload.chief_analyst_memo}</p>
      </div>
    </section>
  );
}
