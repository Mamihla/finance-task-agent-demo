import { useState } from "react";

import type { ProfessionalResearchAnalystCardPayload } from "../types";

interface AnalystCardProps {
  payload: ProfessionalResearchAnalystCardPayload;
}

function riskToneClassName(index: number): string {
  return index % 2 === 0 ? "is-caution" : "is-alert";
}

export function AnalystCard({ payload }: AnalystCardProps) {
  const [isExpanded, setIsExpanded] = useState(false);

  return (
    <section className="analyst-card professional-research-analyst-card" data-testid="analyst-card">
      <div className="analyst-card-header">
        <div className="analyst-card-title-group">
          <p className="professional-research-kicker">Analyst View</p>
          <span className="analyst-card-role">{payload.analyst_role}</span>
          <h3>{payload.headline}</h3>
          <p className="analyst-card-thesis">{payload.thesis}</p>
        </div>
      </div>

      <section className="analyst-card-panel">
        <span className="professional-research-section-title">Evidence</span>
        <ul className="professional-research-list analyst-card-evidence-list">
          {payload.evidence_items.map((item, index) => (
            <li key={`${item}-${index}`}>{item}</li>
          ))}
        </ul>
      </section>

      <section className="analyst-card-panel">
        <span className="professional-research-section-title">Risk Notes</span>
        <div className="analyst-card-risk-list">
          {payload.risk_notes.map((item, index) => (
            <div
              key={`${item}-${index}`}
              className={`analyst-card-risk-item ${riskToneClassName(index)}`.trim()}
              data-testid="analyst-card-risk-item"
            >
              {item}
            </div>
          ))}
        </div>
      </section>

      <section className="analyst-card-panel">
        <div className="analyst-card-body-header">
          <span className="professional-research-section-title">Detail</span>
          <button
            type="button"
            className="analyst-card-toggle"
            onClick={() => setIsExpanded((currentValue) => !currentValue)}
            aria-expanded={isExpanded}
          >
            {isExpanded ? "收起" : "展开"}
          </button>
        </div>
        {isExpanded ? (
          <div className="analyst-card-body" data-testid="analyst-card-body">
            {payload.body_paragraphs.map((paragraph, index) => (
              <p key={`${paragraph}-${index}`}>{paragraph}</p>
            ))}
          </div>
        ) : null}
      </section>
    </section>
  );
}
