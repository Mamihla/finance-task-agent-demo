import { useMemo, useState } from "react";

import type { ProfessionalResearchChiefReportPayload } from "../types";

interface ChiefReportBlockProps {
  payload: ProfessionalResearchChiefReportPayload;
}

export function ChiefReportBlock({ payload }: ChiefReportBlockProps) {
  const sortedSections = useMemo(
    () => [...payload.sections].sort((left, right) => left.display_order - right.display_order),
    [payload.sections],
  );
  const [collapsedKeys, setCollapsedKeys] = useState<string[]>([]);

  function toggleSection(sectionKey: string) {
    setCollapsedKeys((currentKeys) =>
      currentKeys.includes(sectionKey)
        ? currentKeys.filter((currentKey) => currentKey !== sectionKey)
        : [...currentKeys, sectionKey],
    );
  }

  return (
    <section className="chief-report-block professional-research-chief-card" data-testid="chief-report-block">
      <div className="chief-report-block-header">
        <div>
          <p className="professional-research-kicker">Chief Report</p>
          <h3>{payload.title}</h3>
          <p className="professional-research-subtitle">六章正文按裁决主线展开，支持逐章收起与展开。</p>
        </div>
        <div className="professional-research-badge">{sortedSections.length} sections</div>
      </div>

      <div className="chief-report-block-sections">
        {sortedSections.map((section) => {
          const isExpanded = !collapsedKeys.includes(section.section_key);

          return (
            <article key={section.section_key} className="chief-report-block-section">
              <div className="chief-report-block-section-header">
                <h4 data-testid="chief-report-section-title">{section.title}</h4>
                <button
                  type="button"
                  className="chief-report-toggle"
                  onClick={() => toggleSection(section.section_key)}
                  aria-expanded={isExpanded}
                >
                  {isExpanded ? "收起" : "展开"}
                </button>
              </div>
              {isExpanded ? <p className="chief-report-block-body">{section.body}</p> : null}
            </article>
          );
        })}
      </div>
    </section>
  );
}
