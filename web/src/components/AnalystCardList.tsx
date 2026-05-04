import { useMemo } from "react";

import type { ProfessionalResearchAnalystCardPayload } from "../types";
import { AnalystCard } from "./AnalystCard";

interface AnalystCardListProps {
  cards: ProfessionalResearchAnalystCardPayload[];
}

export function AnalystCardList({ cards }: AnalystCardListProps) {
  const sortedCards = useMemo(
    () => [...cards].sort((left, right) => left.display_order - right.display_order),
    [cards],
  );

  return (
    <section className="analyst-card-list" data-testid="analyst-card-list">
      {sortedCards.map((card) => (
        <AnalystCard key={`${card.analyst_key}-${card.display_order}`} payload={card} />
      ))}
    </section>
  );
}
