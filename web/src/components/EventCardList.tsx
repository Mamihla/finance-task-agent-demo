import type { EventCardItem, EventCardListPayload } from "../types";

interface EventCardListProps {
  payload: EventCardListPayload;
}

function SourceMeta({ card }: { card: EventCardItem }) {
  const pageNumber = Number.isFinite(card.source_ref.page_number) && card.source_ref.page_number > 0
    ? `第 ${card.source_ref.page_number} 页`
    : "页码未披露";
  return (
    <div className="event-card-source-meta">
      <span>{card.source_ref.announcement_title}</span>
      <span>{card.source_ref.announcement_date}</span>
      <span>{pageNumber}</span>
    </div>
  );
}

export function EventCardList({ payload }: EventCardListProps) {
  return (
    <section className="event-card-list" data-testid="event-card-list">
      <div className="event-card-list-header">
        <div>
          <p className="event-card-kicker">Structured Event</p>
          <h3>{payload.title}</h3>
          {payload.subtitle ? <p className="event-card-subtitle">{payload.subtitle}</p> : null}
        </div>
        <div className="event-card-badge-wrap">
          <span className="event-card-badge">{`${payload.display_count}/${payload.total_hits}`}</span>
        </div>
      </div>

      <div className="event-card-list-body">
        {payload.cards.map((card) => (
          <article key={card.event_id} className="event-card-item" data-testid="event-card-item">
            <div className="event-card-item-header">
              <span className="event-card-item-type">{card.event_type}</span>
              <span className="event-card-item-date">{card.announcement_date}</span>
            </div>

            <div className="event-card-item-main">
              <h4>{card.announcement_title}</h4>
              <p>{card.summary}</p>
            </div>

            <div className="event-card-detail-grid">
              {card.detail_items.map((detailItem) => (
                <div key={`${card.event_id}-${detailItem.field_key}`} className="event-card-detail-item">
                  <span className="event-card-detail-label">{detailItem.label}</span>
                  <strong className={detailItem.is_missing ? "event-card-detail-value missing" : "event-card-detail-value"}>
                    {detailItem.value}
                  </strong>
                </div>
              ))}
            </div>

            <div className="event-card-risk-panel">
              <div className="event-card-risk-title">风险提示</div>
              <ul>
                {card.risk_tips.map((riskTip, index) => (
                  <li key={`${card.event_id}-risk-${index}`}>{riskTip}</li>
                ))}
              </ul>
            </div>

            <footer className="event-card-source">
              <div className="event-card-source-title">来源</div>
              <SourceMeta card={card} />
              <p className="event-card-source-preview">
                {card.source_ref.content_preview || "未披露片段预览。"}
              </p>
            </footer>
          </article>
        ))}
      </div>
    </section>
  );
}
