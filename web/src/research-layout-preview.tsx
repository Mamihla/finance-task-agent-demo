import React from "react";
import ReactDOM from "react-dom/client";

import { ResearchReportLayout } from "./components/ResearchReportLayout";
import { buildProfessionalResearchPreviewPayload } from "./professionalResearchPreviewPayload";
import "./styles.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <main className="app-shell">
      <section className="message-list" style={{ padding: "28px", maxWidth: "1440px", margin: "0 auto" }}>
        <ResearchReportLayout renderPayload={buildProfessionalResearchPreviewPayload()} />
      </section>
    </main>
  </React.StrictMode>,
);
