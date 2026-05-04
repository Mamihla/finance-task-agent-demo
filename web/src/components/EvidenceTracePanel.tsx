import type { SelectedReference } from "../types";
import { ReferenceDrawer } from "./ReferenceDrawer";

interface EvidenceTracePanelProps {
  isOpen: boolean;
  selectedReference: SelectedReference | null;
  onClose: () => void;
}

export function EvidenceTracePanel({ isOpen, selectedReference, onClose }: EvidenceTracePanelProps) {
  if (!isOpen) {
    return null;
  }

  return (
    <aside className="evidence-trace-panel is-open">
      <ReferenceDrawer selectedReference={selectedReference} onClose={onClose} />
    </aside>
  );
}
