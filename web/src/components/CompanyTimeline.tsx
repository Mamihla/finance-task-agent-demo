import type { CompanyTimelineResponse, TimelineItem } from "../types";

interface CompanyTimelineProps {
  companies: string[];
  selectedCompany: string;
  marketStateDisabled: boolean;
  professionalResearchDisabled: boolean;
  timeline: CompanyTimelineResponse | null;
  timelineLoading: boolean;
  timelineError: string;
  expandedTimelineItemId: string;
  onCompanyChange: (companyName: string) => void;
  onRunMarketState: () => void;
  onRunProfessionalResearch: () => void;
  onToggleItem: (announcementId: string) => void;
  onFollowup: (item: TimelineItem) => void;
}

function getEmptyStateText(timeline: CompanyTimelineResponse | null) {
  if (!timeline || timeline.empty_reason === "no_runtime_data") {
    return "当前环境没有可用的本地公告运行数据，时间线暂时无法展示。";
  }
  if (timeline.empty_reason === "no_company_announcements") {
    return "当前运行数据里还没有这家公司的公告，可先准备对应运行资产。";
  }
  return "暂无可展示的公告时间线。";
}

export function CompanyTimeline({
  companies,
  selectedCompany,
  marketStateDisabled,
  professionalResearchDisabled,
  timeline,
  timelineLoading,
  timelineError,
  expandedTimelineItemId,
  onCompanyChange,
  onRunMarketState,
  onRunProfessionalResearch,
  onToggleItem,
  onFollowup,
}: CompanyTimelineProps) {
  const hasCompanies = companies.length > 0;
  const itemCount = timeline?.items.length ?? 0;
  const marketStateLabel = selectedCompany ? `分析${selectedCompany}当前市场状况` : "分析当前市场状况";
  const professionalResearchLabel = selectedCompany ? `对${selectedCompany}做专业研报分析` : "对该公司做专业研报分析";

  return (
    <>
      <section className="info-card company-selector-card">
        <div className="timeline-card-header">
          <div>
            <p className="eyebrow">Company</p>
            <h2>选择公司</h2>
          </div>
        </div>
        <label className="timeline-select-label" htmlFor="timeline-company-select">
          公告时间线公司
        </label>
        <select
          id="timeline-company-select"
          className="timeline-company-select"
          data-testid="timeline-company-select"
          value={selectedCompany}
          onChange={(event) => onCompanyChange(event.target.value)}
          disabled={!hasCompanies}
        >
          {!hasCompanies ? <option value="">暂无公司</option> : null}
          {companies.map((company) => (
            <option key={company} value={company}>
              {company}
            </option>
          ))}
        </select>
      </section>

      <section className="info-card market-state-quick-card" data-testid="market-state-quick-action-card">
        <div className="timeline-card-header">
          <div>
            <p className="eyebrow">Deep Research</p>
            <h2>市场状况分析</h2>
          </div>
          <span className="timeline-type-chip">单公司</span>
        </div>
        <p className="market-state-quick-copy">
          固定从基本面、公告或事件、技术面三个维度做研究型综合判断，不给买卖建议。
        </p>
        <button
          type="button"
          className="market-state-quick-button"
          data-testid="market-state-quick-action-button"
          onClick={onRunMarketState}
          disabled={marketStateDisabled}
        >
          {marketStateLabel}
        </button>
      </section>

      <section className="info-card professional-research-quick-card" data-testid="professional-research-quick-action-card">
        <div className="timeline-card-header">
          <div>
            <p className="eyebrow">Deep Research</p>
            <h2>专业研报分析</h2>
          </div>
          <span className="timeline-type-chip">同业比较</span>
        </div>
        <p className="market-state-quick-copy">
          重点拆解同业比较、预期差与核心驱动，并补充质量缺口与风险提示。
        </p>
        <button
          type="button"
          className="professional-research-quick-button"
          data-testid="professional-research-quick-action-button"
          onClick={onRunProfessionalResearch}
          disabled={professionalResearchDisabled}
        >
          {professionalResearchLabel}
        </button>
      </section>

      <section className="info-card timeline-card" data-testid="timeline-card">
        <div className="timeline-card-header">
          <div>
            <p className="eyebrow">Timeline</p>
            <h2>公告时间线</h2>
          </div>
          <span className="timeline-count-chip">{itemCount} 条</span>
        </div>

        <div className="timeline-card-body">
          {timelineLoading ? (
            <div className="timeline-status" data-testid="timeline-loading">
              正在加载公告时间线...
            </div>
          ) : null}

          {!timelineLoading && timelineError ? (
            <div className="timeline-status error" data-testid="timeline-error">
              {timelineError}
            </div>
          ) : null}

          {!timelineLoading && !timelineError && (!timeline?.data_available || itemCount === 0) ? (
            <div className="timeline-empty-state" data-testid="timeline-empty-state">
              {getEmptyStateText(timeline)}
            </div>
          ) : null}

          {!timelineLoading && !timelineError && timeline?.data_available && itemCount > 0 ? (
            <div className="timeline-list">
              {timeline.items.map((item) => {
                const isExpanded = expandedTimelineItemId === item.announcement_id;
                return (
                  <article
                    key={item.announcement_id}
                    className={`timeline-item ${isExpanded ? "expanded" : ""}`}
                    data-testid={`timeline-item-${item.announcement_id}`}
                  >
                    <span className="timeline-item-dot" aria-hidden="true" />
                    <span className="timeline-item-line" aria-hidden="true" />
                    <button
                      type="button"
                      className="timeline-item-toggle"
                      onClick={() => onToggleItem(item.announcement_id)}
                    >
                      <div className="timeline-item-top">
                        <span className="timeline-date">{item.announcement_date}</span>
                        <span className="timeline-type-chip">{item.type_label}</span>
                      </div>
                      <h3>{item.announcement_title}</h3>
                      <p className="timeline-item-summary">{item.summary}</p>
                    </button>

                    {isExpanded ? (
                      <div className="timeline-item-detail" data-testid={`timeline-detail-${item.announcement_id}`}>
                        <div className="timeline-detail-row">
                          <span className="timeline-detail-label">类型</span>
                          <span>{item.type_label}</span>
                        </div>
                        <div className="timeline-detail-row">
                          <span className="timeline-detail-label">摘要</span>
                          <p>{item.summary}</p>
                        </div>
                        <div className="timeline-detail-row">
                          <span className="timeline-detail-label">详情</span>
                          <p>{item.detail_text}</p>
                        </div>

                        {item.evidence ? (
                          <div className="timeline-evidence">
                            <span className="timeline-detail-label">原文引用</span>
                            <blockquote>{item.evidence.quote_text}</blockquote>
                            <p className="timeline-evidence-meta">第 {item.evidence.page_number} 页</p>
                          </div>
                        ) : null}

                        <button
                          type="button"
                          className="timeline-followup-button"
                          onClick={() => onFollowup(item)}
                        >
                          追问此公告
                        </button>
                      </div>
                    ) : null}
                  </article>
                );
              })}
            </div>
          ) : null}
        </div>
      </section>
    </>
  );
}
