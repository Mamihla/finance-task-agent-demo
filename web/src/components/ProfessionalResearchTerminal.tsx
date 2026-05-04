import { useEffect, useId, useMemo, useState } from "react";

import type {
  ProfessionalResearchConflictSeverity,
  ProfessionalResearchRenderPayload,
  ProfessionalResearchSignalDirection,
} from "../types";

interface ProfessionalResearchTerminalProps {
  renderPayload: ProfessionalResearchRenderPayload;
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

function sectionKeyForAnalyst(analystKey: string, availableSectionKeys: Set<string>): string {
  const preferredKeysByAnalyst: Record<string, string[]> = {
    fundamental: ["earnings_analysis", "executive_conclusion"],
    valuation_peer: ["valuation_positioning"],
    expectation_event: ["expectation_gap"],
    trading: ["trading_structure"],
  };

  for (const sectionKey of preferredKeysByAnalyst[analystKey] ?? []) {
    if (availableSectionKeys.has(sectionKey)) {
      return sectionKey;
    }
  }
  return "";
}

export function ProfessionalResearchTerminal({ renderPayload }: ProfessionalResearchTerminalProps) {
  const instanceId = useId().replace(/:/g, "");
  const chiefCard = renderPayload.chief_report_card;
  const chiefReport = renderPayload.chief_report_block;
  const sortedSections = useMemo(
    () => [...chiefReport.sections].sort((left, right) => left.display_order - right.display_order),
    [chiefReport.sections],
  );
  const sortedAnalysts = useMemo(
    () => [...renderPayload.analyst_cards].sort((left, right) => left.display_order - right.display_order),
    [renderPayload.analyst_cards],
  );
  const visibleMetrics = chiefCard.key_numbers_strip.slice(0, 4);
  const [activeSectionKey, setActiveSectionKey] = useState(sortedSections[0]?.section_key ?? "");
  const [expandedAnalystKeys, setExpandedAnalystKeys] = useState<string[]>([]);
  const [expandedConflictId, setExpandedConflictId] = useState("");
  const availableSectionKeys = useMemo(
    () => new Set(sortedSections.map((section) => section.section_key)),
    [sortedSections],
  );
  const availableAnalystKeys = useMemo(
    () => new Set<string>(sortedAnalysts.map((analyst) => analyst.analyst_key)),
    [sortedAnalysts],
  );
  const availableConflictIds = useMemo(
    () => new Set(renderPayload.conflict_adjudication_summary.map((conflict) => conflict.conflict_id)),
    [renderPayload.conflict_adjudication_summary],
  );
  const activeSection = sortedSections.find((section) => section.section_key === activeSectionKey) ?? null;

  useEffect(() => {
    if (!activeSectionKey || !availableSectionKeys.has(activeSectionKey)) {
      setActiveSectionKey(sortedSections[0]?.section_key ?? "");
    }
  }, [activeSectionKey, availableSectionKeys, sortedSections]);

  useEffect(() => {
    setExpandedAnalystKeys((currentKeys) => currentKeys.filter((key) => availableAnalystKeys.has(key)));
  }, [availableAnalystKeys]);

  useEffect(() => {
    if (expandedConflictId && !availableConflictIds.has(expandedConflictId)) {
      setExpandedConflictId("");
    }
  }, [availableConflictIds, expandedConflictId]);

  return (
    <section className="professional-terminal" data-testid="professional-research-terminal">
      <header className="professional-terminal-topbar">
        <div>
          <p className="professional-terminal-kicker">Professional Research</p>
          <div className="professional-terminal-identity">
            <h3>{chiefCard.company_name}</h3>
            {chiefCard.stock_code ? <span>{chiefCard.stock_code}</span> : null}
          </div>
        </div>
        <span className={`professional-terminal-signal ${directionClassName(chiefCard.signal_direction)}`.trim()}>
          {chiefCard.signal_label}
        </span>
      </header>

      <div className="professional-terminal-body">
        <main className="professional-terminal-main">
          <section className="professional-terminal-summary">
            <span className="professional-terminal-label">执行摘要</span>
            <p>{chiefCard.summary}</p>
          </section>

          <section className="professional-terminal-analyst-grid" aria-label="四维分析师信号">
            {sortedAnalysts.map((analyst) => {
              const isExpanded = expandedAnalystKeys.includes(analyst.analyst_key);
              const analystButtonId = `professional-terminal-${instanceId}-analyst-${analyst.analyst_key}`;
              const analystDetailId = `professional-terminal-${instanceId}-analyst-detail-${analyst.analyst_key}`;
              return (
                <div
                  key={analyst.analyst_key}
                  className={`professional-terminal-analyst-item ${isExpanded ? "is-expanded" : ""}`.trim()}
                >
                  <button
                    id={analystButtonId}
                    type="button"
                    className={`professional-terminal-analyst-signal ${isExpanded ? "is-expanded" : ""}`.trim()}
                    data-testid="professional-terminal-analyst-signal"
                    aria-expanded={isExpanded}
                    aria-controls={analystDetailId}
                    onClick={() => {
                      const mappedSectionKey = sectionKeyForAnalyst(analyst.analyst_key, availableSectionKeys);
                      if (mappedSectionKey) {
                        setActiveSectionKey(mappedSectionKey);
                      }
                      setExpandedAnalystKeys((currentKeys) =>
                        currentKeys.includes(analyst.analyst_key)
                          ? currentKeys.filter((key) => key !== analyst.analyst_key)
                          : [...currentKeys, analyst.analyst_key],
                      );
                    }}
                  >
                    <span>{analyst.analyst_role}</span>
                    <strong>{analyst.headline}</strong>
                    <small>{analyst.thesis}</small>
                  </button>
                  {isExpanded ? (
                    <div
                      id={analystDetailId}
                      className="professional-terminal-analyst-detail"
                      aria-labelledby={analystButtonId}
                    >
                      <section className="professional-terminal-analyst-report-section">
                        <span className="professional-terminal-analyst-report-label">核心观点</span>
                        <p>{analyst.thesis}</p>
                      </section>

                      {analyst.body_paragraphs.length > 0 ? (
                        <section className="professional-terminal-analyst-report-section">
                          <span className="professional-terminal-analyst-report-label">分析正文</span>
                          {analyst.body_paragraphs.map((paragraph, index) => (
                            <p key={`${analyst.analyst_key}-paragraph-${index}`}>{paragraph}</p>
                          ))}
                        </section>
                      ) : null}

                      <div className="professional-terminal-analyst-report-grid">
                        {analyst.evidence_items.length > 0 ? (
                          <section className="professional-terminal-analyst-report-section">
                            <span className="professional-terminal-analyst-report-label">关键证据</span>
                            <ul>
                              {analyst.evidence_items.map((item, index) => (
                                <li key={`${analyst.analyst_key}-evidence-${index}`}>{item}</li>
                              ))}
                            </ul>
                          </section>
                        ) : null}

                        {analyst.risk_notes.length > 0 ? (
                          <section className="professional-terminal-analyst-report-section">
                            <span className="professional-terminal-analyst-report-label">风险提示</span>
                            <ul>
                              {analyst.risk_notes.map((item, index) => (
                                <li key={`${analyst.analyst_key}-risk-${index}`}>{item}</li>
                              ))}
                            </ul>
                          </section>
                        ) : null}
                      </div>

                      {analyst.chief_analyst_memo ? (
                        <section className="professional-terminal-analyst-report-section">
                          <span className="professional-terminal-analyst-report-label">主笔备忘</span>
                          <p>{analyst.chief_analyst_memo}</p>
                        </section>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </section>

          <div className="professional-terminal-tabs" role="tablist" aria-label="研报章节">
            {sortedSections.map((section) => {
              const isActive = section.section_key === activeSection?.section_key;
              return (
                <button
                  key={section.section_key}
                  type="button"
                  role="tab"
                  id={`professional-terminal-${instanceId}-tab-${section.section_key}`}
                  aria-selected={isActive}
                  aria-controls={`professional-terminal-${instanceId}-panel-${section.section_key}`}
                  className={`professional-terminal-tab ${isActive ? "is-active" : ""}`.trim()}
                  data-testid="professional-terminal-tab"
                  onClick={() => setActiveSectionKey(section.section_key)}
                >
                  {section.title}
                </button>
              );
            })}
          </div>

          {sortedSections.map((section) => {
            const isActive = section.section_key === activeSection?.section_key;
            return (
              <article
                key={section.section_key}
                className="professional-terminal-section"
                data-testid={isActive ? "professional-terminal-active-section" : undefined}
                id={`professional-terminal-${instanceId}-panel-${section.section_key}`}
                role="tabpanel"
                aria-labelledby={`professional-terminal-${instanceId}-tab-${section.section_key}`}
                hidden={!isActive}
              >
                <h4>{section.title}</h4>
                <p>{section.body}</p>
              </article>
            );
          })}
        </main>

        <aside className="professional-terminal-side" data-testid="professional-terminal-side-rail">
          {visibleMetrics.length > 0 ? (
            <section>
              <span className="professional-terminal-label">关键指标</span>
              <div className="professional-terminal-metric-grid">
                {visibleMetrics.map((metric) => {
                  const metricDescription =
                    metric.description?.trim() ||
                    metric.takeaway?.trim() ||
                    metric.comparison.value_display;

                  return (
                    <article
                      key={`${metric.metric_key}-${metric.period}`}
                      className="professional-terminal-metric"
                      data-testid="professional-terminal-metric"
                    >
                      <span>{metric.label}</span>
                      <strong className={directionClassName(metric.comparison.direction)}>
                        {metric.value_display}
                      </strong>
                      <small
                        className={`professional-terminal-metric-description ${directionClassName(
                          metric.comparison.direction,
                        )}`.trim()}
                      >
                        {metricDescription}
                      </small>
                    </article>
                  );
                })}
              </div>
            </section>
          ) : null}

          {renderPayload.conflict_adjudication_summary.length > 0 ? (
            <section className="professional-terminal-conflicts" data-testid="professional-terminal-conflicts">
              <span className="professional-terminal-label">冲突裁决摘要</span>
              {renderPayload.conflict_adjudication_summary.map((conflict) => {
                const isExpanded = conflict.conflict_id === expandedConflictId;
                return (
                  <div key={conflict.conflict_id} className="professional-terminal-conflict-row">
                    <button
                      type="button"
                      className="professional-terminal-conflict-toggle"
                      aria-expanded={isExpanded}
                      onClick={() =>
                        setExpandedConflictId((currentId) =>
                          currentId === conflict.conflict_id ? "" : conflict.conflict_id,
                        )
                      }
                    >
                      <span
                        className={`professional-terminal-severity ${severityClassName(conflict.severity)}`.trim()}
                      >
                        {conflict.conflict_id} {conflict.severity}
                      </span>
                      <span>{conflict.decision}</span>
                    </button>
                    {isExpanded ? (
                      <div className="professional-terminal-conflict-detail">
                        <p>影响分析师：{conflict.impacted_analyst_roles.join("、")}</p>
                        <p>影响章节：{conflict.impacted_section_keys.join("、")}</p>
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </section>
          ) : null}
        </aside>
      </div>
    </section>
  );
}
