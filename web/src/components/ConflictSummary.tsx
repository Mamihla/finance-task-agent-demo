import { useState } from "react";

import type {
  ProfessionalResearchConflictAdjudicationSummaryItem,
  ProfessionalResearchConflictSeverity,
} from "../types";

interface ConflictSummaryProps {
  items: ProfessionalResearchConflictAdjudicationSummaryItem[];
}

function severityClassName(severity: ProfessionalResearchConflictSeverity): string {
  switch (severity) {
    case "high":
      return "is-high";
    case "medium":
      return "is-medium";
    default:
      return "is-low";
  }
}

export function ConflictSummary({ items }: ConflictSummaryProps) {
  const [expandedIds, setExpandedIds] = useState<string[]>([]);

  function toggleConflict(conflictId: string) {
    setExpandedIds((currentIds) =>
      currentIds.includes(conflictId)
        ? currentIds.filter((currentId) => currentId !== conflictId)
        : [...currentIds, conflictId],
    );
  }

  return (
    <section className="conflict-summary professional-research-chief-card" data-testid="conflict-summary">
      <div className="conflict-summary-header">
        <div>
          <p className="professional-research-kicker">Chief Report</p>
          <h3>冲突裁决</h3>
          <p className="professional-research-subtitle">逐条展示冲突严重程度、裁决结果与受影响章节。</p>
        </div>
        <div className="professional-research-badge">{items.length} items</div>
      </div>

      <div className="conflict-summary-list">
        {items.map((item) => {
          const isExpanded = expandedIds.includes(item.conflict_id);

          return (
            <article key={item.conflict_id} className="conflict-summary-item">
              <div className="conflict-summary-item-header">
                <div className="conflict-summary-item-meta">
                  <span className="conflict-summary-conflict-id">{item.conflict_id}</span>
                  <span
                    className={`conflict-summary-severity ${severityClassName(item.severity)}`.trim()}
                    data-testid="conflict-summary-severity"
                  >
                    {item.severity}
                  </span>
                  <span className="conflict-summary-status">{item.adjudication_status}</span>
                </div>
                <button
                  type="button"
                  className="conflict-summary-toggle"
                  onClick={() => toggleConflict(item.conflict_id)}
                  aria-expanded={isExpanded}
                >
                  {isExpanded ? "收起" : "展开"}
                </button>
              </div>
              <p className="conflict-summary-decision">{item.decision}</p>
              {isExpanded ? (
                <div className="conflict-summary-details">
                  {item.parties?.length ? (
                    <section className="conflict-summary-detail-panel">
                      <span className="professional-research-section-title">冲突双方</span>
                      <div className="conflict-summary-party-grid">
                        {item.parties.map((party, index) => (
                          <article key={`${item.conflict_id}-party-${index}`} className="conflict-summary-party">
                            <strong>{party.role || party.dimension}</strong>
                            {party.signal ? <p>{party.signal}</p> : null}
                            {party.evidence_items.length > 0 ? (
                              <ul className="professional-research-list">
                                {party.evidence_items.map((evidenceItem, evidenceIndex) => (
                                  <li key={`${item.conflict_id}-party-${index}-${evidenceIndex}`}>{evidenceItem}</li>
                                ))}
                              </ul>
                            ) : null}
                          </article>
                        ))}
                      </div>
                    </section>
                  ) : (
                    <section className="conflict-summary-detail-panel">
                      <span className="professional-research-section-title">Impacted Analysts</span>
                      <ul className="professional-research-list">
                        {item.impacted_analyst_roles.map((role, index) => (
                          <li key={`${role}-${index}`}>{role}</li>
                        ))}
                      </ul>
                    </section>
                  )}
                  {item.resolution ? (
                    <section className="conflict-summary-detail-panel">
                      <span className="professional-research-section-title">裁决</span>
                      {item.resolution.decision_type ? <p>{item.resolution.decision_type}</p> : null}
                      {item.resolution.judgment ? <p>{item.resolution.judgment}</p> : null}
                      {item.resolution.conclusion ? <p>{item.resolution.conclusion}</p> : null}
                      {item.resolution.confidence_boundary ? <p>{item.resolution.confidence_boundary}</p> : null}
                    </section>
                  ) : null}
                  <section className="conflict-summary-detail-panel">
                    <span className="professional-research-section-title">Impacted Sections</span>
                    <ul className="professional-research-list">
                      {(item.impacted_sections?.length ? item.impacted_sections : item.impacted_section_keys.map((sectionKey) => ({ section_key: sectionKey, title: sectionKey }))).map(
                        (section, index) => (
                          <li key={`${section.section_key}-${index}`}>
                            {section.title}
                            {section.title !== section.section_key ? <span>（{section.section_key}）</span> : null}
                          </li>
                        ),
                      )}
                    </ul>
                  </section>
                </div>
              ) : null}
            </article>
          );
        })}
      </div>
    </section>
  );
}
