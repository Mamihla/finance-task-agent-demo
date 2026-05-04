import { type KeyboardEvent, type ReactNode, useEffect, useId, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type {
  ProfessionalResearchAdjudicationStatus,
  ProfessionalResearchAnalystKey,
  ProfessionalResearchAnalystCardPayload,
  ProfessionalResearchChiefSection,
  ProfessionalResearchComparisonBasis,
  ProfessionalResearchConflictSeverity,
  ProfessionalResearchSectionEvidenceItem,
  ProfessionalResearchKeyNumberItem,
  ProfessionalResearchRenderPayload,
  ProfessionalResearchSignalDirection,
} from "../types";

interface ResearchReportLayoutProps {
  renderPayload: ProfessionalResearchRenderPayload;
}

const FULL_REPORT_SECTION_KEY = "__full_report";
const REPORT_OVERVIEW_SECTION_KEY = "__report_overview";

interface MarkdownSectionItem {
  section_key: string;
  display_order: number;
  title: string;
  heading_id: string;
  markdown: string;
  evidence_items: ProfessionalResearchSectionEvidenceItem[];
}

interface ReportNavigationSection extends ProfessionalResearchChiefSection {
  heading_id?: string;
  markdown?: string;
  is_markdown_section?: boolean;
  is_overview?: boolean;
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

function directionSignalLabel(direction: ProfessionalResearchSignalDirection): string {
  switch (direction) {
    case "positive":
      return "正向信号";
    case "negative":
      return "负向信号";
    case "neutral":
      return "中性信号";
    default:
      return "分化信号";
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

function severityLabel(severity: ProfessionalResearchConflictSeverity): string {
  switch (severity) {
    case "high":
      return "高优先级";
    case "medium":
      return "中优先级";
    default:
      return "低优先级";
  }
}

function adjudicationStatusLabel(status: ProfessionalResearchAdjudicationStatus): string {
  switch (status) {
    case "resolved":
      return "已裁决";
    case "partially_resolved":
      return "部分裁决";
    default:
      return "升级处理";
  }
}

function comparisonBasisLabel(basis: ProfessionalResearchComparisonBasis): string {
  switch (basis) {
    case "yoy":
      return "同比";
    case "qoq":
      return "环比";
    case "vs_peer":
      return "同业";
    case "vs_expectation":
      return "预期差";
    default:
      return "绝对值";
  }
}

function stripTerminalPunctuation(text: string): string {
  return text.trim().replace(/[。！？.!?]+$/u, "");
}

function normalizeComparableText(text: string): string {
  return stripTerminalPunctuation(text).replace(/\s+/g, "");
}

function metricDescriptionLabel(metric: ProfessionalResearchKeyNumberItem): string {
  const explicitDescription = metric.description?.trim();
  if (explicitDescription) {
    return explicitDescription;
  }

  const takeaway = metric.takeaway?.trim();
  if (takeaway) {
    return stripTerminalPunctuation(takeaway);
  }

  return [metric.period, comparisonBasisLabel(metric.comparison.basis)]
    .map((item) => item.trim())
    .filter(Boolean)
    .join(" · ");
}

function buildReportMarkdown({
  reportTitle,
  executiveBullets,
  coreDebate,
  sections,
  fallbackText,
}: {
  reportTitle: string;
  executiveBullets: string[];
  coreDebate: string;
  sections: ProfessionalResearchChiefSection[];
  fallbackText: string;
}) {
  const markdownLines: string[] = [];

  if (reportTitle) {
    markdownLines.push(`# ${reportTitle}`, "");
  }

  if (executiveBullets.length > 0) {
    markdownLines.push("## 摘要", ...executiveBullets.map((bullet) => `- ${bullet}`), "");
  }

  if (coreDebate) {
    markdownLines.push("## 核心争议", coreDebate, "");
  }

  sections.forEach((section) => {
    const title = section.title.trim();
    const body = section.body.trim();
    if (title && body) {
      markdownLines.push(`## ${title}`, body, "");
    }
  });

  const markdown = markdownLines.join("\n").trim();
  if (markdown) {
    return markdown;
  }

  return fallbackText.trim();
}

function copyTextWithTextareaFallback(text: string): boolean {
  const textArea = document.createElement("textarea");
  textArea.value = text;
  textArea.setAttribute("readonly", "true");
  textArea.style.position = "fixed";
  textArea.style.top = "-9999px";
  textArea.style.left = "-9999px";
  document.body.appendChild(textArea);
  textArea.focus();
  textArea.select();
  try {
    return document.execCommand("copy");
  } finally {
    document.body.removeChild(textArea);
  }
}

function copyReportMarkdown(text: string): void {
  if (navigator.clipboard?.writeText) {
    void navigator.clipboard.writeText(text).catch(() => {
      copyTextWithTextareaFallback(text);
    });
    return;
  }
  copyTextWithTextareaFallback(text);
}

function slugifyMarkdownHeading(text: string): string {
  const slug = text
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/gu, "");
  return slug || "section";
}

function markdownHeadingId(text: string): string {
  return `research-report-markdown-${slugifyMarkdownHeading(text)}`;
}

function extractMarkdownSections(
  markdown: string,
  legacySections: ProfessionalResearchChiefSection[],
  analystCards: ProfessionalResearchAnalystCardPayload[],
): MarkdownSectionItem[] {
  const seenTitles = new Map<string, number>();
  let inFence = false;
  const lineMatches = Array.from(markdown.matchAll(/.*(?:\r\n|\n|\r|$)/gu)).filter((match) => match[0] !== "");
  const headings: Array<{ title: string; startIndex: number }> = [];

  lineMatches.forEach((lineMatch) => {
    const line = lineMatch[0].replace(/(?:\r\n|\n|\r)$/u, "");
    const trimmedLine = line.trim();
    if (/^```/u.test(trimmedLine)) {
      inFence = !inFence;
      return;
    }
    if (inFence) {
      return;
    }
    const headingMatch = /^##\s+(.+)$/u.exec(trimmedLine);
    const title = headingMatch?.[1]?.trim();
    if (title) {
      headings.push({ title, startIndex: lineMatch.index ?? 0 });
    }
  });

  return headings.map(({ title, startIndex }, index) => {
    const seenCount = seenTitles.get(title) ?? 0;
    seenTitles.set(title, seenCount + 1);
    const normalizedTitle = seenCount === 0 ? title : `${title} ${seenCount + 1}`;
    const nextHeadingStartIndex = headings[index + 1]?.startIndex ?? markdown.length;
    return {
      section_key: `markdown-${index}-${slugifyMarkdownHeading(normalizedTitle)}`,
      display_order: index + 1,
      title,
      heading_id: markdownHeadingId(normalizedTitle),
      markdown: markdown.slice(startIndex, nextHeadingStartIndex),
      evidence_items: evidenceForMarkdownHeading(title, legacySections, analystCards),
    };
  });
}

function roleMatchesHeading(title: string, role: string): boolean {
  const normalizedTitle = title.toLowerCase();
  if (/利润|盈利|现金流|roe|杠杆|营收|净利/u.test(normalizedTitle) && role.includes("基本面")) {
    return true;
  }
  if (/估值|pe|pb|溢价|隐含利润|同业|低分位/u.test(normalizedTitle) && role.includes("估值")) {
    return true;
  }
  if (/交易|量能|价格|均线|macd|rsi|分水岭/u.test(normalizedTitle) && role.includes("交易")) {
    return true;
  }
  if (/预期|事件|半年报|验证|风险|策略|销量|分红/u.test(normalizedTitle) && role.includes("预期")) {
    return true;
  }
  return false;
}

function evidenceForMarkdownHeading(
  title: string,
  legacySections: ProfessionalResearchChiefSection[],
  analystCards: ProfessionalResearchAnalystCardPayload[],
): ProfessionalResearchSectionEvidenceItem[] {
  const exactLegacySection = legacySections.find((section) => title.includes(section.title) || section.title.includes(title));
  if (exactLegacySection?.evidence_items?.length) {
    return exactLegacySection.evidence_items;
  }

  const matchedEvidence: ProfessionalResearchSectionEvidenceItem[] = [];
  analystCards.forEach((card) => {
    if (!roleMatchesHeading(title, card.analyst_role)) {
      return;
    }
    card.evidence_items.slice(0, 2).forEach((item, index) => {
      matchedEvidence.push({
        evidence_id: `markdown-${slugifyMarkdownHeading(title)}-${card.analyst_key}-${index + 1}`,
        text: item,
        source: "analyst_card",
        analyst_role: card.analyst_role,
      });
    });
  });
  return matchedEvidence.slice(0, 4);
}

function reactNodeToText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }
  if (Array.isArray(node)) {
    return node.map(reactNodeToText).join("");
  }
  return "";
}

function ReportMarkdownBody({
  activeHeadingId,
  markdown,
  primaryHeadingId,
}: {
  activeHeadingId: string;
  markdown: string;
  primaryHeadingId?: string;
}) {
  const trackedHeadingOccurrences = new Map<string, number>();
  let trackedHeadingCount = 0;
  const headingComponent = (level: 1 | 2 | 3 | 4 | 5 | 6) =>
    function MarkdownHeading({ children }: { children?: ReactNode }) {
      const headingText = reactNodeToText(children);
      const isTrackedHeading = level === 2;
      let headingId: string | undefined;
      if (isTrackedHeading) {
        trackedHeadingCount += 1;
        const seenCount = trackedHeadingOccurrences.get(headingText) ?? 0;
        trackedHeadingOccurrences.set(headingText, seenCount + 1);
        const normalizedTitle = seenCount === 0 ? headingText : `${headingText} ${seenCount + 1}`;
        headingId = primaryHeadingId && trackedHeadingCount === 1 ? primaryHeadingId : markdownHeadingId(normalizedTitle);
      }
      const isActive = isTrackedHeading && headingId === activeHeadingId;
      const HeadingTag = `h${Math.min(level + 1, 6)}` as keyof JSX.IntrinsicElements;
      return (
        <HeadingTag
          className="research-report-layout-markdown-heading"
          data-active={isActive ? "true" : undefined}
          id={headingId}
        >
          {children}
        </HeadingTag>
      );
    };

  return (
    <div className="research-report-layout-markdown-body" data-testid="research-report-full-markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: headingComponent(1),
          h2: headingComponent(2),
          h3: headingComponent(3),
          h4: headingComponent(4),
          h5: headingComponent(5),
          h6: headingComponent(6),
          p({ children }) {
            return <p className="research-report-layout-markdown-paragraph">{children}</p>;
          },
          ul({ children }) {
            return <ul className="research-report-layout-markdown-list">{children}</ul>;
          },
          ol({ children }) {
            return <ol className="research-report-layout-markdown-list">{children}</ol>;
          },
          table({ children }) {
            return (
              <div className="research-report-layout-markdown-table-wrap">
                <table className="research-report-layout-markdown-table">{children}</table>
              </div>
            );
          },
        }}
      >
        {markdown}
      </ReactMarkdown>
    </div>
  );
}

export function ResearchReportLayout({ renderPayload }: ResearchReportLayoutProps) {
  const layoutIdPrefix = useId().replace(/:/g, "");
  const chiefCard = renderPayload.chief_report_card;
  const chiefReport = renderPayload.chief_report_block;
  const sortedSections = useMemo(
    () => [...chiefReport.sections].sort((left, right) => left.display_order - right.display_order),
    [chiefReport.sections],
  );
  const sortedAnalystCards = useMemo(
    () => [...renderPayload.analyst_cards].sort((left, right) => left.display_order - right.display_order),
    [renderPayload.analyst_cards],
  );
  const visibleMetrics = chiefCard.key_numbers_strip.slice(0, 4);
  const reportTitle = chiefReport.report_title?.trim() || chiefCard.report_title?.trim() || "";
  const executiveBullets =
    chiefReport.executive_bullets?.filter((item) => item.trim()) ??
    chiefCard.executive_bullets?.filter((item) => item.trim()) ??
    [];
  const coreDebate = chiefReport.core_debate?.trim() || chiefCard.core_debate?.trim() || "";
  const explicitReportMarkdown = chiefReport.report_markdown?.trim() ?? "";
  const sourceReportMarkdownRaw = chiefReport.source_report_markdown ?? "";
  const hasSourceReportMarkdown = sourceReportMarkdownRaw.trim().length > 0;
  const reportMarkdown =
    explicitReportMarkdown ||
    buildReportMarkdown({
      reportTitle,
      executiveBullets,
      coreDebate,
      sections: sortedSections,
      fallbackText: chiefReport.report_text ?? "",
    });
  const markdownSections = useMemo(
    () => (hasSourceReportMarkdown ? extractMarkdownSections(sourceReportMarkdownRaw, sortedSections, sortedAnalystCards) : []),
    [hasSourceReportMarkdown, sourceReportMarkdownRaw, sortedAnalystCards, sortedSections],
  );
  const useMarkdownSections = hasSourceReportMarkdown && markdownSections.length > 0;
  const exportReportMarkdown = hasSourceReportMarkdown ? sourceReportMarkdownRaw : "";
  const reportNavigationSections = useMemo<ReportNavigationSection[]>(() => {
    const overviewSection: ReportNavigationSection | null = reportMarkdown
      ? {
          section_key: REPORT_OVERVIEW_SECTION_KEY,
          display_order: 0,
          title: "主稿概览",
          body: reportMarkdown,
          source_analyst_roles: [],
          related_conflict_ids: [],
          evidence_items: [],
          heading_id: markdownHeadingId("主稿概览"),
          markdown: reportMarkdown,
          is_markdown_section: true,
          is_overview: true,
        }
      : null;

    if (useMarkdownSections) {
      return [
        ...(overviewSection ? [overviewSection] : []),
        ...markdownSections.map((item) => ({
          section_key: item.section_key,
          display_order: item.display_order,
          title: item.title,
          body: item.markdown,
          source_analyst_roles: [],
          related_conflict_ids: [],
          evidence_items: item.evidence_items,
          heading_id: item.heading_id,
          markdown: item.markdown,
          is_markdown_section: true,
        })),
      ];
    }

    if (overviewSection) {
      return [overviewSection, ...sortedSections];
    }

    if (!reportMarkdown) {
      return sortedSections;
    }
    return sortedSections;
  }, [markdownSections, reportMarkdown, sortedSections, useMarkdownSections]);
  const summary = chiefCard.summary?.trim() ?? "";
  const visibleSummary =
    summary && !executiveBullets.some((bullet) => normalizeComparableText(bullet) === normalizeComparableText(summary))
      ? summary
      : "";

  const [activeSectionKey, setActiveSectionKey] = useState(reportNavigationSections[0]?.section_key ?? "");
  const [expandedAnalystKeys, setExpandedAnalystKeys] = useState<ProfessionalResearchAnalystKey[]>(() =>
    sortedAnalystCards[0]?.analyst_key ? [sortedAnalystCards[0].analyst_key] : [],
  );

  useEffect(() => {
    if (!reportNavigationSections.some((section) => section.section_key === activeSectionKey)) {
      setActiveSectionKey(reportNavigationSections[0]?.section_key ?? "");
    }
  }, [activeSectionKey, reportNavigationSections]);

  useEffect(() => {
    setExpandedAnalystKeys((currentKeys) =>
      currentKeys.filter((key) => sortedAnalystCards.some((card) => card.analyst_key === key)),
    );
  }, [sortedAnalystCards]);

  const activeSection =
    reportNavigationSections.find((section) => section.section_key === activeSectionKey) ??
    reportNavigationSections[0] ??
    null;
  const isFullReportSection = activeSection?.section_key === FULL_REPORT_SECTION_KEY;
  const isMarkdownSection = Boolean(activeSection?.is_markdown_section);
  const activeEvidenceItems =
    isFullReportSection || activeSection?.is_overview ? [] : activeSection?.evidence_items ?? [];
  const shouldRenderFrontmatter =
    !isMarkdownSection && !isFullReportSection && (reportTitle || executiveBullets.length > 0 || coreDebate);
  const shouldRenderSummary = !isMarkdownSection && !isFullReportSection && Boolean(visibleSummary);

  const tabId = (sectionKey: string) => `research-report-${layoutIdPrefix}-tab-${sectionKey}`;
  const panelId = (sectionKey: string) => `research-report-${layoutIdPrefix}-panel-${sectionKey}`;
  const conflictId = (itemId: string) => `research-report-${layoutIdPrefix}-conflict-${itemId}`;
  const analystToggleId = (analystKey: string) => `research-report-${layoutIdPrefix}-analyst-toggle-${analystKey}`;
  const analystPanelId = (analystKey: string) => `research-report-${layoutIdPrefix}-analyst-panel-${analystKey}`;

  const focusSectionTab = (sectionKey: string) => {
    document.getElementById(tabId(sectionKey))?.focus();
  };

  const focusConflictSummary = (itemId: string) => {
    document.getElementById(conflictId(itemId))?.focus();
  };

  const headingIdForNavigationSection = (section: ReportNavigationSection) =>
    section.heading_id ?? markdownHeadingId(section.title);

  const activateSection = (sectionKey: string) => {
    const nextSection = reportNavigationSections.find((section) => section.section_key === sectionKey);
    if (!nextSection) {
      return;
    }
    setActiveSectionKey(sectionKey);
    if (useMarkdownSections && !nextSection.is_overview) {
      window.setTimeout(() => {
        document.getElementById(headingIdForNavigationSection(nextSection))?.scrollIntoView?.({ block: "start" });
      }, 0);
    }
    focusSectionTab(sectionKey);
  };

  const activateSectionByIndex = (sectionIndex: number) => {
    const nextSection = reportNavigationSections[sectionIndex];
    if (!nextSection) {
      return;
    }
    activateSection(nextSection.section_key);
  };

  const activateConflictImpactSection = (sectionKey?: string, sectionTitle?: string) => {
    if (sectionKey && reportNavigationSections.some((section) => section.section_key === sectionKey)) {
      activateSection(sectionKey);
      return;
    }
    if (sectionTitle) {
      const matchedSection = reportNavigationSections.find(
        (section) => section.title.includes(sectionTitle) || sectionTitle.includes(section.title),
      );
      if (matchedSection) {
        activateSection(matchedSection.section_key);
        return;
      }
    }
    if (useMarkdownSections && reportNavigationSections[0]) {
      activateSection(reportNavigationSections[0].section_key);
    }
  };

  const handleSectionTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, sectionIndex: number) => {
    if (reportNavigationSections.length === 0) {
      return;
    }

    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      activateSectionByIndex((sectionIndex + 1) % reportNavigationSections.length);
      return;
    }

    if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      activateSectionByIndex((sectionIndex - 1 + reportNavigationSections.length) % reportNavigationSections.length);
      return;
    }

    if (event.key === "Home") {
      event.preventDefault();
      activateSectionByIndex(0);
      return;
    }

    if (event.key === "End") {
      event.preventDefault();
      activateSectionByIndex(reportNavigationSections.length - 1);
    }
  };

  const handleCopyReport = () => {
    if (!exportReportMarkdown) {
      return;
    }
    copyReportMarkdown(exportReportMarkdown);
  };

  const handleExportMarkdown = () => {
    if (!exportReportMarkdown) {
      return;
    }
    const blob = new Blob([exportReportMarkdown], { type: "text/markdown;charset=utf-8" });
    const href = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    const fileStem = (reportTitle || chiefCard.company_name || "professional-research")
      .replace(/[\\/:*?"<>|]/g, "")
      .trim();
    anchor.href = href;
    anchor.download = `${fileStem || "professional-research"}.md`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(href);
  };

  return (
    <section className="research-report-layout" data-testid="research-report-layout">
      <header className="research-report-layout-header">
        <div className="research-report-layout-identity">
          <p className="professional-research-kicker">Professional Research</p>
          <div className="research-report-layout-company">
            <h3>{chiefCard.company_name}</h3>
            {chiefCard.stock_code ? <span className="research-report-layout-stock-code">{chiefCard.stock_code}</span> : null}
          </div>
        </div>
        <div className="research-report-layout-header-actions">
          <button
            type="button"
            className="research-report-layout-action"
            disabled={!hasSourceReportMarkdown}
            onClick={handleCopyReport}
          >
            复制终稿
          </button>
          <button
            type="button"
            className="research-report-layout-action"
            disabled={!hasSourceReportMarkdown}
            onClick={handleExportMarkdown}
          >
            导出 Markdown
          </button>
          {!hasSourceReportMarkdown ? (
            <span className="research-report-layout-source-status">原始终稿未生成</span>
          ) : null}
          <div
            className={`research-report-layout-signal ${directionClassName(chiefCard.signal_direction)}`.trim()}
            data-testid="research-report-signal"
          >
            {chiefCard.signal_label}
          </div>
        </div>
      </header>

      {shouldRenderFrontmatter ? (
        <section className="research-report-layout-frontmatter">
          {reportTitle ? <h2 className="research-report-layout-report-title">{reportTitle}</h2> : null}
          {executiveBullets.length > 0 ? (
            <ul className="research-report-layout-executive-bullets">
              {executiveBullets.map((bullet, index) => (
                <li key={`executive-bullet-${index}`}>{bullet}</li>
              ))}
            </ul>
          ) : null}
          {coreDebate ? <p className="research-report-layout-core-debate">{coreDebate}</p> : null}
        </section>
      ) : null}

      {shouldRenderSummary ? <p className="research-report-layout-summary">{visibleSummary}</p> : null}

      <div className="research-report-layout-metrics">
        {visibleMetrics.map((metric) => {
          const descriptionLabel = metricDescriptionLabel(metric);
          return (
            <article
              key={`${metric.metric_key}-${metric.period}`}
              className={`research-report-layout-metric ${directionClassName(metric.comparison.direction)}`.trim()}
              data-testid="research-report-metric"
              aria-label={`${metric.label} ${metric.value_display} ${descriptionLabel} ${directionSignalLabel(metric.comparison.direction)}`.trim()}
            >
              <span className="research-report-layout-metric-label">{metric.label}</span>
              <span className="research-report-layout-metric-reading" data-testid="research-report-metric-reading">
                <strong className="research-report-layout-metric-value">{metric.value_display}</strong>
                {descriptionLabel ? (
                  <span className="research-report-layout-metric-description">{descriptionLabel}</span>
                ) : null}
              </span>
              <span className="research-report-layout-visually-hidden">
                {directionSignalLabel(metric.comparison.direction)}
              </span>
            </article>
          );
        })}
      </div>

      <div className="research-report-layout-main">
        <section className="research-report-layout-panel research-report-layout-panel-left">
          <div className="research-report-layout-tabs" role="tablist" aria-label="研报章节">
            {reportNavigationSections.map((section, sectionIndex) => {
              const isActive = section.section_key === activeSection?.section_key;
              return (
                <button
                  id={tabId(section.section_key)}
                  key={section.section_key}
                  type="button"
                  role="tab"
                  className={`research-report-layout-tab ${isActive ? "is-active" : ""}`.trim()}
                  data-testid="research-report-tab"
                  aria-selected={isActive}
                  aria-controls={panelId(section.section_key)}
                  tabIndex={isActive ? 0 : -1}
                  onClick={() => activateSection(section.section_key)}
                  onKeyDown={(event) => handleSectionTabKeyDown(event, sectionIndex)}
                >
                  {section.title}
                </button>
              );
            })}
          </div>

          {activeSection ? (
            <article
              id={panelId(activeSection.section_key)}
              className="research-report-layout-section"
              role="tabpanel"
              aria-labelledby={tabId(activeSection.section_key)}
            >
              {!isMarkdownSection ? <h4>{activeSection.title}</h4> : null}
              {!isFullReportSection && !isMarkdownSection ? (
              <div className="research-report-layout-section-meta">
                {activeSection.source_analyst_roles.length > 0 ? (
                  <span>来源：{activeSection.source_analyst_roles.join("、")}</span>
                ) : null}
                {activeSection.related_conflict_ids.length > 0 ? (
                  <span>
                    冲突：
                    {activeSection.related_conflict_ids.map((conflictId, index) => (
                      <span key={conflictId}>
                        {index > 0 ? "、" : null}
                        <button
                          type="button"
                          className="research-report-layout-section-conflict-link"
                          onClick={() => focusConflictSummary(conflictId)}
                        >
                          {conflictId}
                        </button>
                      </span>
                    ))}
                  </span>
                ) : null}
              </div>
              ) : null}
              {isFullReportSection || isMarkdownSection ? (
                <ReportMarkdownBody
                  activeHeadingId={headingIdForNavigationSection(activeSection)}
                  markdown={activeSection.markdown ?? activeSection.body}
                  primaryHeadingId={!activeSection.is_overview ? headingIdForNavigationSection(activeSection) : undefined}
                />
              ) : (
                <p className="research-report-layout-section-body" data-testid="research-report-section-body">
                  {activeSection.body}
                </p>
              )}
            </article>
          ) : null}

          {renderPayload.conflict_adjudication_summary.length > 0 ? (
            <section
              className="research-report-layout-conflicts"
              data-testid="research-report-conflict-summary"
            >
              <div className="research-report-layout-panel-title">冲突裁决摘要</div>
              <div className="research-report-layout-conflict-list">
                {renderPayload.conflict_adjudication_summary.map((item) => {
                  const impactedTitles = item.impacted_sections?.map((section) => section.title).filter(Boolean) ?? [];
                  return (
                    <article key={item.conflict_id} className="research-report-layout-conflict-item">
                      <button
                        id={conflictId(item.conflict_id)}
                        type="button"
                        className="research-report-layout-conflict-button"
                        onClick={() =>
                          activateConflictImpactSection(item.impacted_section_keys[0], item.impacted_sections?.[0]?.title)
                        }
                      >
                        <span
                          className={`research-report-layout-severity ${severityClassName(item.severity)}`.trim()}
                        >
                          {item.conflict_id} {severityLabel(item.severity)}
                        </span>
                        <span className="research-report-layout-status">
                          {adjudicationStatusLabel(item.adjudication_status)}
                        </span>
                        <span className="research-report-layout-conflict-decision">{item.decision}</span>
                      </button>
                      {item.parties?.length ? (
                        <div className="research-report-layout-conflict-parties">
                          {item.parties.map((party, index) => (
                            <section key={`${item.conflict_id}-party-${index}`} className="research-report-layout-conflict-party">
                              <span className="research-report-layout-conflict-party-role">{party.role || party.dimension}</span>
                              {party.signal ? <p>{party.signal}</p> : null}
                              {party.evidence_items.length > 0 ? (
                                <ul>
                                  {party.evidence_items.slice(0, 2).map((evidenceItem, evidenceIndex) => (
                                    <li key={`${item.conflict_id}-party-${index}-evidence-${evidenceIndex}`}>{evidenceItem}</li>
                                  ))}
                                </ul>
                              ) : null}
                            </section>
                          ))}
                        </div>
                      ) : null}
                      {item.resolution ? (
                        <div className="research-report-layout-conflict-resolution">
                          {item.resolution.decision_type ? <span>{item.resolution.decision_type}</span> : null}
                          {item.resolution.judgment ? <p>{item.resolution.judgment}</p> : null}
                          {item.resolution.conclusion ? <p>{item.resolution.conclusion}</p> : null}
                        </div>
                      ) : null}
                      {impactedTitles.length > 0 ? (
                        <p className="research-report-layout-conflict-impact">影响：{impactedTitles.join("、")}</p>
                      ) : null}
                    </article>
                  );
                })}
              </div>
            </section>
          ) : null}
        </section>

        <section className="research-report-layout-panel research-report-layout-panel-right">
          <aside className="research-report-layout-evidence-sidebar" data-testid="research-report-evidence-sidebar">
            <div className="research-report-layout-panel-title">本节证据</div>
            {activeEvidenceItems.length > 0 ? (
              <ul className="research-report-layout-evidence-list">
                {activeEvidenceItems.map((item) => (
                  <li key={item.evidence_id}>
                    {item.analyst_role ? <span>{item.analyst_role}</span> : null}
                    <p>{item.text}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="research-report-layout-empty-evidence">本节暂无结构化证据。</p>
            )}
          </aside>
          <div className="research-report-layout-panel-title">分析师视角</div>
          <div className="research-report-layout-analyst-list">
            {sortedAnalystCards.map((card) => {
              const isExpanded = expandedAnalystKeys.includes(card.analyst_key);
              return (
                <article
                  key={`${card.analyst_key}-${card.display_order}`}
                  className={`research-report-layout-analyst ${isExpanded ? "is-expanded" : ""}`.trim()}
                >
                  <button
                    id={analystToggleId(card.analyst_key)}
                    type="button"
                    className="research-report-layout-analyst-toggle"
                    data-testid="research-report-analyst-toggle"
                    aria-expanded={isExpanded}
                    aria-controls={analystPanelId(card.analyst_key)}
                    onClick={() => {
                      setExpandedAnalystKeys((currentKeys) =>
                        currentKeys.includes(card.analyst_key)
                          ? currentKeys.filter((key) => key !== card.analyst_key)
                          : [...currentKeys, card.analyst_key],
                      );
                    }}
                  >
                    <span className="research-report-layout-analyst-role">{card.analyst_role}</span>
                    <span className="research-report-layout-analyst-headline">{card.headline}</span>
                    <span className="research-report-layout-analyst-counts">
                      {card.evidence_items.length} 证据 · {card.risk_notes.length} 风险
                    </span>
                  </button>

                  {isExpanded ? (
                    <div
                      id={analystPanelId(card.analyst_key)}
                      className="research-report-layout-analyst-body"
                      role="region"
                      aria-labelledby={analystToggleId(card.analyst_key)}
                    >
                      <section className="research-report-layout-analyst-section">
                        <span className="research-report-layout-analyst-section-title">观点</span>
                        {card.core_profile_sentence ? (
                          <p className="research-report-layout-analyst-profile">{card.core_profile_sentence}</p>
                        ) : null}
                        <p className="research-report-layout-analyst-thesis">{card.thesis}</p>
                      </section>

                      {card.body_paragraphs.length > 0 ? (
                        <section className="research-report-layout-analyst-section">
                          <span className="research-report-layout-analyst-section-title">正文</span>
                          <div className="research-report-layout-analyst-paragraphs">
                            {card.body_paragraphs.map((paragraph, index) => (
                              <p key={`${card.analyst_key}-body-${index}`}>{paragraph}</p>
                            ))}
                          </div>
                        </section>
                      ) : null}

                      <div
                        className="research-report-layout-analyst-workpaper-grid"
                        data-testid="research-report-analyst-workpaper-grid"
                      >
                        {card.evidence_items.length > 0 ? (
                          <section
                            className="research-report-layout-analyst-workpaper-section"
                            data-testid="research-report-analyst-workpaper-section"
                          >
                            <span className="research-report-layout-analyst-section-title">证据</span>
                            <ul className="research-report-layout-analyst-list-items">
                              {card.evidence_items.map((item, index) => (
                                <li key={`${card.analyst_key}-evidence-${index}`}>{item}</li>
                              ))}
                            </ul>
                          </section>
                        ) : null}

                        {card.risk_notes.length > 0 ? (
                          <section
                            className="research-report-layout-analyst-workpaper-section"
                            data-testid="research-report-analyst-workpaper-section"
                          >
                            <span className="research-report-layout-analyst-section-title">风险</span>
                            <ul className="research-report-layout-analyst-list-items">
                              {card.risk_notes.map((item, index) => (
                                <li key={`${card.analyst_key}-risk-${index}`}>{item}</li>
                              ))}
                            </ul>
                          </section>
                        ) : null}

                        {card.chief_analyst_memo ? (
                          <section
                            className="research-report-layout-analyst-workpaper-section"
                            data-testid="research-report-analyst-workpaper-section"
                          >
                            <span className="research-report-layout-analyst-section-title">总稿处理</span>
                            <p className="research-report-layout-analyst-memo">{card.chief_analyst_memo}</p>
                          </section>
                        ) : null}
                      </div>
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        </section>
      </div>
    </section>
  );
}
