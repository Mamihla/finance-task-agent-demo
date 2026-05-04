import type { MarketStateDimension, MarketStateSummaryPayload } from "../types";

interface MarketStateSummaryCardProps {
  payload: MarketStateSummaryPayload;
}

function statusClassName(status: string) {
  if (status === "偏强") {
    return "is-positive";
  }
  if (status === "承压") {
    return "is-negative";
  }
  return "is-neutral";
}

function SectionList({ items, emptyText }: { items: string[]; emptyText: string }) {
  if (items.length <= 0) {
    return <p className="market-state-section-empty">{emptyText}</p>;
  }

  return (
    <ul>
      {items.map((item, index) => (
        <li key={`${item}-${index}`}>{item}</li>
      ))}
    </ul>
  );
}

function DimensionCard({ item }: { item: MarketStateDimension }) {
  return (
    <article className="market-state-dimension-card" data-testid={`market-state-dimension-${item.dimension}`}>
      <div className="market-state-dimension-top">
        <h4>{item.dimension}</h4>
        <span className={`market-state-status-chip ${statusClassName(item.status)}`.trim()}>{item.status}</span>
      </div>
      <p className="market-state-dimension-summary">{item.summary}</p>
      {item.data_gap ? <p className="market-state-dimension-gap">{`信息缺口：${item.data_gap}`}</p> : null}
    </article>
  );
}

export function MarketStateSummaryCard({ payload }: MarketStateSummaryCardProps) {
  const showEnhancementMeta = Boolean(payload.mcp_enhanced && payload.enhancement_source);

  return (
    <section className="market-state-card" data-testid="market-state-summary-card">
      <div className="market-state-card-header">
        <div>
          <p className="market-state-kicker">Market State</p>
          <h3>{payload.title}</h3>
          {payload.subtitle ? <p className="market-state-subtitle">{payload.subtitle}</p> : null}
        </div>
        <div className="market-state-header-meta">
          <span className={`market-state-status-chip ${statusClassName(payload.overall_state)}`.trim()}>
            {payload.overall_state}
          </span>
          <span className="market-state-date">{payload.analysis_date}</span>
        </div>
      </div>

      <div className="market-state-observation">
        <strong>总体判断</strong>
        <p>{payload.planner_observation}</p>
      </div>

      {showEnhancementMeta ? (
        <div className="market-state-enhancement" data-testid="market-state-enhancement">
          <span className="market-state-section-title">专业数据增强</span>
          <p>{payload.enhancement_source}</p>
          {payload.latest_trading_date ? (
            <p className="market-state-enhancement-meta">{`最新交易日：${payload.latest_trading_date}`}</p>
          ) : null}
          {payload.analysis_timeframe ? (
            <p className="market-state-enhancement-meta">{`分析窗口：${payload.analysis_timeframe}`}</p>
          ) : null}
          {payload.mcp_analysis_summary ? (
            <p className="market-state-enhancement-summary">{payload.mcp_analysis_summary}</p>
          ) : null}
        </div>
      ) : null}

      <div className="market-state-dimension-grid">
        {payload.dimensions.map((item) => (
          <DimensionCard key={item.dimension} item={item} />
        ))}
      </div>

      <div className="market-state-note">
        <span className="market-state-section-title">一致性或冲突点</span>
        <p>{payload.consistency_note}</p>
      </div>

      <div className="market-state-bottom-grid">
        <section className="market-state-section">
          <span className="market-state-section-title">主要风险</span>
          <SectionList items={payload.key_risks} emptyText="暂无新增主要风险提示。" />
        </section>

        <section className="market-state-section">
          <span className="market-state-section-title">信息缺口</span>
          <SectionList items={payload.missing_data} emptyText="暂无额外信息缺口。" />
        </section>
      </div>
    </section>
  );
}
